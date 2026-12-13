"""Contrato público del módulo identidad (issue 03).

Es lo único de este módulo que otros módulos pueden importar. Todas las
funciones reciben la sesión de datos abierta por quien llama, para que el cambio y
sus eventos viajen en la misma transacción.
"""

from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID

from ...nucleo import sesion as sesion_nucleo
from ...nucleo.datos.protocolo import Fila, Sesion
from ...nucleo.sesion import EnlaceEmitido, EnlaceNoEmitido

__all__ = ["EnlaceEmitido", "EnlaceNoEmitido"]

ISSUE = 3


def obtener_organizacion(sesion: Sesion, organizacion_id: UUID | str) -> Fila | None:
    """La organización, o None si no existe o la sesión no puede verla."""
    return sesion.repo("identidad").obtener("organizacion", organizacion_id)


def emitir_enlace_de_acceso(sesion: Sesion, *, usuario_id: UUID) -> EnlaceEmitido:
    """Enlace de un solo uso para que un comerciante registrado por WhatsApp cree su clave (CA-25).

    Lo llama el canal conversacional al terminar el registro, con la sesión de un
    administrador u operador de la organización del comerciante. La persona ya debe
    tener su membresía de comerciante y su beneficiario con el teléfono en el contacto
    cifrado. Vale 24 horas (`seguridad.acceso.vigencia_enlace_horas`) y una sola vez;
    uno nuevo anula el anterior sin usar.

    Quien llama no escoge el teléfono: el enlace queda atado al del registro, y se
    envía SOLO a `EnlaceEmitido.telefono`. `EnlaceEmitido.valor` es secreto: va en el
    fragmento de la URL de la interfaz (`.../acceso#<valor>`) y no se guarda ni se
    registra en ninguna parte. Lanza `EnlaceNoEmitido` si no se cumple alguna de las
    condiciones. Queda en la auditoría en la misma transacción.
    """
    return sesion_nucleo.emitir_enlace(sesion, usuario_id)


def crear_beneficiario(
    sesion: Sesion,
    *,
    tipo_documento: str,
    numero_documento: str,
    contacto: Mapping[str, str],
    usuario_id: UUID | None = None,
) -> Fila:
    """Registra un beneficiario en la organización de la sesión.

    Guarda el seudónimo del documento (`nucleo.seudonimo`) y el contacto cifrado con
    `campo="contacto_cifrado"`; el documento y el contacto nunca quedan en claro.
    Publica `BeneficiarioRegistrado` en la misma transacción.
    """
    raise NotImplementedError("Lo implementa el issue 3 (identidad).")


def buscar_beneficiario_por_documento(
    sesion: Sesion, tipo_documento: str, numero_documento: str
) -> Fila | None:
    """Busca por seudónimo con cada versión de llave configurada (`seudonimos_candidatos`)."""
    raise NotImplementedError("Lo implementa el issue 3 (identidad).")


def rol_en_organizacion(sesion: Sesion, usuario_id: UUID, organizacion_id: UUID) -> str | None:
    """Rol del usuario en la organización (entidad, entregador, comerciante o admin), si lo tiene."""
    raise NotImplementedError("Lo implementa el issue 3 (identidad).")


def emitir_qr(sesion: Sesion, beneficiario_id: UUID) -> str:
    """Código QR opaco y aleatorio del beneficiario; invalida el vigente. Regla 2."""
    raise NotImplementedError("Lo implementa el issue 3 (identidad).")


def revocar_qr(sesion: Sesion, beneficiario_id: UUID, motivo: str) -> None:
    """Invalida el QR vigente sin borrarlo."""
    raise NotImplementedError("Lo implementa el issue 3 (identidad).")


def resolver_qr(sesion: Sesion, codigo: str) -> UUID | None:
    """Beneficiario al que pertenece un QR vigente, o None si no existe o fue revocado."""
    raise NotImplementedError("Lo implementa el issue 3 (identidad).")
