"""Jornada de entregas (#18): programas, candidatos, inclusión, asignación, cancelación y vista del entregador.

Corre contra el backend JSON. Los datos son los de la semilla ficticia (ver docs/desarrollo/contratos.md).
"""

from __future__ import annotations

from datetime import date
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.modulos.auditoria import contrato as auditoria
from app.modulos.entregas import contrato as entregas
from app.nucleo import datos, eventos
from app.nucleo.claims import Claims
from app.nucleo.datos.protocolo import Conflicto, NoEncontrado, Prohibido, ValorInvalido

pytestmark = pytest.mark.usefixtures("llaves_de_ejemplo")

KIT_ALIMENTOS = "kit de alimentos"
BONO_ARRIENDO = "bono de arriendo"
PRIVADOS = {"beneficiario_id", "probabilidad", "porcentaje", "motivos", "seudonimo_documento", "contacto_cifrado",
            "ubicacion", "direccion", "telefono", "documento"}


def cab(c: Claims) -> dict[str, str]:
    return {"X-Traza-Usuario": str(c.usuario_id), "X-Traza-Organizacion": str(c.organizacion_id), "X-Traza-Rol": c.rol}


@pytest.fixture
def api():
    with TestClient(crear_app()) as cliente:
        yield cliente


def jornada_nueva(s, ids, *, programa: str = "a3", zona: str = "CALI-003") -> dict:
    return entregas.crear_jornada(s, programa_id=UUID(ids.programa(programa)), zona_codigo=zona,
                                  nombre="Jornada de prueba (FICTICIO)", fecha=date(2027, 1, 20))


# ------------------------------------------------------------------- programas

def test_crear_programa_guarda_su_periodo_y_se_usa_en_una_jornada(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        p = entregas.crear_programa(s, nombre=" Kits de invierno (FICTICIO) ", tipo_apoyo=KIT_ALIMENTOS,
                                    periodo_inicio=date(2027, 1, 1), periodo_fin=date(2027, 3, 31))
        assert (p["nombre"], p["periodo_inicio"], p["periodo_fin"], p["organizacion_id"]) == (
            "Kits de invierno (FICTICIO)", "2027-01-01", "2027-03-31", ids.org_a)
        assert p["id"] in {x["id"] for x in entregas.listar_programas(s)}
        j = entregas.crear_jornada(s, programa_id=UUID(p["id"]), zona_codigo="CALI-003",
                                   nombre="Con programa nuevo (FICTICIO)", fecha=date(2027, 1, 10))
        assert j["programa_id"] == p["id"]


def test_un_periodo_al_reves_se_rechaza_con_el_texto_del_issue(personas):
    with datos.sesion(personas["entidad_a"]) as s, pytest.raises(ValorInvalido, match="La fecha de fin debe ser posterior a la de inicio."):
        entregas.crear_programa(s, nombre="Al revés (FICTICIO)", tipo_apoyo=KIT_ALIMENTOS,
                                periodo_inicio=date(2027, 3, 1), periodo_fin=date(2027, 1, 1))


@pytest.mark.parametrize("quien", ["entregador_a", "comerciante_a"])
def test_solo_quien_opera_la_entidad_crea_programas(personas, quien):
    with datos.sesion(personas[quien]) as s, pytest.raises(Prohibido):
        entregas.crear_programa(s, nombre="No (FICTICIO)", tipo_apoyo=KIT_ALIMENTOS,
                                periodo_inicio=date(2027, 1, 1), periodo_fin=date(2027, 2, 1))


# ------------------------------------------------------------------ candidatos

def test_los_candidatos_salen_de_menor_a_mayor_con_motivos_y_necesidad(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        j = jornada_nueva(s, ids)
        candidatos = entregas.candidatos_de_jornada(s, UUID(j["id"]))
    assert candidatos, "CALI-003 tiene negocios en la semilla"
    probabilidades = [c["probabilidad"] for c in candidatos]
    assert probabilidades == sorted(probabilidades)
    for c in candidatos:
        assert c["tipo_apoyo"] == KIT_ALIMENTOS and c["zona_codigo"] == "CALI-003"
        assert isinstance(c["motivos"], list)
        assert c["declarado"] and c["declarado"] != "0"  # un texto declarado o "sin dato", nunca cero (CL-9)
    # Quien tiene una entrega confirmada del mismo apoyo trae el motivo que la explica.
    alto = next(c for c in candidatos if c["beneficiario_id"] == ids.b("z3-01"))
    assert alto["probabilidad"] > 0 and any(m.get("cuenta") for m in alto["motivos"])


def test_cambiar_el_tipo_de_apoyo_reordena_con_los_puntajes_del_nuevo_tipo(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        j = jornada_nueva(s, ids)
        por_kit = {c["beneficiario_id"]: c["probabilidad"] for c in entregas.candidatos_de_jornada(s, UUID(j["id"]))}
        bono = entregas.candidatos_de_jornada(s, UUID(j["id"]), tipo_apoyo=BONO_ARRIENDO)
    assert {c["tipo_apoyo"] for c in bono} == {BONO_ARRIENDO}
    assert [c["probabilidad"] for c in bono] == sorted(c["probabilidad"] for c in bono)
    por_bono = {c["beneficiario_id"]: c["probabilidad"] for c in bono}
    assert set(por_bono) == set(por_kit), "cambiar el apoyo no saca a nadie de la lista"
    # Las entregas confirmadas de kit de alimentos no cuentan para un bono de arriendo.
    assert por_bono[ids.b("z3-01")] < por_kit[ids.b("z3-01")]


def test_solo_se_piden_candidatos_con_un_apoyo_de_la_entidad_y_queda_auditado(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        j = jornada_nueva(s, ids)
        with pytest.raises(ValorInvalido, match="programa de la entidad"):
            entregas.candidatos_de_jornada(s, UUID(j["id"]), tipo_apoyo="subsidio que nadie ofrece")
        entregas.candidatos_de_jornada(s, UUID(j["id"]), tipo_apoyo="  Bono de ARRIENDO ")
    with datos.sesion(personas["admin_a"]) as s:
        asientos = [f for f in auditoria.consultar(s) if f["accion"] == "jornada.candidatos" and f["entidad_id"] == j["id"]]
    assert [a["detalle"]["tipo_apoyo"] for a in asientos] == [BONO_ARRIENDO]


def test_lo_confirmado_de_una_jornada_cancelada_sigue_contando_por_zona(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        antes = entregas.conteos_confirmadas_por_zona(s)
        entregas.cancelar_jornada(s, UUID(ids.j("a2")), "prueba de conteo (FICTICIO)")
        assert entregas.conteos_confirmadas_por_zona(s) == antes


def test_la_advertencia_de_otra_jornada_abierta_avisa_sin_bloquear(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        j = jornada_nueva(s, ids)
        candidatos = {c["beneficiario_id"]: c for c in entregas.candidatos_de_jornada(s, UUID(j["id"]))}
        aviso = candidatos[ids.b("z3-07")]["advertencia"]  # programada en la jornada 7, del mismo apoyo
        assert aviso and "Jornada ficticia 7" in aviso
        assert candidatos[ids.b("z3-01")]["advertencia"] is None  # su entrega ya se confirmó
        # Puede incluirlo igual.
        [incluida] = entregas.incluir_en_jornada(s, UUID(j["id"]), [UUID(ids.b("z3-07"))])
        assert incluida["estado"] == "programada"
        sin_aviso = entregas.candidatos_de_jornada(s, UUID(j["id"]), tipo_apoyo=BONO_ARRIENDO)
    assert all(c["advertencia"] is None for c in sin_aviso), "otro apoyo, sin advertencia"
    assert all("Fundación" not in (c["advertencia"] or "") for c in candidatos.values())


def test_una_zona_sin_negocios_da_la_lista_vacia_y_la_ruta_lo_dice(api, personas, ids):
    alcaldia = cab(personas["entidad_a"])
    r = api.post("/api/entregas/jornadas", headers=alcaldia, json={
        "programa_id": ids.programa("a3"), "zona_codigo": "CALI-006", "nombre": "Sin negocios (FICTICIO)", "fecha": "2027-01-20"})
    assert r.status_code == 201
    vacia = api.get(f"/api/entregas/jornadas/{r.json()['id']}/candidatos", headers=alcaldia).json()
    assert vacia["datos"] == [] and vacia["mensaje"] == "No hay beneficiarios en esta zona."


# ------------------------------------------------------------------- inclusión

def test_incluir_a_alguien_fuera_de_la_zona_no_incluye_a_nadie(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        j = jornada_nueva(s, ids)
        with pytest.raises(ValorInvalido, match="zona"):
            entregas.incluir_en_jornada(s, UUID(j["id"]), [UUID(ids.b("z3-08")), UUID(ids.juan)])  # Juan está en CALI-001
        assert entregas.listar_entregas(s, jornada_id=j["id"]) == []


def test_quitar_de_la_lista_anula_sin_borrar_y_deja_el_evento(personas, ids):
    visto: list = []
    eventos.suscribir(eventos.EntregaCambioEstado, lambda e, s: visto.append((e.estado_anterior, e.estado_nuevo)))
    with datos.sesion(personas["entidad_a"]) as s:
        j = jornada_nueva(s, ids)
        [e] = entregas.incluir_en_jornada(s, UUID(j["id"]), [UUID(ids.b("z3-08"))])
        quitada = entregas.quitar_de_jornada(s, UUID(e["id"]))
        assert quitada["anulado_en"] and quitada["anulado_motivo"].startswith("quitada de la jornada")
        assert entregas.listar_entregas(s, jornada_id=j["id"]) == []
        assert [x["id"] for x in entregas.listar_entregas(s, jornada_id=j["id"], incluir_anuladas=True)] == [e["id"]]
        assert entregas.historial_de_entrega(s, UUID(e["id"]))[-1]["estado_nuevo"] == "cancelada"
        # Una entrega que ya salió a ruta no se quita desde aquí (CL-6).
        with pytest.raises(Conflicto):
            entregas.quitar_de_jornada(s, UUID(ids.entrega("a2", "z1-07")))
    assert ("programada", "cancelada") in visto


# ------------------------------------------------------------------ asignación

def test_asignar_varias_da_un_evento_y_una_auditoria_por_entrega(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        j = jornada_nueva(s, ids)
        creadas = entregas.incluir_en_jornada(s, UUID(j["id"]), [UUID(ids.b("z3-08")), UUID(ids.b("z3-09"))])
        asignadas = entregas.asignar_entregador_a_varias(s, [UUID(e["id"]) for e in creadas], UUID(ids.entregador_de("a2")))
        assert {(a["estado"], a["entregador_id"]) for a in asignadas} == {("asignada", ids.entregador_de("a2"))}
        for e in creadas:
            assert [h["estado_nuevo"] for h in entregas.historial_de_entrega(s, UUID(e["id"]))] == ["programada", "asignada"]
    with datos.sesion(personas["admin_a"]) as s:
        tocadas = [f["entidad_id"] for f in auditoria.consultar(s) if f["accion"] == "entrega.actualizar" and f["usuario_id"] == str(personas["entidad_a"].usuario_id)]
    for e in creadas:
        assert tocadas.count(e["id"]) == 1, "cada asignación queda en la auditoría"


def test_asignar_varias_es_todo_o_nada(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        j = jornada_nueva(s, ids)
        [nueva] = entregas.incluir_en_jornada(s, UUID(j["id"]), [UUID(ids.b("z3-08"))])
        en_camino = UUID(ids.entrega("a2", "z1-07"))
        with pytest.raises(Conflicto):
            entregas.asignar_entregador_a_varias(s, [UUID(nueva["id"]), en_camino], UUID(ids.entregador_de("a2")))
        assert entregas.listar_entregas(s, jornada_id=j["id"])[0]["estado"] == "programada"
        with pytest.raises(NoEncontrado):  # entregador de otra entidad
            entregas.asignar_entregador_a_varias(s, [UUID(nueva["id"])], UUID(ids.entregador_de("b")))
        with pytest.raises(ValorInvalido):
            entregas.asignar_entregador_a_varias(s, [], UUID(ids.entregador_de("a2")))


def test_el_entregador_no_se_asigna_entregas(personas, ids):
    with datos.sesion(personas["entregador_a"]) as s, pytest.raises(Prohibido):
        entregas.asignar_entregador(s, UUID(ids.entrega("a1", "marta")), UUID(ids.entregador))


# ------------------------------------------------------------------ cancelación

def test_cancelar_una_jornada_anula_lo_que_no_salio_y_deja_seguir_lo_demas(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        antes = {e["id"]: e["estado"] for e in entregas.listar_entregas(s, jornada_id=ids.j("a2"))}
        with pytest.raises(ValorInvalido):
            entregas.cancelar_jornada(s, UUID(ids.j("a2")), "  ")
        r = entregas.cancelar_jornada(s, UUID(ids.j("a2")), "lluvia en la zona (FICTICIO)")
        assert set(r["anuladas"]) == {i for i, e in antes.items() if e in ("programada", "asignada")}
        assert set(r["siguen"]) == {i for i, e in antes.items() if e not in ("programada", "asignada")}
        assert r["anuladas"] and r["siguen"]
        assert r["jornada"]["anulado_motivo"] == "cancelada: lluvia en la zona (FICTICIO)"
        todas = {e["id"]: e for e in entregas.listar_entregas(s, jornada_id=ids.j("a2"), incluir_anuladas=True)}
        for i in r["anuladas"]:
            assert todas[i]["anulado_motivo"] == "cancelada: lluvia en la zona (FICTICIO)" and todas[i]["anulado_por"]
            assert entregas.historial_de_entrega(s, UUID(i))[-1]["estado_nuevo"] == "cancelada"
        for i in r["siguen"]:
            assert todas[i]["anulado_en"] is None and todas[i]["estado"] == antes[i]
        assert set(todas) >= set(antes), "nada se borra"
        with pytest.raises(Conflicto):  # una jornada cancelada no admite cambios
            entregas.incluir_en_jornada(s, UUID(ids.j("a2")), [UUID(ids.b("z1-09"))])
        with pytest.raises(Conflicto):
            entregas.cancelar_jornada(s, UUID(ids.j("a2")), "otra vez (FICTICIO)")


def test_otra_entidad_no_cancela_ni_ve_la_jornada(personas, ids):
    with datos.sesion(personas["entidad_b"]) as s:
        assert entregas.obtener_jornada(s, ids.j("a2")) is None
        with pytest.raises(NoEncontrado):
            entregas.cancelar_jornada(s, UUID(ids.j("a2")), "ajena (FICTICIO)")


# ------------------------------------------------------------ vista del entregador

def test_el_entregador_ve_solo_lo_suyo_con_negocio_y_apoyo_sin_puntajes(personas, ids):
    with datos.sesion(personas["entregador_a2"]) as s:
        filas = entregas.mis_entregas(s)
        propias = {e["id"] for e in entregas.listar_entregas(s)}
    assert filas and {f["id"] for f in filas} <= propias
    for f in filas:
        assert set(f) == {"id", "jornada_id", "estado", "situacion", "jornada", "fecha", "apoyo", "negocio"}
        assert not set(f) & PRIVADOS
        assert f["negocio"] != "sin dato" and f["apoyo"] != "sin dato" and f["jornada"] != "sin dato"
    situaciones = [f["situacion"] for f in filas]
    assert situaciones.count("sigue") == 1 and situaciones[0] == "sigue"
    assert situaciones == sorted(situaciones, key={"sigue": 0, "pendiente": 1, "entregada": 2}.get)
    assert all(f["situacion"] == "entregada" for f in filas if f["estado"] in ("reportada", "confirmada", "observada"))
    with datos.sesion(personas["entregador_b"]) as s:
        ajenas = {f["id"] for f in entregas.mis_entregas(s)}
    assert not ajenas & {f["id"] for f in filas}


@pytest.mark.parametrize("quien", ["entidad_a", "admin_a", "comerciante_a"])
def test_la_vista_del_entregador_sale_vacia_para_otros_roles(personas, quien):
    with datos.sesion(personas[quien]) as s:
        assert entregas.mis_entregas(s) == []


def test_un_entregador_sin_entregas_ve_la_lista_vacia(ids):
    nadie = Claims(uuid4(), UUID(ids.org_a), "entregador")
    with datos.sesion(nadie) as s:
        assert entregas.mis_entregas(s) == []


# ------------------------------------------------------------------------ rutas

def test_las_rutas_del_18_con_sus_codigos(api, personas, ids):
    alcaldia, entregador = cab(personas["entidad_a"]), cab(personas["entregador_a2"])
    p = api.post("/api/entregas/programas", headers=alcaldia, json={
        "nombre": "Programa por la API (FICTICIO)", "tipo_apoyo": KIT_ALIMENTOS,
        "periodo_inicio": "2027-01-01", "periodo_fin": "2027-02-01"})
    assert p.status_code == 201
    assert api.post("/api/entregas/programas", headers=alcaldia, json={
        "nombre": "Al revés (FICTICIO)", "tipo_apoyo": KIT_ALIMENTOS,
        "periodo_inicio": "2027-02-01", "periodo_fin": "2027-01-01"}).status_code == 422
    assert api.post("/api/entregas/programas", headers=entregador, json={
        "nombre": "No (FICTICIO)", "tipo_apoyo": KIT_ALIMENTOS,
        "periodo_inicio": "2027-01-01", "periodo_fin": "2027-02-01"}).status_code == 403
    j = api.post("/api/entregas/jornadas", headers=alcaldia, json={
        "programa_id": p.json()["id"], "zona_codigo": "CALI-003", "nombre": "Por la API (FICTICIO)", "fecha": "2027-01-21"}).json()
    bono = api.get(f"/api/entregas/jornadas/{j['id']}/candidatos", params={"tipo_apoyo": BONO_ARRIENDO}, headers=alcaldia)
    assert bono.status_code == 200 and {c["tipo_apoyo"] for c in bono.json()["datos"]} == {BONO_ARRIENDO}
    incluidas = api.post(f"/api/entregas/jornadas/{j['id']}/entregas", headers=alcaldia,
                         json={"beneficiario_ids": [ids.b("z3-08"), ids.b("z3-09")]}).json()["datos"]
    asignadas = api.post("/api/entregas/asignaciones", headers=alcaldia, json={
        "entrega_ids": [e["id"] for e in incluidas], "entregador_id": ids.entregador_de("a2")})
    assert asignadas.status_code == 200 and {e["estado"] for e in asignadas.json()["datos"]} == {"asignada"}
    retiro = api.post(f"/api/entregas/entregas/{incluidas[0]['id']}/retiro", headers=alcaldia, json={})
    assert retiro.status_code == 200 and retiro.json()["anulado_en"]
    mias = api.get("/api/entregas/mis-entregas", headers=entregador)
    assert mias.status_code == 200 and incluidas[1]["id"] in {f["id"] for f in mias.json()["datos"]}
    assert api.get("/api/entregas/mis-entregas", headers=alcaldia).json()["datos"] == []
    cancelada = api.post(f"/api/entregas/jornadas/{j['id']}/cancelacion", headers=alcaldia, json={"motivo": "prueba (FICTICIO)"})
    assert cancelada.status_code == 200 and cancelada.json()["anuladas"] == [incluidas[1]["id"]]
    assert api.post(f"/api/entregas/jornadas/{j['id']}/cancelacion", headers=alcaldia,
                    json={"motivo": "otra (FICTICIO)"}).status_code == 409


# --------------------------------------------- reglas que la base sostiene con concurrencia

@pytest.mark.postgres
def test_en_postgres_una_entrega_en_ruta_no_vuelve_a_asignada(base_pg, personas, ids):
    from app.nucleo.datos.postgres_store import AlmacenPostgres

    almacen = AlmacenPostgres(base_pg.pool)
    with almacen.sesion(personas["entidad_a"]) as s, pytest.raises(ValorInvalido, match="salió a ruta"):
        s.repo("entregas").actualizar("entrega", ids.entrega("a2", "z1-07"), {"estado": "asignada"})  # en camino


@pytest.mark.postgres
def test_en_postgres_no_entra_una_entrega_a_una_jornada_cancelada(base_pg, personas, ids):
    from app.nucleo.datos.postgres_store import AlmacenPostgres

    almacen = AlmacenPostgres(base_pg.pool)
    with almacen.sesion(personas["entidad_a"]) as s:
        s.repo("entregas").anular("jornada", ids.j("a7"), "cancelada: prueba (FICTICIO)")
    with almacen.sesion(personas["entidad_a"]) as s, pytest.raises(ValorInvalido, match="cancelada"):
        s.repo("entregas").insertar("entrega", {"jornada_id": ids.j("a7"), "beneficiario_id": ids.b("z3-01"), "estado": "programada"})
