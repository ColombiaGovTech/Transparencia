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
import json
from collections.abc import Mapping
from typing import Any, Literal
from uuid import UUID, uuid4

from ...nucleo import eventos, seudonimo, simulacion
from ...nucleo import sesion as sesion_nucleo
from ...nucleo.claims import ROL_ADMIN, ROL_COMERCIANTE, ROL_ENTIDAD, ROL_ENTREGADOR
from ...nucleo.datos.protocolo import Conflicto, Fila, NoEncontrado, Prohibido, RegistroAnulado, Sesion, ValorInvalido
from ...nucleo.sesion import EnlaceEmitido, EnlaceNoEmitido

__all__ = ["EnlaceEmitido", "EnlaceNoEmitido"]

ISSUES = (12, 24)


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


# SIMULADO: lo reemplaza el issue #12
def crear_beneficiario(
    sesion: Sesion,
    *,
    tipo_documento: str,
    numero_documento: str,
    contacto: Mapping[str, str],
    usuario_id: UUID | None = None,
) -> Fila:
    """Registra un beneficiario en la organización de la sesión.

    Guarda el seudónimo del documento (`nucleo.seudonimo`) y el contacto cifrado con
    `campo="contacto_cifrado"`; el documento y el contacto nunca quedan en claro.
    Publica `BeneficiarioRegistrado` en la misma transacción. Si la organización ya tiene
    a esa persona, lanza `Conflicto`: un mismo documento es un solo beneficiario.

    Quien llama como comerciante se registra a sí mismo: el beneficiario queda con su
    `usuario_id` y en la organización de registro ciudadano (`sesion.organizacion_ciudadana()`),
    sin importar la organización de su sesión. Si pide a nombre de otro lanza `Prohibido`.
    """
    organizacion: str | None = None
    if sesion.claims.rol == ROL_COMERCIANTE:
        # Un comerciante se registra a sí mismo y queda en el registro ciudadano, no en el padrón
        # de ninguna entidad; ninguna lo ve hasta que una lo toma (`tomar_registro`).
        if sesion.claims.usuario_id is None or usuario_id not in (None, sesion.claims.usuario_id):
            raise Prohibido("Un comerciante solo registra su propia cuenta.")
        usuario_id = sesion.claims.usuario_id
        organizacion = sesion.organizacion_ciudadana()
        if organizacion is None:
            raise NoEncontrado("No existe la organización de registro ciudadano.")
    if buscar_beneficiario_por_documento(sesion, tipo_documento, numero_documento) is not None:
        raise Conflicto("Esa persona ya está en el padrón de la organización.")
    sello, version = seudonimo.seudonimo_documento(tipo_documento, numero_documento)
    id_fila = str(uuid4())
    cuerpo = json.dumps(dict(contacto), ensure_ascii=False, sort_keys=True)
    valores: dict[str, Any] = {
        "id": id_fila,
        "usuario_id": None if usuario_id is None else str(usuario_id),
        "seudonimo_documento": sello,
        "version_llave": version,
        "contacto_cifrado": seudonimo.cifrar_campo(
            cuerpo, tabla="beneficiario", campo="contacto_cifrado", id_fila=id_fila
        ),
    }
    if organizacion is not None:
        valores["organizacion_id"] = organizacion
    fila = sesion.repo("identidad").insertar("beneficiario", valores)
    if organizacion is not None:
        _dar_membresia_ciudadana(sesion, usuario_id, organizacion)
    eventos.publicar(
        eventos.BeneficiarioRegistrado(beneficiario_id=UUID(id_fila), organizacion_id=UUID(fila["organizacion_id"])),
        sesion,
    )
    return fila


def _dar_membresia_ciudadana(sesion: Sesion, usuario_id: UUID, ciudadana: str) -> None:
    """Membresía de comerciante en el registro ciudadano para quien se registra por su cuenta.

    Sin ella no tendría organización con la que iniciar sesión, y la entidad que lo tome no podría
    emitirle su enlace de acceso (`tomar_registro` la pasa a esa entidad). Quien ya tiene una
    membresía vigente, en la organización que sea, conserva esa. El nombre es genérico a propósito:
    el nombre de la persona va solo en su contacto cifrado.
    """
    repo = sesion.repo("identidad")
    if repo.listar("usuario_organizacion", filtros={"usuario_id": str(usuario_id)}):
        return
    repo.insertar("usuario_organizacion", {
        "usuario_id": str(usuario_id), "organizacion_id": ciudadana, "rol": "comerciante",
        "nombre_visible": "Comerciante del registro ciudadano",
    })


# SIMULADO: lo reemplaza el issue #12
def buscar_beneficiario_por_documento(
    sesion: Sesion, tipo_documento: str, numero_documento: str
) -> Fila | None:
    """Busca por seudónimo con cada versión de llave configurada (`seudonimos_candidatos`)."""
    repo = sesion.repo("identidad")
    for sello, _ in seudonimo.seudonimos_candidatos(tipo_documento, numero_documento):
        encontrados = repo.listar("beneficiario", filtros={"seudonimo_documento": sello})
        if encontrados:
            return encontrados[0]
    return None


# SIMULADO: lo reemplaza el issue #12
def listar_beneficiarios(sesion: Sesion) -> list[Fila]:
    """Padrón vigente de la organización de la sesión, el que su rol alcanza a ver.

    Para una entidad suma los registros ciudadanos que tiene tomados (`tomar_registro`) y
    ningún otro. Lo piden conciliación, puntaje y observatorio. Las filas traen el seudónimo del
    documento: quien las reciba no lo devuelve a la API (`esquema.proyectar` lo quita).
    """
    return sesion.repo("identidad").listar("beneficiario")


# SIMULADO: lo reemplaza el issue #12
def obtener_beneficiario(sesion: Sesion, beneficiario_id: UUID | str) -> Fila | None:
    """Un beneficiario, o None si no existe o la sesión no puede verlo."""
    try:
        return sesion.repo("identidad").obtener("beneficiario", beneficiario_id)
    except ValorInvalido:
        return None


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
