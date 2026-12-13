"""Contrato de la capa de datos: errores y protocolos que cumplen los dos backends.

Los módulos trabajan contra estos protocolos y nunca saben si debajo hay archivos
JSON o PostgreSQL. No existe ningún método de borrado: lo que ya no vale se anula.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import AbstractContextManager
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


@runtime_checkable
class Sesion(Protocol):
    """Una transacción con los claims de quien actúa. Todo o nada."""

    claims: Claims

    def repo(self, modulo: str) -> Repositorio: ...


@runtime_checkable
class Almacen(Protocol):
    backend: str

    def sesion(self, claims: Claims) -> AbstractContextManager[Sesion]: ...

    def cerrar(self) -> None: ...
