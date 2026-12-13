"""Identidad y registro simulados: lo que otros carriles pueden esperar hasta que lleguen los reales."""

from __future__ import annotations

import base64
import json
from uuid import UUID

import pytest

from app.modulos.identidad import contrato as identidad
from app.modulos.registro import contrato as registro
from app.nucleo import datos, eventos, seudonimo
from app.nucleo.datos.protocolo import Conflicto, NoEncontrado, Prohibido, ValorInvalido

pytestmark = pytest.mark.usefixtures("llaves_de_ejemplo")


# ------------------------------------------------------------------ identidad

def test_crear_beneficiario_guarda_seudonimo_y_contacto_cifrado_y_publica_el_evento(personas):
    recibidos = []
    eventos.suscribir(eventos.BeneficiarioRegistrado, lambda e, s: recibidos.append(e))
    with datos.sesion(personas["entidad_a"]) as s:
        fila = identidad.crear_beneficiario(
            s, tipo_documento="CC", numero_documento="1.000.000.777",
            contacto={"nombre": "Persona Nueva (FICTICIO)", "telefono": "3000000777"},
        )
        assert fila["organizacion_id"] == str(personas["entidad_a"].organizacion_id)
        assert base64.b64decode(fila["seudonimo_documento"]) == seudonimo.seudonimo_documento("CC", "1000000777")[0]
        contacto = seudonimo.descifrar_campo(
            base64.b64decode(fila["contacto_cifrado"]), tabla="beneficiario", campo="contacto_cifrado", id_fila=fila["id"]
        )
        assert json.loads(contacto)["telefono"] == "3000000777"
        assert "1000000777" not in json.dumps(fila) and "3000000777" not in json.dumps(fila)
        encontrado = identidad.buscar_beneficiario_por_documento(s, "CC", "1000000777")
        assert encontrado is not None and encontrado["id"] == fila["id"]
    assert [(e.beneficiario_id, e.organizacion_id) for e in recibidos] == [(UUID(fila["id"]), personas["entidad_a"].organizacion_id)]


def test_crear_dos_veces_la_misma_persona_es_un_conflicto(personas):
    with datos.sesion(personas["entidad_a"]) as s:
        with pytest.raises(Conflicto):
            identidad.crear_beneficiario(s, tipo_documento="CC", numero_documento="1000000001", contacto={"telefono": "3"})


def test_buscar_por_documento_solo_ve_el_padron_de_la_organizacion(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        juan = identidad.buscar_beneficiario_por_documento(s, "CC", "1000000001")
        assert juan is not None and juan["id"] == ids.juan
        assert identidad.buscar_beneficiario_por_documento(s, "CC", "1000000003") is None  # Pedro es de la Fundación
        assert identidad.buscar_beneficiario_por_documento(s, "CC", "1000000555") is None
    with datos.sesion(personas["entidad_b"]) as s:
        assert identidad.buscar_beneficiario_por_documento(s, "CC", "1000000001") is None


def test_listar_y_obtener_beneficiarios_respetan_la_organizacion(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        assert len(identidad.listar_beneficiarios(s)) == 35
        assert identidad.obtener_beneficiario(s, ids.pedro) is None
        assert identidad.obtener_beneficiario(s, "no-es-un-uuid") is None
        assert identidad.obtener_beneficiario(s, ids.juan)["id"] == ids.juan
    with datos.sesion(personas["comerciante_a"]) as s:
        assert [f["id"] for f in identidad.listar_beneficiarios(s)] == [ids.juan]


def test_rol_en_organizacion(personas, ids):
    entregador = personas["entregador_a"]
    with datos.sesion(personas["entidad_a"]) as s:
        assert identidad.rol_en_organizacion(s, entregador.usuario_id, UUID(ids.org_a)) == "entregador"
        assert identidad.rol_en_organizacion(s, entregador.usuario_id, UUID(ids.org_b)) is None
    with datos.sesion(personas["entidad_b"]) as s:  # otra organización no ve los usuarios de la Alcaldía
        assert identidad.rol_en_organizacion(s, entregador.usuario_id, UUID(ids.org_a)) is None


def test_el_qr_vigente_resuelve_al_beneficiario_y_es_el_mismo_siempre(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        codigo = identidad.qr_vigente(s, UUID(ids.juan))
        assert codigo == identidad.qr_vigente(s, UUID(ids.juan))
        assert identidad.qr_vigente(s, UUID(ids.marta)) != codigo
        assert identidad.resolver_qr(s, codigo) == UUID(ids.juan)


def test_emitir_un_qr_nuevo_invalida_el_anterior(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        viejo = identidad.qr_vigente(s, UUID(ids.juan))
        nuevo = identidad.emitir_qr(s, UUID(ids.juan))
        assert nuevo != viejo
        assert identidad.resolver_qr(s, viejo) is None
        assert identidad.resolver_qr(s, nuevo) == UUID(ids.juan)
        assert identidad.qr_vigente(s, UUID(ids.juan)) == nuevo


def test_revocar_un_qr_lo_deja_sin_efecto_pero_exige_motivo(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        codigo = identidad.qr_vigente(s, UUID(ids.juan))
        with pytest.raises(ValorInvalido):
            identidad.revocar_qr(s, UUID(ids.juan), "  ")
        identidad.revocar_qr(s, UUID(ids.juan), "celular perdido (FICTICIO)")
        assert identidad.resolver_qr(s, codigo) is None
        assert identidad.qr_vigente(s, UUID(ids.juan)) is None


def test_un_qr_inventado_o_alterado_no_resuelve(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        codigo = identidad.qr_vigente(s, UUID(ids.juan))
        alterado = codigo[:-1] + ("A" if codigo[-1] != "A" else "B")
        for malo in (alterado, "", "QRS-", "QRS-AAAA", "cualquier cosa", codigo.replace("QRS-", "XXX-")):
            assert identidad.resolver_qr(s, malo) is None


def test_el_qr_de_otra_organizacion_no_resuelve_para_una_entidad_y_el_entregador_no_ve_el_padron(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        codigo_juan = identidad.qr_vigente(s, UUID(ids.juan))
    with datos.sesion(personas["entidad_b"]) as s:
        assert identidad.resolver_qr(s, codigo_juan) is None
        with pytest.raises(NoEncontrado):
            identidad.qr_vigente(s, UUID(ids.juan))
    with datos.sesion(personas["entregador_a"]) as s:  # escanea sin ver el padrón
        assert identidad.resolver_qr(s, codigo_juan) == UUID(ids.juan)
        with pytest.raises(NoEncontrado):
            identidad.qr_vigente(s, UUID(ids.juan))
        with pytest.raises(NoEncontrado):
            identidad.emitir_qr(s, UUID(ids.juan))


def test_un_comerciante_solo_emite_el_qr_de_su_propio_beneficiario(personas, ids):
    with datos.sesion(personas["comerciante_a"]) as s:
        assert identidad.emitir_qr(s, UUID(ids.juan))
        with pytest.raises(NoEncontrado):
            identidad.emitir_qr(s, UUID(ids.marta))


# ------------------------------------------------------------------- registro

def test_registrar_negocio_asigna_la_zona_a_partir_de_la_ubicacion(personas, ids, semilla):
    centro_tres = next(f for f in semilla["negocio"] if f["zona_codigo"] == "CALI-003")["ubicacion"]
    with datos.sesion(personas["entidad_a"]) as s:
        nuevo = registro.registrar_negocio(
            s, beneficiario_id=UUID(ids.juan), nombre="Local nuevo (FICTICIO)", actividad="tienda", ubicacion=centro_tres,
        )
        assert nuevo["zona_codigo"] == "CALI-003" and nuevo["beneficiario_id"] == ids.juan
        assert nuevo in registro.listar_negocios(s, UUID(ids.juan))


def test_un_punto_fuera_de_la_malla_queda_sin_zona(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        fuera = registro.registrar_negocio(
            s, beneficiario_id=UUID(ids.juan), nombre="Local lejano (FICTICIO)",
            ubicacion={"type": "Point", "coordinates": [-75.0, 4.5]},
        )
        sin_ubicacion = registro.registrar_negocio(s, beneficiario_id=UUID(ids.juan), nombre="Local sin punto (FICTICIO)")
    assert fuera["zona_codigo"] is None and sin_ubicacion["zona_codigo"] is None and sin_ubicacion["ubicacion"] is None


def test_la_zona_que_asigna_la_simulacion_coincide_con_la_de_todos_los_negocios_de_la_semilla(personas, ids, semilla):
    with datos.sesion(personas["entidad_a"]) as s:
        for negocio in semilla["negocio"]:
            if negocio["organizacion_id"] != ids.org_a:
                continue
            copia = registro.registrar_negocio(
                s, beneficiario_id=UUID(negocio["beneficiario_id"]), nombre="Copia (FICTICIO)", ubicacion=negocio["ubicacion"]
            )
            assert copia["zona_codigo"] == negocio["zona_codigo"], negocio["nombre"]


def test_conteos_por_zona_cuenta_personas_distintas_y_solo_de_la_organizacion(personas):
    with datos.sesion(personas["entidad_a"]) as s:
        assert registro.conteos_por_zona(s) == {
            "CALI-001": 12, "CALI-002": 7, "CALI-003": 11, "CALI-004": 3, "CALI-005": 2,
        }  # CALI-005: cinco negocios de una persona cuentan 1
    with datos.sesion(personas["entidad_b"]) as s:  # su padrón, más el registro ciudadano que tomó (CALI-002)
        assert registro.conteos_por_zona(s) == {"CALI-002": 1, "CALI-003": 3}
    with datos.sesion(personas["entregador_a"]) as s:  # no ve negocios
        assert registro.conteos_por_zona(s) == {}


def test_listar_negocios_no_trae_los_de_otra_organizacion(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        assert registro.listar_negocios(s, UUID(ids.pedro)) == []
        assert len(registro.listar_negocios(s, UUID(ids.b("z5-01")))) == 5


# --------------------------------------------------------- registro propio del comerciante

def test_un_comerciante_sin_organizacion_en_su_sesion_se_registra_en_el_registro_ciudadano(personas, ids):
    from uuid import uuid4

    from app.nucleo.claims import Claims

    sin_organizacion = Claims(uuid4(), None, "comerciante")
    with datos.sesion(sin_organizacion) as s:
        creado = registro.registrar_comerciante(
            s, tipo_documento="CC", numero_documento="FICTICIO321", contacto={"telefono": "3000000321"},
            negocio={"nombre": "Local sin organización (FICTICIO)", "ubicacion": {"type": "Point", "coordinates": [-76.5309, 3.4512]}},
            acepta_tratamiento=True)
        ciudadana = s.organizacion_ciudadana()
    assert creado["organizacion_id"] == ciudadana and creado["zona_codigo"] == "CALI-001"
    with datos.sesion(personas["entidad_b"]) as s:  # ninguna entidad lo ve hasta que lo toma
        assert identidad.obtener_beneficiario(s, UUID(creado["beneficiario_id"])) is None
        identidad.tomar_registro(s, UUID(creado["beneficiario_id"]), "Figura en un archivo de la Fundación (FICTICIO)")
        assert identidad.obtener_beneficiario(s, UUID(creado["beneficiario_id"])) is not None


def test_el_comerciante_no_registra_a_nombre_de_otro_ni_sin_aceptar_el_aviso(personas, ids):
    from uuid import uuid4

    from app.nucleo.claims import Claims

    juan = Claims(uuid4(), UUID(ids.org_a), "comerciante")
    with datos.sesion(juan) as s:
        with pytest.raises(Prohibido):
            identidad.crear_beneficiario(s, tipo_documento="CC", numero_documento="FICTICIO322",
                                         contacto={"telefono": "3"}, usuario_id=uuid4())
        with pytest.raises(ValorInvalido):
            registro.registrar_comerciante(s, tipo_documento="CC", numero_documento="FICTICIO322", contacto={"telefono": "3"},
                                           negocio={"nombre": "Local (FICTICIO)"}, acepta_tratamiento=False)
        assert registro.conteos_por_zona(s) == {}, "no quedó nada a medias"
    with datos.sesion(personas["entidad_a"]) as s, pytest.raises(Prohibido):  # una entidad no usa el registro propio
        registro.registrar_comerciante(s, tipo_documento="CC", numero_documento="FICTICIO323", contacto={"telefono": "3"},
                                       negocio={"nombre": "Local (FICTICIO)"}, acepta_tratamiento=True)


# ------------------------------------------------- toma de registros ciudadanos

def ciudadano(numero: str):
    """Un comerciante que se registra por su cuenta: su registro queda en el registro ciudadano."""
    from uuid import uuid4

    from app.nucleo.claims import Claims

    claims = Claims(uuid4(), None, "comerciante")
    with datos.sesion(claims) as s:
        creado = registro.registrar_comerciante(
            s, tipo_documento="CC", numero_documento=numero, contacto={"telefono": "3000000500"},
            negocio={"nombre": "Local propio (FICTICIO)", "ubicacion": {"type": "Point", "coordinates": [-76.5309, 3.4512]}},
            acepta_tratamiento=True)
    return creado, claims


def test_tomar_un_registro_ciudadano_deja_quien_cuando_y_por_que_y_solo_esa_entidad_lo_ve(personas):
    from app.modulos.auditoria import contrato as auditoria

    creado, _ = ciudadano("FICTICIO501")
    b = UUID(creado["beneficiario_id"])
    with datos.sesion(personas["entidad_a"]) as s:
        assert identidad.obtener_beneficiario(s, b) is None
        toma = identidad.tomar_registro(s, b, "  Figura en el censo de la Alcaldía (FICTICIO)  ")
        assert toma["tomado_por"] == str(personas["entidad_a"].usuario_id)
        assert toma["motivo"] == "Figura en el censo de la Alcaldía (FICTICIO)"
        assert toma["creado_en"] and toma["anulado_en"] is None
        assert toma["beneficiario_id"] == creado["beneficiario_id"]
        assert toma["organizacion_id"] == str(personas["entidad_a"].organizacion_id)
        assert identidad.obtener_beneficiario(s, b)["id"] == creado["beneficiario_id"]
        assert creado["beneficiario_id"] in {f["id"] for f in identidad.listar_beneficiarios(s)}
        assert creado["negocio_id"] in {n["id"] for n in registro.listar_negocios(s, b)}
        assert [t["id"] for t in identidad.listar_tomas(s)] == [toma["id"]]
    with datos.sesion(personas["entidad_b"]) as s:  # otra entidad no lo ve ni ve la toma
        assert identidad.obtener_beneficiario(s, b) is None
        assert toma["id"] not in {t["id"] for t in identidad.listar_tomas(s, incluir_anuladas=True)}
    with datos.sesion(personas["admin_a"]) as s:  # queda en la auditoría, con quién y por qué
        hechos = [h for h in auditoria.consultar(s) if h["accion"] == "registro.tomar" and h["entidad_id"] == creado["beneficiario_id"]]
    assert len(hechos) == 1 and hechos[0]["usuario_id"] == str(personas["entidad_a"].usuario_id)
    assert hechos[0]["detalle"]["motivo"] == toma["motivo"] and hechos[0]["detalle"]["toma_id"] == toma["id"]


def test_solo_una_persona_de_la_entidad_toma_un_registro_y_con_motivo(personas, ids):
    creado, claims = ciudadano("FICTICIO502")
    b = UUID(creado["beneficiario_id"])
    for sesion in (claims, personas["entregador_a"], personas["comerciante_a"]):
        with datos.sesion(sesion) as s, pytest.raises(Prohibido):
            identidad.tomar_registro(s, b, "quiero verlo")
    from app.nucleo.claims import Claims

    with datos.sesion(Claims()) as s, pytest.raises(Prohibido):
        identidad.tomar_registro(s, b, "quiero verlo")
    with datos.sesion(personas["entidad_a"]) as s:
        for vacio in ("", "   ", None):
            with pytest.raises(ValorInvalido):
                identidad.tomar_registro(s, b, vacio)
        assert identidad.listar_tomas(s) == []


def test_no_se_toma_lo_que_no_es_un_registro_ciudadano_y_no_se_distingue_de_lo_que_no_existe(personas, ids):
    from uuid import uuid4

    with datos.sesion(personas["entidad_a"]) as s:
        for ajeno in (UUID(ids.juan), UUID(ids.pedro), uuid4()):  # su propio padrón, el de otra entidad, uno inexistente
            with pytest.raises(NoEncontrado):
                identidad.tomar_registro(s, ajeno, "intento (FICTICIO)")
        assert identidad.listar_tomas(s) == []


def test_una_entidad_no_toma_dos_veces_el_mismo_registro_pero_otra_si_puede(personas):
    creado, _ = ciudadano("FICTICIO503")
    b = UUID(creado["beneficiario_id"])
    with datos.sesion(personas["entidad_a"]) as s:
        identidad.tomar_registro(s, b, "primera toma (FICTICIO)")
        with pytest.raises(Conflicto):
            identidad.tomar_registro(s, b, "segunda toma (FICTICIO)")
    with datos.sesion(personas["entidad_b"]) as s:
        assert identidad.tomar_registro(s, b, "la Fundación también lo conoce (FICTICIO)")["organizacion_id"] == str(personas["entidad_b"].organizacion_id)


def test_anular_la_toma_quita_la_vista_deja_el_rastro_y_no_borra_nada(personas):
    from app.modulos.auditoria import contrato as auditoria

    creado, claims = ciudadano("FICTICIO504")
    b = UUID(creado["beneficiario_id"])
    with datos.sesion(personas["entidad_a"]) as s:
        toma = identidad.tomar_registro(s, b, "Figura en el censo (FICTICIO)")
    with datos.sesion(personas["entidad_b"]) as s:  # otra entidad no la ve: no la puede anular
        with pytest.raises(NoEncontrado):
            identidad.anular_toma(s, UUID(toma["id"]), "intento ajeno")
    for sesion in (claims, personas["entregador_a"]):
        with datos.sesion(sesion) as s, pytest.raises(Prohibido):
            identidad.anular_toma(s, UUID(toma["id"]), "intento ajeno")
    with datos.sesion(personas["admin_a"]) as s:  # otra persona de la misma entidad
        with pytest.raises(ValorInvalido):
            identidad.anular_toma(s, UUID(toma["id"]), "  ")
        anulada = identidad.anular_toma(s, UUID(toma["id"]), "ya no hace falta (FICTICIO)")
        assert anulada["anulado_por"] == str(personas["admin_a"].usuario_id) and anulada["anulado_motivo"] == "ya no hace falta (FICTICIO)"
        assert anulada["anulado_en"] and anulada["tomado_por"] == toma["tomado_por"] and anulada["motivo"] == toma["motivo"]
        assert identidad.obtener_beneficiario(s, b) is None
        assert identidad.listar_tomas(s) == []
        assert [t["id"] for t in identidad.listar_tomas(s, incluir_anuladas=True)] == [toma["id"]]
        with pytest.raises(Conflicto):
            identidad.anular_toma(s, UUID(toma["id"]), "otra vez")
        hechos = [h["accion"] for h in auditoria.consultar(s) if h["entidad_id"] == creado["beneficiario_id"]]
    assert "registro.tomar" in hechos and "registro.soltar" in hechos
    with datos.sesion(claims) as s:  # el registro del comerciante sigue ahí
        assert identidad.obtener_beneficiario(s, b) is not None
    with datos.sesion(personas["entidad_a"]) as s:  # y la entidad puede tomarlo otra vez, con otra toma
        assert identidad.tomar_registro(s, b, "Vuelve a figurar en el censo (FICTICIO)")["id"] != toma["id"]
