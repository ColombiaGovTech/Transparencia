"""Contrato público del módulo oferta (issue 113, ADR 0016).

Lo usan las rutas de este módulo y otros módulos (el asistente, por ejemplo) para:

- `listar_ofertas(sesion, filtros)`: catálogo vigente, sin datos personales.
- `obtener_oferta(sesion, codigo)`: una oferta con su detalle completo.
- `ofertas_posibles_para(sesion, negocio_id)`: cruce por reglas, con motivos y lo que falta confirmar.
- `confirmar_aviso`, `anular_aviso`, `listar_avisos`: la persona de la entidad confirma el
  "posible elegible" antes de avisar. Nada se borra: un aviso equivocado se anula con motivo.

El catálogo son datos públicos (cada oferta lleva `url_fuente` y `fecha_consulta`). El cruce
recibe del negocio solo la ciudad y la actividad: ni nombre, ni documento, ni teléfono.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import UUID

from ...nucleo import simulacion
from ...nucleo.claims import ROL_COMERCIANTE
from ...nucleo.datos.protocolo import Conflicto, Fila, NoEncontrado, Sesion, ValorInvalido
from . import reglas

# Columnas de una oferta que salen al público y a otros módulos.
CAMPOS_PUBLICOS: tuple[str, ...] = (
    "codigo", "nombre", "descripcion", "oferente", "nivel", "foco", "monto_texto", "formalidad_minima",
    "tamanos", "sectores", "poblaciones", "necesidades", "requisitos", "requiere_rud", "canal_acceso",
    "vinculo_sismo", "estado", "verificacion", "alcance", "lugar", "url_fuente", "fecha_consulta",
    "fecha_corte_fuente",
)
FILTROS: tuple[str, ...] = ("foco", "nivel", "ciudad", "entidad", "texto", "estado", "sismo")
CORTE_DEL_CATALOGO = "2026-12-12"


def _publica(fila: Fila) -> dict[str, Any]:
    oferta = {c: fila.get(c) for c in CAMPOS_PUBLICOS}
    oferta["foco_etiqueta"] = reglas.ETIQUETAS_FOCO.get(fila["foco"], fila["foco"])
    oferta["nivel_etiqueta"] = reglas.ETIQUETAS_NIVEL.get(fila["nivel"], fila["nivel"])
    # Nombres cortos que usa el asistente: entidad, fuente y fecha (de consulta de la fuente).
    oferta["entidad"] = fila["oferente"]
    oferta["fuente"] = fila["url_fuente"]
    oferta["fecha"] = fila["fecha_consulta"]
    return oferta


def _cubre_ciudad(fila: Fila, nombre: str) -> bool:
    return reglas.cubre(fila, nombre) is not None


def listar_ofertas(sesion: Sesion, filtros: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Catálogo de ofertas visibles para la sesión, con los filtros dados. Nunca trae datos personales.

    Filtros (todos opcionales): `foco` (credito, dinero, ...), `nivel`, `ciudad` (Cali, Pereira,
    Manizales: ofertas cuyo alcance la cubre), `entidad` (clave de reglas.ENTIDADES: ofertas cuyo
    oferente la nombra), `texto` (busca en nombre, oferente y descripción),
    `estado` ("publicada" por defecto, "cerrada" o "todas") y `sismo` (True: solo las ligadas al sismo).
    """
    f = dict(filtros or {})
    desconocidos = set(f) - set(FILTROS)
    if desconocidos:
        raise ValorInvalido(f"Filtros desconocidos: {sorted(desconocidos)}.")
    estado = f.get("estado") or "publicada"
    if estado not in ("publicada", "cerrada", "todas"):
        raise ValorInvalido("estado debe ser publicada, cerrada o todas.")
    entidad = f.get("entidad")
    if entidad and entidad not in reglas.ENTIDADES:
        raise ValorInvalido("entidad no está en el catálogo de entidades.")
    texto = reglas.normalizar(f.get("texto"))
    filas = sesion.repo("oferta").listar("oferta")
    resultado = []
    for fila in filas:
        if estado != "todas" and fila["estado"] != estado:
            continue
        if f.get("foco") and fila["foco"] != f["foco"]:
            continue
        if f.get("nivel") and fila["nivel"] != f["nivel"]:
            continue
        if f.get("ciudad") and not _cubre_ciudad(fila, str(f["ciudad"])):
            continue
        if entidad and entidad not in reglas.entidades_de(fila["oferente"]):
            continue
        if f.get("sismo") and fila["vinculo_sismo"] != "si":
            continue
        if texto and texto not in reglas.normalizar(" ".join(str(fila.get(c) or "") for c in ("nombre", "oferente", "descripcion"))):
            continue
        resultado.append(_publica(fila))
    resultado.sort(key=lambda o: (o["vinculo_sismo"] != "si", o["verificacion"] != "verificada", o["codigo"]))
    return resultado


def entidades_con_oferta(sesion: Sesion, estado: str = "publicada") -> dict[str, str]:
    """Entidades del catálogo que nombran al menos una oferta en ese estado, con su etiqueta.

    Es la lista del filtro por entidad: no ofrece una entidad que dejaría el catálogo vacío.
    """
    presentes: set[str] = set()
    for fila in sesion.repo("oferta").listar("oferta"):
        if estado == "todas" or fila["estado"] == estado:
            presentes.update(reglas.entidades_de(fila["oferente"]))
    return {clave: etiqueta for clave, (etiqueta, _) in reglas.ENTIDADES.items() if clave in presentes}


def obtener_oferta(sesion: Sesion, codigo: str) -> dict[str, Any] | None:
    """Una oferta vigente por su código, o None."""
    fila = sesion.repo("oferta").obtener("oferta", codigo)
    if fila is None or fila.get("anulado_en") is not None:
        return None
    return _publica(fila)


def _perfil_del_negocio(sesion: Sesion, negocio_id: UUID | str) -> Fila:
    """El negocio visible para la sesión y su ciudad. Solo ciudad y actividad entran al cruce."""
    from ..observatorio import contrato as observatorio  # perezosos: solo por contrato
    from ..registro import contrato as registro

    try:
        negocio = registro.obtener_negocio(sesion, negocio_id)
    except ValorInvalido:
        negocio = None
    if negocio is None:
        raise NoEncontrado("Negocio no encontrado.")
    zona = observatorio.obtener_zona(sesion, negocio["zona_codigo"]) if negocio.get("zona_codigo") else None
    return {
        "id": negocio["id"], "beneficiario_id": negocio["beneficiario_id"],
        "ciudad": zona["ciudad"] if zona else None, "actividad": negocio.get("actividad"),
    }


def _posibles(sesion: Sesion, perfil: Mapping[str, Any]) -> list[dict[str, Any]]:
    filas = {f["codigo"]: f for f in sesion.repo("oferta").listar("oferta")}
    cruces = [r for f in filas.values() if (r := reglas.cruzar(f, perfil)) is not None]
    cruces.sort(key=lambda r: reglas.orden(r, filas[r["oferta_codigo"]]))
    return cruces


def ofertas_posibles_para(sesion: Sesion, negocio_id: UUID | str) -> list[dict[str, Any]]:
    """Ofertas en las que el negocio es "posible elegible", con motivos. Es una propuesta, no una decisión.

    Cada elemento es {oferta_codigo, motivos: list[str], por_confirmar: list[str]}. Lo pide quien
    ve el negocio: su entidad o el propio comerciante. Un negocio que la sesión no ve es NoEncontrado.
    """
    return _posibles(sesion, _perfil_del_negocio(sesion, negocio_id))


def confirmar_aviso(sesion: Sesion, oferta_codigo: str, negocio_id: UUID | str) -> Fila:
    """La persona de la entidad confirma que el negocio es posible elegible y queda el aviso a su nombre.

    Los motivos se recalculan aquí, no se reciben: si las reglas ya no proponen la oferta para ese
    negocio, no hay aviso (Conflicto). Solo quien opera una entidad confirma.
    """
    simulacion.exigir_operador(sesion, "Confirmar un aviso de oferta")
    perfil = _perfil_del_negocio(sesion, negocio_id)
    cruce = next((c for c in _posibles(sesion, perfil) if c["oferta_codigo"] == oferta_codigo), None)
    if cruce is None:
        raise Conflicto("Las reglas no proponen esta oferta para este negocio.")
    texto = "; ".join(cruce["motivos"])
    if cruce["por_confirmar"]:
        texto += ". Revisado con la persona: " + "; ".join(cruce["por_confirmar"])
    return sesion.repo("oferta").insertar("aviso_oferta", {
        "organizacion_id": str(sesion.claims.organizacion_id),
        "oferta_codigo": oferta_codigo,
        "negocio_id": perfil["id"],
        "beneficiario_id": perfil["beneficiario_id"],
        "motivos": texto,
        "confirmado_por": str(sesion.claims.usuario_id),
    })


def anular_aviso(sesion: Sesion, aviso_id: UUID | str, motivo: str) -> Fila:
    """Anula un aviso con motivo. No se borra: queda quién, cuándo y por qué."""
    simulacion.exigir_operador(sesion, "Anular un aviso de oferta")
    return sesion.repo("oferta").anular("aviso_oferta", aviso_id, motivo)


def listar_avisos(sesion: Sesion, negocio_id: UUID | str | None = None) -> list[Fila]:
    """Avisos vigentes visibles para la sesión: la entidad los suyos, el comerciante los de su negocio."""
    filtros = {"negocio_id": str(negocio_id)} if negocio_id else None
    filas = sesion.repo("oferta").listar("aviso_oferta", filtros=filtros)
    if sesion.claims.rol == ROL_COMERCIANTE:
        # El comerciante ve su aviso y sus motivos, no quién de la entidad lo confirmó.
        return [{k: v for k, v in f.items() if k != "confirmado_por"} for f in filas]
    return filas
