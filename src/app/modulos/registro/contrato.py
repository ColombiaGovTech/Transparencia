"""Contrato público del módulo registro (issues 05 a 07, 13 y 23).

`registrar_negocio`, `listar_negocios` y `conteos_por_zona` son reales (#39). Las funciones
marcadas `# SIMULADO` son implementaciones de referencia sobre las tablas del núcleo: el carril
dueño las reemplaza sin cambiar la firma (ver docs/desarrollo/contratos.md).
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from ...nucleo.claims import ROL_COMERCIANTE
from ...nucleo.datos.protocolo import ErrorDeDatos, Fila, Prohibido, Sesion, ValorInvalido
from ..identidad import contrato as identidad
from ..observatorio import contrato as observatorio

ISSUES = (5, 6, 7, 13, 23)


def _punto_en_anillo(lon: float, lat: float, anillo: list[list[float]]) -> bool:
    """Ray-casting 2D con inclusión de bordes sobre un anillo GeoJSON [[lon, lat], ...]."""
    if len(anillo) < 3:
        return False
    dentro = False
    n = len(anillo)
    for i in range(n):
        x1, y1 = float(anillo[i][0]), float(anillo[i][1])
        x2, y2 = float(anillo[(i + 1) % n][0]), float(anillo[(i + 1) % n][1])
        # Comprobación de pertenencia exacta al segmento del borde.
        if (
            min(x1, x2) - 1e-12 <= lon <= max(x1, x2) + 1e-12
            and min(y1, y2) - 1e-12 <= lat <= max(y1, y2) + 1e-12
            and abs((x2 - x1) * (lat - y1) - (y2 - y1) * (lon - x1)) <= 1e-12
        ):
            return True
        if (y1 > lat) != (y2 > lat):
            x_cruce = x1 + (lat - y1) * (x2 - x1) / (y2 - y1)
            if lon < x_cruce:
                dentro = not dentro
    return dentro


def _punto_en_poligono(lon: float, lat: float, coordenadas: list[Any]) -> bool:
    if not coordenadas or not _punto_en_anillo(lon, lat, coordenadas[0]):
        return False
    return not any(_punto_en_anillo(lon, lat, hueco) for hueco in coordenadas[1:])


def _punto_en_geometria(lon: float, lat: float, geom: dict[str, Any] | None) -> bool:
    if not isinstance(geom, dict):
        return False
    tipo = geom.get("type")
    coords = geom.get("coordinates")
    if not isinstance(coords, list):
        return False
    if tipo == "Polygon":
        return _punto_en_poligono(lon, lat, coords)
    if tipo == "MultiPolygon":
        return any(_punto_en_poligono(lon, lat, poligono) for poligono in coords)
    return False


def _resolver_zona(sesion: Sesion, ubicacion: dict[str, Any] | None) -> str | None:
    """Asigna el código de zona que contiene `ubicacion`, o None si no existe zona (CA-14)."""
    if not isinstance(ubicacion, dict) or ubicacion.get("type") != "Point":
        return None
    coords = ubicacion.get("coordinates")
    if not isinstance(coords, (list, tuple)) or len(coords) != 2:
        return None
    lon, lat = float(coords[0]), float(coords[1])
    try:
        zonas = observatorio.listar_zonas(sesion)
    except ErrorDeDatos:
        return None
    for zona in zonas:
        if _punto_en_geometria(lon, lat, zona.get("geom")):
            return str(zona["codigo"])
    return None


def registrar_negocio(
    sesion: Sesion,
    *,
    beneficiario_id: UUID,
    nombre: str,
    actividad: str | None = None,
    ubicacion: dict[str, Any] | None = None,
) -> Fila:
    """Registra un negocio del beneficiario y le asigna su zona a partir de la ubicación.

    `ubicacion` es un punto GeoJSON. La zona la asigna mediante la malla de zonas del
    módulo observatorio; si no hay zona que contenga el punto, queda `zona_codigo=None`
    y el registro se completa igual (CA-14). La ubicación exacta no sale de la base.
    """
    nombre_limpio = (nombre or "").strip()
    if not nombre_limpio:
        raise ValorInvalido("El nombre del negocio es obligatorio.")
    actividad_limpia = actividad.strip() if isinstance(actividad, str) and actividad.strip() else None
    zona_codigo = _resolver_zona(sesion, ubicacion)
    org_id: UUID | str | None = sesion.claims.organizacion_id
    if sesion.claims.rol == ROL_COMERCIANTE:
        # El negocio de quien se registró por su cuenta vive en el registro ciudadano, junto a su beneficiario.
        org_id = sesion.organizacion_ciudadana()
    if org_id is None:
        raise ValorInvalido("La sesión requiere organizacion_id para registrar un negocio.")
    valores: dict[str, Any] = {
        "organizacion_id": str(org_id),
        "beneficiario_id": str(beneficiario_id),
        "nombre": nombre_limpio,
        "actividad": actividad_limpia,
        "zona_codigo": zona_codigo,
        "ubicacion": ubicacion,
    }
    return sesion.repo("registro").insertar("negocio", valores)


# SIMULADO: lo reemplaza el issue #23
def registrar_comerciante(
    sesion: Sesion,
    *,
    tipo_documento: str,
    numero_documento: str,
    contacto: dict[str, str],
    negocio: dict[str, Any],
    acepta_tratamiento: bool,
    canal: str = "web",
) -> dict[str, Any]:
    """El registro del comerciante por su cuenta, por web o por chat: perfil y negocio en una transacción.

    Nada se guarda sin que acepte el aviso de tratamiento de sus datos. El beneficiario y el
    negocio quedan a su nombre en la organización de registro ciudadano, con la zona que
    corresponde a la ubicación (`negocio["ubicacion"]`, punto GeoJSON). Lo hace una sesión
    de comerciante sobre sí mismo; una entidad registra con `crear_beneficiario`. El QR se
    pide aparte (`identidad.emitir_qr`). Un documento ya registrado es un `Conflicto`.
    """
    if sesion.claims.rol != ROL_COMERCIANTE or sesion.claims.usuario_id is None:
        raise Prohibido("El registro propio lo hace el comerciante con su sesión.")
    if acepta_tratamiento is not True:
        raise ValorInvalido("Nada se guarda sin que el comerciante acepte el aviso de tratamiento de sus datos.")
    if canal not in ("web", "chat"):
        raise ValorInvalido("El canal es 'web' o 'chat'.")
    if not isinstance(negocio, dict) or not str(negocio.get("nombre") or "").strip():
        raise ValorInvalido("El negocio lleva al menos su nombre.")
    perfil = identidad.crear_beneficiario(
        sesion, tipo_documento=tipo_documento, numero_documento=numero_documento, contacto=contacto,
        usuario_id=sesion.claims.usuario_id,
    )
    creado = registrar_negocio(
        sesion, beneficiario_id=UUID(perfil["id"]), nombre=negocio["nombre"],
        actividad=negocio.get("actividad"), ubicacion=negocio.get("ubicacion"),
    )
    sesion.repo("registro").auditar("registro.propio", "beneficiario", perfil["id"], {"canal": canal})
    return {
        "beneficiario_id": perfil["id"], "negocio_id": creado["id"], "organizacion_id": perfil["organizacion_id"],
        "zona_codigo": creado["zona_codigo"], "canal": canal,
    }


def listar_negocios(sesion: Sesion, beneficiario_id: UUID) -> list[Fila]:
    """Negocios vigentes de un beneficiario visibles para la sesión."""
    return sesion.repo("registro").listar("negocio", filtros={"beneficiario_id": str(beneficiario_id)})


# SIMULADO: lo reemplaza el issue #13
def negocios_de_zona(sesion: Sesion, zona_codigo: str) -> list[Fila]:
    """Negocios vigentes de una zona que la sesión alcanza a ver, con los del registro ciudadano.

    Lo usa entregas para armar los candidatos de una jornada.
    """
    return sesion.repo("registro").listar("negocio", filtros={"zona_codigo": zona_codigo})


def conteos_por_zona(sesion: Sesion) -> dict[str, int]:
    """Negocios por código de zona, para el observatorio. Cuenta personas distintas por zona."""
    negocios = sesion.repo("registro").listar("negocio")
    personas_por_zona: dict[str, set[str]] = {}
    for negocio in negocios:
        zona = negocio.get("zona_codigo")
        beneficiario = negocio.get("beneficiario_id")
        if zona and beneficiario:
            personas_por_zona.setdefault(str(zona), set()).add(str(beneficiario))
    return {zona: len(personas) for zona, personas in personas_por_zona.items()}
