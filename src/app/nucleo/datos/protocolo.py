"""Contrato de la capa de datos: errores y protocolos que cumplen los dos backends.

Los módulos trabajan contra estos protocolos y nunca saben si debajo hay archivos
JSON o PostgreSQL. No existe ningún método de borrado: lo que ya no vale se anula.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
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
    hash_clave: str | None  # None: cuenta creada por un enlace que aún no tiene clave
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


@dataclass(frozen=True, slots=True)
class EnlaceAcceso:
    """Un enlace de acceso recién emitido (sin el enlace: la base solo guarda su HMAC)."""

    id: str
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

    def emitir_enlace(
        self, usuario_id: str, indice: bytes, version_indice: int, token_hmac: bytes, version: int,
        duracion: timedelta,
    ) -> EnlaceAcceso | None:
        """Enlace de un solo uso para un comerciante sin clave, con los claims de su organización.

        None si quien emite no es admin u operador de esa organización, si la persona no
        tiene una membresía vigente de comerciante allí, si ya tiene clave o si el
        teléfono es la cuenta de otra persona. Anula los enlaces anteriores sin usar.
        """

    def consumir_enlace(
        self, token_hmac: bytes, token_sesion: bytes, version: int, duracion: timedelta
    ) -> SesionAcceso | None:
        """Usa el enlace una vez: crea la cuenta sin clave si falta y abre la sesión.

        None si no existe, ya se usó, se anuló, venció o la cuenta ya tiene clave.
        """

    def sesion_sin_clave(self, token_hmac: bytes) -> bool:
        """True si la cuenta de esta sesión vigente todavía no tiene clave."""

    def crear_clave(self, token_hmac: bytes, hash_clave: str) -> str | None:
        """Pone la clave de la cuenta de esta sesión si es de teléfono y no tenía. Devuelve la cuenta."""

    def tomar_membresia(self, beneficiario_id: str) -> bool:
        """Pasa al comerciante de un registro ciudadano a la entidad que lo tomó, con los claims de esa entidad.

        Anula su membresía en el registro ciudadano ("tomado por <entidad>") y le crea una vigente de
        comerciante en la organización de quien llama. Devuelve False, sin cambiar nada, si quien llama
        no es de una entidad, no tiene una toma vigente de ese registro, el registro no es ciudadano o no
        tiene usuario, o la persona no tiene exactamente una membresía vigente, de comerciante, en el
        registro ciudadano (si otra entidad ya lo tomó, la cuenta es de esa).
        """


@runtime_checkable
class Sesion(Protocol):
    """Una transacción con los claims de quien actúa. Todo o nada."""

    @property
    def claims(self) -> Claims:
        """Quién actúa. De solo lectura: se fija al abrir la transacción."""

    def repo(self, modulo: str) -> Repositorio: ...

    def reloj(self) -> datetime:
        """La hora de esta transacción, en UTC. Las fechas que un módulo calcula (vencimientos) salen de aquí."""

    def acceso(self) -> Acceso:
        """Cuentas y sesiones de inicio de sesión. Solo para `nucleo.sesion`."""
        ...

    def organizacion_ciudadana(self) -> str | None:
        """Id de la organización de registro ciudadano, dueña de lo que un comerciante registra por su cuenta."""
        ...

    def existe_beneficiario_ciudadano(self, seudonimos: Sequence[bytes]) -> bool:
        """True si ya hay un beneficiario vigente en el registro ciudadano con alguno de esos seudónimos.

        No requiere claims ni revela la fila: la usa el registro para rechazar un duplicado de la
        misma persona aunque quien se registra todavía no pueda ver el registro ciudadano.
        """
        ...

    def solicitud_por_numero_y_telefono(
        self, numero: str, indices: Sequence[bytes]
    ) -> tuple[str, str] | None:
        """(beneficiario_id, organizacion_id) de una solicitud con número y teléfono correctos.

        La búsqueda la hace una función con permisos propios: no requiere sesión y no revela
        nada cuando el número no existe o el teléfono no coincide.
        """
        ...

    def organizaciones_receptoras(self) -> list[Fila]:
        """Organizaciones a las que el administrador de la sesión puede concederles lectura (CA-26).

        Cada fila trae solo `id`, `nombre` y `tipo`: las vigentes que no son la propia ni el registro
        ciudadano. Para cualquier otro rol, la lista vacía. Es lo único que una sesión sabe de las
        organizaciones ajenas; en PostgreSQL lo contesta una función con permisos propios.
        """
        ...

    def resolver_qr(self, huellas: Sequence[bytes]) -> str | None:
        """Beneficiario de un QR vigente por sus huellas (`nucleo.qr.huellas_candidatas`), o None.

        Con permisos propios: la tabla solo la lee el comerciante, el suyo (por su política).
        Responde solo a un entregador; a cualquier otro, y para un código revocado o
        inexistente, None (la misma respuesta). Anular un beneficiario anula su QR. Si el
        entregador puede usar ese QR en una entrega concreta lo decide la función de escaneo
        (#19), con las lecturas que su política le permite.
        """
        ...


@runtime_checkable
class Almacen(Protocol):
    backend: str

    def sesion(self, claims: Claims) -> AbstractContextManager[Sesion]: ...

    def cerrar(self) -> None: ...
