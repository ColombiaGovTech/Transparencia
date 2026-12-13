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
- Un comerciante ve su propio beneficiario y su propio negocio, y crea los suyos: lo que
  registra por su cuenta pertenece a la organización de registro ciudadano (tipo
  'ciudadania'), con su propia membresía de comerciante allí. Ninguna entidad lo ve por
  defecto: una entidad que opera (entidad o admin) lo ve completo, sin poder escribirlo,
  solo mientras tenga una toma vigente sobre ese beneficiario (tabla toma_registro, con
  quién, cuándo y por qué; anular la toma le quita la vista).
- Un entregador ve su fila de entregador y las entregas que le asignaron, y cambia el
  estado de esas entregas (de asignada a en camino y de en camino a reportada), nada más.
- Cualquier sesión autenticada lee las zonas; nadie las escribe desde la API.
- Cualquiera lee el catálogo de ofertas, también sin sesión (datos públicos con fuente, sin
  organización ni columnas personales); nadie lo escribe desde la API.
- Un aviso de oferta lo ve y lo confirma la entidad dueña, a nombre de quien confirma; el
  comerciante ve los avisos de su propio negocio.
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
    beneficiarios_del_usuario: Callable[[str], set[str]]
    es_registro_ciudadano: Callable[[str | None], bool]
    # Beneficiarios que la organización tiene tomados hoy (tomas sin anular).
    registros_tomados: Callable[[str], set[str]]
    # Si el beneficiario existe y pertenece a la organización de registro ciudadano. La entidad
    # que toma no puede leerlo todavía: en PostgreSQL es una función con permisos propios.
    es_beneficiario_ciudadano: Callable[[str | None], bool]
    # Organización de un beneficiario vigente (sin anular), o None.
    organizacion_del_beneficiario_vigente: Callable[[str | None], str | None]


Regla = Callable[[Claims, Fila, Contexto], bool]


def _org(c: Claims, f: Fila) -> bool:
    return c.es_de_entidad and f.get("organizacion_id") == str(c.organizacion_id)


def _propio(c: Claims, f: Fila) -> bool:
    return c.usuario_id is not None and f.get("usuario_id") == str(c.usuario_id)


def _de_entidad(c: Claims, f: Fila, x: Contexto) -> bool:
    return _org(c, f)


def _tomado_por_la_entidad(c: Claims, f: Fila, x: Contexto) -> bool:
    """Una entidad ve un registro ciudadano solo si lo tomó (toma vigente), nunca por defecto. Consulta también lo lee."""
    return (
        c.es_de_entidad and c.organizacion_id is not None
        and x.es_registro_ciudadano(f.get("organizacion_id"))
        and f["id"] in x.registros_tomados(str(c.organizacion_id))
    )


def _negocio_tomado(c: Claims, f: Fila, x: Contexto) -> bool:
    """El negocio de un registro ciudadano que la entidad tomó."""
    return (
        c.es_de_entidad and c.organizacion_id is not None
        and x.es_registro_ciudadano(f.get("organizacion_id"))
        and f.get("beneficiario_id") in x.registros_tomados(str(c.organizacion_id))
    )


def _toma_de_la_entidad(c: Claims, f: Fila, x: Contexto) -> bool:
    """Crear y anular una toma: quien opera la entidad dueña (consulta solo lee). Quien anula queda como quien anuló."""
    return (
        c.opera_su_organizacion and f.get("organizacion_id") == str(c.organizacion_id)
        and (f.get("anulado_por") is None or f.get("anulado_por") == str(c.usuario_id))
    )


def _del_comerciante(c: Claims, f: Fila, x: Contexto) -> bool:
    """El negocio cuyo beneficiario es el comerciante de la sesión."""
    return (
        c.rol == ROL_COMERCIANTE and c.usuario_id is not None
        and f.get("beneficiario_id") in x.beneficiarios_del_usuario(str(c.usuario_id))
    )


def _qr_del_comerciante(c: Claims, f: Fila, x: Contexto) -> bool:
    """El QR del beneficiario del comerciante de la sesión. Nadie más lo ve (#12 CA-18, #24 CA-8)."""
    return (
        c.rol == ROL_COMERCIANTE and c.usuario_id is not None
        and f.get("beneficiario_id") in x.beneficiarios_del_usuario(str(c.usuario_id))
    )


def _qr_lo_escribe_el_comerciante(c: Claims, f: Fila, x: Contexto) -> bool:
    """Lo crea o lo revoca el comerciante, y una anulación queda a su nombre (identificador_qr_actualizar)."""
    return _qr_del_comerciante(c, f, x) and f.get("anulado_por") in (None, str(c.usuario_id))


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
    "toma_registro": (_de_entidad, _toma_de_la_entidad),
    "beneficiario": (
        lambda c, f, x: _org(c, f) or (c.rol == ROL_COMERCIANTE and _propio(c, f)) or _tomado_por_la_entidad(c, f, x),
        _de_entidad,
    ),
    "negocio": (
        lambda c, f, x: _de_entidad(c, f, x) or _negocio_tomado(c, f, x) or _del_comerciante(c, f, x),
        _de_entidad,
    ),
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
    "identificador_qr": (_qr_del_comerciante, _qr_lo_escribe_el_comerciante),
    # Catálogo público de ofertas (ADR 0016): lo lee cualquiera, también sin sesión; nadie lo escribe desde la API.
    "oferta": (lambda c, f, x: True, None),
    # Aviso confirmado: lo ve y lo escribe la entidad dueña; el comerciante ve los suyos, sin escribirlos.
    "aviso_oferta": (lambda c, f, x: _de_entidad(c, f, x) or _del_comerciante(c, f, x), _toma_de_la_entidad),
}


# Permisos que se suman al de la entidad para INSERT y UPDATE (en SQL, políticas permisivas).
INSERTAR_ADEMAS: dict[str, Regla] = {
    # El comerciante crea su propio beneficiario y sus negocios en el registro ciudadano.
    "beneficiario": lambda c, f, x: c.rol == ROL_COMERCIANTE and _propio(c, f) and x.es_registro_ciudadano(f.get("organizacion_id")),
    "negocio": lambda c, f, x: _del_comerciante(c, f, x) and x.es_registro_ciudadano(f.get("organizacion_id")),
    # ...y su membresía de comerciante en el registro ciudadano, que pasará a la entidad que lo tome.
    "usuario_organizacion": lambda c, f, x: (
        c.rol == ROL_COMERCIANTE and _propio(c, f) and f.get("rol") == "comerciante"
        and x.es_registro_ciudadano(f.get("organizacion_id"))
    ),
}

# Lo que una inserción debe cumplir además de la política de escritura (en SQL, el WITH CHECK
# de la política de INSERT). Una toma la hace la persona que figura como autora, sobre un
# registro que existe y es ciudadano: sobre cualquier otro no deja nada.
EXIGIR_AL_INSERTAR: dict[str, Regla] = {
    "toma_registro": lambda c, f, x: (
        c.usuario_id is not None and f.get("tomado_por") == str(c.usuario_id)
        and f.get("anulado_por") is None and x.es_beneficiario_ciudadano(f.get("beneficiario_id"))
    ),
    # Un aviso lo confirma la persona que figura como confirmadora, y nace vigente (ADR 0016).
    "aviso_oferta": lambda c, f, x: (
        c.usuario_id is not None and f.get("confirmado_por") == str(c.usuario_id) and f.get("anulado_en") is None
    ),
    # Un QR nace vigente, para un beneficiario vigente y en la organización de ese beneficiario.
    "identificador_qr": lambda c, f, x: (
        f.get("anulado_en") is None
        and x.organizacion_del_beneficiario_vigente(f.get("beneficiario_id")) == f.get("organizacion_id")
    ),
}

_AVANCE_DEL_ENTREGADOR = {("asignada", "en_camino"), ("en_camino", "reportada")}


def _entrega_del_entregador(c: Claims, antigua: Fila, nueva: Fila, x: Contexto) -> bool:
    """El entregador mueve el estado de sus entregas, sin tocar otra columna (en SQL, política y disparador)."""
    if c.rol != ROL_ENTREGADOR or c.usuario_id is None:
        return False
    propias = x.entregadores_del_usuario(str(c.usuario_id))
    if antigua.get("entregador_id") not in propias or nueva.get("entregador_id") not in propias:
        return False
    if {k: v for k, v in nueva.items() if k != "estado"} != {k: v for k, v in antigua.items() if k != "estado"}:
        return False
    return nueva["estado"] == antigua["estado"] or (antigua["estado"], nueva["estado"]) in _AVANCE_DEL_ENTREGADOR


ACTUALIZAR_ADEMAS: dict[str, Callable[[Claims, Fila, Fila, Contexto], bool]] = {
    "entrega": _entrega_del_entregador,
}


def puede_ver(tabla: str, claims: Claims, fila: Fila, ctx: Contexto) -> bool:
    return POLITICAS[tabla][0](claims, fila, ctx)


def puede_escribir(tabla: str, claims: Claims, fila: Fila, ctx: Contexto) -> bool:
    if claims.rol == ROL_CONSULTA:
        return False  # restrictiva de toda tabla de modo normal (núcleo 0004)
    escribir = POLITICAS[tabla][1]
    return escribir is not None and escribir(claims, fila, ctx)


def puede_insertar(tabla: str, claims: Claims, fila: Fila, ctx: Contexto) -> bool:
    adicional = INSERTAR_ADEMAS.get(tabla)
    exigido = EXIGIR_AL_INSERTAR.get(tabla)
    if puede_escribir(tabla, claims, fila, ctx) and (exigido is None or exigido(claims, fila, ctx)):
        return True
    return adicional is not None and adicional(claims, fila, ctx)


def puede_actualizar(tabla: str, claims: Claims, antigua: Fila, nueva: Fila, ctx: Contexto) -> bool:
    """La política de UPDATE: se evalúa la fila de antes (USING) y la de después (WITH CHECK)."""
    if puede_escribir(tabla, claims, antigua, ctx) and puede_escribir(tabla, claims, nueva, ctx):
        return True
    adicional = ACTUALIZAR_ADEMAS.get(tabla)
    return adicional is not None and adicional(claims, antigua, nueva, ctx)


def puede_ver_auditoria(claims: Claims, fila: Fila) -> bool:
    """Un administrador ve la auditoría de su organización."""
    return (
        claims.rol == ROL_ADMIN
        and claims.organizacion_id is not None
        and fila.get("organizacion_id") == str(claims.organizacion_id)
    )
