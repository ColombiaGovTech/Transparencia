"""Contrato de la capa de datos: errores y protocolos que cumplen los dos backends.

Los módulos trabajan contra estos protocolos y nunca saben si debajo hay archivos
JSON o PostgreSQL. No existe ningún método de borrado: lo que ya no vale se anula.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

from ..claims import Claims

# Una fila es un dict con valores JSON: uuid y fechas como texto ISO, bytea como
# base64, geometrías como GeoJSON. Es la misma forma que tienen los archivos JSON.
Fila = dict[str, Any]


class ErrorDeDatos(Exception):
    """Base de los errores de la capa de datos."""


class NoEncontrado(ErrorDeDatos):
    """No existe, o la sesión no tiene permiso de verlo (para la sesión es lo mismo)."""


class Prohibido(ErrorDeDatos):
    """La sesión ve el registro pero no puede escribirlo, o la política de escritura lo rechaza."""


class TablaAjena(ErrorDeDatos):
    """Un módulo intentó leer o escribir una tabla que pertenece a otro módulo."""


class ValorInvalido(ErrorDeDatos, ValueError):
    """Un valor no cumple el esquema de la tabla."""


class Conflicto(ErrorDeDatos):
    """Viola una referencia o una restricción de la base."""


class RegistroAnulado(ErrorDeDatos):
    """El registro ya está anulado: queda congelado y no se modifica."""


@runtime_checkable
class Repositorio(Protocol):
    """Acceso a las tablas de un módulo, con los claims de la sesión.

    Solo opera las tablas que pertenecen al módulo; las demás se piden a su módulo
    dueño por su contrato. Cada escritura queda en la auditoría.
    """

    modulo: str

    def listar(
        self, tabla: str, *, filtros: Mapping[str, Any] | None = None, incluir_anuladas: bool = False
    ) -> list[Fila]: ...

    def obtener(self, tabla: str, id: UUID | str) -> Fila | None: ...

    def insertar(self, tabla: str, valores: Mapping[str, Any]) -> Fila: ...

    def actualizar(self, tabla: str, id: UUID | str, cambios: Mapping[str, Any]) -> Fila: ...

    def anular(self, tabla: str, id: UUID | str, motivo: str) -> Fila: ...

    def auditar(
        self, accion: str, entidad: str, entidad_id: UUID | str | None = None,
        detalle: Mapping[str, Any] | None = None,
    ) -> None: ...

    def listar_auditoria(self) -> list[Fila]: ...

    def verificar_auditoria(self) -> int | None: ...


@dataclass(frozen=True, slots=True)
class CuentaAcceso:
    """Lo mínimo de una cuenta para verificar su clave. Nunca sale por la API."""

    id: str
    usuario_id: str
    hash_clave: str
    bloqueada_hasta: datetime | None


@dataclass(frozen=True, slots=True)
class SesionAcceso:
    """Una sesión vigente con los claims que le corresponden hoy (no los de cuando se abrió)."""

    id: str
    cuenta_id: str
    usuario_id: str
    organizacion_id: str
    rol: str
    nombre_visible: str
    vence_en: datetime


@runtime_checkable
class Acceso(Protocol):
    """Cuentas y sesiones de inicio de sesión, dentro de la transacción que las pide.

    Las tablas son internas: la aplicación no las lee ni las escribe directamente. En
    PostgreSQL cada operación es una función del dueño con un propósito único; en
    JSON, su emulación. Solo las usa `nucleo.sesion`.
    """

    def buscar_cuenta(self, tipo: str, indices: Sequence[bytes]) -> CuentaAcceso | None:
        """Cuenta vigente con alguno de los índices ciegos dados (uno por versión de llave)."""

    def registrar_fallo(self, cuenta_id: str, maximo: int, bloqueo: timedelta) -> datetime | None:
        """Suma un intento fallido. Al llegar a `maximo` bloquea la cuenta y devuelve hasta cuándo."""

    def abrir_sesion(
        self, cuenta_id: str, token_hmac: bytes, version: int, duracion: timedelta
    ) -> SesionAcceso | None:
        """Abre la sesión si la cuenta sigue vigente, sin bloqueo y con una sola membresía activa."""

    def resolver_sesion(self, token_hmac: bytes) -> SesionAcceso | None:
        """La sesión, si no está cerrada ni vencida y su cuenta, membresía y organización siguen vigentes."""

    def cerrar_sesion(self, token_hmac: bytes, motivo: str) -> str | None:
        """Cierra la sesión (no la borra). Devuelve su id, o None si ya no estaba abierta."""


@runtime_checkable
class Sesion(Protocol):
    """Una transacción con los claims de quien actúa. Todo o nada."""

    claims: Claims

    def repo(self, modulo: str) -> Repositorio: ...

    def acceso(self) -> Acceso:
        """Cuentas y sesiones de inicio de sesión. Solo para `nucleo.sesion`."""


@runtime_checkable
class Almacen(Protocol):
    backend: str

    def sesion(self, claims: Claims) -> AbstractContextManager[Sesion]: ...

    def cerrar(self) -> None: ...
