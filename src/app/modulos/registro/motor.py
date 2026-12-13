"""Motor único de registro del comerciante (issue [05] #13).

Sin dependencia de HTTP: la validación, normalización, idempotencia y creación
transaccional viven aquí para que el formulario web sin JS, el chat web (#23)
y WhatsApp produzcan exactamente el mismo registro.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import UUID

from ..identidad import contrato as identidad_contrato
from ...nucleo import configuracion, eventos, seudonimo
from ...nucleo.datos.protocolo import ErrorDeDatos, Fila, Sesion
from . import catalogos
from .contrato import emitir_qr_al_registrar, registrar_negocio

MAX_NOMBRE = 100
MAX_NEGOCIO = 100
MAX_DIRECCION = 150
MAX_DETALLE_LIBRE = 500

MENSAJE_DOCUMENTO_EXISTENTE = (
    "Este documento ya tiene un registro en TRAZA. Ingrese con su teléfono y clave de acceso."
)
MENSAJE_ERROR_PERSISTENCIA = (
    "No pudimos guardar su registro. Sus respuestas siguen en el formulario, menos la clave. "
    "Intente de nuevo en unos minutos."
)

_SECUENCIA_ASC = "0123456789"
_SECUENCIA_DESC = "9876543210"
_FALLBACK_INDICE_LLAVE = os.urandom(32)


class ErrorPersistenciaRegistro(RuntimeError):
    """Fallo al guardar el registro en la capa de datos o contratos externos."""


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
    qr_codigo: str | None = None
    aviso_version: str = catalogos.AVISO_TRATAMIENTO_VERSION
    datos: DatosValidados | None = None


@dataclass(frozen=True, slots=True)
class AdaptadoresRegistro:
    """Funciones externas por contrato; permite inyectar dobles en pruebas sin tocar otros carriles."""

    buscar_por_documento: Callable[[Sesion, str, str], Fila | None] = (
        identidad_contrato.buscar_beneficiario_por_documento
    )
    crear_beneficiario: Callable[..., Fila] = identidad_contrato.crear_beneficiario
    # El QR real (#24): lo emite el comerciante que se registra; si registra otra persona, None.
    emitir_qr: Callable[[Sesion, UUID], str | None] = emitir_qr_al_registrar
    registrar_negocio_fn: Callable[..., Fila] = registrar_negocio


class RegistroIdempotencia:
    """Memoria segura entre hilos de confirmaciones completadas por clave de idempotencia."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._resultados: dict[str, ResultadoConfirmacion] = {}

    def obtener(self, clave: str) -> ResultadoConfirmacion | None:
        if not clave:
            return None
        with self._lock:
            return self._resultados.get(clave)

    def guardar(self, clave: str, resultado: ResultadoConfirmacion) -> None:
        if not clave:
            return
        with self._lock:
            self._resultados[clave] = resultado

    def limpiar(self) -> None:
        with self._lock:
            self._resultados.clear()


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


def indice_ciego_telefono(telefono_normalizado: str) -> str:
    """Índice ciego HMAC-SHA256 del teléfono normalizado para búsqueda sin exponerlo en claro."""
    try:
        activa, todas = configuracion.llaves("seudonimo")
        llave = todas[activa]
    except Exception:  # noqa: BLE001 - permite pruebas aisladas sin appsettings cargado
        llave = _FALLBACK_INDICE_LLAVE
    digest = hmac.new(llave, b"traza/telefono\x1f" + telefono_normalizado.encode("utf-8"), hashlib.sha256).digest()
    return base64.b64encode(digest).decode("ascii")


def validar_clave(clave: str, confirmacion: str) -> str | None:
    """Valida clave de 6 dígitos: sin dígitos iguales, sin consecutivos y coincidente (CL-9)."""
    if not clave:
        return "La clave de acceso de 6 dígitos es obligatoria."
    if not re.fullmatch(r"\d{6}", clave):
        return "La clave debe tener exactamente 6 dígitos numéricos."
    if len(set(clave)) == 1:
        return "La clave no puede tener seis dígitos iguales."
    if clave in _SECUENCIA_ASC or clave in _SECUENCIA_DESC:
        return "La clave no puede ser una secuencia de dígitos consecutivos."
    if clave != confirmacion:
        return "La confirmación de la clave no coincide."
    return None


def hashear_clave(clave: str) -> str:
    """Deriva un hash scrypt con sal aleatoria; nunca guarda la clave en claro (CA-13)."""
    sal = os.urandom(16)
    derivada = hashlib.scrypt(clave.encode("utf-8"), salt=sal, n=16384, r=8, p=1, dklen=32)
    return "scrypt$" + base64.b64encode(sal).decode("ascii") + "$" + base64.b64encode(derivada).decode("ascii")


def verificar_clave(clave: str, clave_hash: str) -> bool:
    """Comprueba una clave de 6 dígitos contra su hash scrypt."""
    partes = clave_hash.split("$")
    if len(partes) != 3 or partes[0] != "scrypt":
        return False
    try:
        sal = base64.b64decode(partes[1].encode("ascii"))
        esperada = base64.b64decode(partes[2].encode("ascii"))
    except ValueError:
        return False
    actual = hashlib.scrypt(clave.encode("utf-8"), salt=sal, n=16384, r=8, p=1, dklen=32)
    return hmac.compare_digest(actual, esperada)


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
            clave_hash = hashear_clave(borrador.clave)

    if errores or barrio_obj is None:
        return ResultadoValidacion(datos=None, errores=errores)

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
    devuelve `(None, errores)` sin tocar la base (CA-5, CA-7, CL-2).
    """
    validacion = validar_borrador(borrador, exigir_clave=exigir_clave)
    errores = dict(validacion.errores)
    if not borrador.acepta_tratamiento:
        errores["acepta_tratamiento"] = "Debe aceptar el aviso de tratamiento de datos para confirmar."
    if errores or validacion.datos is None:
        return None, errores

    almacen_idem = IDEMPOTENCIA_DEFECTO if idempotencia is None else idempotencia
    previo = almacen_idem.obtener(borrador.clave_idempotencia)
    if previo is not None:
        return (
            ResultadoConfirmacion(
                estado="duplicado_idempotente",
                mensaje=previo.mensaje,
                beneficiario_id=previo.beneficiario_id,
                negocio_id=previo.negocio_id,
                zona_codigo=previo.zona_codigo,
                qr_codigo=previo.qr_codigo,
                aviso_version=previo.aviso_version,
                datos=previo.datos,
            ),
            {},
        )

    datos_ok = validacion.datos
    deps = AdaptadoresRegistro() if adaptadores is None else adaptadores

    try:
        # CA-15: documento duplicado -> respuesta fija sin revelar datos del registro existente.
        if datos_ok.tipo_documento and datos_ok.numero_documento:
            existente = deps.buscar_por_documento(sesion, datos_ok.tipo_documento, datos_ok.numero_documento)
            if existente is not None:
                resultado_dup = ResultadoConfirmacion(
                    estado="documento_existente",
                    mensaje=MENSAJE_DOCUMENTO_EXISTENTE,
                )
                return resultado_dup, {}

        contacto: dict[str, str] = {
            "nombre": datos_ok.nombre,
            "telefono": datos_ok.telefono_normalizado,
            "telefono_indice_ciego": indice_ciego_telefono(datos_ok.telefono_normalizado),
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

        beneficiario = deps.crear_beneficiario(
            sesion,
            tipo_documento=datos_ok.tipo_documento or "",
            numero_documento=datos_ok.numero_documento or "",
            contacto=contacto,
        )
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
        qr_codigo=qr_codigo,
        aviso_version=catalogos.AVISO_TRATAMIENTO_VERSION,
        datos=datos_ok,
    )
    almacen_idem.guardar(borrador.clave_idempotencia, resultado)
    return resultado, {}
