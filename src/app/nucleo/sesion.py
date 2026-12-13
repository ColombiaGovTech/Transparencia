"""Sesión de la petición: de dónde salen los claims.

Este es el único componente que decide quién hace una petición. Las rutas piden
`claims_actuales` y nunca leen cookies ni cabeceras de identidad por su cuenta.

Sesión real (issue #12)
    El inicio de sesión deja una cookie en el host de la API:

    __Host-traza-sesion  token opaco y aleatorio. HttpOnly, Secure, SameSite=Lax,
                         Path=/ y vencimiento a las 12 horas (configurable).
                         La base guarda solo su HMAC con la llave de sesión, así
                         que una copia de la base no sirve para fabricar cookies.

    Token CSRF: el HMAC del token de sesión. Llega en el cuerpo de la respuesta de
    inicio de sesión y de GET /api/identidad/sesion (campo `csrf`), porque la
    interfaz vive en otro origen (ADR 0012) y no puede leer cookies del host de la
    API. La interfaz lo guarda en memoria y lo repite en la cabecera X-CSRF-Token
    de toda petición que cambia algo (POST, PUT, PATCH, DELETE); un formulario sin
    JavaScript servido por la API lo lleva en el campo `csrf`. Si no coincide: 403.

    Topología (ADR 0012): la interfaz en hackathon.arkoiot.com llama con
    `credentials: "include"` a api.arkoiot.com. Son el mismo sitio (arkoiot.com),
    así que la cookie con SameSite=Lax viaja. Desde staging en *.pages.dev, que es
    otro sitio, el navegador no la envía: allí se usa la sesión simulada hasta que
    staging tenga un dominio bajo arkoiot.com. El CORS debe nombrar el origen de la
    interfaz (no "*"), porque con "*" el navegador no envía credenciales.

    En cada petición los claims se recalculan en la base a partir de la cuenta y
    su membresía vigentes: una cuenta anulada pierde acceso en la siguiente
    petición (CL-2). El rol y la organización nunca se leen de lo que envía el
    cliente (CL-1). Una cookie alterada, vencida o cerrada es lo mismo que no
    tener sesión.

Enlace de acceso de un solo uso (CA-25)
    Para el comerciante que se registra por WhatsApp. El canal conversacional, con
    la sesión de la organización, pide el enlace por el contrato de identidad
    (`emitir_enlace`); vale 24 horas (`seguridad.acceso.vigencia_enlace_horas`) y
    una sola vez. La interfaz lo recibe en el fragmento de la URL (`#...`, que el
    navegador no envía a ningún servidor) y lo consume con POST
    /api/identidad/enlace. Nunca con GET: la vista previa de WhatsApp abre los
    enlaces que recibe y lo gastaría. Consumirlo crea la cuenta del comerciante sin
    clave y abre su sesión; luego POST /api/identidad/clave, con CSRF, crea la clave
    de seis dígitos (sin dígitos iguales ni seguidos, CL-9). Un segundo uso, un
    enlace vencido o uno reemplazado por otro más nuevo se rechazan.

Sesión simulada (solo datos ficticios)
    Los claims llegan en tres cabeceras X-Traza-Usuario, X-Traza-Organizacion y
    X-Traza-Rol. Solo se acepta con `seguridad.sesion_simulada` en un entorno
    ficticio (local, test o staging): en production la API no arranca con ella y,
    aunque arrancara, aquí no se acepta. Si llega una cookie de sesión, manda la
    cookie y las cabeceras se ignoran.

Sin sesión válida la respuesta es 401: sin claims no se ve nada.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import hmac
import logging
import secrets
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from urllib.parse import parse_qs
from uuid import UUID

from fastapi import HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from ..config import allowed_origins
from . import configuracion, contacto, credenciales, datos, limite, seudonimo
from .claims import ROL_COMERCIANTE, SIN_CLAIMS, Claims
from .datos.protocolo import Fila, Sesion, SesionAcceso

log = logging.getLogger("traza.sesion")

CABECERA_USUARIO = "x-traza-usuario"
CABECERA_ORGANIZACION = "x-traza-organizacion"
CABECERA_ROL = "x-traza-rol"

COOKIE_SESION = "__Host-traza-sesion"
CABECERA_CSRF = "x-csrf-token"
CAMPO_CSRF = "csrf"
METODOS_SEGUROS = frozenset({"GET", "HEAD", "OPTIONS"})

TIPOS_DE_CUENTA = seudonimo.TIPOS_CIEGOS  # telefono (comerciante) y correo (organización y entregador)
MENSAJE_RECHAZO = (
    "Los datos de acceso no son correctos. Si falló cinco veces seguidas, "
    "espere 15 minutos antes de volver a intentarlo."
)

_ETIQUETA_TOKEN = b"traza/sesion"
_ETIQUETA_CSRF = b"traza/csrf"
_ETIQUETA_ENLACE = b"traza/enlace"
MENSAJE_ENLACE_INVALIDO = (
    "Este enlace ya se usó, venció o fue reemplazado por uno más nuevo. "
    "Pida uno nuevo por WhatsApp a la entidad que lo registró."
)
_LARGO_TOKEN = 32


# ------------------------------------------------------------------ tokens

def _hmac(etiqueta: bytes, token: bytes, version: int) -> bytes:
    _, llaves = configuracion.llaves("sesion")
    if version not in llaves:
        raise ValueError("versión de llave de sesión desconocida")
    return hmac.new(llaves[version], etiqueta + b"\x1f" + token, hashlib.sha256).digest()


def _b64url(crudo: bytes) -> str:
    return base64.urlsafe_b64encode(crudo).rstrip(b"=").decode("ascii")


def _de_b64url(texto: str) -> bytes:
    return base64.urlsafe_b64decode(texto + "=" * (-len(texto) % 4))


@dataclass(frozen=True, slots=True)
class _Token:
    version: int
    token: bytes

    @property
    def cookie(self) -> str:
        return f"v{self.version}.{_b64url(self.token)}"

    @property
    def huella(self) -> bytes:
        """Lo único que guarda la base."""
        return _hmac(_ETIQUETA_TOKEN, self.token, self.version)

    @property
    def csrf(self) -> str:
        return _b64url(_hmac(_ETIQUETA_CSRF, self.token, self.version))

    @property
    def huella_enlace(self) -> bytes:
        """Lo que guarda la base de un enlace de acceso (otra etiqueta que la sesión)."""
        return _hmac(_ETIQUETA_ENLACE, self.token, self.version)


def _nuevo_token() -> _Token:
    version, _ = configuracion.llaves("sesion")
    return _Token(version, secrets.token_bytes(_LARGO_TOKEN))


def _leer_token(valor: str | None) -> _Token | None:
    """Interpreta la cookie. Cualquier forma inesperada es lo mismo que no tenerla."""
    if not valor or len(valor) > 100 or not valor.startswith("v") or "." not in valor:
        return None
    version_txt, cuerpo = valor[1:].split(".", 1)
    try:
        version, token = int(version_txt), _de_b64url(cuerpo)
    except (ValueError, binascii.Error):
        return None
    _, llaves = configuracion.llaves("sesion")
    if version not in llaves or len(token) != _LARGO_TOKEN:
        return None
    return _Token(version, token)


# ------------------------------------------------------------------ resultado

@dataclass(frozen=True, slots=True)
class SesionIniciada:
    """Lo que la API devuelve de una sesión real. No lleva el token."""

    claims: Claims
    sesion_id: str
    nombre_visible: str
    vence_en: datetime
    csrf: str
    debe_crear_clave: bool = False

    @classmethod
    def de(cls, s: SesionAcceso, token: _Token, *, debe_crear_clave: bool = False) -> SesionIniciada:
        claims = Claims(UUID(s.usuario_id), UUID(s.organizacion_id), s.rol)
        return cls(claims, s.id, s.nombre_visible, s.vence_en, token.csrf, debe_crear_clave)

    def publica(self) -> dict[str, object]:
        return {
            "rol": self.claims.rol,
            "usuario_id": str(self.claims.usuario_id),
            "organizacion_id": str(self.claims.organizacion_id),
            "nombre": self.nombre_visible,
            "vence_en": self.vence_en.isoformat(),
            "csrf": self.csrf,
            "debe_crear_clave": self.debe_crear_clave,
        }


class AccesoRechazado(Exception):
    """Inicio de sesión rechazado. El mensaje es siempre el mismo (CA-21)."""

    def __init__(self) -> None:
        super().__init__(MENSAJE_RECHAZO)


class DemasiadosIntentos(Exception):
    """La IP o el total pasaron su tope de fallos (`nucleo.limite`): 429."""

    def __init__(self, segundos: int) -> None:
        self.segundos = segundos
        super().__init__(
            "Hay demasiados intentos fallidos desde esta conexión. Espere unos minutos y vuelva a intentarlo."
        )


class EnlaceInvalido(Exception):
    """El enlace no existe, ya se usó, venció o fue reemplazado. El mensaje es siempre el mismo."""

    def __init__(self) -> None:
        super().__init__(MENSAJE_ENLACE_INVALIDO)


class ClaveYaCreada(Exception):
    """La cuenta de la sesión ya tiene clave: este camino solo la crea, no la cambia."""

    def __init__(self) -> None:
        super().__init__("Su cuenta ya tiene clave. Para entrar use su teléfono y esa clave.")


class Ocupado(Exception):
    """No hubo cupo para verificar la clave a tiempo: 503, el intento no cuenta."""

    def __init__(self) -> None:
        super().__init__("El servidor está ocupado verificando otros ingresos. Intente de nuevo en un momento.")


# ------------------------------------------------------------- iniciar y cerrar

def _clave_de_cuenta(tipo: str, identificador: str) -> str:
    """La cuenta para los topes de inicios exitosos: su índice ciego, nunca el dato en claro."""
    try:
        return f"{tipo}:{seudonimo.indice_ciego(tipo, identificador)[0].hex()}"
    except (seudonimo.ContactoInvalido, KeyError):
        return ""


def _antes_de_intentar(cliente: str, cuenta: str) -> float:
    """429 si el cliente o la cuenta pasaron un tope; si no, la demora por exceso global."""
    if limite.LIMITADOR.excedido(cliente, [cuenta] if cuenta else []):
        log.warning("Inicio de sesión limitado por exceso de intentos de un cliente o una cuenta.")
        raise DemasiadosIntentos(configuracion.acceso()["ventana_limite_minutos"] * 60)
    return limite.LIMITADOR.demora()


def _intento(tipo: str, identificador: str, clave: str, cliente: str, cuenta: str) -> tuple[SesionIniciada, str]:
    try:
        resultado = _iniciar(tipo, identificador, clave)
    except AccesoRechazado:
        limite.LIMITADOR.registrar_fallo(cliente)
        raise
    limite.LIMITADOR.registrar_exito(cliente, cuenta)
    return resultado


async def iniciar_async(tipo: str, identificador: str, clave: str, *, ip: str) -> tuple[SesionIniciada, str]:
    """Lo que usa la ruta HTTP. Ninguna espera ocupa un hilo del pool.

    Orden: topes por cliente y por cuenta (429, sin tocar la base); demora si hay
    exceso global de fallos; cupo de verificación con espera corta (503 si no llega,
    sin contar el intento); y la verificación en el pool de hilos.
    """
    cliente, cuenta = limite.agrupar_cliente(ip), _clave_de_cuenta(tipo, identificador)
    demora = _antes_de_intentar(cliente, cuenta)
    if demora:
        await asyncio.sleep(demora)
    semaforo = limite.semaforo_asincrono()
    try:
        await asyncio.wait_for(semaforo.acquire(), timeout=configuracion.acceso()["espera_verificacion_segundos"])
    except TimeoutError:
        raise Ocupado() from None
    try:
        return await run_in_threadpool(_intento, tipo, identificador, clave, cliente, cuenta)
    finally:
        semaforo.release()


def iniciar(tipo: str, identificador: str, clave: str, *, ip: str = "desconocida") -> tuple[SesionIniciada, str]:
    """Versión síncrona, con los mismos topes, para quien no está en el bucle de eventos."""
    cliente, cuenta = limite.agrupar_cliente(ip), _clave_de_cuenta(tipo, identificador)
    demora = _antes_de_intentar(cliente, cuenta)
    if demora:
        time.sleep(demora)
    semaforo = limite.semaforo_de_verificacion()
    if not semaforo.acquire(timeout=configuracion.acceso()["espera_verificacion_segundos"]):
        raise Ocupado()
    try:
        return _intento(tipo, identificador, clave, cliente, cuenta)
    finally:
        semaforo.release()


def _iniciar(tipo: str, identificador: str, clave: str) -> tuple[SesionIniciada, str]:
    """Verifica la clave y abre una sesión. Devuelve la sesión y el valor de la cookie.

    La misma respuesta para cuenta inexistente, clave errónea, cuenta bloqueada y
    cuenta sin membresía vigente. Cada fallo y cada inicio quedan en la auditoría,
    en la misma transacción que el cambio de la cuenta: si la auditoría no se puede
    escribir, el intento no cuenta y la sesión no se abre (CL-3). Quién fue queda
    en el detalle por identificador interno, nunca el teléfono ni el correo.
    """
    parametros = configuracion.acceso()
    if tipo not in TIPOS_DE_CUENTA:
        raise AccesoRechazado()
    try:
        indices = [i for i, _ in seudonimo.indices_ciegos_candidatos(tipo, identificador)]
    except seudonimo.ContactoInvalido:
        credenciales.gastar_tiempo_como_si_verificara(clave)
        raise AccesoRechazado() from None

    resultado: tuple[SesionIniciada, str] | None = None
    with datos.sesion(SIN_CLAIMS) as s:
        acceso = s.acceso()
        repo = s.repo("identidad")
        cuenta = acceso.buscar_cuenta(tipo, indices)
        if cuenta is None:
            credenciales.gastar_tiempo_como_si_verificara(clave)
            repo.auditar("acceso.fallido", "sesion_acceso", None, {"tipo": tipo, "motivo": "sin_cuenta"})
        elif cuenta.hash_clave is None:
            # Cuenta creada por un enlace que aún no tiene clave: con clave no se entra.
            credenciales.gastar_tiempo_como_si_verificara(clave)
            repo.auditar("acceso.fallido", "sesion_acceso", None,
                         {"tipo": tipo, "cuenta_id": cuenta.id, "usuario_id": cuenta.usuario_id, "motivo": "sin_clave"})
        else:
            bloqueada = cuenta.bloqueada_hasta is not None and cuenta.bloqueada_hasta > s.reloj()
            correcta = credenciales.verificar_clave(clave, cuenta.hash_clave)
            base = {"tipo": tipo, "cuenta_id": cuenta.id, "usuario_id": cuenta.usuario_id}
            if bloqueada:
                repo.auditar("acceso.fallido", "sesion_acceso", None, {**base, "motivo": "bloqueada"})
            elif not correcta:
                hasta = acceso.registrar_fallo(
                    cuenta.id, parametros["intentos_maximos"], timedelta(minutes=parametros["bloqueo_minutos"])
                )
                repo.auditar("acceso.fallido", "sesion_acceso", None, {**base, "motivo": "clave"})
                if hasta is not None:
                    repo.auditar("acceso.bloqueo", "cuenta_acceso", cuenta.id, {**base, "hasta": hasta.isoformat()})
            else:
                token = _nuevo_token()
                abierta = acceso.abrir_sesion(
                    cuenta.id, token.huella, token.version, timedelta(hours=parametros["duracion_sesion_horas"])
                )
                if abierta is None:
                    repo.auditar("acceso.fallido", "sesion_acceso", None, {**base, "motivo": "sin_membresia"})
                else:
                    repo.auditar("acceso.inicio", "sesion_acceso", abierta.id, {
                        **base, "organizacion_id": abierta.organizacion_id, "rol": abierta.rol,
                        "vence_en": abierta.vence_en.isoformat(),
                    })
                    resultado = (SesionIniciada.de(abierta, token), token.cookie)
    if resultado is None:
        raise AccesoRechazado()
    return resultado


def resolver(request: Request) -> SesionIniciada | None:
    """La sesión real de la petición, o None. Se calcula una vez por petición."""
    if hasattr(request.state, "traza_sesion"):
        return request.state.traza_sesion
    token = _leer_token(request.cookies.get(COOKIE_SESION))
    resultado = None
    if token is not None:
        with datos.sesion(SIN_CLAIMS) as s:
            vigente = s.acceso().resolver_sesion(token.huella)
            sin_clave = vigente is not None and vigente.rol == ROL_COMERCIANTE \
                and s.acceso().sesion_sin_clave(token.huella)
        resultado = None if vigente is None else SesionIniciada.de(vigente, token, debe_crear_clave=sin_clave)
    request.state.traza_sesion = resultado
    return resultado


def cerrar(request: Request) -> bool:
    """Cierra en el servidor la sesión de la cookie: la cookie vieja deja de servir (CA-24).

    Solo cierra esa sesión; las de otros dispositivos siguen (CL-10).
    """
    token = _leer_token(request.cookies.get(COOKIE_SESION))
    actual = resolver(request)
    if token is None or actual is None:
        return False
    with datos.sesion(SIN_CLAIMS) as s:
        cerrada = s.acceso().cerrar_sesion(token.huella, "cierre por el usuario")
        if cerrada is not None:
            s.repo("identidad").auditar("acceso.cierre", "sesion_acceso", cerrada, {
                "usuario_id": str(actual.claims.usuario_id),
                "organizacion_id": str(actual.claims.organizacion_id),
                "rol": actual.claims.rol,
            })
    request.state.traza_sesion = None
    return cerrada is not None


# ------------------------------------------------------- enlace de un solo uso

@dataclass(frozen=True, slots=True)
class EnlaceEmitido:
    """El enlace para entregar a la persona. `valor` es secreto: no se registra ni se guarda.

    La interfaz lo recibe en el fragmento de su URL (por ejemplo `/acceso#<valor>`) y
    lo consume con POST /api/identidad/enlace.
    """

    enlace_id: str
    valor: str = field(repr=False)
    vence_en: datetime
    telefono: str = field(repr=False)  # a dónde se envía: el que quedó en el registro, no otro


class EnlaceNoEmitido(Exception):
    """No se pudo emitir el enlace. Sin detalle a propósito: no se revela si la persona tiene cuenta."""

    def __init__(self) -> None:
        super().__init__(
            "No se emitió el enlace: la persona no es comerciante vigente de esta organización, "
            "no tiene un registro con teléfono, ya tiene clave, o el teléfono es la cuenta de otra persona."
        )


def solo_por_concesion(s: Sesion, fila: Fila) -> bool:
    """La sesión lee este beneficiario únicamente porque su organización tiene una concesión vigente (CA-26).

    Es de la sesión el que pertenece a su organización, el del registro ciudadano que tomó (la base
    solo lo entrega con la toma) y el propio del comerciante. Cualquier otro que la base entregue es
    del padrón de otra entidad que le concedió su lectura. Quien usa el padrón para otra cosa que no
    sea esa lectura (buscar, emitir un enlace, cruzar) descarta estas filas.
    """
    claims = s.claims
    propio = claims.usuario_id is not None and fila.get("usuario_id") == str(claims.usuario_id)
    propias = {str(claims.organizacion_id), s.organizacion_ciudadana()}
    return fila["organizacion_id"] not in propias and not propio


def _telefono_registrado(s: Sesion, usuario_id: str) -> str | None:
    """El teléfono del registro del comerciante, descifrado de `beneficiario.contacto_cifrado`.

    Se lee con los claims de quien emite, sin el padrón de otra entidad que le haya concedido su
    lectura: ese no se descifra por esta vía. Exactamente un beneficiario vigente de esa persona,
    con teléfono; si no, None. El descifrado pasa por `contacto.leer_contacto`, así que cada lectura
    del teléfono deja su entrada de auditoría de consulta de dato personal (CA-14), además de la del enlace.
    """
    filas = [
        f for f in s.repo("identidad").listar("beneficiario", filtros={"usuario_id": usuario_id})
        if not solo_por_concesion(s, f)
    ]
    if len(filas) != 1 or not filas[0].get("contacto_cifrado"):
        return None
    try:
        telefono = contacto.leer_contacto(s, filas[0], motivo="enlace_de_acceso").get("telefono")
    except (ValueError, TypeError, AttributeError, binascii.Error):
        return None
    return telefono if isinstance(telefono, str) and telefono.strip() else None


def emitir_enlace(s: Sesion, usuario_id: UUID | str) -> EnlaceEmitido:
    """Emite el enlace de un solo uso dentro de la transacción de quien llama.

    Solo con los claims de un administrador u operador de la organización del
    comerciante (lo exige la base). El teléfono NO lo escoge quien emite: es el que
    quedó cifrado en el registro del beneficiario, y el enlace queda atado a él. Así
    un operador no puede crear la cuenta de otra persona con un número suyo. Un
    enlace nuevo anula el anterior sin usar.
    """
    usuario = str(usuario_id)
    telefono = _telefono_registrado(s, usuario)
    emitido = None
    if telefono is not None:
        try:
            indice, version_indice = seudonimo.indice_ciego("telefono", telefono)
        except seudonimo.ContactoInvalido:
            indice = None
        if indice is not None:
            token = _nuevo_token()
            horas = configuracion.acceso()["vigencia_enlace_horas"]
            emitido = s.acceso().emitir_enlace(
                usuario, indice, version_indice, token.huella_enlace, token.version, timedelta(hours=horas)
            )
    if emitido is None:
        s.repo("identidad").auditar("acceso.enlace_rechazado", "enlace_acceso", None, {"usuario_id": usuario})
        raise EnlaceNoEmitido()
    s.repo("identidad").auditar("acceso.enlace_emitido", "enlace_acceso", emitido.id, {
        "usuario_id": usuario, "vence_en": emitido.vence_en.isoformat(),
    })
    return EnlaceEmitido(emitido.id, token.cookie, emitido.vence_en, telefono)


def tomar_membresia(s: Sesion, beneficiario_id: UUID | str) -> bool:
    """Pasa la cuenta de un comerciante del registro ciudadano a la entidad que acaba de tomar su registro.

    Lo llama `identidad.tomar_registro` en la misma transacción que la toma: la membresía de comerciante
    en el registro ciudadano se anula ("tomado por <entidad>") y se crea una vigente en la entidad de
    quien llama, que así puede emitirle el enlace de acceso (`emitir_enlace`). Devuelve False, sin cambiar
    nada, si no corresponde (sin toma vigente, registro que no es ciudadano, o cuenta que ya es de otra
    entidad). La regla y sus permisos viven en la base (`acceso_tomar_membresia`).
    """
    return s.acceso().tomar_membresia(str(beneficiario_id))


def consumir_enlace(valor: str, *, ip: str = "desconocida") -> tuple[SesionIniciada, str]:
    """Usa el enlace una vez y abre la sesión del comerciante. Devuelve la sesión y la cookie.

    Un enlace inválido cuenta como fallo del cliente en los topes de `nucleo.limite`.
    """
    cliente = limite.agrupar_cliente(ip)
    if limite.LIMITADOR.excedido(cliente, []):
        raise DemasiadosIntentos(configuracion.acceso()["ventana_limite_minutos"] * 60)
    enlace = _leer_token(valor)
    resultado: tuple[SesionIniciada, str] | None = None
    with datos.sesion(SIN_CLAIMS) as s:
        repo = s.repo("identidad")
        if enlace is None:
            repo.auditar("acceso.enlace_rechazado", "enlace_acceso", None, {"motivo": "forma"})
        else:
            sesion_token = _nuevo_token()
            horas = configuracion.acceso()["duracion_sesion_horas"]
            abierta = s.acceso().consumir_enlace(
                enlace.huella_enlace, sesion_token.huella, sesion_token.version, timedelta(hours=horas)
            )
            if abierta is None:
                repo.auditar("acceso.enlace_rechazado", "enlace_acceso", None, {"motivo": "invalido"})
            else:
                repo.auditar("acceso.enlace_usado", "sesion_acceso", abierta.id, {
                    "cuenta_id": abierta.cuenta_id, "usuario_id": abierta.usuario_id,
                    "organizacion_id": abierta.organizacion_id, "rol": abierta.rol,
                    "vence_en": abierta.vence_en.isoformat(),
                })
                sin_clave = s.acceso().sesion_sin_clave(sesion_token.huella)
                resultado = (SesionIniciada.de(abierta, sesion_token, debe_crear_clave=sin_clave), sesion_token.cookie)
    if resultado is None:
        limite.LIMITADOR.registrar_fallo(cliente)
        raise EnlaceInvalido()
    return resultado


def _poner_clave(token: _Token, sesion: SesionIniciada, hash_nuevo: str) -> None:
    with datos.sesion(SIN_CLAIMS) as s:
        cuenta = s.acceso().crear_clave(token.huella, hash_nuevo)
        if cuenta is None:
            raise ClaveYaCreada()
        s.repo("identidad").auditar("acceso.clave_creada", "cuenta_acceso", cuenta, {
            "usuario_id": str(sesion.claims.usuario_id), "organizacion_id": str(sesion.claims.organizacion_id),
        })


_CLAVES_EN_CURSO: set[str] = set()
_CANDADO_CLAVES = threading.Lock()


class ClaveEnCurso(Exception):
    """Ya hay una creación de clave en curso para esta sesión: no se gasta otro cálculo."""

    def __init__(self) -> None:
        super().__init__("Ya estamos guardando su clave. Espere un momento.")


@contextmanager
def _una_clave_por_sesion(sesion_id: str) -> Iterator[None]:
    """Varias peticiones en paralelo de la misma sesión no lanzan varios cálculos scrypt."""
    with _CANDADO_CLAVES:
        if sesion_id in _CLAVES_EN_CURSO:
            raise ClaveEnCurso()
        _CLAVES_EN_CURSO.add(sesion_id)
    try:
        yield
    finally:
        with _CANDADO_CLAVES:
            _CLAVES_EN_CURSO.discard(sesion_id)


async def crear_clave_async(request: Request, sesion: SesionIniciada, clave: str) -> None:
    """Crea la clave de seis dígitos de la cuenta de la sesión, si no tenía (CA-25, CL-9).

    Valida la regla antes de gastar un hash; solo la cuenta de esta sesión, de teléfono
    y sin clave, la recibe. El hash corre en el pool de hilos con el mismo cupo que la
    verificación de inicio de sesión.
    """
    credenciales.validar_clave_comerciante(clave)
    token = _leer_token(request.cookies.get(COOKIE_SESION))
    if token is None or not sesion.debe_crear_clave:
        raise ClaveYaCreada()
    with _una_clave_por_sesion(sesion.sesion_id):
        semaforo = limite.semaforo_asincrono()
        try:
            await asyncio.wait_for(semaforo.acquire(), timeout=configuracion.acceso()["espera_verificacion_segundos"])
        except TimeoutError:
            raise Ocupado() from None
        try:
            hash_nuevo = await run_in_threadpool(credenciales.hash_clave, clave)
        finally:
            semaforo.release()
        await run_in_threadpool(_poner_clave, token, sesion, hash_nuevo)


# ------------------------------------------------------------------- cookies

def poner_cookies(response: Response, sesion: SesionIniciada, valor_cookie: str) -> None:
    """Recién abierta la sesión: Max-Age es la duración configurada y Expires, su vencimiento."""
    duracion = configuracion.acceso()["duracion_sesion_horas"] * 3600
    response.set_cookie(
        COOKIE_SESION, valor_cookie, max_age=duracion, expires=sesion.vence_en,
        path="/", secure=True, httponly=True, samesite="lax",
    )


def quitar_cookies(response: Response) -> None:
    response.delete_cookie(COOKIE_SESION, path="/", secure=True, httponly=True, samesite="lax")


# ------------------------------------------------------------------- origen

def origen_permitido(request: Request) -> bool:
    """Si llega `Origin`, debe ser uno de `cors.allowedOrigins` (sin cabecera, se acepta).

    Para el inicio de sesión y el uso del enlace: otro subdominio del mismo sitio no
    debe poder hacer que el navegador de alguien entre con una sesión ajena.
    """
    origen = request.headers.get("origin")
    if origen is None:
        return True
    permitidos = allowed_origins()
    return "*" in permitidos or origen in permitidos


# ------------------------------------------------------------------- CSRF

async def _csrf_recibido(request: Request) -> str | None:
    cabecera = request.headers.get(CABECERA_CSRF)
    if cabecera:
        return cabecera
    tipo = request.headers.get("content-type", "")
    if tipo.startswith("application/x-www-form-urlencoded"):
        # Starlette guarda el cuerpo leído: la ruta lo vuelve a leer sin problema.
        campos = parse_qs((await request.body()).decode("utf-8", "replace"), max_num_fields=200)
        valores = campos.get(CAMPO_CSRF)
        return valores[0] if valores and len(valores) == 1 else None
    return None


async def verificar_csrf(request: Request, sesion: SesionIniciada) -> None:
    """403 si una petición que cambia algo no trae el token CSRF de su sesión (CL-8)."""
    if request.method in METODOS_SEGUROS:
        return
    recibido = await _csrf_recibido(request)
    if not recibido or not hmac.compare_digest(recibido.encode(), sesion.csrf.encode()):
        raise HTTPException(status_code=403, detail="Falta el token CSRF de la sesión o no coincide.")


# ------------------------------------------------------------------- dependencia

def _claims_simulados(request: Request) -> Claims:
    cabeceras = request.headers
    try:
        usuario = cabeceras.get(CABECERA_USUARIO)
        organizacion = cabeceras.get(CABECERA_ORGANIZACION)
        claims = Claims(
            usuario_id=UUID(usuario) if usuario else None,
            organizacion_id=UUID(organizacion) if organizacion else None,
            rol=cabeceras.get(CABECERA_ROL) or None,
        )
    except ValueError:
        raise HTTPException(status_code=401, detail="Cabeceras de sesión simulada inválidas.") from None
    if not claims.autenticado:
        raise HTTPException(status_code=401, detail="No hay sesión.")
    return claims


async def sesion_actual(request: Request, response: Response) -> SesionIniciada:
    """Dependencia: la sesión real (no la simulada). Para las rutas de la propia sesión."""
    response.headers["cache-control"] = "no-store"
    sesion = resolver(request)
    if sesion is None:
        raise HTTPException(status_code=401, detail="No hay sesión.")
    await verificar_csrf(request, sesion)
    return sesion


async def claims_actuales(request: Request, response: Response) -> Claims:
    """Dependencia de FastAPI: los claims de quien hace la petición.

    Toda vista con sesión sale con `Cache-Control: no-store`.
    """
    response.headers["cache-control"] = "no-store"
    if COOKIE_SESION in request.cookies:
        return (await sesion_actual(request, response)).claims
    if configuracion.sesion_simulada():
        return _claims_simulados(request)
    raise HTTPException(status_code=401, detail="No hay sesión.")
