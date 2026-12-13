"""Pruebas de contrato de la capa de datos.

El mismo conjunto corre contra el backend JSON y contra PostgreSQL. Si una regla
(aislamiento por organización, nada se borra, auditoría encadenada) se cumple en
uno y no en el otro, aquí se ve. Las de PostgreSQL se saltan, con su motivo, si no
hay base disponible (`make db-up`).
"""

from __future__ import annotations

import json
import os
import uuid

import pytest

from app.nucleo.claims import Claims
from app.nucleo.datos import esquema
from app.nucleo.datos.json_store import AlmacenJson
from app.nucleo.datos.postgres_store import AlmacenPostgres
from app.nucleo.datos.protocolo import (
    Conflicto, NoEncontrado, Prohibido, RegistroAnulado, TablaAjena, ValorInvalido,
)


@pytest.fixture(params=["json", pytest.param("postgres", marks=pytest.mark.postgres)])
def almacen(request):
    if request.param == "json":
        yield AlmacenJson()
    else:
        base = request.getfixturevalue("base_pg")
        yield AlmacenPostgres(base.pool)


@pytest.fixture
def corromper_auditoria(almacen, request):
    """Altera una fila de la auditoría saltándose las barreras, como lo haría un atacante con acceso al dueño."""
    if almacen.backend == "json":
        def corromper(numero: int) -> None:
            fila = almacen._auditoria[numero - 1]
            almacen._auditoria[numero - 1] = {**fila, "accion": "manipulada"}
        return corromper

    base = request.getfixturevalue("base_pg")

    def corromper(numero: int) -> None:
        with base.admin() as conn:
            conn.execute("ALTER TABLE traza.auditoria DISABLE TRIGGER USER")
            conn.execute("UPDATE traza.auditoria SET accion = 'manipulada' WHERE id = %s", (numero,))
            conn.execute("ALTER TABLE traza.auditoria ENABLE TRIGGER USER")

    return corromper


def propietario(tabla: str) -> str:
    return esquema.PROPIETARIO[tabla]


def beneficiario_nuevo(org: str, **extra) -> dict:
    return {"organizacion_id": org, "seudonimo_documento": os.urandom(32), "version_llave": 1, **extra}


# ----------------------------------------------------------- aislamiento por fila

# Lo que ve cada actor sale de la composición de la semilla (ver scripts/generar_datos_simulados.py):
# la Alcaldía tiene 35 beneficiarios con 39 negocios, 3 programas, 7 jornadas, 36 entregas vigentes
# (la cancelada está anulada) y 3 registros de ayuda; la Fundación tiene 3 beneficiarios y 5 registros.
# Los tres registros ciudadanos de la semilla no los ve ninguna entidad por defecto; la Fundación
# tiene tomado uno (con su negocio), así que ve cuatro beneficiarios y cuatro negocios, y la
# membresía de comerciante que ese registro trajo a la Fundación (tres membresías en total).
# El catálogo de ofertas (58, datos públicos) lo ve toda sesión con rol; el único aviso de la
# semilla es de la Alcaldía sobre el negocio de Juan: lo ven la Alcaldía y Juan (ADR 0016).
# Cada beneficiario trae su aceptación del aviso (la ve quien ve al beneficiario, salvo el entregador, que
# no ve beneficiarios) y todos leen la única versión publicada del aviso. La semilla no concede nada:
# "concesion" es 0 para todos (ver test_concesiones.py).
_ENTIDAD_A = {"organizacion": 1, "usuario_organizacion": 7, "entregador": 3, "beneficiario": 35, "negocio": 39,
              "programa": 3, "jornada": 7, "entrega": 36, "registro_ayuda": 3, "zona": 21, "toma_registro": 0,
              "aviso_tratamiento": 1, "aceptacion_aviso": 35, "concesion": 0, "identificador_qr": 0,
              "oferta": 58, "aviso_oferta": 1}
CONTEOS = {
    "entidad_a": _ENTIDAD_A,
    "admin_a": _ENTIDAD_A,
    "entidad_b": {"organizacion": 1, "usuario_organizacion": 3, "entregador": 1, "beneficiario": 4, "negocio": 4,
                  "programa": 1, "jornada": 1, "entrega": 3, "registro_ayuda": 5, "zona": 21, "toma_registro": 1,
                  "aviso_tratamiento": 1, "aceptacion_aviso": 4, "concesion": 0, "identificador_qr": 0,
                  "oferta": 58, "aviso_oferta": 0},
    "entregador_a": {"organizacion": 1, "usuario_organizacion": 1, "entregador": 1, "beneficiario": 0, "negocio": 0,
                     "programa": 0, "jornada": 0, "entrega": 1, "registro_ayuda": 0, "zona": 21, "toma_registro": 0,
                     "aviso_tratamiento": 1, "aceptacion_aviso": 0, "concesion": 0, "identificador_qr": 0,
                     "oferta": 58, "aviso_oferta": 0},
    "comerciante_a": {"organizacion": 1, "usuario_organizacion": 1, "entregador": 0, "beneficiario": 1, "negocio": 1,
                      "programa": 0, "jornada": 0, "entrega": 0, "registro_ayuda": 0, "zona": 21, "toma_registro": 0,
                      "aviso_tratamiento": 1, "aceptacion_aviso": 1, "concesion": 0, "identificador_qr": 1,
                      "oferta": 58, "aviso_oferta": 1},
}


@pytest.mark.parametrize("persona", CONTEOS)
def test_cada_actor_ve_solo_lo_que_le_corresponde(almacen, personas, persona):
    with almacen.sesion(personas[persona]) as s:
        vistas = {t: len(s.repo(propietario(t)).listar(t)) for t in esquema.TABLAS}
    assert vistas == CONTEOS[persona]


def test_sin_claims_no_se_ve_nada(almacen):
    with almacen.sesion(Claims()) as s:
        for t in esquema.TABLAS:
            if esquema.TABLAS[t].publica:  # catálogo público de oferta (ADR 0016)
                continue
            assert s.repo(propietario(t)).listar(t) == [], t


@pytest.mark.parametrize("persona,orgs_ajena", [("entidad_a", "org_b"), ("entidad_b", "org_a")])
def test_una_entidad_nunca_ve_filas_de_otra(almacen, personas, ids, persona, orgs_ajena):
    ajena = getattr(ids, orgs_ajena)
    with almacen.sesion(personas[persona]) as s:
        for t, n in esquema.TABLAS.items():
            if "organizacion_id" in n.por_nombre:
                filas = s.repo(propietario(t)).listar(t, incluir_anuladas=True)
                assert all(f["organizacion_id"] != ajena for f in filas), t


def test_obtener_un_registro_ajeno_es_como_si_no_existiera(almacen, personas, ids):
    with almacen.sesion(personas["entidad_a"]) as s:
        assert s.repo("identidad").obtener("beneficiario", ids.pedro) is None
        assert s.repo("identidad").obtener("beneficiario", ids.juan)["id"] == ids.juan


def test_una_entidad_no_escribe_en_otra_organizacion(almacen, personas, ids):
    with almacen.sesion(personas["entidad_a"]) as s:
        repo = s.repo("identidad")
        with pytest.raises(Prohibido):
            repo.insertar("beneficiario", beneficiario_nuevo(ids.org_b))
        with pytest.raises(NoEncontrado):
            repo.actualizar("beneficiario", ids.pedro, {"version_llave": 2})
        with pytest.raises(NoEncontrado):
            repo.anular("beneficiario", ids.pedro, "no me corresponde")
    with almacen.sesion(personas["entidad_b"]) as s:
        assert s.repo("identidad").obtener("beneficiario", ids.pedro)["anulado_en"] is None


def test_comerciante_y_entregador_no_escriben_el_padron(almacen, personas, ids):
    with almacen.sesion(personas["comerciante_a"]) as s:
        with pytest.raises(Prohibido):
            s.repo("identidad").insertar("beneficiario", beneficiario_nuevo(ids.org_a))
        with pytest.raises(Prohibido):
            s.repo("identidad").actualizar("beneficiario", ids.juan, {"version_llave": 2})
    with almacen.sesion(personas["entregador_a"]) as s:
        entrega = s.repo("entregas").listar("entrega")[0]
        with pytest.raises(Prohibido):
            s.repo("entregas").actualizar("entrega", entrega["id"], {"estado": "confirmada"})


def test_el_comerciante_ve_solo_su_propio_beneficiario(almacen, personas, ids):
    with almacen.sesion(personas["comerciante_a"]) as s:
        assert [b["id"] for b in s.repo("identidad").listar("beneficiario")] == [ids.juan]
        assert s.repo("identidad").obtener("beneficiario", ids.marta) is None


def test_el_entregador_ve_solo_las_entregas_que_le_asignaron(almacen, personas, ids):
    with almacen.sesion(personas["entregador_a"]) as s:
        entregas = s.repo("entregas").listar("entrega")
        assert [e["id"] for e in entregas] == [ids.entregas[ids.juan]]
        assert s.repo("entregas").obtener("entrega", ids.entregas[ids.marta]) is None


def test_las_zonas_las_lee_cualquiera_con_sesion_y_nadie_las_escribe(almacen, personas, ids):
    for persona in ("entidad_a", "entregador_a", "comerciante_a", "entidad_b"):
        with almacen.sesion(personas[persona]) as s:
            assert s.repo("observatorio").obtener("zona", ids.zonas[0])["codigo"] == ids.zonas[0]
    with almacen.sesion(personas["admin_a"]) as s:
        zona = s.repo("observatorio").obtener("zona", ids.zonas[0])
        nueva = {"codigo": "CALI-999", "ciudad": "Cali", "tamano_celda_m": 500, "geom": zona["geom"]}
        with pytest.raises(Prohibido):
            s.repo("observatorio").insertar("zona", nueva)
        with pytest.raises(Prohibido):
            s.repo("observatorio").actualizar("zona", ids.zonas[0], {"ciudad": "Otra"})


def test_solo_el_admin_modifica_los_usuarios_de_su_organizacion(almacen, personas, ids):
    nuevo = {"usuario_id": str(uuid.uuid4()), "organizacion_id": ids.org_a, "rol": "entregador",
             "nombre_visible": "Entregador Dos (FICTICIO)"}
    with almacen.sesion(personas["entidad_a"]) as s:
        with pytest.raises(Prohibido):
            s.repo("identidad").insertar("usuario_organizacion", nuevo)
    with almacen.sesion(personas["admin_a"]) as s:
        fila = s.repo("identidad").insertar("usuario_organizacion", nuevo)
        assert fila["rol"] == "entregador"


# ------------------------------------------------------------ propiedad por módulo

def test_un_modulo_no_toca_las_tablas_de_otro(almacen, personas, ids):
    with almacen.sesion(personas["entidad_a"]) as s:
        registro = s.repo("registro")
        with pytest.raises(TablaAjena, match="identidad"):
            registro.listar("beneficiario")
        with pytest.raises(TablaAjena):
            registro.obtener("beneficiario", ids.juan)
        with pytest.raises(TablaAjena):
            registro.insertar("beneficiario", beneficiario_nuevo(ids.org_a))
        with pytest.raises(TablaAjena):
            registro.anular("organizacion", ids.org_a, "x")
        with pytest.raises(ValorInvalido):
            registro.listar("no_existe")


def test_solo_el_modulo_auditoria_consulta_la_bitacora(almacen, personas):
    with almacen.sesion(personas["admin_a"]) as s:
        with pytest.raises(TablaAjena):
            s.repo("identidad").listar_auditoria()
        with pytest.raises(TablaAjena):
            s.repo("registro").verificar_auditoria()
        assert s.repo("auditoria").listar_auditoria() == []


# -------------------------------------------------------- nada se borra, se anula

def test_no_existe_ningun_metodo_de_borrado(almacen, personas):
    prohibidos = ("borr", "elimin", "delete", "remove", "truncate", "drop", "purg", "limpiar")
    with almacen.sesion(personas["admin_a"]) as s:
        for objeto in (s, s.repo("identidad"), almacen):
            publicos = [n for n in dir(objeto) if not n.startswith("_")]
            assert not [n for n in publicos if any(p in n.lower() for p in prohibidos)], type(objeto).__name__


def test_anular_conserva_el_registro_y_lo_saca_de_la_vista_normal(almacen, personas, ids):
    claims = personas["entidad_a"]
    with almacen.sesion(claims) as s:
        negocio = ids.negocios[ids.marta]
        anulado = s.repo("registro").anular("negocio", negocio, "  duplicado de otra captura  ")
        assert anulado["anulado_motivo"] == "duplicado de otra captura"
        assert anulado["anulado_por"] == str(claims.usuario_id)
        assert anulado["anulado_en"].endswith("+00:00")
        assert negocio not in [n["id"] for n in s.repo("registro").listar("negocio")]
        todos = {n["id"]: n for n in s.repo("registro").listar("negocio", incluir_anuladas=True)}
        assert todos[negocio]["anulado_motivo"] == "duplicado de otra captura"
        assert s.repo("registro").obtener("negocio", negocio)["anulado_en"] is not None


def test_un_registro_anulado_queda_congelado(almacen, personas, ids):
    with almacen.sesion(personas["entidad_a"]) as s:
        repo = s.repo("registro")
        negocio = ids.negocios[ids.marta]
        repo.anular("negocio", negocio, "error de captura")
        with pytest.raises(RegistroAnulado):
            repo.anular("negocio", negocio, "otra vez")
        with pytest.raises(RegistroAnulado):
            repo.actualizar("negocio", negocio, {"actividad": "cambio posterior"})


def test_anular_exige_motivo_y_usuario(almacen, personas, ids):
    with almacen.sesion(personas["entidad_a"]) as s:
        for motivo in ("", "   ", None):
            with pytest.raises(ValorInvalido):
                s.repo("registro").anular("negocio", ids.negocios[ids.marta], motivo)
    sin_usuario = Claims(None, personas["entidad_a"].organizacion_id, "entidad")
    with almacen.sesion(sin_usuario) as s:
        with pytest.raises(Prohibido):
            s.repo("registro").anular("negocio", ids.negocios[ids.marta], "no sé quién soy")


def test_actualizar_no_toca_la_anulacion_ni_la_identidad_del_registro(almacen, personas, ids):
    with almacen.sesion(personas["entidad_a"]) as s:
        repo = s.repo("registro")
        negocio = ids.negocios[ids.marta]
        for cambio in (
            {"anulado_en": "2026-12-12T00:00:00+00:00"}, {"anulado_motivo": "x"}, {"anulado_por": str(uuid.uuid4())},
            {"id": str(uuid.uuid4())}, {"creado_en": "2020-01-01T00:00:00+00:00"},
            {"organizacion_id": str(uuid.uuid4())},
        ):
            with pytest.raises(ValorInvalido, match="anular|modifica"):
                repo.actualizar("negocio", negocio, cambio)
        with pytest.raises(ValorInvalido):
            repo.actualizar("negocio", negocio, {})
        with pytest.raises(ValorInvalido):
            repo.actualizar("negocio", negocio, {"columna_inventada": 1})


def test_actualizar_cambia_solo_lo_pedido(almacen, personas, ids):
    with almacen.sesion(personas["entidad_a"]) as s:
        antes = s.repo("registro").obtener("negocio", ids.negocios[ids.marta])
        despues = s.repo("registro").actualizar("negocio", ids.negocios[ids.marta], {"actividad": "venta de jugos"})
    assert despues["actividad"] == "venta de jugos"
    assert {k: v for k, v in despues.items() if k != "actividad"} == {k: v for k, v in antes.items() if k != "actividad"}


# ------------------------------------------------------ validación e integridad

def test_insertar_valida_el_esquema(almacen, personas, ids):
    with almacen.sesion(personas["entidad_a"]) as s:
        repo = s.repo("identidad")
        base = beneficiario_nuevo(ids.org_a)
        for malo in (
            {**base, "seudonimo_documento": b"corto"},
            {**base, "seudonimo_documento": None},
            {**base, "version_llave": 0},
            {**base, "version_llave": "1"},
            {**base, "usuario_id": "no-es-uuid"},
            {**base, "columna_inventada": 1},
            {**base, "creado_en": "2020-01-01T00:00:00+00:00"},
            {**base, "anulado_en": "2020-01-01T00:00:00+00:00"},
        ):
            with pytest.raises(ValorInvalido):
                repo.insertar("beneficiario", malo)
        with pytest.raises(ValorInvalido):
            s.repo("entregas").insertar("entrega", {"organizacion_id": ids.org_a, "estado": "entregada_y_listo",
                                                    "jornada_id": ids.jornada, "beneficiario_id": ids.juan})
        with pytest.raises(ValorInvalido):
            s.repo("entregas").insertar("programa", {"nombre": "x", "tipo_apoyo": "y",
                                                     "periodo_inicio": "2027-02-01", "periodo_fin": "2027-01-01"})


def test_una_referencia_a_algo_que_no_existe_es_un_conflicto_y_la_sesion_sigue_viva(almacen, personas, ids):
    with almacen.sesion(personas["entidad_a"]) as s:
        registro = s.repo("registro")
        with pytest.raises(Conflicto):
            registro.insertar("negocio", {"beneficiario_id": str(uuid.uuid4()), "nombre": "Huérfano (FICTICIO)"})
        # La falla no envenena la transacción: el siguiente insert funciona.
        ok = registro.insertar("negocio", {"beneficiario_id": ids.juan, "nombre": "Segundo local (FICTICIO)"})
        assert ok["organizacion_id"] == ids.org_a  # se toma de los claims si no se indica
    with almacen.sesion(personas["entidad_a"]) as s:
        assert ok["id"] in [n["id"] for n in s.repo("registro").listar("negocio")]


def test_un_id_repetido_es_un_conflicto(almacen, personas, ids):
    with almacen.sesion(personas["entidad_a"]) as s:
        fila = s.repo("identidad").insertar("beneficiario", beneficiario_nuevo(ids.org_a))
        with pytest.raises(Conflicto):
            s.repo("identidad").insertar("beneficiario", beneficiario_nuevo(ids.org_a, id=fila["id"]))


def test_los_valores_binarios_y_las_geometrias_hacen_ida_y_vuelta(almacen, personas, ids):
    punto = {"type": "Point", "coordinates": [-76.5321, 3.4517]}
    seudonimo = os.urandom(32)
    with almacen.sesion(personas["entidad_a"]) as s:
        b = s.repo("identidad").insertar("beneficiario", beneficiario_nuevo(ids.org_a, seudonimo_documento=seudonimo))
        n = s.repo("registro").insertar("negocio", {
            "beneficiario_id": b["id"], "nombre": "Local nuevo (FICTICIO)", "ubicacion": punto, "zona_codigo": ids.zonas[0]})
    import base64

    assert base64.b64decode(b["seudonimo_documento"]) == seudonimo
    assert n["ubicacion"] == punto
    with almacen.sesion(personas["entidad_a"]) as s:
        assert s.repo("identidad").listar("beneficiario", filtros={"seudonimo_documento": seudonimo}) == [b]
        assert s.repo("registro").listar("negocio", filtros={"zona_codigo": ids.zonas[0], "beneficiario_id": b["id"]}) == [n]
        assert s.repo("registro").listar("negocio", filtros={"actividad": None, "beneficiario_id": b["id"]}) == [n]
        with pytest.raises(ValorInvalido):
            s.repo("registro").listar("negocio", filtros={"ubicacion": punto})
        with pytest.raises(ValorInvalido):
            s.repo("registro").listar("negocio", filtros={"no_existe": 1})


def test_la_proyeccion_publica_oculta_seudonimo_version_y_contacto(almacen, personas):
    with almacen.sesion(personas["entidad_a"]) as s:
        fila = s.repo("identidad").listar("beneficiario")[0]
    assert {"seudonimo_documento", "contacto_cifrado", "version_llave"} <= set(fila)
    visible = esquema.proyectar("beneficiario", fila)
    assert not {"seudonimo_documento", "contacto_cifrado", "version_llave"} & set(visible)
    assert visible["id"] == fila["id"]


# ---------------------------------------------------------------- transacciones

def test_una_sesion_que_falla_no_deja_nada_a_medias(almacen, personas, ids):
    fijo = str(uuid.uuid4())
    with pytest.raises(RuntimeError):
        with almacen.sesion(personas["entidad_a"]) as s:
            s.repo("identidad").insertar("beneficiario", beneficiario_nuevo(ids.org_a, id=fijo))
            s.repo("identidad").anular("beneficiario", ids.juan, "se revierte")
            raise RuntimeError("falla a mitad")
    with almacen.sesion(personas["entidad_a"]) as s:
        assert s.repo("identidad").obtener("beneficiario", fijo) is None
        assert s.repo("identidad").obtener("beneficiario", ids.juan)["anulado_en"] is None
    with almacen.sesion(personas["admin_a"]) as s:
        assert s.repo("auditoria").listar_auditoria() == [], "la auditoría también se revierte"


# -------------------------------------------------------------------- auditoría

def test_cada_escritura_queda_en_la_auditoria_y_la_cadena_cuadra(almacen, personas, ids):
    admin = personas["admin_a"]
    with almacen.sesion(admin) as s:
        repo = s.repo("identidad")
        b = repo.insertar("beneficiario", beneficiario_nuevo(ids.org_a))
        repo.actualizar("beneficiario", b["id"], {"contacto_cifrado": os.urandom(40)})
        repo.anular("beneficiario", b["id"], "prueba de auditoría")
        filas = s.repo("auditoria").listar_auditoria()

    assert [f["accion"] for f in filas] == ["beneficiario.insertar", "beneficiario.actualizar", "beneficiario.anular"]
    assert [f["id"] for f in filas] == [1, 2, 3]
    assert filas[0]["hash_anterior"] is None
    for anterior, actual in zip(filas, filas[1:]):
        assert actual["hash_anterior"] == anterior["hash"]
    assert len({f["hash"] for f in filas}) == 3
    for f in filas:
        assert f["usuario_id"] == str(admin.usuario_id)
        assert f["organizacion_id"] == str(admin.organizacion_id)
        assert f["rol"] == "admin"
        assert f["entidad"] == "beneficiario" and f["entidad_id"] == b["id"]
    with almacen.sesion(admin) as s:
        assert s.repo("auditoria").verificar_auditoria() is None


def test_la_auditoria_no_guarda_valores_solo_nombres_de_columnas(almacen, personas, ids):
    secreto = os.urandom(32)
    with almacen.sesion(personas["admin_a"]) as s:
        s.repo("identidad").insertar("beneficiario", beneficiario_nuevo(ids.org_a, seudonimo_documento=secreto))
        filas = s.repo("auditoria").listar_auditoria()
    assert filas[0]["detalle"] == {"columnas": ["organizacion_id", "seudonimo_documento", "version_llave"]}
    import base64

    assert base64.b64encode(secreto).decode() not in json.dumps(filas)


def test_cada_organizacion_ve_solo_su_auditoria_y_solo_un_administrador(almacen, personas, ids):
    with almacen.sesion(personas["admin_a"]) as s:
        s.repo("identidad").insertar("beneficiario", beneficiario_nuevo(ids.org_a))
    with almacen.sesion(personas["entidad_b"]) as s:
        s.repo("identidad").insertar("beneficiario", beneficiario_nuevo(ids.org_b))
    with almacen.sesion(personas["admin_a"]) as s:
        propias = s.repo("auditoria").listar_auditoria()
        assert [f["organizacion_id"] for f in propias] == [ids.org_a]
        assert s.repo("auditoria").verificar_auditoria() is None, "la cadena es global y cuadra"
    with almacen.sesion(personas["entidad_a"]) as s:
        assert s.repo("auditoria").listar_auditoria() == []
    with almacen.sesion(personas["entidad_b"]) as s:
        assert s.repo("auditoria").listar_auditoria() == []


def test_se_pueden_registrar_hechos_que_no_son_escrituras(almacen, personas, ids):
    with almacen.sesion(personas["entidad_a"]) as s:
        s.repo("identidad").auditar("consulta.beneficiario", "beneficiario", ids.juan, {"motivo": "revisión"})
        with pytest.raises(ValorInvalido):
            s.repo("identidad").auditar("  ", "beneficiario")
        with pytest.raises(ValorInvalido):
            s.repo("identidad").auditar("x", "y", detalle={"no_json": object()})
    with almacen.sesion(personas["admin_a"]) as s:
        (fila,) = s.repo("auditoria").listar_auditoria()
    assert (fila["accion"], fila["entidad_id"], fila["detalle"]) == ("consulta.beneficiario", ids.juan, {"motivo": "revisión"})
    assert fila["usuario_id"] == str(personas["entidad_a"].usuario_id), "quién actúa sale de los claims"


def test_la_verificacion_detecta_una_fila_alterada(almacen, personas, ids, corromper_auditoria):
    with almacen.sesion(personas["admin_a"]) as s:
        for _ in range(4):
            s.repo("identidad").insertar("beneficiario", beneficiario_nuevo(ids.org_a))
    corromper_auditoria(3)
    with almacen.sesion(personas["admin_a"]) as s:
        assert s.repo("auditoria").verificar_auditoria() == 3


def test_quien_no_puede_escribir_no_se_entera_de_que_existe(almacen, personas, ids):
    """La política se evalúa antes que la llave primaria y las referencias, como en PostgreSQL."""
    with almacen.sesion(personas["entidad_a"]) as s:
        registro = s.repo("registro")
        # Un beneficiario de otra organización existe, pero el rechazo es el mismo que si no existiera.
        with pytest.raises(Prohibido):
            registro.insertar("negocio", {"organizacion_id": ids.org_b, "beneficiario_id": ids.pedro, "nombre": "Intruso (FICTICIO)"})
        with pytest.raises(Prohibido):
            registro.insertar("negocio", {"organizacion_id": ids.org_b, "beneficiario_id": str(uuid.uuid4()), "nombre": "Intruso (FICTICIO)"})
        existente = ids.negocios[ids.pedro]
        with pytest.raises(Prohibido):
            registro.insertar("negocio", {"id": existente, "organizacion_id": ids.org_b, "beneficiario_id": ids.pedro, "nombre": "Repetido"})
