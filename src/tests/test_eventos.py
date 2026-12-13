import uuid
from dataclasses import FrozenInstanceError

import pytest

from app.nucleo import eventos
from app.nucleo.eventos import (
    BeneficiarioRegistrado,
    CoincidenciaResuelta,
    EntregaCambioEstado,
    Evento,
    ImportacionGuardada,
)


@pytest.fixture(autouse=True)
def _limpio():
    eventos.limpiar_suscripciones()
    yield
    eventos.limpiar_suscripciones()


def _beneficiario() -> BeneficiarioRegistrado:
    return BeneficiarioRegistrado(beneficiario_id=uuid.uuid4(), organizacion_id=uuid.uuid4())


def test_entrega_a_los_suscritos_en_orden_con_la_sesion():
    visto = []
    eventos.suscribir(BeneficiarioRegistrado, lambda e, s: visto.append(("a", s)))
    eventos.suscribir(BeneficiarioRegistrado, lambda e, s: visto.append(("b", s)))
    assert eventos.publicar(_beneficiario(), "sesion") == 2
    assert visto == [("a", "sesion"), ("b", "sesion")]


def test_solo_recibe_los_eventos_de_su_tipo():
    visto = []
    eventos.suscribir(ImportacionGuardada, lambda e, s: visto.append(e))
    assert eventos.publicar(_beneficiario()) == 0
    assert visto == []


def test_suscribirse_a_la_base_recibe_todos():
    visto = []
    eventos.suscribir(Evento, lambda e, s: visto.append(type(e).__name__))
    eventos.publicar(_beneficiario())
    eventos.publicar(ImportacionGuardada(importacion_id=uuid.uuid4(), organizacion_id=uuid.uuid4()))
    eventos.publicar(CoincidenciaResuelta(coincidencia_id=uuid.uuid4(), organizacion_id=uuid.uuid4(), resolucion="confirmada"))
    eventos.publicar(EntregaCambioEstado(entrega_id=uuid.uuid4(), organizacion_id=uuid.uuid4(), estado_anterior=None, estado_nuevo="programada"))
    assert visto == ["BeneficiarioRegistrado", "ImportacionGuardada", "CoincidenciaResuelta", "EntregaCambioEstado"]


def test_suscribir_dos_veces_el_mismo_par_no_duplica():
    veces = []

    def manejador(e, s):
        veces.append(1)

    eventos.suscribir(BeneficiarioRegistrado, manejador)
    eventos.suscribir(BeneficiarioRegistrado, manejador)
    eventos.publicar(_beneficiario())
    assert len(veces) == 1


def test_cancelar_la_suscripcion():
    veces = []
    cancelar = eventos.suscribir(BeneficiarioRegistrado, lambda e, s: veces.append(1))
    cancelar()
    eventos.publicar(_beneficiario())
    assert veces == []


def test_si_un_manejador_falla_la_excepcion_llega_a_quien_publica():
    llamados = []

    def malo(e, s):
        raise RuntimeError("falla")

    eventos.suscribir(BeneficiarioRegistrado, malo)
    eventos.suscribir(BeneficiarioRegistrado, lambda e, s: llamados.append(1))
    with pytest.raises(RuntimeError):
        eventos.publicar(_beneficiario())
    assert llamados == []


def test_los_eventos_son_inmutables_y_llevan_fecha():
    e = _beneficiario()
    assert e.ocurrido_en.tzinfo is not None
    with pytest.raises(FrozenInstanceError):
        e.beneficiario_id = uuid.uuid4()
