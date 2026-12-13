"""Políticas del registro propio del comerciante, de su toma por una entidad y del avance del entregador.

Corren en los dos backends. El comerciante crea lo suyo (beneficiario y negocio) en la
organización de registro ciudadano y lee su propio negocio. Ninguna entidad ve ese registro
por defecto: lo ve completo, sin poder escribirlo, solo mientras tenga una toma vigente (quién,
cuándo y por qué), y anular la toma se lo quita sin borrar nada. El entregador mueve el estado
de SUS entregas.
"""

from __future__ import annotations

import os
import uuid

import pytest

from app.nucleo.claims import Claims
from app.nucleo.datos.json_store import AlmacenJson
from app.nucleo.datos.postgres_store import AlmacenPostgres
from app.nucleo.datos.protocolo import Conflicto, NoEncontrado, Prohibido, RegistroAnulado, ValorInvalido

from .conftest import uid


@pytest.fixture(params=["json", pytest.param("postgres", marks=pytest.mark.postgres)])
def almacen(request):
    if request.param == "json":
        yield AlmacenJson()
    else:
        yield AlmacenPostgres(request.getfixturevalue("base_pg").pool)


def beneficiario(org: str, usuario: str | None, **extra):
    return {"organizacion_id": org, "usuario_id": usuario, "seudonimo_documento": os.urandom(32), "version_llave": 1, **extra}


@pytest.fixture
def nuevo(almacen, ids):
    """Un comerciante que se registra solo: su sesión lleva la organización de la Alcaldía, su registro no."""
    usuario = str(uuid.uuid4())
    claims = Claims(uuid.UUID(usuario), uuid.UUID(ids.org_a), "comerciante")
    with almacen.sesion(claims) as s:
        ciudadana = s.organizacion_ciudadana()
        b = s.repo("identidad").insertar("beneficiario", beneficiario(ciudadana, usuario))
        n = s.repo("registro").insertar("negocio", {
            "organizacion_id": ciudadana, "beneficiario_id": b["id"], "nombre": "Local propio (FICTICIO)", "zona_codigo": "CALI-001"})
        m = s.repo("identidad").insertar("usuario_organizacion", {
            "usuario_id": usuario, "organizacion_id": ciudadana, "rol": "comerciante", "nombre_visible": "Comerciante (FICTICIO)"})
    return {"claims": claims, "usuario": usuario, "ciudadana": ciudadana, "beneficiario": b["id"], "negocio": n["id"],
            "membresia": m["id"]}


def test_la_organizacion_ciudadana_es_la_misma_para_todas_las_sesiones(almacen, personas):
    vistas = set()
    for persona in ("entidad_a", "entidad_b", "comerciante_a", "entregador_a"):
        with almacen.sesion(personas[persona]) as s:
            vistas.add(s.organizacion_ciudadana())
    with almacen.sesion(Claims()) as s:
        vistas.add(s.organizacion_ciudadana())
    assert len(vistas) == 1 and None not in vistas


def test_el_comerciante_crea_su_registro_y_lo_lee(almacen, nuevo):
    with almacen.sesion(nuevo["claims"]) as s:
        b = s.repo("identidad").obtener("beneficiario", nuevo["beneficiario"])
        n = s.repo("registro").obtener("negocio", nuevo["negocio"])
        assert b["organizacion_id"] == nuevo["ciudadana"] and b["usuario_id"] == nuevo["usuario"]
        assert n["beneficiario_id"] == nuevo["beneficiario"]
        assert [f["id"] for f in s.repo("registro").listar("negocio")] == [nuevo["negocio"]]


def test_el_comerciante_no_registra_a_otro_ni_en_otra_organizacion(almacen, nuevo, ids):
    otro = str(uuid.uuid4())
    with almacen.sesion(nuevo["claims"]) as s:
        with pytest.raises(Prohibido):  # a nombre de otro usuario
            s.repo("identidad").insertar("beneficiario", beneficiario(nuevo["ciudadana"], otro))
        with pytest.raises(Prohibido):  # en la organización de la Alcaldía
            s.repo("identidad").insertar("beneficiario", beneficiario(ids.org_a, nuevo["usuario"]))
        with pytest.raises(Prohibido):  # sin usuario
            s.repo("identidad").insertar("beneficiario", beneficiario(nuevo["ciudadana"], None))
        with pytest.raises(Prohibido):  # un negocio de un beneficiario que no es suyo
            s.repo("registro").insertar("negocio", {
                "organizacion_id": nuevo["ciudadana"], "beneficiario_id": ids.juan, "nombre": "Ajeno (FICTICIO)"})
        with pytest.raises(Prohibido):  # un negocio suyo pero en la organización de la Alcaldía
            s.repo("registro").insertar("negocio", {
                "organizacion_id": ids.org_a, "beneficiario_id": nuevo["beneficiario"], "nombre": "Mal puesto (FICTICIO)"})


def test_el_comerciante_solo_se_da_membresia_de_comerciante_en_el_registro_ciudadano(almacen, nuevo, ids, personas):
    otro = str(uuid.uuid4())
    membresia = {"usuario_id": nuevo["usuario"], "organizacion_id": nuevo["ciudadana"], "rol": "comerciante", "nombre_visible": "X"}
    with almacen.sesion(nuevo["claims"]) as s:
        intentos = {
            "en la Alcaldía": {**membresia, "organizacion_id": ids.org_a},
            "para otra persona": {**membresia, "usuario_id": otro},
            "de administrador": {**membresia, "rol": "admin"},
            "de entidad": {**membresia, "rol": "entidad"},
        }
        for nombre, valores in intentos.items():
            with pytest.raises(Prohibido):
                s.repo("identidad").insertar("usuario_organizacion", valores)
    for claims in (personas["entregador_a"], Claims()):
        with almacen.sesion(claims) as s, pytest.raises(Prohibido):
            s.repo("identidad").insertar("usuario_organizacion", {
                **membresia, "usuario_id": str(claims.usuario_id or uuid.uuid4()), "organizacion_id": nuevo["ciudadana"]})
    with almacen.sesion(nuevo["claims"]) as s:  # la propia la ve; no la modifica ni la anula
        assert [m["id"] for m in s.repo("identidad").listar("usuario_organizacion")] == [nuevo["membresia"]]
        with pytest.raises(Prohibido):
            s.repo("identidad").anular("usuario_organizacion", nuevo["membresia"], "no quiero")


def test_el_comerciante_no_modifica_ni_anula_lo_registrado(almacen, nuevo):
    with almacen.sesion(nuevo["claims"]) as s:
        with pytest.raises(Prohibido):
            s.repo("identidad").actualizar("beneficiario", nuevo["beneficiario"], {"version_llave": 2})
        with pytest.raises(Prohibido):
            s.repo("registro").actualizar("negocio", nuevo["negocio"], {"nombre": "Otro nombre (FICTICIO)"})
        with pytest.raises(Prohibido):
            s.repo("registro").anular("negocio", nuevo["negocio"], "no lo quiero")


def test_un_comerciante_solo_escribe_siendo_comerciante(almacen, personas, ids):
    with almacen.sesion(personas["entregador_a"]) as s, pytest.raises(Prohibido):
        s.repo("identidad").insertar("beneficiario", beneficiario(s.organizacion_ciudadana(), str(personas["entregador_a"].usuario_id)))
    with almacen.sesion(Claims()) as s, pytest.raises(Prohibido):
        s.repo("identidad").insertar("beneficiario", beneficiario(s.organizacion_ciudadana(), str(uuid.uuid4())))


def tomar(almacen, claims, beneficiario, motivo="Figura en un archivo nuestro (FICTICIO)", **extra):
    """La toma como la hace una entidad: una fila a su nombre, con quién y por qué."""
    with almacen.sesion(claims) as s:
        return s.repo("identidad").insertar("toma_registro", {
            "beneficiario_id": beneficiario, "tomado_por": str(claims.usuario_id), "motivo": motivo, **extra})


@pytest.mark.parametrize("persona", ["entidad_a", "admin_a", "entidad_b"])
def test_ninguna_entidad_ve_un_registro_ciudadano_por_defecto(almacen, nuevo, personas, persona):
    with almacen.sesion(personas[persona]) as s:
        assert s.repo("identidad").obtener("beneficiario", nuevo["beneficiario"]) is None
        assert s.repo("registro").obtener("negocio", nuevo["negocio"]) is None
        assert nuevo["beneficiario"] not in {f["id"] for f in s.repo("identidad").listar("beneficiario")}
        assert nuevo["negocio"] not in {f["id"] for f in s.repo("registro").listar("negocio")}
        with pytest.raises(NoEncontrado):  # no se ve: tampoco se escribe
            s.repo("identidad").actualizar("beneficiario", nuevo["beneficiario"], {"version_llave": 2})
        with pytest.raises(Prohibido):  # ni crear a nombre de la organización ciudadana
            s.repo("identidad").insertar("beneficiario", beneficiario(nuevo["ciudadana"], None))


@pytest.mark.parametrize("persona", ["entidad_a", "admin_a"])
def test_la_entidad_que_toma_el_registro_lo_ve_completo_sin_poder_escribirlo(almacen, nuevo, personas, persona):
    toma = tomar(almacen, personas[persona], nuevo["beneficiario"], "La persona figura en nuestro padrón (FICTICIO)")
    assert toma["tomado_por"] == str(personas[persona].usuario_id) and toma["creado_en"] and toma["anulado_en"] is None
    with almacen.sesion(personas[persona]) as s:
        assert s.repo("identidad").obtener("beneficiario", nuevo["beneficiario"])["organizacion_id"] == nuevo["ciudadana"]
        assert nuevo["negocio"] in {f["id"] for f in s.repo("registro").listar("negocio")}
        assert [t["id"] for t in s.repo("identidad").listar("toma_registro")] == [toma["id"]]
        with pytest.raises(Prohibido):
            s.repo("identidad").actualizar("beneficiario", nuevo["beneficiario"], {"version_llave": 2})
        with pytest.raises(Prohibido):
            s.repo("registro").anular("negocio", nuevo["negocio"], "no es mío")
    # Las demás entidades siguen sin verlo, y no ven la toma de la primera.
    for otra in ("entidad_b",):
        with almacen.sesion(personas[otra]) as s:
            assert s.repo("identidad").obtener("beneficiario", nuevo["beneficiario"]) is None
            assert s.repo("registro").obtener("negocio", nuevo["negocio"]) is None
            assert nuevo["negocio"] not in {f["id"] for f in s.repo("registro").listar("negocio")}
            assert s.repo("identidad").listar("toma_registro", incluir_anuladas=True) != [toma]
            assert toma["id"] not in {t["id"] for t in s.repo("identidad").listar("toma_registro", incluir_anuladas=True)}
    # Tomar no cambia lo que ven el comerciante y los demás.
    with almacen.sesion(nuevo["claims"]) as s:
        assert s.repo("identidad").obtener("beneficiario", nuevo["beneficiario"]) is not None
    with almacen.sesion(personas["entregador_a"]) as s:
        assert s.repo("identidad").obtener("beneficiario", nuevo["beneficiario"]) is None


def test_la_toma_de_la_semilla_la_ve_solo_la_fundacion(almacen, personas, ids):
    with almacen.sesion(personas["entidad_b"]) as s:
        assert s.repo("identidad").obtener("beneficiario", ids.ciudadano1)["organizacion_id"] == ids.org_ciudadana
        assert [t["id"] for t in s.repo("identidad").listar("toma_registro")] == [ids.toma_fundacion]
        # Y la cuenta de ese comerciante es de la Fundación: una sola membresía vigente.
        propias = [m for m in s.repo("identidad").listar("usuario_organizacion") if m["rol"] == "comerciante"]
        assert [m["usuario_id"] for m in propias] == [uid("usuario/ciudadano1")]
    for persona in ("entidad_a", "admin_a"):
        with almacen.sesion(personas[persona]) as s:
            assert s.repo("identidad").obtener("beneficiario", ids.ciudadano1) is None
            assert s.repo("identidad").listar("toma_registro", incluir_anuladas=True) == []
    for ciudadano in (ids.ciudadano2, ids.ciudadano3):  # nadie los tomó
        with almacen.sesion(personas["entidad_b"]) as s:
            assert s.repo("identidad").obtener("beneficiario", ciudadano) is None


def membresias(almacen, claims, usuario: str, *, incluir_anuladas: bool = True):
    with almacen.sesion(claims) as s:
        return s.repo("identidad").listar("usuario_organizacion", filtros={"usuario_id": usuario}, incluir_anuladas=incluir_anuladas)


def tomar_con_membresia(almacen, claims, beneficiario, **extra):
    """La toma completa: la fila y el paso de la membresía, en la misma transacción."""
    with almacen.sesion(claims) as s:
        toma = s.repo("identidad").insertar("toma_registro", {
            "beneficiario_id": beneficiario, "tomado_por": str(claims.usuario_id), "motivo": "Lo conocemos (FICTICIO)", **extra})
        return toma, s.acceso().tomar_membresia(beneficiario)


def test_al_tomar_la_membresia_del_comerciante_pasa_a_la_entidad(almacen, nuevo, personas, ids):
    entidad = personas["entidad_a"]
    toma, movida = tomar_con_membresia(almacen, entidad, nuevo["beneficiario"])
    assert movida is True
    # Su membresía en el registro ciudadano queda anulada, con quién y por qué; la nueva es de la Alcaldía.
    por_estado = {m["organizacion_id"]: m for m in membresias(almacen, nuevo["claims"], nuevo["usuario"])}
    vieja, nueva = por_estado[nuevo["ciudadana"]], por_estado[ids.org_a]
    assert vieja["id"] == nuevo["membresia"] and vieja["anulado_en"] is not None
    assert vieja["anulado_por"] == str(entidad.usuario_id)
    assert vieja["anulado_motivo"] == "tomado por Alcaldía Ficticia de Cali (FICTICIO)"
    assert nueva["rol"] == "comerciante" and nueva["anulado_en"] is None and nueva["id"] != vieja["id"]
    assert nueva["nombre_visible"] == vieja["nombre_visible"]
    # Queda exactamente una vigente, y la Alcaldía la ve en su lista; ninguna otra entidad.
    assert [m["organizacion_id"] for m in membresias(almacen, nuevo["claims"], nuevo["usuario"], incluir_anuladas=False)] == [ids.org_a]
    with almacen.sesion(entidad) as s:
        assert nueva["id"] in {m["id"] for m in s.repo("identidad").listar("usuario_organizacion")}
    with almacen.sesion(personas["entidad_b"]) as s:
        assert nueva["id"] not in {m["id"] for m in s.repo("identidad").listar("usuario_organizacion", incluir_anuladas=True)}
    # Nada se borró: el beneficiario sigue en el registro ciudadano y la Alcaldía lo ve por la toma.
    with almacen.sesion(entidad) as s:
        assert s.repo("identidad").obtener("beneficiario", nuevo["beneficiario"])["organizacion_id"] == nuevo["ciudadana"]


def test_consulta_lee_lo_que_su_entidad_tomo_pero_no_toma_ni_anula(almacen, nuevo, personas, ids):
    consulta = Claims(uuid.uuid4(), uuid.UUID(ids.org_a), "consulta")
    with almacen.sesion(consulta) as s:
        assert s.repo("identidad").obtener("beneficiario", nuevo["beneficiario"]) is None
        with pytest.raises(Prohibido):  # leer no es operar: tampoco toma ni mueve cuentas
            s.repo("identidad").insertar("toma_registro", {
                "beneficiario_id": nuevo["beneficiario"], "tomado_por": str(consulta.usuario_id), "motivo": "veedor (FICTICIO)"})
        assert s.acceso().tomar_membresia(nuevo["beneficiario"]) is False
    toma = tomar(almacen, personas["entidad_a"], nuevo["beneficiario"])
    with almacen.sesion(consulta) as s:  # lo que la entidad tomó, el veedor lo lee
        assert s.repo("identidad").obtener("beneficiario", nuevo["beneficiario"]) is not None
        assert [t["id"] for t in s.repo("identidad").listar("toma_registro")] == [toma["id"]]
        assert s.acceso().tomar_membresia(nuevo["beneficiario"]) is False
        with pytest.raises(Prohibido):
            s.repo("identidad").anular("toma_registro", toma["id"], "veedor (FICTICIO)")


def test_el_paso_de_la_membresia_exige_una_toma_vigente_de_la_propia_entidad(almacen, nuevo, personas, ids):
    # Sin toma no se mueve nada, aunque la entidad lo pida.
    with almacen.sesion(personas["entidad_a"]) as s:
        assert s.acceso().tomar_membresia(nuevo["beneficiario"]) is False
    # Quien no es de una entidad tampoco.
    for claims in (nuevo["claims"], personas["entregador_a"], personas["comerciante_a"], Claims()):
        with almacen.sesion(claims) as s:
            assert s.acceso().tomar_membresia(nuevo["beneficiario"]) is False
    # Con la toma de otra entidad, la primera no puede mover la membresía por la que la otra tomó.
    tomar(almacen, personas["entidad_b"], nuevo["beneficiario"])
    with almacen.sesion(personas["entidad_a"]) as s:
        assert s.acceso().tomar_membresia(nuevo["beneficiario"]) is False
    assert [m["id"] for m in membresias(almacen, nuevo["claims"], nuevo["usuario"], incluir_anuladas=False)] == [nuevo["membresia"]]
    # Un beneficiario que no es del registro ciudadano no mueve ninguna membresía.
    tomar_ajeno = [(personas["entidad_a"], ids.juan), (personas["entidad_b"], ids.pedro)]
    for claims, beneficiario in tomar_ajeno:
        with almacen.sesion(claims) as s:
            assert s.acceso().tomar_membresia(beneficiario) is False
    assert [m["rol"] for m in membresias(almacen, personas["comerciante_a"], str(personas["comerciante_a"].usuario_id), incluir_anuladas=False)] == ["comerciante"]


def test_la_primera_entidad_que_toma_se_queda_con_la_cuenta_y_la_segunda_solo_gana_la_vista(almacen, nuevo, personas, ids):
    primera, movida_1 = tomar_con_membresia(almacen, personas["entidad_a"], nuevo["beneficiario"])
    segunda, movida_2 = tomar_con_membresia(almacen, personas["entidad_b"], nuevo["beneficiario"])
    assert movida_1 is True and movida_2 is False
    vigentes = membresias(almacen, nuevo["claims"], nuevo["usuario"], incluir_anuladas=False)
    assert [m["organizacion_id"] for m in vigentes] == [ids.org_a], "una sola membresía vigente, la de la primera"
    with almacen.sesion(personas["entidad_b"]) as s:
        assert s.repo("identidad").obtener("beneficiario", nuevo["beneficiario"]) is not None


def test_anular_la_toma_no_devuelve_la_membresia_ni_borra_nada(almacen, nuevo, personas, ids):
    toma, _ = tomar_con_membresia(almacen, personas["entidad_a"], nuevo["beneficiario"])
    with almacen.sesion(personas["entidad_a"]) as s:
        s.repo("identidad").anular("toma_registro", toma["id"], "ya no hace falta (FICTICIO)")
    todas = membresias(almacen, nuevo["claims"], nuevo["usuario"])
    assert len(todas) == 2 and sorted(m["anulado_en"] is None for m in todas) == [False, True]
    assert [m["organizacion_id"] for m in membresias(almacen, nuevo["claims"], nuevo["usuario"], incluir_anuladas=False)] == [ids.org_a]
    with almacen.sesion(personas["entidad_a"]) as s:  # sin toma, el registro vuelve a la reserva
        assert s.repo("identidad").obtener("beneficiario", nuevo["beneficiario"]) is None


def test_anular_la_toma_devuelve_el_registro_a_la_reserva_sin_borrar_nada(almacen, nuevo, personas):
    toma = tomar(almacen, personas["entidad_a"], nuevo["beneficiario"])
    with almacen.sesion(personas["admin_a"]) as s:  # otra persona de la misma entidad la anula
        anulada = s.repo("identidad").anular("toma_registro", toma["id"], "ya no hace falta (FICTICIO)")
    assert anulada["anulado_por"] == str(personas["admin_a"].usuario_id) and anulada["anulado_motivo"]
    assert anulada["anulado_en"] and anulada["tomado_por"] == str(personas["entidad_a"].usuario_id)
    with almacen.sesion(personas["entidad_a"]) as s:
        assert s.repo("identidad").obtener("beneficiario", nuevo["beneficiario"]) is None
        assert s.repo("registro").obtener("negocio", nuevo["negocio"]) is None
        assert s.repo("identidad").listar("toma_registro") == []
        assert [t["id"] for t in s.repo("identidad").listar("toma_registro", incluir_anuladas=True)] == [toma["id"]]
        with pytest.raises(RegistroAnulado):
            s.repo("identidad").anular("toma_registro", toma["id"], "otra vez")
    with almacen.sesion(nuevo["claims"]) as s:  # el registro sigue donde estaba
        assert s.repo("identidad").obtener("beneficiario", nuevo["beneficiario"]) is not None
    # Anulada la toma, la misma entidad puede tomarlo de nuevo, con otra toma.
    otra = tomar(almacen, personas["entidad_a"], nuevo["beneficiario"], "Lo vuelve a necesitar (FICTICIO)")
    assert otra["id"] != toma["id"]
    with almacen.sesion(personas["entidad_a"]) as s:
        assert s.repo("identidad").obtener("beneficiario", nuevo["beneficiario"]) is not None


def test_una_entidad_no_tiene_dos_tomas_vigentes_del_mismo_registro(almacen, nuevo, personas):
    tomar(almacen, personas["entidad_a"], nuevo["beneficiario"])
    with pytest.raises(Conflicto):
        tomar(almacen, personas["admin_a"], nuevo["beneficiario"])
    tomar(almacen, personas["entidad_b"], nuevo["beneficiario"])  # otra entidad sí puede tomarlo


def test_una_toma_solo_la_hace_una_entidad_a_su_nombre_y_sobre_un_registro_ciudadano(almacen, nuevo, personas, ids):
    entidad = personas["entidad_a"]
    intentos = {
        "el comerciante sobre su propio registro": (nuevo["claims"], {"beneficiario_id": nuevo["beneficiario"], "tomado_por": nuevo["usuario"]}),
        "un entregador": (personas["entregador_a"], {"beneficiario_id": nuevo["beneficiario"], "tomado_por": str(personas["entregador_a"].usuario_id)}),
        "sin sesión": (Claims(), {"beneficiario_id": nuevo["beneficiario"], "tomado_por": str(uuid.uuid4())}),
        "a nombre de otra persona": (entidad, {"beneficiario_id": nuevo["beneficiario"], "tomado_por": str(uuid.uuid4())}),
        "a nombre de otra entidad": (entidad, {"beneficiario_id": nuevo["beneficiario"], "tomado_por": str(entidad.usuario_id), "organizacion_id": ids.org_b}),
        "de alguien del padrón propio": (entidad, {"beneficiario_id": ids.juan, "tomado_por": str(entidad.usuario_id)}),
        "de alguien del padrón de otra entidad": (entidad, {"beneficiario_id": ids.pedro, "tomado_por": str(entidad.usuario_id)}),
        "de un registro que no existe": (entidad, {"beneficiario_id": str(uuid.uuid4()), "tomado_por": str(entidad.usuario_id)}),
    }
    for nombre, (claims, valores) in intentos.items():
        with almacen.sesion(claims) as s, pytest.raises(Prohibido, match="política"):
            s.repo("identidad").insertar(
                "toma_registro", {"organizacion_id": ids.org_a, "motivo": "intento (FICTICIO)", **valores})


def test_una_toma_no_se_edita_y_solo_la_anula_su_entidad(almacen, nuevo, personas):
    toma = tomar(almacen, personas["entidad_a"], nuevo["beneficiario"])
    with almacen.sesion(personas["entidad_a"]) as s:
        for cambios in ({"motivo": "otro motivo"}, {"tomado_por": str(uuid.uuid4())}, {"beneficiario_id": str(uuid.uuid4())}):
            with pytest.raises(ValorInvalido):
                s.repo("identidad").actualizar("toma_registro", toma["id"], cambios)
    with almacen.sesion(personas["entidad_b"]) as s:  # otra entidad no la ve, así que no la anula
        with pytest.raises(NoEncontrado):
            s.repo("identidad").anular("toma_registro", toma["id"], "intento ajeno")
    for claims in (nuevo["claims"], personas["entregador_a"], Claims()):
        with almacen.sesion(claims) as s:
            assert s.repo("identidad").listar("toma_registro", incluir_anuladas=True) == []
            with pytest.raises((NoEncontrado, Prohibido)):
                s.repo("identidad").anular("toma_registro", toma["id"], "intento ajeno")
    with almacen.sesion(personas["entidad_a"]) as s:
        assert s.repo("identidad").obtener("toma_registro", toma["id"])["anulado_en"] is None


def test_nadie_mas_ve_el_registro_de_un_comerciante(almacen, nuevo, personas):
    for persona in ("comerciante_a", "entregador_a", "entregador_b"):
        with almacen.sesion(personas[persona]) as s:
            assert s.repo("identidad").obtener("beneficiario", nuevo["beneficiario"]) is None, persona
            assert s.repo("registro").obtener("negocio", nuevo["negocio"]) is None, persona
    with almacen.sesion(Claims()) as s:
        assert s.repo("identidad").obtener("beneficiario", nuevo["beneficiario"]) is None
    otro = Claims(uuid.uuid4(), nuevo["claims"].organizacion_id, "comerciante")
    with almacen.sesion(otro) as s:
        assert s.repo("registro").listar("negocio") == [] and s.repo("identidad").listar("beneficiario") == []


def test_el_comerciante_de_la_semilla_lee_su_propio_negocio_y_ninguno_mas(almacen, personas, ids):
    with almacen.sesion(personas["comerciante_a"]) as s:
        propios = s.repo("registro").listar("negocio")
        assert [f["id"] for f in propios] == [ids.negocios[ids.juan]]
        assert s.repo("registro").obtener("negocio", ids.negocios[ids.marta]) is None


# ------------------------------------------------------------------ el entregador

def cambiar(almacen, claims, entrega, **cambios):
    with almacen.sesion(claims) as s:
        return s.repo("entregas").actualizar("entrega", entrega, cambios)


def test_el_entregador_avanza_el_estado_de_su_entrega(almacen, personas, ids):
    entrega = ids.entregas[ids.juan]  # asignada a Entregador Uno
    assert cambiar(almacen, personas["entregador_a"], entrega, estado="en_camino")["estado"] == "en_camino"
    assert cambiar(almacen, personas["entregador_a"], entrega, estado="reportada")["estado"] == "reportada"
    with almacen.sesion(personas["entidad_a"]) as s:
        assert s.repo("entregas").obtener("entrega", entrega)["estado"] == "reportada"


def test_el_entregador_no_salta_estados_ni_confirma(almacen, personas, ids):
    entrega = ids.entregas[ids.juan]
    for estado in ("confirmada", "observada", "reportada", "programada"):  # desde asignada solo se va a en_camino
        with pytest.raises(Prohibido):
            cambiar(almacen, personas["entregador_a"], entrega, estado=estado)
    cambiar(almacen, personas["entregador_a"], entrega, estado="en_camino")
    for estado in ("confirmada", "asignada"):
        with pytest.raises(Prohibido):
            cambiar(almacen, personas["entregador_a"], entrega, estado=estado)


def test_el_entregador_no_cambia_otra_columna_ni_anula(almacen, personas, ids):
    entrega = ids.entregas[ids.juan]
    with pytest.raises(Prohibido):  # reasignarse la entrega a otro
        cambiar(almacen, personas["entregador_a"], entrega, entregador_id=ids.entregador_de("a2"))
    with pytest.raises(Prohibido):
        cambiar(almacen, personas["entregador_a"], entrega, beneficiario_id=ids.marta)
    with pytest.raises(Prohibido):
        cambiar(almacen, personas["entregador_a"], entrega, estado="en_camino", entregador_id=ids.entregador_de("a2"))
    with almacen.sesion(personas["entregador_a"]) as s, pytest.raises(Prohibido):
        s.repo("entregas").anular("entrega", entrega, "no quiero entregarla")


def test_el_entregador_no_toca_entregas_ajenas(almacen, personas, ids):
    ajena = ids.entrega("a2", "z1-08")  # asignada a Dos
    with almacen.sesion(personas["entregador_a"]) as s:
        assert s.repo("entregas").obtener("entrega", ajena) is None
    with pytest.raises(NoEncontrado):
        cambiar(almacen, personas["entregador_a"], ajena, estado="en_camino")
    with pytest.raises(NoEncontrado):
        cambiar(almacen, personas["entregador_b"], ids.entregas[ids.juan], estado="en_camino")


def test_ni_el_comerciante_ni_sin_claims_actualizan_entregas(almacen, personas, ids):
    for claims in (personas["comerciante_a"], Claims()):
        with pytest.raises((NoEncontrado, Prohibido)):
            cambiar(almacen, claims, ids.entregas[ids.juan], estado="en_camino")
