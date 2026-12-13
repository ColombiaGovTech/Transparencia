"""Pruebas del módulo registro (issue [05] #13): contrato, motor sin HTTP y flujo web sin JS."""

from __future__ import annotations

import json
import re
import uuid
from urllib.parse import urlencode
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.modulos.registro import catalogos, contrato, motor, rutas, seguridad
from app.modulos.registro.borradores import BorradoresDelServidor
from app.nucleo import datos, eventos, seudonimo

LIMITE_PESO_SIN_JS = 100 * 1024  # 100 KB (perfil de gama baja, CA-10)


def _extraer_oculto(html_texto: str, nombre: str) -> str:
    patron = rf'<input[^>]*name="{re.escape(nombre)}"[^>]*value="([^"]*)"'
    match = re.search(patron, html_texto)
    assert match is not None, f"No se encontró input hidden {nombre!r}"
    return match.group(1)


def _extraer_todos_ocultos(html_texto: str) -> list[tuple[str, str]]:
    return re.findall(r'<input[^>]*type="hidden"[^>]*name="([^"]+)"[^>]*value="([^"]*)"', html_texto)


def _formulario_valido(**overrides) -> dict[str, object]:
    base: dict[str, object] = {
        "nombre": "María José O'Neill-Peña",
        "nombre_negocio": "Panadería La Niña (FICTICIO)",
        "ciudad": "Cali",
        "barrio": "cali-san-pedro",
        "direccion": "Calle 10 # 4-25, local 2",
        "afectaciones": ["local_destruido", "inventario_perdido"],
        "necesidades": ["reparacion_local"],
        "detalle_libre": "Se dañó el horno y parte de la vitrina.",
        "telefono": "312 345-6789",
        "tipo_documento": "CC",
        "numero_documento": "00.123.456-7",
        "clave": "482915",
        "clave_confirmacion": "482915",
    }
    base.update(overrides)
    return base


def _borrador_valido(**overrides) -> motor.BorradorRegistro:
    datos_form = _formulario_valido(**overrides)
    return motor.BorradorRegistro(
        nombre=str(datos_form["nombre"]),
        nombre_negocio=str(datos_form["nombre_negocio"]),
        ciudad=str(datos_form["ciudad"]),
        barrio=str(datos_form["barrio"]),
        direccion=str(datos_form["direccion"]),
        afectaciones=tuple(datos_form["afectaciones"]),  # type: ignore[arg-type]
        necesidades=tuple(datos_form["necesidades"]),  # type: ignore[arg-type]
        detalle_libre=str(datos_form["detalle_libre"]),
        telefono=str(datos_form["telefono"]),
        tipo_documento=str(datos_form["tipo_documento"]),
        numero_documento=str(datos_form["numero_documento"]),
        clave=str(datos_form["clave"]),
        clave_confirmacion=str(datos_form["clave_confirmacion"]),
        acepta_tratamiento=bool(overrides.get("acepta_tratamiento", True)),
        clave_idempotencia=str(overrides.get("clave_idempotencia", f"idem-{uuid.uuid4().hex}")),
    )


def _adaptadores_con_almacen_real() -> tuple[motor.AdaptadoresRegistro, dict[str, object]]:
    """Dobles de identidad/QR que persisten en `beneficiario` con el repositorio real del núcleo."""
    estado: dict[str, object] = {
        "creaciones": 0,
        "qrs": {},
        "contactos_en_claro": {},
        "por_seudonimo": {},
    }

    def buscar(sesion, tipo: str, numero: str):
        pseudo, _ = seudonimo.seudonimo_documento(tipo, numero)
        return estado["por_seudonimo"].get(pseudo)  # type: ignore[union-attr]

    def crear(sesion, *, tipo_documento: str, numero_documento: str, contacto, usuario_id=None):
        b_id = str(uuid.uuid4())
        doc_tipo = tipo_documento or "CC"
        doc_num = numero_documento or f"SINDOC{uuid.uuid4().hex[:10].upper()}"
        pseudo, version = seudonimo.seudonimo_documento(doc_tipo, doc_num)
        cifrado = seudonimo.cifrar_campo(
            json.dumps(dict(contacto), ensure_ascii=False),
            tabla="beneficiario",
            campo="contacto_cifrado",
            id_fila=b_id,
        )
        fila = sesion.repo("identidad").insertar(
            "beneficiario",
            {
                "id": b_id,
                "organizacion_id": str(sesion.claims.organizacion_id),
                "usuario_id": str(usuario_id) if usuario_id else None,
                "seudonimo_documento": pseudo,
                "version_llave": version,
                "contacto_cifrado": cifrado,
            },
        )
        estado["creaciones"] = int(estado["creaciones"]) + 1  # type: ignore[arg-type]
        estado["contactos_en_claro"][b_id] = dict(contacto)  # type: ignore[index]
        if tipo_documento and numero_documento:
            estado["por_seudonimo"][pseudo] = fila  # type: ignore[index]
        return fila

    def emitir_qr(sesion, beneficiario_id: UUID) -> str:
        codigo = f"QRTEST{uuid.uuid4().hex[:20].upper()}"
        estado["qrs"][str(beneficiario_id)] = codigo  # type: ignore[index]
        return codigo

    return (
        motor.AdaptadoresRegistro(
            buscar_por_documento=buscar,
            crear_beneficiario=crear,
            emitir_qr=emitir_qr,
        ),
        estado,
    )


@pytest.fixture
def cliente_web(personas):
    """TestClient con contexto web aislado, dobles de identidad y sesión de entidad inyectada.

    Prueba la mecánica del formulario. El recorrido con los contratos reales y la identidad de registro
    propio está en `test_registro_deuda.py`.
    """
    ctx = rutas.obtener_contexto_web()
    adaptadores_orig = ctx.adaptadores
    abrir_orig = ctx.abrir_sesion
    limitador_orig = ctx.limitador
    idem_orig = ctx.idempotencia
    borradores_orig = ctx.borradores

    adaptadores, estado = _adaptadores_con_almacen_real()
    ctx.adaptadores = adaptadores
    ctx.limitador = seguridad.LimitadorFrecuencia(limite=20, ventana_segundos=60)
    ctx.idempotencia = motor.RegistroIdempotencia()
    ctx.borradores = BorradoresDelServidor()
    ctx.abrir_sesion = lambda _claims: datos.sesion(personas["entidad_a"])

    # https: la cookie del formulario es Secure y el cliente solo la devuelve por una conexión segura.
    with TestClient(crear_app(), base_url="https://testserver") as cliente:
        yield cliente, estado, ctx

    ctx.adaptadores = adaptadores_orig
    ctx.abrir_sesion = abrir_orig
    ctx.limitador = limitador_orig
    ctx.idempotencia = idem_orig
    ctx.borradores = borradores_orig


# ----------------------------------------------------------- T1: contrato público

def test_registrar_negocio_asigna_zona_con_punto_en_cali(personas, ids):
    """CA-14: punto dentro de CALI-001 asigna zona_codigo='CALI-001'."""
    with datos.sesion(personas["entidad_a"]) as s:
        fila = contrato.registrar_negocio(
            s,
            beneficiario_id=UUID(ids.juan),
            nombre="Café O'Neill — Ñandú (FICTICIO)",
            actividad=None,
            ubicacion=catalogos.obtener_barrio("Cali", "cali-san-pedro").punto_geojson,  # type: ignore[union-attr]
        )
    assert fila["zona_codigo"] == "CALI-001"
    assert fila["nombre"] == "Café O'Neill — Ñandú (FICTICIO)"
    assert fila["actividad"] is None  # CA-9: no se inventa valor


def test_registrar_negocio_sin_zona_en_ciudad_sin_malla_se_completa(personas, ids):
    """CA-14: si el punto no cae en ninguna zona (ej. Pereira), queda sin zona y se completa igual."""
    with datos.sesion(personas["entidad_a"]) as s:
        fila = contrato.registrar_negocio(
            s,
            beneficiario_id=UUID(ids.juan),
            nombre="Miscelánea Pereira (FICTICIO)",
            ubicacion=catalogos.obtener_barrio("Pereira", "pereira-centro").punto_geojson,  # type: ignore[union-attr]
        )
    assert fila["zona_codigo"] is None


def test_listar_negocios_y_conteos_por_zona_cuentan_personas_distintas(personas, ids):
    """listar_negocios filtra por beneficiario y conteos_por_zona cuenta personas distintas."""
    with datos.sesion(personas["entidad_a"]) as s:
        antes = contrato.conteos_por_zona(s)
        # Segundo negocio del mismo beneficiario Juan en la misma zona CALI-001.
        contrato.registrar_negocio(
            s,
            beneficiario_id=UUID(ids.juan),
            nombre="Segundo Local Juan (FICTICIO)",
            ubicacion=catalogos.obtener_barrio("Cali", "cali-san-pedro").punto_geojson,  # type: ignore[union-attr]
        )
        despues = contrato.conteos_por_zona(s)
        negocios_juan = contrato.listar_negocios(s, UUID(ids.juan))
    assert len(negocios_juan) == 2
    assert despues["CALI-001"] == antes["CALI-001"]  # misma persona: no duplica el conteo


# ----------------------------------------------------------- T2: motor sin HTTP (CA-12)

def test_motor_valida_y_normaliza_sin_http():
    """CA-12, CL-4, CL-6, CL-7: validación y normalización completas fuera de HTTP."""
    res = motor.validar_borrador(_borrador_valido())
    assert res.valido and res.datos is not None
    assert res.datos.nombre == "María José O'Neill-Peña"
    assert res.datos.telefono_normalizado == "+573123456789"
    assert res.datos.tipo_documento == "CC"
    assert res.datos.numero_documento == "1234567"  # sin puntos, guiones ni ceros a la izquierda
    assert res.datos.clave_hash.startswith("scrypt$")
    assert "482915" not in res.datos.clave_hash
    assert motor.verificar_clave("482915", res.datos.clave_hash)


def test_motor_campos_opcionales_vacios_no_se_inventan():
    """CA-9: necesidades, detalle_libre y documento vacíos quedan vacíos/None."""
    res = motor.validar_borrador(
        _borrador_valido(necesidades=(), detalle_libre="   ", tipo_documento="", numero_documento="")
    )
    assert res.valido and res.datos is not None
    assert res.datos.necesidades == ()
    assert res.datos.detalle_libre is None
    assert res.datos.tipo_documento is None
    assert res.datos.numero_documento is None


@pytest.mark.parametrize(
    ("overrides", "campo_error"),
    [
        ({"nombre": ""}, "nombre"),
        ({"nombre": "A" * 101}, "nombre"),  # CL-5
        ({"nombre_negocio": "B" * 101}, "nombre_negocio"),  # CL-5
        ({"direccion": "C" * 151}, "direccion"),  # CL-5
        ({"detalle_libre": "D" * 501}, "detalle_libre"),  # CL-5
        ({"ciudad": "Bogotá"}, "ciudad"),  # CA-18
        ({"ciudad": "Cali", "barrio": "pereira-centro"}, "barrio"),
        ({"afectaciones": ()}, "afectaciones"),
        ({"telefono": "6021234567"}, "telefono"),  # CL-6: no empieza por 3
        ({"telefono": "312345"}, "telefono"),  # CL-6: menos de 10 dígitos
        ({"clave": "111111", "clave_confirmacion": "111111"}, "clave"),  # CL-9: iguales
        ({"clave": "123456", "clave_confirmacion": "123456"}, "clave"),  # CL-9: consecutivos asc
        ({"clave": "654321", "clave_confirmacion": "654321"}, "clave"),  # CL-9: consecutivos desc
        ({"clave": "482915", "clave_confirmacion": "482916"}, "clave"),  # CL-9: no coincide
    ],
)
def test_motor_rechaza_entradas_invalidas(overrides, campo_error):
    res = motor.validar_borrador(_borrador_valido(**overrides))
    assert not res.valido
    assert campo_error in res.errores


def test_motor_confirmar_crea_todo_en_una_transaccion_y_emite_evento(personas):
    """CA-4, CA-12, CA-13, CA-14, CL-1: crea beneficiario, negocio, QR, auditoría y evento."""
    adaptadores, estado = _adaptadores_con_almacen_real()
    idem = motor.RegistroIdempotencia()
    recibidos: list[eventos.BeneficiarioRegistrado] = []
    cancelar = eventos.suscribir(eventos.BeneficiarioRegistrado, lambda ev, _s: recibidos.append(ev))
    try:
        borrador = _borrador_valido(clave_idempotencia="idem-motor-1")
        with datos.sesion(personas["entidad_a"]) as s:
            res, errores = motor.confirmar_registro(s, borrador, adaptadores=adaptadores, idempotencia=idem)
            assert errores == {} and res is not None and res.estado == "creado"
            assert res.zona_codigo == "CALI-001"
            assert res.qr_codigo is not None
            # CA-13: seudónimo y contacto cifrado en base; clave hasheada e índice ciego de teléfono.
            b_fila = s.repo("identidad").obtener("beneficiario", res.beneficiario_id)  # type: ignore[arg-type]
            assert b_fila is not None
            assert b_fila["seudonimo_documento"] is not None
            assert b_fila["contacto_cifrado"] is not None
            assert "3123456789" not in str(b_fila["contacto_cifrado"])
            assert "482915" not in str(b_fila["contacto_cifrado"])
            contacto_guardado = estado["contactos_en_claro"][res.beneficiario_id]  # type: ignore[index]
            assert contacto_guardado["telefono"] == "+573123456789"
            assert contacto_guardado["telefono_indice_ciego"]
            assert contacto_guardado["clave_hash"].startswith("scrypt$")
            assert "482915" not in json.dumps(contacto_guardado)

            # CL-1 / CL-3: segunda confirmación con misma clave no crea duplicado.
            res2, errores2 = motor.confirmar_registro(s, borrador, adaptadores=adaptadores, idempotencia=idem)
            assert errores2 == {} and res2 is not None and res2.estado == "duplicado_idempotente"
            assert res2.beneficiario_id == res.beneficiario_id
            assert estado["creaciones"] == 1
    finally:
        cancelar()

    assert len(recibidos) == 1
    assert str(recibidos[0].beneficiario_id) == res.beneficiario_id
    with datos.sesion(personas["admin_a"]) as s:
        aud = s.repo("auditoria").listar_auditoria()
        assert any(a["accion"] == "registro_confirmado" for a in aud)


def test_motor_documento_duplicado_devuelve_texto_fijo_sin_datos(personas):
    """CA-15: documento duplicado no crea segundo beneficiario ni revela datos existentes."""
    adaptadores, estado = _adaptadores_con_almacen_real()
    idem = motor.RegistroIdempotencia()
    with datos.sesion(personas["entidad_a"]) as s:
        res1, _ = motor.confirmar_registro(
            s, _borrador_valido(clave_idempotencia="idem-a"), adaptadores=adaptadores, idempotencia=idem
        )
        assert res1 is not None and res1.estado == "creado"

        res2, err2 = motor.confirmar_registro(
            s,
            _borrador_valido(
                nombre="Otra Persona",
                nombre_negocio="Otro Local",
                telefono="3109998888",
                numero_documento="1234567",  # mismo documento normalizado (CL-7)
                clave_idempotencia="idem-b",
            ),
            adaptadores=adaptadores,
            idempotencia=idem,
        )
    assert err2 == {} and res2 is not None
    assert res2.estado == "documento_existente"
    assert res2.mensaje == motor.MENSAJE_DOCUMENTO_EXISTENTE
    assert res2.qr_codigo is None and res2.beneficiario_id is None
    assert "María" not in res2.mensaje and "Panadería" not in res2.mensaje
    assert estado["creaciones"] == 1


# ----------------------------------------------------------- T3: flujo web HTML sin JS

def _enviar_form(cliente: TestClient, ruta: str, pares: list[tuple[str, str]], **headers):
    cuerpo = urlencode(pares)
    return cliente.post(
        ruta,
        content=cuerpo,
        headers={"Content-Type": "application/x-www-form-urlencoded", **headers},
    )


def _pares_desde_dict(d: dict[str, object]) -> list[tuple[str, str]]:
    pares: list[tuple[str, str]] = []
    for k, v in d.items():
        if isinstance(v, (list, tuple)):
            for item in v:
                pares.append((k, str(item)))
        else:
            pares.append((k, str(v)))
    return pares


def test_flujo_web_completo_sin_js_y_presupuesto_de_peso(cliente_web, personas):
    """CA-1, CA-2, CA-3, CA-4, CA-5, CA-7, CA-8, CA-10, CA-17, CL-1, CL-4."""
    cliente, estado, _ctx = cliente_web

    # 1. GET formulario sin JS
    r_form = cliente.get("/api/registro/web")
    assert r_form.status_code == 200
    assert r_form.headers["cache-control"] == "no-store"
    assert "<script" not in r_form.text.lower()
    assert len(r_form.content) <= LIMITE_PESO_SIN_JS
    csrf1 = _extraer_oculto(r_form.text, "csrf_token")

    # 2. POST resumen válido -> no guarda todavía (CA-7)
    form_data = _formulario_valido()
    r_res = _enviar_form(
        cliente,
        "/api/registro/web/resumen",
        [("csrf_token", csrf1), *_pares_desde_dict(form_data)],
    )
    assert r_res.status_code == 200
    assert r_res.headers["cache-control"] == "no-store"
    assert "<script" not in r_res.text.lower()
    assert len(r_res.content) <= LIMITE_PESO_SIN_JS
    assert "María José O&#x27;Neill-Peña" in r_res.text or "María José O'Neill-Peña" in r_res.text
    assert catalogos.AVISO_TRATAMIENTO_VERSION in r_res.text
    assert "482915" not in r_res.text  # clave nunca viaja en claro en el HTML
    assert estado["creaciones"] == 0  # CA-7: nada guardado antes de confirmar

    # 3. CA-3: corregir vuelve al formulario conservando respuestas menos la clave. El resumen solo
    # lleva el token y el identificador del borrador: ni los datos ni el hash de la clave viajan.
    ocultos_resumen = _extraer_todos_ocultos(r_res.text)
    assert {k for k, _ in ocultos_resumen} == {"csrf_token", "borrador"}
    r_corr = _enviar_form(cliente, "/api/registro/web/corregir", ocultos_resumen)
    assert r_corr.status_code == 200
    assert "Panadería La Niña (FICTICIO)" in r_corr.text
    assert "482915" not in r_corr.text
    # El borrador corregido se descarta: la persona vuelve a pasar por el resumen con lo que ajustó.
    csrf1 = _extraer_oculto(r_corr.text, "csrf_token")
    r_res = _enviar_form(
        cliente, "/api/registro/web/resumen", [("csrf_token", csrf1), *_pares_desde_dict(form_data)]
    )
    ocultos_resumen = _extraer_todos_ocultos(r_res.text)

    # 4. CA-5: intentar confirmar sin aceptar el aviso -> 400 y no guarda nada
    r_sin_aviso = _enviar_form(cliente, "/api/registro/web/confirmar", ocultos_resumen)
    assert r_sin_aviso.status_code == 400
    assert "aceptar el aviso" in r_sin_aviso.text.lower()
    assert estado["creaciones"] == 0

    # 5. CA-4 y CA-8: confirmar con aviso aceptado -> perfil + QR
    r_ok = _enviar_form(
        cliente,
        "/api/registro/web/confirmar",
        [*ocultos_resumen, ("acepta_tratamiento", "1")],
    )
    assert r_ok.status_code == 200
    assert r_ok.headers["cache-control"] == "no-store"
    assert "<script" not in r_ok.text.lower()
    assert len(r_ok.content) <= LIMITE_PESO_SIN_JS
    assert "Registro confirmado" in r_ok.text
    assert "CALI-001" in r_ok.text
    assert "QRTEST" in r_ok.text
    # Sin sesión simulada: la cookie propia sin Secure ya no existe y la página no dice que hay sesión.
    assert "sesión quedó iniciada" not in r_ok.text
    assert {c.split("=", 1)[0] for c in r_ok.headers.get_list("set-cookie")} <= {seguridad.COOKIE_FORMULARIO}
    assert estado["creaciones"] == 1

    # 6. CL-1 / CL-3: doble envío de la misma confirmación -> no duplica y muestra perfil
    r_dup = _enviar_form(
        cliente,
        "/api/registro/web/confirmar",
        [*ocultos_resumen, ("acepta_tratamiento", "1")],
    )
    assert r_dup.status_code == 200
    assert "QRTEST" in r_dup.text
    assert estado["creaciones"] == 1


def test_web_faltan_campos_conserva_escritos_y_no_pasa_a_resumen(cliente_web):
    """CA-6 y CA-18: campo faltante y ciudad inválida marcan error junto al campo."""
    cliente, estado, _ctx = cliente_web
    csrf = _extraer_oculto(cliente.get("/api/registro/web").text, "csrf_token")
    datos_mal = _formulario_valido(nombre="", ciudad="Bogotá")
    r = _enviar_form(cliente, "/api/registro/web/resumen", [("csrf_token", csrf), *_pares_desde_dict(datos_mal)])
    assert r.status_code == 400
    assert "El nombre completo es obligatorio." in r.text
    assert "Ciudad inválida" in r.text
    assert "Panadería La Niña (FICTICIO)" in r.text  # conservado
    assert "482915" not in r.text  # clave no conservada
    assert estado["creaciones"] == 0


def test_web_rechaza_csrf_invalido_con_403(cliente_web):
    """CL-10: sin token CSRF válido responde 403 y no guarda nada."""
    cliente, estado, _ctx = cliente_web
    r = _enviar_form(
        cliente,
        "/api/registro/web/resumen",
        [("csrf_token", "token-falso"), *_pares_desde_dict(_formulario_valido())],
    )
    assert r.status_code == 403
    assert estado["creaciones"] == 0


def test_web_fallo_de_base_devuelve_503_conservando_respuestas(cliente_web):
    """CL-8: fallo de persistencia responde 503 con mensaje exacto y conserva lo escrito menos la clave."""
    cliente, _estado, ctx = cliente_web
    csrf = _extraer_oculto(cliente.get("/api/registro/web").text, "csrf_token")
    r_res = _enviar_form(
        cliente,
        "/api/registro/web/resumen",
        [("csrf_token", csrf), *_pares_desde_dict(_formulario_valido())],
    )
    ocultos = _extraer_todos_ocultos(r_res.text)

    def fallar(*_a, **_kw):
        raise RuntimeError("base caída")

    ctx.adaptadores = motor.AdaptadoresRegistro(
        buscar_por_documento=lambda *_a, **_kw: None,
        crear_beneficiario=fallar,
        emitir_qr=lambda *_a, **_kw: "QR",
    )
    r_503 = _enviar_form(cliente, "/api/registro/web/confirmar", [*ocultos, ("acepta_tratamiento", "1")])
    assert r_503.status_code == 503
    assert motor.MENSAJE_ERROR_PERSISTENCIA in r_503.text
    assert "Panadería La Niña (FICTICIO)" in r_503.text
    assert "482915" not in r_503.text


def test_web_limite_frecuencia_20_por_minuto_devuelve_429_con_retry_after(cliente_web):
    """CA-16: más de 20 envíos por minuto desde el mismo origen responde 429 con Retry-After."""
    cliente, _estado, _ctx = cliente_web
    csrf = _extraer_oculto(cliente.get("/api/registro/web").text, "csrf_token")
    pares = [("csrf_token", csrf), *_pares_desde_dict(_formulario_valido())]
    for _ in range(20):
        resp = _enviar_form(cliente, "/api/registro/web/resumen", pares, **{"X-Forwarded-For": "198.51.100.7"})
        assert resp.status_code == 200
    resp_21 = _enviar_form(cliente, "/api/registro/web/resumen", pares, **{"X-Forwarded-For": "198.51.100.7"})
    assert resp_21.status_code == 429
    assert int(resp_21.headers["retry-after"]) >= 1


def test_web_documento_duplicado_responde_409_sin_revelar_datos(cliente_web):
    """CA-15 por HTTP: segundo registro con el mismo documento devuelve texto fijo sin datos previos."""
    cliente, estado, _ctx = cliente_web
    csrf1 = _extraer_oculto(cliente.get("/api/registro/web").text, "csrf_token")
    r_res1 = _enviar_form(cliente, "/api/registro/web/resumen", [("csrf_token", csrf1), *_pares_desde_dict(_formulario_valido())])
    r_ok1 = _enviar_form(cliente, "/api/registro/web/confirmar", [*_extraer_todos_ocultos(r_res1.text), ("acepta_tratamiento", "1")])
    assert r_ok1.status_code == 200 and estado["creaciones"] == 1

    csrf2 = _extraer_oculto(cliente.get("/api/registro/web").text, "csrf_token")
    otro = _formulario_valido(nombre="Carlos Prueba", nombre_negocio="Ferretería Otra", telefono="3101112233", numero_documento="1234567")
    r_res2 = _enviar_form(cliente, "/api/registro/web/resumen", [("csrf_token", csrf2), *_pares_desde_dict(otro)])
    r_dup = _enviar_form(cliente, "/api/registro/web/confirmar", [*_extraer_todos_ocultos(r_res2.text), ("acepta_tratamiento", "1")])
    assert r_dup.status_code == 409
    assert motor.MENSAJE_DOCUMENTO_EXISTENTE in r_dup.text
    assert "María" not in r_dup.text
    assert "Panadería" not in r_dup.text
    assert "QRTEST" not in r_dup.text
    assert "3123456789" not in r_dup.text
    assert estado["creaciones"] == 1
