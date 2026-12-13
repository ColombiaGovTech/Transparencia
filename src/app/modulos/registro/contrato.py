"""Contrato público del módulo registro (issues 05 a 07, 13 y 23).

`registrar_negocio`, `listar_negocios` y `conteos_por_zona` son reales (#39). Las funciones
marcadas `# SIMULADO` son implementaciones de referencia sobre las tablas del núcleo: el carril
dueño las reemplaza sin cambiar la firma (ver docs/desarrollo/contratos.md).
"""

from __future__ import annotations

import base64
from typing import Any, Literal
from uuid import UUID, uuid4

from ...nucleo.claims import ROL_COMERCIANTE
from ...nucleo.datos.protocolo import Conflicto, ErrorDeDatos, Fila, NoEncontrado, Prohibido, Sesion, ValorInvalido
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


MENSAJE_BENEFICIARIO_NO_DISPONIBLE = "El beneficiario no existe o no está disponible para esta sesión."


def _exigir_beneficiario_visible(sesion: Sesion, beneficiario_id: UUID | str) -> None:
    """Falla con el mismo `NoEncontrado` si el beneficiario no se ve, está anulado o no existe (#43)."""
    beneficiario = identidad.obtener_beneficiario(sesion, beneficiario_id)
    if beneficiario is None or beneficiario.get("anulado_en") is not None:
        raise NoEncontrado(MENSAJE_BENEFICIARIO_NO_DISPONIBLE)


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

    El beneficiario debe ser visible para quien registra: uno de otra organización, uno anulado o uno
    que no existe se rechazan con el mismo `NoEncontrado`, para que la respuesta no diga cuál de los
    tres es (la llave foránea no pasa por RLS y sin esta comprobación serviría de oráculo).
    """
    nombre_limpio = (nombre or "").strip()
    if not nombre_limpio:
        raise ValorInvalido("El nombre del negocio es obligatorio.")
    _exigir_beneficiario_visible(sesion, beneficiario_id)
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


def obtener_negocio(sesion: Sesion, negocio_id: UUID | str) -> Fila | None:
    """Un negocio vigente visible para la sesión, o None. Lo usa oferta para el cruce por reglas (ADR 0016)."""
    fila = sesion.repo("registro").obtener("negocio", negocio_id)
    return None if fila is None or fila.get("anulado_en") is not None else fila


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


# --------------------------------------------------- registro por canal conversacional (#23)
#
# El chat web y WhatsApp usan el mismo motor que el formulario sin JavaScript (motor.py), por
# estas tres funciones: así ningún canal importa los internos del módulo. El motor se importa
# dentro de cada función porque motor.py importa este contrato.

_ETIQUETAS = {
    "nombre": "Nombre completo",
    "nombre_negocio": "Nombre del negocio",
    "ciudad": "Ciudad",
    "barrio": "Barrio",
    "direccion": "Dirección del negocio",
    "afectaciones": "Afectaciones del negocio",
    "telefono": "Teléfono celular",
    "clave": "Clave de acceso de 6 dígitos",
    "clave_confirmacion": "Confirmación de la clave",
    "necesidades": "Necesidades",
    "detalle_libre": "Detalle adicional",
    "tipo_documento": "Tipo de documento",
    "numero_documento": "Número de documento",
    "ubicacion_puntual": "Ubicación del negocio (punto)",
}
_LISTAS = ("afectaciones", "necesidades")
_CANALES = ("chat", "telegram", "whatsapp")


def campos_del_registro() -> dict[str, Any]:
    """Los campos del registro, con su etiqueta, si son obligatorios y su catálogo, y el aviso de tratamiento.

    `campos` va en el orden en que el formulario web los pregunta. `obligatorio` es para el
    canal conversacional: allí la clave no se pide (se crea después con el enlace de acceso), y
    si la persona la da, se valida igual. El documento se pregunta antes del resumen porque el
    beneficiario actual lo exige; si llega uno de los dos campos, se exige el otro.
    `ubicacion_puntual`, si llega, prevalece sobre el barrio.
    """
    from . import catalogos, motor

    def opciones(pares: tuple[tuple[str, str], ...]) -> list[dict[str, str]]:
        return [{"codigo": c, "nombre": n} for c, n in pares]

    obligatorios = {"nombre", "nombre_negocio", "ciudad", "barrio", "direccion", "afectaciones", "telefono"}
    maximos = {
        "nombre": motor.MAX_NOMBRE, "nombre_negocio": motor.MAX_NEGOCIO, "direccion": motor.MAX_DIRECCION,
        "detalle_libre": motor.MAX_DETALLE_LIBRE,
    }
    campos: dict[str, dict[str, Any]] = {}
    for nombre, etiqueta in _ETIQUETAS.items():
        campo: dict[str, Any] = {"etiqueta": etiqueta, "obligatorio": nombre in obligatorios, "lista": nombre in _LISTAS}
        if nombre in maximos:
            campo["maximo"] = maximos[nombre]
        campos[nombre] = campo
    campos["ciudad"]["opciones"] = [{"codigo": c, "nombre": c} for c in catalogos.CIUDADES]
    campos["barrio"]["opciones_por_ciudad"] = {
        ciudad: [{"codigo": b.codigo, "nombre": b.nombre} for b in barrios]
        for ciudad, barrios in catalogos.BARRIOS_POR_CIUDAD.items()
    }
    campos["afectaciones"]["opciones"] = opciones(catalogos.AFECTACIONES)
    campos["necesidades"]["opciones"] = opciones(catalogos.NECESIDADES)
    campos["tipo_documento"]["opciones"] = opciones(catalogos.TIPOS_DOCUMENTO)
    return {
        "campos": campos,
        "aviso": {"version": catalogos.AVISO_TRATAMIENTO_VERSION, "texto": catalogos.AVISO_TRATAMIENTO_TEXTO},
    }


def _borrador_de(campos: dict[str, Any], **extra: Any) -> Any:
    """BorradorRegistro a partir de un dict con sus claves. Rechaza claves que no existen."""
    from . import motor

    desconocidas = sorted(set(campos) - set(_ETIQUETAS))
    if desconocidas:
        raise ValorInvalido(f"Campos desconocidos en el registro: {', '.join(desconocidas)}.")
    valores: dict[str, Any] = {}
    for nombre, valor in campos.items():
        if valor is None:
            continue
        if nombre in _LISTAS:
            valores[nombre] = tuple(str(v) for v in valor) if isinstance(valor, (list, tuple)) else (str(valor),)
        elif nombre == "ubicacion_puntual":
            valores[nombre] = valor if isinstance(valor, dict) else None
        else:
            valores[nombre] = str(valor)
    return motor.BorradorRegistro(**valores, **extra)


def validar_registro(campos: dict[str, Any], *, exigir_clave: bool = False) -> dict[str, str]:
    """Los errores por campo del motor, sin tocar la base. Vacío si el registro está completo.

    Por omisión no exige clave (canal conversacional); el formulario web la exige.
    """
    from . import motor

    return dict(motor.validar_borrador(_borrador_de(campos), exigir_clave=exigir_clave).errores)


def confirmar_registro_de_canal(
    sesion: Sesion, campos: dict[str, Any], *, canal: Literal["chat", "telegram", "whatsapp"], clave_idempotencia: str
) -> dict[str, Any]:
    """Crea el registro del canal conversacional con el motor único, en la transacción de `sesion`.

    Quien llama ya mostró el aviso de tratamiento y la persona lo aceptó: por eso se confirma
    con `acepta_tratamiento=True`. Devuelve `estado` ("creado", "duplicado_idempotente",
    "documento_existente" o "invalido"), `mensaje`, `errores` (solo si es inválido),
    `beneficiario_id`, `negocio_id`, `zona_codigo`, `numero_solicitud`, `qr_codigo`, `qr_emitido` y
    `aviso_version`. El código del QR se devuelve al canal para que la persona lo vea al confirmar.
    Repetir con la misma clave de
    idempotencia devuelve el primer resultado. Un fallo al guardar lanza
    `motor.ErrorPersistenciaRegistro` y la transacción se revierte.
    """
    from . import motor

    if canal not in _CANALES:
        raise ValorInvalido("El canal es 'chat', 'telegram' o 'whatsapp'.")
    clave = (clave_idempotencia or "").strip()
    if not clave:
        raise ValorInvalido("La confirmación por canal exige una clave de idempotencia.")
    borrador = _borrador_de(campos, acepta_tratamiento=True, clave_idempotencia=f"{canal}:{clave}")
    try:
        resultado, errores = motor.confirmar_registro(sesion, borrador, exigir_clave=False)
    except motor.DocumentoYaRegistrado as exc:
        # Carrera entre dos conversaciones: la base rechazó el duplicado. Se responde igual
        # que en la comprobación previa, sin revelar datos del registro existente (CA-15).
        return {"estado": "documento_existente", "mensaje": str(exc)}
    if resultado is None:
        return {"estado": "invalido", "mensaje": "Faltan datos o hay datos inválidos.", "errores": errores}
    sesion.repo("registro").auditar(
        "registro.canal", "negocio", resultado.negocio_id, {"canal": canal, "estado": resultado.estado}
    )
    return {
        "estado": resultado.estado,
        "mensaje": resultado.mensaje,
        "beneficiario_id": resultado.beneficiario_id,
        "negocio_id": resultado.negocio_id,
        "zona_codigo": resultado.zona_codigo,
        "numero_solicitud": resultado.numero_solicitud,
        "qr_codigo": resultado.qr_codigo,
        "qr_emitido": bool(resultado.qr_codigo),
        "aviso_version": resultado.aviso_version,
    }
# ------------------------------------------------------------------ QR opaco y revocable (#24)
#
# Tabla identificador_qr (núcleo, migración 0006; dueño registro). La base guarda solo la huella
# HMAC del código (para resolverlo) y el código cifrado y atado a su fila (para que el comerciante
# lo vuelva a ver); nunca en claro. Solo el comerciante ve, crea y revoca el suyo (regla 2). Un
# entregador lo resuelve por la función con permisos propios `Sesion.resolver_qr`; nadie más.

MOTIVO_REEMPLAZO = "reemplazado por uno nuevo"


def _beneficiario_propio(sesion: Sesion, beneficiario_id: UUID | str) -> Fila:
    if sesion.claims.rol != ROL_COMERCIANTE or sesion.claims.usuario_id is None:
        raise Prohibido("El QR lo emite, lo ve y lo revoca solo el propio comerciante.")
    fila = identidad.obtener_beneficiario(sesion, beneficiario_id)
    if fila is None or fila.get("usuario_id") != str(sesion.claims.usuario_id) or fila.get("anulado_en") is not None:
        raise NoEncontrado("El beneficiario no existe o no es el de esta sesión.")
    return fila


def _qr_vigentes(sesion: Sesion, beneficiario_id: str) -> list[Fila]:
    return sesion.repo("registro").listar("identificador_qr", filtros={"beneficiario_id": beneficiario_id})


def _emitir(sesion: Sesion, beneficiario: Fila) -> str:
    """Anula el vigente, si hay, y crea uno nuevo en la misma transacción. Devuelve el código."""
    from ...nucleo import qr

    repo = sesion.repo("registro")
    for vigente in _qr_vigentes(sesion, beneficiario["id"]):
        repo.anular("identificador_qr", vigente["id"], MOTIVO_REEMPLAZO)
    codigo = qr.nuevo_codigo()
    fila_id = str(uuid4())
    huella, version = qr.huella(codigo)
    repo.insertar("identificador_qr", {
        "id": fila_id, "organizacion_id": beneficiario["organizacion_id"], "beneficiario_id": beneficiario["id"],
        "codigo_hmac": base64.b64encode(huella).decode("ascii"), "version_llave": version,
        "codigo_cifrado": base64.b64encode(qr.cifrar_codigo(codigo, fila_id)).decode("ascii"),
    })
    return codigo


def qr_vigente(sesion: Sesion, beneficiario_id: UUID) -> str | None:
    """El código del QR vigente del comerciante de la sesión, o None si no tiene uno vigente (CL-4).

    Lo descifra de su fila: el código no está en claro en la base. Solo para mostrárselo a él.
    """
    from ...nucleo import qr

    beneficiario = _beneficiario_propio(sesion, beneficiario_id)
    vigentes = _qr_vigentes(sesion, beneficiario["id"])
    if not vigentes:
        return None
    fila = vigentes[0]
    return qr.descifrar_codigo(base64.b64decode(fila["codigo_cifrado"]), fila["id"])


def emitir_qr(sesion: Sesion, beneficiario_id: UUID) -> str:
    """Emite el QR del comerciante de la sesión: 26 caracteres aleatorios sin significado (CA-2, CA-3).

    El vigente, si hay, queda anulado ("reemplazado por uno nuevo") en la misma transacción:
    nunca hay dos vigentes (CA-4, CL-1). Lo hace solo el propio comerciante; para cualquier otro
    rol es `Prohibido`. Queda en la auditoría por el repositorio.
    """
    return _emitir(sesion, _beneficiario_propio(sesion, beneficiario_id))


def revocar_qr(sesion: Sesion, beneficiario_id: UUID, motivo: str) -> str:
    """Revoca el QR vigente con motivo y emite uno nuevo en la misma acción (CA-5, CA-6, CA-11).

    El revocado no se borra: queda con fecha, autor y "revocado: <motivo>", y la auditoría
    registra la revocación y la emisión. Si algo falla, la transacción se revierte y el QR
    anterior sigue vigente (CL-7). Devuelve el código nuevo. Sin QR vigente es `Conflicto`.
    """
    texto = (motivo or "").strip()
    if not texto:
        raise ValorInvalido("Revocar el QR exige un motivo.")
    if len(texto) > 300:
        raise ValorInvalido("El motivo no puede superar 300 caracteres.")
    beneficiario = _beneficiario_propio(sesion, beneficiario_id)
    vigentes = _qr_vigentes(sesion, beneficiario["id"])
    if not vigentes:
        raise Conflicto("No hay un QR vigente que revocar.")
    repo = sesion.repo("registro")
    for vigente in vigentes:
        repo.anular("identificador_qr", vigente["id"], f"revocado: {texto}")
    repo.auditar("qr.revocar", "beneficiario", beneficiario["id"], {"emite_nuevo": True})
    return _emitir(sesion, beneficiario)


def resolver_qr(sesion: Sesion, codigo: str) -> UUID | None:
    """Beneficiario de un QR vigente, solo para el entregador autorizado; None en cualquier otro caso.

    Un código revocado, inexistente o mal formado, y cualquier sesión sin permiso, reciben la
    misma respuesta (CA-5, CA-7, CL-2). Si ese entregador puede usarlo en una entrega concreta
    lo valida el escaneo (#19).
    """
    from ...nucleo import qr

    huellas = qr.huellas_candidatas(codigo or "")
    if not huellas:
        return None
    resultado = sesion.resolver_qr(huellas)
    return None if resultado is None else UUID(str(resultado))


def emitir_qr_al_registrar(sesion: Sesion, beneficiario_id: UUID) -> str | None:
    """El QR del registro recién confirmado (CA-1): lo emite el comerciante que se registra.

    Si quien registra es otra persona (una entidad), no se emite aquí: la política solo deja al
    comerciante crear su QR, y `qr_del_comerciante` lo emite la primera vez que él lo consulta.
    """
    if sesion.claims.rol != ROL_COMERCIANTE:
        return None
    return emitir_qr(sesion, beneficiario_id)


def qr_del_comerciante(sesion: Sesion) -> dict[str, Any]:
    """El QR del comerciante de la sesión para mostrarlo: `codigo` o None, y `estado`.

    `estado` es "vigente", o "revocado" si el último fue anulado sin uno nuevo (por ejemplo, al
    anular su registro; CL-4), en cuyo caso no se muestra ninguno anterior. Si nunca tuvo uno
    (lo registró una entidad), se emite ahora.
    """
    if sesion.claims.rol != ROL_COMERCIANTE or sesion.claims.usuario_id is None:
        raise Prohibido("El QR lo ve solo el propio comerciante.")
    propios = [b for b in identidad.listar_beneficiarios(sesion) if b.get("usuario_id") == str(sesion.claims.usuario_id)]
    if not propios:
        # Registro anulado: su QR se anuló con él. Se informa sin mostrar ninguno anterior (CL-3, CL-4).
        historicos = sesion.repo("registro").listar("identificador_qr", incluir_anuladas=True)
        if historicos:
            return {"beneficiario_id": historicos[0]["beneficiario_id"], "codigo": None, "estado": "revocado"}
        raise NoEncontrado("La sesión no tiene un registro de comerciante.")
    beneficiario = propios[0]
    codigo = qr_vigente(sesion, UUID(beneficiario["id"]))
    if codigo is not None:
        return {"beneficiario_id": beneficiario["id"], "codigo": codigo, "estado": "vigente"}
    historicos = sesion.repo("registro").listar(
        "identificador_qr", filtros={"beneficiario_id": beneficiario["id"]}, incluir_anuladas=True
    )
    if historicos:
        return {"beneficiario_id": beneficiario["id"], "codigo": None, "estado": "revocado"}
    return {"beneficiario_id": beneficiario["id"], "codigo": emitir_qr(sesion, UUID(beneficiario["id"])), "estado": "vigente"}
