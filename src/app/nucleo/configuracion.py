"""Validación de la configuración al arrancar y acceso tipado a sus claves.

La API se detiene si falta una clave obligatoria y registra solo sus nombres,
nunca sus valores (ADR 0003). Los valores de las llaves no aparecen en ningún
mensaje de error.
"""

from __future__ import annotations

import base64
import binascii
import copy
import ipaddress
import logging
from typing import Any

from ..config import get_config

log = logging.getLogger("traza.configuracion")

BACKENDS = ("json", "postgres")
# La sesión simulada y las cuentas ficticias solo existen en estos entornos, que
# trabajan siempre con datos ficticios. Production queda fuera con cualquier backend.
ENTORNOS_FICTICIOS = ("local", "test", "staging")
# Llaves versionadas: (nombre, longitud exacta o None, longitud mínima).
BLOQUES_DE_LLAVES = (
    ("seudonimo", None, 32),     # HMAC del documento
    ("cifrado", 32, 0),          # AES-256-GCM por campo
    ("indice_ciego", None, 32),  # HMAC del teléfono y el correo, distinta de la del documento
    ("sesion", None, 32),        # firma de sesiones, CSRF y pimienta de las claves
)
# Parámetros de acceso con su valor por defecto (issue #12) y sus límites.
ACCESO_POR_DEFECTO = {
    "duracion_sesion_horas": 12,
    "intentos_maximos": 5,
    "bloqueo_minutos": 15,
    "vigencia_enlace_horas": 24,
    "vigencia_concesion_dias": 30,  # concesión de lectura entre entidades (CA-26)
    "scrypt_n": 2**17,  # OWASP: scrypt N=2^17, r=8, p=1 (128 MiB por verificación)
    "verificaciones_simultaneas": 2,  # tope de scrypt a la vez: 2 x 128 MiB
    "espera_verificacion_segundos": 3,
    "fallos_por_ip": 20,  # por IPv4 o red IPv6 /64: 429 para ese cliente
    "exitos_por_ip": 30,
    "exitos_por_cuenta": 10,
    "fallos_globales": 500,  # umbral de la demora creciente; nunca rechaza a todos
    "demora_maxima_segundos": 5,
    "ventana_limite_minutos": 15,
}
_ACCESO_LIMITES = {
    "duracion_sesion_horas": (1, 24 * 30),
    "intentos_maximos": (1, 100),
    "bloqueo_minutos": (1, 24 * 60),
    "vigencia_enlace_horas": (1, 24 * 7),
    "vigencia_concesion_dias": (1, 365),
    "scrypt_n": (2**10, 2**20),
    "verificaciones_simultaneas": (1, 16),
    "espera_verificacion_segundos": (1, 10),
    "fallos_por_ip": (1, 10_000),
    "exitos_por_ip": (1, 10_000),
    "exitos_por_cuenta": (1, 1_000),
    "fallos_globales": (1, 1_000_000),
    "demora_maxima_segundos": (1, 30),
    "ventana_limite_minutos": (1, 24 * 60),
}
# Las llaves de ejemplo del repositorio llevan este prefijo al decodificarlas.
PREFIJO_LLAVE_DE_EJEMPLO = b"EJEMPLO-INSEGURO"
LONGITUD_MINIMA_HMAC = 32
LONGITUD_CIFRADO = 32  # AES-256


class ConfigInvalida(RuntimeError):
    """La configuración no permite arrancar. Lleva solo nombres de claves."""

    def __init__(self, faltantes: list[str], invalidas: list[str]) -> None:
        self.faltantes = faltantes
        self.invalidas = invalidas
        partes = []
        if faltantes:
            partes.append("Faltan las claves: " + ", ".join(faltantes))
        if invalidas:
            partes.append("Claves con valor inválido: " + ", ".join(invalidas))
        super().__init__(". ".join(partes))


def _obtener(config: dict[str, Any], ruta: str) -> Any:
    actual: Any = config
    for parte in ruta.split("."):
        if not isinstance(actual, dict) or parte not in actual:
            return None
        actual = actual[parte]
    return actual


def _decodificar_llave(valor: Any) -> bytes | None:
    if not isinstance(valor, str) or not valor:
        return None
    try:
        return base64.b64decode(valor, validate=True)
    except (binascii.Error, ValueError):
        return None


def _validar_llaves(
    config: dict[str, Any], nombre: str, longitud_exacta: int | None, minima: int,
    faltantes: list[str], invalidas: list[str],
) -> list[str]:
    """Valida un bloque versionado de llaves. Devuelve las rutas con llave de ejemplo."""
    base = f"seguridad.{nombre}"
    ejemplos: list[str] = []
    activa = _obtener(config, f"{base}.version_activa")
    llaves = _obtener(config, f"{base}.llaves")

    if activa is None:
        faltantes.append(f"{base}.version_activa")
    elif isinstance(activa, bool) or not isinstance(activa, int) or activa < 1:
        invalidas.append(f"{base}.version_activa")

    if not isinstance(llaves, dict) or not llaves:
        faltantes.append(f"{base}.llaves")
        return ejemplos

    for version, valor in llaves.items():
        ruta = f"{base}.llaves.{version}"
        crudo = _decodificar_llave(valor)
        largo_ok = crudo is not None and (
            len(crudo) == longitud_exacta if longitud_exacta else len(crudo) >= minima
        )
        if not str(version).isdigit() or int(version) < 1 or not largo_ok:
            invalidas.append(ruta)
        elif crudo is not None and crudo.startswith(PREFIJO_LLAVE_DE_EJEMPLO):
            ejemplos.append(ruta)

    if isinstance(activa, int) and not isinstance(activa, bool) and str(activa) not in llaves:
        faltantes.append(f"{base}.llaves.{activa}")
    return ejemplos


def _llaves_repetidas(config: dict[str, Any]) -> list[str]:
    """Rutas de las llaves cuyo valor se repite en otro bloque.

    Cada bloque cumple una función: el índice ciego del teléfono con la llave del documento se
    podría cruzar con el seudónimo (CA-17), y la de cifrado o la de sesión no deben servir de
    HMAC para nada más. Solo se informan nombres de claves, nunca valores.
    """
    vistas: dict[bytes, str] = {}
    repetidas: list[str] = []
    for nombre, _, _ in BLOQUES_DE_LLAVES:
        llaves = _obtener(config, f"seguridad.{nombre}.llaves")
        if not isinstance(llaves, dict):
            continue
        for version, valor in llaves.items():
            crudo = _decodificar_llave(valor)
            if crudo is None:
                continue
            ruta = f"seguridad.{nombre}.llaves.{version}"
            previa = vistas.get(crudo)
            if previa is not None and previa.split(".")[1] != nombre:
                repetidas.append(f"{ruta} (repite {previa})")
            vistas.setdefault(crudo, ruta)
    return repetidas


def _redes_validas(valores: list[Any]) -> bool:
    try:
        for v in valores:
            if not isinstance(v, str):
                return False
            ipaddress.ip_network(v, strict=False)
    except ValueError:
        return False
    return True


def validar(config: dict[str, Any] | None = None) -> None:
    """Lanza ConfigInvalida con los nombres de las claves que faltan o son inválidas."""
    config = get_config() if config is None else config
    faltantes: list[str] = []
    invalidas: list[str] = []

    backend = _obtener(config, "datos.backend")
    if backend is not None and backend not in BACKENDS:
        invalidas.append("datos.backend")
    backend = backend if backend in BACKENDS else "json"

    persistir = _obtener(config, "datos.json_persistir")
    if persistir is not None and not isinstance(persistir, bool):
        invalidas.append("datos.json_persistir")
    if persistir is True and not _obtener(config, "datos.json_ruta_estado"):
        faltantes.append("datos.json_ruta_estado")

    if backend == "postgres":
        url = _obtener(config, "database.url")
        if not url:
            faltantes.append("database.url")
        elif not isinstance(url, str) or not url.startswith(("postgresql://", "postgres://")):
            invalidas.append("database.url")

    simulada = _obtener(config, "seguridad.sesion_simulada")
    if simulada is not None and not isinstance(simulada, bool):
        invalidas.append("seguridad.sesion_simulada")

    ejemplos: list[str] = []
    for nombre, exacta, minima in BLOQUES_DE_LLAVES:
        ejemplos += _validar_llaves(config, nombre, exacta, minima, faltantes, invalidas)

    invalidas += _llaves_repetidas(config)

    acceso = _obtener(config, "seguridad.acceso")
    if acceso is not None and not isinstance(acceso, dict):
        invalidas.append("seguridad.acceso")
    elif isinstance(acceso, dict):
        for clave, valor in acceso.items():
            limites = _ACCESO_LIMITES.get(clave)
            if limites is None or isinstance(valor, bool) or not isinstance(valor, int) \
                    or not limites[0] <= valor <= limites[1]:
                invalidas.append(f"seguridad.acceso.{clave}")

    red_cfg = _obtener(config, "red")
    if red_cfg is not None:
        if not isinstance(red_cfg, dict) or set(red_cfg) - {"cabecera_ip_cliente", "proxies_confiables"}:
            invalidas.append("red")
        else:
            cabecera = red_cfg.get("cabecera_ip_cliente")
            proxies = red_cfg.get("proxies_confiables")
            if cabecera is not None and (not isinstance(cabecera, str) or not cabecera.strip()):
                invalidas.append("red.cabecera_ip_cliente")
            if proxies is not None and (not isinstance(proxies, list) or not _redes_validas(proxies)):
                invalidas.append("red.proxies_confiables")
            if cabecera and not proxies:
                # Leer la cabecera de cualquiera permitiría inventarse la IP.
                faltantes.append("red.proxies_confiables")

    # En production no se aceptan llaves de ejemplo, con cualquier backend: son
    # públicas (están en el repositorio). En los demás entornos solo se advierte.
    entorno_cfg = config.get("environment") or "local"
    if ejemplos:
        if entorno_cfg == "production":
            invalidas.extend(f"{ruta} (llave de ejemplo)" for ruta in ejemplos)
        else:
            log.warning("Se usan llaves de ejemplo en: %s", ", ".join(ejemplos))
    # La sesión simulada solo vale en local, pruebas y staging, que trabajan con
    # datos ficticios. En production se rechaza con cualquier backend, y en un
    # entorno desconocido también: ante la duda, no hay sesión simulada.
    if simulada is True:
        if entorno_cfg not in ENTORNOS_FICTICIOS:
            invalidas.append(
                f"seguridad.sesion_simulada (solo se admite en {', '.join(ENTORNOS_FICTICIOS)})"
            )
        else:
            log.warning("La sesión simulada está activa: solo para datos ficticios.")

    if faltantes or invalidas:
        raise ConfigInvalida(faltantes, invalidas)


# ---------------------------------------------------------------- accesores

def entorno() -> str:
    return str(get_config().get("environment") or "local")


def backend_datos() -> str:
    return _obtener(get_config(), "datos.backend") or "json"


def entorno_ficticio() -> bool:
    """Local, pruebas o staging: datos ficticios, admite sesión simulada y cuentas de prueba."""
    return entorno() in ENTORNOS_FICTICIOS


def sesion_simulada() -> bool:
    # Doble cerrojo: además de la validación al arrancar, nunca fuera de un entorno ficticio.
    return _obtener(get_config(), "seguridad.sesion_simulada") is True and entorno_ficticio()


def acceso() -> dict[str, int]:
    """Parámetros de inicio de sesión y bloqueo, con sus valores por defecto."""
    propios = _obtener(get_config(), "seguridad.acceso") or {}
    return {clave: int(propios.get(clave, defecto)) for clave, defecto in ACCESO_POR_DEFECTO.items()}


def vigencia_concesion_dias() -> int:
    """Días que dura por defecto una concesión de lectura entre entidades (30 si no se configura)."""
    return acceso()["vigencia_concesion_dias"]


def limites_de_acceso(clave: str) -> tuple[int, int]:
    """Mínimo y máximo que admite un parámetro de `seguridad.acceso`."""
    return _ACCESO_LIMITES[clave]


def red() -> tuple[str | None, list[ipaddress.IPv4Network | ipaddress.IPv6Network]]:
    """Cabecera con la IP del cliente y redes de los proxies que pueden enviarla."""
    cfg = _obtener(get_config(), "red") or {}
    cabecera = cfg.get("cabecera_ip_cliente") or None
    redes = [ipaddress.ip_network(v, strict=False) for v in cfg.get("proxies_confiables") or []]
    return cabecera, redes


def datos_json() -> dict[str, Any]:
    datos = _obtener(get_config(), "datos") or {}
    return {
        "persistir": datos.get("json_persistir") is True,
        "ruta_estado": datos.get("json_ruta_estado") or "",
    }


def database() -> dict[str, Any]:
    cfg = _obtener(get_config(), "database") or {}
    return {
        "url": cfg.get("url"),
        "pool_min": int(cfg.get("pool_min") or 1),
        "pool_max": int(cfg.get("pool_max") or 5),
    }


def seccion(nombre: str) -> dict[str, Any]:
    """Copia del bloque de primer nivel de `appsettings.json` con ese nombre.

    Es la forma en que un módulo lee su propia configuración sin abrir el archivo ni
    importar `app.config`. Devuelve `{}` si el bloque no existe o no es un objeto. No valida
    nada y no registra ni imprime valores: un bloque puede traer llaves (ADR 0003). La copia es
    profunda, así que modificarla no altera la configuración cargada ni la de otros módulos.
    """
    bloque = get_config().get(nombre)
    return copy.deepcopy(bloque) if isinstance(bloque, dict) else {}


def llaves(nombre: str) -> tuple[int, dict[int, bytes]]:
    """Versión activa y todas las llaves decodificadas de un bloque de `BLOQUES_DE_LLAVES`."""
    config = get_config()
    base = f"seguridad.{nombre}"
    activa = _obtener(config, f"{base}.version_activa")
    crudas = _obtener(config, f"{base}.llaves")
    if not isinstance(activa, int) or not isinstance(crudas, dict):
        raise ConfigInvalida([f"{base}.version_activa", f"{base}.llaves"], [])
    decodificadas: dict[int, bytes] = {}
    for version, valor in crudas.items():
        crudo = _decodificar_llave(valor)
        if crudo is None:
            raise ConfigInvalida([], [f"{base}.llaves.{version}"])
        decodificadas[int(version)] = crudo
    if activa not in decodificadas:
        raise ConfigInvalida([f"{base}.llaves.{activa}"], [])
    return activa, decodificadas
