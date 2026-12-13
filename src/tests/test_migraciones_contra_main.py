"""Las migraciones nuevas de una rama no chocan con las que ya están en main.

`test_migraciones_reglas.py` ya falla si dos migraciones de una misma carpeta comparten
número, pero solo ve el árbol de la rama. Dos ramas cortadas antes de que la otra
entrara pueden traer cada una su `0006` en la misma carpeta: cada una pasa sola y main
se rompe al fusionar la segunda (así pasó con el #54 y el #57 el 2026-12-12).

Esta prueba compara la rama con `origin/main`: toda migración que la rama agrega (no
está en la base común) debe llevar un número mayor que la última de su carpeta en main.
Con un número igual choca; con uno menor, el migrador la rechaza porque ya se aplicaron
otras posteriores. Corre sin base de datos. Se salta si `origin/main` no existe en el
clon (por ejemplo, un checkout superficial); conviene hacer `git fetch origin` antes.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Iterable
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
CARPETAS = ("src/db/migraciones", "src/app/modulos")
_RUTA = re.compile(r"^(?P<carpeta>.+/migraciones)/(?P<nombre>(?P<numero>\d{4})_[a-z0-9_]+\.sql)$")


def por_carpeta(rutas: Iterable[str]) -> dict[str, set[str]]:
    """Agrupa rutas de migraciones (relativas a la raíz) por su carpeta."""
    grupos: dict[str, set[str]] = {}
    for ruta in rutas:
        coincide = _RUTA.match(ruta)
        if coincide:
            grupos.setdefault(coincide["carpeta"], set()).add(coincide["nombre"])
    return grupos


def choques(main: dict[str, set[str]], base: dict[str, set[str]], rama: dict[str, set[str]]) -> list[str]:
    """Migraciones que la rama agrega con un número que no sigue a la última de main."""
    problemas = []
    for carpeta, nombres in sorted(rama.items()):
        nuevas = nombres - base.get(carpeta, set()) - main.get(carpeta, set())
        en_main = main.get(carpeta, set())
        ultima = max((int(n[:4]) for n in en_main), default=0)
        for nombre in sorted(nuevas):
            numero = int(nombre[:4])
            if numero > ultima:
                continue
            iguales = sorted(n for n in en_main if int(n[:4]) == numero)
            if iguales:
                problemas.append(f"{carpeta}/{nombre}: el número {numero:04d} ya lo usa main en {', '.join(iguales)}")
            else:
                problemas.append(
                    f"{carpeta}/{nombre}: main ya llega a {ultima:04d}; la migración nueva debe ser {ultima + 1:04d} o mayor"
                )
    return problemas


# ------------------------------------------------------------------ la lógica, siempre

def test_una_migracion_nueva_con_el_numero_de_otra_de_main_choca():
    main = {"src/db/migraciones": {"0005_a.sql", "0006_identificador_qr.sql"}}
    base = {"src/db/migraciones": {"0005_a.sql"}}
    rama = {"src/db/migraciones": {"0005_a.sql", "0006_funciones_dueno.sql"}}
    assert choques(main, base, rama) == [
        "src/db/migraciones/0006_funciones_dueno.sql: el número 0006 ya lo usa main en 0006_identificador_qr.sql"
    ]


def test_una_migracion_nueva_menor_que_la_ultima_de_main_choca():
    main = {"src/app/modulos/identidad/migraciones": {"0001_a.sql", "0002_b.sql", "0004_d.sql"}}
    rama = {"src/app/modulos/identidad/migraciones": {"0001_a.sql", "0002_b.sql", "0003_c.sql"}}
    assert choques(main, {}, rama) == [
        "src/app/modulos/identidad/migraciones/0003_c.sql: main ya llega a 0004; la migración nueva debe ser 0005 o mayor"
    ]


def test_sin_choque_cuando_la_nueva_sigue_a_main_o_la_carpeta_es_otra():
    main = {"src/db/migraciones": {"0006_a.sql"}, "src/app/modulos/registro/migraciones": {"0002_x.sql"}}
    rama = {
        "src/db/migraciones": {"0006_a.sql", "0007_b.sql"},
        "src/app/modulos/entregas/migraciones": {"0006_c.sql"},
    }
    assert choques(main, {"src/db/migraciones": {"0006_a.sql"}}, rama) == []


def test_una_rama_atrasada_no_se_marca_por_lo_que_le_falta_de_main():
    main = {"src/db/migraciones": {"0001_a.sql", "0002_b.sql"}}
    base = {"src/db/migraciones": {"0001_a.sql"}}
    assert choques(main, base, base) == []


def test_las_rutas_se_agrupan_por_carpeta_de_migraciones():
    rutas = [
        "src/db/migraciones/0001_a.sql",
        "src/app/modulos/ingesta/migraciones/0001_b.sql",
        "src/app/modulos/ingesta/rutas.py",
        "src/app/modulos/ingesta/migraciones/.gitkeep",
    ]
    assert por_carpeta(rutas) == {
        "src/db/migraciones": {"0001_a.sql"},
        "src/app/modulos/ingesta/migraciones": {"0001_b.sql"},
    }


# ------------------------------------------------------------------ la rama contra main

def _git(*argumentos: str) -> str:
    resultado = subprocess.run(["git", *argumentos], cwd=RAIZ, capture_output=True, text=True, check=False)
    if resultado.returncode != 0:
        raise LookupError(resultado.stderr.strip())
    return resultado.stdout


def _arbol(referencia: str) -> dict[str, set[str]]:
    return por_carpeta(_git("ls-tree", "-r", "--name-only", referencia, "--", *CARPETAS).split())


def test_las_migraciones_nuevas_de_la_rama_siguen_a_las_de_main():
    try:
        main = _arbol("origin/main")
        base = _arbol(_git("merge-base", "HEAD", "origin/main").strip())
    except (LookupError, FileNotFoundError) as error:
        pytest.skip(f"Sin origin/main en este clon ({error}). Haga `git fetch origin` y vuelva a correr.")
    # La rama se lee del disco para incluir migraciones aún sin commit.
    rama = por_carpeta(str(p.relative_to(RAIZ)) for c in CARPETAS for p in (RAIZ / c).rglob("*.sql"))
    problemas = choques(main, base, rama)
    assert not problemas, (
        "Migraciones de esta rama que chocan con main. Renumérelas después de `git fetch origin`:\n  "
        + "\n  ".join(problemas)
    )
