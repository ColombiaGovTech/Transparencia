"""Contrato público del módulo ingesta (issue 09)."""

from __future__ import annotations

from uuid import UUID

from ...nucleo.datos.protocolo import Fila, Sesion

ISSUE = 9


# Imports a source archive through the public module contract.
def importar_archivo(
    sesion: Sesion, *, nombre_archivo: str, contenido: bytes, certeza_fuente: float
) -> UUID:
    """Importa un CSV o XLSX de una entidad y devuelve el id de la importación.

    La IA recibe solo encabezados y formas de celda, nunca documento, nombre ni
    teléfono. Publica `ImportacionGuardada` en la misma transacción.
    """
    raise NotImplementedError("Lo implementa el issue 9 (ingesta).")


# Returns help records associated with the requested source.
def registros_de_ayuda_de(sesion: Sesion, beneficiario_id: UUID) -> list[Fila]:
    """Registros de ayuda vinculados a un beneficiario, con su fuente y su certeza."""
    raise NotImplementedError("Lo implementa el issue 9 (ingesta).")
