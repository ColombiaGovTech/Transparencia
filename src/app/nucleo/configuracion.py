"""Validación de la configuración al arrancar y acceso tipado a sus claves.

La API se detiene si falta una clave obligatoria y registra solo sus nombres,
nunca sus valores (ADR 0003). Los valores de las llaves no aparecen en ningún
mensaje de error.
"""

from __future__ import annotations

import base64
import binascii
import logging
from typing import Any

from ..config import get_config

log = logging.getLogger("traza.configuracion")

BACKENDS = ("json", "postgres")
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

    ejemplos = _validar_llaves(config, "seudonimo", None, LONGITUD_MINIMA_HMAC, faltantes, invalidas)
    ejemplos += _validar_llaves(config, "cifrado", LONGITUD_CIFRADO, 0, faltantes, invalidas)

    # Con datos reales (PostgreSQL en producción) no se aceptan llaves de ejemplo
    # ni sesión simulada. Con datos ficticios (JSON) solo se advierte.
    datos_reales = backend == "postgres" and config.get("environment") == "production"
    if ejemplos:
        if datos_reales:
            invalidas.extend(f"{ruta} (llave de ejemplo)" for ruta in ejemplos)
        else:
            log.warning("Se usan llaves de ejemplo en: %s", ", ".join(ejemplos))
    if simulada is True:
        if datos_reales:
            invalidas.append("seguridad.sesion_simulada (no se admite con datos reales)")
        else:
            log.warning("La sesión simulada está activa: solo para datos ficticios.")

    if faltantes or invalidas:
        raise ConfigInvalida(faltantes, invalidas)


# ---------------------------------------------------------------- accesores

def entorno() -> str:
    return str(get_config().get("environment") or "local")


def backend_datos() -> str:
    return _obtener(get_config(), "datos.backend") or "json"


def sesion_simulada() -> bool:
    return _obtener(get_config(), "seguridad.sesion_simulada") is True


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


def llaves(nombre: str) -> tuple[int, dict[int, bytes]]:
    """Versión activa y todas las llaves decodificadas de `seudonimo` o `cifrado`."""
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
