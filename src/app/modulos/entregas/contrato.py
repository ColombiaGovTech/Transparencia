"""Contrato público del módulo entregas (issues 18, 19 y 25).

Las funciones marcadas `# SIMULADO` escriben y leen por el repositorio de este módulo.
Como todavía no existe la tabla del historial de cambios de estado, este vive en
`nucleo.simulacion` (memoria del proceso). El carril dueño las reemplaza sin cambiar la
firma (ver docs/desarrollo/contratos.md).

Estados (docs/flujos/estados-de-la-entrega.md): programada, asignada, en_camino,
reportada ("entregada" según el entregador), confirmada y observada. La cancelación no
es un estado de la tabla: es una entrega anulada con motivo "cancelada: ..." y se pide
con `cambiar_estado(..., "cancelada")`.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any
from uuid import UUID

from ...nucleo import eventos, simulacion
from ...nucleo.claims import ROL_ENTREGADOR
from ...nucleo.datos.protocolo import Conflicto, Fila, NoEncontrado, Prohibido, Sesion, ValorInvalido
from ..identidad import contrato as identidad
from ..observatorio import contrato as observatorio
from ..registro import contrato as registro

ISSUES = (18, 19, 25)

ESTADOS = ("programada", "asignada", "en_camino", "reportada", "confirmada", "observada")
CANCELADA = "cancelada"
_TRANSICIONES: dict[str, set[str]] = {
    "programada": {"asignada", CANCELADA},
    "asignada": {"en_camino", CANCELADA},
    "en_camino": {"reportada", CANCELADA},  # a "confirmada" solo por QR; a "observada" si el beneficiario no acepta
    "reportada": {"observada"},
    "confirmada": {"observada"},
    "observada": set(),
}
_DEL_ENTREGADOR = {"en_camino", "reportada"}


# --------------------------------------------------------------------- lectura

# SIMULADO: lo reemplaza el issue #18
def listar_programas(sesion: Sesion) -> list[Fila]:
    """Programas vigentes de la organización de la sesión (solo entidad)."""
    return sesion.repo("entregas").listar("programa")


# SIMULADO: lo reemplaza el issue #18
def obtener_programa(sesion: Sesion, programa_id: UUID | str) -> Fila | None:
    """Un programa, o None si no existe o la sesión no puede verlo."""
    return _obtener("programa", programa_id, sesion)


# SIMULADO: lo reemplaza el issue #18
def obtener_jornada(sesion: Sesion, jornada_id: UUID | str) -> Fila | None:
    """Una jornada, o None si no existe o la sesión no puede verla."""
    return _obtener("jornada", jornada_id, sesion)


# SIMULADO: lo reemplaza el issue #18
def listar_entregas(
    sesion: Sesion,
    *,
    jornada_id: UUID | str | None = None,
    beneficiario_id: UUID | str | None = None,
    incluir_anuladas: bool = False,
) -> list[Fila]:
    """Entregas que la sesión alcanza a ver (el entregador, solo las suyas), con filtros opcionales."""
    filtros: dict[str, Any] = {}
    if jornada_id is not None:
        filtros["jornada_id"] = str(jornada_id)
    if beneficiario_id is not None:
        filtros["beneficiario_id"] = str(beneficiario_id)
    return sesion.repo("entregas").listar("entrega", filtros=filtros, incluir_anuladas=incluir_anuladas)


def _obtener(tabla: str, id: UUID | str, sesion: Sesion) -> Fila | None:
    try:
        return sesion.repo("entregas").obtener(tabla, id)
    except ValorInvalido:
        return None


def _entrega(sesion: Sesion, entrega_id: UUID | str) -> Fila:
    fila = _obtener("entrega", entrega_id, sesion)
    if fila is None:
        raise NoEncontrado("La entrega no existe o la sesión no puede verla.")
    if fila["anulado_en"] is not None:
        raise Conflicto("La entrega está anulada o cancelada y ya no cambia.")
    return fila


# SIMULADO: lo reemplaza el issue #19
def historial_de_entrega(sesion: Sesion, entrega_id: UUID) -> list[Fila]:
    """Cambios de estado de una entrega, del más antiguo al más reciente.

    La simulación solo conoce los cambios hechos desde que arrancó el proceso: la semilla
    no trae historial. Repetir una petición no agrega un segundo evento.
    """
    fila = _obtener("entrega", entrega_id, sesion)
    if fila is None:
        raise NoEncontrado("La entrega no existe o la sesión no puede verla.")
    with simulacion.lock:
        return [dict(e) for e in simulacion.historial_entregas.get(fila["id"], [])]


def _registrar(actor: Sesion, sesion: Sesion, entrega: Fila, estado_nuevo: str, **extra: Any) -> None:
    """Agrega el evento al historial y publica el cambio. `actor` es quien pidió el cambio; `sesion`, donde se escribe."""
    evento = {
        "estado_anterior": entrega["estado"],
        "estado_nuevo": estado_nuevo,
        "ocurrido_en": datetime.now(timezone.utc).isoformat(),
        "usuario_id": None if actor.claims.usuario_id is None else str(actor.claims.usuario_id),
        "rol": actor.claims.rol,
        **extra,
    }
    with simulacion.lock:
        simulacion.historial_entregas.setdefault(entrega["id"], []).append(evento)
    if evento["estado_anterior"] != estado_nuevo:
        eventos.publicar(
            eventos.EntregaCambioEstado(
                entrega_id=UUID(entrega["id"]),
                organizacion_id=UUID(entrega["organizacion_id"]),
                estado_anterior=entrega["estado"],
                estado_nuevo=estado_nuevo,
            ),
            sesion,
        )


# SIMULADO: lo reemplaza el issue #18
def lista_de_jornada(sesion: Sesion, jornada_id: UUID, *, incluir_anuladas: bool = False) -> list[Fila]:
    """Entregas de una jornada, de menor a mayor probabilidad de recepción previa.

    Es la lista que la entidad aprueba (flujo C, paso 1). El orden es orientativo: ordena,
    nunca excluye (regla 8). A un entregador, que no ve puntajes, se la devuelve en el
    orden de la base. Empata por identificador, así que el orden es siempre el mismo.
    """
    from ..puntaje import contrato as puntaje  # import perezoso: puntaje también lee entregas

    filas = listar_entregas(sesion, jornada_id=jornada_id, incluir_anuladas=incluir_anuladas)
    if not sesion.claims.es_de_entidad:
        return filas  # el entregador no ve la jornada ni puntajes: solo sus entregas, que la base ya filtró
    jornada = _obtener("jornada", jornada_id, sesion)
    if jornada is None:
        raise NoEncontrado("La jornada no existe o la sesión no puede verla.")
    orden = puntaje.ordenar_por_puntaje(
        sesion, UUID(jornada["programa_id"]), [UUID(f["beneficiario_id"]) for f in filas]
    )
    posicion = {str(b): i for i, b in reversed(list(enumerate(orden)))}  # el primer puesto de cada persona
    return sorted(filas, key=lambda f: (posicion[f["beneficiario_id"]], f["id"]))


# ------------------------------------------------------------------- escritura

# SIMULADO: lo reemplaza el issue #18
def crear_jornada(sesion: Sesion, *, programa_id: UUID, zona_codigo: str, nombre: str, fecha: date) -> Fila:
    """Crea una jornada de entregas en una zona."""
    if _obtener("programa", programa_id, sesion) is None:
        raise NoEncontrado("El programa no existe o la sesión no puede verlo.")
    if observatorio.obtener_zona(sesion, zona_codigo) is None:
        raise NoEncontrado("La zona no existe en la malla.")
    return sesion.repo("entregas").insertar(
        "jornada",
        {"programa_id": str(programa_id), "zona_codigo": zona_codigo, "nombre": nombre, "fecha": fecha},
    )


# SIMULADO: lo reemplaza el issue #18
def asignar_entregador(sesion: Sesion, entrega_id: UUID, entregador_id: UUID) -> Fila:
    """Asigna el entregador responsable; el estado pasa a 'asignada'."""
    entrega = _entrega(sesion, entrega_id)
    if identidad.obtener_entregador(sesion, entregador_id) is None:
        raise NoEncontrado("El entregador no existe o la sesión no puede verlo.")
    if entrega["estado"] not in ("programada", "asignada"):
        raise Conflicto("Solo se asigna entregador antes de que la entrega salga a ruta.")
    if entrega["estado"] == "asignada" and entrega["entregador_id"] == str(entregador_id):
        return entrega  # repetir no duplica
    nueva = sesion.repo("entregas").actualizar(
        "entrega", entrega_id, {"entregador_id": str(entregador_id), "estado": "asignada"}
    )
    _registrar(sesion, sesion, entrega, "asignada", entregador_id=str(entregador_id))
    return nueva


# SIMULADO: lo reemplaza el issue #19
def cambiar_estado(sesion: Sesion, entrega_id: UUID, estado_nuevo: str) -> Fila:
    """Agrega un evento al historial y publica `EntregaCambioEstado`. Repetir no duplica.

    Valida la transición del diagrama de estados. 'confirmada' solo llega por
    `confirmar_con_qr`. 'cancelada' anula la entrega con motivo. El entregador solo
    mueve sus propias entregas a 'en_camino' y 'reportada', y lo hace con su sesión: la
    política de la tabla entrega (en SQL, política y disparador) se lo permite.
    """
    if estado_nuevo not in (*ESTADOS, CANCELADA):
        raise ValorInvalido(f"Estado desconocido: {estado_nuevo!r}.")
    entrega = _entrega(sesion, entrega_id)  # el entregador solo ve las suyas: las ajenas son NoEncontrado
    if estado_nuevo == "confirmada":
        raise Prohibido("Solo se confirma con el escaneo de un QR válido (reglas 2 y 3).")
    if sesion.claims.rol == ROL_ENTREGADOR and estado_nuevo not in _DEL_ENTREGADOR:
        raise Prohibido("El entregador solo marca sus entregas en camino o reportadas.")
    if estado_nuevo == entrega["estado"]:
        return entrega  # repetir la misma petición no agrega un segundo evento
    if estado_nuevo not in _TRANSICIONES[entrega["estado"]]:
        raise Conflicto(f"No se pasa de {entrega['estado']} a {estado_nuevo}.")
    if estado_nuevo == "asignada" and entrega["entregador_id"] is None:
        raise Conflicto("Primero se asigna un entregador.")
    repo = sesion.repo("entregas")  # el entregador escribe con su propia sesión: la política de entrega lo permite
    if estado_nuevo == CANCELADA:
        nueva = repo.anular("entrega", entrega_id, "cancelada: la entidad la sacó de la jornada")
    else:
        nueva = repo.actualizar("entrega", entrega_id, {"estado": estado_nuevo})
    _registrar(sesion, sesion, entrega, estado_nuevo)
    return nueva


# SIMULADO: lo reemplaza el issue #19
def confirmar_con_qr(
    sesion: Sesion,
    entrega_id: UUID,
    codigo_qr: str,
    *,
    clave_idempotencia: str | None = None,
    aceptacion_beneficiario: bool = True,
) -> Fila:
    """Única vía a 'confirmada': el QR debe ser vigente y de esa entrega. Reglas 2 y 3.

    Se confirma desde 'en_camino' o 'reportada'. Errores, en el orden en que se evalúan:
    entrega inexistente o ajena, `NoEncontrado`; ya anulada o cancelada, `Conflicto`; QR que
    no existe, `ValorInvalido`; QR revocado o reemplazado, `Prohibido`; QR de otro
    beneficiario, `Conflicto`; entrega que no va en camino, `Conflicto`.

    Idempotencia: con la misma `clave_idempotencia`, una petición repetida devuelve el
    resultado de la primera y no agrega un evento. Sin clave, o con otra, confirmar una
    entrega que ya está confirmada es un `Conflicto`: un segundo intento se rechaza.

    `aceptacion_beneficiario=False` es el beneficiario que niega la entrega o reporta un
    problema: la entrega pasa a 'observada' para revisión humana y no se confirma. Por omisión
    es True para no romper a quien ya llamaba; la interfaz lo manda explícito.
    """
    llave = None if clave_idempotencia is None else (str(entrega_id), clave_idempotencia)
    if llave is not None:
        with simulacion.lock:
            previo = simulacion.claves_idempotencia.get(llave)
        if previo is not None and _obtener("entrega", entrega_id, sesion) is not None:
            return dict(previo)
    entrega = _entrega(sesion, entrega_id)
    if entrega["estado"] == "confirmada":
        raise Conflicto("La entrega ya fue confirmada.")
    if entrega["estado"] not in ("en_camino", "reportada"):
        raise Conflicto("Solo se confirma una entrega que va en camino o que el entregador reportó.")
    estado_qr = identidad.estado_del_qr(sesion, codigo_qr)
    if estado_qr == "inexistente":
        raise ValorInvalido("El QR no existe o no se reconoce.")
    if estado_qr == "revocado":
        raise Prohibido("El QR fue revocado o reemplazado por uno nuevo.")
    if str(identidad.resolver_qr(sesion, codigo_qr)) != entrega["beneficiario_id"]:
        raise Conflicto("El QR no pertenece al beneficiario de esta entrega.")
    nuevo_estado = "confirmada" if aceptacion_beneficiario else "observada"
    with simulacion.como_entidad(sesion) as escritura:  # simula la función con permisos propios del issue 19
        nueva = escritura.repo("entregas").actualizar("entrega", entrega_id, {"estado": nuevo_estado})
        escritura.repo("entregas").auditar(
            "entrega.confirmar" if aceptacion_beneficiario else "entrega.observar", "entrega", entrega_id, {"via": "qr"}
        )
        _registrar(sesion, escritura, entrega, nuevo_estado, via="qr")
    if llave is not None:
        with simulacion.lock:
            simulacion.claves_idempotencia[llave] = dict(nueva)
    return nueva


# ------------------------------------------------- jornada: candidatos e inclusión

# SIMULADO: lo reemplaza el issue #18
def candidatos_de_jornada(sesion: Sesion, jornada_id: UUID) -> list[Fila]:
    """Quién puede entrar a la jornada: las personas con negocio en su zona que aún no están en ella.

    Salen de menor a mayor probabilidad de recepción previa del tipo de apoyo del programa,
    con la probabilidad al lado (flujo C, paso 1). El orden es orientativo: nadie queda
    excluido por su puntaje. Incluye a quienes se registraron por su cuenta (registro
    ciudadano). Solo la entidad; el puntaje no lo ve nadie más.
    """
    from ..puntaje import contrato as puntaje  # import perezoso: puntaje también lee entregas

    simulacion.exigir_entidad(sesion, "Los candidatos de una jornada")
    jornada = _obtener("jornada", jornada_id, sesion)
    if jornada is None:
        raise NoEncontrado("La jornada no existe o la sesión no puede verla.")
    ya = {e["beneficiario_id"] for e in listar_entregas(sesion, jornada_id=jornada_id)}
    negocios: dict[str, list[str]] = {}
    for n in registro.negocios_de_zona(sesion, jornada["zona_codigo"]):
        if n["beneficiario_id"] not in ya:
            negocios.setdefault(n["beneficiario_id"], []).append(n["id"])
    filas = puntaje.puntajes_ordenados(sesion, UUID(jornada["programa_id"]), [UUID(b) for b in negocios])
    return [
        {
            "beneficiario_id": f["beneficiario_id"], "jornada_id": jornada["id"], "zona_codigo": jornada["zona_codigo"],
            "negocio_ids": negocios[f["beneficiario_id"]], "probabilidad": f["probabilidad"], "porcentaje": f["porcentaje"],
        }
        for f in filas
    ]


# SIMULADO: lo reemplaza el issue #18
def incluir_en_jornada(sesion: Sesion, jornada_id: UUID, beneficiario_ids: list[UUID]) -> list[Fila]:
    """Incluye beneficiarios en la jornada: una entrega 'programada' por cada uno, en el orden recibido.

    Quien ya tiene una entrega vigente en la jornada no se duplica: se devuelve la que tiene.
    Si alguno no existe o no se ve, no se incluye a nadie. La entidad aprueba la lista final
    y puede incluir a cualquiera, con cualquier puntaje (regla 8).
    """
    simulacion.exigir_operador(sesion, "Incluir en una jornada")
    jornada = _obtener("jornada", jornada_id, sesion)
    if jornada is None:
        raise NoEncontrado("La jornada no existe o la sesión no puede verla.")
    vigentes = {e["beneficiario_id"]: e for e in listar_entregas(sesion, jornada_id=jornada_id)}
    for b in beneficiario_ids:  # se valida todo antes de escribir: no entra nadie si uno falla
        if identidad.obtener_beneficiario(sesion, b) is None:
            raise NoEncontrado("Un beneficiario no existe o la sesión no puede verlo.")
    resultado: list[Fila] = []
    for b in beneficiario_ids:
        if str(b) not in vigentes:
            nueva = sesion.repo("entregas").insertar(
                "entrega", {"jornada_id": jornada["id"], "beneficiario_id": str(b), "estado": "programada"}
            )
            vigentes[str(b)] = nueva
            with simulacion.lock:
                simulacion.historial_entregas.setdefault(nueva["id"], []).append({
                    "estado_anterior": None, "estado_nuevo": "programada",
                    "ocurrido_en": datetime.now(timezone.utc).isoformat(),
                    "usuario_id": None if sesion.claims.usuario_id is None else str(sesion.claims.usuario_id),
                    "rol": sesion.claims.rol,
                })
            eventos.publicar(
                eventos.EntregaCambioEstado(
                    entrega_id=UUID(nueva["id"]), organizacion_id=UUID(nueva["organizacion_id"]),
                    estado_anterior=None, estado_nuevo="programada",
                ),
                sesion,
            )
        resultado.append(vigentes[str(b)])
    return resultado


# SIMULADO: lo reemplaza el issue #18
def conteos_confirmadas_por_zona(sesion: Sesion) -> dict[str, dict[str, int]]:
    """Entregas confirmadas por zona de la jornada, de la organización de la sesión, para el observatorio.

    Cada zona trae `entregas` (cuántas) y `personas` (cuántas personas distintas): el
    observatorio publica por personas y suprime con menos de 5. Solo cuentan las
    confirmadas con QR; una reportada nunca suma. Sin las zonas que no tienen ninguna.
    """
    zona_de = {j["id"]: j["zona_codigo"] for j in sesion.repo("entregas").listar("jornada")}
    entregas_por_zona: dict[str, list[str]] = {}
    for e in listar_entregas(sesion):
        if e["estado"] == "confirmada" and e["jornada_id"] in zona_de:
            entregas_por_zona.setdefault(zona_de[e["jornada_id"]], []).append(e["beneficiario_id"])
    return {z: {"entregas": len(b), "personas": len(set(b))} for z, b in sorted(entregas_por_zona.items())}
