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
from app.nucleo.datos.protocolo import Conflicto, NoEncontrado, Prohibido, Repositorio, ValorInvalido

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


def test_la_unica_tabla_publica_no_tiene_columnas_personales_y_la_api_no_muestra_la_organizacion():
    """Desde el ADR 0024 la oferta tiene organización dueña (no es un dato personal), pero no sale por la API."""
    from app.nucleo.datos import esquema

    publicas = [t for t in esquema.TABLAS.values() if t.publica]
    assert [t.nombre for t in publicas] == ["oferta"]
    for t in publicas:
        assert not t.sensibles
        assert not {"usuario_id", "beneficiario_id", "negocio_id", "creado_por", "cargada_por"} & set(t.nombres)
    assert "organizacion_id" not in contrato.CAMPOS_PUBLICOS


@pytest.mark.parametrize("persona", ["entidad_a", "admin_a", "comerciante_a"])
def test_nadie_escribe_el_catalogo_de_referencia_desde_la_aplicacion(almacen, personas, persona):
    with pytest.raises(Prohibido), almacen.sesion(personas[persona]) as s:
        s.repo("oferta").actualizar("oferta", "OF-N01", {"estado": "cerrada"})
    with pytest.raises(Prohibido), almacen.sesion(personas[persona]) as s:
        s.repo("oferta").anular("oferta", "OF-N01", "intento de quitarla del catálogo")


@pytest.mark.parametrize("persona", ["entidad_a", "admin_a"])
def test_nadie_inserta_en_el_catalogo_de_referencia(almacen, personas, persona):
    """Una fila del catálogo de referencia no tiene dueña: la aplicación no la crea, ni con ni sin organización."""
    with almacen.sesion(personas["entidad_a"]) as s:
        sistema = {"creado_en", "anulado_en", "anulado_por", "anulado_motivo"}
        fila = {k: v for k, v in s.repo("oferta").obtener("oferta", "OF-N01").items() if k not in sistema}
    fila["codigo"] = "OF-FALSA"
    with pytest.raises((Prohibido, ValorInvalido)), almacen.sesion(personas[persona]) as s:
        s.repo("oferta").insertar("oferta", fila)
    with almacen.sesion(Claims()) as s:
        assert contrato.obtener_oferta(s, "OF-FALSA") is None


_INSERTAR_EN_SQL = (
    "INSERT INTO traza.oferta (codigo, nombre, oferente, nivel, foco, formalidad_minima, sectores, requiere_rud,"
    " canal_acceso, vinculo_sismo, estado, verificacion, alcance, lugar, url_fuente, fecha_consulta{extra_cols})"
    " VALUES ('OF-FALSA', 'x', 'x', 'nacional', 'credito', 'sin_registro', 'todos', 'no', 'web', 'no',"
    " 'publicada', 'verificada', 'nacional', 'x', 'https://x.co', '2026-12-12'{extra_vals})"
)


@pytest.mark.postgres
def test_en_la_base_el_rol_de_la_aplicacion_no_escribe_el_catalogo_de_referencia(personas, ids, base_pg):
    """En la base: una fila sin dueña no entra (RLS) y la del catálogo de referencia no se actualiza (0 filas)."""
    from psycopg import errors

    from app.nucleo import db

    with pytest.raises(errors.InsufficientPrivilege):
        with db.transaccion(personas["admin_a"], pool=base_pg.pool) as conn:
            conn.execute(_INSERTAR_EN_SQL.format(extra_cols="", extra_vals=""))
    with db.transaccion(personas["admin_a"], pool=base_pg.pool) as conn:
        assert conn.execute("UPDATE traza.oferta SET estado = 'cerrada' WHERE codigo = 'OF-N01' RETURNING codigo").fetchall() == []
    # Tampoco a nombre de otra organización.
    with pytest.raises(errors.InsufficientPrivilege):
        with db.transaccion(personas["admin_a"], pool=base_pg.pool) as conn:
            conn.execute(_INSERTAR_EN_SQL.format(
                extra_cols=", organizacion_id, origen, contacto_canal, contacto_valor",
                extra_vals=f", '{ids.org_b}', 'entidad', 'correo', 'atencion@x.gov.co'"))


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


# ------------------------------------------- oferta publicada por la entidad (ADR 0024)

OFERTA_NUEVA = {
    "nombre": "Kit de reapertura para tiendas (FICTICIO)",
    "descripcion": "Estantería y nevera para reabrir el local.",
    "foco": "especie",
    "monto_texto": "Hasta 2.000.000 en bienes",
    "requisitos": "Estar en el registro de afectados.",
    "formalidad_minima": "sin_registro",
    "requiere_rud": "no",
    "vinculo_sismo": "si",
    "alcance": ["76001"],
    "sectores": ["comercio"],
    "canal_acceso": "presencial",
    "url_fuente": "https://www.cali.gov.co/ficticio/kit-reapertura",
    "contacto_canal": "correo",
    "contacto_valor": "reactivacion@cali.gov.co",
    "contacto_horario": "Lunes a viernes de 8:00 a 17:00",
}


def _crear(almacen, claims, publicar=True, **cambios):
    with almacen.sesion(claims) as s:
        return contrato.crear_oferta(s, {**OFERTA_NUEVA, **cambios}, publicar=publicar)


@pytest.fixture
def consulta_a(personas) -> Claims:
    return Claims(uuid.uuid4(), personas["entidad_a"].organizacion_id, "consulta")


def test_la_entidad_publica_y_cualquiera_la_ve_con_su_contacto(almacen, personas):
    creada = _crear(almacen, personas["entidad_a"])
    assert creada["codigo"].startswith("ENT-") and creada["estado"] == "publicada"
    with almacen.sesion(Claims()) as s:
        vista = contrato.obtener_oferta(s, creada["codigo"])
        catalogo = {o["codigo"] for o in contrato.listar_ofertas(s)}
    assert creada["codigo"] in catalogo
    assert vista["origen"] == "entidad" and vista["contacto_valor"] == "reactivacion@cali.gov.co"
    assert vista["oferente"] == "Alcaldía Ficticia de Cali (FICTICIO)"  # lo pone el servidor, no la entidad
    assert vista["nivel"] == "municipal" and vista["lugar"] == "Cali"
    assert "organizacion_id" not in vista and not CAMPOS_PERSONALES & set(vista)


def test_el_servidor_ignora_el_oferente_y_el_nivel_que_mande_la_entidad(almacen, personas):
    creada = _crear(almacen, personas["entidad_a"], oferente="MinCIT", nivel="nacional")
    assert creada["oferente"] == "Alcaldía Ficticia de Cali (FICTICIO)" and creada["nivel"] == "municipal"


def test_el_borrador_lo_ve_solo_su_organizacion_y_no_entra_al_catalogo(almacen, personas):
    borrador = _crear(almacen, personas["entidad_a"], publicar=False)
    assert borrador["estado"] == "borrador"
    for claims in (Claims(), personas["entidad_b"], personas["comerciante_a"]):
        with almacen.sesion(claims) as s:
            assert contrato.obtener_oferta(s, borrador["codigo"]) is None
    with almacen.sesion(personas["entidad_a"]) as s:
        assert borrador["codigo"] not in {o["codigo"] for o in contrato.listar_ofertas(s, {"estado": "todas"})}
        assert borrador["codigo"] in {o["codigo"] for o in contrato.ofertas_de_mi_organizacion(s)}
        publicada = contrato.publicar_oferta(s, borrador["codigo"])
    assert publicada["estado"] == "publicada"
    with almacen.sesion(Claims()) as s:
        assert contrato.obtener_oferta(s, borrador["codigo"]) is not None


@pytest.mark.parametrize("persona", ["consulta_a", "comerciante_a", "entregador_a"])
def test_quien_no_opera_una_entidad_no_publica_oferta(almacen, personas, consulta_a, persona):
    claims = consulta_a if persona == "consulta_a" else personas[persona]
    with pytest.raises(Prohibido), almacen.sesion(claims) as s:
        contrato.crear_oferta(s, OFERTA_NUEVA, publicar=True)


def test_el_veedor_ve_la_oferta_de_su_organizacion_pero_no_la_cierra_ni_la_anula(almacen, personas, consulta_a):
    creada = _crear(almacen, personas["entidad_a"], publicar=False)
    with almacen.sesion(consulta_a) as s:
        assert creada["codigo"] in {o["codigo"] for o in contrato.ofertas_de_mi_organizacion(s)}
    for accion in (contrato.publicar_oferta, contrato.cerrar_oferta):
        with pytest.raises(Prohibido), almacen.sesion(consulta_a) as s:
            accion(s, creada["codigo"])
    with pytest.raises(Prohibido), almacen.sesion(consulta_a) as s:
        contrato.anular_oferta(s, creada["codigo"], "el veedor intenta anular")
    with pytest.raises(Prohibido), almacen.sesion(consulta_a) as s:
        s.repo("oferta").actualizar("oferta", creada["codigo"], {"estado": "publicada"})


def test_otra_entidad_no_toca_la_oferta_ajena(almacen, personas):
    creada = _crear(almacen, personas["entidad_a"])
    for accion in (contrato.cerrar_oferta, lambda s, c: contrato.anular_oferta(s, c, "intento ajeno")):
        with pytest.raises(NoEncontrado), almacen.sesion(personas["entidad_b"]) as s:
            accion(s, creada["codigo"])
    with pytest.raises(Prohibido), almacen.sesion(personas["entidad_b"]) as s:
        s.repo("oferta").actualizar("oferta", creada["codigo"], {"estado": "cerrada"})
    with almacen.sesion(personas["entidad_b"]) as s:
        assert creada["codigo"] not in {o["codigo"] for o in contrato.ofertas_de_mi_organizacion(s)}


def test_el_contenido_no_se_edita_solo_avanza_el_estado(almacen, personas):
    creada = _crear(almacen, personas["entidad_a"])
    with pytest.raises(ValorInvalido), almacen.sesion(personas["entidad_a"]) as s:
        s.repo("oferta").actualizar("oferta", creada["codigo"], {"contacto_valor": "otro@cali.gov.co"})
    with almacen.sesion(personas["entidad_a"]) as s:
        assert contrato.cerrar_oferta(s, creada["codigo"])["estado"] == "cerrada"
    with pytest.raises(Conflicto), almacen.sesion(personas["entidad_a"]) as s:
        contrato.publicar_oferta(s, creada["codigo"])


def test_anular_una_oferta_no_la_borra(almacen, personas):
    creada = _crear(almacen, personas["entidad_a"])
    with almacen.sesion(personas["entidad_a"]) as s:
        anulada = contrato.anular_oferta(s, creada["codigo"], "Error en el monto; se publica otra")
    assert anulada["anulado_en"] and anulada["anulado_motivo"].startswith("Error en el monto")
    with almacen.sesion(Claims()) as s:
        assert contrato.obtener_oferta(s, creada["codigo"]) is None
    with almacen.sesion(personas["entidad_a"]) as s:
        propias = {o["codigo"]: o for o in contrato.ofertas_de_mi_organizacion(s)}
        assert propias[creada["codigo"]]["anulado_en"]
    with almacen.sesion(personas["admin_a"]) as s:  # la auditoría la lee el administrador de la organización
        acciones = {a["accion"] for a in s.repo("auditoria").listar_auditoria() if a["entidad_id"] == creada["codigo"]}
    assert {"oferta.insertar", "oferta.anular"} <= acciones, acciones


@pytest.mark.parametrize("canal,valor", [
    ("telefono", "3001234567"),          # un celular no es una línea institucional
    ("telefono", "12345"),
    ("correo", "sin-arroba"),
    ("correo", "funcionaria.perez@gmail.com"),  # un correo personal no es institucional
    ("whatsapp", "6025551234"),
    ("web", "no es una url"),
    ("presencial", "aquí"),
])
def test_el_contacto_debe_ser_institucional_y_valido(almacen, personas, canal, valor):
    with pytest.raises(ValorInvalido), almacen.sesion(personas["entidad_a"]) as s:
        contrato.crear_oferta(s, {**OFERTA_NUEVA, "contacto_canal": canal, "contacto_valor": valor}, publicar=True)


@pytest.mark.parametrize("canal,valor,guardado", [
    ("telefono", "(602) 555 1234", "6025551234"),
    ("telefono", "01 8000 123 456", "018000123456"),
    ("whatsapp", "+57 300 123 4567", "3001234567"),
    ("web", "https://www.cali.gov.co/atencion", "https://www.cali.gov.co/atencion"),
])
def test_el_contacto_institucional_se_guarda_normalizado(almacen, personas, canal, valor, guardado):
    creada = _crear(almacen, personas["entidad_a"], contacto_canal=canal, contacto_valor=valor)
    assert creada["contacto_valor"] == guardado


@pytest.mark.parametrize("cambio", [
    {"url_fuente": "ftp://x"}, {"alcance": ["05001"]}, {"sectores": []}, {"foco": "regalo"},
    {"fecha_cierre": "2020-01-01"}, {"nombre": ""},
])
def test_lo_obligatorio_y_las_opciones_se_validan(almacen, personas, cambio):
    with pytest.raises(ValorInvalido), almacen.sesion(personas["entidad_a"]) as s:
        contrato.crear_oferta(s, {**OFERTA_NUEVA, **cambio}, publicar=True)


def test_el_cruce_propone_la_oferta_publicada_y_no_el_borrador(almacen, personas):
    publicada = _crear(almacen, personas["entidad_a"], sectores=["todos"])
    borrador = _crear(almacen, personas["entidad_a"], publicar=False, sectores=["todos"])
    perfil = {"ciudad": "Cali", "actividad": "tienda de barrio"}
    with almacen.sesion(personas["entidad_a"]) as s:
        codigos = {c["oferta_codigo"] for c in contrato._posibles(s, perfil)}
    assert publicada["codigo"] in codigos and borrador["codigo"] not in codigos


def test_el_filtro_por_entidad_incluye_la_organizacion_que_publica(almacen, personas):
    creada = _crear(almacen, personas["entidad_a"])
    with almacen.sesion(Claims()) as s:
        entidades = contrato.entidades_con_oferta(s)
        clave = next(k for k, v in entidades.items() if v == "Alcaldía Ficticia de Cali (FICTICIO)")
        assert [o["codigo"] for o in contrato.listar_ofertas(s, {"entidad": clave})] == [creada["codigo"]]


@pytest.mark.postgres
def test_en_la_base_el_contenido_no_cambia_y_el_estado_no_retrocede(personas, base_pg):
    from psycopg import errors

    from app.nucleo import db

    almacen = AlmacenPostgres(base_pg.pool)
    creada = _crear(almacen, personas["entidad_a"])
    with pytest.raises(errors.InsufficientPrivilege):
        with db.transaccion(personas["entidad_a"], pool=base_pg.pool) as conn:
            conn.execute("UPDATE traza.oferta SET contacto_valor = 'otro@x.co' WHERE codigo = %s", (creada["codigo"],))
    with db.transaccion(personas["entidad_a"], pool=base_pg.pool) as conn:
        conn.execute("UPDATE traza.oferta SET estado = 'cerrada' WHERE codigo = %s", (creada["codigo"],))
    with pytest.raises(errors.CheckViolation):
        with db.transaccion(personas["entidad_a"], pool=base_pg.pool) as conn:
            conn.execute("UPDATE traza.oferta SET estado = 'publicada' WHERE codigo = %s", (creada["codigo"],))


@pytest.mark.postgres
def test_en_la_base_el_veedor_no_inserta_ni_actualiza_ofertas(personas, ids, base_pg):
    from psycopg import errors

    from app.nucleo import db

    almacen = AlmacenPostgres(base_pg.pool)
    creada = _crear(almacen, personas["entidad_a"], publicar=False)
    veedor = Claims(uuid.uuid4(), personas["entidad_a"].organizacion_id, "consulta")
    with pytest.raises(errors.InsufficientPrivilege):
        with db.transaccion(veedor, pool=base_pg.pool) as conn:
            conn.execute(_INSERTAR_EN_SQL.format(
                extra_cols=", organizacion_id, origen, contacto_canal, contacto_valor",
                extra_vals=f", '{ids.org_a}', 'entidad', 'correo', 'atencion@x.gov.co'"))
    with db.transaccion(veedor, pool=base_pg.pool) as conn:  # la política no le deja la fila: 0 filas
        assert conn.execute("UPDATE traza.oferta SET estado = 'publicada' WHERE codigo = %s RETURNING codigo",
                            (creada["codigo"],)).fetchall() == []
    with almacen.sesion(personas["entidad_a"]) as s:
        assert s.repo("oferta").obtener("oferta", creada["codigo"])["estado"] == "borrador"


# ------------------------------------------- contacto del catálogo de referencia (T8)

# Contactos que no se montan hasta confirmarlos (encargo del 2026-12-13): solo el enlace oficial.
SIN_CONTACTO_VERIFICADO = ("OF-S04", "OF-S01", "OF-M06", "OF-M07", "OF-D04")


def test_ningun_telefono_ni_correo_del_catalogo_sale_sin_evidencia(almacen):
    with almacen.sesion(Claims()) as s:
        todas = contrato.listar_ofertas(s, {"estado": "todas"})
    for o in todas:
        if o["contacto_telefono"] or o["contacto_correo"]:
            assert str(o["contacto_evidencia"]).startswith(("https://", "http://")), o["codigo"]
            assert o["contacto_fecha"], o["codigo"]
            assert o["contacto_alcance"] in ("especifico", "general_oferente", None), o["codigo"]  # None: la fuente no lo dice


def test_los_contactos_sin_verificar_no_se_muestran(almacen):
    with almacen.sesion(Claims()) as s:
        for codigo in SIN_CONTACTO_VERIFICADO:
            o = contrato.obtener_oferta(s, codigo)
            if o is not None:
                assert o["contacto_telefono"] is None and o["contacto_correo"] is None, codigo


def test_un_telefono_sin_evidencia_no_entra_al_esquema():
    from app.nucleo.datos import esquema

    fila = {"origen": "catalogo_referencia", "organizacion_id": None, "contacto_telefono": "(601) 742 0281",
            "contacto_correo": None, "contacto_evidencia": None, "contacto_fecha": None}
    assert esquema._oferta_coherente(fila) is not None
    fila |= {"contacto_evidencia": "https://www.bancoldex.com/es/contactenos", "contacto_fecha": "2026-12-13"}
    assert esquema._oferta_coherente(fila) is None


@pytest.mark.postgres
def test_la_migracion_0004_completa_el_contacto_con_rls_forzado(base_pg):
    """Como en staging y production: el rol que migra es dueño de la tabla, no salta RLS y las 58
    ofertas ya existían sin contacto. El UPDATE de la 0003 no toca ninguna fila; la 0004 las completa.
    Todo ocurre en una transacción que se revierte."""
    import json
    import re
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[1]
    carpeta = raiz / "app/modulos/oferta/migraciones"
    sql_0003 = (carpeta / "0003_oferta_de_la_entidad.sql").read_text(encoding="utf-8")
    sql_0004 = (carpeta / "0004_contacto_de_las_ofertas_existentes.sql").read_text(encoding="utf-8")
    update_0003 = re.search(r"UPDATE traza\.oferta o SET.*?;", sql_0003, re.S).group(0)
    semilla = {f["codigo"]: f for f in json.loads((raiz / "app/datos_simulados/ofertas.json").read_text(encoding="utf-8"))["filas"]}
    campos = ("contacto_telefono", "contacto_correo", "contacto_alcance", "contacto_url_info", "contacto_evidencia", "contacto_fecha")
    rol = f"migra_prueba_{uuid.uuid4().hex[:8]}"
    with base_pg.admin() as conn, conn.transaction(force_rollback=True):
        conn.execute(f"CREATE ROLE {rol} NOSUPERUSER NOBYPASSRLS")
        conn.execute(f"GRANT USAGE, CREATE ON SCHEMA traza TO {rol}")  # como el dueño del esquema en el servidor
        conn.execute(f"ALTER TABLE traza.oferta OWNER TO {rol}")
        conn.execute(f"ALTER FUNCTION traza.oferta_solo_cambia_estado() OWNER TO {rol}")
        conn.execute("SET LOCAL session_replication_role = replica")  # vaciar sin disparadores: el estado de staging
        conn.execute("UPDATE traza.oferta SET " + ", ".join(f"{c} = NULL" for c in campos) + " WHERE origen = 'catalogo_referencia'")
        conn.execute("SET LOCAL session_replication_role = DEFAULT")
        conn.execute(f"SET LOCAL ROLE {rol}")
        assert conn.execute(update_0003).rowcount == 0  # el defecto de la 0003
        conn.execute(sql_0004)
        conn.execute("RESET ROLE")
        filas = conn.execute("SELECT codigo, " + ", ".join(campos) + " FROM traza.oferta WHERE origen = 'catalogo_referencia'").fetchall()
        politicas = conn.execute("SELECT count(*) FROM pg_policies WHERE tablename = 'oferta' AND policyname LIKE 'oferta_migracion_%'").fetchone()[0]
    assert len(filas) == 58 and politicas == 0
    for codigo, *valores in filas:
        obtenido = [v.isoformat() if hasattr(v, "isoformat") else v for v in valores]
        assert obtenido == [semilla[codigo][c] for c in campos], codigo


@pytest.mark.postgres
def test_la_aplicacion_sigue_sin_poder_tocar_el_contacto_del_catalogo(personas, base_pg):
    from app.nucleo import db

    with db.transaccion(personas["admin_a"], pool=base_pg.pool) as conn:
        assert conn.execute("UPDATE traza.oferta SET contacto_telefono = '6020000000' WHERE codigo = 'OF-N01' RETURNING codigo").fetchall() == []


@pytest.mark.postgres
def test_en_la_base_una_oferta_anulada_no_cambia(personas, base_pg):
    """Lo hace cumplir traza.congelar_anulados(), común a toda tabla protegida."""
    from psycopg import errors

    from app.nucleo import db

    almacen = AlmacenPostgres(base_pg.pool)
    creada = _crear(almacen, personas["entidad_a"])
    with almacen.sesion(personas["entidad_a"]) as s:
        contrato.anular_oferta(s, creada["codigo"], "Se corrige el monto")
    for sentencia in ("UPDATE traza.oferta SET estado = 'cerrada' WHERE codigo = %s",
                      "UPDATE traza.oferta SET anulado_en = NULL, anulado_por = NULL, anulado_motivo = NULL WHERE codigo = %s"):
        with pytest.raises(errors.RestrictViolation):
            with db.transaccion(personas["entidad_a"], pool=base_pg.pool) as conn:
                conn.execute(sentencia, (creada["codigo"],))
