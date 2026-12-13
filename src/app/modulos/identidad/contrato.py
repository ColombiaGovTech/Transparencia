"""Contrato público del módulo identidad (issues 12 y 24).

Es lo único de este módulo que otros módulos pueden importar. Todas las
funciones reciben la sesión de datos abierta por quien llama, para que el cambio y
sus eventos viajen en la misma transacción.

Cada función marcada `# SIMULADO` trae una implementación de referencia, con datos
coherentes y deterministas, para que los demás carriles construyan sin esperar. Quien
la reemplaza no cambia su firma y las pruebas de `tests/test_simulacion_*.py` siguen
en verde (ver docs/desarrollo/contratos.md).
"""

from __future__ import annotations

import base64
import hashlib
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any, Literal
from uuid import UUID

from ...nucleo import configuracion, simulacion
from ...nucleo import sesion as sesion_nucleo
from ...nucleo.claims import ROL_ADMIN, ROL_COMERCIANTE, ROL_ENTIDAD, ROL_ENTREGADOR
from ...nucleo.datos import esquema
from ...nucleo.datos.protocolo import Conflicto, Fila, NoEncontrado, Prohibido, RegistroAnulado, Sesion, ValorInvalido
from ...nucleo.sesion import EnlaceEmitido, EnlaceNoEmitido
from . import beneficiarios
from .beneficiarios import AvisoNoAceptado, TelefonoAmbiguo

__all__ = [
    "ALCANCE_DATOS_PERSONALES",
    "AvisoNoAceptado",
    "EnlaceEmitido",
    "EnlaceNoEmitido",
    "TelefonoAmbiguo",
    "anular_concesion",
    "conceder_lectura",
    "listar_concesiones",
    "listar_organizaciones_receptoras",
    "listar_padron_concedido",
    "obtener_beneficiario_concedido",
]

ISSUES = (12, 24)

# Único alcance de una concesión: los datos personales del padrón de quien concede.
# No incluye puntajes, coincidencias ni jornadas.
ALCANCE_DATOS_PERSONALES = "datos_personales_padron"


def obtener_organizacion(sesion: Sesion, organizacion_id: UUID | str) -> Fila | None:
    """La organización, o None si no existe o la sesión no puede verla."""
    return sesion.repo("identidad").obtener("organizacion", organizacion_id)


def emitir_enlace_de_acceso(sesion: Sesion, *, usuario_id: UUID) -> EnlaceEmitido:
    """Enlace de un solo uso para que un comerciante registrado por WhatsApp cree su clave (CA-25).

    Lo llama el canal conversacional al terminar el registro, con la sesión de un
    administrador u operador de la organización del comerciante. La persona ya debe
    tener su membresía de comerciante y su beneficiario con el teléfono en el contacto
    cifrado. Vale 24 horas (`seguridad.acceso.vigencia_enlace_horas`) y una sola vez;
    uno nuevo anula el anterior sin usar.

    Quien llama no escoge el teléfono: el enlace queda atado al del registro, y se
    envía SOLO a `EnlaceEmitido.telefono`. `EnlaceEmitido.valor` es secreto: va en el
    fragmento de la URL de la interfaz (`.../acceso#<valor>`) y no se guarda ni se
    registra en ninguna parte. Lanza `EnlaceNoEmitido` si no se cumple alguna de las
    condiciones. Queda en la auditoría en la misma transacción.
    """
    return sesion_nucleo.emitir_enlace(sesion, usuario_id)


def aviso_vigente(sesion: Sesion) -> Fila:
    """La versión del aviso de tratamiento de datos que se le muestra hoy a quien se registra.

    Trae `version`, `texto` y `hash_contenido` (SHA-256 del texto, en base64). El registro muestra ese
    texto y, al confirmar, pasa `version` a `crear_beneficiario`. Lanza `AvisoNoAceptado` si no hay
    ninguna versión publicada.
    """
    return beneficiarios.aviso_vigente(sesion)




def conceder_lectura(
    sesion: Sesion, *, organizacion_receptora_id: UUID | str, dias: int | None = None
) -> Fila:
    """El administrador concede a otra entidad la lectura de los datos personales de su padrón (CA-26).

    Solo con la sesión de un administrador: la organización que concede es la suya, la
    dueña del padrón, y quedan registrados él como autor y la fecha de vencimiento, que es
    obligatoria. `dias` es la vigencia; sin ella se usa `seguridad.acceso.vigencia_concesion_dias`
    (30 por defecto, entre 1 y 365). La receptora lee los beneficiarios sin anular de ese
    padrón mientras la concesión esté vigente y ambas organizaciones lo estén; no escribe,
    ni ve puntajes, coincidencias o jornadas.

    Hay una sola concesión sin anular por pareja. Si la anterior ya venció se anula aquí,
    con su motivo, y se concede la nueva; si sigue vigente, lanza `Conflicto`: se anula
    primero. Lanza `Prohibido` si quien llama no es administrador, `ValorInvalido` si la
    receptora es la propia organización o `dias` está fuera de rango, y `Conflicto` si la
    receptora no existe. Deja auditoría en la misma transacción.
    """
    claims = sesion.claims
    if claims.rol != ROL_ADMIN or claims.organizacion_id is None or claims.usuario_id is None:
        raise Prohibido("Solo el administrador de la organización dueña del padrón concede lecturas.")
    receptora = esquema.normalizar_uuid(organizacion_receptora_id)
    propia = str(claims.organizacion_id)
    if receptora == propia:
        raise ValorInvalido("Una organización no se concede a sí misma.")
    minimo, maximo = configuracion.limites_de_acceso("vigencia_concesion_dias")
    if dias is None:
        dias = configuracion.vigencia_concesion_dias()
    if isinstance(dias, bool) or not isinstance(dias, int) or not minimo <= dias <= maximo:
        raise ValorInvalido(f"La vigencia de una concesión va de {minimo} a {maximo} días.")

    repo = sesion.repo("identidad")
    ahora = sesion.reloj()
    previa = next((
        c for c in repo.listar("concesion")
        if c["organizacion_id"] == propia and c["organizacion_receptora_id"] == receptora
    ), None)
    if previa is not None:
        if datetime.fromisoformat(previa["vence_en"]) > ahora:
            raise Conflicto(
                f"Ya hay una concesión vigente a esa organización (vence el {previa['vence_en']}). "
                "Anúlela antes de conceder otra."
            )
        repo.anular("concesion", previa["id"], f"venció el {previa['vence_en']}; la reemplaza una concesión nueva")

    concesion = repo.insertar("concesion", {
        "organizacion_receptora_id": receptora,
        "alcance": ALCANCE_DATOS_PERSONALES,
        "creado_por": str(claims.usuario_id),
        "vence_en": ahora + timedelta(days=dias),
    })
    repo.auditar("concesion.concedida", "concesion", concesion["id"], {
        "organizacion_receptora_id": receptora, "alcance": ALCANCE_DATOS_PERSONALES, "vence_en": concesion["vence_en"],
    })
    return concesion


def listar_organizaciones_receptoras(sesion: Sesion) -> list[Fila]:
    """A quién puede el administrador concederle lectura: `id`, `nombre` y `tipo` de cada una, por nombre.

    Son las demás organizaciones vigentes, sin la propia ni el registro ciudadano. Es lo único que
    un administrador sabe de las organizaciones ajenas, y la lista no dice si ya tiene una
    concesión con alguna (para eso, `listar_concesiones`). Cualquier otro rol recibe una lista vacía.
    """
    return sesion.organizaciones_receptoras()


def listar_concesiones(sesion: Sesion, *, incluir_anuladas: bool = False) -> list[Fila]:
    """Las concesiones de la organización de un administrador: las que dio y las que recibió.

    Cada fila trae `organizacion_id` (quien concede) y `organizacion_receptora_id`, `vence_en`
    y las marcas de anulación. Vigente es la que no está anulada ni vencida. Cualquier otro
    rol recibe una lista vacía.
    """
    return sesion.repo("identidad").listar("concesion", incluir_anuladas=incluir_anuladas)


def anular_concesion(sesion: Sesion, concesion_id: UUID | str, motivo: str) -> Fila:
    """Anula una concesión con fecha, autor y motivo; la receptora deja de leer en la siguiente petición.

    Solo la anula el administrador de la organización que la concedió: el de la receptora
    la ve, pero lanza `Prohibido`. Un rol sin acceso a la tabla recibe `NoEncontrado`.
    Anular exige motivo (`ValorInvalido` si falta). La fila no se borra. Deja auditoría en la
    misma transacción, sin copiar el motivo: es texto libre, la bitácora no se corrige y el
    motivo ya queda en la propia concesión, que es la que se consulta.
    """
    repo = sesion.repo("identidad")
    anulada = repo.anular("concesion", concesion_id, motivo)
    repo.auditar("concesion.anulada", "concesion", anulada["id"], {
        "organizacion_receptora_id": anulada["organizacion_receptora_id"],
    })
    return anulada


def listar_padron_concedido(sesion: Sesion, organizacion_duena_id: UUID | str) -> list[Fila]:
    """Beneficiarios sin anular del padrón de otra entidad, mientras esta le haya concedido su lectura (CA-26).

    Es la única vía por contrato a lo que una concesión abre: `listar_beneficiarios` y
    `obtener_beneficiario` siguen entregando solo el padrón propio, para que conciliación,
    puntaje, entregas y observatorio no mezclen a las personas de otra entidad en sus cálculos.
    Sin concesión vigente, o con alguna de las dos organizaciones anulada (CL-11), devuelve la
    lista vacía. Si devuelve filas deja en la bitácora, en la misma transacción, quién consultó,
    de qué organización y qué beneficiarios (por identificador interno), sin copiar sus datos
    (CA-14). Solo para quien lee lo de su organización (entidad, admin o consulta); la propia
    organización no es una concesión (`ValorInvalido`).
    """
    duena = esquema.normalizar_uuid(organizacion_duena_id)
    if not sesion.claims.es_de_entidad:
        return []
    if duena == str(sesion.claims.organizacion_id):
        raise ValorInvalido("El padrón de la propia organización se lee con listar_beneficiarios.")
    repo = sesion.repo("identidad")
    filas = repo.listar("beneficiario", filtros={"organizacion_id": duena})
    if filas:
        repo.auditar("beneficiario.consultado_por_concesion", "organizacion", duena, {
            "beneficiario_ids": [f["id"] for f in filas],
        })
    return filas


def obtener_beneficiario_concedido(sesion: Sesion, beneficiario_id: UUID | str) -> Fila | None:
    """Un beneficiario de otra entidad que le concedió su padrón a la de la sesión, o None.

    None si no existe, si es del padrón propio (para esos, `obtener_beneficiario`) o si no hay
    concesión vigente. Cuando lo devuelve deja la consulta en la bitácora (CA-14): quién, a qué
    beneficiario y cuándo, sin copiar el dato.
    """
    repo = sesion.repo("identidad")
    try:
        fila = repo.obtener("beneficiario", beneficiario_id)
    except ValorInvalido:
        return None
    if fila is None or not sesion_nucleo.solo_por_concesion(sesion, fila):
        return None
    repo.auditar("beneficiario.consultado_por_concesion", "beneficiario", fila["id"], {
        "organizacion_duena_id": fila["organizacion_id"],
    })
    return fila


def crear_beneficiario(
    sesion: Sesion,
    *,
    tipo_documento: str,
    numero_documento: str,
    contacto: Mapping[str, str],
    usuario_id: UUID | None = None,
    aviso_version: str | None = None,
) -> Fila:
    """Registra un beneficiario en la organización de la sesión, con la aceptación del aviso (CA-19).

    `aviso_version` es la versión del aviso de tratamiento de datos que la persona aceptó. Si no se
    indica se toma `contacto["aviso_version"]` y, si tampoco está, la vigente: quien llama afirma que la
    persona aceptó el texto que se le mostró, y la auditoría (`aviso.aceptado`) deja de dónde salió la
    versión. Los canales con la persona presente (web, chat) pasan la versión que mostraron. Una versión
    vacía o no publicada es `AvisoNoAceptado` y no se guarda nada.

    Guarda el seudónimo del documento (`nucleo.seudonimo`) con la versión de su llave, el contacto
    cifrado con `campo="contacto_cifrado"` y, si trae `telefono`, su índice ciego; el documento y el
    contacto nunca quedan en claro. Registra la aceptación (versión y fecha) y publica
    `BeneficiarioRegistrado` en la misma transacción: quien llama no lo publica de nuevo. Si la
    organización ya tiene a esa persona, lanza `Conflicto`: un mismo documento es un solo beneficiario.

    Quien llama como comerciante se registra a sí mismo: el beneficiario queda con su `usuario_id` y en la
    organización de registro ciudadano (`sesion.organizacion_ciudadana()`), con su membresía de
    comerciante allí, sin importar la organización de su sesión. Si pide a nombre de otro lanza
    `Prohibido`. Devuelve la fila con el seudónimo y el contacto cifrado: quien la reciba no la devuelve a
    la API (`esquema.proyectar` los quita). Los errores de forma (documento, teléfono) son `ValorInvalido`.
    """
    return beneficiarios.crear_beneficiario(
        sesion, tipo_documento=tipo_documento, numero_documento=numero_documento,
        contacto=contacto, usuario_id=usuario_id, aviso_version=aviso_version,
    )


def buscar_beneficiario_por_documento(
    sesion: Sesion, tipo_documento: str, numero_documento: str
) -> Fila | None:
    """Busca por seudónimo con cada versión de llave configurada (`seudonimos_candidatos`).

    Cada seudónimo se compara con la llave de la versión que guarda (CL-6). Si el beneficiario guarda
    una versión anterior a la activa y quien busca puede escribirlo (quien opera su organización o el
    propio comerciante), el seudónimo se recalcula con la llave vigente. Solo ve lo que la sesión puede
    ver; con dos filas visibles, primero la de su organización. Solo en el padrón propio: que otra
    entidad le haya concedido su lectura no hace que una persona de ese padrón cuente como ya registrada aquí.
    """
    return beneficiarios.buscar_beneficiario_por_documento(sesion, tipo_documento, numero_documento)


def existe_beneficiario_ciudadano_por_documento(
    sesion: Sesion, tipo_documento: str, numero_documento: str
) -> bool:
    """True si el documento ya está en el registro ciudadano, aunque la sesión no pueda verlo.

    Responde solo sí o no: no devuelve nombre, teléfono ni la fila existente. La usa el registro
    para responder "documento ya registrado" antes de intentar crear un duplicado.
    """
    return beneficiarios.existe_en_registro_ciudadano(sesion, tipo_documento, numero_documento)


def buscar_beneficiario_por_telefono(sesion: Sesion, telefono: str) -> Fila | None:
    """Busca por el índice ciego del teléfono, sin descifrar ningún contacto.

    Si más de un beneficiario visible comparte el teléfono lanza `TelefonoAmbiguo`: quien llama pide otro
    dato en vez de escoger uno.
    """
    return beneficiarios.buscar_beneficiario_por_telefono(sesion, telefono)


def normalizar_numero_solicitud(texto: str) -> str | None:
    """Forma canónica del número de solicitud (con o sin guiones) o None si no tiene forma."""
    return beneficiarios.normalizar_numero_solicitud(texto)


def formatear_numero_solicitud(numero: str) -> str:
    """Número de solicitud en la forma legible que se muestra a la persona."""
    return beneficiarios.formatear_numero_solicitud(numero)


def buscar_solicitud(
    sesion: Sesion, numero_solicitud: str, indices_telefono: Sequence[bytes]
) -> tuple[str, str] | None:
    """(beneficiario_id, organizacion_id) de una solicitud cuyo número y teléfono coinciden.

    La búsqueda la hace una función con permisos propios: quien consulta no tiene sesión ni
    puede leer el padrón. No revela si el número existe cuando el teléfono no coincide.
    """
    return sesion.solicitud_por_numero_y_telefono(numero_solicitud, indices_telefono)


def consultar_contacto(sesion: Sesion, beneficiario_id: UUID | str) -> dict[str, Any]:
    """El contacto descifrado de un beneficiario, solo para quien la matriz de acceso lo permite.

    Comerciante: el suyo. Operador, administrador y consulta: el de su organización y, mientras dure
    una concesión de lectura (CA-26), el del padrón concedido, con motivo `concesion` en la bitácora.
    Entregador y visitante: nada (`Prohibido`). Un beneficiario inexistente, ajeno o anulado da el mismo
    `NoEncontrado`.
    Cada consulta queda en la auditoría (quién, qué beneficiario por id interno, cuándo) sin copiar el
    dato; si la entrada no se puede escribir, no se devuelve nada. Es la vía de las personas; el único
    otro lugar que descifra el contacto es `emitir_enlace_de_acceso`, que lo hace por el mismo punto
    (`nucleo.contacto`) y deja la misma entrada, con `motivo: enlace_de_acceso`.
    """
    return beneficiarios.consultar_contacto(sesion, beneficiario_id)


# SIMULADO: lo reemplaza el issue #12
def listar_beneficiarios(sesion: Sesion) -> list[Fila]:
    """Padrón vigente de la organización de la sesión, el que su rol alcanza a ver.

    Para una entidad suma los registros ciudadanos que tiene tomados (`tomar_registro`) y
    ningún otro, tampoco el de una entidad que le concedió su lectura (`listar_padron_concedido`).
    Lo piden conciliación, puntaje y observatorio. Las filas traen el seudónimo del
    documento: quien las reciba no lo devuelve a la API (`esquema.proyectar` lo quita).
    """
    return [f for f in sesion.repo("identidad").listar("beneficiario") if not sesion_nucleo.solo_por_concesion(sesion, f)]


# SIMULADO: lo reemplaza el issue #12
def obtener_beneficiario(sesion: Sesion, beneficiario_id: UUID | str) -> Fila | None:
    """Un beneficiario del padrón propio, o None si no existe o la sesión no puede verlo.

    Una concesión de otra entidad no lo abre aquí: para esos, `obtener_beneficiario_concedido`.
    """
    try:
        fila = sesion.repo("identidad").obtener("beneficiario", beneficiario_id)
    except ValorInvalido:
        return None
    return None if fila is None or sesion_nucleo.solo_por_concesion(sesion, fila) else fila


# SIMULADO: lo reemplaza el issue #12
def obtener_entregador(sesion: Sesion, entregador_id: UUID | str) -> Fila | None:
    """Un entregador de la organización de la sesión, o None si no existe o no se ve."""
    try:
        return sesion.repo("identidad").obtener("entregador", entregador_id)
    except ValorInvalido:
        return None


# SIMULADO: lo reemplaza el issue #12
def rol_en_organizacion(sesion: Sesion, usuario_id: UUID, organizacion_id: UUID) -> str | None:
    """Rol del usuario en la organización (entidad, entregador, comerciante o admin), si lo tiene."""
    filas = sesion.repo("identidad").listar(
        "usuario_organizacion",
        filtros={"usuario_id": str(usuario_id), "organizacion_id": str(organizacion_id)},
    )
    return filas[0]["rol"] if filas else None


# ----------------------------------------------------------------------------- QR
#
# El QR simulado es determinista: nace del beneficiario y de su versión, así que los
# de la semilla se conocen de antemano (`qr_vigente`). Lleva una etiqueta que impide
# inventarlo, pero NO es opaco como pide la regla 2: el identificador va dentro. El real
# guarda solo el hash de un código aleatorio.

_ETIQUETA_QR = b"traza/simulado/qr/v1"
_PREFIJO_QR = "QRS-"
_ROLES_QUE_EMITEN = (ROL_ENTIDAD, ROL_ADMIN, ROL_COMERCIANTE)


def _codigo_qr(beneficiario_id: str, version: int) -> str:
    cuerpo = UUID(beneficiario_id).bytes + version.to_bytes(2, "big")
    etiqueta = hashlib.sha256(_ETIQUETA_QR + cuerpo).digest()[:6]
    # En minúsculas: el alfabeto base32 solo tiene letras y los dígitos 2 a 7, y sin
    # mayúsculas no puede formar por azar un tipo de documento ("CC") ni un nombre.
    return _PREFIJO_QR + base64.b32encode(cuerpo + etiqueta).decode("ascii").lower()


def _leer_qr(codigo: str) -> tuple[str, int] | None:
    """(beneficiario_id, versión) si el código es auténtico, o None."""
    if not codigo.startswith(_PREFIJO_QR):
        return None
    try:
        crudo = base64.b32decode(codigo.removeprefix(_PREFIJO_QR), casefold=True)
    except ValueError:
        return None
    if len(crudo) != 24:
        return None
    cuerpo, etiqueta = crudo[:18], crudo[18:]
    if hashlib.sha256(_ETIQUETA_QR + cuerpo).digest()[:6] != etiqueta:
        return None
    return str(UUID(bytes=cuerpo[:16])), int.from_bytes(cuerpo[16:], "big")


def _visible(sesion: Sesion, beneficiario_id: UUID | str) -> str:
    fila = obtener_beneficiario(sesion, beneficiario_id)
    if fila is None:
        raise NoEncontrado("El beneficiario no existe o la sesión no puede verlo.")
    return str(fila["id"])


# SIMULADO: lo reemplaza el issue #24
def qr_vigente(sesion: Sesion, beneficiario_id: UUID) -> str | None:
    """Código del QR vigente del beneficiario, o None si fue revocado."""
    b = _visible(sesion, beneficiario_id)
    with simulacion.lock:
        version = simulacion.qr_version.get(b, 1)
        return None if (b, version) in simulacion.qr_revocados else _codigo_qr(b, version)


# SIMULADO: lo reemplaza el issue #24
def emitir_qr(sesion: Sesion, beneficiario_id: UUID) -> str:
    """Código QR opaco y aleatorio del beneficiario; invalida el vigente. Regla 2."""
    b = _visible(sesion, beneficiario_id)
    if sesion.claims.rol not in _ROLES_QUE_EMITEN:
        raise Prohibido("Solo la entidad o el propio comerciante emiten un QR.")
    with simulacion.lock:
        nueva = simulacion.qr_version.get(b, 1) + 1
        simulacion.qr_version[b] = nueva
    sesion.repo("identidad").auditar("qr.emitir", "beneficiario", b, {"version": nueva})
    return _codigo_qr(b, nueva)


# SIMULADO: lo reemplaza el issue #24
def revocar_qr(sesion: Sesion, beneficiario_id: UUID, motivo: str) -> None:
    """Invalida el QR vigente sin borrarlo."""
    b = _visible(sesion, beneficiario_id)
    if not (motivo or "").strip():
        raise ValorInvalido("Revocar un QR exige un motivo.")
    if sesion.claims.rol not in _ROLES_QUE_EMITEN:
        raise Prohibido("Solo la entidad o el propio comerciante revocan un QR.")
    with simulacion.lock:
        version = simulacion.qr_version.get(b, 1)
        simulacion.qr_revocados[(b, version)] = motivo.strip()
    sesion.repo("identidad").auditar("qr.revocar", "beneficiario", b, {"version": version, "motivo": motivo.strip()})


# SIMULADO: lo reemplaza el issue #24
def estado_del_qr(sesion: Sesion, codigo: str) -> Literal["vigente", "revocado", "inexistente"]:
    """Distingue un QR vigente de uno revocado o reemplazado y de uno que no existe.

    Lo usa `entregas.confirmar_con_qr` para dar el error que corresponde. Las sesiones que
    no son de entregador solo conocen a los beneficiarios que ven: para ellas, el QR de
    uno que no ven es inexistente.
    """
    leido = _leer_qr(codigo or "")
    if leido is None:
        return "inexistente"
    b, version = leido
    if sesion.claims.rol != ROL_ENTREGADOR and obtener_beneficiario(sesion, b) is None:
        return "inexistente"
    with simulacion.lock:
        if simulacion.qr_version.get(b, 1) != version or (b, version) in simulacion.qr_revocados:
            return "revocado"
    return "vigente"


# SIMULADO: lo reemplaza el issue #24
def resolver_qr(sesion: Sesion, codigo: str) -> UUID | None:
    """Beneficiario al que pertenece un QR vigente, o None si no existe o fue revocado.

    Quien escanea suele ser un entregador, que no ve el padrón: la simulación no le
    exige ver al beneficiario, y `entregas.confirmar_con_qr` comprueba que sea el de
    SU entrega. Las demás sesiones sí deben poder ver al beneficiario.
    """
    if estado_del_qr(sesion, codigo) != "vigente":
        return None
    leido = _leer_qr(codigo)
    return None if leido is None else UUID(leido[0])


# ------------------------------------------------------------------ toma de registros ciudadanos
#
# Lo que un comerciante registra por su cuenta queda en la organización de registro ciudadano
# y ninguna entidad lo ve por defecto. Una entidad que ya conoce a la persona (la conciliación
# se lo señala como "posible duplicado" o "posible complemento", sin datos personales) lo
# "toma" para verlo completo. La toma deja quién, cuándo y por qué, y anularla le quita la
# vista; nada se borra. La política de la base es la que da y quita la vista: estas funciones
# solo ordenan el permiso y dejan la auditoría.


# SIMULADO: lo reemplaza el issue #12
def tomar_registro(sesion: Sesion, beneficiario_id: UUID, motivo: str) -> Fila:
    """Una entidad toma un registro ciudadano para ver los datos completos del beneficiario y su negocio.

    Solo una persona de la entidad (rol entidad o admin), identificada, y con un motivo: queda
    la toma (quién, cuándo, por qué) y un asiento de auditoría. Si el registro no existe o no
    es un registro ciudadano lanza `NoEncontrado`, sin distinguir los dos casos. Si la entidad
    ya lo tiene tomado lanza `Conflicto`. Desde ese momento `listar_beneficiarios` y
    `obtener_beneficiario` lo devuelven a la entidad, y a ninguna otra.

    La cuenta del comerciante pasa a la entidad: su membresía de comerciante en el registro
    ciudadano se anula ("tomado por <entidad>", con quién y cuándo) y se le crea una vigente en la
    entidad, así que la entidad puede emitirle el enlace de acceso (`emitir_enlace_de_acceso`).
    Si otra entidad lo tomó antes, la cuenta sigue siendo de esa y esta solo gana la vista.
    Anular la toma no devuelve la membresía.
    """
    c = sesion.claims
    if not c.opera_su_organizacion or c.usuario_id is None:
        raise Prohibido("Solo una persona que opera la entidad (entidad o admin), identificada, toma un registro ciudadano.")
    motivo = (motivo or "").strip()
    if not motivo:
        raise ValorInvalido("Tomar un registro exige un motivo: queda en la auditoría.")
    repo = sesion.repo("identidad")
    if any(t["beneficiario_id"] == str(beneficiario_id) for t in repo.listar("toma_registro")):
        raise Conflicto("La entidad ya tiene tomado ese registro.")
    try:
        toma = repo.insertar(
            "toma_registro",
            {"beneficiario_id": str(beneficiario_id), "tomado_por": str(c.usuario_id), "motivo": motivo},
        )
    except Prohibido:
        raise NoEncontrado("El registro no existe o no es un registro ciudadano.") from None
    membresia_movida = sesion_nucleo.tomar_membresia(sesion, beneficiario_id)
    repo.auditar(
        "registro.tomar", "beneficiario", beneficiario_id,
        {"toma_id": toma["id"], "organizacion_id": toma["organizacion_id"], "motivo": motivo,
         "membresia_movida": membresia_movida},
    )
    return toma


# SIMULADO: lo reemplaza el issue #12
def anular_toma(sesion: Sesion, toma_id: UUID, motivo: str) -> Fila:
    """Anula una toma de la entidad: deja de ver el registro. Marca anulado_en, anulado_por y anulado_motivo.

    La toma anulada no se borra ni se edita. Si no es de la entidad de la sesión lanza
    `NoEncontrado`; si ya estaba anulada, `Conflicto`; sin motivo, `ValorInvalido`.
    """
    c = sesion.claims
    if not c.opera_su_organizacion or c.usuario_id is None:
        raise Prohibido("Solo una persona que opera la entidad (entidad o admin), identificada, anula una toma.")
    repo = sesion.repo("identidad")
    try:
        anulada = repo.anular("toma_registro", toma_id, motivo)
    except RegistroAnulado:
        raise Conflicto("La toma ya estaba anulada.") from None
    repo.auditar(
        "registro.soltar", "beneficiario", anulada["beneficiario_id"],
        {"toma_id": anulada["id"], "motivo": anulada["anulado_motivo"]},
    )
    return anulada


# SIMULADO: lo reemplaza el issue #12
def listar_tomas(sesion: Sesion, *, incluir_anuladas: bool = False) -> list[Fila]:
    """Las tomas de la entidad de la sesión, vigentes o también anuladas."""
    return sesion.repo("identidad").listar("toma_registro", incluir_anuladas=incluir_anuladas)
