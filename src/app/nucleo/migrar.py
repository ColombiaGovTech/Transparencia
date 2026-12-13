"""Migrador de TRAZA: SQL numerado que solo avanza.

Aplica primero las migraciones del núcleo (`src/db/migraciones/*.sql`) y luego las
de cada módulo (`app/modulos/<modulo>/migraciones/*.sql`) en el orden de
`nucleo.modulos.MODULOS`. Cada archivo corre en su propia transacción junto con su
registro en `traza.migracion_aplicada`.

Reglas:
- Nombre `NNNN_descripcion.sql`; el número no se repite dentro de un origen.
- Solo avanza: una migración nueva con número menor que alguna ya aplicada del
  mismo origen se rechaza; una ya aplicada que cambió de contenido, también.
- Nada se borra: un archivo con DELETE, TRUNCATE, DROP TABLE o COLUMN (y otros
  que desarman las barreras) no se aplica. La única excepción es la región entre
  los marcadores `-- traza:anti-borrado:inicio` y `-- traza:anti-borrado:fin`.

Uso (desde `src/`):
    TRAZA_ADMIN_DATABASE_URL=postgresql://... python -m app.nucleo.migrar
    python -m app.nucleo.migrar --estado
La credencial del administrador viene del entorno y no se escribe en appsettings.json.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import psycopg
from psycopg import sql

from .modulos import MODULOS

RAIZ_SRC = Path(__file__).resolve().parents[2]
DIR_BASE = RAIZ_SRC / "db" / "migraciones"
DIR_MODULOS = RAIZ_SRC / "app" / "modulos"
ORIGEN_NUCLEO = "nucleo"
CLAVE_BLOQUEO = 7203392

_NOMBRE = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")
_REGION_PERMITIDA = re.compile(r"--\s*traza:anti-borrado:inicio.*?--\s*traza:anti-borrado:fin", re.S)
_MARCADOR = re.compile(r"--\s*traza:anti-borrado:(inicio|fin)")
_COMENTARIOS = re.compile(r"--[^\n]*|/\*.*?\*/", re.S)
_PROHIBIDO: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(patron, re.I), nombre)
    for patron, nombre in (
        (r"\bDELETE\b", "DELETE"),
        (r"\bTRUNCATE\b", "TRUNCATE"),
        (r"\bDROP\s+TABLE\b", "DROP TABLE"),
        (r"\bDROP\s+COLUMN\b", "DROP COLUMN"),
        (r"\bDROP\s+SCHEMA\b", "DROP SCHEMA"),
        (r"\bDROP\s+DATABASE\b", "DROP DATABASE"),
        (r"\bDISABLE\s+TRIGGER\b", "DISABLE TRIGGER"),
        (r"\bDISABLE\s+ROW\s+LEVEL\s+SECURITY\b", "DISABLE ROW LEVEL SECURITY"),
        (r"\bNO\s+FORCE\s+ROW\s+LEVEL\s+SECURITY\b", "NO FORCE ROW LEVEL SECURITY"),
    )
)

_CONTROL = """
CREATE SCHEMA IF NOT EXISTS traza;
CREATE TABLE IF NOT EXISTS traza.migracion_aplicada (
    origen      text        NOT NULL,
    nombre      text        NOT NULL,
    checksum    text        NOT NULL,
    aplicada_en timestamptz NOT NULL DEFAULT now(),
    aplicada_por text       NOT NULL,
    PRIMARY KEY (origen, nombre)
);
"""


class MigracionInvalida(RuntimeError):
    pass


@dataclass(frozen=True)
class Migracion:
    origen: str
    nombre: str
    ruta: Path
    texto: str
    checksum: str

    @property
    def numero(self) -> int:
        return int(self.nombre[:4])

    @property
    def clave(self) -> str:
        return f"{self.origen}/{self.nombre}"


def infracciones(texto: str) -> list[str]:
    """Qué reglas de 'nada se borra' incumple un archivo de migración."""
    marcadores = [m.group(1) for m in _MARCADOR.finditer(texto)]
    if marcadores.count("inicio") != marcadores.count("fin") or marcadores != ["inicio", "fin"] * (len(marcadores) // 2):
        return ["marcadores anti-borrado desbalanceados"]
    sin_region = _REGION_PERMITIDA.sub("", texto)
    sin_comentarios = _COMENTARIOS.sub("", sin_region)
    return [nombre for patron, nombre in _PROHIBIDO if patron.search(sin_comentarios)]


def _normalizar(texto: str) -> str:
    return texto.replace("\r\n", "\n")


def _leer_directorio(directorio: Path, origen: str) -> list[Migracion]:
    if not directorio.is_dir():
        return []
    encontradas: list[Migracion] = []
    for ruta in sorted(directorio.glob("*.sql")):
        if not _NOMBRE.match(ruta.name):
            raise MigracionInvalida(f"{origen}/{ruta.name}: el nombre debe ser NNNN_descripcion.sql en minúsculas.")
        texto = _normalizar(ruta.read_text(encoding="utf-8"))
        encontradas.append(
            Migracion(origen, ruta.name, ruta, texto, hashlib.sha256(texto.encode("utf-8")).hexdigest())
        )
    numeros = [m.numero for m in encontradas]
    repetidos = {n for n in numeros if numeros.count(n) > 1}
    if repetidos:
        raise MigracionInvalida(f"{origen}: números de migración repetidos: {sorted(repetidos)}")
    return encontradas


def descubrir(
    dir_base: Path = DIR_BASE, dir_modulos: Path = DIR_MODULOS, modulos: Sequence[str] = MODULOS
) -> list[Migracion]:
    """Migraciones en el orden de aplicación: núcleo primero, luego cada módulo."""
    todas = _leer_directorio(dir_base, ORIGEN_NUCLEO)
    for modulo in modulos:
        todas += _leer_directorio(dir_modulos / modulo / "migraciones", modulo)
    return todas


def _aplicadas(conn: psycopg.Connection) -> dict[tuple[str, str], str]:
    existe = conn.execute("SELECT to_regclass('traza.migracion_aplicada') IS NOT NULL").fetchone()
    if not existe or not existe[0]:
        return {}
    filas = conn.execute("SELECT origen, nombre, checksum FROM traza.migracion_aplicada").fetchall()
    return {(f[0], f[1]): f[2] for f in filas}


def estado(conn: psycopg.Connection, **kwargs) -> list[tuple[str, str]]:
    """(clave, 'aplicada' | 'pendiente') de cada migración conocida."""
    aplicadas = _aplicadas(conn)
    return [
        (m.clave, "aplicada" if (m.origen, m.nombre) in aplicadas else "pendiente")
        for m in descubrir(**kwargs)
    ]


def _comprobar(todas: list[Migracion], aplicadas: dict[tuple[str, str], str]) -> list[Migracion]:
    """Valida el historial y devuelve las pendientes en orden."""
    por_clave = {(m.origen, m.nombre): m for m in todas}
    for (origen, nombre), checksum in aplicadas.items():
        actual = por_clave.get((origen, nombre))
        if actual is None:
            raise MigracionInvalida(f"{origen}/{nombre} ya está aplicada y su archivo no existe.")
        if actual.checksum != checksum:
            raise MigracionInvalida(
                f"{origen}/{nombre} ya está aplicada y su contenido cambió. "
                "Las migraciones solo avanzan: escriba una nueva."
            )
    pendientes = [m for m in todas if (m.origen, m.nombre) not in aplicadas]
    for m in pendientes:
        mayor = max((int(n[:4]) for (o, n) in aplicadas if o == m.origen), default=0)
        if m.numero < mayor:
            raise MigracionInvalida(
                f"{m.clave} es nueva pero hay migraciones posteriores de {m.origen} ya aplicadas "
                f"(hasta la {mayor:04d}). Numérela después de la última."
            )
        malas = infracciones(m.texto)
        if malas:
            raise MigracionInvalida(f"{m.clave} no cumple la regla de que nada se borra: {', '.join(malas)}.")
    return pendientes


def fijar_clave_rol(conn: psycopg.Connection, rol: str, clave: str) -> None:
    """Asigna la contraseña de un rol de conexión sin escribirla en ningún archivo."""
    conn.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(rol), sql.Literal(clave)))


def migrar(
    conn: psycopg.Connection,
    *,
    clave_conexion: str | None = None,
    rol_conexion: str = "traza_conexion",
    dir_base: Path = DIR_BASE,
    dir_modulos: Path = DIR_MODULOS,
    modulos: Sequence[str] = MODULOS,
) -> list[str]:
    """Aplica las migraciones pendientes. `conn` debe estar en autocommit y ser del administrador."""
    if not conn.autocommit:
        raise MigracionInvalida("La conexión del migrador debe estar en autocommit.")
    todas = descubrir(dir_base, dir_modulos, modulos)
    conn.execute("SELECT pg_advisory_lock(%s)", (CLAVE_BLOQUEO,))
    try:
        conn.execute(_CONTROL)
        pendientes = _comprobar(todas, _aplicadas(conn))
        hechas: list[str] = []
        for m in pendientes:
            with conn.transaction():
                conn.execute(m.texto)
                conn.execute(
                    "INSERT INTO traza.migracion_aplicada (origen, nombre, checksum, aplicada_por)"
                    " VALUES (%s, %s, %s, current_user)",
                    (m.origen, m.nombre, m.checksum),
                )
            hechas.append(m.clave)
        if clave_conexion:
            fijar_clave_rol(conn, rol_conexion, clave_conexion)
        return hechas
    finally:
        conn.execute("SELECT pg_advisory_unlock(%s)", (CLAVE_BLOQUEO,))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Aplica las migraciones SQL de TRAZA.")
    parser.add_argument("--estado", action="store_true", help="solo lista aplicadas y pendientes")
    args = parser.parse_args(argv)

    url = os.environ.get("TRAZA_ADMIN_DATABASE_URL")
    if not url:
        print("Falta la variable TRAZA_ADMIN_DATABASE_URL (credencial del administrador).", file=sys.stderr)
        return 2
    with psycopg.connect(url, autocommit=True) as conn:
        if args.estado:
            for clave, situacion in estado(conn):
                print(f"{situacion:9} {clave}")
            return 0
        try:
            hechas = migrar(
                conn,
                clave_conexion=os.environ.get("TRAZA_CONEXION_CLAVE"),
                rol_conexion=os.environ.get("TRAZA_CONEXION_ROL", "traza_conexion"),
            )
        except MigracionInvalida as exc:
            print(f"Migración rechazada: {exc}", file=sys.stderr)
            return 1
    print(f"Aplicadas: {len(hechas)}")
    for clave in hechas:
        print(f"  {clave}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
