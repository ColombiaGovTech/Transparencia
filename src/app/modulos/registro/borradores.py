"""Borradores del formulario web, guardados del lado del servidor (deuda #43).

Entre el resumen y la confirmación el servidor conserva lo que la persona declaró. Al navegador
solo viaja un identificador aleatorio de 128 bits: ni los datos ni el hash de la clave salen en el
HTML (antes iban como campos ocultos, con el hash de la clave sellado pero legible).

- Cada borrador está atado a la cookie del navegador que lo creó: el identificador solo sirve con ella.
- Vive en la memoria del proceso, vence a los 30 minutos y la memoria tiene tope.
- Nunca guarda la clave en claro: solo su hash scrypt, ya calculado.
"""

from __future__ import annotations

import re
import secrets
import time
from collections.abc import Callable
from dataclasses import replace

from . import seguridad
from .motor import BorradorRegistro

_PATRON_ID = re.compile(r"[0-9a-f]{32}")


def es_identificador(valor: str | None) -> bool:
    return isinstance(valor, str) and _PATRON_ID.fullmatch(valor) is not None


class BorradoresDelServidor:
    """Borradores confirmables por navegador, con vencimiento."""

    def __init__(
        self,
        ttl_segundos: float = seguridad.TTL_BORRADOR_SEGUNDOS,
        *,
        maximo: int = 5000,
        reloj: Callable[[], float] = time.monotonic,
    ) -> None:
        self._memoria: seguridad.MemoriaConVencimiento[BorradorRegistro] = seguridad.MemoriaConVencimiento(
            ttl_segundos, maximo=maximo, reloj=reloj
        )

    @staticmethod
    def clave_interna(llave_navegador: str, borrador_id: str) -> str:
        """Clave de idempotencia y de memoria: el identificador del borrador atado al navegador."""
        return f"{borrador_id}.{seguridad.huella_de_llave(llave_navegador)}"

    def guardar(self, llave_navegador: str, borrador: BorradorRegistro, clave_hash: str) -> str:
        """Guarda el borrador ya validado, sin la clave en claro, y devuelve su identificador público."""
        borrador_id = secrets.token_hex(16)
        clave = self.clave_interna(llave_navegador, borrador_id)
        self._memoria.guardar(
            clave,
            replace(
                borrador,
                clave="",
                clave_confirmacion="",
                clave_hash_precalculada=clave_hash,
                acepta_tratamiento=False,
                clave_idempotencia=clave,
            ),
        )
        return borrador_id

    def obtener(self, llave_navegador: str, borrador_id: str | None) -> BorradorRegistro | None:
        if not es_identificador(borrador_id) or not seguridad.es_llave_de_formulario(llave_navegador):
            return None
        return self._memoria.obtener(self.clave_interna(llave_navegador, str(borrador_id)))

    def quitar(self, llave_navegador: str, borrador_id: str | None) -> None:
        if es_identificador(borrador_id) and seguridad.es_llave_de_formulario(llave_navegador):
            self._memoria.quitar(self.clave_interna(llave_navegador, str(borrador_id)))

    def limpiar(self) -> None:
        self._memoria.limpiar()

    def __len__(self) -> int:
        return len(self._memoria)
