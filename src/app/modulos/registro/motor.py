"""Motor único de registro del comerciante (issue [05] #13).

Sin dependencia de HTTP: la validación, normalización, idempotencia y creación
transaccional viven aquí para que el formulario web sin JS, el chat web (#23)
y WhatsApp produzcan exactamente el mismo registro.
"""

from __future__ import annotations

import base64
import re
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from typing import Any, Literal
from uuid import UUID, uuid4

from ..identidad import contrato as identidad_contrato
from ...nucleo import credenciales, eventos, seudonimo
from ...nucleo import datos as capa_datos
from ...nucleo.claims import ROL_COMERCIANTE, SIN_CLAIMS, Claims
from ...nucleo.datos.protocolo import Conflicto, ErrorDeDatos, Fila, Sesion
from . import catalogos, seguridad
from .contrato import emitir_qr_al_registrar, registrar_negocio

MAX_NOMBRE = 100
MAX_NEGOCIO = 100
MAX_DIRECCION = 150
MAX_DETALLE_LIBRE = 500

MENSAJE_DOCUMENTO_EXISTENTE = (
    "Ya existe un registro con ese documento. Si es suyo, puede entrar con su teléfono y su clave, "
    "o consultar su apoyo con su número de solicitud."
)
MENSAJE_ERROR_PERSISTENCIA = (
    "No pudimos guardar su registro en este momento. Sus respuestas siguen aquí, menos la clave. "
    "Intente de nuevo en unos minutos."
)

MENSAJE_DOCUMENTO_REQUERIDO = (
    "Nos falta su documento de identidad para guardar el registro. Escríbalo y vuelva a confirmar."
)


class ErrorPersistenciaRegistro(RuntimeError):
    """Fallo al guardar el registro en la capa de datos o contratos externos."""


class DocumentoYaRegistrado(Exception):
    """La capa de datos rechazó la persona por duplicada. Se lanza dentro de la transacción: nada se guarda."""


@dataclass(frozen=True, slots=True)
class BorradorRegistro:
    """Entrada cruda de un registro desde cualquier canal (web o chat)."""

    nombre: str = ""
    nombre_negocio: str = ""
    ciudad: str = ""
    barrio: str = ""
    direccion: str = ""
    afectaciones: tuple[str, ...] = ()
    telefono: str = ""
    clave: str = ""
    clave_confirmacion: str = ""
    necesidades: tuple[str, ...] = ()
    detalle_libre: str = ""
    tipo_documento: str = ""
    numero_documento: str = ""
    acepta_tratamiento: bool = False
    clave_idempotencia: str = ""
    # Punto GeoJSON puntual opcional (chat web / WhatsApp); si viene, prevalece sobre el barrio.
    ubicacion_puntual: dict[str, Any] | None = None
    # Hash ya calculado de la clave cuando viene sellada desde el resumen web.
    clave_hash_precalculada: str | None = None


@dataclass(frozen=True, slots=True)
class DatosValidados:
    """Datos limpios y normalizados. Ningún campo opcional vacío se inventa (CA-9)."""

    nombre: str
    nombre_negocio: str
    ciudad: str
    barrio_codigo: str
    barrio_nombre: str
    direccion: str
    afectaciones: tuple[str, ...]
    telefono_normalizado: str
    clave_hash: str
    necesidades: tuple[str, ...]
    detalle_libre: str | None
    tipo_documento: str | None
    numero_documento: str | None
    ubicacion_para_zona: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ResultadoValidacion:
    datos: DatosValidados | None
    errores: dict[str, str] = field(default_factory=dict)

    @property
    def valido(self) -> bool:
        return self.datos is not None and not self.errores


@dataclass(frozen=True, slots=True)
class ResultadoConfirmacion:
    estado: Literal["creado", "duplicado_idempotente", "documento_existente"]
    mensaje: str
    beneficiario_id: str | None = None
    negocio_id: str | None = None
    zona_codigo: str | None = None
    numero_solicitud: str | None = None
    qr_codigo: str | None = None
    aviso_version: str = catalogos.AVISO_TRATAMIENTO_VERSION
    datos: DatosValidados | None = None


@dataclass(frozen=True, slots=True)
class AdaptadoresRegistro:
    """Funciones externas por contrato; permite inyectar dobles en pruebas sin tocar otros carriles."""

    buscar_por_documento: Callable[[Sesion, str, str], Fila | None] = (
        identidad_contrato.buscar_beneficiario_por_documento
    )
    # Comprueba el registro ciudadano sin depender de lo que la sesión puede ver: una
    # conversación nueva de Telegram no ve el registro anterior, pero el documento es el mismo.
    existe_en_registro_ciudadano: Callable[[Sesion, str, str], bool] = (
        identidad_contrato.existe_beneficiario_ciudadano_por_documento
    )
    crear_beneficiario: Callable[..., Fila] = identidad_contrato.crear_beneficiario
    # El QR real (#24): lo emite el comerciante que se registra; si registra otra persona, None.
    emitir_qr: Callable[[Sesion, UUID], str | None] = emitir_qr_al_registrar
    registrar_negocio_fn: Callable[..., Fila] = registrar_negocio


class RegistroIdempotencia:
    """Confirmaciones completadas por clave de idempotencia, con vencimiento y sin datos personales.

    Guarda solo lo que hace falta para repetir la respuesta (identificadores, zona y QR): nunca
    el nombre, el teléfono, el documento ni el hash de la clave (`datos` queda en None). Cada
    entrada vence a los `ttl_segundos` y la memoria no pasa de `maximo` entradas.
    """

    def __init__(
        self,
        ttl_segundos: float = seguridad.TTL_CONFIRMACION_SEGUNDOS,
        *,
        maximo: int = 5000,
        reloj: Callable[[], float] = time.monotonic,
    ) -> None:
        self._memoria: seguridad.MemoriaConVencimiento[ResultadoConfirmacion] = seguridad.MemoriaConVencimiento(
            ttl_segundos, maximo=maximo, reloj=reloj
        )
        self._lock = threading.Lock()
        self._candados: dict[str, list[Any]] = {}

    def obtener(self, clave: str) -> ResultadoConfirmacion | None:
        if not clave:
            return None
        return self._memoria.obtener(clave)

    def guardar(self, clave: str, resultado: ResultadoConfirmacion) -> None:
        if not clave:
            return
        self._memoria.guardar(clave, replace(resultado, datos=None))

    def olvidar(self, clave: str) -> None:
        """Quita el resultado de una confirmación que no llegó a confirmarse en la base."""
        if clave:
            self._memoria.quitar(clave)

    def limpiar(self) -> None:
        self._memoria.limpiar()

    def __len__(self) -> int:
        return len(self._memoria)

    @contextmanager
    def exclusivo(self, clave: str) -> Iterator[None]:
        """Una sola confirmación a la vez por clave: un doble envío espera y recibe el resultado del primero."""
        if not clave:
            yield
            return
        with self._lock:
            candado = self._candados.setdefault(clave, [threading.Lock(), 0])
            candado[1] += 1
        candado[0].acquire()
        try:
            yield
        finally:
            candado[0].release()
            with self._lock:
                candado[1] -= 1
                if candado[1] == 0:
                    self._candados.pop(clave, None)


IDEMPOTENCIA_DEFECTO = RegistroIdempotencia()


# ----------------------------------------------------------- normalización y seguridad

def normalizar_telefono(valor: str) -> str:
    """Normaliza un celular colombiano (10 dígitos empezando por 3) a `+57XXXXXXXXXX` (CL-6)."""
    crudo = (valor or "").strip()
    if not crudo:
        raise ValueError("El teléfono es obligatorio.")
    limpio = re.sub(r"[\s\-().]", "", crudo)
    if limpio.startswith("+"):
        limpio = limpio[1:]
    elif limpio.startswith("00"):
        limpio = limpio[2:]
    if not limpio.isdigit():
        raise ValueError("Ingrese un celular colombiano válido de 10 dígitos (empieza por 3).")
    if len(limpio) == 12 and limpio.startswith("57"):
        limpio = limpio[2:]
    if len(limpio) != 10 or not limpio.startswith("3"):
        raise ValueError("Ingrese un celular colombiano válido de 10 dígitos (empieza por 3).")
    return f"+57{limpio}"


def indice_ciego_telefono(telefono_normalizado: str) -> tuple[str, int]:
    """Índice ciego del teléfono (base64) y la versión de llave, con el mismo cálculo que usa el inicio de sesión.

    Es el que `nucleo.seudonimo.indice_ciego("telefono", ...)` entrega: así la cuenta que se cree con este
    registro se encuentra por el teléfono sin volver a calcular nada con otra llave.
    """
    indice, version = seudonimo.indice_ciego("telefono", telefono_normalizado)
    return base64.b64encode(indice).decode("ascii"), version


def validar_clave(clave: str, confirmacion: str) -> str | None:
    """Clave de 6 dígitos con la regla de `nucleo.credenciales` (sin iguales ni seguidos) y coincidente (CL-9)."""
    if not clave:
        return "La clave de acceso de 6 dígitos es obligatoria."
    try:
        credenciales.validar_clave_comerciante(clave)
    except credenciales.ClaveInvalida as exc:
        return str(exc)
    if clave != confirmacion:
        return "La confirmación de la clave no coincide."
    return None


def hashear_clave(clave: str) -> str:
    """Hash scrypt de `nucleo.credenciales` (con la pimienta de la llave de sesión); nunca guarda la clave (CA-13)."""
    return credenciales.hash_clave(clave)


def verificar_clave(clave: str, clave_hash: str) -> bool:
    """Comprueba una clave de 6 dígitos contra su hash de `nucleo.credenciales`."""
    return credenciales.verificar_clave(clave, clave_hash)


# ----------------------------------------------------------------------- validación

def _deduplicar_orden(valores: Sequence[str]) -> tuple[str, ...]:
    vistos: list[str] = []
    for item in valores:
        limpio = str(item).strip()
        if limpio and limpio not in vistos:
            vistos.append(limpio)
    return tuple(vistos)


def validar_borrador(borrador: BorradorRegistro, *, exigir_clave: bool = True) -> ResultadoValidacion:
    """Valida todos los campos del registro sin depender de HTTP (CA-6, CA-9, CA-12, CL-4..CL-9).

    `exigir_clave=False` es para el canal conversacional: quien se registra por WhatsApp crea
    su clave después, con el enlace de un solo uso (ADR 0004). Si trae clave, se valida igual.
    """
    errores: dict[str, str] = {}

    nombre = (borrador.nombre or "").strip()
    if not nombre:
        errores["nombre"] = "El nombre completo es obligatorio."
    elif len(nombre) > MAX_NOMBRE:
        errores["nombre"] = f"El nombre no puede superar {MAX_NOMBRE} caracteres."

    nombre_negocio = (borrador.nombre_negocio or "").strip()
    if not nombre_negocio:
        errores["nombre_negocio"] = "El nombre del negocio es obligatorio."
    elif len(nombre_negocio) > MAX_NEGOCIO:
        errores["nombre_negocio"] = f"El nombre del negocio no puede superar {MAX_NEGOCIO} caracteres."

    ciudad = (borrador.ciudad or "").strip()
    if not ciudad:
        errores["ciudad"] = "La ciudad es obligatoria."
    elif ciudad not in catalogos.CIUDADES:
        errores["ciudad"] = "Ciudad inválida. Elija Cali, Pereira o Manizales."

    barrio_codigo = (borrador.barrio or "").strip()
    barrio_obj: catalogos.Barrio | None = None
    if not barrio_codigo:
        errores["barrio"] = "El barrio es obligatorio."
    elif ciudad in catalogos.CIUDADES:
        barrio_obj = catalogos.obtener_barrio(ciudad, barrio_codigo)
        if barrio_obj is None:
            errores["barrio"] = f"El barrio seleccionado no corresponde a {ciudad}."

    direccion = (borrador.direccion or "").strip()
    if not direccion:
        errores["direccion"] = "La dirección del negocio es obligatoria."
    elif len(direccion) > MAX_DIRECCION:
        errores["direccion"] = f"La dirección no puede superar {MAX_DIRECCION} caracteres."

    afectaciones = _deduplicar_orden(borrador.afectaciones)
    if not afectaciones:
        errores["afectaciones"] = "Seleccione al menos una afectación."
    elif any(a not in catalogos.AFECTACIONES_POR_CODIGO for a in afectaciones):
        errores["afectaciones"] = "Alguna de las afectaciones seleccionadas no es válida."

    necesidades = _deduplicar_orden(borrador.necesidades)
    if any(n not in catalogos.NECESIDADES_POR_CODIGO for n in necesidades):
        errores["necesidades"] = "Alguna de las necesidades seleccionadas no es válida."

    detalle_crudo = (borrador.detalle_libre or "").strip()
    detalle_libre: str | None = detalle_crudo if detalle_crudo else None
    if detalle_libre is not None and len(detalle_libre) > MAX_DETALLE_LIBRE:
        errores["detalle_libre"] = f"El detalle adicional no puede superar {MAX_DETALLE_LIBRE} caracteres."

    telefono_norm = ""
    try:
        telefono_norm = normalizar_telefono(borrador.telefono)
    except ValueError as exc:
        errores["telefono"] = str(exc)

    tipo_crudo = (borrador.tipo_documento or "").strip()
    num_crudo = (borrador.numero_documento or "").strip()
    tipo_doc: str | None = None
    num_doc: str | None = None
    if tipo_crudo or num_crudo:
        if not tipo_crudo:
            errores["tipo_documento"] = "Seleccione el tipo de documento."
        if not num_crudo:
            errores["numero_documento"] = "Ingrese el número de documento."
        if tipo_crudo and num_crudo:
            try:
                tipo_norm = seudonimo.normalizar_tipo(tipo_crudo)
                if tipo_norm not in catalogos.CODIGOS_TIPO_DOCUMENTO:
                    errores["tipo_documento"] = "Tipo de documento inválido."
                else:
                    tipo_doc = tipo_norm
            except seudonimo.DocumentoInvalido as exc:
                errores["tipo_documento"] = str(exc)
            try:
                num_doc = seudonimo.normalizar_numero(num_crudo)
            except seudonimo.DocumentoInvalido as exc:
                errores["numero_documento"] = str(exc)

    clave_hash = ""
    hashear_al_final = False
    if borrador.clave_hash_precalculada:
        if borrador.clave_hash_precalculada.startswith("scrypt$"):
            clave_hash = borrador.clave_hash_precalculada
        else:
            errores["clave"] = "Debe ingresar nuevamente su clave de acceso."
    elif not exigir_clave and not borrador.clave and not borrador.clave_confirmacion:
        clave_hash = ""  # sin clave todavía: la crea con el enlace de acceso
    else:
        error_clave = validar_clave(borrador.clave, borrador.clave_confirmacion)
        if error_clave is not None:
            errores["clave"] = error_clave
        else:
            hashear_al_final = True

    if errores or barrio_obj is None:
        return ResultadoValidacion(datos=None, errores=errores)
    if hashear_al_final:
        # El scrypt es lo más caro del registro: solo se paga cuando todo lo demás ya es válido.
        clave_hash = hashear_clave(borrador.clave)

    ubicacion = borrador.ubicacion_puntual if borrador.ubicacion_puntual is not None else barrio_obj.punto_geojson
    return ResultadoValidacion(
        datos=DatosValidados(
            nombre=nombre,
            nombre_negocio=nombre_negocio,
            ciudad=ciudad,
            barrio_codigo=barrio_obj.codigo,
            barrio_nombre=barrio_obj.nombre,
            direccion=direccion,
            afectaciones=afectaciones,
            telefono_normalizado=telefono_norm,
            clave_hash=clave_hash,
            necesidades=necesidades,
            detalle_libre=detalle_libre,
            tipo_documento=tipo_doc,
            numero_documento=num_doc,
            ubicacion_para_zona=ubicacion,
        ),
        errores={},
    )


# ----------------------------------------------------------- confirmación transaccional

def _actividad_para_negocio(datos: DatosValidados) -> str | None:
    """Resumen breve de afectaciones/necesidades declaradas sin inventar valores vacíos."""
    partes = [catalogos.AFECTACIONES_POR_CODIGO[a] for a in datos.afectaciones]
    if datos.necesidades:
        partes.extend(catalogos.NECESIDADES_POR_CODIGO[n] for n in datos.necesidades)
    return "; ".join(partes) if partes else None


def claims_de_registro_propio() -> Claims:
    """La identidad de quien se registra por su cuenta, que aún no tiene sesión.

    La fija el servidor, nunca el cliente: una persona nueva (identificador aleatorio) con rol de
    comerciante en la organización de registro ciudadano. Con ella el contrato de identidad deja
    su beneficiario, su membresía y su negocio en esa organización, y ninguna entidad los ve hasta
    que una los toma. No hay cuenta ni sesión todavía (ver docs/flujos/a-registro.md).
    """
    with capa_datos.sesion(SIN_CLAIMS) as s:
        ciudadana = s.organizacion_ciudadana()
    if ciudadana is None:
        raise ErrorPersistenciaRegistro(MENSAJE_ERROR_PERSISTENCIA)
    return Claims(usuario_id=uuid4(), organizacion_id=UUID(ciudadana), rol=ROL_COMERCIANTE)


def confirmar_registro(
    sesion: Sesion,
    borrador: BorradorRegistro,
    *,
    adaptadores: AdaptadoresRegistro | None = None,
    idempotencia: RegistroIdempotencia | None = None,
    exigir_clave: bool = True,
) -> tuple[ResultadoConfirmacion | None, dict[str, str]]:
    """Valida, verifica aviso e idempotencia y crea el registro completo en una sola transacción.

    Devuelve `(resultado, errores)`. Si hay errores de validación o falta aceptar el aviso,
    devuelve `(None, errores)` sin tocar la base (CA-5, CA-7, CL-2). Dos confirmaciones con la
    misma clave de idempotencia a la vez se ordenan: la segunda recibe el resultado de la primera.
    """
    validacion = validar_borrador(borrador, exigir_clave=exigir_clave)
    errores = dict(validacion.errores)
    if not borrador.acepta_tratamiento:
        errores["acepta_tratamiento"] = "Debe aceptar el aviso de tratamiento de datos para confirmar."
    if errores or validacion.datos is None:
        return None, errores

    almacen_idem = IDEMPOTENCIA_DEFECTO if idempotencia is None else idempotencia
    with almacen_idem.exclusivo(borrador.clave_idempotencia):
        return _confirmar(sesion, borrador, validacion.datos, adaptadores, almacen_idem)


def _confirmar(
    sesion: Sesion,
    borrador: BorradorRegistro,
    datos_ok: DatosValidados,
    adaptadores: AdaptadoresRegistro | None,
    almacen_idem: RegistroIdempotencia,
) -> tuple[ResultadoConfirmacion | None, dict[str, str]]:
    previo = almacen_idem.obtener(borrador.clave_idempotencia)
    if previo is not None:
        return replace(previo, estado="duplicado_idempotente"), {}

    deps = AdaptadoresRegistro() if adaptadores is None else adaptadores

    try:
        # CA-15: documento duplicado -> respuesta fija sin revelar datos del registro existente.
        if datos_ok.tipo_documento and datos_ok.numero_documento:
            # Primero el registro ciudadano, sin depender de la visibilidad de la sesión: dos
            # conversaciones de Telegram tienen usuarios distintos y la segunda no ve la primera.
            if deps.existe_en_registro_ciudadano(
                sesion, datos_ok.tipo_documento, datos_ok.numero_documento
            ):
                return ResultadoConfirmacion(
                    estado="documento_existente",
                    mensaje=MENSAJE_DOCUMENTO_EXISTENTE,
                ), {}
            existente = deps.buscar_por_documento(sesion, datos_ok.tipo_documento, datos_ok.numero_documento)
            if existente is not None:
                resultado_dup = ResultadoConfirmacion(
                    estado="documento_existente",
                    mensaje=MENSAJE_DOCUMENTO_EXISTENTE,
                )
                return resultado_dup, {}

        indice_telefono, version_indice = indice_ciego_telefono(datos_ok.telefono_normalizado)
        contacto: dict[str, str] = {
            "nombre": datos_ok.nombre,
            "telefono": datos_ok.telefono_normalizado,
            "telefono_indice_ciego": indice_telefono,
            "telefono_indice_version": str(version_indice),
            "clave_hash": datos_ok.clave_hash,
            "aviso_version": catalogos.AVISO_TRATAMIENTO_VERSION,
            "ciudad": datos_ok.ciudad,
            "barrio": datos_ok.barrio_codigo,
            "direccion": datos_ok.direccion,
        }
        if datos_ok.detalle_libre is not None:
            contacto["detalle_libre"] = datos_ok.detalle_libre
        if not datos_ok.clave_hash:
            del contacto["clave_hash"]  # canal sin clave todavía: no se guarda un hash vacío

        try:
            beneficiario = deps.crear_beneficiario(
                sesion,
                tipo_documento=datos_ok.tipo_documento or "",
                numero_documento=datos_ok.numero_documento or "",
                contacto=contacto,
            )
        except seudonimo.DocumentoInvalido:
            # Hoy el beneficiario exige un documento: sin él no hay seudónimo ni persona que guardar.
            if not (datos_ok.tipo_documento and datos_ok.numero_documento):
                return None, {"numero_documento": MENSAJE_DOCUMENTO_REQUERIDO}
            raise
        except Conflicto as exc:
            # La capa de datos ya tiene a esa persona: la misma respuesta fija de CA-15, sin guardar nada.
            raise DocumentoYaRegistrado(MENSAJE_DOCUMENTO_EXISTENTE) from exc
        beneficiario_id = UUID(str(beneficiario["id"]))

        negocio = deps.registrar_negocio_fn(
            sesion,
            beneficiario_id=beneficiario_id,
            nombre=datos_ok.nombre_negocio,
            actividad=_actividad_para_negocio(datos_ok),
            ubicacion=datos_ok.ubicacion_para_zona,
        )
        qr_codigo = deps.emitir_qr(sesion, beneficiario_id)

        campos_declarados = [
            "nombre",
            "nombre_negocio",
            "ciudad",
            "barrio",
            "direccion",
            "afectaciones",
            "telefono",
            "aviso_tratamiento",
        ]
        if datos_ok.necesidades:
            campos_declarados.append("necesidades")
        if datos_ok.detalle_libre is not None:
            campos_declarados.append("detalle_libre")
        if datos_ok.tipo_documento and datos_ok.numero_documento:
            campos_declarados.append("documento")

        sesion.repo("registro").auditar(
            "registro_confirmado",
            "negocio",
            negocio["id"],
            {"campos": campos_declarados, "aviso_version": catalogos.AVISO_TRATAMIENTO_VERSION},
        )

        org_id = sesion.claims.organizacion_id or UUID(str(negocio["organizacion_id"]))
        eventos.publicar(
            eventos.BeneficiarioRegistrado(beneficiario_id=beneficiario_id, organizacion_id=org_id),
            sesion,
        )
    except (ErrorDeDatos, NotImplementedError, RuntimeError) as exc:
        raise ErrorPersistenciaRegistro(MENSAJE_ERROR_PERSISTENCIA) from exc

    resultado = ResultadoConfirmacion(
        estado="creado",
        mensaje="Registro confirmado con éxito.",
        beneficiario_id=str(beneficiario_id),
        negocio_id=str(negocio["id"]),
        zona_codigo=negocio.get("zona_codigo"),
        numero_solicitud=beneficiario.get("numero_solicitud"),
        qr_codigo=qr_codigo,
        aviso_version=catalogos.AVISO_TRATAMIENTO_VERSION,
        datos=datos_ok,
    )
    almacen_idem.guardar(borrador.clave_idempotencia, resultado)
    return resultado, {}
