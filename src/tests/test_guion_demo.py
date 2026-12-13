"""Guion de demo del MVP de punta a punta contra el backend JSON.

Recorre la historia de Juan (docs/producto/mvp-traza.md, docs/desarrollo/guion-demo.md):
registro, QR, importación de la fundación, conciliación, puntaje, jornada, asignación,
confirmación con QR y observatorio. Personaje, documento, teléfono y archivo son
FICTICIOS.

Cada escritura se intenta en tres niveles, en este orden:

1. La ruta HTTP propuesta en `RUTAS`, si ya está montada en la app.
2. La función del `contrato.py` del módulo dueño, si ya no lanza `NotImplementedError`.
3. Una simulación rotulada con el issue que la reemplaza. La simulación solo escribe en
   las tablas del módulo dueño, con el repositorio del núcleo, como lo haría el contrato.

Las verificaciones de cada paso van siempre por la API con la sesión simulada (cabeceras
X-Traza-*), de modo que la prueba pasa hoy y sigue pasando cuando cada carril reemplace
su simulación. Con `pytest -s` imprime qué nivel corrió cada paso.

Una etapa solo puede correr simulada si figura en `ETAPAS_SIMULADAS`; quien cierra su
issue la quita de la lista y desde entonces la prueba exige la versión real. Con
`TRAZA_GUION_ESTRICTO=1` falla si queda cualquier etapa simulada.
"""

from __future__ import annotations

import csv
import inspect
import io
import json
import os
import re
import secrets
import warnings
import uuid
from collections.abc import Callable
from datetime import date
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.modulos.auditoria import contrato as auditoria
from app.modulos.conciliacion import contrato as conciliacion
from app.modulos.entregas import contrato as entregas
from app.modulos.identidad import contrato as identidad
from app.modulos.ingesta import contrato as ingesta
from app.modulos.observatorio import contrato as observatorio
from app.modulos.puntaje import contrato as puntaje
from app.modulos.registro import contrato as registro
from app.nucleo import datos
from app.nucleo.claims import Claims
from app.nucleo.datos.protocolo import Conflicto, Prohibido
from app.nucleo.seudonimo import cifrar_campo, seudonimo_documento

# ------------------------------------------------------------------ persona FICTICIA

JUAN_USUARIO = uuid.uuid5(uuid.NAMESPACE_URL, "traza:guion-demo:juan")
JUAN_DOCUMENTO = ("CC", "FICTICIO001")
JUAN_CONTACTO = {"telefono": "3000000000", "aviso": "FICTICIO"}
JUAN_NEGOCIO = {
    "nombre": "Miscelánea Juan (FICTICIO)",
    "actividad": "miscelánea",
    # Punto dentro de la celda CALI-001 de la semilla. Nunca sale por la API pública.
    "ubicacion": {"type": "Point", "coordinates": [-76.5309, 3.4512]},
}
ZONA_JUAN = "CALI-001"
TIPO_RECUPERACION = "kit de recuperación"
TIPO_ALIMENTOS = "kit de alimentos"
ARCHIVO_FUNDACION = "fundacion_esperanza_diciembre_FICTICIO.csv"
K_ANONIMATO = 5  # ADR 0008: mínimo de personas distintas por zona

# Pesos iniciales de docs/flujos/puntaje-recepcion-previa.md.
PESO_CONFIRMADA = 0.95

# Rutas propuestas para las escrituras del guion (docs/desarrollo/guion-demo.md).
# Si un carril monta otra ruta, la prueba cae al contrato y sigue pasando.
RUTAS: dict[str, tuple[str, str]] = {
    "registrar": ("POST", "/api/registro/registros"),
    "emitir_qr": ("GET", "/api/registro/mi-qr"),
    "importar": ("POST", "/api/ingesta/importaciones"),
    "senales": ("GET", "/api/conciliacion/senales-registro-ciudadano"),
    "tomar": ("POST", "/api/identidad/tomas"),
    "coincidencias": ("GET", "/api/conciliacion/importaciones/{id}/coincidencias"),
    "resolver": ("POST", "/api/conciliacion/coincidencias/{id}/resolucion"),
    "puntaje": ("GET", "/api/puntaje/beneficiarios/{id}"),
    "crear_jornada": ("POST", "/api/entregas/jornadas"),
    "candidatos": ("GET", "/api/entregas/jornadas/{id}/candidatos"),
    "incluir": ("POST", "/api/entregas/jornadas/{id}/entregas"),
    "asignar": ("POST", "/api/entregas/entregas/{id}/entregador"),
    "estado": ("POST", "/api/entregas/entregas/{id}/estado"),
    "confirmar": ("POST", "/api/entregas/entregas/{id}/confirmacion"),
    "cifras": ("GET", "/api/observatorio/cifras"),
}

SENSIBLES = ("seudonimo_documento", "contacto_cifrado", "version_llave")

# Etapas que hoy pueden correr simuladas por la prueba misma, con el issue que las hace reales
# (spec y GitHub). Quien cierra uno de esos issues quita su etapa de aquí: desde ese momento la
# prueba falla si la etapa vuelve a correr simulada.
#
# Está vacía: todas las etapas corren por ruta o por contrato (base-simulaciones). Los contratos
# siguen siendo implementaciones de referencia marcadas `# SIMULADO: lo reemplaza el issue #N`;
# lo que cada una espera de su issue está en docs/desarrollo/contratos.md. Etapas y sus issues:
# beneficiario [03] #12 y [06] #23; negocio [05] #13 (ya real); qr [07] #24; importacion [09] #15;
# conciliacion [10] #16 (incluye la señal y la toma del registro ciudadano, [03] #12); puntaje
# [11] #17; jornada y candidatos [12] #18; estado [13] #19; confirmacion [13] #19 y [15] #25;
# observatorio [14] #20.
ETAPAS_SIMULADAS: dict[str, str] = {}

# Funciones de contrato que respaldan cada etapa. Desde el #50 cada módulo trae su
# propia simulación detrás del contrato, marcada `# SIMULADO: lo reemplaza el issue #N`
# (docs/desarrollo/contratos.md). El guion la detecta por esa marca, en la función y
# en la docstring de la ruta, así que una etapa que corre por la API puede seguir
# siendo simulada. Se nombran como texto para leerlas en el momento de la prueba.
_CONTRATOS: dict[str, Any] = {
    "identidad": identidad, "registro": registro, "ingesta": ingesta, "conciliacion": conciliacion,
    "puntaje": puntaje, "entregas": entregas, "observatorio": observatorio,
}

DEPENDENCIAS: dict[str, tuple[str, ...]] = {
    "beneficiario": ("identidad.crear_beneficiario",),
    "negocio": ("registro.registrar_negocio",),
    "qr": ("registro.qr_del_comerciante", "registro.resolver_qr"),
    "importacion": ("ingesta.importar_archivo",),
    "conciliacion": ("conciliacion.buscar_coincidencias", "conciliacion.resolver_coincidencia"),
    "puntaje": ("puntaje.puntaje_de", "puntaje.ordenar_por_puntaje"),
    "jornada": ("entregas.crear_jornada", "entregas.incluir_en_jornada", "entregas.asignar_entregador"),
    "candidatos": ("entregas.candidatos_de_jornada", "puntaje.ordenar_por_puntaje"),
    "estado": ("entregas.cambiar_estado",),
    "confirmacion": ("entregas.confirmar_con_qr",),
    "observatorio": ("observatorio.cifras_por_zona", "observatorio.publicar_corte",
                     "entregas.conteos_confirmadas_por_zona"),
    "toma": ("identidad.tomar_registro",),
}

_MARCA = re.compile(r"SIMULADO\b(.*)")


def marca_simulada(fn: Callable[..., Any]) -> str | None:
    """Issue que reemplaza una función marcada SIMULADO, o None si no lleva la marca.

    Mira la docstring y los comentarios pegados encima de la definición (y de sus
    decoradores), que es donde la convención del #50 pone la marca.
    """
    fn = inspect.unwrap(fn)
    try:
        archivo = inspect.getsourcefile(fn)
        _, inicio = inspect.getsourcelines(fn)
    except (OSError, TypeError):
        return None
    textos = [inspect.getdoc(fn) or ""]
    if archivo:
        with open(archivo, encoding="utf-8") as f:
            lineas = f.read().split("\n")
        i = inicio - 2
        while i >= 0 and lineas[i].strip().startswith("#"):
            textos.append(lineas[i])
            i -= 1
    return _issue_de_marca("\n".join(textos))


def _issue_de_marca(texto: str) -> str | None:
    marca = _MARCA.search(texto)
    if marca is None:
        return None
    numeros = re.findall(r"\d+", marca.group(1))
    return " y ".join(f"#{n}" for n in dict.fromkeys(numeros)) or "sin issue"


# Con TRAZA_GUION_ESTRICTO=1 la prueba falla si alguna etapa corrió simulada. En modo
# simulado las reglas se comprueban contra la simulación y no prueban nada del sistema.
ESTRICTO = "TRAZA_GUION_ESTRICTO"


def cabeceras(claims: Claims | None) -> dict[str, str]:
    if claims is None:
        return {}
    return {
        "X-Traza-Usuario": str(claims.usuario_id),
        "X-Traza-Organizacion": str(claims.organizacion_id),
        "X-Traza-Rol": claims.rol or "",
    }


def probabilidad(fila: dict[str, Any] | None) -> float:
    """Probabilidad de un puntaje. El nombre del campo lo fija el issue 11 (#17)."""
    if fila is None:
        return 0.0
    return float(fila["probabilidad"])


# ------------------------------------------------------------------ el guion


class Guion:
    """Ejecuta cada paso en el nivel más real disponible y anota cuál corrió."""

    def __init__(self, api: TestClient) -> None:
        self.api = api
        self.bitacora: list[tuple[str, str]] = []
        self.simuladas: set[str] = set()
        # etapa -> issue de la simulación que corre detrás del contrato o de la ruta
        self.simuladas_en_modulo: dict[str, str] = {}
        # Estado de las simulaciones: desaparece cuando el contrato real existe.
        self._qr: dict[str, str] = {}
        self._evidencias: dict[str, list[tuple[str, float]]] = {}
        self._coincidencias: dict[str, dict[str, Any]] = {}

    # ------------------------------------------------------------- niveles

    def montada(self, clave: str) -> bool:
        metodo, ruta = RUTAS[clave]
        # El esquema OpenAPI trae también las rutas de los routers incluidos, que `app.routes` ya no aplana.
        return metodo.lower() in self.api.app.openapi()["paths"].get(ruta, {})

    def ejecutar(
        self,
        paso: str,
        *,
        etapa: str,
        simulacion: Callable[[], Any],
        ruta: str | None = None,
        por_api: Callable[[], Any] | None = None,
        contrato: Callable[[], Any] | None = None,
    ) -> Any:
        if ruta and por_api and self.montada(ruta):
            self.bitacora.append((paso, f"API {' '.join(RUTAS[ruta])}{self._en_modulo(etapa, ruta)}"))
            return por_api()
        if contrato is not None:
            try:
                resultado = contrato()
            except NotImplementedError:
                pass
            else:
                self.bitacora.append((paso, f"contrato{self._en_modulo(etapa)}"))
                return resultado
        self.simulada(etapa, paso)
        return simulacion()

    def _en_modulo(self, etapa: str, ruta: str | None = None) -> str:
        """Detecta la marca SIMULADO en la ruta usada y en los contratos de la etapa."""
        issues: list[str] = []
        if ruta is not None:
            metodo, camino = RUTAS[ruta]
            operacion = self.api.app.openapi()["paths"][camino][metodo.lower()]
            marca = _issue_de_marca(f"{operacion.get('summary', '')}\n{operacion.get('description', '')}")
            if marca:
                issues.append(marca)
        for nombre in DEPENDENCIAS.get(etapa, ()):
            modulo, funcion = nombre.split(".")
            marca = marca_simulada(getattr(_CONTRATOS[modulo], funcion))
            if marca:
                issues.append(marca)
        if not issues:
            return ""
        numeros = dict.fromkeys(n for i in issues for n in re.findall(r"#\d+", i))
        texto = " y ".join(numeros) or "sin issue"
        self.simuladas_en_modulo[etapa] = texto
        return f", SIMULADO en el módulo hasta {texto}"

    def simulada(self, etapa: str, paso: str) -> None:
        """Anota que una etapa corrió simulada; falla si su issue ya no figura como pendiente."""
        if etapa not in ETAPAS_SIMULADAS:
            pytest.fail(f"La etapa {etapa!r} ({paso}) ya no figura en ETAPAS_SIMULADAS y sigue simulada.")
        self.simuladas.add(etapa)
        self.bitacora.append((paso, f"SIMULADO hasta {ETAPAS_SIMULADAS[etapa]}"))

    def cerrar(self) -> None:
        """Modo estricto y aviso de etapas que ya no necesitan figurar como simuladas."""
        if os.environ.get(ESTRICTO) == "1" and (self.simuladas or self.simuladas_en_modulo):
            detalle = [f"{e} ({ETAPAS_SIMULADAS[e]})" for e in sorted(self.simuladas)]
            detalle += [f"{e} (en el módulo, {i})" for e, i in sorted(self.simuladas_en_modulo.items())]
            pytest.fail(f"{ESTRICTO}=1 y corrieron simuladas: {', '.join(detalle)}")
        sobrantes = set(ETAPAS_SIMULADAS) - self.simuladas
        if sobrantes:
            warnings.warn(
                f"Etapas que ya corren reales y pueden salir de ETAPAS_SIMULADAS: {', '.join(sorted(sobrantes))}",
                stacklevel=2,
            )

    def rechaza(self, paso: str, **niveles: Any) -> bool:
        """True si la operación se rechaza en el nivel que corra."""
        try:
            self.ejecutar(paso, **niveles)
        except NotImplementedError:
            raise
        except Exception:  # noqa: BLE001 - el tipo exacto del rechazo lo fija cada contrato
            return True
        return False

    # ------------------------------------------------------------- utilidades

    def http(self, metodo: str, ruta: str, claims: Claims | None, **kw: Any) -> Any:
        respuesta = self.api.request(metodo, ruta, headers={**cabeceras(claims), **kw.pop("headers", {})}, **kw)
        if respuesta.status_code >= 400:
            raise RuntimeError(f"{metodo} {ruta} respondió {respuesta.status_code}: {respuesta.text[:200]}")
        return respuesta.json() if respuesta.content else None

    def leer(self, ruta: str, claims: Claims | None, esperado: int = 200) -> Any:
        respuesta = self.api.get(ruta, headers=cabeceras(claims))
        assert respuesta.status_code == esperado, f"GET {ruta}: {respuesta.status_code} {respuesta.text[:200]}"
        return respuesta.json()

    @staticmethod
    def en_sesion(claims: Claims, fn: Callable[[Any], Any]) -> Any:
        with datos.sesion(claims) as s:
            return fn(s)

    # ------------------------------------------------------------- simulaciones

    def sim_puntaje(self, beneficiario_id: str, tipo_apoyo: str) -> float:
        """Noisy-OR de docs/flujos/puntaje-recepcion-previa.md sobre las evidencias simuladas."""
        resto = 1.0
        for tipo, peso in self._evidencias.get(str(beneficiario_id), []):
            if tipo == tipo_apoyo:
                resto *= 1 - peso
        return round(1 - resto, 4)

    def sim_evidencia(self, beneficiario_id: str, tipo_apoyo: str, peso: float) -> None:
        self._evidencias.setdefault(str(beneficiario_id), []).append((tipo_apoyo, peso))

    def resolver_qr(self, codigo: str) -> str | None:
        try:
            encontrado = self.en_sesion(self.quien_escanea, lambda s: registro.resolver_qr(s, codigo))
        except NotImplementedError:
            self.simulada("qr", "   resolver QR")
            return self._qr.get(codigo)
        return None if encontrado is None else str(encontrado)

    quien_escanea: Claims  # el entregador, que no necesita ver el padrón; la fija la prueba


@pytest.fixture
def api():
    with TestClient(crear_app()) as cliente:
        yield cliente


def test_guion_de_juan_de_punta_a_punta(api, personas, ids, capsys):
    g = Guion(api)
    alcaldia, fundacion = personas["entidad_a"], personas["entidad_b"]
    admin, entregador = personas["admin_a"], personas["entregador_a"]
    juan = Claims(JUAN_USUARIO, UUID(ids.org_a), "comerciante")
    g.quien_escanea = entregador

    def cifras_publicas(paso: str) -> list[dict[str, Any]]:
        return g.ejecutar(
            paso,
            etapa="observatorio",
            ruta="cifras",
            por_api=lambda: g.http("GET", RUTAS["cifras"][1], None)["datos"],
            contrato=lambda: g.en_sesion(admin, observatorio.cifras_por_zona),
            simulacion=lambda: simular_corte(g, (alcaldia, fundacion)),
        )

    corte_antes = {c["zona_codigo"]: c for c in cifras_publicas("0. corte público inicial")}

    # --- 1. Juan se registra por chat; su audio llega transcrito ----------------------
    # La transcripción (ADR 0005) y la extracción con modelo (ADR 0011) son del issue [06];
    # aquí entra el resumen que Juan ya confirmó. Se registra por su cuenta: queda en la
    # organización de registro ciudadano y ninguna entidad lo ve hasta que una lo toma.
    # Sin la ruta del chat, el paso usa los dos contratos por separado: el beneficiario
    # es de identidad ([03] #12) y el negocio de registro ([05] #13, ya real).
    if g.montada("registrar"):
        registrado = g.ejecutar(
            "1. registro por chat",
            etapa="beneficiario",
            ruta="registrar",
            por_api=lambda: g.http("POST", RUTAS["registrar"][1], juan, json={
                "canal": "chat", "tipo_documento": JUAN_DOCUMENTO[0], "numero_documento": JUAN_DOCUMENTO[1],
                "contacto": JUAN_CONTACTO, "negocio": JUAN_NEGOCIO, "acepta_tratamiento": True,
            }),
            simulacion=lambda: pytest.fail("la ruta del chat está montada"),
        )
        juan_id = str(registrado["beneficiario_id"])
    else:
        def beneficiario_simulado(s) -> dict[str, Any]:
            b_id = str(uuid.uuid4())
            seudonimo, version = seudonimo_documento(*JUAN_DOCUMENTO)
            contacto = cifrar_campo(json.dumps(JUAN_CONTACTO), tabla="beneficiario", campo="contacto_cifrado", id_fila=b_id)
            return s.repo("identidad").insertar("beneficiario", {
                "id": b_id, "organizacion_id": s.organizacion_ciudadana(), "usuario_id": str(JUAN_USUARIO),
                "seudonimo_documento": seudonimo, "version_llave": version, "contacto_cifrado": contacto,
            })

        beneficiario = g.ejecutar(
            "1a. beneficiario por chat",
            etapa="beneficiario",
            contrato=lambda: g.en_sesion(juan, lambda s: identidad.crear_beneficiario(
                s, tipo_documento=JUAN_DOCUMENTO[0], numero_documento=JUAN_DOCUMENTO[1],
                contacto=JUAN_CONTACTO, usuario_id=JUAN_USUARIO)),
            simulacion=lambda: g.en_sesion(juan, beneficiario_simulado),
        )
        juan_id = str(beneficiario["id"])
        g.ejecutar(
            "1b. negocio con su zona",
            etapa="negocio",
            contrato=lambda: g.en_sesion(juan, lambda s: registro.registrar_negocio(
                s, beneficiario_id=UUID(juan_id), **JUAN_NEGOCIO)),
            simulacion=lambda: g.en_sesion(juan, lambda s: s.repo("registro").insertar("negocio", {
                "organizacion_id": s.organizacion_ciudadana(), "beneficiario_id": juan_id,
                "zona_codigo": ZONA_JUAN, **JUAN_NEGOCIO})),
        )

    # El otro canal del paso 1, el formulario web sin JavaScript del #39, responde por la API.
    formulario = api.get("/api/registro/web")
    assert formulario.status_code == 200 and "<form" in formulario.text

    # Juan ve su perfil por la API y no salen columnas sensibles.
    perfil = g.leer(f"/api/identidad/beneficiarios/{juan_id}", juan)
    assert perfil["id"] == juan_id and not set(SENSIBLES) & set(perfil)
    negocios = g.leer("/api/registro/negocios", juan)["datos"]
    negocio_juan = next(n for n in negocios if n["beneficiario_id"] == juan_id)
    assert negocio_juan["zona_codigo"] == ZONA_JUAN, "la zona la asigna PostGIS al registrar (issue [05])"
    # Ninguna entidad lo ve por defecto: ni su perfil ni su negocio.
    for entidad in (alcaldia, fundacion):
        g.leer(f"/api/identidad/beneficiarios/{juan_id}", entidad, esperado=404)
        assert juan_id not in {n["beneficiario_id"] for n in g.leer("/api/registro/negocios", entidad)["datos"]}

    # --- 2. Recibe su perfil y su QR ---------------------------------------------------
    def emitir_simulado() -> str:
        codigo = secrets.token_urlsafe(24)
        g._qr[codigo] = juan_id
        return codigo

    qr = g.ejecutar(
        "2. QR del beneficiario",
        etapa="qr",
        ruta="emitir_qr",
        por_api=lambda: g.http(RUTAS["emitir_qr"][0], RUTAS["emitir_qr"][1], juan)["codigo"],
        contrato=lambda: g.en_sesion(juan, lambda s: registro.qr_del_comerciante(s)["codigo"]),
        simulacion=emitir_simulado,
    )
    assert len(qr) >= 16, "el QR es aleatorio y opaco"
    for dato in (*JUAN_DOCUMENTO, JUAN_CONTACTO["telefono"], juan_id, "Juan"):
        assert dato not in qr, "el QR no lleva datos personales (regla 2)"
    # Solo el comerciante ve su QR: ninguna otra sesión lo resuelve hasta que su entidad tome el registro (paso 8).
    assert g.resolver_qr(qr) is None

    # --- 3. La fundación sube su archivo; Juan aparece con un kit de alimentos ---------
    archivo = io.StringIO()
    escritor = csv.writer(archivo)
    escritor.writerow(["Nombre completo", "Cédula", "Nombre del local", "Celular", "Ciudad", "Tipo de ayuda", "Fecha entrega"])
    escritor.writerow(["Juan Ficticio", JUAN_DOCUMENTO[1], JUAN_NEGOCIO["nombre"], JUAN_CONTACTO["telefono"], "Cali", TIPO_ALIMENTOS, "2026-12-05"])
    escritor.writerow(["Rosa Ficticia", "FICTICIO002", "Panadería Rosa (FICTICIO)", "3000000001", "Cali", TIPO_ALIMENTOS, "2026-12-05"])
    contenido = archivo.getvalue().encode("utf-8")

    def importar_simulado() -> str:
        importacion = str(uuid.uuid4())

        def hacer(s):
            for fila in csv.DictReader(io.StringIO(contenido.decode("utf-8"))):
                seudonimo, version = seudonimo_documento("CC", fila["Cédula"])
                s.repo("ingesta").insertar("registro_ayuda", {
                    "organizacion_id": str(fundacion.organizacion_id),
                    "seudonimo_documento": seudonimo, "version_llave": version,
                    "ciudad": fila["Ciudad"], "tipo_apoyo": fila["Tipo de ayuda"],
                    "fecha": fila["Fecha entrega"], "estado_entrega": "entregado",
                    "archivo_origen": ARCHIVO_FUNDACION, "certeza": 0.8,
                })

        g.en_sesion(fundacion, hacer)
        return importacion

    importacion_id = g.ejecutar(
        "3a. importación de la fundación",
        etapa="importacion",
        ruta="importar",
        por_api=lambda: g.http("POST", RUTAS["importar"][1], fundacion,
                               files={"archivo": (ARCHIVO_FUNDACION, contenido, "text/csv")},
                               data={"certeza_fuente": "0.8"})["importacion_id"],
        contrato=lambda: g.en_sesion(fundacion, lambda s: ingesta.importar_archivo(
            s, nombre_archivo=ARCHIVO_FUNDACION, contenido=contenido, certeza_fuente=0.8)),
        simulacion=importar_simulado,
    )
    registros = g.leer("/api/ingesta/registros-ayuda", fundacion)["datos"]
    assert any(r["archivo_origen"] == ARCHIVO_FUNDACION for r in registros)
    assert not any(set(SENSIBLES) & set(r) for r in registros)

    # --- 3b. La Fundación recibe la señal de que existe un registro que podría ser el de una persona de
    # su archivo, y lo toma para verlo completo. Sin datos personales hasta que lo toma (ADR 0006).
    def sin_simulacion() -> Any:
        pytest.fail("La señal y la toma del registro ciudadano no tienen simulación: las hacen los contratos (#12 y #16).")

    senales = g.ejecutar(
        "3b. señal del registro ciudadano",
        etapa="conciliacion",
        ruta="senales",
        por_api=lambda: g.http("GET", RUTAS["senales"][1], fundacion)["datos"],
        contrato=lambda: g.en_sesion(fundacion, conciliacion.senales_de_registro_ciudadano),
        simulacion=sin_simulacion,
    )
    senal = next((f for f in senales if f["registro_ciudadano_id"] == juan_id), None)
    assert senal is not None, "el archivo de la Fundación trae a Juan: debe recibir la señal"
    assert senal["clase"] in ("posible duplicado", "posible complemento")
    assert set(senal) == {"registro_ciudadano_id", "clase", "senal"}, "la señal no lleva datos personales"
    texto_senales = json.dumps(senales, ensure_ascii=False)
    for dato in (*JUAN_DOCUMENTO, JUAN_CONTACTO["telefono"], JUAN_NEGOCIO["nombre"], "Juan"):
        assert dato not in texto_senales, f"la señal expone {dato!r}"
    # La Alcaldía no conoce a Juan: ni siquiera recibe la señal.
    assert juan_id not in {f["registro_ciudadano_id"] for f in g.leer(RUTAS["senales"][1], alcaldia)["datos"]}

    motivo_fundacion = "Juan figura en nuestro archivo de diciembre con un kit de alimentos (FICTICIO)"
    toma_fundacion = g.ejecutar(
        "3b. la Fundación toma el registro",
        etapa="toma",
        ruta="tomar",
        por_api=lambda: g.http("POST", RUTAS["tomar"][1], fundacion,
                               json={"beneficiario_id": juan_id, "motivo": motivo_fundacion}),
        contrato=lambda: g.en_sesion(fundacion, lambda s: identidad.tomar_registro(s, UUID(juan_id), motivo_fundacion)),
        simulacion=sin_simulacion,
    )
    assert toma_fundacion["tomado_por"] == str(fundacion.usuario_id) and toma_fundacion["motivo"] == motivo_fundacion
    assert toma_fundacion["creado_en"] and toma_fundacion["anulado_en"] is None, "queda quién, cuándo y por qué"
    visto = g.leer(f"/api/identidad/beneficiarios/{juan_id}", fundacion)
    assert visto["id"] == juan_id and not set(SENSIBLES) & set(visto)
    g.leer(f"/api/identidad/beneficiarios/{juan_id}", alcaldia, esperado=404)  # solo quien lo tomó

    def coincidencias_simuladas() -> list[dict[str, Any]]:
        # Regla exacta por seudónimo (ADR 0006). La simulación lee el padrón con la sesión
        # de la alcaldía; el cruce real entre entidades lo define el issue [10].
        seudonimo, _ = seudonimo_documento(*JUAN_DOCUMENTO)
        c_id = str(uuid.uuid4())
        g._coincidencias[c_id] = {"id": c_id, "beneficiario_id": juan_id, "banda": "muy alta",
                                  "tipo_apoyo": TIPO_ALIMENTOS, "certeza": 0.8, "seudonimo": seudonimo}
        return [{k: v for k, v in g._coincidencias[c_id].items() if k != "seudonimo"}]

    coincidencias = g.ejecutar(
        "3b. conciliación propone a Juan",
        etapa="conciliacion",
        ruta="coincidencias",
        por_api=lambda: g.http("GET", RUTAS["coincidencias"][1].format(id=importacion_id), fundacion)["datos"],
        contrato=lambda: g.en_sesion(fundacion, lambda s: conciliacion.buscar_coincidencias(s, UUID(str(importacion_id)))),
        simulacion=coincidencias_simuladas,
    )
    assert coincidencias, "el motor detecta que Juan podría aparecer en el archivo"
    coincidencia = coincidencias[0]
    assert coincidencia["banda"] in ("muy alta", "media")

    def resolver_simulado() -> dict[str, Any]:
        c = g._coincidencias[coincidencia["id"]]
        g.sim_evidencia(c["beneficiario_id"], c["tipo_apoyo"], c["certeza"])
        return {**coincidencia, "resolucion": "confirmada"}

    g.ejecutar(
        "3c. una persona confirma la coincidencia",
        etapa="conciliacion",
        ruta="resolver",
        por_api=lambda: g.http("POST", RUTAS["resolver"][1].format(id=coincidencia["id"]), fundacion,
                               json={"resolucion": "confirmada"}),
        contrato=lambda: g.en_sesion(fundacion, lambda s: conciliacion.resolver_coincidencia(
            s, UUID(coincidencia["id"]), "confirmada")),
        simulacion=resolver_simulado,
    )

    # --- 3d. La Alcaldía va a ordenar una jornada con Juan: para verlo, lo toma con su propio motivo.
    # El guion le da el identificador porque Juan no coincide con nada del padrón de la Alcaldía: hoy no
    # hay otra vía para que una entidad descubra un registro ciudadano sin coincidencia (ver contratos.md).
    motivo_alcaldia = "Juan es un comerciante afectado de la zona CALI-001 que la jornada debe considerar (FICTICIO)"
    g.ejecutar(
        "3d. la Alcaldía toma el registro",
        etapa="toma",
        ruta="tomar",
        por_api=lambda: g.http("POST", RUTAS["tomar"][1], alcaldia,
                               json={"beneficiario_id": juan_id, "motivo": motivo_alcaldia}),
        contrato=lambda: g.en_sesion(alcaldia, lambda s: identidad.tomar_registro(s, UUID(juan_id), motivo_alcaldia)),
        simulacion=sin_simulacion,
    )
    assert g.leer(f"/api/identidad/beneficiarios/{juan_id}", alcaldia)["id"] == juan_id

    def puntaje_de(beneficiario_id: str, tipo_apoyo: str, programa_id: str) -> float:
        return g.ejecutar(
            f"   puntaje de {tipo_apoyo}",
            etapa="puntaje",
            ruta="puntaje",
            por_api=lambda: probabilidad(g.http(
                "GET", RUTAS["puntaje"][1].format(id=beneficiario_id), alcaldia,
                params={"tipo_apoyo": tipo_apoyo, "programa_id": programa_id})),
            contrato=lambda: probabilidad(g.en_sesion(alcaldia, lambda s: puntaje.puntaje_de(
                s, UUID(beneficiario_id), tipo_apoyo, UUID(programa_id)))),
            simulacion=lambda: g.sim_puntaje(beneficiario_id, tipo_apoyo),
        )

    programa_alimentos = next(p["id"] for p in g.leer("/api/entregas/programas", alcaldia)["datos"]
                              if p["tipo_apoyo"] == TIPO_ALIMENTOS)
    sube_alimentos = puntaje_de(juan_id, TIPO_ALIMENTOS, programa_alimentos)
    queda_recuperacion = puntaje_de(juan_id, TIPO_RECUPERACION, ids.programa_a)
    assert sube_alimentos > 0, "sube su puntaje para alimentos"
    assert queda_recuperacion == 0, "un kit de alimentos no sube el puntaje de kits de recuperación"

    # --- 4. La alcaldía crea una jornada de kits de recuperación ------------------------
    jornada_datos = {"programa_id": ids.programa_a, "zona_codigo": ZONA_JUAN,
                     "nombre": "Jornada guion demo (FICTICIO)", "fecha": date(2026, 12, 20)}
    jornada = g.ejecutar(
        "4a. crear jornada",
        etapa="jornada",
        ruta="crear_jornada",
        por_api=lambda: g.http("POST", RUTAS["crear_jornada"][1], alcaldia,
                               json={**jornada_datos, "fecha": jornada_datos["fecha"].isoformat()}),
        contrato=lambda: g.en_sesion(alcaldia, lambda s: entregas.crear_jornada(
            s, programa_id=UUID(ids.programa_a), zona_codigo=ZONA_JUAN,
            nombre=jornada_datos["nombre"], fecha=jornada_datos["fecha"])),
        simulacion=lambda: g.en_sesion(alcaldia, lambda s: s.repo("entregas").insertar("jornada", {
            **jornada_datos, "organizacion_id": str(alcaldia.organizacion_id)})),
    )
    jornada_id = str(jornada["id"])
    assert g.leer(f"/api/entregas/jornadas/{jornada_id}", alcaldia)["zona_codigo"] == ZONA_JUAN

    def candidatos_simulados() -> list[str]:
        # El contrato no tiene "candidatos de una jornada": se arman con los negocios de la
        # zona (lectura por la API) y el orden del puntaje.
        en_zona = list(dict.fromkeys(
            n["beneficiario_id"] for n in g.leer("/api/registro/negocios", alcaldia)["datos"]
            if n["zona_codigo"] == ZONA_JUAN))
        try:
            return [str(b) for b in g.en_sesion(alcaldia, lambda s: puntaje.ordenar_por_puntaje(
                s, UUID(ids.programa_a), [UUID(b) for b in en_zona]))]
        except NotImplementedError:
            g.simulada("puntaje", "   ordenar por puntaje")
            return sorted(en_zona, key=lambda b: g.sim_puntaje(b, TIPO_RECUPERACION))

    candidatos = g.ejecutar(
        "4b. candidatos ordenados por puntaje",
        etapa="candidatos",
        ruta="candidatos",
        por_api=lambda: [c["beneficiario_id"] for c in
                         g.http("GET", RUTAS["candidatos"][1].format(id=jornada_id), alcaldia)["datos"]],
        simulacion=candidatos_simulados,
    )
    assert juan_id in candidatos, "el puntaje ordena, nunca excluye"
    puntajes = {b: puntaje_de(b, TIPO_RECUPERACION, ids.programa_a) for b in candidatos}
    assert puntajes[juan_id] == min(puntajes.values()), "Juan queda arriba de la lista"
    assert [puntajes[b] for b in candidatos] == sorted(puntajes.values()), "lista de menor a mayor probabilidad"

    entrega = g.ejecutar(
        "4c. incluir a Juan en la jornada",
        etapa="jornada",
        ruta="incluir",
        por_api=lambda: g.http("POST", RUTAS["incluir"][1].format(id=jornada_id), alcaldia,
                               json={"beneficiario_ids": [juan_id]})["datos"][0],
        simulacion=lambda: g.en_sesion(alcaldia, lambda s: s.repo("entregas").insertar("entrega", {
            "organizacion_id": str(alcaldia.organizacion_id), "jornada_id": jornada_id,
            "beneficiario_id": juan_id, "estado": "programada"})),
    )
    entrega_id = str(entrega["id"])
    assert g.leer(f"/api/entregas/entregas/{entrega_id}", alcaldia)["estado"] == "programada"

    # --- 5. Asigna un entregador; el entregador ve la entrega en su lista ----------------
    def actualizar_simulado(cambios: dict[str, Any]) -> dict[str, Any]:
        return g.en_sesion(alcaldia, lambda s: s.repo("entregas").actualizar("entrega", entrega_id, cambios))

    g.ejecutar(
        "5. asignar entregador",
        etapa="jornada",
        ruta="asignar",
        por_api=lambda: g.http("POST", RUTAS["asignar"][1].format(id=entrega_id), alcaldia,
                               json={"entregador_id": ids.entregador}),
        contrato=lambda: g.en_sesion(alcaldia, lambda s: entregas.asignar_entregador(
            s, UUID(entrega_id), UUID(ids.entregador))),
        simulacion=lambda: actualizar_simulado({"entregador_id": ids.entregador, "estado": "asignada"}),
    )
    lista_entregador = g.leer("/api/entregas/entregas", entregador)["datos"]
    mia = next(e for e in lista_entregador if e["id"] == entrega_id)
    assert mia["estado"] == "asignada"
    assert all(e["entregador_id"] == ids.entregador for e in lista_entregador), "solo ve las suyas"

    # --- 6. Inicia la ruta (el mapa operativo es diferenciador, [16] #21) ---------------
    g.ejecutar(
        "6. iniciar ruta",
        etapa="estado",
        ruta="estado",
        por_api=lambda: g.http("POST", RUTAS["estado"][1].format(id=entrega_id), entregador,
                               json={"estado": "en_camino"}),
        contrato=lambda: g.en_sesion(entregador, lambda s: entregas.cambiar_estado(s, UUID(entrega_id), "en_camino")),
        simulacion=lambda: actualizar_simulado({"estado": "en_camino"}),
    )
    assert g.leer(f"/api/entregas/entregas/{entrega_id}", entregador)["estado"] == "en_camino"

    # --- 7. Aviso de proximidad: diferenciador sin issue imprescindible; el guion salta. --
    g.bitacora.append(("7. aviso de proximidad", "OMITIDO (diferenciador)"))

    # --- 8. Se escanea el QR y se confirma -----------------------------------------------
    def confirmar_simulado(codigo: str) -> dict[str, Any]:
        actual = g.leer(f"/api/entregas/entregas/{entrega_id}", alcaldia)
        if g.resolver_qr(codigo) != actual["beneficiario_id"]:
            raise Prohibido("El QR no pertenece a esta entrega.")
        if actual["estado"] == "confirmada":
            raise Conflicto("La entrega ya fue confirmada.")
        fila = actualizar_simulado({"estado": "confirmada"})
        g.sim_evidencia(juan_id, TIPO_RECUPERACION, PESO_CONFIRMADA)
        return fila

    def confirmar(paso: str, codigo: str, clave: str) -> dict[str, Any]:
        return g.ejecutar(
            paso,
            etapa="confirmacion",
            ruta="confirmar",
            por_api=lambda: g.http("POST", RUTAS["confirmar"][1].format(id=entrega_id), entregador,
                                   json={"codigo_qr": codigo}, headers={"Idempotency-Key": clave}),
            contrato=lambda: g.en_sesion(entregador, lambda s: entregas.confirmar_con_qr(s, UUID(entrega_id), codigo)),
            simulacion=lambda: confirmar_simulado(codigo),
        )

    assert g.rechaza(
        "8a. QR ajeno se rechaza", etapa="confirmacion", ruta="confirmar",
        por_api=lambda: g.http("POST", RUTAS["confirmar"][1].format(id=entrega_id), entregador,
                               json={"codigo_qr": "qr-que-no-existe"}, headers={"Idempotency-Key": "guion-ajeno"}),
        contrato=lambda: g.en_sesion(entregador, lambda s: entregas.confirmar_con_qr(
            s, UUID(entrega_id), "qr-que-no-existe")),
        simulacion=lambda: confirmar_simulado("qr-que-no-existe"),
    ), "un QR ajeno o inexistente no confirma"
    assert g.leer(f"/api/entregas/entregas/{entrega_id}", alcaldia)["estado"] == "en_camino"

    assert g.resolver_qr(qr) == juan_id, "con el registro tomado, el entregador de la Alcaldía resuelve el QR de Juan"
    confirmar("8b. confirmar con el QR de Juan", qr, "guion-confirmar-1")
    assert g.leer(f"/api/entregas/entregas/{entrega_id}", alcaldia)["estado"] == "confirmada"

    def eventos_de_la_entrega() -> list[dict[str, Any]]:
        # El rechazo de un escaneo queda en la auditoría (CL-6, issue 19): no es un evento de la entrega.
        return [e for e in g.leer("/api/auditoria/eventos", admin)["datos"]
                if e["entidad_id"] == entrega_id and e["accion"] != "entrega.escaneo_rechazado"]

    eventos_antes = eventos_de_la_entrega()
    try:
        confirmar("8c. segunda confirmación", qr, "guion-confirmar-2")
    except Exception:  # noqa: BLE001 - rechazar el segundo intento es válido
        pass
    assert len(eventos_de_la_entrega()) == len(eventos_antes), "una entrega no se confirma dos veces"
    assert puntaje_de(juan_id, TIPO_RECUPERACION, ids.programa_a) > 0, "al confirmar sube su puntaje"

    # Cada importación, vinculación y confirmación queda en la auditoría, y la cadena cuadra.
    auditados = {e["entidad_id"] for e in g.leer("/api/auditoria/eventos", admin)["datos"]}
    assert {juan_id, jornada_id, entrega_id} <= auditados
    assert g.en_sesion(admin, auditoria.verificar_cadena) is None

    # --- 9. El observatorio se actualiza en el siguiente corte ---------------------------
    g.ejecutar(
        "9a. publicar corte",
        etapa="observatorio",
        contrato=lambda: g.en_sesion(admin, observatorio.publicar_corte),
        simulacion=lambda: None,
    )
    corte = cifras_publicas("9b. cifras públicas")
    texto = json.dumps(corte, ensure_ascii=False)
    for prohibido in (juan_id, str(JUAN_USUARIO), entrega_id, JUAN_DOCUMENTO[1], JUAN_CONTACTO["telefono"],
                      JUAN_NEGOCIO["nombre"], "coordinates", *SENSIBLES):
        assert prohibido not in texto, f"el corte público expone {prohibido!r}"
    zona = next(c for c in corte if c["zona_codigo"] == ZONA_JUAN)
    antes = corte_antes.get(ZONA_JUAN, {}).get("entregas_confirmadas")
    despues = zona["entregas_confirmadas"]
    if isinstance(despues, int) and isinstance(antes, int):
        assert despues > antes, "suben las ayudas confirmadas de la zona"
    else:
        assert despues == f"menos de {K_ANONIMATO}", "con menos de 5 personas la cifra se suprime (ADR 0008)"

    with capsys.disabled():
        print("\n\nGuion de demo: nivel que corrió cada paso")
        for paso, nivel in g.bitacora:
            print(f"  {paso:<45} {nivel}")
    g.cerrar()


def test_modo_estricto_falla_si_queda_una_etapa_simulada(api, monkeypatch):
    monkeypatch.setitem(ETAPAS_SIMULADAS, "etapa_de_prueba", "[00] #0")
    g = Guion(api)
    g.simulada("etapa_de_prueba", "paso de prueba")
    monkeypatch.setenv(ESTRICTO, "1")
    with pytest.raises(pytest.fail.Exception, match=r"etapa_de_prueba \(\[00\] #0\)"):
        g.cerrar()


def test_etapa_que_salio_de_la_lista_no_puede_correr_simulada(api):
    with pytest.raises(pytest.fail.Exception, match="ya no figura"):
        Guion(api).simulada("etapa_cerrada", "paso de prueba")


# SIMULADO: lo reemplaza el issue #99
def _funcion_simulada_de_ejemplo() -> None:
    """Función de ejemplo con la marca de la convención del #50."""


def _funcion_real_de_ejemplo() -> None:
    """Función de ejemplo sin marca."""


def test_el_detector_reconoce_la_marca_simulado():
    assert marca_simulada(_funcion_simulada_de_ejemplo) == "#99"
    assert marca_simulada(_funcion_real_de_ejemplo) is None
    assert _issue_de_marca("Cambia el estado. SIMULADO (issues 19 y 25).") == "#19 y #25"


def test_cada_dependencia_declarada_existe_en_su_contrato():
    for etapa, nombres in DEPENDENCIAS.items():
        for nombre in nombres:
            modulo, funcion = nombre.split(".")
            assert callable(getattr(_CONTRATOS[modulo], funcion, None)), f"{etapa}: {nombre}"


def test_modo_estricto_falla_con_simulacion_dentro_del_modulo(api, monkeypatch):
    g = Guion(api)
    g.simuladas_en_modulo["jornada"] = "#18"
    monkeypatch.setenv(ESTRICTO, "1")
    with pytest.raises(pytest.fail.Exception, match=r"jornada \(en el módulo, #18\)"):
        g.cerrar()


def simular_corte(g: Guion, entidades: tuple[Claims, ...]) -> list[dict[str, Any]]:
    """Corte público simulado hasta el issue [14] #20: agregados por zona con k >= 5.

    Cuenta personas distintas con negocio en la zona y entregas confirmadas en jornadas
    de la zona. El real se calcula en la base con supresión secundaria.
    """
    personas: dict[str, set[str]] = {}
    confirmadas: dict[str, int] = {}
    for claims in entidades:
        for n in g.leer("/api/registro/negocios", claims)["datos"]:
            if n["zona_codigo"]:
                personas.setdefault(n["zona_codigo"], set()).add(n["beneficiario_id"])
        zona_de = {j["id"]: j["zona_codigo"] for j in g.leer("/api/entregas/jornadas", claims)["datos"]}
        for e in g.leer("/api/entregas/entregas", claims)["datos"]:
            if e["estado"] == "confirmada":
                z = zona_de[e["jornada_id"]]
                confirmadas[z] = confirmadas.get(z, 0) + 1

    def publicar(valor: int, zona: str) -> int | str:
        return valor if len(personas.get(zona, ())) >= K_ANONIMATO else f"menos de {K_ANONIMATO}"

    zonas = [z["codigo"] for z in g.leer("/api/observatorio/zonas", entidades[0])["datos"]]
    return [
        {
            "zona_codigo": z,
            "negocios_registrados": publicar(len(personas.get(z, ())), z),
            "entregas_confirmadas": publicar(confirmadas.get(z, 0), z),
        }
        for z in zonas
    ]
