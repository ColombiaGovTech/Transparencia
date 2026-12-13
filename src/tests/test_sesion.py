"""Inicio y cierre de sesión reales (issue #12), contra los dos backends.

Cada prueba corre con JSON y con PostgreSQL (esta última se salta si no hay base).
Las cuentas son las ficticias de `datos_simulados/cuentas_ficticias.json`, con
claves públicas a propósito; sus hashes se calculan con las llaves de la prueba.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.nucleo import datos
from app.nucleo.datos.cuentas_ficticias import cuentas_ficticias, leer_cuentas_ficticias
from app.nucleo.sesion import COOKIE_SESION, MENSAJE_RECHAZO

CUENTAS = {c["usuario_id"]: c for c in leer_cuentas_ficticias()}
ADMIN = "68e45615-0412-5f7c-b9fa-0e88e6c0e4e0"
ANALISTA_A = "e0381089-5cca-5a3b-9a1f-aece60b587f6"
ANALISTA_B = "b50b8d70-8574-5439-8ac8-191b34215405"
ENTREGADOR = "f48cb050-c165-58d8-b2a1-b86f69fffc3b"
COMERCIANTE = "9779a7af-efa4-54cd-bfcc-594ab8a1234c"


def ingreso(usuario: str, clave: str | None = None) -> dict[str, str]:
    c = CUENTAS[usuario]
    return {"tipo": c["tipo"], "identificador": c["identificador"], "clave": clave or c["clave"]}


class Reloj:
    def __init__(self) -> None:
        self.ahora = datetime(2026, 12, 12, 15, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.ahora


class Entorno:
    """La API sobre un backend, con forma de envejecer el tiempo y de leer la auditoría cruda."""

    def __init__(self, backend: str, api: TestClient, reloj: Reloj | None = None, base=None) -> None:
        self.backend, self.api, self._reloj, self._base = backend, api, reloj, base

    def envejecer(self, delta: timedelta) -> None:
        if self._reloj is not None:
            self._reloj.ahora += delta
            return
        with self._base.admin() as conn:
            conn.execute("UPDATE traza.cuenta_acceso SET bloqueada_hasta = bloqueada_hasta - %s"
                         " WHERE bloqueada_hasta IS NOT NULL AND anulado_en IS NULL", (delta,))
            conn.execute("UPDATE traza.sesion_acceso SET creado_en = creado_en - %s, vence_en = vence_en - %s"
                         " WHERE cerrada_en IS NULL", (delta, delta))

    def auditoria(self) -> list[dict]:
        if self._reloj is not None:
            return [{"accion": f["accion"], "detalle": f["detalle"], "entidad_id": f["entidad_id"]}
                    for f in datos.almacen()._auditoria]
        with self._base.admin() as conn:
            filas = conn.execute("SELECT accion, detalle, entidad_id FROM traza.auditoria ORDER BY id").fetchall()
        return [{"accion": a, "detalle": d, "entidad_id": e} for a, d, e in filas]

    def columnas_de_cuentas(self) -> str:
        """Todo lo guardado de las cuentas, como texto, para buscar datos en claro."""
        if self._reloj is not None:
            return json.dumps(list(datos.almacen()._cuentas.values()), default=str)
        with self._base.admin() as conn:
            filas = conn.execute("SELECT to_jsonb(c)::text FROM traza.cuenta_acceso c").fetchall()
        return " ".join(f[0] for f in filas)


@pytest.fixture(params=["json", "postgres"])
def entorno(request, escribir_config):
    from app.nucleo.datos.json_store import AlmacenJson

    if request.param == "json":
        escribir_config()
        reloj = Reloj()
        datos.reiniciar(AlmacenJson(reloj=reloj))
        with TestClient(crear_app(), base_url="https://testserver") as api:
            yield Entorno("json", api, reloj=reloj)
        return

    from app.nucleo.datos.postgres_store import AlmacenPostgres, crear_cuenta_acceso

    base = request.getfixturevalue("base_pg")
    escribir_config(datos__backend="postgres")
    with base.admin() as conn:
        for cuenta in cuentas_ficticias():
            crear_cuenta_acceso(conn, **cuenta)
    datos.reiniciar(AlmacenPostgres(pool=base.pool))
    with TestClient(crear_app(), base_url="https://testserver") as api:
        yield Entorno("postgres", api, base=base)


def entrar(api: TestClient, usuario: str, clave: str | None = None):
    return api.post("/api/identidad/sesion", json=ingreso(usuario, clave))


def cookies_puestas(respuesta) -> dict[str, str]:
    return {c.split("=", 1)[0]: c for c in respuesta.headers.get_list("set-cookie")}


# ------------------------------------------------------------- iniciar sesión

@pytest.mark.parametrize("usuario,rol", [
    (ADMIN, "admin"), (ANALISTA_A, "entidad"), (ANALISTA_B, "entidad"),
    (ENTREGADOR, "entregador"), (COMERCIANTE, "comerciante"),
])
def test_cada_actor_entra_con_su_rol_y_su_organizacion(entorno, usuario, rol):
    """CA-20 y CA-21: con datos correctos, una sesión del rol que dice la base."""
    r = entrar(entorno.api, usuario)
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert (cuerpo["rol"], cuerpo["usuario_id"]) == (rol, usuario)
    assert r.headers["cache-control"] == "no-store"
    actual = entorno.api.get("/api/identidad/sesion").json()
    assert actual["rol"] == rol and actual["organizacion_id"] == cuerpo["organizacion_id"]


def test_la_cookie_es_host_httponly_lax_y_vence_a_las_12_horas(entorno):
    """CA-23."""
    r = entrar(entorno.api, ANALISTA_A)
    puestas = cookies_puestas(r)
    assert set(puestas) == {COOKIE_SESION}, "una sola cookie: el token CSRF va en el cuerpo"
    cookie = puestas[COOKIE_SESION].lower()
    assert "secure" in cookie and "path=/" in cookie and "samesite=lax" in cookie and "httponly" in cookie
    assert "domain=" not in cookie, "una cookie __Host- no lleva Domain"
    assert "max-age=43200" in cookie
    vence = parsedate_to_datetime(re.search(r"expires=([^;]+)", cookie).group(1))
    assert abs(vence - datetime.fromisoformat(r.json()["vence_en"])) < timedelta(seconds=2)
    assert r.json()["csrf"] and r.json()["csrf"] == entorno.api.get("/api/identidad/sesion").json()["csrf"]
    inicio = datetime.fromisoformat(r.json()["vence_en"]) - timedelta(hours=12)
    if entorno.backend == "json":
        assert inicio == entorno._reloj.ahora

    entorno.envejecer(timedelta(hours=12, seconds=1))
    assert entorno.api.get("/api/identidad/sesion").status_code == 401
    assert entorno.api.get("/api/identidad/beneficiarios").status_code == 401


@pytest.mark.parametrize("caso", ["clave_erronea", "cuenta_inexistente", "telefono_malformado", "tipo_cruzado"])
def test_datos_incorrectos_o_cuenta_inexistente_dan_la_misma_respuesta(entorno, caso):
    """CA-21: ni el texto ni el código delatan si la cuenta existe."""
    cuerpos = {
        "clave_erronea": ingreso(ANALISTA_A, "esta-no-es-la-clave"),
        "cuenta_inexistente": {"tipo": "correo", "identificador": "nadie@ficticio.test", "clave": "lo-que-sea-12"},
        "telefono_malformado": {"tipo": "telefono", "identificador": "abc", "clave": "135790"},
        "tipo_cruzado": {"tipo": "telefono", "identificador": CUENTAS[ANALISTA_A]["identificador"],
                         "clave": CUENTAS[ANALISTA_A]["clave"]},
    }
    r = entorno.api.post("/api/identidad/sesion", json=cuerpos[caso])
    assert (r.status_code, r.json()) == (401, {"detail": MENSAJE_RECHAZO})
    assert "set-cookie" not in r.headers
    assert entorno.api.get("/api/identidad/sesion").status_code == 401


def test_cinco_fallos_bloquean_quince_minutos_aunque_la_clave_sea_correcta(entorno):
    """CA-22, con los intentos en la auditoría."""
    for _ in range(5):
        assert entrar(entorno.api, COMERCIANTE, "975310").status_code == 401
    assert entrar(entorno.api, COMERCIANTE).status_code == 401, "el sexto se rechaza aunque sea correcto"
    entorno.envejecer(timedelta(minutes=14))
    assert entrar(entorno.api, COMERCIANTE).status_code == 401
    entorno.envejecer(timedelta(minutes=1, seconds=1))
    assert entrar(entorno.api, COMERCIANTE).status_code == 200

    acciones = [(f["accion"], f["detalle"].get("motivo")) for f in entorno.auditoria()]
    assert acciones.count(("acceso.fallido", "clave")) == 5
    assert acciones.count(("acceso.fallido", "bloqueada")) == 2
    assert acciones.count(("acceso.bloqueo", None)) == 1
    assert acciones[-1] == ("acceso.inicio", None)
    texto = json.dumps(entorno.auditoria())
    assert CUENTAS[COMERCIANTE]["identificador"] not in texto and "975310" not in texto


def test_un_acierto_reinicia_el_contador_de_fallos(entorno):
    for _ in range(4):
        entrar(entorno.api, ANALISTA_A, "clave-equivocada-1")
    assert entrar(entorno.api, ANALISTA_A).status_code == 200
    for _ in range(4):
        entrar(entorno.api, ANALISTA_A, "clave-equivocada-1")
    assert entrar(entorno.api, ANALISTA_A).status_code == 200


def test_el_inicio_queda_en_la_auditoria_con_quien_organizacion_y_hora(entorno):
    """CA-13 para el inicio de sesión: quién, de qué organización, qué y cuándo."""
    cuerpo = entrar(entorno.api, ANALISTA_A).json()
    inicio = [f for f in entorno.auditoria() if f["accion"] == "acceso.inicio"][-1]
    assert inicio["detalle"]["usuario_id"] == ANALISTA_A
    assert inicio["detalle"]["organizacion_id"] == cuerpo["organizacion_id"]
    assert inicio["detalle"]["rol"] == "entidad"


def test_en_la_base_no_queda_en_claro_ni_el_identificador_ni_la_clave(entorno):
    entrar(entorno.api, COMERCIANTE)
    guardado = entorno.columnas_de_cuentas()
    for c in CUENTAS.values():
        assert c["identificador"] not in guardado and c["clave"] not in guardado


# ---------------------------------------------------------- usar la sesión

def test_con_la_cookie_las_rutas_privadas_responden_segun_el_rol(entorno):
    entrar(entorno.api, COMERCIANTE)
    r = entorno.api.get("/api/identidad/beneficiarios")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert [b["usuario_id"] for b in r.json()["datos"]] == [COMERCIANTE], "CA-4: solo lo suyo"


def test_la_cookie_manda_sobre_las_cabeceras_simuladas(entorno):
    """CL-1: el rol y la organización no se leen de lo que envía el cliente."""
    entrar(entorno.api, COMERCIANTE)
    falsas = {"X-Traza-Usuario": ADMIN, "X-Traza-Organizacion": "b595d26b-c236-58b1-baf0-af13cb3b461a",
              "X-Traza-Rol": "admin"}
    r = entorno.api.get("/api/identidad/beneficiarios", headers=falsas)
    assert [b["usuario_id"] for b in r.json()["datos"]] == [COMERCIANTE]


@pytest.mark.parametrize("alteracion", [
    lambda v: v[:-2] + ("AA" if not v.endswith("AA") else "BB"),
    lambda v: "v9" + v[2:],
    lambda v: "basura",
    lambda v: v + "x" * 200,
])
def test_una_cookie_alterada_es_como_no_tener_sesion(entorno, alteracion):
    """CL-1, también si además llegan cabeceras simuladas."""
    entrar(entorno.api, ANALISTA_A)
    valor = entorno.api.cookies.get(COOKIE_SESION)
    entorno.api.cookies.clear()
    simuladas = {"X-Traza-Rol": "admin", "X-Traza-Organizacion": "b595d26b-c236-58b1-baf0-af13cb3b461a",
                 "X-Traza-Usuario": ADMIN}
    # Control: la cookie intacta sí entra, y las cabeceras solas (sesión simulada) también.
    assert entorno.api.get("/api/identidad/sesion", headers={"cookie": f"{COOKIE_SESION}={valor}"}).status_code == 200
    assert entorno.api.get("/api/identidad/beneficiarios", headers=simuladas).status_code == 200
    alterada = {"cookie": f"{COOKIE_SESION}={alteracion(valor)}", **simuladas}
    r = entorno.api.get("/api/identidad/beneficiarios", headers=alterada)
    assert r.status_code == 401 and "datos" not in r.text


# ---------------------------------------------------------------- cerrar

def test_cerrar_sesion_exige_csrf_e_invalida_la_cookie_en_el_servidor(entorno):
    """CA-24 y CL-8."""
    csrf = entrar(entorno.api, ENTREGADOR).json()["csrf"]
    vieja = entorno.api.cookies.get(COOKIE_SESION)
    assert entorno.api.post("/api/identidad/sesion/cerrar").status_code == 403
    assert entorno.api.post("/api/identidad/sesion/cerrar", headers={"X-CSRF-Token": "x" + csrf}).status_code == 403
    assert entorno.api.get("/api/identidad/sesion").status_code == 200, "el rechazo no cambió nada"

    r = entorno.api.post("/api/identidad/sesion/cerrar", headers={"X-CSRF-Token": csrf})
    assert r.status_code == 204
    puestas = cookies_puestas(r)
    assert "max-age=0" in puestas[COOKIE_SESION].lower()

    entorno.api.cookies.clear()
    r = entorno.api.get("/api/identidad/sesion", cookies={COOKIE_SESION: vieja})
    assert r.status_code == 401, "la cookie anterior reenviada se trata como sin sesión"
    assert any(f["accion"] == "acceso.cierre" for f in entorno.auditoria())


def test_el_token_csrf_tambien_vale_en_un_formulario_sin_javascript(entorno):
    csrf = entrar(entorno.api, COMERCIANTE).json()["csrf"]
    assert entorno.api.post("/api/identidad/sesion/cerrar", data={"csrf": "otro"}).status_code == 403
    assert entorno.api.post("/api/identidad/sesion/cerrar", data={"csrf": csrf}).status_code == 204


def test_dos_dispositivos_conviven_y_cerrar_uno_no_cierra_el_otro(entorno):
    """CL-10."""
    with TestClient(entorno.api.app, base_url="https://testserver") as otro:
        csrf = entrar(entorno.api, ANALISTA_B).json()["csrf"]
        assert entrar(otro, ANALISTA_B).status_code == 200
        assert entorno.api.post("/api/identidad/sesion/cerrar", headers={"X-CSRF-Token": csrf}).status_code == 204
        assert otro.get("/api/identidad/sesion").status_code == 200


def test_una_membresia_anulada_pierde_acceso_en_la_siguiente_peticion(entorno, personas):
    """CL-2: la anulación queda con fecha, autor y motivo, y la sesión deja de servir."""
    entrar(entorno.api, ANALISTA_A)
    assert entorno.api.get("/api/identidad/sesion").status_code == 200
    with datos.sesion(personas["admin_a"]) as s:
        repo = s.repo("identidad")
        membresia = repo.listar("usuario_organizacion", filtros={"usuario_id": ANALISTA_A})[0]
        anulada = repo.anular("usuario_organizacion", membresia["id"], "salió de la entidad (prueba)")
    assert anulada["anulado_por"] == str(personas["admin_a"].usuario_id)
    assert entorno.api.get("/api/identidad/sesion").status_code == 401
    assert entrar(entorno.api, ANALISTA_A).status_code == 401


def test_iniciar_sesion_desde_otro_sitio_se_rechaza(entorno):
    r = entorno.api.post("/api/identidad/sesion", json=ingreso(ADMIN), headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403 and "set-cookie" not in r.headers


def test_el_ingreso_exige_json(entorno):
    r = entorno.api.post("/api/identidad/sesion", data=ingreso(ADMIN))
    assert r.status_code == 422 and "set-cookie" not in r.headers


# ------------------------------------------------------- sin sesión simulada

# Las únicas rutas sin sesión: la salud, el saludo y el observatorio público, que solo sirve agregados con k de 5.
RUTAS_PUBLICAS = ("/api/health", "/api/hello", "/api/observatorio/cifras", "/api/conversacion/aviso",
                  "/api/oferta/ofertas", "/api/oferta/ofertas/{codigo}",
                  "/api/asistente/bienvenida")  # aviso previo del chat (#23) y saludo de Don Dato (ADR 0015): texto, sin datos de nadie; catálogo de oferta (ADR 0016)


def test_sin_sesion_ninguna_ruta_privada_entrega_datos(escribir_config):
    """CA-5: sin sesión simulada ni cookie, toda ruta privada responde 401 sin datos."""
    escribir_config(seguridad__sesion_simulada=False)
    with TestClient(crear_app(), base_url="https://testserver") as api:
        privadas = [
            ruta for ruta, metodos in api.app.openapi()["paths"].items()
            if "get" in metodos and ruta not in RUTAS_PUBLICAS
        ]
        assert len(privadas) > 10
        cabeceras = {"X-Traza-Rol": "admin", "X-Traza-Organizacion": "b595d26b-c236-58b1-baf0-af13cb3b461a",
                     "X-Traza-Usuario": ADMIN}
        for ruta in privadas:
            r = api.get(ruta.replace("{id}", "00000000-0000-0000-0000-000000000000"), headers=cabeceras)
            assert r.status_code == 401, ruta
            assert "datos" not in r.json(), ruta


def test_en_production_no_hay_cuentas_ficticias(escribir_config):
    escribir_config(environment="production", seguridad__sesion_simulada=False)
    assert cuentas_ficticias() == []


# ------------------------------------------------------- otro origen (ADR 0012)

INTERFAZ = "https://hackathon.arkoiot.com"


def test_desde_el_origen_de_la_interfaz_el_ciclo_completo_funciona_con_credenciales(escribir_config):
    """La interfaz vive en otro origen: CORS con credenciales y CSRF por el cuerpo."""
    escribir_config(cors__allowedOrigins=[INTERFAZ])
    with TestClient(crear_app(), base_url="https://api.arkoiot.com") as api:
        previa = api.options("/api/identidad/sesion/cerrar", headers={
            "Origin": INTERFAZ, "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "x-csrf-token"})
        assert previa.status_code == 204
        assert previa.headers["access-control-allow-origin"] == INTERFAZ
        assert previa.headers["access-control-allow-credentials"] == "true"
        assert "x-csrf-token" in previa.headers["access-control-allow-headers"].lower()

        r = api.post("/api/identidad/sesion", json=ingreso(ANALISTA_A),
                     headers={"Origin": INTERFAZ, "Sec-Fetch-Site": "same-site"})
        assert r.status_code == 200 and r.headers["access-control-allow-credentials"] == "true"
        csrf = r.json()["csrf"]
        assert api.get("/api/identidad/sesion", headers={"Origin": INTERFAZ}).json()["csrf"] == csrf
        cerrar = api.post("/api/identidad/sesion/cerrar", headers={"Origin": INTERFAZ, "X-CSRF-Token": csrf})
        assert cerrar.status_code == 204


def test_un_origen_no_autorizado_no_recibe_permiso_cors(escribir_config):
    escribir_config(cors__allowedOrigins=[INTERFAZ])
    with TestClient(crear_app(), base_url="https://api.arkoiot.com") as api:
        r = api.post("/api/identidad/sesion", json=ingreso(ANALISTA_A), headers={"Origin": "https://otro.example"})
        assert "access-control-allow-origin" not in r.headers


def test_la_sesion_se_consulta_con_la_cookie_y_sin_ella_es_401(entorno):
    assert entorno.api.get("/api/identidad/sesion").status_code == 401
    r = entrar(entorno.api, ENTREGADOR)
    valor = entorno.api.cookies.get(COOKIE_SESION)
    entorno.api.cookies.clear()
    actual = entorno.api.get("/api/identidad/sesion", headers={"cookie": f"{COOKIE_SESION}={valor}"})
    assert actual.status_code == 200 and actual.headers["cache-control"] == "no-store"
    assert actual.json() == r.json()


def test_el_preflight_desde_un_origen_no_autorizado_es_403(escribir_config):
    escribir_config(cors__allowedOrigins=[INTERFAZ])
    with TestClient(crear_app(), base_url="https://api.arkoiot.com") as api:
        previa = api.options("/api/identidad/sesion", headers={
            "Origin": "https://staging.transparencia-1ih.pages.dev.ataque.example",
            "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
        assert previa.status_code == 403
        assert "access-control-allow-origin" not in previa.headers


# ------------------------------------------------- límites por IP, global y cupo

def test_los_fallos_desde_una_ip_se_limitan_sin_tocar_otras(escribir_config):
    """Rociar claves sobre muchos teléfonos desde una IP se corta con 429."""
    from app.nucleo import sesion as s

    cfg = escribir_config(seguridad__acceso={"scrypt_n": 1024, "fallos_por_ip": 3})
    datos.reiniciar()
    for n in range(3):
        with pytest.raises(s.AccesoRechazado):
            s.iniciar("telefono", f"39900000{n:02d}", "135790", ip="203.0.113.7")
    with pytest.raises(s.DemasiadosIntentos):
        s.iniciar("telefono", CUENTAS[COMERCIANTE]["identificador"], CUENTAS[COMERCIANTE]["clave"], ip="203.0.113.7")
    sesion, _ = s.iniciar("telefono", CUENTAS[COMERCIANTE]["identificador"], CUENTAS[COMERCIANTE]["clave"], ip="198.51.100.2")
    assert sesion.claims.rol == "comerciante"
    assert cfg.exists()


def test_el_exceso_global_demora_pero_nunca_rechaza_a_todos(escribir_config):
    """Revisión del #37: muchos clientes fallando no deben dejar a nadie sin entrar."""
    from app.nucleo import limite
    from app.nucleo import sesion as s

    escribir_config(seguridad__acceso={"scrypt_n": 1024, "fallos_globales": 4, "demora_maxima_segundos": 1})
    datos.reiniciar()
    assert limite.LIMITADOR.demora() == 0
    for n in range(8):
        with pytest.raises(s.AccesoRechazado):
            s.iniciar("correo", f"nadie{n}@ficticio.test", "clave-equivocada", ip=f"203.0.113.{n}")
    assert limite.LIMITADOR.demora() == 1.0, "8 fallos con umbral 4: 0,5 s x 2, tope 1 s"
    sesion, _ = s.iniciar("correo", CUENTAS[ADMIN]["identificador"], CUENTAS[ADMIN]["clave"], ip="198.51.100.9")
    assert sesion.claims.rol == "admin"


def test_los_aciertos_no_cuentan_como_fallos(escribir_config):
    from app.nucleo import sesion as s

    escribir_config(seguridad__acceso={"scrypt_n": 1024, "fallos_por_ip": 1})
    datos.reiniciar()
    for _ in range(3):
        s.iniciar("correo", CUENTAS[ADMIN]["identificador"], CUENTAS[ADMIN]["clave"], ip="198.51.100.3")


def test_una_cuenta_valida_no_puede_repetir_inicios_sin_limite(escribir_config):
    """Revisión del #37: cada inicio cuesta un scrypt y una fila de sesión."""
    from app.nucleo import sesion as s

    escribir_config(seguridad__acceso={"scrypt_n": 1024, "exitos_por_cuenta": 3})
    datos.reiniciar()
    for n in range(3):
        s.iniciar("correo", CUENTAS[ADMIN]["identificador"], CUENTAS[ADMIN]["clave"], ip=f"198.51.100.{n}")
    with pytest.raises(s.DemasiadosIntentos):
        s.iniciar("correo", " ADMIN@alcaldia-cali.ficticio.test", CUENTAS[ADMIN]["clave"], ip="198.51.100.77")
    s.iniciar("correo", CUENTAS[ANALISTA_A]["identificador"], CUENTAS[ANALISTA_A]["clave"], ip="198.51.100.77")


def test_un_cliente_no_puede_abrir_sesiones_sin_limite(escribir_config):
    from app.nucleo import sesion as s

    escribir_config(seguridad__acceso={"scrypt_n": 1024, "exitos_por_ip": 2})
    datos.reiniciar()
    s.iniciar("correo", CUENTAS[ADMIN]["identificador"], CUENTAS[ADMIN]["clave"], ip="198.51.100.5")
    s.iniciar("correo", CUENTAS[ANALISTA_A]["identificador"], CUENTAS[ANALISTA_A]["clave"], ip="198.51.100.5")
    with pytest.raises(s.DemasiadosIntentos):
        s.iniciar("correo", CUENTAS[ANALISTA_B]["identificador"], CUENTAS[ANALISTA_B]["clave"], ip="198.51.100.5")


def test_ipv6_se_agrupa_por_red_64(escribir_config):
    from app.nucleo import limite
    from app.nucleo import sesion as s

    assert limite.agrupar_cliente("2001:db8:1:2:aaaa::1") == limite.agrupar_cliente("2001:db8:1:2:ffff::9") == "2001:db8:1:2::/64"
    assert limite.agrupar_cliente("::ffff:203.0.113.4") == "203.0.113.4"
    escribir_config(seguridad__acceso={"scrypt_n": 1024, "fallos_por_ip": 2})
    datos.reiniciar()
    for sufijo in ("1", "2"):
        with pytest.raises(s.AccesoRechazado):
            s.iniciar("correo", "nadie@ficticio.test", "clave-equivocada", ip=f"2001:db8:1:2::{sufijo}")
    with pytest.raises(s.DemasiadosIntentos):
        s.iniciar("correo", CUENTAS[ADMIN]["identificador"], CUENTAS[ADMIN]["clave"], ip="2001:db8:1:2::abcd")
    s.iniciar("correo", CUENTAS[ADMIN]["identificador"], CUENTAS[ADMIN]["clave"], ip="2001:db8:1:3::1")


class _Peticion:
    def __init__(self, directa: str, cabeceras: dict[str, str]) -> None:
        self.client = type("C", (), {"host": directa})()
        self.headers = cabeceras


@pytest.mark.parametrize("directa,cabecera,esperada", [
    ("173.245.48.10", "198.51.100.20", "198.51.100.20"),       # desde Cloudflare: se cree la cabecera
    ("203.0.113.66", "198.51.100.20", "203.0.113.66"),         # no viene de Cloudflare: se ignora
    ("173.245.48.10", "no-es-ip", "173.245.48.10"),            # cabecera ilegible: la directa
    ("2400:cb00::5", "2001:db8:9:9::1", "2001:db8:9:9::/64"),  # Cloudflare por IPv6
])
def test_la_ip_del_cliente_sale_de_la_cabecera_solo_desde_un_proxy_confiable(escribir_config, directa, cabecera, esperada):
    from app.nucleo import limite

    escribir_config(red={"cabecera_ip_cliente": "CF-Connecting-IP", "proxies_confiables": ["173.245.48.0/20", "2400:cb00::/32"]})
    assert limite.ip_cliente(_Peticion(directa, {"CF-Connecting-IP": cabecera})) == esperada


def test_sin_configuracion_de_red_se_usa_la_ip_de_la_conexion():
    from app.nucleo import limite

    assert limite.ip_cliente(_Peticion("203.0.113.66", {"CF-Connecting-IP": "198.51.100.20"})) == "203.0.113.66"


def test_el_limite_responde_429_con_retry_after_por_la_api(escribir_config):
    escribir_config(seguridad__acceso={"scrypt_n": 1024, "fallos_por_ip": 2})
    with TestClient(crear_app(), base_url="https://testserver") as api:
        for _ in range(2):
            assert entrar(api, ANALISTA_A, "clave-equivocada").status_code == 401
        r = entrar(api, ANALISTA_A)
        assert r.status_code == 429 and r.headers["retry-after"] == "900"
        assert "set-cookie" not in r.headers


def test_sin_cupo_de_verificacion_responde_503_y_el_intento_no_cuenta(escribir_config):
    from app.nucleo import limite

    import asyncio
    import threading

    escribir_config(seguridad__acceso={"scrypt_n": 1024, "verificaciones_simultaneas": 1,
                                       "espera_verificacion_segundos": 1})
    with TestClient(crear_app(), base_url="https://testserver") as api:
        # Ocupa el único cupo desde el bucle de eventos de la API, como una verificación en curso.
        ocupado, soltar = threading.Event(), threading.Event()

        async def retener():
            semaforo = limite.semaforo_asincrono()
            await semaforo.acquire()
            ocupado.set()
            while not soltar.is_set():
                await asyncio.sleep(0.01)
            semaforo.release()

        hilo = threading.Thread(target=lambda: api.portal.call(retener))
        hilo.start()
        assert ocupado.wait(2)
        try:
            r = entrar(api, ANALISTA_A, "clave-equivocada")
        finally:
            soltar.set()
            hilo.join()
        assert r.status_code == 503 and "set-cookie" not in r.headers
        assert not any(f["accion"] == "acceso.fallido" for f in datos.almacen()._auditoria)
        assert entrar(api, ANALISTA_A).status_code == 200


def test_cuarenta_intentos_simultaneos_bloquean_tras_exactamente_cinco_fallos(entorno):
    """Carrera de la revisión del PR #34: sin FOR UPDATE se contaban 8 fallos."""
    from concurrent.futures import ThreadPoolExecutor

    from app.nucleo import sesion as s

    def intentar(n: int) -> str:
        try:
            s.iniciar("telefono", CUENTAS[COMERCIANTE]["identificador"], "975310", ip=f"203.0.113.{n % 250}")
        except s.AccesoRechazado:
            return "rechazado"
        except s.Ocupado:
            return "ocupado"
        return "abierta"

    with ThreadPoolExecutor(max_workers=40) as hilos:
        resultados = list(hilos.map(intentar, range(40)))
    assert "abierta" not in resultados
    motivos = [f["detalle"].get("motivo") for f in entorno.auditoria() if f["accion"] == "acceso.fallido"]
    assert motivos.count("clave") == 5, motivos
    assert [f["accion"] for f in entorno.auditoria()].count("acceso.bloqueo") == 1
