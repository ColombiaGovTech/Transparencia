"""Las pruebas que tocan PostgreSQL se pueden excluir y no corren sin servidor nombrado."""

from __future__ import annotations

import os
import subprocess
import sys

from .conftest import SRC


def _pytest(*args: str, **entorno: str) -> subprocess.CompletedProcess[str]:
    env = {k: v for k, v in os.environ.items()
           if k not in ("TRAZA_TEST_ADMIN_URL", "TRAZA_TEST_OWNER_URL", "CI")}
    env.update(entorno)
    return subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *args],
                          cwd=SRC, env=env, capture_output=True, text=True, timeout=300)


def test_sin_marca_postgres_no_queda_ninguna_variante_de_base():
    r = _pytest("--collect-only", "-q", "-m", "not postgres")
    ids = [linea for linea in r.stdout.splitlines() if "::" in linea]
    assert ids, r.stdout + r.stderr
    def parametros(i: str) -> list[str]:
        return i.split("[", 1)[1].rstrip("]").split("-") if "[" in i else []

    tocan = [i for i in ids if "postgres" in parametros(i) or i.startswith("tests/test_postgres.py")]
    assert tocan == []


def test_sin_la_variable_las_de_postgres_se_saltan_y_en_el_ci_fallan():
    prueba = "tests/test_claims.py::test_dos_transacciones_seguidas_en_la_misma_conexion_no_heredan_rol_ni_claims"
    r = _pytest(prueba, "-q")
    assert r.returncode == 0 and "1 skipped" in r.stdout, r.stdout
    assert "TRAZA_TEST_ADMIN_URL" in r.stdout
    r = _pytest(prueba, "-q", CI="true")
    assert r.returncode != 0, r.stdout


def test_hay_una_sola_definicion_de_la_url_del_servidor_de_pruebas():
    """Una fusión dejó dos asignaciones y la segunda devolvía el valor por defecto de traza-db."""
    texto = (SRC / "tests" / "conftest.py").read_text(encoding="utf-8")
    assert texto.count("URL_SERVIDOR = ") == 1
    assert "54340" not in texto.split("URL_SERVIDOR = ", 1)[1].split("\n", 1)[0]


def test_en_el_ci_una_url_que_no_conecta_falla():
    prueba = "tests/test_claims.py::test_dos_transacciones_seguidas_en_la_misma_conexion_no_heredan_rol_ni_claims"
    r = _pytest(prueba, "-q", CI="true", TRAZA_TEST_ADMIN_URL="postgresql://x:y@127.0.0.1:1/postgres")
    assert r.returncode != 0, r.stdout

