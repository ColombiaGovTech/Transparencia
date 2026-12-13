"""Emulación en Python de las políticas de acceso por fila (RLS) del backend JSON.

PostgreSQL aplica estas mismas reglas con las políticas de las migraciones
(`CREATE POLICY ...`). Aquí viven en una sola tabla para que el backend JSON se
comporte igual: la misma prueba de contrato corre contra los dos. Si cambia una
política en SQL, cambia aquí en el mismo commit.

Reglas del esqueleto (cada módulo dueño las amplía con las suyas):
- Entidad, admin y consulta ven las filas de su organización; entidad y admin las
  escriben. `consulta` no escribe nada (la restrictiva `consulta_no_inserta` y
  `consulta_no_actualiza` de la base).
- Solo el admin crea usuarios de su organización y entregadores.
- Un comerciante ve su propio beneficiario.
- Un entregador ve su fila de entregador y las entregas que le asignaron.
- Cualquier sesión autenticada lee las zonas; nadie las escribe desde la API.
- Sin claims no se ve ni se escribe nada.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ..claims import ROL_ADMIN, ROL_COMERCIANTE, ROL_CONSULTA, ROL_ENTREGADOR, Claims
from .protocolo import Fila


@dataclass(frozen=True, slots=True)
class Contexto:
    """Lo que una política necesita saber de otras tablas (equivale a una subconsulta)."""

    entregadores_del_usuario: Callable[[str], set[str]]


Regla = Callable[[Claims, Fila, Contexto], bool]


def _org(c: Claims, f: Fila) -> bool:
    return c.es_de_entidad and f.get("organizacion_id") == str(c.organizacion_id)


def _propio(c: Claims, f: Fila) -> bool:
    return c.usuario_id is not None and f.get("usuario_id") == str(c.usuario_id)


def _de_entidad(c: Claims, f: Fila, x: Contexto) -> bool:
    return _org(c, f)


def _admin_de_la_organizacion(c: Claims, f: Fila, x: Contexto) -> bool:
    return c.rol == ROL_ADMIN and c.organizacion_id is not None and f.get("organizacion_id") == str(c.organizacion_id)


# tabla -> (quién la ve, quién la escribe). None en escribir: nadie desde la aplicación.
POLITICAS: dict[str, tuple[Regla, Regla | None]] = {
    "organizacion": (
        lambda c, f, x: c.organizacion_id is not None and f["id"] == str(c.organizacion_id),
        None,
    ),
    "usuario_organizacion": (
        lambda c, f, x: _org(c, f) or _propio(c, f),
        _admin_de_la_organizacion,
    ),
    "entregador": (lambda c, f, x: _org(c, f) or _propio(c, f), _admin_de_la_organizacion),
    "beneficiario": (
        lambda c, f, x: _org(c, f) or (c.rol == ROL_COMERCIANTE and _propio(c, f)),
        _de_entidad,
    ),
    "negocio": (_de_entidad, _de_entidad),
    "registro_ayuda": (_de_entidad, _de_entidad),
    "programa": (_de_entidad, _de_entidad),
    "jornada": (_de_entidad, _de_entidad),
    "entrega": (
        lambda c, f, x: _org(c, f)
        or (
            c.rol == ROL_ENTREGADOR
            and c.usuario_id is not None
            and f.get("entregador_id") in x.entregadores_del_usuario(str(c.usuario_id))
        ),
        _de_entidad,
    ),
    "zona": (lambda c, f, x: c.rol is not None, None),
}


def puede_ver(tabla: str, claims: Claims, fila: Fila, ctx: Contexto) -> bool:
    return POLITICAS[tabla][0](claims, fila, ctx)


def puede_escribir(tabla: str, claims: Claims, fila: Fila, ctx: Contexto) -> bool:
    if claims.rol == ROL_CONSULTA:
        return False  # restrictiva de toda tabla de modo normal (núcleo 0004)
    escribir = POLITICAS[tabla][1]
    return escribir is not None and escribir(claims, fila, ctx)


def puede_ver_auditoria(claims: Claims, fila: Fila) -> bool:
    """Un administrador ve la auditoría de su organización."""
    return (
        claims.rol == ROL_ADMIN
        and claims.organizacion_id is not None
        and fila.get("organizacion_id") == str(claims.organizacion_id)
    )
