"""El módulo conversacion está registrado; su lógica la trae el issue #23."""

from __future__ import annotations

from app.nucleo.modulos import MODULOS


def test_conversacion_va_despues_de_registro_en_la_lista_de_modulos():
    assert MODULOS.index("conversacion") == MODULOS.index("registro") + 1
    assert len(MODULOS) == len(set(MODULOS))


def test_conversacion_declara_su_issue_y_su_router():
    from app.modulos.conversacion import contrato, rutas

    assert contrato.ISSUES == (23,)
    assert rutas.router.tags == ["conversacion"]
