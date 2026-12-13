"""Esquema de las tablas: la única descripción que comparten JSON y SQL.

Cada tabla del registro corresponde a una tabla de `traza` creada por las
migraciones y a un archivo de `app/datos_simulados/`. Un archivo JSON es la lista
de filas con exactamente estas columnas, así que migrar a PostgreSQL es cargar
esos mismos archivos (`python -m app.nucleo.datos.semilla`). Una prueba compara
este registro con las columnas reales de la base para que no se desalineen.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from .protocolo import Fila, ValorInvalido


@dataclass(frozen=True, slots=True)
class Columna:
    nombre: str
    tipo: str  # uuid, text, smallint, integer, bigint, double, date, timestamptz, bytea, punto, poligono
    obligatoria: bool = False
    valores: tuple[str, ...] | None = None  # enumeración (CHECK ... IN)
    referencia: str | None = None  # tabla a la que apunta
    sensible: bool = False  # nunca sale por la API
    no_vacio: bool = False
    minimo: float | None = None
    maximo: float | None = None
    longitud_bytes: int | None = None


@dataclass(frozen=True, slots=True)
class Tabla:
    nombre: str
    modulo: str  # módulo dueño: el único que la escribe
    archivo: str  # archivo JSON de datos simulados
    columnas: tuple[Columna, ...]
    pk: str = "id"
    chequeos: tuple[Callable[[Fila], str | None], ...] = ()
    # Catálogo de datos públicos y no personales (con su fuente por fila): su archivo puede
    # declarar ficticio=false y se lee sin sesión. Toda otra tabla lleva solo datos ficticios y
    # sin claims no muestra ninguna fila.
    publica: bool = False

    @property
    def por_nombre(self) -> dict[str, Columna]:
        return {c.nombre: c for c in self.columnas}

    @property
    def nombres(self) -> tuple[str, ...]:
        return tuple(c.nombre for c in self.columnas)

    @property
    def sensibles(self) -> tuple[str, ...]:
        return tuple(c.nombre for c in self.columnas if c.sensible)


# --------------------------------------------------------------------- columnas

def _id() -> Columna:
    return Columna("id", "uuid", obligatoria=True)


def _org() -> Columna:
    return Columna("organizacion_id", "uuid", obligatoria=True, referencia="organizacion")


def _cola() -> tuple[Columna, ...]:
    return (
        Columna("creado_en", "timestamptz", obligatoria=True),
        Columna("anulado_en", "timestamptz"),
        Columna("anulado_por", "uuid"),
        Columna("anulado_motivo", "text"),
    )


def _anulacion_completa(fila: Fila) -> str | None:
    marcas = [fila.get("anulado_en"), fila.get("anulado_por"), fila.get("anulado_motivo")]
    if len({m is None for m in marcas}) > 1:
        return "anulado_en, anulado_por y anulado_motivo van juntos o ninguno"
    return None


def _periodo_valido(fila: Fila) -> str | None:
    if fila.get("periodo_fin") is not None and fila["periodo_fin"] < fila["periodo_inicio"]:
        return "periodo_fin no puede ser anterior a periodo_inicio"
    return None


def _documento_con_version(fila: Fila) -> str | None:
    if (fila.get("seudonimo_documento") is None) != (fila.get("version_llave") is None):
        return "seudonimo_documento y version_llave van juntos o ninguno"
    return None


def _telefono_con_version(fila: Fila) -> str | None:
    if (fila.get("telefono_indice_ciego") is None) != (fila.get("telefono_version_indice") is None):
        return "telefono_indice_ciego y telefono_version_indice van juntos o ninguno"
    return None


def _hash_del_aviso(fila: Fila) -> str | None:
    """El hash guardado es el SHA-256 del texto: una versión del aviso no se puede cambiar sin que se note."""
    texto, guardado = fila.get("texto"), fila.get("hash_contenido")
    if texto is None or guardado is None:
        return None
    calculado = base64.b64encode(hashlib.sha256(texto.encode("utf-8")).digest()).decode("ascii")
    return None if calculado == guardado else "hash_contenido no corresponde al SHA-256 del texto"


# Una concesión dura como máximo un año (366 días de margen para el año bisiesto).
VIGENCIA_MAXIMA_CONCESION = timedelta(days=366)


def _concesion_valida(fila: Fila) -> str | None:
    if fila.get("organizacion_receptora_id") == fila.get("organizacion_id"):
        return "una organización no se concede a sí misma"
    vence, creada = datetime.fromisoformat(fila["vence_en"]), datetime.fromisoformat(fila["creado_en"])
    if vence <= creada:
        return "vence_en debe ser posterior a creado_en"
    if vence - creada > VIGENCIA_MAXIMA_CONCESION:
        return "una concesión no puede durar más de un año"
    return None


def _fuente_web(fila: Fila) -> str | None:
    if not str(fila.get("url_fuente") or "").startswith("https://") and not str(fila.get("url_fuente") or "").startswith("http://"):
        return "url_fuente debe ser una dirección web"
    return None


def _oferta_coherente(fila: Fila) -> str | None:
    """Una oferta de entidad tiene dueña y contacto; una del catálogo de referencia no tiene dueña (ADR 0024)."""
    if fila.get("origen") == "entidad":
        if fila.get("organizacion_id") is None or not fila.get("contacto_canal") or not fila.get("contacto_valor"):
            return "una oferta de entidad lleva organización y contacto"
    elif fila.get("organizacion_id") is not None:
        return "una oferta del catálogo de referencia no tiene organización dueña"
    if (fila.get("contacto_telefono") or fila.get("contacto_correo")) and not (
            fila.get("contacto_evidencia") and fila.get("contacto_fecha")):
        return "un teléfono o un correo de contacto lleva su evidencia y su fecha de consulta"
    for campo in ("contacto_url_info", "contacto_evidencia"):
        valor = fila.get(campo)
        if valor and not str(valor).startswith(("https://", "http://")):
            return f"{campo} debe ser una dirección web"
    return None


CANALES_CONTACTO = ("correo", "telefono", "whatsapp", "web", "presencial")

_NIVELES_OFERTA = ("nacional", "departamental", "municipal", "sociedad_civil", "privado")
_FOCOS_OFERTA = (
    "credito", "dinero", "garantia", "especie", "punto_de_venta", "comercializacion",
    "asistencia_tecnica", "formacion", "proteccion_social", "otro",
)
_FORMALIDADES = ("sin_registro", "rut", "registro_mercantil", "formal_con_empleados")

_ESTADOS_ENTREGA = ("programada", "asignada", "en_camino", "reportada", "confirmada", "observada")

# El orden es el de carga: cada tabla va después de las que referencia.
TABLAS: dict[str, Tabla] = {
    t.nombre: t
    for t in (
        Tabla(
            "organizacion", "identidad", "organizaciones.json",
            (
                _id(),
                Columna("nombre", "text", obligatoria=True, no_vacio=True),
                Columna("tipo", "text", obligatoria=True, valores=("alcaldia", "fundacion", "empresa", "veedor", "ciudadania")),
                *_cola(),
            ),
            chequeos=(_anulacion_completa,),
        ),
        Tabla(
            "usuario_organizacion", "identidad", "usuarios.json",
            (
                _id(),
                Columna("usuario_id", "uuid", obligatoria=True),
                _org(),
                Columna("rol", "text", obligatoria=True, valores=("entidad", "entregador", "comerciante", "admin", "consulta")),
                Columna("nombre_visible", "text", obligatoria=True, no_vacio=True),
                *_cola(),
            ),
            chequeos=(_anulacion_completa,),
        ),
        Tabla(
            "zona", "observatorio", "zonas.json",
            (
                Columna("codigo", "text", obligatoria=True, no_vacio=True),
                Columna("ciudad", "text", obligatoria=True),
                Columna("tamano_celda_m", "integer", obligatoria=True, minimo=1),
                Columna("geom", "poligono", obligatoria=True),
                *_cola(),
            ),
            pk="codigo",
            chequeos=(_anulacion_completa,),
        ),
        Tabla(
            # Versiones del aviso de tratamiento de datos. Una versión publicada no cambia:
            # su hash prueba qué texto aceptó cada persona. La publica la migración o el
            # administrador de la base, nunca la API.
            "aviso_tratamiento", "identidad", "avisos_tratamiento.json",
            (
                Columna("version", "text", obligatoria=True, no_vacio=True),
                Columna("texto", "text", obligatoria=True, no_vacio=True),
                Columna("hash_contenido", "bytea", obligatoria=True, longitud_bytes=32),
                Columna("vigente_desde", "timestamptz", obligatoria=True),
                *_cola(),
            ),
            pk="version",
            chequeos=(_anulacion_completa, _hash_del_aviso),
        ),
        Tabla(
            "beneficiario", "identidad", "beneficiarios.json",
            (
                _id(),
                _org(),
                Columna("usuario_id", "uuid"),
                Columna("seudonimo_documento", "bytea", obligatoria=True, sensible=True, longitud_bytes=32),
                Columna("version_llave", "smallint", obligatoria=True, sensible=True, minimo=1),
                Columna("contacto_cifrado", "bytea", sensible=True),
                *_cola(),
                # Índice ciego del teléfono (llave `indice_ciego`, distinta de la del documento).
                # Van al final porque la migración 0008 de identidad las agrega con ALTER TABLE.
                Columna("telefono_indice_ciego", "bytea", sensible=True, longitud_bytes=32),
                Columna("telefono_version_indice", "smallint", sensible=True, minimo=1),
                # Código aleatorio que la persona usa para "seguir mi apoyo" (#108).
                # Va al final porque la migración 0009 lo agrega con ALTER TABLE.
                Columna("numero_solicitud", "text", sensible=True, no_vacio=True),
            ),
            chequeos=(_anulacion_completa, _telefono_con_version),
        ),
        Tabla(
            # Cuándo y qué versión del aviso aceptó cada beneficiario (CA-19). No cambia.
            "aceptacion_aviso", "identidad", "aceptaciones_aviso.json",
            (
                _id(),
                _org(),
                Columna("beneficiario_id", "uuid", obligatoria=True, referencia="beneficiario"),
                Columna("aviso_version", "text", obligatoria=True, referencia="aviso_tratamiento"),
                Columna("aceptado_en", "timestamptz", obligatoria=True),
                *_cola(),
            ),
            chequeos=(_anulacion_completa,),
        ),
        Tabla(
            "entregador", "identidad", "entregadores.json",
            (_id(), _org(), Columna("usuario_id", "uuid", obligatoria=True), *_cola()),
            chequeos=(_anulacion_completa,),
        ),
        Tabla(
            "concesion", "identidad", "concesiones.json",
            (
                _id(),
                _org(),  # la organización dueña del padrón, que concede
                Columna("organizacion_receptora_id", "uuid", obligatoria=True, referencia="organizacion"),
                Columna("alcance", "text", obligatoria=True, valores=("datos_personales_padron",)),
                Columna("creado_por", "uuid", obligatoria=True),
                Columna("vence_en", "timestamptz", obligatoria=True),
                *_cola(),
            ),
            chequeos=(_anulacion_completa, _concesion_valida),
        ),
        Tabla(
            # Una entidad "toma" un registro ciudadano para ver sus datos completos: quién, cuándo
            # (creado_en) y por qué (motivo). Anularla la devuelve a la reserva sin borrar nada.
            "toma_registro", "identidad", "tomas_registro.json",
            (
                _id(),
                _org(),
                Columna("beneficiario_id", "uuid", obligatoria=True, referencia="beneficiario"),
                Columna("tomado_por", "uuid", obligatoria=True),
                Columna("motivo", "text", obligatoria=True, no_vacio=True),
                *_cola(),
            ),
            chequeos=(_anulacion_completa,),
        ),
        Tabla(
            "negocio", "registro", "negocios.json",
            (
                _id(),
                _org(),
                Columna("beneficiario_id", "uuid", obligatoria=True, referencia="beneficiario"),
                Columna("nombre", "text", obligatoria=True, no_vacio=True),
                Columna("actividad", "text"),
                Columna("zona_codigo", "text", referencia="zona"),
                Columna("ubicacion", "punto"),
                *_cola(),
            ),
            chequeos=(_anulacion_completa,),
        ),
        Tabla(
            "programa", "entregas", "programas.json",
            (
                _id(),
                _org(),
                Columna("nombre", "text", obligatoria=True, no_vacio=True),
                Columna("tipo_apoyo", "text", obligatoria=True),
                Columna("periodo_inicio", "date", obligatoria=True),
                Columna("periodo_fin", "date", obligatoria=True),
                *_cola(),
            ),
            chequeos=(_anulacion_completa, _periodo_valido),
        ),
        Tabla(
            "jornada", "entregas", "jornadas.json",
            (
                _id(),
                _org(),
                Columna("programa_id", "uuid", obligatoria=True, referencia="programa"),
                Columna("zona_codigo", "text", obligatoria=True, referencia="zona"),
                Columna("nombre", "text", obligatoria=True, no_vacio=True),
                Columna("fecha", "date", obligatoria=True),
                *_cola(),
            ),
            chequeos=(_anulacion_completa,),
        ),
        Tabla(
            "entrega", "entregas", "entregas.json",
            (
                _id(),
                _org(),
                Columna("jornada_id", "uuid", obligatoria=True, referencia="jornada"),
                Columna("beneficiario_id", "uuid", obligatoria=True, referencia="beneficiario"),
                Columna("entregador_id", "uuid", referencia="entregador"),
                Columna("estado", "text", obligatoria=True, valores=_ESTADOS_ENTREGA),
                *_cola(),
            ),
            chequeos=(_anulacion_completa,),
        ),
        Tabla(
            "registro_ayuda", "ingesta", "registros_ayuda.json",
            (
                _id(),
                _org(),
                Columna("beneficiario_id", "uuid", referencia="beneficiario"),
                Columna("negocio_id", "uuid", referencia="negocio"),
                Columna("seudonimo_documento", "bytea", sensible=True, longitud_bytes=32),
                Columna("version_llave", "smallint", sensible=True, minimo=1),
                Columna("contacto_cifrado", "bytea", sensible=True),
                Columna("ciudad", "text", obligatoria=True),
                Columna("direccion", "text"),
                Columna("tipo_apoyo", "text", obligatoria=True),
                Columna("descripcion", "text"),
                Columna("monto_cop", "bigint", minimo=0),
                Columna("fecha", "date"),
                Columna("estado_entrega", "text"),
                Columna("archivo_origen", "text", obligatoria=True),
                Columna("certeza", "double", minimo=0, maximo=1),
                *_cola(),
            ),
            chequeos=(_anulacion_completa, _documento_con_version),
        ),
        Tabla(
            # QR opaco del beneficiario (#24). Dueño: registro. La tabla se crea en el núcleo
            # (migración 0006) para no depender del orden de los módulos.
            "identificador_qr", "registro", "identificadores_qr.json",
            (
                _id(),
                _org(),
                Columna("beneficiario_id", "uuid", obligatoria=True, referencia="beneficiario"),
                Columna("codigo_hmac", "bytea", obligatoria=True, sensible=True, longitud_bytes=32),
                Columna("version_llave", "smallint", obligatoria=True, sensible=True, minimo=1),
                Columna("codigo_cifrado", "bytea", obligatoria=True, sensible=True),
                *_cola(),
            ),
            chequeos=(_anulacion_completa,),
        ),
        Tabla(
            # Catálogo de ofertas públicas de apoyo (ADR 0016 y 0024). Dueño: oferta. Datos públicos y no
            # personales, con fuente y fecha por fila. Lo lee cualquiera, sin sesión, salvo el borrador.
            # La entidad publica la suya; el catálogo de referencia (sin organización) nadie lo escribe.
            "oferta", "oferta", "ofertas.json",
            (
                Columna("codigo", "text", obligatoria=True, no_vacio=True),
                Columna("nombre", "text", obligatoria=True, no_vacio=True),
                Columna("descripcion", "text"),
                Columna("oferente", "text", obligatoria=True, no_vacio=True),
                Columna("nivel", "text", obligatoria=True, valores=_NIVELES_OFERTA),
                Columna("foco", "text", obligatoria=True, valores=_FOCOS_OFERTA),
                Columna("monto_texto", "text"),
                Columna("formalidad_minima", "text", obligatoria=True, valores=_FORMALIDADES),
                Columna("tamanos", "text"),
                Columna("sectores", "text", obligatoria=True, no_vacio=True),
                Columna("poblaciones", "text"),
                Columna("necesidades", "text"),
                Columna("requisitos", "text"),
                Columna("requiere_rud", "text", obligatoria=True, valores=("si", "no")),
                Columna("canal_acceso", "text", obligatoria=True, no_vacio=True),
                Columna("vinculo_sismo", "text", obligatoria=True, valores=("si", "no")),
                Columna("estado", "text", obligatoria=True, valores=("borrador", "publicada", "cerrada")),
                Columna("verificacion", "text", obligatoria=True, valores=("verificada", "por_verificar")),
                Columna("alcance", "text", obligatoria=True, no_vacio=True),
                Columna("lugar", "text", obligatoria=True, no_vacio=True),
                Columna("url_fuente", "text", obligatoria=True, no_vacio=True),
                Columna("fecha_consulta", "date", obligatoria=True),
                Columna("fecha_corte_fuente", "text"),
                *_cola(),
                # ADR 0024: dueña, origen, contacto institucional y cierre (al final, como las agrega la migración).
                Columna("organizacion_id", "uuid", referencia="organizacion"),
                Columna("origen", "text", obligatoria=True, valores=("entidad", "catalogo_referencia")),
                Columna("contacto_canal", "text", valores=CANALES_CONTACTO),
                Columna("contacto_valor", "text", no_vacio=True),
                Columna("contacto_horario", "text"),
                Columna("fecha_cierre", "date"),
                # Contacto del catálogo de referencia (T8), con evidencia y fecha de consulta.
                Columna("contacto_telefono", "text", no_vacio=True),
                Columna("contacto_correo", "text", no_vacio=True),
                Columna("contacto_alcance", "text", valores=("especifico", "general_oferente")),
                Columna("contacto_url_info", "text", no_vacio=True),
                Columna("contacto_evidencia", "text", no_vacio=True),
                Columna("contacto_fecha", "date"),
            ),
            pk="codigo",
            chequeos=(_anulacion_completa, _fuente_web, _oferta_coherente),
            publica=True,
        ),
        Tabla(
            # Aviso de "posible elegible" que una persona de la entidad confirmó (ADR 0016): el cruce
            # por reglas lo propone, quien opera la entidad lo confirma con su nombre. Dueño: oferta.
            "aviso_oferta", "oferta", "avisos_oferta.json",
            (
                _id(),
                _org(),
                Columna("oferta_codigo", "text", obligatoria=True, referencia="oferta"),
                Columna("negocio_id", "uuid", obligatoria=True, referencia="negocio"),
                Columna("beneficiario_id", "uuid", obligatoria=True, referencia="beneficiario"),
                Columna("motivos", "text", obligatoria=True, no_vacio=True),
                Columna("confirmado_por", "uuid", obligatoria=True),
                *_cola(),
            ),
            chequeos=(_anulacion_completa,),
        ),
    )
}

PROPIETARIO: dict[str, str] = {nombre: t.modulo for nombre, t in TABLAS.items()}

# Columnas de la auditoría, que no pasa por el repositorio genérico.
COLUMNAS_AUDITORIA = (
    "id", "ocurrido_en", "usuario_id", "organizacion_id", "rol", "accion", "entidad",
    "entidad_id", "detalle", "hash_anterior", "hash",
)

# Columnas que ninguna actualización puede tocar.
INMUTABLES = ("creado_en", "anulado_en", "anulado_por", "anulado_motivo", "organizacion_id")

# Además, columnas que una tabla en particular no deja cambiar: una toma conserva a quién tomó,
# quién la hizo y por qué, y solo se anula.
INMUTABLES_POR_TABLA: dict[str, tuple[str, ...]] = {
    # El número de solicitud se asigna al crear y no se vuelve a tocar (#108).
    "beneficiario": ("numero_solicitud",),
    "toma_registro": ("beneficiario_id", "tomado_por", "motivo"),
    # Una versión publicada del aviso no cambia (su hash prueba qué texto aceptó cada persona), y una
    # aceptación solo se anula.
    "aviso_tratamiento": ("version", "texto", "hash_contenido", "vigente_desde"),
    "aceptacion_aviso": ("beneficiario_id", "aviso_version", "aceptado_en"),
    # Una concesión conserva a quién, hasta cuándo, con qué alcance y quién la dio: solo se anula.
    "concesion": ("organizacion_receptora_id", "alcance", "creado_por", "vence_en"),
    # Un QR no se rota ni se reasigna en el sitio: se revoca y se crea otro (#24 CA-6).
    "identificador_qr": ("organizacion_id", "beneficiario_id", "codigo_hmac", "version_llave", "codigo_cifrado"),
    # De una oferta solo cambia el estado (ADR 0024): para corregirla se anula y se publica otra.
    "oferta": (
        "nombre", "descripcion", "oferente", "nivel", "foco", "monto_texto", "formalidad_minima", "tamanos",
        "sectores", "poblaciones", "necesidades", "requisitos", "requiere_rud", "canal_acceso", "vinculo_sismo",
        "verificacion", "alcance", "lugar", "url_fuente", "fecha_consulta", "fecha_corte_fuente", "origen",
        "contacto_canal", "contacto_valor", "contacto_horario", "fecha_cierre", "contacto_telefono", "contacto_correo",
        "contacto_alcance", "contacto_url_info", "contacto_evidencia", "contacto_fecha",
    ),
    # Un aviso confirmado no se edita: si estaba mal, se anula con motivo y se confirma otro.
    "aviso_oferta": ("oferta_codigo", "negocio_id", "beneficiario_id", "motivos", "confirmado_por"),
}

# Combinaciones de columnas que no se repiten entre las filas vigentes (sin anular). En SQL es un
# índice único parcial (WHERE anulado_en IS NULL); el almacén JSON lo emula.
UNICOS_VIGENTES: dict[str, tuple[str, ...]] = {
    "toma_registro": ("organizacion_id", "beneficiario_id"),
    # Una persona es un solo beneficiario por organización. Cubre también la carrera entre dos registros
    # simultáneos del mismo documento, que la búsqueda previa no ve.
    "beneficiario": ("organizacion_id", "seudonimo_documento"),
    "concesion": ("organizacion_id", "organizacion_receptora_id"),
    "identificador_qr": ("beneficiario_id",),  # un QR vigente por beneficiario
    "aviso_oferta": ("organizacion_id", "oferta_codigo", "negocio_id"),  # un aviso vigente por oferta y negocio
}


def tabla(nombre: str) -> Tabla:
    try:
        return TABLAS[nombre]
    except KeyError:
        raise ValorInvalido(f"Tabla desconocida: {nombre!r}") from None


# ---------------------------------------------------------------- normalización

_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def normalizar_uuid(valor: Any) -> str:
    try:
        texto = str(UUID(str(valor)))
    except (ValueError, AttributeError, TypeError):
        raise ValorInvalido(f"UUID inválido: {valor!r}") from None
    return texto


def normalizar_instante(valor: Any) -> str:
    if isinstance(valor, str):
        try:
            valor = datetime.fromisoformat(valor.replace("Z", "+00:00"))
        except ValueError:
            raise ValorInvalido(f"Fecha y hora inválida: {valor!r}") from None
    if not isinstance(valor, datetime) or valor.tzinfo is None:
        raise ValorInvalido("Las fechas y horas llevan zona horaria (se guardan en UTC).")
    return valor.astimezone(timezone.utc).isoformat()


def normalizar_fecha(valor: Any) -> str:
    if isinstance(valor, datetime):
        raise ValorInvalido("Se esperaba una fecha sin hora.")
    if isinstance(valor, str):
        try:
            valor = date.fromisoformat(valor)
        except ValueError:
            raise ValorInvalido(f"Fecha inválida: {valor!r}") from None
    if not isinstance(valor, date):
        raise ValorInvalido(f"Fecha inválida: {valor!r}")
    return valor.isoformat()


def a_base64(valor: bytes | bytearray | memoryview | str, longitud: int | None = None) -> str:
    """Canoniza un bytea: acepta bytes o base64 y devuelve base64."""
    if isinstance(valor, str):
        try:
            crudo = base64.b64decode(valor, validate=True)
        except (binascii.Error, ValueError):
            raise ValorInvalido("El valor binario debe ser base64 válido.") from None
    elif isinstance(valor, (bytes, bytearray, memoryview)):
        crudo = bytes(valor)
    else:
        raise ValorInvalido("El valor binario debe ser bytes o base64.")
    if longitud is not None and len(crudo) != longitud:
        raise ValorInvalido(f"El valor binario debe medir {longitud} bytes.")
    return base64.b64encode(crudo).decode("ascii")


def _redondear(coordenadas: Any) -> Any:
    if isinstance(coordenadas, (list, tuple)):
        return [_redondear(c) for c in coordenadas]
    return round(float(coordenadas), 6)


def normalizar_geometria(valor: Any, tipo: str) -> dict[str, Any]:
    esperado = "Point" if tipo == "punto" else "Polygon"
    if not isinstance(valor, Mapping) or valor.get("type") != esperado or "coordinates" not in valor:
        raise ValorInvalido(f"Se esperaba una geometría GeoJSON de tipo {esperado}.")
    try:
        return {"type": esperado, "coordinates": _redondear(valor["coordinates"])}
    except (TypeError, ValueError):
        raise ValorInvalido("Coordenadas inválidas.") from None


def normalizar_valor(col: Columna, valor: Any) -> Any:
    if valor is None:
        if col.obligatoria:
            raise ValorInvalido(f"{col.nombre} es obligatoria.")
        return None
    tipo = col.tipo
    if tipo == "uuid":
        return normalizar_uuid(valor)
    if tipo == "text":
        if not isinstance(valor, str):
            raise ValorInvalido(f"{col.nombre} debe ser texto.")
        if col.no_vacio and not valor.strip():
            raise ValorInvalido(f"{col.nombre} no puede estar vacío.")
        if col.valores is not None and valor not in col.valores:
            raise ValorInvalido(f"{col.nombre} debe ser uno de: {', '.join(col.valores)}.")
        return valor
    if tipo in ("smallint", "integer", "bigint"):
        if isinstance(valor, bool) or not isinstance(valor, int):
            raise ValorInvalido(f"{col.nombre} debe ser un entero.")
        resultado: float = valor
    elif tipo == "double":
        if isinstance(valor, bool) or not isinstance(valor, (int, float)):
            raise ValorInvalido(f"{col.nombre} debe ser un número.")
        resultado = float(valor)
    elif tipo == "date":
        return normalizar_fecha(valor)
    elif tipo == "timestamptz":
        return normalizar_instante(valor)
    elif tipo == "bytea":
        return a_base64(valor, col.longitud_bytes)
    elif tipo in ("punto", "poligono"):
        return normalizar_geometria(valor, tipo)
    else:  # pragma: no cover - el registro es nuestro
        raise ValorInvalido(f"Tipo desconocido: {tipo}")
    if col.minimo is not None and resultado < col.minimo:
        raise ValorInvalido(f"{col.nombre} no puede ser menor que {col.minimo:g}.")
    if col.maximo is not None and resultado > col.maximo:
        raise ValorInvalido(f"{col.nombre} no puede ser mayor que {col.maximo:g}.")
    return resultado


def normalizar_fila(t: Tabla, valores: Mapping[str, Any], *, completa: bool) -> Fila:
    """Valida y canoniza `valores`. Con `completa`, la fila trae todas las columnas (con None si falta)."""
    columnas = t.por_nombre
    desconocidas = sorted(set(valores) - set(columnas))
    if desconocidas:
        raise ValorInvalido(f"{t.nombre}: columnas desconocidas: {', '.join(desconocidas)}.")
    fila: Fila = {}
    for nombre, col in columnas.items():
        if nombre in valores:
            fila[nombre] = normalizar_valor(col, valores[nombre])
        elif completa:
            fila[nombre] = normalizar_valor(col, None)
    return fila


def verificar_chequeos(t: Tabla, fila: Fila) -> None:
    for chequeo in t.chequeos:
        mensaje = chequeo(fila)
        if mensaje:
            raise ValorInvalido(f"{t.nombre}: {mensaje}.")


def normalizar_pk(t: Tabla, valor: Any) -> str:
    columna = t.por_nombre[t.pk]
    return normalizar_uuid(valor) if columna.tipo == "uuid" else str(valor)


def proyectar(t: Tabla | str, fila: Fila) -> Fila:
    """La fila sin sus columnas sensibles (seudónimo, versión de llave y contacto cifrado).

    Es lo que puede salir por la API; el seudónimo y el contacto cifrado nunca salen.
    """
    t = tabla(t) if isinstance(t, str) else t
    ocultas = set(t.sensibles)
    return {k: v for k, v in fila.items() if k not in ocultas}
