"""Umbrales de banda por organización del #16: cambio con auditoría, validación, permisos y aislamiento (CA-7)."""

from __future__ import annotations

from uuid import UUID

import pytest

from app.modulos.auditoria import contrato as auditoria
from app.modulos.conciliacion import contrato as conciliacion
from app.nucleo import datos
from app.nucleo.claims import Claims
from app.nucleo.datos.protocolo import Prohibido, ValorInvalido

from .test_conciliacion_contrato import _escenario_rosalba, _por_fecha

pytestmark = pytest.mark.usefixtures("llaves_de_ejemplo")

# --- CONSTANTS ------------------------------------------------------------

INICIALES = {"muy_alta": 0.85, "media": 0.60}
FECHAS = ("2026-11-01", "2026-11-02", "2026-11-03", "2026-11-04", "2026-11-07")


# --- HELPERS --------------------------------------------------------------

# Bands of the five records of the base scenario, in the order of FECHAS.
def _bandas(s, importacion: UUID) -> list[str]:
    por_fecha = _por_fecha(s, importacion)
    return [por_fecha[f]["banda"] for f in FECHAS]


# Threshold changes in the audit trail, read as the organization's administrator.
def _hechos_de_umbral(personas) -> list[dict]:
    with datos.sesion(personas["admin_a"]) as s:
        return [h for h in auditoria.consultar(s) if h["accion"] == "umbral.cambiar"]


# --- MAIN -----------------------------------------------------------------

# Without changes the thresholds are the initial ones of ADR 0006, with the parameters version.
def test_los_umbrales_iniciales_son_visibles(personas):
    with datos.sesion(personas["entidad_a"]) as s:
        vigentes = conciliacion.umbrales_vigentes(s)
    assert {k: vigentes[k] for k in INICIALES} == INICIALES and vigentes["version_de_parametros"]


# CA-7: changing a threshold moves the same pairs to the new bands and leaves who and when in the audit.
def test_cambiar_un_umbral_mueve_las_bandas_y_deja_quien_y_cuando(personas):
    importacion, _ = _escenario_rosalba(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        assert _bandas(s, importacion) == ["muy alta", "muy alta", "muy alta", "baja", "media"]
        nuevos = conciliacion.cambiar_umbrales(s, muy_alta=0.80, media=0.45)
        assert (nuevos["muy_alta"], nuevos["media"]) == (0.80, 0.45)
        assert _bandas(s, importacion) == ["muy alta", "muy alta", "muy alta", "media", "media"]
        assert {c["umbrales"]["muy_alta"] for c in conciliacion.buscar_coincidencias(s, importacion)} == {0.80}
    with datos.sesion(personas["entidad_a"]) as s:  # otra transacción: el cambio persiste
        assert conciliacion.umbrales_vigentes(s)["muy_alta"] == 0.80
    hechos = _hechos_de_umbral(personas)
    assert len(hechos) == 1 and hechos[0]["usuario_id"] == str(personas["entidad_a"].usuario_id) and hechos[0]["ocurrido_en"]
    assert hechos[0]["detalle"] == {"antes": INICIALES, "despues": {"muy_alta": 0.80, "media": 0.45}}
    assert hechos[0]["entidad_id"] == str(personas["entidad_a"].organizacion_id)


# CA-7: going back restores the bands, and a change that changes nothing leaves no audit row.
def test_un_cambio_repetido_no_deja_registro_y_volver_atras_si(personas):
    importacion, _ = _escenario_rosalba(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        conciliacion.cambiar_umbrales(s, muy_alta=0.85, media=0.60)
        assert len(_hechos_de_umbral(personas)) == 0
        conciliacion.cambiar_umbrales(s, muy_alta=0.95, media=0.70)
        # The same phone, local and address (score 0.937) fall to the middle band under a stricter very high threshold.
        assert _bandas(s, importacion) == ["muy alta", "media", "media", "baja", "media"]
        assert conciliacion.cambiar_umbrales(s, muy_alta=0.95, media=0.70)["media"] == 0.70
        conciliacion.cambiar_umbrales(s, muy_alta=0.85, media=0.60)
    assert len(_hechos_de_umbral(personas)) == 2


# Thresholds belong to each organization: one organization's change does not move another's bands.
def test_los_umbrales_son_de_cada_organizacion(personas):
    with datos.sesion(personas["entidad_a"]) as s:
        conciliacion.cambiar_umbrales(s, muy_alta=0.99, media=0.90)
    with datos.sesion(personas["entidad_b"]) as s:
        vigentes = conciliacion.umbrales_vigentes(s)
        assert {k: vigentes[k] for k in INICIALES} == INICIALES
    with datos.sesion(personas["admin_a"]) as s:  # el administrador de la misma organización sí los ve cambiados
        assert conciliacion.umbrales_vigentes(s)["muy_alta"] == 0.99


# An invalid threshold is rejected and the current ones stay as they were.
@pytest.mark.parametrize("muy_alta,media", [
    (0.60, 0.60), (0.50, 0.60), (1.01, 0.60), (0.85, 0.0), (0.85, -0.1), (0.85, "0.6"), (True, 0.5), (float("nan"), 0.5),
    (float("inf"), 0.5), (None, 0.5),
])
def test_un_umbral_invalido_se_rechaza(personas, muy_alta, media):
    with datos.sesion(personas["entidad_a"]) as s:
        with pytest.raises(ValorInvalido):
            conciliacion.cambiar_umbrales(s, muy_alta=muy_alta, media=media)
        vigentes = conciliacion.umbrales_vigentes(s)
    assert {k: vigentes[k] for k in INICIALES} == INICIALES
    assert _hechos_de_umbral(personas) == []


# Only an identified operator of an entity changes thresholds; nothing changes or is audited otherwise.
def test_solo_quien_opera_la_entidad_cambia_los_umbrales(personas):
    consulta = Claims(personas["entidad_a"].usuario_id, personas["entidad_a"].organizacion_id, "consulta")
    sin_usuario = Claims(None, personas["entidad_a"].organizacion_id, "entidad")
    for quien in (personas["entregador_a"], personas["comerciante_a"], consulta, sin_usuario):
        with datos.sesion(quien) as s, pytest.raises(Prohibido):
            conciliacion.cambiar_umbrales(s, muy_alta=0.9, media=0.5)
    with datos.sesion(personas["entidad_a"]) as s:
        assert conciliacion.umbrales_vigentes(s)["muy_alta"] == 0.85
    assert _hechos_de_umbral(personas) == []
    with datos.sesion(consulta) as s:  # la consulta sí los lee
        assert conciliacion.umbrales_vigentes(s)["media"] == 0.60


# The administrator operates too: the change is audited under their id.
def test_el_administrador_cambia_los_umbrales_de_su_organizacion(personas):
    with datos.sesion(personas["admin_a"]) as s:
        conciliacion.cambiar_umbrales(s, muy_alta=0.90, media=0.65)
    hechos = _hechos_de_umbral(personas)
    assert [h["usuario_id"] for h in hechos] == [str(personas["admin_a"].usuario_id)]


# CL-4 with low thresholds: a shared phone alone passes the very high threshold by score but stays in the middle band.
def test_con_umbrales_bajos_el_telefono_solo_no_llega_a_muy_alta(personas):
    importacion, _ = _escenario_rosalba(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        conciliacion.cambiar_umbrales(s, muy_alta=0.50, media=0.40)
        por_fecha = _por_fecha(s, importacion)
    solo_telefono = por_fecha["2026-11-04"]
    assert solo_telefono["puntaje"] >= solo_telefono["umbrales"]["muy_alta"]
    assert (solo_telefono["banda"], solo_telefono["accion"], solo_telefono["estado"]) == ("media", "revision_humana", "pendiente")
    assert por_fecha["2026-11-01"]["banda"] == "muy alta"
