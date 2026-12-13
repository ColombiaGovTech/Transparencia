"""Lógica común a los dos backends: el repositorio y el contrato de una sesión.

`RepositorioBase` valida, canoniza, aplica la regla de propiedad por módulo,
anula en vez de borrar y deja cada escritura en la auditoría. Los backends solo
implementan las primitivas de `SesionBase`. Así las reglas son una sola.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from ..claims import Claims
from . import esquema
from .esquema import INMUTABLES, INMUTABLES_POR_TABLA, Tabla
from .protocolo import Acceso, Fila, NoEncontrado, Prohibido, RegistroAnulado, TablaAjena, ValorInvalido

MODULO_AUDITORIA = "auditoria"
_COLUMNAS_DE_ANULACION = ("anulado_en", "anulado_por", "anulado_motivo")


def reloj_utc() -> datetime:
    return datetime.now(timezone.utc)


class SesionBase(ABC):
    """Una transacción con claims. Las primitivas las implementa cada backend."""

    def __init__(self, claims: Claims, reloj: Callable[[], datetime] = reloj_utc) -> None:
        if not isinstance(claims, Claims):
            raise TypeError("Una sesión de datos exige Claims.")
        object.__setattr__(self, "_claims", claims)
        self.reloj = reloj

    @property
    def claims(self) -> Claims:
        """Quién actúa. De solo lectura (CA-9): se fija al abrir la transacción y no cambia.

        `Claims` es inmutable y aquí no hay forma de reemplazarlo; en PostgreSQL,
        además, `nucleo.db` revierte la transacción si los claims de la base cambian.
        """
        return self._claims

    def __setattr__(self, nombre: str, valor: object) -> None:
        if nombre in ("claims", "_claims"):
            raise AttributeError("Los claims de una sesión de datos son de solo lectura.")
        object.__setattr__(self, nombre, valor)

    def repo(self, modulo: str) -> RepositorioBase:
        """Repositorio de un módulo dentro de esta misma transacción."""
        return RepositorioBase(self, modulo)

    @abstractmethod
    def acceso(self) -> Acceso:
        """Cuentas y sesiones de inicio de sesión (solo `nucleo.sesion`)."""

    @abstractmethod
    def organizacion_ciudadana(self) -> str | None:
        """Id de la organización de tipo 'ciudadania', o None si la semilla no la trae."""

    @abstractmethod
    def existe_beneficiario_ciudadano(self, seudonimos: Sequence[bytes]) -> bool:
        """True si hay un beneficiario vigente en el registro ciudadano con alguno de esos seudónimos.

        No depende de los claims: la usa el registro para no duplicar a la misma persona aunque
        quien se registra no pueda ver el registro ciudadano. Solo responde sí o no.
        """

    @abstractmethod
    def solicitud_por_numero_y_telefono(
        self, numero: str, indices: Sequence[bytes]
    ) -> tuple[str, str] | None:
        """(beneficiario_id, organizacion_id) de una solicitud con número y teléfono correctos."""

    @abstractmethod
    def organizaciones_receptoras(self) -> list[Fila]:
        """`id`, `nombre` y `tipo` de las organizaciones a las que un administrador puede conceder lectura."""

    @abstractmethod
    def resolver_qr(self, huellas: Sequence[bytes]) -> str | None:
        """Beneficiario de un QR vigente, con permisos propios (ver `protocolo.Sesion.resolver_qr`)."""

    # -- primitivas de lectura (las políticas de acceso ya aplicadas)
    @abstractmethod
    def leer_todas(self, t: Tabla, filtros: dict[str, Any], incluir_anuladas: bool) -> list[Fila]: ...

    @abstractmethod
    def leer_una(self, t: Tabla, pk: str) -> Fila | None: ...

    # -- primitivas de escritura
    @abstractmethod
    def insertar_fila(self, t: Tabla, fila: Fila) -> Fila: ...

    @abstractmethod
    def actualizar_fila(self, t: Tabla, pk: str, cambios: Fila) -> Fila:
        """Prohibido si la sesión ve la fila pero no puede escribirla."""

    @abstractmethod
    def anular_fila(self, t: Tabla, pk: str, marcas: Fila) -> Fila: ...

    # -- auditoría
    @abstractmethod
    def insertar_auditoria(self, accion: str, entidad: str, entidad_id: str | None, detalle: dict[str, Any]) -> None: ...

    @abstractmethod
    def leer_auditoria(self) -> list[Fila]: ...

    @abstractmethod
    def verificar_cadena(self) -> int | None: ...


class RepositorioBase:
    """Acceso a las tablas de un módulo. No tiene método de borrado: se anula."""

    def __init__(self, sesion: SesionBase, modulo: str) -> None:
        self._s = sesion
        self.modulo = modulo

    # ------------------------------------------------------------------ ayudas
    def _propia(self, nombre: str) -> Tabla:
        t = esquema.tabla(nombre)
        if t.modulo != self.modulo:
            raise TablaAjena(
                f"La tabla {nombre!r} es del módulo {t.modulo!r}; el módulo {self.modulo!r} "
                f"debe pedirla por el contrato de {t.modulo}."
            )
        return t

    def _filtros(self, t: Tabla, filtros: Mapping[str, Any] | None) -> dict[str, Any]:
        resultado: dict[str, Any] = {}
        for nombre, valor in (filtros or {}).items():
            col = t.por_nombre.get(nombre)
            if col is None:
                raise ValorInvalido(f"{t.nombre}: no se puede filtrar por {nombre!r}.")
            if col.tipo in ("punto", "poligono"):
                raise ValorInvalido(f"{t.nombre}: no se filtra por geometría.")
            resultado[nombre] = None if valor is None else esquema.normalizar_valor(col, valor)
        return resultado

    def _auditar_cambio(self, accion: str, t: Tabla, pk: str, columnas: list[str]) -> None:
        self._s.insertar_auditoria(f"{t.nombre}.{accion}", t.nombre, pk, {"columnas": sorted(columnas)})

    # ----------------------------------------------------------------- lectura
    def listar(
        self, tabla: str, *, filtros: Mapping[str, Any] | None = None, incluir_anuladas: bool = False
    ) -> list[Fila]:
        t = self._propia(tabla)
        return self._s.leer_todas(t, self._filtros(t, filtros), incluir_anuladas)

    def obtener(self, tabla: str, id: UUID | str) -> Fila | None:
        t = self._propia(tabla)
        return self._s.leer_una(t, esquema.normalizar_pk(t, id))

    # --------------------------------------------------------------- escritura
    def insertar(self, tabla: str, valores: Mapping[str, Any]) -> Fila:
        t = self._propia(tabla)
        prohibidas = sorted(set(valores) & {"creado_en", *_COLUMNAS_DE_ANULACION})
        if prohibidas:
            raise ValorInvalido(f"{t.nombre}: {', '.join(prohibidas)} los asigna el sistema.")
        datos = dict(valores)
        if t.pk == "id":
            datos.setdefault("id", str(uuid4()))
        if "organizacion_id" in t.por_nombre and datos.get("organizacion_id") is None:
            if self._s.claims.organizacion_id is not None:
                datos["organizacion_id"] = str(self._s.claims.organizacion_id)
        datos["creado_en"] = self._s.reloj()
        fila = esquema.normalizar_fila(t, datos, completa=True)
        esquema.verificar_chequeos(t, fila)
        guardada = self._s.insertar_fila(t, fila)
        self._auditar_cambio("insertar", t, guardada[t.pk], [c for c in valores if c in t.por_nombre])
        return guardada

    def actualizar(self, tabla: str, id: UUID | str, cambios: Mapping[str, Any]) -> Fila:
        t = self._propia(tabla)
        if not cambios:
            raise ValorInvalido("No hay cambios que aplicar.")
        bloqueadas = sorted(set(cambios) & {t.pk, *INMUTABLES, *INMUTABLES_POR_TABLA.get(t.nombre, ())})
        if bloqueadas:
            raise ValorInvalido(
                f"{t.nombre}: {', '.join(bloqueadas)} no se modifica "
                "(para anular un registro use anular())."
            )
        pk = esquema.normalizar_pk(t, id)
        parciales = esquema.normalizar_fila(t, cambios, completa=False)
        actual = self._s.leer_una(t, pk)
        if actual is None:
            raise NoEncontrado(f"{t.nombre} {pk} no existe o no es visible para esta sesión.")
        if actual.get("anulado_en") is not None:
            raise RegistroAnulado(f"{t.nombre} {pk} está anulado y no se modifica.")
        esquema.verificar_chequeos(t, {**actual, **parciales})
        nueva = self._s.actualizar_fila(t, pk, parciales)
        self._auditar_cambio("actualizar", t, pk, list(parciales))
        return nueva

    def anular(self, tabla: str, id: UUID | str, motivo: str) -> Fila:
        t = self._propia(tabla)
        motivo = (motivo or "").strip()
        if not motivo:
            raise ValorInvalido("Anular exige un motivo.")
        if self._s.claims.usuario_id is None:
            raise Prohibido("Anular exige un usuario identificado: queda su nombre en el registro.")
        pk = esquema.normalizar_pk(t, id)
        actual = self._s.leer_una(t, pk)
        if actual is None:
            raise NoEncontrado(f"{t.nombre} {pk} no existe o no es visible para esta sesión.")
        if actual.get("anulado_en") is not None:
            raise RegistroAnulado(f"{t.nombre} {pk} ya está anulado.")
        marcas = {
            "anulado_en": esquema.normalizar_instante(self._s.reloj()),
            "anulado_por": str(self._s.claims.usuario_id),
            "anulado_motivo": motivo,
        }
        anulada = self._s.anular_fila(t, pk, marcas)
        self._auditar_cambio("anular", t, pk, list(_COLUMNAS_DE_ANULACION))
        return anulada

    # ---------------------------------------------------------------- auditoría
    def auditar(
        self, accion: str, entidad: str, entidad_id: UUID | str | None = None,
        detalle: Mapping[str, Any] | None = None,
    ) -> None:
        """Registra un hecho. Quién, cuándo y el hash los fija la base o el almacén, no el módulo."""
        if not (accion or "").strip() or not (entidad or "").strip():
            raise ValorInvalido("La auditoría exige acción y entidad.")
        cuerpo = dict(detalle or {})
        try:
            json.dumps(cuerpo)
        except (TypeError, ValueError):
            raise ValorInvalido("El detalle de la auditoría debe ser JSON.") from None
        self._s.insertar_auditoria(accion, entidad, None if entidad_id is None else str(entidad_id), cuerpo)

    def _solo_auditoria(self) -> None:
        if self.modulo != MODULO_AUDITORIA:
            raise TablaAjena("La consulta de la auditoría es del módulo 'auditoria'.")

    def listar_auditoria(self) -> list[Fila]:
        self._solo_auditoria()
        return self._s.leer_auditoria()

    def verificar_auditoria(self) -> int | None:
        """Número de la primera fila cuya cadena no cuadra, o None si está íntegra."""
        self._solo_auditoria()
        return self._s.verificar_cadena()
