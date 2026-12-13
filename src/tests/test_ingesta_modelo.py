"""Pruebas de la asistencia del modelo al mapeo, con un doble de prueba (issue [15] #15).

Datos ficticios. Ninguna prueba llama a un proveedor real: la llamada real llega con el #11.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pytest

from app.modulos.ingesta.analisis import (
    ESTADO_LISTO,
    ESTADO_PAUSADA_POR_COSTO,
    analizar_archivo,
)
from app.modulos.ingesta.modelo import (
    CERTEZA_SUGERENCIA_DEL_MODELO,
    ESTADO_ASISTIDO,
    ESTADO_PARCIAL,
    ESTADO_PAUSADO_POR_COSTO,
    ESTADO_SOLO_REGLAS,
    MENSAJE_PARCIAL,
    ORIGEN_MODELO,
    ControlDeCosto,
    RespuestaDelModelo,
    aviso_de_proveedor,
    proponer_mapeo_asistido,
)

from .ayuda_ingesta import construir_csv

# --- CONSTANTS ------------------------------------------------------------

CERTEZA = 0.8
# Column 4 has a header no rule knows, so only the model can suggest a field for it.
ENCABEZADOS = ["Documento", "Nombre completo", "Celular", "Ciudad", "Rubro"]
FILAS = [
    ["1234567890", "Ana Lucía Pérez Gómez (ficticia)", "3105550101", "Cali", "alimentos"],
    ["9876543210", "Luis Fernando Rojas (ficticio)", "3205550102", "Pereira", "herramientas"],
]
VALORES_PERSONALES = [celda for fila in FILAS for celda in fila[:3]]
COLUMNA_DESCONOCIDA = 4
COLUMNA_CIUDAD = 3


# --- HELPERS --------------------------------------------------------------

# Test double for the language model: records every request and answers what it is told.
@dataclass
class DobleDeModelo:
    respuesta: RespuestaDelModelo | None = None
    error: Exception | None = None
    estimado: float = 0.01
    proveedor: str = "Proveedor de prueba"
    pais: str = "País de prueba"
    solicitudes: list[str] = field(default_factory=list)

    # Fixed cost estimate, so budget tests are exact.
    def costo_estimado(self, solicitud: str) -> float:
        return self.estimado

    # Records the request and returns the configured answer or raises the configured error.
    def proponer_mapeo(self, solicitud: str) -> RespuestaDelModelo:
        self.solicitudes.append(solicitud)
        if self.error is not None:
            raise self.error
        assert self.respuesta is not None
        return self.respuesta


# Builds the fictitious CSV used across these tests.
def _archivo() -> bytes:
    return construir_csv([ENCABEZADOS, *FILAS])


# --- PROVIDER NOTICE (CA-18) ---------------------------------------------

# The upload screen names provider and country only when the AI capability is on.
def test_el_aviso_nombra_proveedor_y_pais_solo_con_la_capacidad_encendida() -> None:
    assert aviso_de_proveedor(None) is None
    aviso = aviso_de_proveedor(DobleDeModelo())
    assert aviso is not None and "Proveedor de prueba" in aviso and "País de prueba" in aviso


# --- WITHOUT A MODEL (CA-11) ---------------------------------------------

# With no key there is no model: rules propose, the person completes, the import goes through.
def test_sin_modelo_el_recorrido_completo_funciona_con_reglas() -> None:
    resultado = analizar_archivo(
        "a.csv", _archivo(), certeza_fuente=CERTEZA, ediciones_de_mapeo={COLUMNA_DESCONOCIDA: "tipo_apoyo"}
    )
    assert resultado.estado == ESTADO_LISTO
    assert resultado.origen_del_mapeo == ESTADO_SOLO_REGLAS and resultado.aviso is None
    assert resultado.informe is not None and len(resultado.informe.guardables) == len(FILAS)


# --- SAFE REQUEST (CA-10) -------------------------------------------------

# The only text the model receives carries headers, catalogs and shapes, never the test values.
def test_el_modelo_no_recibe_documentos_nombres_ni_telefonos() -> None:
    doble = DobleDeModelo(respuesta=RespuestaDelModelo({}, 0.01))
    analizar_archivo("a.csv", _archivo(), certeza_fuente=CERTEZA, modelo=doble, control_de_costo=ControlDeCosto(1.0))
    assert len(doble.solicitudes) == 1
    for valor in VALORES_PERSONALES:
        assert valor not in doble.solicitudes[0]
    assert "Documento" in doble.solicitudes[0] and "9999999999" in doble.solicitudes[0]


# --- MERGE WITH RULES -----------------------------------------------------

# The model fills a column the rules left unmapped, marked as a model suggestion.
def test_el_modelo_llena_solo_lo_que_las_reglas_dejaron_sin_mapear() -> None:
    doble = DobleDeModelo(respuesta=RespuestaDelModelo({COLUMNA_DESCONOCIDA: "tipo_apoyo", COLUMNA_CIUDAD: "direccion"}, 0.01))
    mapeo = proponer_mapeo_asistido(ENCABEZADOS, FILAS, doble, ControlDeCosto(1.0))
    asignaciones = {asignacion.columna: asignacion for asignacion in mapeo.propuesta.asignaciones}
    assert mapeo.estado == ESTADO_ASISTIDO
    assert asignaciones[COLUMNA_DESCONOCIDA].campo == "tipo_apoyo"
    assert asignaciones[COLUMNA_DESCONOCIDA].origen == ORIGEN_MODELO
    assert asignaciones[COLUMNA_DESCONOCIDA].certeza == CERTEZA_SUGERENCIA_DEL_MODELO
    # 1. A rule mapping is never overridden by the model.
    assert asignaciones[COLUMNA_CIUDAD].campo == "ciudad"


# Answers outside the schema (unknown field, column out of range, field already taken) are dropped.
def test_las_respuestas_fuera_del_esquema_se_descartan() -> None:
    respuesta = RespuestaDelModelo({COLUMNA_DESCONOCIDA: "ciudad", 99: "fecha", True: "fecha", 0: "inventado"}, 0.01)  # type: ignore[dict-item]
    mapeo = proponer_mapeo_asistido(ENCABEZADOS, FILAS, DobleDeModelo(respuesta=respuesta), ControlDeCosto(1.0))
    assert mapeo.propuesta.conflictos == {}
    assert mapeo.propuesta.campo_por_columna[COLUMNA_DESCONOCIDA] is None
    assert mapeo.propuesta.campo_por_columna[0] == "documento"


# --- PROVIDER FAILURE (CL-10) ---------------------------------------------

# A timeout or error degrades to rules, warns that the proposal is partial, and keeps going.
@pytest.mark.parametrize("error", [TimeoutError("tiempo agotado"), RuntimeError("caído")])
def test_si_el_modelo_falla_sigue_con_reglas_y_avisa_que_es_parcial(error: Exception) -> None:
    resultado = analizar_archivo(
        "a.csv", _archivo(), certeza_fuente=CERTEZA, modelo=DobleDeModelo(error=error), control_de_costo=ControlDeCosto(1.0)
    )
    assert resultado.estado == ESTADO_LISTO
    assert resultado.origen_del_mapeo == ESTADO_PARCIAL and resultado.aviso == MENSAJE_PARCIAL
    assert resultado.propuesta is not None and resultado.propuesta.campo_por_columna[COLUMNA_DESCONOCIDA] is None


# --- COST LIMIT (CA-14) ---------------------------------------------------

# Reaching the limit pauses before calling the model, with the reason, and keeps the rules proposal.
def test_el_tope_de_costo_pausa_antes_de_llamar_al_modelo() -> None:
    doble = DobleDeModelo(respuesta=RespuestaDelModelo({COLUMNA_DESCONOCIDA: "tipo_apoyo"}, 0.02), estimado=0.02)
    resultado = analizar_archivo(
        "a.csv", _archivo(), certeza_fuente=CERTEZA, modelo=doble, control_de_costo=ControlDeCosto(0.01)
    )
    assert resultado.estado == ESTADO_PAUSADA_POR_COSTO
    assert resultado.aviso is not None and "límite de costo" in resultado.aviso
    assert resultado.informe is None and resultado.propuesta is not None
    assert doble.solicitudes == []


# After the pause the entity can resume with a larger limit or continue with rules only.
def test_tras_la_pausa_se_retoma_con_mas_limite_o_solo_con_reglas() -> None:
    doble = DobleDeModelo(respuesta=RespuestaDelModelo({COLUMNA_DESCONOCIDA: "tipo_apoyo"}, 0.02), estimado=0.02)
    pausado = proponer_mapeo_asistido(ENCABEZADOS, FILAS, doble, ControlDeCosto(0.01))
    assert pausado.estado == ESTADO_PAUSADO_POR_COSTO and pausado.control is not None
    # 1. Larger limit: the model is called once and the spend is recorded.
    retomado = proponer_mapeo_asistido(ENCABEZADOS, FILAS, doble, pausado.control.con_limite(0.05))
    assert retomado.estado == ESTADO_ASISTIDO and retomado.control is not None
    assert retomado.control.gastado_usd == pytest.approx(0.02) and len(doble.solicitudes) == 1
    # 2. Rules only: no further call, no further spend.
    solo_reglas = proponer_mapeo_asistido(ENCABEZADOS, FILAS, doble, pausado.control.con_solo_reglas())
    assert solo_reglas.estado == ESTADO_SOLO_REGLAS and len(doble.solicitudes) == 1


# A missing or invalid cost report is charged at the estimate, so the limit cannot be bypassed.
@pytest.mark.parametrize("reportado", [float("nan"), -1.0, "gratis", None])
def test_un_costo_reportado_invalido_se_cobra_al_estimado(reportado: object) -> None:
    respuesta = RespuestaDelModelo({}, reportado)  # type: ignore[arg-type]
    mapeo = proponer_mapeo_asistido(ENCABEZADOS, FILAS, DobleDeModelo(respuesta=respuesta, estimado=0.03), ControlDeCosto(1.0))
    assert mapeo.control is not None and mapeo.control.gastado_usd == pytest.approx(0.03)


# A negative, NaN or boolean limit is rejected, and resuming needs a strictly larger limit.
def test_el_control_de_costo_rechaza_limites_invalidos() -> None:
    for limite in (-0.01, float("nan"), True):
        with pytest.raises(ValueError):
            ControlDeCosto(limite)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        ControlDeCosto(0.05).con_limite(0.05)
