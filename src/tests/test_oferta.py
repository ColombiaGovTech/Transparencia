"""Módulo oferta (ADR 0016): catálogo público con fuente, cruce por reglas y avisos confirmados.

Las pruebas de políticas corren en los dos backends e intentan romperlas: escribir el catálogo,
confirmar a nombre de otro, ver avisos de otra entidad, confirmar desde un rol que no opera y
borrar. Nada se borra: un aviso se anula con motivo y sigue ahí.
"""

from __future__ import annotations

import uuid

import pytest

from app.modulos.oferta import contrato, reglas
from app.nucleo.claims import Claims
from app.nucleo.datos.json_store import AlmacenJson
from app.nucleo.datos.postgres_store import AlmacenPostgres
from app.nucleo.datos.protocolo import Conflicto, NoEncontrado, Prohibido, Repositorio

CAMPOS_PERSONALES = {"documento", "telefono", "nombre_persona", "seudonimo_documento", "contacto_cifrado", "beneficiario_id"}


@pytest.fixture(params=["json", pytest.param("postgres", marks=pytest.mark.postgres)])
def almacen(request):
    if request.param == "json":
        yield AlmacenJson()
    else:
        yield AlmacenPostgres(request.getfixturevalue("base_pg").pool)


# --------------------------------------------------------------- catálogo

def test_el_catalogo_trae_las_ofertas_reales_con_fuente_y_fecha(almacen, personas):
    with almacen.sesion(personas["entidad_a"]) as s:
        todas = contrato.listar_ofertas(s, {"estado": "todas"})
    assert len(todas) == 58
    for o in todas:
        assert o["url_fuente"].startswith(("https://", "http://")), o["codigo"]
        assert o["fecha_consulta"], o["codigo"]
        assert not CAMPOS_PERSONALES & set(o), o["codigo"]
        # Los campos que lee el asistente.
        assert {"codigo", "nombre", "entidad", "lugar", "foco", "fuente", "fecha"} <= set(o), o["codigo"]


def test_por_defecto_solo_salen_las_publicadas(almacen, personas):
    with almacen.sesion(personas["comerciante_a"]) as s:
        publicadas = contrato.listar_ofertas(s)
        cerradas = contrato.listar_ofertas(s, {"estado": "cerrada"})
    assert publicadas and cerradas
    assert {o["estado"] for o in publicadas} == {"publicada"}
    assert {o["estado"] for o in cerradas} == {"cerrada"}


def test_los_filtros_combinan_foco_y_ciudad(almacen, personas):
    with almacen.sesion(personas["entidad_a"]) as s:
        creditos_manizales = contrato.listar_ofertas(s, {"foco": "credito", "ciudad": "Manizales"})
        de_cali = contrato.listar_ofertas(s, {"ciudad": "Cali"})
    assert creditos_manizales and all(o["foco"] == "credito" for o in creditos_manizales)
    assert all(reglas.cubre(o, "Manizales") for o in creditos_manizales)
    assert not any("Pereira" == o["lugar"] for o in de_cali)


def test_toda_oferta_cae_al_menos_en_una_entidad(almacen, personas):
    # Si un oferente nuevo no cae en ninguna, el filtro por entidad lo escondería: se agrega a reglas.ENTIDADES.
    with almacen.sesion(personas["entidad_a"]) as s:
        todas = contrato.listar_ofertas(s, {"estado": "todas"})
    sin_entidad = [o["oferente"] for o in todas if not reglas.entidades_de(o["oferente"])]
    assert sin_entidad == []


def test_el_filtro_por_entidad_incluye_las_ofertas_compartidas(almacen, personas):
    with almacen.sesion(personas["entidad_a"]) as s:
        de_bancoldex = contrato.listar_ofertas(s, {"entidad": "bancoldex", "estado": "todas"})
        de_mincit = contrato.listar_ofertas(s, {"entidad": "mincit", "estado": "todas"})
        entidades = contrato.entidades_con_oferta(s)
    oferentes = {o["oferente"] for o in de_bancoldex}
    assert "MinCIT y Bancóldex" in oferentes and "Bancóldex y Fontur" in oferentes
    assert all("bancoldex" in reglas.entidades_de(o["oferente"]) for o in de_bancoldex)
    assert "MinCIT y Bancóldex" in {o["oferente"] for o in de_mincit}
    assert entidades["alcaldia_cali"] == "Alcaldía de Cali" and "bancoldex" in entidades


def test_las_variantes_de_una_entidad_se_agrupan():
    assert reglas.entidades_de("Ministerio del Trabajo (Circular 0096 de 2026)") == ["mintrabajo"]
    assert reglas.entidades_de("MinTrabajo y cajas de compensación familiar") == ["cajas_compensacion", "mintrabajo"]
    # Comfenalco no es Fenalco, y quien habilita una oferta no la ofrece.
    assert "fenalco" not in reglas.entidades_de("Alcaldía de Armenia, Comfenalco Quindío y Cámara de Comercio")
    assert reglas.entidades_de("Cámaras de comercio del país, habilitadas por el Gobierno nacional") == ["camaras_comercio"]


def test_una_entidad_desconocida_es_un_error(almacen, personas):
    with almacen.sesion(personas["entidad_a"]) as s, pytest.raises(ValueError):
        contrato.listar_ofertas(s, {"entidad": "no_existe"})


def test_un_filtro_desconocido_es_un_error(almacen, personas):
    with almacen.sesion(personas["entidad_a"]) as s, pytest.raises(ValueError):
        contrato.listar_ofertas(s, {"documento": "123"})


def test_sin_sesion_se_ve_el_catalogo_pero_ningun_aviso(almacen, personas, ids):
    with almacen.sesion(Claims()) as s:
        assert len(contrato.listar_ofertas(s)) == 53
        assert contrato.listar_avisos(s) == []
    with pytest.raises(Prohibido), almacen.sesion(Claims()) as s:
        s.repo("oferta").actualizar("oferta", "OF-N01", {"estado": "cerrada"})


def test_la_unica_tabla_publica_no_tiene_organizacion_ni_columnas_personales():
    from app.nucleo.datos import esquema

    publicas = [t for t in esquema.TABLAS.values() if t.publica]
    assert [t.nombre for t in publicas] == ["oferta"]
    for t in publicas:
        assert not t.sensibles
        assert not {"organizacion_id", "usuario_id", "beneficiario_id", "negocio_id"} & set(t.nombres)


@pytest.mark.parametrize("persona", ["entidad_a", "admin_a", "comerciante_a"])
def test_nadie_escribe_el_catalogo_desde_la_aplicacion(almacen, personas, persona):
    with pytest.raises(Prohibido), almacen.sesion(personas[persona]) as s:
        s.repo("oferta").actualizar("oferta", "OF-N01", {"estado": "cerrada"})
    with pytest.raises(Prohibido), almacen.sesion(personas[persona]) as s:
        s.repo("oferta").anular("oferta", "OF-N01", "intento de quitarla del catálogo")


@pytest.mark.parametrize("persona", ["entidad_a", "admin_a"])
def test_nadie_inserta_ofertas_desde_la_aplicacion(almacen, personas, persona):
    with almacen.sesion(personas["entidad_a"]) as s:
        sistema = {"creado_en", "anulado_en", "anulado_por", "anulado_motivo"}
        fila = {k: v for k, v in s.repo("oferta").obtener("oferta", "OF-N01").items() if k not in sistema}
    fila["codigo"] = "OF-FALSA"
    with pytest.raises(Prohibido), almacen.sesion(personas[persona]) as s:
        s.repo("oferta").insertar("oferta", fila)


@pytest.mark.postgres
@pytest.mark.parametrize("sentencia", [
    "INSERT INTO traza.oferta (codigo, nombre, oferente, nivel, foco, formalidad_minima, sectores, requiere_rud,"
    " canal_acceso, vinculo_sismo, estado, verificacion, alcance, lugar, url_fuente, fecha_consulta)"
    " VALUES ('OF-FALSA', 'x', 'x', 'nacional', 'credito', 'sin_registro', 'todos', 'no', 'web', 'no',"
    " 'publicada', 'verificada', 'nacional', 'x', 'https://x.co', '2026-12-12')",
    "UPDATE traza.oferta SET estado = 'cerrada' WHERE codigo = 'OF-N01'",
])
def test_en_la_base_el_rol_de_la_aplicacion_no_escribe_el_catalogo(personas, base_pg, sentencia):
    from psycopg import errors

    from app.nucleo import db

    with pytest.raises(errors.InsufficientPrivilege):
        with db.transaccion(personas["admin_a"], pool=base_pg.pool) as conn:
            conn.execute(sentencia)


def test_el_comerciante_no_ve_quien_confirmo_su_aviso(almacen, personas, ids):
    _confirmar(almacen, personas, ids)
    with almacen.sesion(personas["comerciante_a"]) as s:
        avisos = contrato.listar_avisos(s)
    assert avisos and all("confirmado_por" not in a for a in avisos)


def test_la_pantalla_publica_puede_mostrar_lo_que_esta_por_verificar(almacen):
    with almacen.sesion(Claims()) as s:
        todas = contrato.listar_ofertas(s, {"estado": "todas"})
    assert sum(o["verificacion"] == "por_verificar" for o in todas) == 38


def test_el_repositorio_no_tiene_borrado():
    assert not any(hasattr(Repositorio, m) for m in ("borrar", "eliminar", "delete"))


# --------------------------------------------------------- cruce por reglas

OFERTA = {
    "codigo": "OF-X", "estado": "publicada", "alcance": "76", "sectores": "todos", "vinculo_sismo": "si",
    "formalidad_minima": "sin_registro", "requiere_rud": "no", "poblaciones": None, "verificacion": "verificada",
}


def test_cruce_propone_con_motivos_y_sin_datos_personales():
    r = reglas.cruzar(OFERTA, {"ciudad": "Cali", "actividad": "tienda de barrio"})
    assert r == {"oferta_codigo": "OF-X", "por_confirmar": [],
                 "motivos": ["Cubre Valle del Cauca", "Abierta a todos los sectores", "Responde al sismo",
                             "No exige registro mercantil"]}


@pytest.mark.parametrize("cambio, negocio", [
    ({"estado": "cerrada"}, {"ciudad": "Cali", "actividad": "tienda"}),
    ({"alcance": "17001"}, {"ciudad": "Cali", "actividad": "tienda"}),
    ({"sectores": "belleza"}, {"ciudad": "Cali", "actividad": "tienda de barrio"}),
    ({"anulado_en": "2026-12-13T00:00:00+00:00"}, {"ciudad": "Cali", "actividad": "tienda"}),
])
def test_cruce_excluye_lo_que_no_cumple(cambio, negocio):
    assert reglas.cruzar({**OFERTA, **cambio}, negocio) is None


@pytest.mark.parametrize("actividad, esperado", [
    ("tienda de barrio", {"comercio"}), ("venta de frutas", {"comercio", "plaza_mercado"}), ("peluquería", {"belleza"}),
    ("algunas cosas", set()), ("taller de ventanas", {"servicios"}), ("inventario", set()), ("Europa", set()),
])
def test_el_sector_sale_de_palabras_completas(actividad, esperado):
    assert reglas.sectores_de(actividad) == esperado


def test_lo_que_traza_no_sabe_queda_por_confirmar():
    oferta = {**OFERTA, "formalidad_minima": "registro_mercantil", "requiere_rud": "si", "poblaciones": "mujer",
              "verificacion": "por_verificar"}
    r = reglas.cruzar(oferta, {"ciudad": "Pereira", "actividad": "algo sin sector"})
    assert r is None  # el alcance es el Valle: Pereira no entra
    r = reglas.cruzar({**oferta, "alcance": "nacional"}, {"ciudad": "Pereira", "actividad": "algo sin sector"})
    assert r["motivos"][0] == "Cubre todo el país"
    assert r["por_confirmar"] == ["Pide matrícula mercantil vigente", "Pide certificado de afectación por el sismo",
                                  "Es para mujeres", "Condiciones por verificar con la entidad"]


def test_posibles_para_un_negocio_de_la_semilla(almacen, personas, ids):
    with almacen.sesion(personas["entidad_a"]) as s:
        posibles = contrato.ofertas_posibles_para(s, ids.negocios[ids.juan])
    assert posibles
    assert all(p["motivos"] and isinstance(p["por_confirmar"], list) for p in posibles)
    assert all(set(p) == {"oferta_codigo", "motivos", "por_confirmar"} for p in posibles)


def test_el_comerciante_cruza_su_negocio_y_no_uno_ajeno(almacen, personas, ids):
    with almacen.sesion(personas["comerciante_a"]) as s:
        assert contrato.ofertas_posibles_para(s, ids.negocios[ids.juan])
    with pytest.raises(NoEncontrado), almacen.sesion(personas["comerciante_a"]) as s:
        contrato.ofertas_posibles_para(s, ids.negocios[ids.marta])


def test_otra_entidad_no_cruza_un_negocio_que_no_ve(almacen, personas, ids):
    with almacen.sesion(personas["entidad_b"]) as s, pytest.raises(NoEncontrado):
        contrato.ofertas_posibles_para(s, ids.negocios[ids.juan])


# ------------------------------------------------------------------ avisos

def _confirmar(almacen, personas, ids, persona="entidad_a"):
    with almacen.sesion(personas[persona]) as s:
        codigo = contrato.ofertas_posibles_para(s, ids.negocios[ids.juan])[0]["oferta_codigo"]
        return contrato.confirmar_aviso(s, codigo, ids.negocios[ids.juan])


def test_la_entidad_confirma_y_el_aviso_queda_a_nombre_de_quien_confirma(almacen, personas, ids):
    aviso = _confirmar(almacen, personas, ids)
    assert aviso["confirmado_por"] == str(personas["entidad_a"].usuario_id)
    assert aviso["organizacion_id"] == ids.org_a and aviso["motivos"]


def test_el_comerciante_ve_su_aviso_y_otra_entidad_no(almacen, personas, ids):
    aviso = _confirmar(almacen, personas, ids)
    with almacen.sesion(personas["comerciante_a"]) as s:
        assert aviso["id"] in {a["id"] for a in contrato.listar_avisos(s)}
    with almacen.sesion(personas["entidad_b"]) as s:
        assert aviso["id"] not in {a["id"] for a in contrato.listar_avisos(s)}
        assert s.repo("oferta").obtener("aviso_oferta", aviso["id"]) is None


@pytest.mark.parametrize("persona", ["comerciante_a", "entregador_a"])
def test_quien_no_opera_una_entidad_no_confirma(almacen, personas, ids, persona):
    with pytest.raises(Prohibido), almacen.sesion(personas[persona]) as s:
        contrato.confirmar_aviso(s, "OF-M08", ids.negocios[ids.juan])


def test_nadie_confirma_a_nombre_de_otra_persona(almacen, personas, ids):
    with pytest.raises(Prohibido), almacen.sesion(personas["entidad_a"]) as s:
        s.repo("oferta").insertar("aviso_oferta", {
            "organizacion_id": ids.org_a, "oferta_codigo": "OF-M08", "negocio_id": ids.negocios[ids.juan],
            "beneficiario_id": ids.juan, "motivos": "a mano", "confirmado_por": str(uuid.uuid4())})


def test_una_entidad_no_escribe_avisos_en_otra_organizacion(almacen, personas, ids):
    with pytest.raises(Prohibido), almacen.sesion(personas["entidad_b"]) as s:
        s.repo("oferta").insertar("aviso_oferta", {
            "organizacion_id": ids.org_a, "oferta_codigo": "OF-M08", "negocio_id": ids.negocios[ids.juan],
            "beneficiario_id": ids.juan, "motivos": "a mano", "confirmado_por": str(personas["entidad_b"].usuario_id)})


def test_no_se_confirma_lo_que_las_reglas_no_proponen(almacen, personas, ids):
    with pytest.raises(Conflicto), almacen.sesion(personas["entidad_a"]) as s:
        contrato.confirmar_aviso(s, "OF-M12", ids.negocios[ids.juan])  # solo Manizales; Juan está en Cali


def test_anular_un_aviso_no_lo_borra(almacen, personas, ids):
    aviso = _confirmar(almacen, personas, ids)
    with almacen.sesion(personas["entidad_a"]) as s:
        contrato.anular_aviso(s, aviso["id"], "La persona no cumple la matrícula")
    with almacen.sesion(personas["entidad_a"]) as s:
        assert aviso["id"] not in {a["id"] for a in contrato.listar_avisos(s)}
        guardado = s.repo("oferta").obtener("aviso_oferta", aviso["id"])
    assert guardado is not None and guardado["anulado_motivo"] == "La persona no cumple la matrícula"
    # Ya anulado, puede confirmarse de nuevo: un aviso vigente por oferta y negocio.
    otro = _confirmar(almacen, personas, ids)
    assert otro["id"] != aviso["id"]


def test_no_hay_dos_avisos_vigentes_de_la_misma_oferta_y_negocio(almacen, personas, ids):
    _confirmar(almacen, personas, ids)
    with pytest.raises(Conflicto):
        _confirmar(almacen, personas, ids)


@pytest.mark.postgres
def test_en_la_base_un_aviso_solo_cambia_sus_marcas_de_anulacion(personas, ids, base_pg):
    from psycopg import errors

    from app.nucleo import db

    almacen = AlmacenPostgres(base_pg.pool)
    aviso = _confirmar(almacen, personas, ids)
    # SQL directo con el rol y los claims de la aplicación: lo frena la base, no el repositorio.
    with pytest.raises(errors.InsufficientPrivilege):
        with db.transaccion(personas["entidad_a"], pool=base_pg.pool) as conn:
            conn.execute("UPDATE traza.aviso_oferta SET motivos = 'otro motivo' WHERE id = %s", (aviso["id"],))


def test_consulta_no_anula_avisos(almacen, personas, ids, semilla):
    aviso = _confirmar(almacen, personas, ids)
    veedor = next(f for f in semilla["usuario_organizacion"] if f["rol"] == "consulta" and f["organizacion_id"] == ids.org_a)
    consulta = Claims(uuid.UUID(veedor["usuario_id"]), uuid.UUID(ids.org_a), "consulta")
    with pytest.raises(Prohibido), almacen.sesion(consulta) as s:
        s.repo("oferta").anular("aviso_oferta", aviso["id"], "intento desde consulta")
