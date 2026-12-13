"""Capa de datos de TRAZA: una interfaz, dos backends.

Los módulos piden una sesión y trabajan con el repositorio de su módulo:

    from app.nucleo import datos

    with datos.sesion(claims) as s:
        repo = s.repo("registro")
        negocios = repo.listar("negocio")

`datos.backend` en appsettings.json elige el almacén:
- "json": datos simulados de `app/datos_simulados/` (por defecto).
- "postgres": PostgreSQL con RLS real.

Ningún módulo importa los almacenes ni sabe cuál está activo.
"""

from __future__ import annotations

import threading
from contextlib import AbstractContextManager
from pathlib import Path

from .. import configuracion
from ..claims import Claims
from .protocolo import Almacen, Sesion

_lock = threading.Lock()
_almacen: Almacen | None = None


def _crear_almacen() -> Almacen:
    backend = configuracion.backend_datos()
    if backend == "postgres":
        from .postgres_store import AlmacenPostgres  # solo si se usa: no exige base en modo JSON

        return AlmacenPostgres()
    from .json_store import AlmacenJson

    opciones = configuracion.datos_json()
    ruta = Path(opciones["ruta_estado"]).expanduser() if opciones["persistir"] else None
    return AlmacenJson(persistir_en=ruta)


def almacen() -> Almacen:
    """El almacén activo, creado la primera vez con la configuración vigente."""
    global _almacen
    with _lock:
        if _almacen is None:
            _almacen = _crear_almacen()
        return _almacen


def sesion(claims: Claims) -> AbstractContextManager[Sesion]:
    """Abre una transacción con los claims de quien actúa. Todo o nada."""
    return almacen().sesion(claims)


def backend_activo() -> str:
    """Nombre del backend configurado, sin tocar la base ni los archivos."""
    return configuracion.backend_datos()


def iniciar() -> None:
    """Crea el almacén al arrancar: en modo JSON carga y valida la semilla."""
    almacen()


def cerrar() -> None:
    global _almacen
    with _lock:
        actual, _almacen = _almacen, None
    if actual is not None:
        actual.cerrar()


def reiniciar(nuevo: Almacen | None = None) -> None:
    """Descarta el almacén activo (y fija otro, si se da). Para pruebas y recargas."""
    cerrar()
    global _almacen
    with _lock:
        _almacen = nuevo
