"""Ayudas de prueba del QR opaco real (#24): obtienen y revocan el código de una persona ficticia.

La confirmación de una entrega acepta solo el QR de `registro` (#106). Ese QR lo crea únicamente el
comerciante dueño del beneficiario (política de `identificador_qr`), y de la semilla solo Juan tiene
cuenta. Para el resto de las personas ficticias de la Alcaldía, estas ayudas hacen lo que haría su
dueño: la entidad liga un momento al beneficiario con la cuenta del comerciante de la semilla, esa
cuenta consulta o emite el código, y el vínculo vuelve a como estaba. Nada se salta una política.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator
from uuid import UUID

from app.modulos.registro import contrato as registro
from app.nucleo import datos


@contextmanager
def _a_nombre_del_comerciante(personas: dict[str, Any], beneficiario_id: str) -> Iterator[Any]:
    """Una sesión del comerciante de la semilla que, mientras dura, es dueño de ese beneficiario."""
    comerciante = personas["comerciante_a"]
    with datos.sesion(personas["entidad_a"]) as entidad:
        repo = entidad.repo("identidad")
        original = repo.obtener("beneficiario", beneficiario_id)["usuario_id"]
        if original == str(comerciante.usuario_id):
            ligado = False
        else:
            repo.actualizar("beneficiario", beneficiario_id, {"usuario_id": str(comerciante.usuario_id)})
            ligado = True
    try:
        with datos.sesion(comerciante) as s:
            yield s
    finally:
        if ligado:
            with datos.sesion(personas["entidad_a"]) as entidad:
                entidad.repo("identidad").actualizar("beneficiario", beneficiario_id, {"usuario_id": original})


def qr_real(personas: dict[str, Any], beneficiario_id: str) -> str:
    """El código del QR opaco vigente de la persona; si no tiene uno, se emite. Dos llamadas dan el mismo."""
    with _a_nombre_del_comerciante(personas, str(beneficiario_id)) as s:
        codigo = registro.qr_vigente(s, UUID(str(beneficiario_id)))
        return codigo if codigo is not None else registro.emitir_qr(s, UUID(str(beneficiario_id)))


def revocar_qr_real(personas: dict[str, Any], beneficiario_id: str, motivo: str = "perdido (FICTICIO)") -> str:
    """Revoca el QR vigente de la persona y devuelve el nuevo; el anterior ya no resuelve."""
    qr_real(personas, beneficiario_id)  # garantiza que haya uno vigente que revocar
    with _a_nombre_del_comerciante(personas, str(beneficiario_id)) as s:
        return registro.revocar_qr(s, UUID(str(beneficiario_id)), motivo)
