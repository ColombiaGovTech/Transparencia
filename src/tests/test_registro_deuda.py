"""Deuda del registro web (issue #43, sección "Registro web (#13, PR #39)").

Cada prueba lleva el punto de la deuda que cierra. Las de recorrido completo usan los contratos reales
(identidad, registro) y corren contra los dos backends con el entorno de `test_sesion.py`: JSON y PostgreSQL
(esta se salta si no hay base). Todo es ficticio.
"""

from __future__ import annotations

import base64
import json
import re
import threading
import time
import uuid
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.modulos.identidad import contrato as identidad
from app.modulos.registro import catalogos, motor, rutas, seguridad
from app.modulos.registro import contrato as registro_contrato
from app.modulos.registro.borradores import BorradoresDelServidor, es_identificador
from app.nucleo import credenciales, datos, seudonimo
from app.nucleo.claims import ROL_COMERCIANTE, Claims
from app.nucleo.datos.protocolo import NoEncontrado

from . import test_sesion
from .test_registro import (
    _enviar_form,
    _extraer_oculto,
    _extraer_todos_ocultos,
    _formulario_valido,
    _pares_desde_dict,
)

# La API sobre JSON y sobre PostgreSQL: la misma fixture de test_sesion.
entorno = test_sesion.entorno

RUTA = "/api/registro/web"
CLAVE = "482915"
LIMITADOR_DE_ORIGEN = rutas.obtener_contexto_web().limitador  # el que trae el módulo, antes de que una prueba lo cambie


# ------------------------------------------------------------------ apoyo

@pytest.fixture(autouse=True)
def contexto_limpio():
    """Cada prueba arranca con límite, borradores y confirmaciones propios (el contexto web es global)."""
    ctx = rutas.obtener_contexto_web()
    guardado = (ctx.limitador, ctx.idempotencia, ctx.borradores, ctx.adaptadores, ctx.abrir_sesion)
    ctx.limitador = seguridad.LimitadorFrecuencia(limite=rutas.LIMITE_ENVIOS_POR_MINUTO, ventana_segundos=60)
    ctx.idempotencia = motor.RegistroIdempotencia()
    ctx.borradores = BorradoresDelServidor()
    ctx.adaptadores = motor.AdaptadoresRegistro()
    ctx.abrir_sesion = datos.sesion
    yield ctx
    ctx.limitador, ctx.idempotencia, ctx.borradores, ctx.adaptadores, ctx.abrir_sesion = guardado


@pytest.fixture
def identidades_de_registro(monkeypatch):
    """Las identidades de registro propio que fijó el servidor, para leer después lo que guardaron."""
    emitidas: list[Claims] = []
    original = motor.claims_de_registro_propio

    def espia() -> Claims:
        claims = original()
        emitidas.append(claims)
        return claims

    monkeypatch.setattr(motor, "claims_de_registro_propio", espia)
    return emitidas


def cabeceras_simuladas(claims: Claims) -> dict[str, str]:
    return {
        "X-Traza-Usuario": str(claims.usuario_id),
        "X-Traza-Organizacion": str(claims.organizacion_id),
        "X-Traza-Rol": str(claims.rol),
    }


def resumen(api: TestClient, **cambios):
    """GET del formulario y POST del resumen. Devuelve (respuesta del resumen, ocultos)."""
    csrf = _extraer_oculto(api.get(f"{RUTA}").text, "csrf_token")
    r = _enviar_form(api, f"{RUTA}/resumen", [("csrf_token", csrf), *_pares_desde_dict(_formulario_valido(**cambios))])
    return r, _extraer_todos_ocultos(r.text)


def confirmar(api: TestClient, ocultos, **cabeceras):
    return _enviar_form(api, f"{RUTA}/confirmar", [*ocultos, ("acepta_tratamiento", "1")], **cabeceras)


def registrar(api: TestClient, **cambios):
    r_res, ocultos = resumen(api, **cambios)
    assert r_res.status_code == 200, r_res.text
    return confirmar(api, ocultos)


def codigo_qr(html_texto: str) -> str:
    encontrado = re.search(r'data-qr-codigo="([^"]+)"', html_texto)
    assert encontrado is not None, "la página no trae el código QR"
    return encontrado.group(1)


def leer_registro(claims: Claims):
    """Beneficiarios, negocios y membresías que ve la propia persona."""
    with datos.sesion(claims) as s:
        return (
            s.repo("identidad").listar("beneficiario"),
            s.repo("registro").listar("negocio"),
            s.repo("identidad").listar("usuario_organizacion"),
        )


def contacto_de(beneficiario) -> dict[str, str]:
    claro = seudonimo.descifrar_campo(
        base64.b64decode(beneficiario["contacto_cifrado"]),
        tabla="beneficiario", campo="contacto_cifrado", id_fila=beneficiario["id"],
    )
    return json.loads(claro)


# ------------------------------------------------------------------ 1. identidad solo desde claims_actuales

def test_en_production_las_cabeceras_de_identidad_no_dictan_quien_registra(escribir_config, personas, ids):
    """Punto 1: con la sesión simulada apagada (production) las cabeceras X-Traza-* no cambian a quién queda el registro."""
    escribir_config(environment="production", seguridad__sesion_simulada=False)
    entidad = personas["entidad_b"]  # la Fundación: si la cabecera mandara, el registro sería suyo
    with TestClient(crear_app(), base_url="https://api.arkoiot.com") as api:
        _, ocultos = resumen(api)
        r = confirmar(api, ocultos, **cabeceras_simuladas(entidad))
        assert r.status_code == 200, r.text
        qr = codigo_qr(r.text)
    with datos.sesion(entidad) as s:
        assert registro_contrato.resolver_qr(s, qr) is None, "la entidad de la cabecera no ve el registro"
    with datos.sesion(personas["admin_a"]) as s:
        assert registro_contrato.resolver_qr(s, qr) is None


def test_con_sesion_simulada_de_un_comerciante_nuevo_se_usan_esos_claims(ids, identidades_de_registro):
    """Punto 1: la sesión simulada (solo ficticia) pasa por `claims_actuales`; un comerciante sin registro la usa."""
    ctx = rutas.obtener_contexto_web()
    usados: list[Claims] = []
    ctx.abrir_sesion = lambda claims: (usados.append(claims), datos.sesion(claims))[1]
    nuevo = Claims(uuid.uuid4(), uuid.UUID(ids.org_ciudadana), ROL_COMERCIANTE)
    with TestClient(crear_app(), base_url="https://testserver") as api:
        _, ocultos = resumen(api)
        r = confirmar(api, ocultos, **cabeceras_simuladas(nuevo))
    assert r.status_code == 200, r.text
    assert usados and set(usados) == {nuevo}, "todo se hizo con los claims de la sesión"
    assert identidades_de_registro == []


@pytest.mark.parametrize("quien", ["entidad_a", "admin_a", "entregador_a"])
def test_una_sesion_de_entidad_o_entregador_no_usa_el_formulario(quien, personas, contexto_limpio, identidades_de_registro):
    """H3: con sesión simulada de entidad, administrador o entregador, el formulario responde 403 y no guarda nada."""
    cabeceras = cabeceras_simuladas(personas[quien])
    with TestClient(crear_app(), base_url="https://testserver") as api:
        r = api.get(RUTA, headers=cabeceras)
        assert r.status_code == 403 and rutas.MENSAJE_USE_PORTAL in r.text
        assert "<form" not in r.text and seguridad.COOKIE_FORMULARIO not in r.headers.get("set-cookie", "")
        # Aunque el formulario se haya abierto sin sesión, el envío con sesión de entidad se rechaza.
        _, ocultos = resumen(api)
        assert _enviar_form(api, f"{RUTA}/resumen", [*ocultos], **cabeceras).status_code == 403
        r = confirmar(api, ocultos, **cabeceras)
        assert r.status_code == 403 and rutas.MENSAJE_USE_PORTAL in r.text
        assert identidades_de_registro == []
        assert len(contexto_limpio.idempotencia) == 0


def test_un_comerciante_con_registro_no_crea_un_segundo(personas, ids, contexto_limpio, identidades_de_registro):
    """H3: un segundo beneficiario le rompería el enlace de acceso; el formulario responde 403."""
    juan = personas["comerciante_a"]
    with TestClient(crear_app(), base_url="https://testserver") as api:
        r = api.get(RUTA, headers=cabeceras_simuladas(juan))
        assert r.status_code == 403 and rutas.MENSAJE_YA_REGISTRADO in r.text and "<form" not in r.text
        _, ocultos = resumen(api)
        r = confirmar(api, ocultos, **cabeceras_simuladas(juan))
        assert r.status_code == 403 and rutas.MENSAJE_YA_REGISTRADO in r.text
    with datos.sesion(juan) as s:
        assert len(identidad.listar_beneficiarios(s)) == 1
    assert identidades_de_registro == []


def test_con_sesion_real_de_entidad_o_comerciante_con_registro_el_formulario_responde_403(entorno, contexto_limpio):
    """H3 con la sesión real del núcleo (cookie), en los dos backends."""
    api = entorno.api
    for usuario, mensaje in (
        (test_sesion.ANALISTA_A, rutas.MENSAJE_USE_PORTAL),
        (test_sesion.COMERCIANTE, rutas.MENSAJE_YA_REGISTRADO),
    ):
        api.cookies.clear()
        assert test_sesion.entrar(api, usuario).status_code == 200
        r = api.get(RUTA)
        assert r.status_code == 403 and mensaje in r.text and "<form" not in r.text
    assert len(contexto_limpio.borradores) == 0


def test_una_cookie_de_sesion_invalida_es_lo_mismo_que_no_tenerla(escribir_config, identidades_de_registro):
    with TestClient(crear_app(), base_url="https://testserver") as api:
        api.cookies.set("__Host-traza-sesion", "v1.cookie-que-no-existe")
        r = registrar(api)
    assert r.status_code == 200 and len(identidades_de_registro) == 1


def test_la_ruta_no_lee_cabeceras_de_identidad_por_su_cuenta():
    """Punto 1: ninguna lectura directa de X-Traza-* queda en las rutas del módulo."""
    import inspect

    assert "x-traza" not in inspect.getsource(rutas).lower()


# ------------------------------------------------------------------ 2. registro propio sin entidad

def test_el_registro_propio_queda_en_el_registro_ciudadano_y_ninguna_entidad_lo_ve(
    entorno, personas, ids, identidades_de_registro
):
    """Punto 2: sin sesión ni cabeceras el registro entra al registro ciudadano, con membresía, y las entidades no lo ven."""
    r = registrar(entorno.api)
    assert r.status_code == 200, r.text
    assert "Registro confirmado" in r.text and "CALI-001" in r.text
    qr = codigo_qr(r.text)

    assert len(identidades_de_registro) == 1
    quien = identidades_de_registro[0]
    assert quien.rol == ROL_COMERCIANTE and str(quien.organizacion_id) == ids.org_ciudadana
    beneficiarios, negocios, membresias = leer_registro(quien)
    assert len(beneficiarios) == 1 and len(negocios) == 1
    beneficiario, negocio = beneficiarios[0], negocios[0]
    assert beneficiario["organizacion_id"] == ids.org_ciudadana == negocio["organizacion_id"]
    assert beneficiario["usuario_id"] == str(quien.usuario_id)
    assert negocio["beneficiario_id"] == beneficiario["id"] and negocio["zona_codigo"] == "CALI-001"
    assert [(m["organizacion_id"], m["rol"], m["nombre_visible"]) for m in membresias] == [
        (ids.org_ciudadana, "comerciante", "Comerciante del registro ciudadano")
    ]
    assert "María" not in json.dumps(membresias), "el nombre de la persona va solo en su contacto cifrado"

    # Ninguna entidad lo ve por defecto, ni resuelve su QR; el comerciante ve su QR vigente real (#24).
    for entidad in ("entidad_a", "entidad_b"):
        with datos.sesion(personas[entidad]) as s:
            assert beneficiario["id"] not in {b["id"] for b in s.repo("identidad").listar("beneficiario")}
            assert registro_contrato.resolver_qr(s, qr) is None
    with datos.sesion(quien) as s:
        assert registro_contrato.qr_vigente(s, uuid.UUID(beneficiario["id"])) == qr


def test_el_contacto_guardado_usa_las_credenciales_y_el_indice_del_nucleo(entorno, identidades_de_registro):
    """Punto 5: el hash de la clave es el de `nucleo.credenciales` y el índice del teléfono, el de `nucleo.seudonimo`."""
    assert registrar(entorno.api).status_code == 200
    beneficiarios, _, _ = leer_registro(identidades_de_registro[0])
    contacto = contacto_de(beneficiarios[0])
    assert contacto["telefono"] == "+573123456789"
    assert contacto["clave_hash"].startswith("scrypt$v1$")
    assert CLAVE not in json.dumps(contacto)
    assert credenciales.verificar_clave(CLAVE, contacto["clave_hash"])
    assert not credenciales.verificar_clave("482916", contacto["clave_hash"])
    indice, version = seudonimo.indice_ciego("telefono", "3123456789")
    assert contacto["telefono_indice_ciego"] == base64.b64encode(indice).decode()
    assert contacto["telefono_indice_version"] == str(version)


def test_el_registro_muestra_el_numero_y_se_puede_consultar_sin_cuenta(entorno):
    """#108: al confirmar se muestra el número y con número + teléfono se consulta el estado."""
    r = registrar(entorno.api)
    assert r.status_code == 200, r.text
    encontrado = re.search(r'data-numero-solicitud="([^"]+)"', r.text)
    assert encontrado is not None, "la confirmación no muestra el número de solicitud"
    numero = encontrado.group(1)
    assert numero.startswith("SOL")

    consulta = entorno.api.post(
        "/api/registro/seguimiento",
        json={"numero_solicitud": numero, "telefono": "312 345-6789"},
    )
    assert consulta.status_code == 200, consulta.text
    assert consulta.json()["numero_solicitud"].startswith("SOL-")
    assert "beneficiario_id" not in consulta.json()


def test_sin_documento_el_registro_real_pide_el_documento_y_no_guarda_nada(entorno, identidades_de_registro):
    """Hoy el beneficiario exige un documento (pedido al carril 1): sin él, error junto al campo y nada guardado."""
    r = registrar(entorno.api, tipo_documento="", numero_documento="")
    assert r.status_code == 400
    assert motor.MENSAJE_DOCUMENTO_REQUERIDO in r.text
    beneficiarios, negocios, membresias = leer_registro(identidades_de_registro[0])
    assert (beneficiarios, negocios, membresias) == ([], [], [])


def test_un_conflicto_de_la_capa_de_datos_responde_409_con_el_texto_fijo(
    escribir_config, contexto_limpio, identidades_de_registro
):
    """Si la capa de datos ya tiene a la persona, la respuesta es la fija de CA-15 y nada queda guardado."""
    from app.nucleo.datos.protocolo import Conflicto

    def duplicado(*_a, **_kw):
        raise Conflicto("Esa persona ya está en el padrón de la organización.")

    contexto_limpio.adaptadores = motor.AdaptadoresRegistro(
        buscar_por_documento=lambda *_a, **_kw: None, crear_beneficiario=duplicado,
    )
    with TestClient(crear_app(), base_url="https://testserver") as api:
        r = registrar(api)
    assert r.status_code == 409 and motor.MENSAJE_DOCUMENTO_EXISTENTE in r.text
    assert "Conflicto" not in r.text and "padrón" not in r.text
    assert len(contexto_limpio.idempotencia) == 0 and len(contexto_limpio.borradores) == 0


def test_el_mismo_documento_en_dos_registros_propios_responde_409(entorno):
    """El índice único de (organización, seudónimo) del registro ciudadano (identidad 0008) lo detecta."""
    assert registrar(entorno.api).status_code == 200
    with TestClient(crear_app(), base_url="https://testserver") as otro_navegador:
        r = registrar(otro_navegador, nombre="Otra Persona", telefono="3109998888")
    assert r.status_code == 409


# ------------------------------------------------------------------ 3. CSRF atado al navegador

def test_la_cookie_del_formulario_es_host_httponly_strict_y_se_reutiliza(escribir_config):
    with TestClient(crear_app(), base_url="https://testserver") as api:
        r = api.get(RUTA)
        puestas = r.headers.get_list("set-cookie")
        assert len(puestas) == 1 and puestas[0].startswith(f"{seguridad.COOKIE_FORMULARIO}=")
        cookie = puestas[0].lower()
        assert "secure" in cookie and "httponly" in cookie and "samesite=strict" in cookie
        assert "path=/" in cookie and "domain=" not in cookie and "max-age=7200" in cookie
        # Con la cookie puesta no se vuelve a emitir: dos pestañas del mismo navegador no se pisan.
        assert api.get(RUTA).headers.get_list("set-cookie") == []


def test_un_token_de_otro_navegador_no_sirve(escribir_config):
    """Punto 3: el token copiado de otro navegador (sin su cookie) se rechaza y no guarda nada."""
    with TestClient(crear_app(), base_url="https://testserver") as victima, \
            TestClient(crear_app(), base_url="https://testserver") as atacante:
        token_del_atacante = _extraer_oculto(atacante.get(RUTA).text, "csrf_token")
        victima.get(RUTA)  # la víctima tiene su propia cookie
        r = _enviar_form(
            victima, f"{RUTA}/resumen", [("csrf_token", token_del_atacante), *_pares_desde_dict(_formulario_valido())]
        )
        assert r.status_code == 403 and "token de seguridad" in r.text


def test_sin_la_cookie_el_envio_se_rechaza_y_se_emite_una_nueva(escribir_config):
    with TestClient(crear_app(), base_url="https://testserver") as api:
        token = _extraer_oculto(api.get(RUTA).text, "csrf_token")
        api.cookies.clear()
        r = _enviar_form(api, f"{RUTA}/resumen", [("csrf_token", token), *_pares_desde_dict(_formulario_valido())])
        assert r.status_code == 403
        assert any(c.startswith(seguridad.COOKIE_FORMULARIO) for c in r.headers.get_list("set-cookie"))
        # El formulario de la respuesta ya funciona con la cookie nueva.
        nuevo = _extraer_oculto(r.text, "csrf_token")
        assert _enviar_form(
            api, f"{RUTA}/resumen", [("csrf_token", nuevo), *_pares_desde_dict(_formulario_valido())]
        ).status_code == 200


@pytest.mark.parametrize("cabeceras", [
    {"Origin": "https://sitio-malo.example"},
    {"Origin": "null"},
    {"Sec-Fetch-Site": "cross-site"},
    {"Sec-Fetch-Site": "same-site"},
])
def test_un_envio_de_otro_origen_se_rechaza(escribir_config, cabeceras):
    """Punto 3: aun con token y cookie válidos, lo que el navegador marca como de otro origen se rechaza."""
    with TestClient(crear_app(), base_url="https://testserver") as api:
        token = _extraer_oculto(api.get(RUTA).text, "csrf_token")
        pares = [("csrf_token", token), *_pares_desde_dict(_formulario_valido())]
        assert _enviar_form(api, f"{RUTA}/resumen", pares, **cabeceras).status_code == 403


@pytest.mark.parametrize("cabeceras", [
    {"Origin": "https://testserver"},
    {"Origin": "https://testserver", "Sec-Fetch-Site": "same-origin"},
    {"Sec-Fetch-Site": "none"},
    {},
])
def test_un_envio_de_esta_misma_pagina_se_acepta(escribir_config, cabeceras):
    with TestClient(crear_app(), base_url="https://testserver") as api:
        token = _extraer_oculto(api.get(RUTA).text, "csrf_token")
        pares = [("csrf_token", token), *_pares_desde_dict(_formulario_valido())]
        assert _enviar_form(api, f"{RUTA}/resumen", pares, **cabeceras).status_code == 200


def test_el_token_csrf_exige_la_llave_del_navegador_y_su_plazo():
    llave = seguridad.nueva_llave_de_formulario()
    otra = seguridad.nueva_llave_de_formulario()
    assert seguridad.es_llave_de_formulario(llave) and not seguridad.es_llave_de_formulario("corta")
    token = seguridad.generar_token_csrf(llave, ahora=1_000_000)
    assert seguridad.validar_token_csrf(token, llave, ahora=1_000_000)
    assert not seguridad.validar_token_csrf(token, otra, ahora=1_000_000)
    assert not seguridad.validar_token_csrf(token, None, ahora=1_000_000)
    assert not seguridad.validar_token_csrf(token, llave, ahora=1_000_000 + seguridad.TTL_CSRF_SEGUNDOS + 1)
    assert not seguridad.validar_token_csrf(token, llave, ahora=1_000_000 - 3600)
    assert not seguridad.validar_token_csrf("sin-puntos", llave) and not seguridad.validar_token_csrf("", llave)
    alterado = token[:-1] + ("0" if token[-1] != "0" else "1")
    assert not seguridad.validar_token_csrf(alterado, llave, ahora=1_000_000)


def test_las_paginas_salen_con_cabeceras_de_seguridad(escribir_config):
    with TestClient(crear_app(), base_url="https://testserver") as api:
        r = api.get(RUTA)
    assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"
    csp = r.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in csp and "form-action 'self'" in csp and "script" not in csp
    assert r.headers["referrer-policy"] == "same-origin"  # con no-referrer el navegador enviaría Origin: null


# ------------------------------------------------------------------ 4. límite con la IP del núcleo

def _desde(escribir_config, ip: str, **red):
    escribir_config(red=red) if red else None
    return TestClient(crear_app(), base_url="https://testserver", client=(ip, 50000))


def test_el_limite_publico_por_ip_es_de_cinco_envios_por_minuto():
    """H2: el límite con que arranca el módulo (antes de que una prueba lo cambie)."""
    assert rutas.LIMITE_ENVIOS_POR_MINUTO == 5
    assert (LIMITADOR_DE_ORIGEN.limite, LIMITADOR_DE_ORIGEN.ventana_segundos) == (5, 60)


def test_x_forwarded_for_no_evita_el_limite(escribir_config):
    """Punto 4: inventar X-Forwarded-For no da un cupo nuevo: cuenta la IP de la conexión."""
    with _desde(escribir_config, "203.0.113.9") as api:
        token = _extraer_oculto(api.get(RUTA).text, "csrf_token")
        pares = [("csrf_token", token), *_pares_desde_dict(_formulario_valido())]
        for i in range(rutas.LIMITE_ENVIOS_POR_MINUTO):
            assert _enviar_form(api, f"{RUTA}/resumen", pares, **{"X-Forwarded-For": f"198.51.100.{i}"}).status_code == 200
        r = _enviar_form(api, f"{RUTA}/resumen", pares, **{"X-Forwarded-For": "198.51.100.200"})
        assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1


def test_detras_de_un_proxy_confiable_cuenta_la_ip_que_este_entrega(escribir_config):
    """Punto 4: con `red.*` configurado, cada IP real tiene su cupo y la cabecera de un proxy no confiable se ignora."""
    red = {"cabecera_ip_cliente": "CF-Connecting-IP", "proxies_confiables": ["10.9.0.0/24"]}
    with _desde(escribir_config, "10.9.0.5", **red) as api:
        token = _extraer_oculto(api.get(RUTA).text, "csrf_token")
        pares = [("csrf_token", token), *_pares_desde_dict(_formulario_valido())]
        for _ in range(rutas.LIMITE_ENVIOS_POR_MINUTO):
            assert _enviar_form(api, f"{RUTA}/resumen", pares, **{"CF-Connecting-IP": "198.51.100.1"}).status_code == 200
        assert _enviar_form(api, f"{RUTA}/resumen", pares, **{"CF-Connecting-IP": "198.51.100.1"}).status_code == 429
        assert _enviar_form(api, f"{RUTA}/resumen", pares, **{"CF-Connecting-IP": "198.51.100.2"}).status_code == 200
    with _desde(escribir_config, "203.0.113.50", **red) as directo:  # no es un proxy confiable
        token = _extraer_oculto(directo.get(RUTA).text, "csrf_token")
        pares = [("csrf_token", token), *_pares_desde_dict(_formulario_valido())]
        for i in range(rutas.LIMITE_ENVIOS_POR_MINUTO):
            assert _enviar_form(directo, f"{RUTA}/resumen", pares, **{"CF-Connecting-IP": f"198.51.100.{i}"}).status_code == 200
        assert _enviar_form(directo, f"{RUTA}/resumen", pares, **{"CF-Connecting-IP": "198.51.100.99"}).status_code == 429


def test_el_limitador_olvida_las_ip_inactivas():
    limitador = seguridad.LimitadorFrecuencia(limite=2, ventana_segundos=60)
    for i in range(50):
        assert limitador.verificar(f"203.0.113.{i}", ahora=100.0)[0]
    assert len(limitador._eventos) == 50
    limitador.verificar("198.51.100.1", ahora=1000.0)
    assert list(limitador._eventos) == ["198.51.100.1"]


# ------------------------------------------------------------------ 5. sin cookie propia de sesión

def test_ya_no_hay_cookie_propia_sin_secure_ni_promesa_de_sesion(entorno):
    """Punto 5: la única cookie es la llave del formulario (Secure) y la página no afirma una sesión que no existe."""
    registrar(entorno.api)
    r = registrar(entorno.api, numero_documento="7654321", telefono="3119998877")
    assert r.status_code == 200
    assert "sesión quedó iniciada" not in r.text
    assert not hasattr(rutas, "COOKIE_SESION_INICIAL")
    assert not hasattr(seguridad, "firmar_sesion_inicial")
    assert set(entorno.api.cookies.keys()) == {seguridad.COOKIE_FORMULARIO}


# ------------------------------------------------------------------ 6. borrador del lado del servidor

def test_el_resumen_no_lleva_datos_ni_hash_de_la_clave(escribir_config):
    """Punto 6: al HTML solo viajan el token y el identificador del borrador."""
    with TestClient(crear_app(), base_url="https://testserver") as api:
        r, ocultos = resumen(api)
    assert r.status_code == 200
    assert {k for k, _ in ocultos} == {"csrf_token", "borrador"}
    borrador_id = dict(ocultos)["borrador"]
    assert es_identificador(borrador_id)
    for secreto in ("scrypt", "clave_sellada", "clave_idempotencia", CLAVE):
        assert secreto not in r.text
    # Lo declarado se muestra para revisarlo, pero ningún campo oculto lo lleva de vuelta al servidor.
    assert "Panadería La Niña (FICTICIO)" in r.text
    valores_ocultos = " ".join(v for _, v in ocultos)
    for dato in ("Panadería", "3123456789", "1234567", "María", "Calle 10"):
        assert dato not in valores_ocultos


def test_el_borrador_guardado_no_tiene_la_clave_y_vence(escribir_config):
    reloj = [0.0]
    almacen = BorradoresDelServidor(ttl_segundos=1800, reloj=lambda: reloj[0])
    llave = seguridad.nueva_llave_de_formulario()
    entrada = motor.BorradorRegistro(nombre="Ana", clave=CLAVE, clave_confirmacion=CLAVE, acepta_tratamiento=True)
    borrador_id = almacen.guardar(llave, entrada, "scrypt$v1$hash")
    guardado = almacen.obtener(llave, borrador_id)
    assert guardado is not None
    assert (guardado.clave, guardado.clave_confirmacion, guardado.acepta_tratamiento) == ("", "", False)
    assert guardado.clave_hash_precalculada == "scrypt$v1$hash" and guardado.nombre == "Ana"
    assert CLAVE not in repr(guardado)
    assert almacen.obtener(seguridad.nueva_llave_de_formulario(), borrador_id) is None, "atado a su navegador"
    assert almacen.obtener(llave, "no-es-un-id") is None and almacen.obtener(llave, None) is None
    reloj[0] = 1799
    assert almacen.obtener(llave, borrador_id) is not None
    reloj[0] = 1801
    assert almacen.obtener(llave, borrador_id) is None and len(almacen) == 0


def test_otro_navegador_no_confirma_un_borrador_ajeno(entorno, identidades_de_registro):
    """Punto 6: el identificador del borrador solo sirve con la cookie del navegador que lo creó."""
    _, ocultos = resumen(entorno.api)
    with TestClient(crear_app(), base_url="https://testserver") as otro:
        token = _extraer_oculto(otro.get(RUTA).text, "csrf_token")
        pares = [("csrf_token", token), ("borrador", dict(ocultos)["borrador"]), ("acepta_tratamiento", "1")]
        r = _enviar_form(otro, f"{RUTA}/confirmar", pares)
    assert r.status_code == 400 and rutas.MENSAJE_BORRADOR_VENCIDO in r.text
    assert identidades_de_registro == []


def test_lo_que_se_agrega_al_confirmar_no_cambia_lo_guardado(entorno, identidades_de_registro):
    """Punto 6: los datos salen del borrador del servidor, no del envío de confirmación."""
    _, ocultos = resumen(entorno.api)
    intruso = [("nombre", "Nombre Cambiado"), ("ciudad", "Pereira"), ("telefono", "3000000000"), ("clave", "135790")]
    r = _enviar_form(entorno.api, f"{RUTA}/confirmar", [*ocultos, *intruso, ("acepta_tratamiento", "1")])
    assert r.status_code == 200
    beneficiarios, negocios, _ = leer_registro(identidades_de_registro[0])
    contacto = contacto_de(beneficiarios[0])
    assert contacto["nombre"] == "María José O'Neill-Peña" and contacto["ciudad"] == "Cali"
    assert contacto["telefono"] == "+573123456789"
    assert credenciales.verificar_clave(CLAVE, contacto["clave_hash"])


def test_corregir_devuelve_lo_declarado_sin_la_clave_y_descarta_el_borrador(escribir_config, contexto_limpio):
    with TestClient(crear_app(), base_url="https://testserver") as api:
        _, ocultos = resumen(api)
        assert len(contexto_limpio.borradores) == 1
        r = _enviar_form(api, f"{RUTA}/corregir", ocultos)
        assert r.status_code == 200 and "Panadería La Niña (FICTICIO)" in r.text and CLAVE not in r.text
        assert len(contexto_limpio.borradores) == 0
        otra = _enviar_form(api, f"{RUTA}/corregir", ocultos)  # el mismo borrador ya no existe
        assert otra.status_code == 400 and rutas.MENSAJE_BORRADOR_VENCIDO in otra.text


def test_un_borrador_vencido_pide_escribir_de_nuevo(escribir_config, contexto_limpio):
    reloj = [0.0]
    contexto_limpio.borradores = BorradoresDelServidor(ttl_segundos=1800, reloj=lambda: reloj[0])
    with TestClient(crear_app(), base_url="https://testserver") as api:
        _, ocultos = resumen(api)
        reloj[0] = 1801
        r = confirmar(api, ocultos)
    assert r.status_code == 400 and rutas.MENSAJE_BORRADOR_VENCIDO in r.text and CLAVE not in r.text


# ------------------------------------------------------------------ 7. vencimiento de la memoria de idempotencia

def test_la_confirmacion_guardada_no_lleva_datos_personales_y_vence_a_los_cinco_minutos():
    """Punto 7 y H4: sin datos personales y con un plazo corto, por el dispositivo compartido."""
    assert seguridad.TTL_CONFIRMACION_SEGUNDOS == 300
    reloj = [0.0]
    memoria = motor.RegistroIdempotencia(reloj=lambda: reloj[0])  # con el plazo por defecto
    datos_ok = motor.validar_borrador(motor.BorradorRegistro(
        nombre="Ana Prueba", nombre_negocio="Tienda", ciudad="Cali", barrio="cali-san-pedro", direccion="Calle 1",
        afectaciones=("local_destruido",), telefono="3123456789", clave=CLAVE, clave_confirmacion=CLAVE,
    )).datos
    assert datos_ok is not None
    resultado = motor.ResultadoConfirmacion(
        estado="creado", mensaje="ok", beneficiario_id="b", negocio_id="n", zona_codigo="CALI-001", qr_codigo="QR",
        datos=datos_ok,
    )
    memoria.guardar("k", resultado)
    guardado = memoria.obtener("k")
    assert guardado is not None and guardado.datos is None
    assert (guardado.beneficiario_id, guardado.qr_codigo, guardado.zona_codigo) == ("b", "QR", "CALI-001")
    reloj[0] = 299
    assert memoria.obtener("k") is not None
    reloj[0] = 301
    assert memoria.obtener("k") is None and len(memoria) == 0
    memoria.guardar("", resultado)  # sin clave no se guarda
    assert len(memoria) == 0


def test_la_memoria_con_vencimiento_tiene_tope_y_saca_lo_mas_viejo():
    reloj = [0.0]
    memoria = seguridad.MemoriaConVencimiento[str](100, maximo=3, reloj=lambda: reloj[0])
    for i, clave in enumerate("abcd"):
        reloj[0] = float(i)
        memoria.guardar(clave, clave.upper())
    assert memoria.obtener("a") is None and memoria.obtener("d") == "D" and len(memoria) == 3
    assert memoria.quitar("b") == "B" and memoria.quitar("b") is None


def test_un_envio_repetido_recibe_el_mismo_qr_sin_datos_personales(entorno, identidades_de_registro):
    """Punto 7 y CL-1: reenviar la confirmación no crea otro registro y la respuesta no repite el nombre."""
    _, ocultos = resumen(entorno.api)
    primero = confirmar(entorno.api, ocultos)
    segundo = confirmar(entorno.api, ocultos)
    assert primero.status_code == segundo.status_code == 200
    assert codigo_qr(primero.text) == codigo_qr(segundo.text)
    assert "María José" in primero.text and "María José" not in segundo.text
    assert len(identidades_de_registro) == 1
    beneficiarios, _, _ = leer_registro(identidades_de_registro[0])
    assert len(beneficiarios) == 1


def test_dos_confirmaciones_a_la_vez_con_la_misma_clave_se_ordenan():
    memoria = motor.RegistroIdempotencia()
    dentro: list[str] = []
    pico = [0]

    def uno(nombre: str) -> None:
        with memoria.exclusivo("misma-clave"):
            dentro.append(nombre)
            pico[0] = max(pico[0], len(dentro))
            time.sleep(0.05)
            dentro.remove(nombre)

    hilos = [threading.Thread(target=uno, args=(f"h{i}",)) for i in range(4)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert pico[0] == 1 and memoria._candados == {}


# ------------------------------------------------------------------ 8. aviso antes de la primera pregunta

def test_el_aviso_de_tratamiento_aparece_antes_del_primer_campo(escribir_config):
    with TestClient(crear_app(), base_url="https://testserver") as api:
        texto = api.get(RUTA).text
    aviso = texto.index(catalogos.AVISO_TRATAMIENTO_VERSION)
    primer_campo = texto.index('name="nombre"')
    assert aviso < primer_campo
    assert "Ley 1581" in texto[aviso:primer_campo]
    assert "no envía lo que usted escribe a ningún proveedor de voz ni de lenguaje" in texto[:primer_campo]
    assert texto.index("<form") > aviso  # el aviso se lee antes de llegar al formulario
    assert "<script" not in texto.lower()


# ------------------------------------------------------------------ cupo de verificación

def _ocupar(api: TestClient, tomar_semaforo):
    """Ocupa un cupo desde el bucle de eventos de la API, como un cálculo en curso. Devuelve (hilo, soltar)."""
    import asyncio

    ocupado, soltar = threading.Event(), threading.Event()

    async def retener() -> None:
        semaforo = tomar_semaforo()
        await semaforo.acquire()
        ocupado.set()
        while not soltar.is_set():
            await asyncio.sleep(0.01)
        semaforo.release()

    hilo = threading.Thread(target=lambda: api.portal.call(retener))
    hilo.start()
    assert ocupado.wait(5)
    return hilo, soltar


def test_sin_cupo_propio_el_resumen_responde_503_sin_afectar_el_inicio_de_sesion(
    escribir_config, contexto_limpio, monkeypatch
):
    """H2: el cupo de scrypt del formulario es propio. Lleno, el resumen responde 503 y los operadores entran."""
    escribir_config(seguridad__acceso={"scrypt_n": 1024})
    monkeypatch.setattr(rutas, "ESPERA_CUPO_SEGUNDOS", 0.3)
    assert rutas.CUPO_DE_HASH == 1
    with TestClient(crear_app(), base_url="https://testserver") as api:
        hilo, soltar = _ocupar(api, rutas._cupo_de_hash)
        try:
            r, _ = resumen(api)
            assert r.status_code == 503 and r.headers["retry-after"] == "5" and rutas.MENSAJE_OCUPADO in r.text
            assert len(contexto_limpio.borradores) == 0
            assert test_sesion.entrar(api, test_sesion.ANALISTA_A).status_code == 200  # el inicio de sesión sigue libre
        finally:
            soltar.set()
            hilo.join()
        api.cookies.clear()
        r_ok, _ = resumen(api)  # con cupo otra vez, el mismo envío pasa
        assert r_ok.status_code == 200


def test_el_cupo_de_inicio_de_sesion_ocupado_no_frena_el_formulario(escribir_config, contexto_limpio):
    """H2: quien llene el cupo de inicio de sesión no deja sin registrarse a nadie, y el cupo del formulario no es ese."""
    from app.nucleo import limite

    escribir_config(seguridad__acceso={"scrypt_n": 1024, "verificaciones_simultaneas": 1})
    with TestClient(crear_app(), base_url="https://testserver") as api:
        hilo, soltar = _ocupar(api, limite.semaforo_asincrono)
        try:
            r, _ = resumen(api)
            assert r.status_code == 200
        finally:
            soltar.set()
            hilo.join()


def test_el_cupo_se_crea_por_bucle_de_eventos():
    import asyncio

    async def uno() -> tuple[asyncio.Semaphore, asyncio.Semaphore]:
        return rutas._cupo_de_hash(), rutas._cupo_de_hash()

    a1, a2 = asyncio.run(uno())
    b1, _ = asyncio.run(uno())
    assert a1 is a2 and a1 is not b1


def test_el_resumen_valida_antes_de_gastar_el_hash(monkeypatch):
    """Con datos inválidos no se paga el scrypt: es lo más caro del registro."""
    llamadas: list[str] = []
    original = motor.hashear_clave
    monkeypatch.setattr(motor, "hashear_clave", lambda clave: llamadas.append(clave) or original(clave))
    malo = motor.validar_borrador(motor.BorradorRegistro(nombre="", clave=CLAVE, clave_confirmacion=CLAVE))
    assert not malo.valido and llamadas == []
    bueno = motor.validar_borrador(
        replace(motor.BorradorRegistro(), nombre="Ana", nombre_negocio="T", ciudad="Cali", barrio="cali-san-pedro",
                direccion="Calle 1", afectaciones=("local_destruido",), telefono="3123456789", clave=CLAVE,
                clave_confirmacion=CLAVE)
    )
    assert bueno.valido and llamadas == [CLAVE]


# ------------------------------------------------------------------ llave de firma (H5)

def test_la_llave_de_firma_sin_configuracion_usa_la_efimera_y_otro_error_se_propaga(monkeypatch):
    from app.nucleo import configuracion

    def sin_llaves(_nombre: str):
        raise configuracion.ConfigInvalida(["seguridad.seudonimo.llaves"], [])

    monkeypatch.setattr(configuracion, "llaves", sin_llaves)
    assert seguridad._llave_firma(b"csrf") == seguridad._llave_firma(b"csrf")  # estable en el proceso
    assert seguridad._llave_firma(b"csrf") != seguridad._llave_firma(b"otro")

    def roto(_nombre: str):
        raise OSError("appsettings ilegible")

    monkeypatch.setattr(configuracion, "llaves", roto)
    with pytest.raises(OSError):
        seguridad._llave_firma(b"csrf")


def test_la_llave_de_firma_sale_de_la_version_activa_del_bloque_seudonimo():
    from app.nucleo import configuracion

    activa, todas = configuracion.llaves("seudonimo")
    esperada = seguridad.hmac.new(todas[activa], b"traza/registro/csrf", seguridad.hashlib.sha256).digest()
    assert seguridad._llave_firma(b"csrf") == esperada


# ------------------------------------------------------------------ registrar_negocio solo para un beneficiario que se ve

def _negocios_de(claims: Claims, beneficiario_id: str) -> list:
    with datos.sesion(claims) as s:
        return registro_contrato.listar_negocios(s, uuid.UUID(beneficiario_id))


def test_una_entidad_no_registra_un_negocio_a_un_beneficiario_de_otra(personas, ids):
    """Pedro es del padrón de la Fundación: la Alcaldía no lo ve y no le puede colgar un negocio."""
    antes = _negocios_de(personas["entidad_b"], ids.pedro)
    with pytest.raises(NoEncontrado):
        with datos.sesion(personas["entidad_a"]) as s:
            registro_contrato.registrar_negocio(
                s, beneficiario_id=uuid.UUID(ids.pedro), nombre="Local que no le toca (FICTICIO)"
            )
    assert _negocios_de(personas["entidad_b"], ids.pedro) == antes  # nada quedó guardado


def test_ajeno_inexistente_y_anulado_dan_la_misma_respuesta(personas, ids):
    """La respuesta no dice cuál de los tres casos es: no sirve para averiguar quién está registrado."""
    with datos.sesion(personas["entidad_a"]) as s:
        s.repo("identidad").anular("beneficiario", ids.marta, "anulación de prueba (FICTICIO)")
    mensajes = set()
    for beneficiario_id in (ids.pedro, str(uuid.uuid4()), ids.marta, ids.ciudadano1):
        with pytest.raises(NoEncontrado) as error:
            with datos.sesion(personas["entidad_a"]) as s:
                registro_contrato.registrar_negocio(
                    s, beneficiario_id=uuid.UUID(beneficiario_id), nombre="Local sin dueño visible (FICTICIO)"
                )
        mensajes.add(str(error.value))
    assert mensajes == {registro_contrato.MENSAJE_BENEFICIARIO_NO_DISPONIBLE}


def test_un_comerciante_no_registra_un_negocio_a_nombre_de_otra_persona(personas, ids):
    with pytest.raises(NoEncontrado):
        with datos.sesion(personas["comerciante_a"]) as s:  # Juan intenta con el beneficiario de Marta
            registro_contrato.registrar_negocio(
                s, beneficiario_id=uuid.UUID(ids.marta), nombre="Local de otra persona (FICTICIO)"
            )
    with datos.sesion(personas["comerciante_a"]) as s:  # y con el suyo sí puede
        propio = registro_contrato.registrar_negocio(
            s, beneficiario_id=uuid.UUID(ids.juan), nombre="Segundo local de Juan (FICTICIO)"
        )
    assert propio["beneficiario_id"] == ids.juan


def test_la_entidad_sigue_registrando_negocios_de_su_propio_padron(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        fila = registro_contrato.registrar_negocio(
            s, beneficiario_id=uuid.UUID(ids.juan), nombre="Local del padrón propio (FICTICIO)"
        )
    assert fila["beneficiario_id"] == ids.juan and fila["organizacion_id"] == str(personas["entidad_a"].organizacion_id)
