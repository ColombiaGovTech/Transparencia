"""Contrato público del módulo oferta (issue 113, ADR 0016).

Lo usan las rutas de este módulo y otros módulos (el asistente, por ejemplo) para:

- `listar_ofertas(sesion, filtros)`: catálogo vigente, sin datos personales.
- `obtener_oferta(sesion, codigo)`: una oferta con su detalle completo.
- `ofertas_posibles_para(sesion, negocio_id)`: cruce por reglas, con motivos y lo que falta confirmar.
- `confirmar_aviso`, `anular_aviso`, `listar_avisos`: la persona de la entidad confirma el
  "posible elegible" antes de avisar. Nada se borra: un aviso equivocado se anula con motivo.
- `crear_oferta`, `publicar_oferta`, `cerrar_oferta`, `anular_oferta`, `ofertas_de_mi_organizacion`:
  la entidad publica su oferta con contacto institucional (ADR 0024). El contenido no se edita:
  solo avanza el estado, y para corregir se anula y se crea otra.

El catálogo son datos públicos (cada oferta lleva `url_fuente` y `fecha_consulta`). El cruce
recibe del negocio solo la ciudad y la actividad: ni nombre, ni documento, ni teléfono.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from ...nucleo import simulacion
from ...nucleo.claims import ROL_COMERCIANTE
from ...nucleo.datos.protocolo import Conflicto, Fila, NoEncontrado, Prohibido, Sesion, ValorInvalido
from . import reglas

# Columnas de una oferta que salen al público y a otros módulos.
CAMPOS_PUBLICOS: tuple[str, ...] = (
    "codigo", "nombre", "descripcion", "oferente", "nivel", "foco", "monto_texto", "formalidad_minima",
    "tamanos", "sectores", "poblaciones", "necesidades", "requisitos", "requiere_rud", "canal_acceso",
    "vinculo_sismo", "estado", "verificacion", "alcance", "lugar", "url_fuente", "fecha_consulta",
    "fecha_corte_fuente", "origen", "contacto_canal", "contacto_valor", "contacto_horario", "fecha_cierre",
    "contacto_telefono", "contacto_correo", "contacto_alcance", "contacto_url_info", "contacto_evidencia", "contacto_fecha",
)
FILTROS: tuple[str, ...] = ("foco", "nivel", "ciudad", "entidad", "texto", "estado", "sismo")
CORTE_DEL_CATALOGO = "2026-12-12"
BOGOTA = timezone(timedelta(hours=-5))  # Colombia no tiene horario de verano


def _hoy(sesion: Sesion) -> str:
    """La fecha de hoy en Bogotá: el reloj de la sesión va en UTC y de noche ya sería mañana."""
    return sesion.reloj().astimezone(BOGOTA).date().isoformat()


def _estado_efectivo(fila: Fila, hoy: str) -> str:
    """Una oferta publicada cuya fecha de cierre ya pasó se muestra cerrada, sin tocar la fila."""
    cierre = fila.get("fecha_cierre")
    if fila["estado"] == "publicada" and cierre and str(cierre) < hoy:
        return "cerrada"
    return str(fila["estado"])


def _clave_entidad(fila: Fila) -> set[str]:
    """Entidades de una oferta para el filtro: la organización dueña, o las que nombra el oferente."""
    if fila.get("origen") == "entidad":
        return {f"org-{fila['organizacion_id']}"}
    return reglas.entidades_de(fila["oferente"])


def _publica(fila: Fila, hoy: str | None = None) -> dict[str, Any]:
    oferta = {c: fila.get(c) for c in CAMPOS_PUBLICOS}
    if hoy is not None:
        oferta["estado"] = _estado_efectivo(fila, hoy)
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
    if entidad and entidad not in reglas.ENTIDADES and not str(entidad).startswith("org-"):
        raise ValorInvalido("entidad no está en el catálogo de entidades.")
    texto = reglas.normalizar(f.get("texto"))
    filas = sesion.repo("oferta").listar("oferta")
    hoy = _hoy(sesion)
    resultado = []
    for fila in filas:
        efectivo = _estado_efectivo(fila, hoy)
        if efectivo == "borrador":  # el borrador no es parte del catálogo, ni para su organización
            continue
        if estado != "todas" and efectivo != estado:
            continue
        if f.get("foco") and fila["foco"] != f["foco"]:
            continue
        if f.get("nivel") and fila["nivel"] != f["nivel"]:
            continue
        if f.get("ciudad") and not _cubre_ciudad(fila, str(f["ciudad"])):
            continue
        if entidad and entidad not in _clave_entidad(fila):
            continue
        if f.get("sismo") and fila["vinculo_sismo"] != "si":
            continue
        if texto and texto not in reglas.normalizar(" ".join(str(fila.get(c) or "") for c in ("nombre", "oferente", "descripcion"))):
            continue
        resultado.append(_publica(fila, hoy))
    resultado.sort(key=lambda o: (o["vinculo_sismo"] != "si", o["verificacion"] != "verificada", o["codigo"]))
    return resultado


def entidades_con_oferta(sesion: Sesion, estado: str = "publicada") -> dict[str, str]:
    """Entidades del catálogo que nombran al menos una oferta en ese estado, con su etiqueta.

    Es la lista del filtro por entidad: no ofrece una entidad que dejaría el catálogo vacío.
    """
    presentes: set[str] = set()
    propias: dict[str, str] = {}  # ofertas publicadas por una entidad de TRAZA: su organización
    hoy = _hoy(sesion)
    for fila in sesion.repo("oferta").listar("oferta"):
        efectivo = _estado_efectivo(fila, hoy)
        if efectivo != "borrador" and (estado == "todas" or efectivo == estado):
            if fila.get("origen") == "entidad":
                propias[f"org-{fila['organizacion_id']}"] = fila["oferente"]
            else:
                presentes.update(reglas.entidades_de(fila["oferente"]))
    catalogo = {clave: etiqueta for clave, (etiqueta, _) in reglas.ENTIDADES.items() if clave in presentes}
    return {**catalogo, **dict(sorted(propias.items(), key=lambda kv: kv[1]))}


def obtener_oferta(sesion: Sesion, codigo: str) -> dict[str, Any] | None:
    """Una oferta vigente por su código, o None."""
    fila = sesion.repo("oferta").obtener("oferta", codigo)
    if fila is None or fila.get("anulado_en") is not None:
        return None
    return _publica(fila, _hoy(sesion))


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
    hoy = _hoy(sesion)
    filas = {f["codigo"]: f for f in sesion.repo("oferta").listar("oferta") if _estado_efectivo(f, hoy) == "publicada"}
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


# ------------------------------------------------- oferta publicada por la entidad (ADR 0024)

# La organización define el nivel: una alcaldía publica oferta municipal, una fundación de la
# sociedad civil, una empresa privada. Así nadie publica a nombre de un nivel que no es.
NIVEL_POR_TIPO: dict[str, str] = {"alcaldia": "municipal", "fundacion": "sociedad_civil", "empresa": "privado"}

# Alcances que ofrece la pantalla: el país, los tres departamentos y las tres ciudades de operación.
ALCANCES: dict[str, str] = {
    "nacional": "Todo el país",
    **{dep: nombre for _, (_, dep, nombre) in reglas.CIUDADES.items()},
    **{mun: nombre.title() for nombre, (mun, _, _) in reglas.CIUDADES.items()},
}
CANALES_ACCESO: dict[str, str] = {
    "presencial": "Presencial", "web": "En línea", "whatsapp": "WhatsApp", "intermediario_financiero": "Banco o cooperativa",
}
CANALES_CONTACTO: dict[str, str] = {
    "correo": "Correo institucional", "telefono": "Línea de atención", "whatsapp": "WhatsApp de la entidad",
    "web": "Sitio web o formulario", "presencial": "Punto de atención",
}
FORMALIDADES = ("sin_registro", "rut", "registro_mercantil", "formal_con_empleados")

_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.IGNORECASE)
_URL = re.compile(r"^https?://[^\s/]+\.[^\s]+$", re.IGNORECASE)
# Línea institucional: fija con indicativo (601 a 608 y 7 dígitos) o 01 8000. Un celular no.
_LINEA = re.compile(r"^(60[1-8]\d{7}|018000\d{6})$")
_CELULAR = re.compile(r"^3\d{9}$")
# Dominios de correo personal: el contacto publicado es de la entidad (regla 4, nada público es personal).
_CORREO_PERSONAL = frozenset({"gmail.com", "hotmail.com", "outlook.com", "yahoo.com", "yahoo.es", "live.com", "icloud.com"})


def _texto(datos: Mapping[str, Any], campo: str, *, obligatorio: bool = True, maximo: int = 1000) -> str | None:
    valor = str(datos.get(campo) or "").strip()
    if not valor:
        if obligatorio:
            raise ValorInvalido(f"Falta {campo}.")
        return None
    if len(valor) > maximo:
        raise ValorInvalido(f"{campo} admite hasta {maximo} caracteres.")
    return valor


def _opcion(datos: Mapping[str, Any], campo: str, opciones: Any) -> str:
    valor = str(datos.get(campo) or "").strip()
    if valor not in opciones:
        raise ValorInvalido(f"{campo} no es una opción válida.")
    return valor


def _varias(datos: Mapping[str, Any], campo: str, opciones: Any) -> str:
    valores = datos.get(campo) or []
    if isinstance(valores, str):
        valores = reglas.lista(valores)
    elegidos = [str(v) for v in valores]
    if not elegidos or any(v not in opciones for v in elegidos):
        raise ValorInvalido(f"{campo}: escoja al menos una opción válida.")
    return "|".join(dict.fromkeys(elegidos))


def validar_contacto(canal: str, valor: str) -> str:
    """El contacto es de la entidad, nunca de una persona: lo que se publica no es personal (regla 4)."""
    limpio = valor.strip()
    digitos = re.sub(r"[\s().+-]", "", limpio)
    if digitos.startswith("57") and len(digitos) in (12, 13):
        digitos = digitos[2:]
    if canal == "correo" and not _CORREO.match(limpio):
        raise ValorInvalido("El correo de contacto no es válido.")
    if canal == "correo" and limpio.lower().rsplit("@", 1)[-1] in _CORREO_PERSONAL:
        raise ValorInvalido("El correo de contacto debe ser de la entidad, no un correo personal.")
    if canal == "web" and not _URL.match(limpio):
        raise ValorInvalido("El sitio de contacto debe ser una dirección web.")
    if canal == "telefono":
        if _CELULAR.match(digitos):
            raise ValorInvalido("La línea de atención debe ser institucional: fija con indicativo o 01 8000, no un celular.")
        if not _LINEA.match(digitos):
            raise ValorInvalido("La línea de atención debe ser fija con indicativo (601 a 608) o 01 8000.")
        return digitos
    if canal == "whatsapp":
        if not _CELULAR.match(digitos):
            raise ValorInvalido("El WhatsApp de la entidad debe ser un número de 10 dígitos.")
        return digitos
    if canal == "presencial" and len(limpio) < 8:
        raise ValorInvalido("Escriba la dirección del punto de atención.")
    return limpio


def _organizacion(sesion: Sesion) -> Fila:
    from ..identidad import contrato as identidad  # perezoso: solo por contrato

    org = identidad.obtener_organizacion(sesion, sesion.claims.organizacion_id) if sesion.claims.organizacion_id else None
    if org is None:
        raise Prohibido("Publicar oferta: la sesión no tiene organización.")
    if org["tipo"] not in NIVEL_POR_TIPO:
        raise Prohibido("Publicar oferta: este tipo de organización no publica oferta.")
    return org


def crear_oferta(sesion: Sesion, datos: Mapping[str, Any], *, publicar: bool = False) -> dict[str, Any]:
    """La entidad crea una oferta suya, en borrador o publicada, con contacto institucional obligatorio.

    El servidor asigna el código, el oferente (nombre de la organización), el nivel (por el tipo de
    organización), el lugar (por el alcance) y la fecha. Quién la creó queda en la auditoría.
    """
    simulacion.exigir_operador(sesion, "Publicar oferta")
    org = _organizacion(sesion)
    alcance = _varias(datos, "alcance", ALCANCES)
    sectores = _varias(datos, "sectores", {"todos", *reglas.ETIQUETAS_SECTOR})
    canal = _opcion(datos, "contacto_canal", CANALES_CONTACTO)
    url = _texto(datos, "url_fuente", maximo=500) or ""
    if not _URL.match(url):
        raise ValorInvalido("El enlace oficial debe ser una dirección web (https://...).")
    hoy = _hoy(sesion)
    cierre = datos.get("fecha_cierre") or None
    if cierre is not None:
        try:
            cierre = date.fromisoformat(str(cierre)).isoformat()
        except ValueError:
            raise ValorInvalido("fecha_cierre debe ser una fecha (aaaa-mm-dd).") from None
        if cierre < hoy:
            raise ValorInvalido("La fecha de cierre no puede ser anterior a hoy.")
    fila = {
        "codigo": f"ENT-{uuid4().hex[:8].upper()}",
        "nombre": _texto(datos, "nombre", maximo=200),
        "descripcion": _texto(datos, "descripcion", obligatorio=False, maximo=2000),
        "oferente": org["nombre"],
        "nivel": NIVEL_POR_TIPO[org["tipo"]],
        "foco": _opcion(datos, "foco", reglas.ETIQUETAS_FOCO),
        "monto_texto": _texto(datos, "monto_texto", obligatorio=False, maximo=500),
        "formalidad_minima": _opcion(datos, "formalidad_minima", FORMALIDADES),
        "tamanos": None,
        "sectores": sectores,
        "poblaciones": None,
        "necesidades": None,
        "requisitos": _texto(datos, "requisitos", obligatorio=False, maximo=2000),
        "requiere_rud": _opcion(datos, "requiere_rud", ("si", "no")),
        "canal_acceso": _opcion(datos, "canal_acceso", CANALES_ACCESO),
        "vinculo_sismo": _opcion(datos, "vinculo_sismo", ("si", "no")),
        "estado": "publicada" if publicar else "borrador",
        "verificacion": "verificada",
        "alcance": alcance,
        "lugar": ", ".join(ALCANCES[a] for a in reglas.lista(alcance)),
        "url_fuente": url,
        "fecha_consulta": hoy,
        "fecha_corte_fuente": None,
        "organizacion_id": str(org["id"]),
        "origen": "entidad",
        "contacto_canal": canal,
        "contacto_valor": validar_contacto(canal, _texto(datos, "contacto_valor", maximo=300) or ""),
        "contacto_horario": _texto(datos, "contacto_horario", obligatorio=False, maximo=200),
        "fecha_cierre": cierre,
        # El contacto de la entidad es el que ella misma publica (contacto_canal y contacto_valor);
        # estos campos son del catálogo de referencia, con evidencia externa.
        "contacto_telefono": None, "contacto_correo": None, "contacto_alcance": "especifico",
        "contacto_url_info": url, "contacto_evidencia": None, "contacto_fecha": None,
    }
    return _propia(sesion.repo("oferta").insertar("oferta", fila), hoy)


def _propia(fila: Fila, hoy: str) -> dict[str, Any]:
    """La oferta como la ve su organización: lo público más el estado guardado y la anulación."""
    return {**_publica(fila, hoy), "estado_guardado": fila["estado"], "anulado_en": fila.get("anulado_en"),
            "anulado_motivo": fila.get("anulado_motivo"), "creado_en": fila.get("creado_en")}


def _oferta_propia(sesion: Sesion, codigo: str) -> Fila:
    fila = sesion.repo("oferta").obtener("oferta", codigo)
    if fila is None or fila.get("origen") != "entidad" or fila.get("organizacion_id") != str(sesion.claims.organizacion_id):
        raise NoEncontrado("Oferta no encontrada en su organización.")
    return fila


_AVANCES = {("borrador", "publicada"), ("borrador", "cerrada"), ("publicada", "cerrada")}


def _avanzar(sesion: Sesion, codigo: str, nuevo: str, que: str) -> dict[str, Any]:
    simulacion.exigir_operador(sesion, que)
    fila = _oferta_propia(sesion, codigo)
    if (fila["estado"], nuevo) not in _AVANCES:
        raise Conflicto(f"Una oferta {fila['estado']} no pasa a {nuevo}: el estado solo avanza.")
    return _propia(sesion.repo("oferta").actualizar("oferta", codigo, {"estado": nuevo}), _hoy(sesion))


def publicar_oferta(sesion: Sesion, codigo: str) -> dict[str, Any]:
    """Publica un borrador: desde ese momento lo ve cualquiera."""
    return _avanzar(sesion, codigo, "publicada", "Publicar oferta")


def cerrar_oferta(sesion: Sesion, codigo: str) -> dict[str, Any]:
    """Cierra una oferta: sigue visible como cerrada y deja de proponerse en el cruce."""
    return _avanzar(sesion, codigo, "cerrada", "Cerrar oferta")


def anular_oferta(sesion: Sesion, codigo: str, motivo: str) -> dict[str, Any]:
    """Anula una oferta propia con motivo, por ejemplo para corregirla. No se borra."""
    simulacion.exigir_operador(sesion, "Anular oferta")
    _oferta_propia(sesion, codigo)
    return _propia(sesion.repo("oferta").anular("oferta", codigo, motivo), _hoy(sesion))


def ofertas_de_mi_organizacion(sesion: Sesion) -> list[dict[str, Any]]:
    """Las ofertas de la organización de la sesión, con borradores y anuladas. Lo ven también los de consulta.

    Quien no es de una entidad recibe una lista vacía, como en toda lectura: no hay filas suyas que ver.
    """
    if not sesion.claims.es_de_entidad:
        return []
    filas = sesion.repo("oferta").listar(
        "oferta", filtros={"organizacion_id": str(sesion.claims.organizacion_id)}, incluir_anuladas=True)
    hoy = _hoy(sesion)
    return sorted((_propia(f, hoy) for f in filas), key=lambda o: str(o["creado_en"]), reverse=True)
