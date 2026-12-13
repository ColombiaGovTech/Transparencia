"""Pruebas del proceso trabajador (`app.trabajador`, issue #49)."""

from __future__ import annotations

from app import trabajador


def test_trabajador_ejecuta_un_ciclo_y_termina_limpiamente():
    resumen = trabajador.correr(una_vez=True)
    assert set(resumen.keys()) == {"recalculados", "expandidos", "reintentados", "descartados"}
    assert all(isinstance(v, int) and v >= 0 for v in resumen.values())


def test_trabajador_cli_una_vez_devuelve_cero():
    assert trabajador.main(["--una-vez"]) == 0
