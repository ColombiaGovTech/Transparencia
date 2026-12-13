"""Contrato público del módulo puntaje (issue 17).

El cálculo es real: `motor.py` aplica la fórmula del ADR 0007 sobre las evidencias que `calculo.py` reúne por
los contratos de entregas, ingesta, conciliación e identidad,

    f = peso x certeza        P = 1 - (1 - f1) x (1 - f2) x ... x (1 - fn)

siempre desde todas las evidencias vigentes y no de forma incremental, así que repetir, reordenar o anular
un evento no cambia el resultado. Leer un puntaje no escribe nada; recalcular agrega una fila al historial y
no sobrescribe ninguna. Solo lo ven las entidades autorizadas (regla 5 y flujo del puntaje): cada función
lanza `Prohibido` a un entregador o a un comerciante. Los tipos de apoyo se comparan por el catálogo único
(`nucleo/catalogos.py`), y `puntaje_de` solo acepta el de algún programa de la entidad (CA-18).

Siguen simuladas dos piezas que este módulo no puede escribir: la tabla del historial (hoy en memoria del
proceso, ver `historial.py`) y la evidencia de otras entidades (`nucleo/cruce.py`, que en PostgreSQL será una
función con permisos propios). Por eso las funciones llevan `# SIMULADO` hasta que existan; el comportamiento
y la firma no cambian cuando se reemplacen (ver docs/desarrollo/contratos.md).
"""

from __future__ import annotations

from uuid import UUID

from ...nucleo import simulacion
from ...nucleo.datos.protocolo import Fila, NoEncontrado, Sesion
from ..entregas import contrato as entregas
from ..identidad import contrato as identidad
from . import calculo, historial, motor

ISSUE = 17

# Columnas de la fila que devuelven `puntaje_de` y `recalcular` (el guion de demo las lee por nombre).
COLUMNAS = (
    "beneficiario_id", "programa_id", "tipo_apoyo", "periodo_inicio", "periodo_fin",
    "probabilidad", "porcentaje", "motivos", "aviso", "parametros",
)

# Valores iniciales del ADR 0007. Los vigentes pueden cambiar (`parametros.configurar`) y cada fila guarda
# la versión que usó; estas constantes son el punto de partida.
PESO_ENTREGA_CONFIRMADA = motor.PESO_ENTREGA_CONFIRMADA
PESO_ENTREGA_REPORTADA = motor.PESO_ENTREGA_REPORTADA
CERTEZA_MAXIMA_DE_FUENTE = motor.CERTEZA_MAXIMA_DE_FUENTE
VERSION_DE_PARAMETROS = motor.PARAMETROS_INICIALES.version
AVISO = calculo.AVISO

_SIN_BENEFICIARIO = "El beneficiario no existe o la sesión no puede verlo."
_SIN_PROGRAMA = "El programa no existe o la sesión no puede verlo."


# SIMULADO: lo reemplaza el issue #17
def recalcular(sesion: Sesion, beneficiario_id: UUID) -> list[Fila]:
    """Recalcula desde todas las evidencias vigentes y agrega una fila al historial por cada puntaje.

    Devuelve un puntaje por cada programa de la organización, con el tipo de apoyo y el periodo
    de ese programa. Repetirlo no cambia el valor, y la fila anterior se conserva. Escribe, así que
    lo hace quien opera la entidad; el rol `consulta` solo lee.
    """
    simulacion.exigir_operador(sesion, "El recálculo del puntaje")
    return calculo.recalcular_y_guardar(sesion, beneficiario_id, historial.CAUSA_RECALCULO_MANUAL)


# SIMULADO: lo reemplaza el issue #17
def puntaje_de(sesion: Sesion, beneficiario_id: UUID, tipo_apoyo: str, programa_id: UUID) -> Fila | None:
    """Puntaje vigente con sus motivos, calculado ahora desde todas las evidencias. Solo lo ven las entidades autorizadas.

    El periodo es el del programa; el tipo de apoyo, el pedido, que debe ser el de algún programa
    de la entidad (CA-18): uno libre dejaría sondear qué recibió una persona en otra entidad y es
    `ValorInvalido`. None si el beneficiario o el programa no existen para esta sesión. Sin
    evidencia vale 0, no es un error. No escribe.
    """
    simulacion.exigir_entidad(sesion, "El puntaje")
    calculo.exigir_tipo_ofrecido(sesion, tipo_apoyo)
    beneficiario = identidad.obtener_beneficiario(sesion, beneficiario_id)
    programa = entregas.obtener_programa(sesion, programa_id)
    if beneficiario is None or programa is None:
        return None
    return calculo.calcular(calculo.Contexto(sesion), beneficiario, programa, tipo_apoyo)


# SIMULADO: lo reemplaza el issue #17
def puntajes_ordenados(sesion: Sesion, programa_id: UUID, beneficiario_ids: list[UUID]) -> list[Fila]:
    """Un puntaje por cada identificador recibido, de menor a mayor probabilidad.

    Cada fila trae las columnas de `COLUMNAS`. Quien no se ve desde esta sesión vale 0 y lleva
    `motivos` vacíos: ordena, nunca excluye. Empata por identificador. Lo usa entregas para
    la lista de candidatos con su probabilidad al lado.
    """
    simulacion.exigir_entidad(sesion, "El puntaje")
    programa = entregas.obtener_programa(sesion, programa_id)
    if programa is None:
        raise NoEncontrado(_SIN_PROGRAMA)
    ctx = calculo.Contexto(sesion)
    filas: dict[UUID, Fila] = {}
    for b in dict.fromkeys(beneficiario_ids):
        beneficiario = identidad.obtener_beneficiario(sesion, b)
        filas[b] = (
            calculo.calcular(ctx, beneficiario, programa, programa["tipo_apoyo"])
            if beneficiario is not None
            else {
                "beneficiario_id": str(b), "programa_id": programa["id"], "tipo_apoyo": programa["tipo_apoyo"],
                "periodo_inicio": programa["periodo_inicio"], "periodo_fin": programa["periodo_fin"],
                "probabilidad": 0.0, "porcentaje": 0.0, "motivos": [], "aviso": calculo.AVISO,
                "parametros": ctx.parametros.a_dict(),
            }
        )
    return [filas[b] for b in sorted(beneficiario_ids, key=lambda b: (filas[b]["probabilidad"], str(b)))]


# SIMULADO: lo reemplaza el issue #17
def ordenar_por_puntaje(sesion: Sesion, programa_id: UUID, beneficiario_ids: list[UUID]) -> list[UUID]:
    """Ordena de menor a mayor probabilidad de recepción previa. Ordena, nunca excluye.

    Devuelve todos los identificadores recibidos. Quien no tiene evidencia, o no se ve
    desde esta sesión, vale 0 y va primero. Empata por identificador.
    """
    return [UUID(f["beneficiario_id"]) for f in puntajes_ordenados(sesion, programa_id, beneficiario_ids)]


# SIMULADO: lo reemplaza el issue #17
def historial_de(sesion: Sesion, beneficiario_id: UUID, tipo_apoyo: str, programa_id: UUID) -> list[Fila]:
    """Cálculos guardados de un puntaje, del más antiguo al más reciente.

    Cada fila trae las columnas de `COLUMNAS` más `id`, `organizacion_id`, `calculado_en` y `causa`.
    Una fila nueva no reemplaza a la anterior: las dos se conservan, y cada una muestra la versión
    de parámetros con la que se calculó. Solo ve los de su propia organización.
    """
    simulacion.exigir_entidad(sesion, "El historial del puntaje")
    if identidad.obtener_beneficiario(sesion, beneficiario_id) is None:
        raise NoEncontrado(_SIN_BENEFICIARIO)
    programa = entregas.obtener_programa(sesion, programa_id)
    if programa is None:
        raise NoEncontrado(_SIN_PROGRAMA)
    guardados = historial.calculos_de(
        str(sesion.claims.organizacion_id), str(beneficiario_id),
        tipo_apoyo=motor.normalizar_tipo(tipo_apoyo), periodo=(programa["periodo_inicio"], programa["periodo_fin"]),
    )
    return [c.a_fila() for c in guardados]


# SIMULADO: lo reemplaza el issue #17
def encolar_recalculo_de_programa(sesion: Sesion, programa_id: UUID) -> int:
    """Pide al proceso trabajador recalcular los puntajes ya guardados de un programa cuyo periodo cambió.

    No calcula en la petición (CL-5). Devuelve 1 si anotó el pedido y 0 si ya estaba anotado. Lo
    llama el módulo de jornadas cuando una entidad cambia el periodo de un programa.
    """
    simulacion.exigir_operador(sesion, "El recálculo del puntaje de un programa")
    if entregas.obtener_programa(sesion, programa_id) is None:
        raise NoEncontrado(_SIN_PROGRAMA)
    nuevo = historial.encolar(historial.Pendiente(
        str(sesion.claims.organizacion_id), historial.CLASE_PROGRAMA, str(programa_id), historial.CAUSA_CAMBIO_DE_PERIODO,
    ))
    return 1 if nuevo else 0
