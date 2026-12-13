"""Beneficiarios: seudónimo del documento, contacto cifrado y aceptación del aviso (issue #12).

Lo usan otros módulos solo por `identidad.contrato`. Aquí viven las reglas de CA-14 a
CA-19 y CL-6:

- El documento no se guarda: solo su seudónimo HMAC con la versión de la llave (CA-15, CA-16).
- El contacto se guarda cifrado, atado a su fila y a su campo, y el teléfono además con su
  índice ciego, calculado con la llave `indice_ciego` (CA-17).
- Sin una versión publicada del aviso de tratamiento no se guarda nada, y cada registro deja su
  aceptación (versión y fecha) en la misma transacción (CA-19).
- Cada consulta del contacto descifrado queda en la auditoría sin copiar el dato (CA-14): el
  descifrado vive en un solo lugar, `nucleo.contacto`.
- Con varias versiones de la llave, cada seudónimo se compara con la versión que guarda, y si la
  persona vuelve a presentar su documento y la versión guardada es anterior, se recalcula (CL-6).

Las funciones devuelven la fila del repositorio, con el seudónimo y el contacto cifrado (convención
de `identidad.contrato`): quien las recibe no las devuelve a la API sin pasarlas por
`esquema.proyectar`, que quita las columnas sensibles.
"""

from __future__ import annotations

import json
import re
import secrets
from collections.abc import Mapping
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from ...nucleo import configuracion, eventos, seudonimo
from ...nucleo import contacto as nucleo_contacto
from ...nucleo import sesion as sesion_nucleo
from ...nucleo.claims import ROL_ADMIN, ROL_COMERCIANTE, ROL_CONSULTA, ROL_ENTIDAD, Claims
from ...nucleo.datos.protocolo import Conflicto, Fila, NoEncontrado, Prohibido, Sesion, ValorInvalido

# Quién descifra el contacto (matriz de acceso): el comerciante el suyo y la entidad el de su
# organización. El entregador no: ve solo el negocio y el apoyo de la entrega asignada.
ROLES_QUE_CONSULTAN_EL_CONTACTO = (ROL_COMERCIANTE, ROL_ENTIDAD, ROL_ADMIN, ROL_CONSULTA)

# De dónde salió la versión del aviso que quedó aceptada (va en la auditoría).
ORIGEN_INDICADA = "indicada"
ORIGEN_EN_EL_CONTACTO = "en_el_contacto"
ORIGEN_VIGENTE = "vigente_por_defecto"

# Número de solicitud (#108): código aleatorio, legible y no secuencial. Sin
# caracteres que se confunden al dictarlo (0/O, 1/I/L).
PREFIJO_SOLICITUD = "SOL"
ALFABETO_SOLICITUD = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
LONGITUD_SOLICITUD = 10
_SOLICITUD = re.compile(r"^SOL[0-9A-Z]{8,12}$")


def nuevo_numero_solicitud() -> str:
    """Genera un número de solicitud para una persona. No depende del orden ni del total."""
    cuerpo = "".join(secrets.choice(ALFABETO_SOLICITUD) for _ in range(LONGITUD_SOLICITUD))
    return PREFIJO_SOLICITUD + cuerpo


def normalizar_numero_solicitud(texto: str) -> str | None:
    """Acepta el número con o sin guiones y con o sin el prefijo SOL; None si no tiene forma."""
    limpio = re.sub(r"[^A-Z0-9]", "", str(texto or "").upper())
    if not limpio.startswith(PREFIJO_SOLICITUD):
        limpio = PREFIJO_SOLICITUD + limpio
    return limpio if _SOLICITUD.fullmatch(limpio) else None


def formatear_numero_solicitud(numero: str) -> str:
    """Forma legible para mostrar: SOL-XXXXX-XXXXX (o grupos de cuatro si es más corto)."""
    cuerpo = numero.removeprefix(PREFIJO_SOLICITUD)
    if len(cuerpo) == 10:
        return f"{PREFIJO_SOLICITUD}-{cuerpo[:5]}-{cuerpo[5:]}"
    if len(cuerpo) == 8:
        return f"{PREFIJO_SOLICITUD}-{cuerpo[:4]}-{cuerpo[4:]}"
    return numero


class AvisoNoAceptado(ValorInvalido):
    """No hay una aceptación válida del aviso de tratamiento: no se guardó nada."""


class TelefonoAmbiguo(Conflicto):
    """Más de un beneficiario comparte ese teléfono: quien llama debe pedir otro dato, no adivinar."""


class DocumentoNoValido(ValorInvalido, seudonimo.DocumentoInvalido):
    """Documento mal formado. Es `ValorInvalido` para el contrato y sigue siendo `seudonimo.DocumentoInvalido`
    para quien ya lo atrapaba (el registro por web y por chat devuelve el error junto al campo)."""


def _valor_invalido(exc: ValueError) -> ValorInvalido:
    if isinstance(exc, ValorInvalido):
        return exc
    if isinstance(exc, seudonimo.DocumentoInvalido):
        return DocumentoNoValido(str(exc))
    return ValorInvalido(str(exc))


def _instante(valor: str) -> datetime:
    return datetime.fromisoformat(valor)


# --------------------------------------------------------------------- aviso

def aviso_vigente(sesion: Sesion) -> Fila:
    """La versión del aviso que se le muestra hoy a quien se registra: la publicada más reciente."""
    ahora = sesion.reloj()
    publicadas = [
        f for f in sesion.repo("identidad").listar("aviso_tratamiento")
        if _instante(f["vigente_desde"]) <= ahora
    ]
    if not publicadas:
        raise AvisoNoAceptado("No hay una versión publicada del aviso de tratamiento de datos.")
    return max(publicadas, key=lambda f: _instante(f["vigente_desde"]))


def _aviso_aceptable(sesion: Sesion, version: object) -> Fila:
    """La versión indicada, si está publicada y vigente. Una versión anterior sigue siendo válida:
    es la que la persona vio en pantalla."""
    if not isinstance(version, str) or not version.strip():
        raise AvisoNoAceptado("El registro exige aceptar el aviso de tratamiento de datos.")
    fila = sesion.repo("identidad").obtener("aviso_tratamiento", version)
    if fila is None or fila["anulado_en"] is not None or _instante(fila["vigente_desde"]) > sesion.reloj():
        raise AvisoNoAceptado(f"La versión {version!r} del aviso de tratamiento no está publicada.")
    return fila


def _aviso_que_se_acepta(sesion: Sesion, aviso_version: str | None, contacto: Mapping[str, Any]) -> tuple[Fila, str]:
    """La versión aceptada y de dónde se tomó: la indicada, la que trae el contacto o la vigente.

    Una versión indicada que no está publicada, o vacía, no se sustituye por la vigente: es un error.
    """
    if aviso_version is not None:
        return _aviso_aceptable(sesion, aviso_version), ORIGEN_INDICADA
    en_el_contacto = contacto.get("aviso_version")
    if en_el_contacto is not None:
        return _aviso_aceptable(sesion, en_el_contacto), ORIGEN_EN_EL_CONTACTO
    return aviso_vigente(sesion), ORIGEN_VIGENTE


# ------------------------------------------------------------ crear y buscar

def _candidatos_del_documento(tipo_documento: str, numero_documento: str) -> list[tuple[bytes, int]]:
    try:
        return seudonimo.seudonimos_candidatos(tipo_documento, numero_documento)
    except ValueError as exc:  # DocumentoInvalido
        raise _valor_invalido(exc) from exc


def _coincidencias_por_documento(sesion: Sesion, candidatos: list[tuple[bytes, int]]) -> list[tuple[Fila, int]]:
    """Beneficiarios vigentes que la sesión ve y cuyo seudónimo coincide con el de SU versión de llave.

    Sin el padrón de otra entidad que le haya concedido su lectura (CA-26): esa lectura no hace que una
    persona de ese padrón cuente como ya registrada aquí ni que una búsqueda la encuentre.
    """
    repo = sesion.repo("identidad")
    encontradas: list[tuple[Fila, int]] = []
    for valor, version in candidatos:
        for fila in repo.listar("beneficiario", filtros={"seudonimo_documento": valor, "version_llave": version}):
            if not sesion_nucleo.solo_por_concesion(sesion, fila):
                encontradas.append((fila, version))
    return encontradas


def _cifrar_contacto(contacto: Mapping[str, Any], beneficiario_id: UUID) -> bytes | None:
    if not contacto:
        return None
    try:
        cuerpo = json.dumps(dict(contacto), ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        raise ValorInvalido("El contacto debe ser un objeto con valores de texto.") from None
    return seudonimo.cifrar_campo(cuerpo, tabla="beneficiario", campo="contacto_cifrado", id_fila=beneficiario_id)


def _organizacion_del_registro(sesion: Sesion, usuario_id: UUID | None) -> tuple[str | None, UUID | None]:
    """A qué organización entra el registro y de quién es la cuenta.

    Un comerciante se registra a sí mismo y queda en el registro ciudadano, no en el padrón de ninguna
    entidad: ninguna lo ve hasta que una lo toma (`tomar_registro`). Cualquier otra sesión registra en
    la organización de sus claims.
    """
    claims = sesion.claims
    if claims.rol != ROL_COMERCIANTE:
        return (None if claims.organizacion_id is None else str(claims.organizacion_id)), usuario_id
    if claims.usuario_id is None or usuario_id not in (None, claims.usuario_id):
        raise Prohibido("Un comerciante solo registra su propia cuenta.")
    ciudadana = sesion.organizacion_ciudadana()
    if ciudadana is None:
        raise NoEncontrado("No existe la organización de registro ciudadano.")
    return ciudadana, claims.usuario_id


def crear_beneficiario(
    sesion: Sesion,
    *,
    tipo_documento: str,
    numero_documento: str,
    contacto: Mapping[str, Any],
    usuario_id: UUID | None = None,
    aviso_version: str | None = None,
) -> Fila:
    """Registra un beneficiario con la aceptación del aviso de tratamiento de datos (CA-19).

    La versión aceptada es `aviso_version`; si no se indica, `contacto["aviso_version"]` (así la manda el
    registro web); y si tampoco está, la vigente: quien llama afirma que la persona aceptó el texto que
    se le mostró, y la auditoría deja el origen. Una versión indicada que no está publicada, o vacía, es
    `AvisoNoAceptado` y no se guarda nada. Sin ninguna versión publicada tampoco.

    En la misma transacción: guarda el seudónimo del documento con la versión de su llave, el contacto
    cifrado (atado a la fila y al campo) con el índice ciego del teléfono, la aceptación (versión y
    fecha), un evento de auditoría y publica `BeneficiarioRegistrado`: quien llama no lo publica de
    nuevo. Si algo falla, nada queda a medias.

    Un comerciante se registra a sí mismo y queda en la organización de registro ciudadano, con su
    membresía de comerciante allí; pedir a nombre de otro es `Prohibido`. Cualquier otra sesión registra
    en su organización, si la opera. Si la organización ya tiene a esa persona lanza `Conflicto`, también
    ante dos registros simultáneos (índice único). Devuelve la fila del repositorio.
    """
    organizacion, usuario_id = _organizacion_del_registro(sesion, usuario_id)
    aviso, origen = _aviso_que_se_acepta(sesion, aviso_version, contacto)
    candidatos = _candidatos_del_documento(tipo_documento, numero_documento)
    if organizacion is not None and any(
        f["organizacion_id"] == organizacion for f, _ in _coincidencias_por_documento(sesion, candidatos)
    ):
        raise Conflicto("Esa persona ya está en el padrón de la organización.")
    try:
        documento, version_llave = seudonimo.seudonimo_documento(tipo_documento, numero_documento)
        telefono = contacto.get("telefono")
        indice = seudonimo.indice_ciego("telefono", str(telefono)) if telefono else None
    except ValueError as exc:  # DocumentoInvalido, ContactoInvalido
        raise _valor_invalido(exc) from exc

    nuevo_id = uuid4()
    valores: dict[str, Any] = {
        "id": str(nuevo_id),
        "usuario_id": None if usuario_id is None else str(usuario_id),
        "seudonimo_documento": documento,
        "version_llave": version_llave,
        "numero_solicitud": nuevo_numero_solicitud(),
        "contacto_cifrado": _cifrar_contacto(contacto, nuevo_id),
        "telefono_indice_ciego": None if indice is None else indice[0],
        "telefono_version_indice": None if indice is None else indice[1],
    }
    if organizacion is not None:
        valores["organizacion_id"] = organizacion
    repo = sesion.repo("identidad")
    beneficiario = repo.insertar("beneficiario", valores)
    # La aceptación va en la organización del beneficiario, no en la de la sesión: un comerciante
    # que se registra por su cuenta no tiene organización en sus claims.
    repo.insertar("aceptacion_aviso", {
        "organizacion_id": beneficiario["organizacion_id"],
        "beneficiario_id": beneficiario["id"],
        "aviso_version": aviso["version"],
        "aceptado_en": sesion.reloj(),
    })
    if sesion.claims.rol == ROL_COMERCIANTE:
        _dar_membresia_ciudadana(sesion, usuario_id, beneficiario["organizacion_id"])
    repo.auditar("aviso.aceptado", "beneficiario", beneficiario["id"], {
        "aviso_version": aviso["version"], "hash_contenido": aviso["hash_contenido"], "origen": origen,
    })
    eventos.publicar(
        eventos.BeneficiarioRegistrado(
            beneficiario_id=nuevo_id, organizacion_id=UUID(beneficiario["organizacion_id"])
        ),
        sesion,
    )
    return beneficiario


def _dar_membresia_ciudadana(sesion: Sesion, usuario_id: UUID | None, ciudadana: str) -> None:
    """Membresía de comerciante en el registro ciudadano para quien se registra por su cuenta.

    Sin ella no tendría organización con la que iniciar sesión, y la entidad que lo tome no podría
    emitirle su enlace de acceso (`tomar_registro` la pasa a esa entidad). Quien ya tiene una
    membresía vigente, en la organización que sea, conserva esa. El nombre es genérico a propósito:
    el nombre de la persona va solo en su contacto cifrado.
    """
    if usuario_id is None:
        return
    repo = sesion.repo("identidad")
    if repo.listar("usuario_organizacion", filtros={"usuario_id": str(usuario_id)}):
        return
    repo.insertar("usuario_organizacion", {
        "usuario_id": str(usuario_id), "organizacion_id": ciudadana, "rol": "comerciante",
        "nombre_visible": "Comerciante del registro ciudadano",
    })


def existe_en_registro_ciudadano(sesion: Sesion, tipo_documento: str, numero_documento: str) -> bool:
    """True si el documento ya está en el registro ciudadano, sin importar quién pregunta.

    La comprobación la hace la capa de datos sin depender de los claims: un comerciante que
    empieza una conversación nueva no puede ver el registro de otra persona, pero el documento
    sigue siendo el mismo. Responde solo sí o no y no revela la fila existente.
    """
    candidatos = _candidatos_del_documento(tipo_documento, numero_documento)
    return sesion.existe_beneficiario_ciudadano([valor for valor, _ in candidatos])


def buscar_beneficiario_por_documento(
    sesion: Sesion, tipo_documento: str, numero_documento: str
) -> Fila | None:
    """Beneficiario vigente de ese documento que la sesión puede ver, o None.

    Compara el seudónimo de cada versión de llave configurada contra los beneficiarios que guardan
    esa misma versión (CL-6). Si hay varios que la sesión ve (su padrón y un registro ciudadano que
    tomó), devuelve primero el de su organización, y entre los de una misma organización el de la llave
    activa. Si el elegido guarda una versión ANTERIOR a la activa y quien busca puede escribirlo (quien
    opera su organización, o el propio comerciante), recalcula el seudónimo con la llave activa: la
    persona acaba de presentar su documento, que es el único momento en que se puede. Nunca baja la
    versión de una fila: si la configuración vuelve a una llave anterior, la fila se deja como está.
    Quien solo lee, o ve un registro ajeno, lo encuentra igual pero no lo actualiza.
    """
    candidatos = _candidatos_del_documento(tipo_documento, numero_documento)
    coincidencias = _coincidencias_por_documento(sesion, candidatos)
    if not coincidencias:
        return None
    activa = configuracion.llaves("seudonimo")[0]
    propia = None if sesion.claims.organizacion_id is None else str(sesion.claims.organizacion_id)
    fila, version = min(coincidencias, key=lambda c: (c[0]["organizacion_id"] != propia, c[1] != activa))
    if version < activa:
        fila = _recalcular_con_la_llave_activa(sesion, fila, tipo_documento, numero_documento)
    return fila


def _puede_recalcular(claims: Claims, fila: Fila) -> bool:
    if claims.opera_su_organizacion and fila["organizacion_id"] == str(claims.organizacion_id):
        return True
    return claims.rol == ROL_COMERCIANTE and claims.usuario_id is not None and fila["usuario_id"] == str(claims.usuario_id)


def _recalcular_con_la_llave_activa(sesion: Sesion, fila: Fila, tipo: str, numero: str) -> Fila:
    if not _puede_recalcular(sesion.claims, fila):
        return fila
    nuevo, version = seudonimo.seudonimo_documento(tipo, numero)
    repo = sesion.repo("identidad")
    try:
        actualizada = repo.actualizar("beneficiario", fila["id"], {"seudonimo_documento": nuevo, "version_llave": version})
    except Prohibido:
        return fila
    repo.auditar("beneficiario.seudonimo_recalculado", "beneficiario", fila["id"], {
        "version_anterior": fila["version_llave"], "version_nueva": version,
    })
    return actualizada


def buscar_beneficiario_por_telefono(sesion: Sesion, telefono: str) -> Fila | None:
    """Beneficiario vigente con ese teléfono que la sesión puede ver, sin descifrar ningún contacto.

    Usa el índice ciego con cada versión de la llave `indice_ciego`, comparado con la versión que guarda
    cada fila, igual que el documento. Si la sesión ve varios beneficiarios con ese teléfono, prefiere
    los de su organización; si aun así quedan dos o más lanza `TelefonoAmbiguo` en vez de escoger uno:
    quien llama (por ejemplo, el canal conversacional) pide otro dato, como el documento.
    """
    try:
        candidatos = seudonimo.indices_ciegos_candidatos("telefono", telefono)
    except ValueError as exc:
        raise _valor_invalido(exc) from exc
    repo = sesion.repo("identidad")
    encontradas: list[Fila] = []
    for valor, version in candidatos:
        encontradas += [
            f for f in repo.listar(
                "beneficiario", filtros={"telefono_indice_ciego": valor, "telefono_version_indice": version}
            )
            if not sesion_nucleo.solo_por_concesion(sesion, f)  # el padrón concedido no se busca por teléfono
        ]
    propia = None if sesion.claims.organizacion_id is None else str(sesion.claims.organizacion_id)
    encontradas = [f for f in encontradas if f["organizacion_id"] == propia] or encontradas
    if len(encontradas) > 1:
        raise TelefonoAmbiguo("Más de un beneficiario tiene ese teléfono: se necesita otro dato para identificarlo.")
    return encontradas[0] if encontradas else None


# ------------------------------------------------------------------- contacto

def consultar_contacto(sesion: Sesion, beneficiario_id: UUID | str) -> dict[str, Any]:
    """El contacto descifrado de un beneficiario, solo para quien la matriz de acceso lo permite.

    El comerciante obtiene el suyo; el operador, el administrador y la consulta de una organización,
    el de sus beneficiarios y, mientras dure una concesión de lectura (CA-26), el del padrón concedido
    (con motivo `concesion` en la bitácora); el entregador y quien no tiene sesión, nada (`Prohibido`). Un beneficiario
    que no existe, que es de otra organización, que es de otro comerciante o que fue anulado dan la
    misma respuesta (`NoEncontrado`), para no revelar qué existe (CL-5): anular cierra el acceso a los
    datos personales, y la fila anulada sigue guardada para la auditoría.

    Antes de devolver el dato deja en la auditoría quién consultó, qué beneficiario (por su
    identificador interno) y qué campos, sin copiar el contenido (CA-14). Si no se puede escribir la
    entrada, no se devuelve nada (CL-3). Lanza `CifradoInvalido` si el texto cifrado no corresponde
    a esa fila (por ejemplo, copiado desde otra persona).
    """
    if sesion.claims.rol not in ROLES_QUE_CONSULTAN_EL_CONTACTO:
        raise Prohibido("Este rol no consulta datos de contacto.")
    try:
        fila = sesion.repo("identidad").obtener("beneficiario", beneficiario_id)
    except ValorInvalido:
        fila = None
    if fila is None or fila["anulado_en"] is not None:
        raise NoEncontrado("El beneficiario no existe o no es visible para esta sesión.")
    # El padrón que otra entidad concedió (CA-26) se lee con su propio motivo, para distinguirlo en la bitácora.
    motivo = "concesion" if sesion_nucleo.solo_por_concesion(sesion, fila) else "consulta"
    return nucleo_contacto.leer_contacto(sesion, fila, motivo=motivo)
