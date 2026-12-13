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
ROL_CONSULTA = "consulta"

ROLES: tuple[str, ...] = (ROL_ENTIDAD, ROL_ENTREGADOR, ROL_COMERCIANTE, ROL_ADMIN, ROL_CONSULTA)

# Roles que leen lo de su organización (traza.es_de_entidad en la base). `consulta`
# solo lee: el veedor entra con él (decisión del 2026-12-12, CA-27).
ROLES_DE_ENTIDAD: tuple[str, ...] = (ROL_ENTIDAD, ROL_ADMIN, ROL_CONSULTA)

# Roles que operan el padrón de su organización: escriben y autorizan acciones
# (traza.opera_su_organizacion en la base).
ROLES_QUE_OPERAN: tuple[str, ...] = (ROL_ENTIDAD, ROL_ADMIN)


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
    def opera_su_organizacion(self) -> bool:
        """Puede escribir y autorizar acciones en su organización: operador o administrador."""
        return self.rol in ROLES_QUE_OPERAN and self.organizacion_id is not None

    @property
    def es_de_entidad(self) -> bool:
        """Lee lo de su organización: operador, administrador o consulta. No autoriza escrituras."""
        return self.rol in ROLES_DE_ENTIDAD and self.organizacion_id is not None


SIN_CLAIMS = Claims()
