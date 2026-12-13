"""Backend PostgreSQL: las mismas operaciones, con RLS real en la base.

Cada sesión es una transacción que asume `traza_aplicacion` y fija los claims
(`nucleo.db`). Las políticas las aplica PostgreSQL; este archivo solo arma SQL
explícito a partir del registro de `esquema.py` y traduce los errores de la base a
los de la capa de datos. Cada escritura corre en un savepoint: si una falla y quien
llama la captura, la sesión sigue usable, como en el backend JSON.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any

import psycopg
from psycopg import errors, sql
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .. import db
from ..claims import SIN_CLAIMS, Claims
from . import esquema
from .base import SesionBase, reloj_utc
from .esquema import Tabla
from .protocolo import (
    Conflicto, CuentaAcceso, EnlaceAcceso, ErrorDeDatos, Fila, Prohibido, RegistroAnulado, SesionAcceso,
    ValorInvalido,
)

_GEOMETRIAS = ("punto", "poligono")
_MARCADORES = {
    "uuid": "%s::uuid",
    "timestamptz": "%s::timestamptz",
    "date": "%s::date",
    "double": "%s::double precision",
    "punto": "ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326)",
    "poligono": "ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326)",
}


# ---------------------------------------------------------------------- SQL

def _ref(t: Tabla) -> sql.Identifier:
    return sql.Identifier("traza", t.nombre)


def _marcador(tipo: str) -> sql.SQL:
    return sql.SQL(_MARCADORES.get(tipo, "%s"))


def _parametro(tipo: str, valor: Any) -> Any:
    if valor is None:
        return None
    if tipo == "bytea":
        return base64.b64decode(valor)
    if tipo in _GEOMETRIAS:
        return json.dumps(valor)
    return valor


def _lista_select(t: Tabla) -> sql.Composable:
    piezas = []
    for col in t.columnas:
        ident = sql.Identifier(col.nombre)
        if col.tipo in _GEOMETRIAS:
            piezas.append(sql.SQL("ST_AsGeoJSON({c})::jsonb AS {c}").format(c=ident))
        else:
            piezas.append(ident)
    return sql.SQL(", ").join(piezas)


def _a_fila(t: Tabla, crudo: dict[str, Any]) -> Fila:
    fila: Fila = {}
    for col in t.columnas:
        v = crudo[col.nombre]
        if v is None:
            fila[col.nombre] = None
        elif col.tipo == "uuid":
            fila[col.nombre] = str(v)
        elif col.tipo == "timestamptz":
            fila[col.nombre] = v.astimezone(timezone.utc).isoformat()
        elif col.tipo == "date":
            fila[col.nombre] = v.isoformat()
        elif col.tipo == "bytea":
            fila[col.nombre] = base64.b64encode(bytes(v)).decode("ascii")
        elif col.tipo in _GEOMETRIAS:
            fila[col.nombre] = esquema.normalizar_geometria(v, col.tipo)
        else:
            fila[col.nombre] = v
    return fila


def _traducir(exc: psycopg.Error) -> ErrorDeDatos | None:
    if isinstance(exc, errors.InsufficientPrivilege):
        return Prohibido("La base rechazó la operación (permisos o política de acceso por fila).")
    if isinstance(exc, errors.RestrictViolation):
        return RegistroAnulado("La base rechazó la operación: el registro está anulado o la tabla es de solo inserción.")
    if isinstance(exc, (errors.ForeignKeyViolation, errors.UniqueViolation)):
        return Conflicto(exc.diag.message_primary or "Viola una restricción de la base.")
    if isinstance(exc, (errors.CheckViolation, errors.NotNullViolation, errors.DataException)):
        return ValorInvalido(exc.diag.message_primary or "Valor inválido para la base.")
    return None


def _insertar(conn: psycopg.Connection, t: Tabla, fila: Fila, *, ignorar_existente: bool = False) -> dict | None:
    columnas = sql.SQL(", ").join(sql.Identifier(c.nombre) for c in t.columnas)
    valores = sql.SQL(", ").join(_marcador(c.tipo) for c in t.columnas)
    cierre = (
        sql.SQL(" ON CONFLICT ({}) DO NOTHING").format(sql.Identifier(t.pk)) if ignorar_existente else sql.SQL("")
    )
    consulta = sql.SQL("INSERT INTO {t} ({c}) VALUES ({v}){cierre} RETURNING {sel}").format(
        t=_ref(t), c=columnas, v=valores, cierre=cierre, sel=_lista_select(t)
    )
    params = [_parametro(c.tipo, fila[c.nombre]) for c in t.columnas]
    return conn.execute(consulta, params).fetchone()


_TABLAS_DE_SEMILLA: tuple[str, ...] = tuple(esquema.TABLAS) + ("cuenta_acceso",)


@contextmanager
def sin_rls_para_semilla(conn: psycopg.Connection) -> Iterator[None]:
    """Permite cargar la semilla con un dueño NOSUPERUSER y NOBYPASSRLS.

    El dueño de las tablas está sujeto a `FORCE ROW LEVEL SECURITY`. Para la carga
    inicial se desactiva FORCE dentro de una transacción y se vuelve a activar antes
    de confirmar. Si algo falla, la transacción revierte y las tablas conservan FORCE.
    Con un rol que ya salta RLS (superusuario o BYPASSRLS) no hace nada.
    """
    fila = conn.execute(
        "SELECT (rolsuper OR rolbypassrls) AS puede FROM pg_roles WHERE rolname = current_user"
    ).fetchone()
    if fila is None:
        raise RuntimeError("No se pudo consultar el rol actual de PostgreSQL.")
    puede = fila["puede"] if isinstance(fila, dict) else fila[0]
    if puede:
        yield
        return
    with conn.transaction():
        for nombre in _TABLAS_DE_SEMILLA:
            conn.execute(
                sql.SQL("ALTER TABLE traza.{} NO FORCE ROW LEVEL SECURITY").format(sql.Identifier(nombre))
            )
        yield
        for nombre in _TABLAS_DE_SEMILLA:
            conn.execute(
                sql.SQL("ALTER TABLE traza.{} FORCE ROW LEVEL SECURITY").format(sql.Identifier(nombre))
            )


def cargar_semilla(conn: psycopg.Connection, datos: dict[str, list[Fila]]) -> dict[str, int]:
    """Inserta los datos simulados con una conexión del administrador. Es idempotente.

    No carga la auditoría: la semilla no tiene. Si el rol administrador no salta RLS,
    `semilla.main` lo envuelve en `sin_rls_para_semilla`. Una jornada que ya fue
    cancelada en la base no vuelve a recibir sus entregas de semilla: la cancelación
    es un cambio de estado posterior y la semilla no la revierte.
    """
    conteo: dict[str, int] = {}
    with conn.transaction():
        jornadas_canceladas: set[str] = set()
        if datos.get("entrega"):
            filas = conn.execute(
                "SELECT id FROM traza.jornada WHERE anulado_en IS NOT NULL"
            ).fetchall()
            jornadas_canceladas = {
                str(f["id"] if isinstance(f, dict) else f[0]) for f in filas
            }
        for nombre, t in esquema.TABLAS.items():
            conteo[nombre] = 0
            for fila in datos.get(nombre, []):
                if nombre == "entrega" and str(fila.get("jornada_id")) in jornadas_canceladas:
                    continue
                if _insertar(conn, t, fila, ignorar_existente=True) is not None:
                    conteo[nombre] += 1
    return conteo


def crear_cuenta_acceso(
    conn: psycopg.Connection, *, usuario_id: str, tipo: str, indice: bytes, version_indice: int,
    hash_clave: str | None,
) -> str | None:
    """Crea una cuenta con una conexión del administrador (semilla y pruebas). Idempotente por usuario.

    La aplicación no crea cuentas por aquí: no tiene permisos sobre la tabla.
    """
    fila = conn.execute(
        "INSERT INTO traza.cuenta_acceso (usuario_id, tipo, indice_ciego, version_indice, hash_clave)"
        " VALUES (%s::uuid, %s, %s, %s, %s)"
        " ON CONFLICT (usuario_id) WHERE anulado_en IS NULL DO NOTHING RETURNING id",
        (usuario_id, tipo, indice, version_indice, hash_clave),
    ).fetchone()
    if fila is None:
        return None
    valor = fila["id"] if isinstance(fila, dict) else fila[0]
    return str(valor)


def _sesion_acceso(fila: dict[str, Any] | None) -> SesionAcceso | None:
    if fila is None:
        return None
    return SesionAcceso(
        id=str(fila["sesion_id"]), cuenta_id=str(fila["cuenta_id"]), usuario_id=str(fila["usuario_id"]),
        organizacion_id=str(fila["organizacion_id"]), rol=fila["rol"], nombre_visible=fila["nombre_visible"],
        vence_en=fila["vence_en"].astimezone(timezone.utc),
    )


class AccesoPostgres:
    """Cuentas y sesiones por las funciones del dueño (migración 0002 de identidad)."""

    def __init__(self, sesion: SesionPostgres) -> None:
        self._s = sesion

    def buscar_cuenta(self, tipo: str, indices: Sequence[bytes]) -> CuentaAcceso | None:
        fila = self._s._ejecutar(
            sql.SQL("SELECT * FROM traza.acceso_buscar_cuenta(%s, %s::bytea[])"), (tipo, list(indices))
        ).fetchone()
        if fila is None:
            return None
        hasta = fila["bloqueada_hasta"]
        return CuentaAcceso(
            id=str(fila["cuenta_id"]), usuario_id=str(fila["usuario_id"]), hash_clave=fila["hash_clave"],
            bloqueada_hasta=None if hasta is None else hasta.astimezone(timezone.utc),
        )

    def registrar_fallo(self, cuenta_id: str, maximo: int, bloqueo: timedelta) -> datetime | None:
        fila = self._s._ejecutar(
            sql.SQL("SELECT traza.acceso_registrar_fallo(%s::uuid, %s, %s) AS hasta"), (cuenta_id, maximo, bloqueo)
        ).fetchone()
        hasta = None if fila is None else fila["hasta"]
        return None if hasta is None else hasta.astimezone(timezone.utc)

    def abrir_sesion(self, cuenta_id: str, token_hmac: bytes, version: int, duracion: timedelta) -> SesionAcceso | None:
        return _sesion_acceso(self._s._ejecutar(
            sql.SQL("SELECT * FROM traza.acceso_abrir_sesion(%s::uuid, %s, %s::smallint, %s)"),
            (cuenta_id, token_hmac, version, duracion),
        ).fetchone())

    def resolver_sesion(self, token_hmac: bytes) -> SesionAcceso | None:
        return _sesion_acceso(self._s._ejecutar(
            sql.SQL("SELECT * FROM traza.acceso_resolver_sesion(%s)"), (token_hmac,)
        ).fetchone())

    def cerrar_sesion(self, token_hmac: bytes, motivo: str) -> str | None:
        fila = self._s._ejecutar(
            sql.SQL("SELECT traza.acceso_cerrar_sesion(%s, %s) AS id"), (token_hmac, motivo)
        ).fetchone()
        return None if fila is None or fila["id"] is None else str(fila["id"])

    def emitir_enlace(
        self, usuario_id: str, indice: bytes, version_indice: int, token_hmac: bytes, version: int,
        duracion: timedelta,
    ) -> EnlaceAcceso | None:
        fila = self._s._ejecutar(
            sql.SQL("SELECT * FROM traza.acceso_emitir_enlace(%s::uuid, %s, %s::smallint, %s, %s::smallint, %s)"),
            (usuario_id, indice, version_indice, token_hmac, version, duracion),
        ).fetchone()
        if fila is None:
            return None
        return EnlaceAcceso(id=str(fila["enlace_id"]), vence_en=fila["vence_en"].astimezone(timezone.utc))

    def tomar_membresia(self, beneficiario_id: str) -> bool:
        fila = self._s._ejecutar(
            sql.SQL("SELECT traza.acceso_tomar_membresia(%s::uuid) AS movida"), (beneficiario_id,)
        ).fetchone()
        return bool(fila and fila["movida"])

    def consumir_enlace(
        self, token_hmac: bytes, token_sesion: bytes, version: int, duracion: timedelta
    ) -> SesionAcceso | None:
        return _sesion_acceso(self._s._ejecutar(
            sql.SQL("SELECT * FROM traza.acceso_consumir_enlace(%s, %s, %s::smallint, %s)"),
            (token_hmac, token_sesion, version, duracion),
        ).fetchone())

    def sesion_sin_clave(self, token_hmac: bytes) -> bool:
        fila = self._s._ejecutar(
            sql.SQL("SELECT traza.acceso_sesion_sin_clave(%s) AS sin_clave"), (token_hmac,)
        ).fetchone()
        return bool(fila and fila["sin_clave"])

    def crear_clave(self, token_hmac: bytes, hash_clave: str) -> str | None:
        fila = self._s._ejecutar(
            sql.SQL("SELECT traza.acceso_crear_clave(%s, %s) AS id"), (token_hmac, hash_clave)
        ).fetchone()
        return None if fila is None or fila["id"] is None else str(fila["id"])


# ------------------------------------------------------------------- almacén

class AlmacenPostgres:
    backend = "postgres"

    def __init__(self, pool: ConnectionPool | None = None, reloj: Callable[[], datetime] = reloj_utc) -> None:
        self._pool = pool
        self._reloj = reloj

    def ids_de_organizaciones(self) -> list[str]:
        """Organizaciones vigentes para las simulaciones que cruzan entidades.

        La función `traza.organizaciones_para_simulacion()` solo devuelve ids. Cada
        lectura posterior abre una sesión con los claims de esa organización, así que
        sigue sujeta a RLS y a sus políticas.
        """
        with db.transaccion(SIN_CLAIMS, pool=self._pool) as conn:
            filas = conn.execute("SELECT traza.organizaciones_para_simulacion() AS id").fetchall()
        return sorted(str(f["id"] if isinstance(f, dict) else f[0]) for f in filas)

    @contextmanager
    def sesion(self, claims: Claims) -> Iterator[SesionPostgres]:
        with db.transaccion(claims, pool=self._pool) as conn:
            yield SesionPostgres(conn, claims, self._reloj)

    def cerrar(self) -> None:
        if self._pool is not None:
            self._pool.close()
        else:
            db.cerrar_pool()


class SesionPostgres(SesionBase):
    def __init__(self, conn: psycopg.Connection, claims: Claims, reloj: Callable[[], datetime]) -> None:
        super().__init__(claims, reloj)
        self._c = conn

    def acceso(self) -> AccesoPostgres:
        return AccesoPostgres(self)

    def _ejecutar(self, consulta: sql.Composable, params: list[Any] | tuple[Any, ...] = ()) -> psycopg.Cursor:
        """Corre en un savepoint y traduce los errores de la base."""
        try:
            with self._c.transaction():
                return self._c.execute(consulta, params)
        except psycopg.Error as exc:
            traducido = _traducir(exc)
            if traducido is None:
                raise
            raise traducido from exc

    def _donde(self, t: Tabla, filtros: dict[str, Any], incluir_anuladas: bool) -> tuple[sql.Composable, list[Any]]:
        condiciones: list[sql.Composable] = []
        params: list[Any] = []
        for nombre, valor in filtros.items():
            col = t.por_nombre[nombre]
            if valor is None:
                condiciones.append(sql.SQL("{} IS NULL").format(sql.Identifier(nombre)))
            else:
                condiciones.append(sql.SQL("{} = {}").format(sql.Identifier(nombre), _marcador(col.tipo)))
                params.append(_parametro(col.tipo, valor))
        if not incluir_anuladas:
            condiciones.append(sql.SQL("anulado_en IS NULL"))
        if not condiciones:
            return sql.SQL(""), params
        return sql.SQL(" WHERE ") + sql.SQL(" AND ").join(condiciones), params

    def organizacion_ciudadana(self) -> str | None:
        fila = self._ejecutar(sql.SQL("SELECT traza.organizacion_ciudadana() AS id")).fetchone()
        return None if fila is None or fila["id"] is None else str(fila["id"])

    def existe_beneficiario_ciudadano(self, seudonimos: Sequence[bytes]) -> bool:
        if not seudonimos:
            return False
        try:
            fila = self._ejecutar(
                sql.SQL("SELECT traza.beneficiario_ciudadano_por_documento(%s::bytea[]) AS existe"),
                (list(seudonimos),),
            ).fetchone()
        except psycopg.errors.UndefinedFunction:
            # La migración 0010 todavía no está aplicada. El índice único por organización
            # sigue impidiendo el duplicado y el contrato responde igual; el chequeo global
            # empieza a funcionar en cuanto se aplique la migración.
            return False
        return bool(fila and fila["existe"])

    def solicitud_por_numero_y_telefono(
        self, numero: str, indices: Sequence[bytes]
    ) -> tuple[str, str] | None:
        """Busca una solicitud por número y teléfono con la función de permisos propios (#108)."""
        if not indices:
            return None
        fila = self._ejecutar(
            sql.SQL("SELECT * FROM traza.solicitud_por_numero_y_telefono(%s, %s::bytea[])"),
            (numero, list(indices)),
        ).fetchone()
        if fila is None:
            return None
        return str(fila["beneficiario_id"]), str(fila["organizacion_id"])

    def organizaciones_receptoras(self) -> list[Fila]:
        filas = self._ejecutar(sql.SQL("SELECT id, nombre, tipo FROM traza.organizaciones_receptoras()")).fetchall()
        return [{"id": str(f["id"]), "nombre": f["nombre"], "tipo": f["tipo"]} for f in filas]

    def resolver_qr(self, huellas: Sequence[bytes]) -> str | None:
        if not huellas:
            return None
        fila = self._ejecutar(
            sql.SQL("SELECT traza.resolver_qr(%s::bytea[]) AS id"), (list(huellas),)
        ).fetchone()
        return None if fila is None or fila["id"] is None else str(fila["id"])

    # ----------------------------------------------------------------- lectura
    def leer_todas(self, t: Tabla, filtros: dict[str, Any], incluir_anuladas: bool) -> list[Fila]:
        donde, params = self._donde(t, filtros, incluir_anuladas)
        consulta = sql.SQL("SELECT {sel} FROM {t}{w} ORDER BY creado_en, {pk}").format(
            sel=_lista_select(t), t=_ref(t), w=donde, pk=sql.Identifier(t.pk)
        )
        return [_a_fila(t, r) for r in self._ejecutar(consulta, params).fetchall()]

    def leer_una(self, t: Tabla, pk: str) -> Fila | None:
        col = t.por_nombre[t.pk]
        consulta = sql.SQL("SELECT {sel} FROM {t} WHERE {pk} = {m}").format(
            sel=_lista_select(t), t=_ref(t), pk=sql.Identifier(t.pk), m=_marcador(col.tipo)
        )
        fila = self._ejecutar(consulta, [pk]).fetchone()
        return None if fila is None else _a_fila(t, fila)

    # --------------------------------------------------------------- escritura
    def insertar_fila(self, t: Tabla, fila: Fila) -> Fila:
        try:
            with self._c.transaction():
                crudo = _insertar(self._c, t, fila)
        except psycopg.Error as exc:
            traducido = _traducir(exc)
            if traducido is None:
                raise
            raise traducido from exc
        assert crudo is not None
        return _a_fila(t, crudo)

    def _modificar(self, t: Tabla, pk: str, cambios: Fila, extra: sql.Composable = sql.SQL("")) -> Fila:
        asignaciones = sql.SQL(", ").join(
            sql.SQL("{} = {}").format(sql.Identifier(c), _marcador(t.por_nombre[c].tipo)) for c in cambios
        )
        pk_col = t.por_nombre[t.pk]
        consulta = sql.SQL("UPDATE {t} SET {a} WHERE {pk} = {m}{extra} RETURNING {sel}").format(
            t=_ref(t), a=asignaciones, pk=sql.Identifier(t.pk), m=_marcador(pk_col.tipo), extra=extra,
            sel=_lista_select(t),
        )
        params = [_parametro(t.por_nombre[c].tipo, v) for c, v in cambios.items()] + [pk]
        crudo = self._ejecutar(consulta, params).fetchone()
        if crudo is None:
            # La fila se vio al leerla, así que 0 filas afectadas es la política de escritura.
            raise Prohibido(f"La sesión no puede modificar {t.nombre} {pk} (política de acceso por fila).")
        return _a_fila(t, crudo)

    def actualizar_fila(self, t: Tabla, pk: str, cambios: Fila) -> Fila:
        return self._modificar(t, pk, cambios)

    def anular_fila(self, t: Tabla, pk: str, marcas: Fila) -> Fila:
        return self._modificar(t, pk, marcas, sql.SQL(" AND anulado_en IS NULL"))

    # ---------------------------------------------------------------- auditoría
    def insertar_auditoria(self, accion: str, entidad: str, entidad_id: str | None, detalle: dict[str, Any]) -> None:
        self._ejecutar(
            sql.SQL("INSERT INTO traza.auditoria (accion, entidad, entidad_id, detalle) VALUES (%s, %s, %s, %s)"),
            (accion, entidad, entidad_id, Jsonb(detalle)),
        )

    def leer_auditoria(self) -> list[Fila]:
        filas = self._ejecutar(sql.SQL("SELECT * FROM traza.auditoria ORDER BY id")).fetchall()
        resultado: list[Fila] = []
        for r in filas:
            resultado.append({
                "id": r["id"],
                "ocurrido_en": r["ocurrido_en"].astimezone(timezone.utc).isoformat(),
                "usuario_id": None if r["usuario_id"] is None else str(r["usuario_id"]),
                "organizacion_id": None if r["organizacion_id"] is None else str(r["organizacion_id"]),
                "rol": r["rol"],
                "accion": r["accion"],
                "entidad": r["entidad"],
                "entidad_id": r["entidad_id"],
                "detalle": r["detalle"],
                "hash_anterior": None if r["hash_anterior"] is None else base64.b64encode(bytes(r["hash_anterior"])).decode("ascii"),
                "hash": base64.b64encode(bytes(r["hash"])).decode("ascii"),
            })
        return resultado

    def verificar_cadena(self) -> int | None:
        fila = self._ejecutar(sql.SQL("SELECT traza.verificar_cadena_auditoria() AS primera")).fetchone()
        return None if fila is None else fila["primera"]
