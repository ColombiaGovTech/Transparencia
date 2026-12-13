"""Lo que una entidad puede saber de las otras, reducido a un agregado. SIMULADO: lo reemplazan los issues #16 y #17.

El puntaje (ADR 0007) suma la evidencia de otras entidades y el cruce (ADR 0006) clasifica
un duplicado, pero ninguna entidad puede leer las filas de otra (regla 5). Estas funciones
son la vía por donde pasa ese cruce: leen las demás organizaciones aquí dentro y devuelven
solo un número (el factor combinado), un conjunto de tipos de apoyo o, para el registro
ciudadano, el identificador de un registro que podría ser el de una persona que la entidad
ya conoce; nunca una fila, un archivo, una fecha ni el nombre de la entidad.

En PostgreSQL cada una será una función SECURITY DEFINER que lee con permisos propios y
devuelve lo mismo (issues #16 y #17). Hasta entonces la simulación solo existe en el
backend JSON: con PostgreSQL devuelven "sin evidencia ajena" (0 y conjunto vacío), que
es lo seguro, y la prueba `tests/test_cruce.py` fija el comportamiento que la real debe
conservar.
"""

from __future__ import annotations

import base64
import unicodedata
from collections.abc import Iterable, Mapping
from datetime import date

from . import simulacion
from .datos import esquema
from .datos.protocolo import Fila, Sesion

Persona = tuple[bytes | str, int]  # (seudónimo del documento, versión de la llave)


def _b64(valor: bytes | str) -> str:
    return valor if isinstance(valor, str) else base64.b64encode(valor).decode("ascii")


def _tipo(texto: str) -> str:
    sin_tildes = "".join(c for c in unicodedata.normalize("NFKD", texto or "") if not unicodedata.combining(c))
    return sin_tildes.lower().strip()


def _leer(s: Sesion, tabla: str, **filtros: str) -> list[Fila]:
    return s.repo(esquema.PROPIETARIO[tabla]).listar(tabla, filtros=filtros)


def _ajenas(sesion: Sesion) -> Iterable[tuple[str, Sesion]]:
    propia = None if sesion.claims.organizacion_id is None else str(sesion.claims.organizacion_id)
    for org, otra in simulacion.sesiones_por_organizacion(sesion):
        if org != propia:
            yield org, otra


def _evidencias(otra: Sesion, personas: set[tuple[str, int]], pesos: Mapping[str, float], tope: float) -> list[dict]:
    """Ayudas y entregas de una organización para esas personas, con su tipo, fecha y factor."""
    hechos: list[dict] = []
    for r in _leer(otra, "registro_ayuda"):
        if r["seudonimo_documento"] is not None and (r["seudonimo_documento"], r["version_llave"]) in personas:
            hechos.append({
                "tipo": _tipo(r["tipo_apoyo"]), "fecha": r["fecha"], "factor": min(r["certeza"] or 0.0, tope),
                "entregado": r["estado_entrega"] in (None, "entregado"),
            })
    jornadas = {j["id"]: j for j in _leer(otra, "jornada")}
    programas = {p["id"]: p for p in _leer(otra, "programa")}
    for b in _leer(otra, "beneficiario"):
        if (b["seudonimo_documento"], b["version_llave"]) not in personas:
            continue
        for e in _leer(otra, "entrega", beneficiario_id=b["id"]):
            peso = pesos.get(e["estado"])
            jornada = jornadas.get(e["jornada_id"])
            programa = programas.get(jornada["programa_id"]) if jornada else None
            if peso is not None and jornada is not None and programa is not None:
                hechos.append({"tipo": _tipo(programa["tipo_apoyo"]), "fecha": jornada["fecha"], "factor": peso, "entregado": True})
    return hechos


def factor_de_otras_entidades(
    sesion: Sesion,
    *,
    persona: Persona,
    tipo_apoyo: str,
    periodo: tuple[date, date],
    pesos: Mapping[str, float],
    certeza_maxima: float,
) -> float:
    """Factor combinado (de 0 a 1) de la evidencia de las demás entidades para esa persona y ese apoyo.

    Cuenta lo que cae dentro del periodo, con la regla del ADR 0007: una misma ayuda de una
    entidad y fecha cuenta una vez, con su mayor factor; las demás combinan como causas
    independientes, 1 - producto de (1 - factor). `pesos` da el factor de cada estado de
    entrega ("confirmada", "reportada"). No devuelve nada más que el número.
    """
    buscada = {(_b64(persona[0]), persona[1])}
    deseado = _tipo(tipo_apoyo)
    inicio, fin = periodo
    por_ayuda: dict[tuple[str, str], float] = {}
    for org, otra in _ajenas(sesion):
        for h in _evidencias(otra, buscada, pesos, certeza_maxima):
            if h["tipo"] != deseado or not h["entregado"] or h["fecha"] is None:
                continue
            if not inicio <= date.fromisoformat(h["fecha"]) <= fin:
                continue
            clave = (org, h["fecha"])
            por_ayuda[clave] = max(por_ayuda.get(clave, 0.0), h["factor"])
    resto = 1.0
    for f in por_ayuda.values():
        resto *= 1.0 - f
    return round(1.0 - resto, 6)


def tipos_de_apoyo_en_otras_entidades(sesion: Sesion, personas: Iterable[Persona], pesos: Mapping[str, float]) -> set[str]:
    """Tipos de apoyo (en minúsculas y sin tildes) que otras entidades tienen para esa persona.

    Para el cruce del ADR 0006: de aquí sale solo "posible duplicado" o "posible complemento".
    Cuentan los registros de ayuda y las entregas en los estados de `pesos`, sin importar la fecha.
    """
    buscadas = {(_b64(s), v) for s, v in personas}
    tipos: set[str] = set()
    for _, otra in _ajenas(sesion):
        tipos |= {h["tipo"] for h in _evidencias(otra, buscadas, pesos, 1.0)}
    return tipos


def registros_ciudadanos_que_coinciden(sesion: Sesion, personas: Iterable[Persona]) -> dict[tuple[str, int], str]:
    """Para cada persona dada, el identificador del registro ciudadano vigente que la tiene.

    Lo que un comerciante registra por su cuenta no lo ve ninguna entidad (ADR 0006): la
    conciliación solo le avisa a la entidad que ya conoce a esa persona que existe un registro
    que podría ser el mismo. Esta función contesta eso y nada más: persona -> id del registro,
    sin nombre, teléfono, documento ni negocio. Con el identificador la entidad puede tomar el
    registro (`identidad.tomar_registro`). Una persona que ninguna entidad conoce no se pregunta,
    así que nadie puede recorrer el registro ciudadano adivinando documentos.
    """
    buscadas = {(_b64(s), v) for s, v in personas}
    ciudadana = sesion.organizacion_ciudadana()
    encontrados: dict[tuple[str, int], str] = {}
    if ciudadana is None or not buscadas:
        return encontrados
    for org, otra in _ajenas(sesion):
        if org != ciudadana:
            continue
        for b in _leer(otra, "beneficiario"):
            persona = (b["seudonimo_documento"], b["version_llave"])
            if persona in buscadas:
                encontrados.setdefault(persona, b["id"])
    return encontrados
