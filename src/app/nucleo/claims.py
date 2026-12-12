"""Claims de una sesión: quién actúa, para qué organización y con qué rol.

En PostgreSQL se fijan con `set_config(..., true)` al abrir cada transacción y las
políticas de la base los leen. En el backend JSON los lee la emulación de las
políticas. Son los mismos tres valores en ambos.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

ROL_ENTIDAD = "entidad"
ROL_ENTREGADOR = "entregador"
ROL_COMERCIANTE = "comerciante"
ROL_ADMIN = "admin"

ROLES: tuple[str, ...] = (ROL_ENTIDAD, ROL_ENTREGADOR, ROL_COMERCIANTE, ROL_ADMIN)

# Roles que operan el padrón de su organización (ven y escriben lo de su entidad).
ROLES_DE_ENTIDAD: tuple[str, ...] = (ROL_ENTIDAD, ROL_ADMIN)


@dataclass(frozen=True, slots=True)
class Claims:
    """Identidad de quien ejecuta una operación. Sin claims no se ve nada."""

    usuario_id: UUID | None = None
    organizacion_id: UUID | None = None
    rol: str | None = None

    def __post_init__(self) -> None:
        if self.rol is not None and self.rol not in ROLES:
            raise ValueError(f"Rol desconocido: {self.rol!r}. Válidos: {', '.join(ROLES)}")

    @property
    def autenticado(self) -> bool:
        return self.rol is not None

    @property
    def es_de_entidad(self) -> bool:
        return self.rol in ROLES_DE_ENTIDAD and self.organizacion_id is not None


SIN_CLAIMS = Claims()
