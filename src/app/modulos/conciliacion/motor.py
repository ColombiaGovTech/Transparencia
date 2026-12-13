"""Motor de conciliación: candidatos, puntaje de coincidencia con motivos y bandas (ADR 0006).

Corre en el servidor, sin modelo de lenguaje y sin red: compara seudónimos e índices ciegos,
textos normalizados y señales de apoyo. No guarda ni vincula nada; ninguna banda vincula por sí
sola y toda vinculación la confirma una persona (regla 1). Valores iniciales sin calibrar: se
calibran con pares verificados por personas antes de un piloto con datos reales. El mismo teléfono con
el mismo nombre de local suma una evidencia propia, "mismo teléfono y mismo local" (#109).
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from itertools import combinations

from .similitud import normalizar_direccion, normalizar_texto, similitud_token_sort

# --- CONSTANTS ------------------------------------------------------------

VERSION_DE_PARAMETROS = "2026-12-13.1"
BANDA_MUY_ALTA = "muy alta"
BANDA_MEDIA = "media"
BANDA_BAJA = "baja"
ACCION_PROPONER_VINCULACION = "proponer_vinculacion"
ACCION_REVISION_HUMANA = "revision_humana"
ACCION_MANTENER_SEPARADOS = "mantener_separados"
CLASE_POSIBLE_DUPLICADO = "posible duplicado"
CLASE_POSIBLE_COMPLEMENTO = "posible complemento"

CAMPO_DOCUMENTO = "documento"
CAMPO_TELEFONO = "telefono"
CAMPO_NEGOCIO = "nombre_negocio"
CAMPO_REPRESENTANTE = "representante"
CAMPO_DIRECCION = "direccion"
CAMPO_UBICACION = "ubicacion"
CAMPO_IDENTIFICADOR = "identificador_fuente"
CAMPO_TELEFONO_Y_LOCAL = "telefono_y_local"
CAMPOS_DE_NOMBRE = (CAMPO_NEGOCIO, CAMPO_REPRESENTANTE)
TEXTO_TELEFONO_Y_LOCAL = "mismo teléfono y mismo local"

RADIO_TIERRA_M = 6_371_008.8
MENSAJE_UMBRALES_INVALIDOS = "Los umbrales deben cumplir 0 < media < muy alta <= 1."
MENSAJE_PESO_INVALIDO = "Cada peso debe estar entre 0 y 1."
MENSAJE_ORDEN_DE_PESOS = (
    "El documento debe pesar más que el teléfono y que la combinación de teléfono y local, "
    "y el teléfono más que cada señal de apoyo."
)
# Filler values that mean "no data"; they never count as evidence (CL-1, rule 7).
VALORES_DE_RELLENO = frozenset({"", "na", "n a", "no aplica", "no", "sin dato", "sin datos", "sd", "s d", "ninguno",
                                "ninguna", "null", "none", "x", "xx", "xxx", "0", "numero", "no tiene", "nn"})


# --- MODELS ---------------------------------------------------------------

# What the engine compares for one record; no document, phone or coordinates are shown from it.
@dataclass(frozen=True)
class RegistroComparable:
    id: str
    organizacion_id: str
    ciudad: str
    seudonimo_documento: bytes | None = None
    indice_telefono: bytes | None = None
    nombre_negocio: str | None = None
    representante: str | None = None
    direccion: str | None = None
    ubicacion: tuple[float, float] | None = None  # (latitude, longitude), never shown, only its distance
    identificador_fuente: str | None = None
    tipo_apoyo: str | None = None
    anulado: bool = False


# System weights (0..1) for each kind of evidence, with the version saved next to every score.
# The exact document weighs 1: it is the only evidence that settles identity by itself, and the puntaje module
# takes this score as certainty (ADR 0007), so an exact pending match keeps counting as it did in the simulation.
@dataclass(frozen=True)
class Pesos:
    documento: float = 1.0
    telefono: float = 0.50
    nombre_negocio: float = 0.55
    representante: float = 0.45
    direccion: float = 0.30
    ubicacion: float = 0.25
    identificador_fuente: float = 0.25
    # Same phone and same business name together: a shared phone alone does not prove identity and a similar name
    # alone is common, but both on one pair is much rarer. It weighs less than the document (#109, ADR 0006).
    telefono_y_local: float = 0.60
    # Fuzzy similarity below this floor adds nothing: unrelated names always share some letters.
    piso_de_similitud: float = 0.50
    # A name at or above this similarity counts as "name evidence" for the band rule.
    similitud_de_nombre_evidente: float = 0.80
    # A business name at or above this similarity counts as "the same local" for the phone-and-local evidence.
    similitud_de_mismo_local: float = 0.90
    # Distance in meters at which the location signal reaches zero.
    radio_cercania_m: float = 100.0
    version: str = VERSION_DE_PARAMETROS

    # Rejects weights outside 0..1, so a typo cannot make one signal decide alone.
    def __post_init__(self) -> None:
        for valor in (self.documento, self.telefono, self.nombre_negocio, self.representante, self.direccion,
                      self.ubicacion, self.identificador_fuente, self.telefono_y_local, self.piso_de_similitud,
                      self.similitud_de_nombre_evidente, self.similitud_de_mismo_local):
            if not 0.0 <= valor <= 1.0:
                raise ValueError(MENSAJE_PESO_INVALIDO)
        if not self.radio_cercania_m > 0:
            raise ValueError(MENSAJE_PESO_INVALIDO)
        # 1. ADR 0006: a shared phone does not prove identity, and support signals weigh less than the phone.
        if not self.documento > max(self.telefono, self.telefono_y_local):
            raise ValueError(MENSAJE_ORDEN_DE_PESOS)
        if not self.telefono > max(self.ubicacion, self.identificador_fuente):
            raise ValueError(MENSAJE_ORDEN_DE_PESOS)


# Per-organization thresholds between bands, shown on the review screen.
@dataclass(frozen=True)
class Umbrales:
    muy_alta: float = 0.85
    media: float = 0.60

    # Keeps the bands ordered and inside 0..1.
    def __post_init__(self) -> None:
        if not 0.0 < self.media < self.muy_alta <= 1.0:
            raise ValueError(MENSAJE_UMBRALES_INVALIDOS)


# One compared field: its similarity (0..1), what it added, the distance when it is the location, and its written reason.
@dataclass(frozen=True)
class Motivo:
    campo: str
    similitud: float
    aporte: float
    distancia_m: float | None = None
    texto: str | None = None  # the written reason, only for evidence that combines two fields


# Match between two records with its score, band and reasons; a proposal, never a link.
@dataclass(frozen=True)
class Coincidencia:
    registro_a: str
    registro_b: str
    puntaje: float
    banda: str
    motivos: tuple[Motivo, ...]
    version_de_parametros: str
    accion: str = ACCION_MANTENER_SEPARADOS
    limitada_a_baja: bool = False


# --- HELPERS --------------------------------------------------------------

# Great-circle distance in meters; the JSON backend uses it, PostgreSQL uses ST_Distance (ADR 0006).
def distancia_haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * RADIO_TIERRA_M * math.asin(math.sqrt(h))


# Rescales a fuzzy similarity so the floor maps to 0 and identical maps to 1.
def _sobre_el_piso(similitud: float, piso: float) -> float:
    return 0.0 if similitud <= piso else (similitud - piso) / (1.0 - piso)


# A location is compared only with finite coordinates inside the valid range; anything else counts as missing.
def _ubicacion_valida(ubicacion: tuple[float, float] | None) -> bool:
    if ubicacion is None or len(ubicacion) != 2:
        return False
    latitud, longitud = ubicacion
    return math.isfinite(latitud) and math.isfinite(longitud) and -90 <= latitud <= 90 and -180 <= longitud <= 180


# Records from two different entities are never scored against each other; that cross only returns a class.
def _pueden_compararse(a: RegistroComparable, b: RegistroComparable) -> bool:
    if a.id == b.id:
        return False
    return not a.organizacion_id or not b.organizacion_id or a.organizacion_id == b.organizacion_id


# Fuzzy comparison of one text field; None when either side is missing (CL-1).
def _comparar_texto(campo: str, a: str | None, b: str | None, peso: float, pesos: Pesos) -> Motivo | None:
    normalizar = normalizar_direccion if campo == CAMPO_DIRECCION else normalizar_texto
    texto_a, texto_b = normalizar(a), normalizar(b)
    if texto_a in VALORES_DE_RELLENO or texto_b in VALORES_DE_RELLENO:
        return None
    similitud = similitud_token_sort(texto_a, texto_b)
    return Motivo(campo, round(similitud, 4), peso * _sobre_el_piso(similitud, pesos.piso_de_similitud))


# Exact comparison of a pseudonym or blind index; None when either side is missing.
def _comparar_exacto(campo: str, a: bytes | None, b: bytes | None, peso: float) -> Motivo | None:
    if not a or not b:
        return None
    igual = a == b
    return Motivo(campo, 1.0 if igual else 0.0, peso if igual else 0.0)


# Evidence of the combination: same phone and same business name, written as one reason of its own (#109).
def _telefono_y_local(motivos: list[Motivo | None], pesos: Pesos) -> Motivo | None:
    telefono = next((m for m in motivos if m is not None and m.campo == CAMPO_TELEFONO and m.aporte > 0), None)
    negocio = next((m for m in motivos if m is not None and m.campo == CAMPO_NEGOCIO), None)
    if telefono is None or negocio is None or negocio.similitud < pesos.similitud_de_mismo_local or pesos.telefono_y_local <= 0:
        return None
    return Motivo(CAMPO_TELEFONO_Y_LOCAL, negocio.similitud, pesos.telefono_y_local, texto=TEXTO_TELEFONO_Y_LOCAL)


# All reasons for a pair: exact evidence, fuzzy fields and support signals.
def _motivos(
    a: RegistroComparable, b: RegistroComparable, pesos: Pesos, distancia: Callable[[tuple[float, float], tuple[float, float]], float]
) -> list[Motivo]:
    motivos = [
        _comparar_exacto(CAMPO_DOCUMENTO, a.seudonimo_documento, b.seudonimo_documento, pesos.documento),
        _comparar_exacto(CAMPO_TELEFONO, a.indice_telefono, b.indice_telefono, pesos.telefono),
        _comparar_texto(CAMPO_NEGOCIO, a.nombre_negocio, b.nombre_negocio, pesos.nombre_negocio, pesos),
        _comparar_texto(CAMPO_REPRESENTANTE, a.representante, b.representante, pesos.representante, pesos),
        _comparar_texto(CAMPO_DIRECCION, a.direccion, b.direccion, pesos.direccion, pesos),
    ]
    # 1. Same phone and same local: one more reason, so the band follows from the score and the visible thresholds.
    motivos.append(_telefono_y_local(motivos, pesos))
    # 2. Location: only the distance in meters goes into the reasons, never the coordinates.
    if _ubicacion_valida(a.ubicacion) and _ubicacion_valida(b.ubicacion):
        assert a.ubicacion is not None and b.ubicacion is not None
        metros = distancia(a.ubicacion, b.ubicacion)
        cercania = max(0.0, 1.0 - metros / pesos.radio_cercania_m)
        motivos.append(Motivo(CAMPO_UBICACION, round(cercania, 4), pesos.ubicacion * cercania, round(metros, 1)))
    # 3. Source identifier: only between records of the same entity, since codes are not shared across entities.
    if a.identificador_fuente and b.identificador_fuente and a.organizacion_id == b.organizacion_id:
        igual = normalizar_texto(a.identificador_fuente) == normalizar_texto(b.identificador_fuente)
        motivos.append(Motivo(CAMPO_IDENTIFICADOR, 1.0 if igual else 0.0, pesos.identificador_fuente if igual else 0.0))
    return [motivo for motivo in motivos if motivo is not None]


# True when the pair has a document match, the same phone and local, or a clearly similar business or representative name.
def _tiene_evidencia_fuerte(motivos: Iterable[Motivo], pesos: Pesos) -> bool:
    for motivo in motivos:
        if motivo.campo in (CAMPO_DOCUMENTO, CAMPO_TELEFONO_Y_LOCAL) and motivo.aporte > 0:
            return True
        if motivo.campo in CAMPOS_DE_NOMBRE and motivo.similitud >= pesos.similitud_de_nombre_evidente:
            return True
    return False


# True when the phone matches; alone it lets a pair reach the middle band, never the very high one (CL-4).
def _coincide_telefono(motivos: Iterable[Motivo]) -> bool:
    return any(motivo.campo == CAMPO_TELEFONO and motivo.aporte > 0 for motivo in motivos)


# --- MAIN -----------------------------------------------------------------

# Pairs worth comparing: same city, or same document pseudonym in any city; voided records never pair (CL-6).
def pares_candidatos(registros: Iterable[RegistroComparable]) -> list[tuple[RegistroComparable, RegistroComparable]]:
    vigentes = [registro for registro in registros if not registro.anulado]
    # 1. Block by city and by pseudonym, so the work grows with group sizes, not with all pairs of the file.
    grupos: dict[tuple[str, object], list[int]] = {}
    for posicion, registro in enumerate(vigentes):
        ciudad = normalizar_texto(registro.ciudad)
        if ciudad:
            grupos.setdefault(("ciudad", ciudad), []).append(posicion)
        if registro.seudonimo_documento:
            grupos.setdefault(("documento", registro.seudonimo_documento), []).append(posicion)
    vistos: set[tuple[int, int]] = set()
    for posiciones in grupos.values():
        vistos.update(combinations(posiciones, 2))
    # 2. Same order as the input, and never two entities or a record with itself.
    return [(vigentes[i], vigentes[j]) for i, j in sorted(vistos) if _pueden_compararse(vigentes[i], vigentes[j])]


# True when two records are candidates for each other: same rule as `pares_candidatos`, checked for one pair only.
def son_candidatos(a: RegistroComparable, b: RegistroComparable) -> bool:
    if a.anulado or b.anulado or not _pueden_compararse(a, b):
        return False
    ciudad = normalizar_texto(a.ciudad)
    if ciudad and ciudad == normalizar_texto(b.ciudad):
        return True
    return bool(a.seudonimo_documento) and a.seudonimo_documento == b.seudonimo_documento


# Band for a score; without strong evidence it stays low, with only the phone it stops at the middle (CA-19, CL-4).
def banda_de(puntaje: float, umbrales: Umbrales, evidencia_principal: bool = True, solo_telefono: bool = False) -> str:
    if not evidencia_principal or puntaje < umbrales.media:
        return BANDA_BAJA
    if solo_telefono:
        return BANDA_MEDIA
    return BANDA_MUY_ALTA if puntaje >= umbrales.muy_alta else BANDA_MEDIA


# Scores one pair: noisy-OR of each evidence's contribution, so no single weak signal reaches 1.
def comparar(
    a: RegistroComparable,
    b: RegistroComparable,
    *,
    pesos: Pesos | None = None,
    umbrales: Umbrales | None = None,
    distancia: Callable[[tuple[float, float], tuple[float, float]], float] = distancia_haversine_m,
) -> Coincidencia:
    pesos = pesos or Pesos()
    umbrales = umbrales or Umbrales()
    motivos = _motivos(a, b, pesos, distancia)
    complemento = 1.0
    for motivo in motivos:
        complemento *= 1.0 - motivo.aporte
    # 1. The band is decided on the exact score; only the stored value is rounded.
    exacto = 1.0 - complemento
    fuerte = _tiene_evidencia_fuerte(motivos, pesos)
    telefono = _coincide_telefono(motivos)
    principal = fuerte or telefono
    banda = banda_de(exacto, umbrales, principal, solo_telefono=telefono and not fuerte)
    limitada = not principal and exacto >= umbrales.media
    return Coincidencia(a.id, b.id, round(exacto, 4), banda, tuple(motivos), pesos.version, limitada_a_baja=limitada)


# Action per match: very high proposes a link unless the record has two very high matches (CL-5).
def asignar_acciones(coincidencias: Iterable[Coincidencia]) -> list[Coincidencia]:
    lista = list(coincidencias)
    muy_altas = Counter(
        registro for c in lista if c.banda == BANDA_MUY_ALTA for registro in (c.registro_a, c.registro_b)
    )
    resultado = []
    for c in lista:
        if c.banda == BANDA_MUY_ALTA:
            ambigua = muy_altas[c.registro_a] > 1 or muy_altas[c.registro_b] > 1
            accion = ACCION_REVISION_HUMANA if ambigua else ACCION_PROPONER_VINCULACION
        elif c.banda == BANDA_MEDIA:
            accion = ACCION_REVISION_HUMANA
        else:
            accion = ACCION_MANTENER_SEPARADOS
        resultado.append(replace(c, accion=accion))
    return resultado


# Runs the whole reconciliation of a set of records and returns every scored candidate pair with its action.
def conciliar(
    registros: Iterable[RegistroComparable],
    *,
    pesos: Pesos | None = None,
    umbrales: Umbrales | None = None,
    distancia: Callable[[tuple[float, float], tuple[float, float]], float] = distancia_haversine_m,
) -> list[Coincidencia]:
    pares = pares_candidatos(registros)
    return asignar_acciones(comparar(a, b, pesos=pesos, umbrales=umbrales, distancia=distancia) for a, b in pares)


# Cross-entity answer: only the class, never the entity, the support or the score (ADR 0006, CA-12).
def clase_de_cruce(tipo_apoyo_propio: str | None, tipo_apoyo_otro: str | None) -> str:
    mismo = bool(normalizar_texto(tipo_apoyo_propio)) and normalizar_texto(tipo_apoyo_propio) == normalizar_texto(tipo_apoyo_otro)
    return CLASE_POSIBLE_DUPLICADO if mismo else CLASE_POSIBLE_COMPLEMENTO

