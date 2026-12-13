"""Único punto donde el contacto cifrado de un beneficiario se descifra (issue #12, CA-14 y CA-17).

Quien descifra el contacto lo hace por aquí, y aquí queda la entrada de auditoría
`beneficiario.contacto_consultado`: quién (lo fija la base con los claims de la sesión), a qué
beneficiario (por su id interno), qué campos y para qué, sin copiar ningún valor. Si la entrada no
se puede escribir, la excepción sube y el contacto no se devuelve (CL-3).

Lo usan `identidad.consultar_contacto` (la consulta de una persona de la entidad o del propio
comerciante) y `nucleo.sesion.emitir_enlace` (que necesita el teléfono del registro para enviar el
enlace). Una prueba de fronteras vigila que ningún otro archivo llame a `descifrar_campo` sobre
`contacto_cifrado`.
"""

from __future__ import annotations

import base64
import json
from typing import Any

from . import seudonimo
from .datos.protocolo import Fila, Sesion

# Lo que algún flujo haya dejado dentro del contacto cifrado y no es dato de contacto: nunca sale,
# ni siquiera para quien puede ver el resto.
CAMPOS_INTERNOS_DEL_CONTACTO = frozenset({"clave_hash", "telefono_indice_ciego"})


def leer_contacto(sesion: Sesion, beneficiario: Fila, *, motivo: str) -> dict[str, Any]:
    """El contacto descifrado de una fila de beneficiario que la sesión ya leyó, con su auditoría.

    `beneficiario` es la fila que devolvió el repositorio a esta misma sesión: así solo se descifra
    lo que la política de acceso deja ver. `motivo` dice para qué se consulta (por ejemplo
    "consulta" o "enlace_de_acceso") y queda en la entrada. Lanza `CifradoInvalido` si el texto
    cifrado no corresponde a esa fila (por ejemplo, copiado desde otra persona), y en ese caso no
    queda entrada porque no se llegó a ver ningún dato.
    """
    contacto: dict[str, Any] = {}
    if beneficiario.get("contacto_cifrado"):
        claro = seudonimo.descifrar_campo(
            base64.b64decode(beneficiario["contacto_cifrado"]),
            tabla="beneficiario", campo="contacto_cifrado", id_fila=beneficiario["id"],
        )
        contacto = {k: v for k, v in json.loads(claro).items() if k not in CAMPOS_INTERNOS_DEL_CONTACTO}
    sesion.repo("identidad").auditar(
        "beneficiario.contacto_consultado", "beneficiario", beneficiario["id"],
        {"campos": sorted(contacto), "motivo": motivo},
    )
    return contacto
