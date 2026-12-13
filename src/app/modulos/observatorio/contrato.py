"""Contrato público del módulo observatorio (issues 14 y 20).

Las zonas son celdas hexagonales con identificador estable; la geometría no lleva
cifras. Leerlas ya está implementado porque la tabla es del núcleo.

El corte público lo simula `_calculo.py`: cifras por zona con el mínimo de 5 personas
distintas del ADR 0008, supresión secundaria y la prueba de reidentificación por
diferencia antes de publicar. Recorre las organizaciones una por una con
`nucleo.simulacion` y lee cada módulo por su contrato; solo guarda en memoria el último
corte válido. El real lo calcula la base y lo guarda en una tabla propia.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from ...nucleo import simulacion
from ...nucleo.datos.protocolo import Fila, Sesion
from . import _calculo, geometria

ISSUES = (14, 20)
VERSION_DEL_CORTE = "simulado-1"
TIPOS_DE_ENTIDAD = {"alcaldia": "Alcaldía o secretaría municipal", "fundacion": "Fundación", "gobernacion": "Gobernación",
                    "nacional": "Entidad nacional", "ciudadania": "Registro ciudadano"}


def listar_zonas(sesion: Sesion) -> list[Fila]:
    """Zonas vigentes de la malla, para cualquier sesión autenticada."""
    return sesion.repo("observatorio").listar("zona")


def obtener_zona(sesion: Sesion, codigo: str) -> Fila | None:
    """Una zona por su código estable, o None si no existe o la sesión no puede verla."""
    return sesion.repo("observatorio").obtener("zona", codigo)


def _hechos(sesion: Sesion) -> dict[str, Any]:
    """Reduce los datos de cada organización a pares (zona, persona), sin nombre ni documento.

    La persona es el seudónimo del documento: dos filas de la misma persona en dos entidades
    cuentan una vez. El corte público no depende de quién lo pide: por eso las zonas salen de
    la primera organización y no de la sesión, que puede ser pública (sin claims).
    """
    from ..entregas import contrato as entregas  # imports perezosos: registro y entregas también leen zonas
    from ..identidad import contrato as identidad
    from ..registro import contrato as registro

    zonas: dict[str, str] = {}
    filas_de_zona: list[Fila] = []
    negocios: dict[str, tuple[str, str]] = {}  # por id: lo del registro ciudadano lo ven todas las entidades
    con_entrega_confirmada: set[str] = set()
    desgloses: list[tuple[str, str, str, str, str]] = []  # (ciudad, dimensión, categoría, persona, grupo)
    nombres_org: dict[str, str] = {}
    con_alguna_entrega: set[str] = set()    # programada, reportada o confirmada: "con apoyo" del embudo
    con_entrega_hecha: set[str] = set()     # reportada o confirmada: "entregados" del embudo
    entregas_hechas: list[tuple[str, str, str]] = []
    for _, s in simulacion.sesiones_por_organizacion(sesion):
        if not zonas:
            filas_de_zona = listar_zonas(s)
            zonas = {z["codigo"]: z["ciudad"] for z in filas_de_zona}
        persona = {b["id"]: f"{b['seudonimo_documento']}|{b['version_llave']}" for b in identidad.listar_beneficiarios(s)}
        for b_id, quien in persona.items():
            for n in registro.listar_negocios(s, UUID(b_id)):
                if n["zona_codigo"]:
                    negocios[n["id"]] = (n["zona_codigo"], quien)
        for e in entregas.listar_entregas(s):
            jornada = entregas.obtener_jornada(s, e["jornada_id"])
            grupo = _calculo.GRUPOS_DE_ENTREGA.get(e["estado"])
            if jornada is None or grupo is None or e["beneficiario_id"] not in persona:
                continue
            entregas_hechas.append((jornada["zona_codigo"], grupo, persona[e["beneficiario_id"]]))
            con_alguna_entrega.add(persona[e["beneficiario_id"]])
            ciudad = zonas.get(jornada["zona_codigo"])
            if ciudad and grupo in ("entregas_reportadas", "entregas_confirmadas"):
                quien = persona[e["beneficiario_id"]]
                programa = entregas.obtener_programa(s, jornada["programa_id"])
                org_id = str(jornada["organizacion_id"])
                if org_id not in nombres_org:
                    org = identidad.obtener_organizacion(s, org_id)
                    # Por tipo de entidad, no por nombre: el corte público no lleva textos de registros.
                    nombres_org[org_id] = TIPOS_DE_ENTIDAD.get(org["tipo"], "Otra entidad") if org else "sin dato"
                fecha = date.fromisoformat(str(jornada["fecha"])[:10])
                lunes = fecha - timedelta(days=fecha.weekday())
                desgloses += [
                    (ciudad, "que", programa["tipo_apoyo"] if programa else "sin dato", quien, grupo),
                    (ciudad, "quien_entrega", nombres_org[org_id], quien, grupo),
                    (ciudad, "cuando", f"Semana del {lunes.isoformat()}", quien, grupo),
                ]
            if grupo in ("entregas_reportadas", "entregas_confirmadas"):
                con_entrega_hecha.add(persona[e["beneficiario_id"]])
            if e["estado"] == "confirmada":
                con_entrega_confirmada.add(persona[e["beneficiario_id"]])
    pares = list(negocios.values())
    atendidas = {(z, p) for z, p in pares if p in con_entrega_confirmada}
    con_apoyo = {(z, p) for z, p in pares if p in con_alguna_entrega}
    con_entrega = {(z, p) for z, p in pares if p in con_entrega_hecha}
    return {"zonas": zonas, "negocios": pares, "atendidas": atendidas, "con_apoyo": con_apoyo, "con_entrega": con_entrega, "desgloses": desgloses, "entregas": entregas_hechas, "filas_de_zona": filas_de_zona}


def _publicar(sesion: Sesion) -> dict[str, Any]:
    hechos = _hechos(sesion)
    filas_de_zona = hechos.pop("filas_de_zona")
    corte = _calculo.calcular(**hechos)
    problemas = _calculo.verificar(corte)
    repo = sesion.repo("observatorio")
    if problemas:
        # Si la prueba falla no se publica: queda el último corte válido y el fallo en la auditoría.
        repo.auditar("corte.rechazado", "corte", None, {"problemas": problemas})
        return {"publicado": False, "problemas": problemas, "corte": simulacion.ultimo_corte}
    corte = {
        "version": VERSION_DEL_CORTE,
        # Versión de la geometría a la que corresponden estas cifras (CA-15, CL-7).
        "geometria": geometria.version(filas_de_zona),
        "generado_en": datetime.now(timezone.utc).isoformat(),
        **corte,
    }
    simulacion.guardar_corte(corte)
    repo.auditar("corte.publicar", "corte", None, {"k": corte["k"], "zonas": len(corte["zonas"])})
    return {"publicado": True, "problemas": [], "corte": corte}


# SIMULADO: lo reemplaza el issue #20
def publicar_corte(sesion: Sesion) -> dict[str, Any]:
    """Calcula en la base las cifras por zona con k >= 5 y supresión secundaria, y guarda el corte.

    Devuelve {"publicado", "problemas", "corte"}. Si la prueba de reidentificación por
    diferencia encuentra algo, no publica y deja el último corte válido. Lo ordena una
    entidad; lo que se publica no lleva datos personales ni coordenadas exactas.
    """
    simulacion.exigir_operador(sesion, "Publicar el corte")
    return _publicar(sesion)


# SIMULADO: lo reemplaza el issue #20
def ultimo_corte(sesion: Sesion) -> dict[str, Any]:
    """El corte público vigente completo: versión, hora, k, cifras por zona y total por ciudad.

    Lo puede pedir cualquier sesión autenticada, porque solo trae agregados. Si todavía no
    se publicó ninguno, publica el primero.
    """
    with simulacion.lock:
        corte = simulacion.ultimo_corte
    if corte is None:
        corte = _publicar(sesion)["corte"]
    return corte


# SIMULADO: lo reemplaza el issue #20
def cifras_por_zona(sesion: Sesion) -> list[dict[str, Any]]:
    """Corte público vigente. Nunca incluye datos personales ni coordenadas exactas.

    Una fila por zona con `zona_codigo`, `ciudad` y una cifra por métrica de `_calculo.METRICAS`:
    el número, "menos de 5" (primaria) o "reservado" (supresión secundaria o de complemento).
    Funciona con una sesión pública, sin claims.
    """
    return [
        {"zona_codigo": z["zona_codigo"], "ciudad": z["ciudad"],
         **{m: (c["valor"] if c["valor"] is not None else c["etiqueta"]) for m, c in z["cifras"].items()}}
        for z in ultimo_corte(sesion)["zonas"]
    ]
