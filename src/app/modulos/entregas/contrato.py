"""Contrato público del módulo entregas (issues 18, 19 y 25).

Las funciones marcadas `# SIMULADO` escriben y leen por el repositorio de este módulo.
Como todavía no existe la tabla del historial de cambios de estado, este vive en
`nucleo.simulacion` (memoria del proceso), igual que las claves de idempotencia. El
carril dueño las reemplaza sin cambiar la firma (ver docs/desarrollo/contratos.md).

Estados (docs/flujos/estados-de-la-entrega.md): programada, asignada, en_camino,
reportada ("entregada" según el entregador), confirmada y observada. La cancelación no
es un estado de la tabla: es una entrega anulada con motivo "cancelada: ..." y se pide
con `cambiar_estado(..., "cancelada")`.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, NoReturn
from uuid import UUID

from ...nucleo import configuracion, datos, eventos, simulacion
from ...nucleo.claims import ROL_ADMIN, ROL_COMERCIANTE, ROL_ENTIDAD, ROL_ENTREGADOR
from ...nucleo.datos.protocolo import Conflicto, Fila, NoEncontrado, Prohibido, Sesion, ValorInvalido
from ..auditoria import contrato as auditoria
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

# Textos fijados en el issue 19 (CA-5, CA-6, CA-7 y CL-3). Un QR que el sistema no conoce recibe el
# mismo texto que uno ajeno, para que el rechazo no revele si el identificador existió.
TEXTO_QR_AJENO = "Este QR no corresponde a esta entrega."
TEXTO_QR_REVOCADO = "Este QR ya no es válido."
TEXTO_YA_CONFIRMADA = "Esta entrega ya fue confirmada."
TEXTO_EN_REVISION = "Esta entrega está en revisión"
TEXTO_ERROR_GUARDADO_RESPUESTA = "No pudimos guardar su respuesta. Intente de nuevo en unos minutos."
VIGENCIA_ACEPTACION_MINUTOS_DEFECTO = 10
SESION_ENTREGADOR = "entregador"
SESION_BENEFICIARIO = "beneficiario"
NOMBRES_DE_ESTADO = {
    "programada": "Programada", "asignada": "Asignada", "en_camino": "En camino",
    "reportada": "Reportada", "confirmada": "Confirmada", "observada": "Observada",
}
MOTIVOS_ALTERNATIVOS = {"sin_telefono": "sin teléfono", "sin_qr": "sin QR", "qr_ilegible": "QR ilegible"}
MOTIVOS_DE_OBSERVACION = {"no_recibi": "No recibí esta entrega", "problema": "Reportar un problema"}
RESULTADOS = ("se_sostiene", "se_desestima")
ORIGEN_ALTERNATIVO = "confirmación alternativa"
ORIGEN_SIN_ACEPTACION = "el beneficiario no aceptó"
ORIGEN_BENEFICIARIO = "reporte del beneficiario"
MARCA_DESACTIVADO = "entregador desactivado"
MAX_NOTA = 280
MAX_CLAVE = 200
_ESCANEABLES = ("en_camino", "reportada")
_OBSERVABLES_POR_EL_BENEFICIARIO = ("reportada", "confirmada")
_VUELVE_A = ("en_camino", "reportada", "confirmada")
_CON_ENTREGADOR_DESACTIVADO = ("asignada", "en_camino", "reportada")


def _texto_no_escaneable(estado: str) -> str:
    return f"Esta entrega está en estado {NOMBRES_DE_ESTADO[estado]} y no se puede escanear."


def _llave(sesion: Sesion, entrega_id: UUID | str, operacion: str, clave: str | None) -> tuple[str, str] | None:
    """Llave de idempotencia de una petición: entrega, operación, quien la pide y su clave (CA-8).

    Sin clave no hay llave. Una clave vale para una operación de una persona sobre una entrega:
    usarla en otra operación, o por otra persona, no devuelve el resultado ajeno.
    """
    limpia = (clave or "").strip()
    if len(limpia) > MAX_CLAVE:
        raise ValorInvalido(f"La clave de idempotencia admite hasta {MAX_CLAVE} caracteres.")
    if not limpia:
        return None
    quien = "-" if sesion.claims.usuario_id is None else str(sesion.claims.usuario_id)
    return str(entrega_id), f"{operacion}:{quien}:{limpia}"


def _repetida(llave: tuple[str, str] | None) -> Fila | None:
    if llave is None:
        return None
    with simulacion.lock:
        previo = simulacion.claves_idempotencia.get(llave)
    return None if previo is None else dict(previo)


def _recordar(llave: tuple[str, str] | None, resultado: Fila) -> None:
    """Guarda el resultado de una petición que salió bien; una que falla no consume la clave."""
    if llave is not None:
        with simulacion.lock:
            simulacion.claves_idempotencia[llave] = dict(resultado)


# --------------------------------------------------------------------- lectura

def listar_programas(sesion: Sesion) -> list[Fila]:
    """Programas vigentes de la organización de la sesión (solo entidad)."""
    return sesion.repo("entregas").listar("programa")


def obtener_programa(sesion: Sesion, programa_id: UUID | str) -> Fila | None:
    """Un programa, o None si no existe o la sesión no puede verlo."""
    return _obtener("programa", programa_id, sesion)


def obtener_jornada(sesion: Sesion, jornada_id: UUID | str) -> Fila | None:
    """Una jornada, o None si no existe o la sesión no puede verla."""
    return _obtener("jornada", jornada_id, sesion)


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


def lista_de_jornada(sesion: Sesion, jornada_id: UUID, *, incluir_anuladas: bool = False) -> list[Fila]:
    """Entregas de una jornada, de menor a mayor probabilidad de recepción previa.

    Es la lista que la entidad aprueba (flujo C, paso 1). El orden es orientativo: ordena,
    nunca excluye (regla 8). A un entregador, que no ve puntajes, se la devuelve en el
    orden de la base. Empata por identificador, así que el orden es siempre el mismo.

    A la entidad cada fila trae además `entregador_desactivado` (el entregador de una entrega
    asignada, en camino o reportada se desactivó), `marca` ("entregador desactivado" si la
    entrega ya salió: en camino o reportada) y `disponible_para_reasignar` (asignada, que
    todavía no salió). La entidad las atiende con `asignar_entregador`, `reasignar_entrega` o
    `cancelar_entrega` (CA-22); ninguna se borra.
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
    ordenadas = sorted(filas, key=lambda f: (posicion[f["beneficiario_id"]], f["id"]))
    desactivados: dict[str, bool] = {}
    for f in ordenadas:  # CA-22: lo que la entidad debe atender cuando un entregador se desactiva
        sin_entregador = f["estado"] in _CON_ENTREGADOR_DESACTIVADO and _entregador_desactivado(sesion, f, desactivados)
        f["entregador_desactivado"] = sin_entregador
        f["marca"] = MARCA_DESACTIVADO if sin_entregador and f["estado"] in _DEL_ENTREGADOR else None
        f["disponible_para_reasignar"] = sin_entregador and f["estado"] == "asignada"
    return ordenadas


# ------------------------------------------------------------------- escritura

MENSAJE_PERIODO = "La fecha de fin debe ser posterior a la de inicio."
MENSAJE_SIN_CANDIDATOS = "No hay beneficiarios en esta zona."
SIN_DATO = "sin dato"
_ANTES_DE_SALIR = ("programada", "asignada")
_ENTREGADAS = ("reportada", "confirmada", "observada")


def crear_programa(
    sesion: Sesion, *, nombre: str, tipo_apoyo: str, periodo_inicio: date, periodo_fin: date
) -> Fila:
    """Crea un programa de la organización con su periodo (CA-13). El puntaje usa ese periodo.

    Solo quien opera la entidad (entidad o admin). Un periodo que termina antes de empezar
    se rechaza con `MENSAJE_PERIODO` (CL-8). Queda en la auditoría por el repositorio.
    """
    simulacion.exigir_operador(sesion, "Crear un programa")
    nombre_limpio = (nombre or "").strip()
    tipo_limpio = (tipo_apoyo or "").strip()
    if not nombre_limpio:
        raise ValorInvalido("El nombre del programa es obligatorio.")
    if not tipo_limpio:
        raise ValorInvalido("El tipo de apoyo del programa es obligatorio.")
    if periodo_fin < periodo_inicio:
        raise ValorInvalido(MENSAJE_PERIODO)
    return sesion.repo("entregas").insertar(
        "programa",
        {"nombre": nombre_limpio, "tipo_apoyo": tipo_limpio, "periodo_inicio": periodo_inicio, "periodo_fin": periodo_fin},
    )


def _jornada_abierta(sesion: Sesion, jornada_id: UUID | str) -> Fila:
    """La jornada visible y sin cancelar. Una jornada cancelada es una jornada anulada con motivo."""
    jornada = _obtener("jornada", jornada_id, sesion)
    if jornada is None:
        raise NoEncontrado("La jornada no existe o la sesión no puede verla.")
    if jornada["anulado_en"] is not None:
        raise Conflicto("La jornada está cancelada y no admite cambios.")
    return jornada


def crear_jornada(sesion: Sesion, *, programa_id: UUID, zona_codigo: str, nombre: str, fecha: date) -> Fila:
    """Crea una jornada de entregas en una zona de la malla, para un programa de la entidad.

    Solo quien opera la entidad. El programa debe ser visible para la sesión (de otra
    entidad es `NoEncontrado`) y la zona debe existir en la malla del observatorio.
    """
    programa = _obtener("programa", programa_id, sesion)
    if programa is None or programa["anulado_en"] is not None:
        raise NoEncontrado("El programa no existe o la sesión no puede verlo.")
    simulacion.exigir_operador(sesion, "Crear una jornada")  # quien no ve el programa ya recibió NoEncontrado
    nombre_limpio = (nombre or "").strip()
    if not nombre_limpio:
        raise ValorInvalido("El nombre de la jornada es obligatorio.")
    if observatorio.obtener_zona(sesion, zona_codigo) is None:
        raise NoEncontrado("La zona no existe en la malla.")
    return sesion.repo("entregas").insertar(
        "jornada",
        {"programa_id": str(programa_id), "zona_codigo": zona_codigo, "nombre": nombre_limpio, "fecha": fecha},
    )


def _entregador_vigente(sesion: Sesion, entregador_id: UUID | str) -> Fila:
    """El entregador de la organización, sin anular (CL-5). Uno desactivado no recibe entregas."""
    fila = identidad.obtener_entregador(sesion, entregador_id)
    if fila is None:
        raise NoEncontrado("El entregador no existe o la sesión no puede verlo.")
    if fila.get("anulado_en") is not None:
        raise Conflicto("El entregador está desactivado y no recibe entregas.")
    return fila


def _validar_asignacion(sesion: Sesion, entrega_id: UUID | str) -> Fila:
    entrega = _entrega(sesion, entrega_id)
    if entrega["estado"] not in _ANTES_DE_SALIR:
        raise Conflicto("Solo se asigna entregador antes de que la entrega salga a ruta.")
    _jornada_abierta(sesion, entrega["jornada_id"])
    return entrega


def _asignar(sesion: Sesion, entrega: Fila, entregador_id: UUID | str) -> Fila:
    if entrega["estado"] == "asignada" and entrega["entregador_id"] == str(entregador_id):
        return entrega  # repetir no duplica
    nueva = sesion.repo("entregas").actualizar(
        "entrega", entrega["id"], {"entregador_id": str(entregador_id), "estado": "asignada"}
    )
    _registrar(sesion, sesion, entrega, "asignada", entregador_id=str(entregador_id))
    return nueva


def asignar_entregador(sesion: Sesion, entrega_id: UUID, entregador_id: UUID) -> Fila:
    """Asigna el entregador responsable; el estado pasa a 'asignada' (CA-6).

    Solo antes de que la entrega salga a ruta (CL-6), en una jornada sin cancelar y con un
    entregador vigente de la organización (CL-5). Si algo falla, la entrega queda como
    estaba. Repetir la misma asignación no agrega un segundo evento.
    """
    simulacion.exigir_operador(sesion, "Asignar un entregador")
    entrega = _validar_asignacion(sesion, entrega_id)
    _entregador_vigente(sesion, entregador_id)
    return _asignar(sesion, entrega, entregador_id)


def asignar_entregador_a_varias(sesion: Sesion, entrega_ids: list[UUID], entregador_id: UUID) -> list[Fila]:
    """Asigna un entregador a varias entregas a la vez; cada una recibe su propio evento y su auditoría (CA-6).

    Se valida todo antes de escribir: si una entrega no se puede asignar, no se asigna
    ninguna. Una entrega repetida en la lista cuenta una vez.
    """
    simulacion.exigir_operador(sesion, "Asignar un entregador")
    if not entrega_ids:
        raise ValorInvalido("Seleccione al menos una entrega.")
    _entregador_vigente(sesion, entregador_id)
    entregas = [_validar_asignacion(sesion, e) for e in dict.fromkeys(entrega_ids)]
    return [_asignar(sesion, e, entregador_id) for e in entregas]


def quitar_de_jornada(sesion: Sesion, entrega_id: UUID, motivo: str | None = None) -> Fila:
    """Quita a un beneficiario de la lista: anula su entrega sin borrarla (CA-4).

    No pide justificación: si no llega motivo, queda uno fijo. Solo antes de que la entrega
    salga a ruta (CL-6); después sigue su curso y la resuelve el escaneo (#19). El
    historial recibe el evento de cancelación.
    """
    simulacion.exigir_operador(sesion, "Quitar de una jornada")
    entrega = _entrega(sesion, entrega_id)
    if entrega["estado"] not in _ANTES_DE_SALIR:
        raise Conflicto("La entrega ya salió a ruta: no se quita de la lista desde aquí.")
    _jornada_abierta(sesion, entrega["jornada_id"])
    texto = (motivo or "").strip() or "la entidad la quitó de la lista"
    nueva = sesion.repo("entregas").anular("entrega", entrega["id"], f"quitada de la jornada: {texto}")
    _registrar(sesion, sesion, entrega, CANCELADA, motivo=texto)
    return nueva


def cancelar_jornada(sesion: Sesion, jornada_id: UUID, motivo: str) -> dict[str, Any]:
    """Cancela una jornada con motivo: anula sus entregas que no han salido de 'asignada' (CA-15).

    Cada entrega anulada lleva fecha, autor y el motivo "cancelada: ...", y su historial el
    evento de cancelación; ninguna se borra. Las que ya salieron a ruta siguen su curso y se
    devuelven en `siguen` para que la entidad sepa cuáles son (CL-10). La jornada misma queda
    anulada con el mismo motivo, así que no admite inclusiones ni asignaciones.
    """
    simulacion.exigir_operador(sesion, "Cancelar una jornada")
    texto = (motivo or "").strip()
    if not texto:
        raise ValorInvalido("Cancelar una jornada exige un motivo.")
    jornada = _jornada_abierta(sesion, jornada_id)
    repo = sesion.repo("entregas")
    # Primero la jornada y después sus entregas: con el candado de la migración 0003, una
    # inclusión concurrente o espera y ve la jornada cancelada, o entra antes y se anula aquí.
    cancelada = repo.anular("jornada", jornada["id"], f"cancelada: {texto}")
    anuladas: list[str] = []
    siguen: list[str] = []
    for entrega in listar_entregas(sesion, jornada_id=jornada["id"]):
        if entrega["estado"] in _ANTES_DE_SALIR:
            repo.anular("entrega", entrega["id"], f"cancelada: {texto}")
            _registrar(sesion, sesion, entrega, CANCELADA, motivo=texto)
            anuladas.append(entrega["id"])
        else:
            siguen.append(entrega["id"])
    repo.auditar("jornada.cancelar", "jornada", jornada["id"], {"anuladas": len(anuladas), "siguen": len(siguen)})
    return {"jornada": cancelada, "anuladas": anuladas, "siguen": siguen}


# SIMULADO: lo reemplaza el issue #19
def cambiar_estado(
    sesion: Sesion, entrega_id: UUID, estado_nuevo: str, *, clave_idempotencia: str | None = None
) -> Fila:
    """Agrega un evento al historial y publica `EntregaCambioEstado`. Repetir no duplica.

    Valida la transición del diagrama de estados (CA-11). 'confirmada' solo llega por
    `confirmar_con_qr` (CA-10). 'cancelada' anula la entrega con motivo. El entregador solo
    mueve sus propias entregas a 'en_camino' y 'reportada' (CA-1, CA-2), y lo hace con su
    sesión: la política de la tabla entrega (en SQL, política y disparador) se lo permite.

    Idempotencia (CA-8): con la misma `clave_idempotencia` de la misma persona, una petición
    repetida por la red devuelve el resultado de la primera y no agrega un evento. Una
    petición que falla no consume la clave. Cada cambio queda en la auditoría con quién y
    de qué estado a cuál (CA-18).
    """
    if estado_nuevo not in (*ESTADOS, CANCELADA):
        raise ValorInvalido(f"Estado desconocido: {estado_nuevo!r}.")
    llave = _llave(sesion, entrega_id, "estado", clave_idempotencia)
    previo = _repetida(llave)
    if previo is not None and _obtener("entrega", entrega_id, sesion) is not None:
        return previo
    entrega = _entrega(sesion, entrega_id)  # el entregador solo ve las suyas: las ajenas son NoEncontrado
    if estado_nuevo == "confirmada":
        raise Prohibido("Solo se confirma con el escaneo de un QR válido (reglas 2 y 3).")
    if sesion.claims.rol == ROL_ENTREGADOR and estado_nuevo not in _DEL_ENTREGADOR:
        raise Prohibido("El entregador solo marca sus entregas en camino o reportadas.")
    if estado_nuevo == entrega["estado"]:
        _recordar(llave, entrega)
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
    repo.auditar("entrega.estado", "entrega", entrega["id"], {"de": entrega["estado"], "a": estado_nuevo})
    _registrar(sesion, sesion, entrega, estado_nuevo)
    _recordar(llave, nueva)
    return nueva


# ------------------------------------------------------- escaneo y confirmación

def _exigir_quien_escanea(sesion: Sesion) -> None:
    """Escanea y confirma el entregador; la entidad que opera también puede. `consulta` y comerciante, no."""
    if sesion.claims.rol not in (ROL_ENTREGADOR, ROL_ENTIDAD, ROL_ADMIN):
        raise Prohibido("Escanear un QR y confirmar una entrega es del entregador.")


def _rechazar(sesion: Sesion, entrega: Fila, motivo: str, error: Exception, *, via: str) -> NoReturn:
    """Deja el intento rechazado en la auditoría y lanza el error (CL-6).

    El asiento se escribe en una transacción aparte, que se confirma antes de lanzar el error,
    para que no se pierda cuando la transacción de la petición se revierte. Debe llamarse
    antes de cualquier escritura de la transacción de la petición. El detalle lleva el motivo,
    el estado y la vía; nunca el código del QR (CA-16) ni datos personales.
    """
    with datos.sesion(sesion.claims) as aparte:
        auditoria.registrar(
            aparte, "entrega.escaneo_rechazado", "entrega", entrega["id"],
            {"motivo": motivo, "estado": entrega["estado"], "via": via},
        )
    raise error


def _validar_qr(sesion: Sesion, entrega: Fila, codigo_qr: str, *, via: str) -> None:
    """Escaneo válido: la entrega se puede escanear y el QR es vigente y de su beneficiario.

    Errores, en este orden (cada uno con el texto fijado en el issue): entrega ya confirmada,
    `Conflicto` (CA-7); entrega que no va en camino ni reportada, `Conflicto` (CL-3); QR
    desconocido o de otro beneficiario, `Conflicto` con el mismo texto y el mismo código HTTP,
    para que el rechazo no revele si el identificador existió (CA-5); QR revocado o
    reemplazado, `Prohibido` (CA-6). Cada rechazo queda en la auditoría.
    """
    estado = entrega["estado"]
    if estado == "confirmada":
        _rechazar(sesion, entrega, "ya_confirmada", Conflicto(TEXTO_YA_CONFIRMADA), via=via)
    if estado not in _ESCANEABLES:
        _rechazar(sesion, entrega, "estado_no_escaneable", Conflicto(_texto_no_escaneable(estado)), via=via)
    codigo = codigo_qr if isinstance(codigo_qr, str) else ""
    resuelto_real = registro.resolver_qr(sesion, codigo)
    if resuelto_real is not None:
        if str(resuelto_real) != entrega["beneficiario_id"]:
            _rechazar(sesion, entrega, "qr_ajeno", Conflicto(TEXTO_QR_AJENO), via=via)
        return
    estado_qr = identidad.estado_del_qr(sesion, codigo)
    if estado_qr == "inexistente":
        _rechazar(sesion, entrega, "qr_desconocido", Conflicto(TEXTO_QR_AJENO), via=via)
    if estado_qr == "revocado":
        _rechazar(sesion, entrega, "qr_revocado", Prohibido(TEXTO_QR_REVOCADO), via=via)
    if str(identidad.resolver_qr(sesion, codigo)) != entrega["beneficiario_id"]:
        _rechazar(sesion, entrega, "qr_ajeno", Conflicto(TEXTO_QR_AJENO), via=via)


def _nombre_del_negocio(negocios: list[Fila], jornada: Fila) -> str:
    en_zona = [n for n in negocios if n.get("zona_codigo") == jornada.get("zona_codigo")] or negocios
    return "; ".join(n["nombre"] for n in en_zona) or SIN_DATO


# SIMULADO: lo reemplaza el issue #19
def escanear_qr(sesion: Sesion, entrega_id: UUID, codigo_qr: str) -> Fila:
    """Valida el QR de la entrega sin confirmarla y devuelve solo negocio, apoyo y entidad (CA-3).

    Es el primer paso: el beneficiario presente ve esos tres datos y acepta en un segundo paso
    (`confirmar_con_qr`). No cambia la entrega, no guarda ni devuelve el código (CA-16) y deja
    en la auditoría el intento que se rechaza (CL-6). Errores y textos: `_validar_qr`. Una
    entrega que no es de quien escanea es `NoEncontrado` (CA-15).

    El entregador no lee negocios, jornadas ni la organización por política: igual que
    `mis_entregas`, la simulación lee esos tres datos con permisos propios
    (`simulacion.como_entidad`) y solo después de comprobar con su propia sesión que la
    entrega es suya. En PostgreSQL lo reemplaza una función SQL con permisos propios.
    """
    _exigir_quien_escanea(sesion)
    entrega = _entrega(sesion, entrega_id)
    _validar_qr(sesion, entrega, codigo_qr, via="escaneo")
    with simulacion.como_entidad(sesion) as lectura:
        jornada = _obtener("jornada", entrega["jornada_id"], lectura) or {}
        programa = (_obtener("programa", jornada["programa_id"], lectura) if jornada else None) or {}
        negocios = registro.listar_negocios(lectura, UUID(entrega["beneficiario_id"]))
    organizacion = identidad.obtener_organizacion(sesion, entrega["organizacion_id"]) or {}
    vista = {
        "negocio": _nombre_del_negocio(negocios, jornada),
        "apoyo": programa.get("tipo_apoyo") or SIN_DATO,
        "entidad": organizacion.get("nombre") or SIN_DATO,
    }
    _registrar_aceptacion_pendiente(entrega, vista, jornada.get("fecha"))
    return vista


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
    entrega inexistente o ajena, `NoEncontrado`; ya anulada o cancelada, `Conflicto`; ya
    confirmada, `Conflicto` ("Esta entrega ya fue confirmada."); que no vaya en camino ni
    reportada, `Conflicto`; QR desconocido o de otro beneficiario, `Conflicto` ("Este QR no
    corresponde a esta entrega."); QR revocado o reemplazado, `Prohibido` ("Este QR ya no es
    válido."). Los rechazos del escaneo quedan en la auditoría aunque la transacción se revierta.

    Idempotencia: con la misma `clave_idempotencia`, una petición repetida devuelve el
    resultado de la primera y no agrega un evento. Sin clave, o con otra, confirmar una
    entrega que ya está confirmada es un `Conflicto`: un segundo intento se rechaza.

    `aceptacion_beneficiario=False` es el beneficiario que niega la entrega o reporta un
    problema: la entrega pasa a 'observada' para revisión humana y no se confirma. Por omisión
    es True para no romper a quien ya llamaba; la interfaz lo manda explícito.

    Al confirmar quedan beneficiario, entrega, entregador, hora y quién en el historial y en la
    auditoría (CA-4). Nunca se guarda el código del QR (CA-16).
    """
    _exigir_quien_escanea(sesion)
    llave = _llave(sesion, entrega_id, "confirmacion", clave_idempotencia)
    previo = _repetida(llave)
    if previo is not None and _obtener("entrega", entrega_id, sesion) is not None:
        return previo
    entrega = _entrega(sesion, entrega_id)
    _validar_qr(sesion, entrega, codigo_qr, via="confirmacion")
    nuevo_estado = "confirmada" if aceptacion_beneficiario else "observada"
    quien = {"beneficiario_id": entrega["beneficiario_id"], "entregador_id": entrega["entregador_id"]}
    with simulacion.como_entidad(sesion) as escritura:  # simula la función con permisos propios del issue 19
        repo = escritura.repo("entregas")
        nueva = repo.actualizar(  # fija el entregador validado: si lo reasignaron entre tanto, la base lo rechaza (0004)
            "entrega", entrega["id"], {"estado": nuevo_estado, "entregador_id": entrega["entregador_id"]}
        )
        repo.auditar(
            "entrega.confirmar" if aceptacion_beneficiario else "entrega.observar", "entrega", entrega["id"],
            {"via": "qr", "de": entrega["estado"], "actor_rol": sesion.claims.rol,
             **({"sesion_aceptacion": SESION_ENTREGADOR} if aceptacion_beneficiario else {}), **quien},
        )
        _registrar(
            sesion, escritura, entrega, nuevo_estado, via="qr", **quien,
            **({"sesion_aceptacion": SESION_ENTREGADOR} if aceptacion_beneficiario else {"origen": ORIGEN_SIN_ACEPTACION}),
        )
    with simulacion.lock:
        simulacion.aceptaciones_pendientes.pop(entrega["id"], None)
    _recordar(llave, nueva)
    return nueva


# SIMULADO: lo reemplaza el issue #19
def confirmar_sin_qr(
    sesion: Sesion, entrega_id: UUID, *, motivo: str, nota: str, clave_idempotencia: str | None = None
) -> Fila:
    """Procedimiento alternativo del entregador cuando no hay teléfono o QR (CA-14). Nunca confirma.

    `motivo` es uno de `MOTIVOS_ALTERNATIVOS` (sin_telefono, sin_qr, qr_ilegible) y `nota` un
    texto breve. La entrega se registra como 'reportada' (si venía en camino) y pasa a
    'observada' con el origen "confirmación alternativa": queda para revisión humana, no
    figura como confirmada ni como verificada, y la entidad la autoriza o la descarta al
    resolver la observación (`resolver_observacion`). Solo el entregador de la entrega, y solo
    desde 'en_camino' o 'reportada'. Repetir con la misma clave devuelve el resultado de la
    primera. La nota queda en el historial y no en la auditoría, porque puede traer datos
    personales.
    """
    if sesion.claims.rol != ROL_ENTREGADOR:
        raise Prohibido("El procedimiento alternativo lo inicia el entregador.")
    if motivo not in MOTIVOS_ALTERNATIVOS:
        raise ValorInvalido("El motivo debe ser uno de: " + ", ".join(MOTIVOS_ALTERNATIVOS.values()) + ".")
    texto = _nota(nota)
    llave = _llave(sesion, entrega_id, "alternativa", clave_idempotencia)
    previo = _repetida(llave)
    if previo is not None and _obtener("entrega", entrega_id, sesion) is not None:
        return previo
    entrega = _entrega(sesion, entrega_id)
    if entrega["estado"] == "confirmada":
        _rechazar(sesion, entrega, "ya_confirmada", Conflicto(TEXTO_YA_CONFIRMADA), via="alternativa")
    if entrega["estado"] not in _ESCANEABLES:
        _rechazar(
            sesion, entrega, "estado_no_admite_alternativa",
            Conflicto(f"Esta entrega está en estado {NOMBRES_DE_ESTADO[entrega['estado']]} y no admite el procedimiento alternativo."),
            via="alternativa",
        )
    detalle = {"origen": ORIGEN_ALTERNATIVO, "motivo": motivo, "nota": texto}
    with simulacion.como_entidad(sesion) as escritura:  # el entregador no pasa de reportada a observada por política
        repo = escritura.repo("entregas")
        actual = entrega
        if actual["estado"] == "en_camino":
            repo.actualizar("entrega", entrega["id"], {"estado": "reportada", "entregador_id": entrega["entregador_id"]})
            _registrar(sesion, escritura, actual, "reportada", **detalle)
            actual = {**actual, "estado": "reportada"}
        nueva = repo.actualizar("entrega", entrega["id"], {"estado": "observada", "entregador_id": entrega["entregador_id"]})
        repo.auditar(
            "entrega.confirmacion_alternativa", "entrega", entrega["id"],
            {"origen": ORIGEN_ALTERNATIVO, "motivo": motivo, "de": entrega["estado"], "actor_rol": sesion.claims.rol},
        )
        _registrar(sesion, escritura, actual, "observada", **detalle)
    _recordar(llave, nueva)
    return nueva


# --------------------------------------------- observación, resolución y apoyos

def _nota(nota: str) -> str:
    texto = " ".join((nota or "").split())
    if not texto:
        raise ValorInvalido("Escriba una nota breve.")
    if len(texto) > MAX_NOTA:
        raise ValorInvalido(f"La nota admite hasta {MAX_NOTA} caracteres.")
    return texto


def _vista_de_apoyo(lectura: Sesion, entrega: Fila) -> Fila:
    """Lo que el comerciante ve de una entrega suya: estado, entidad y apoyo. Sin puntajes (CA-19)."""
    jornada = _obtener("jornada", entrega["jornada_id"], lectura) or {}
    programa = (_obtener("programa", jornada["programa_id"], lectura) if jornada else None) or {}
    organizacion = identidad.obtener_organizacion(lectura, entrega["organizacion_id"]) or {}
    return {
        "id": entrega["id"],
        "estado": entrega["estado"],
        "entidad": organizacion.get("nombre") or SIN_DATO,
        "apoyo": programa.get("tipo_apoyo") or SIN_DATO,
        "fecha": jornada.get("fecha"),
        "puede_reportar": entrega["estado"] in _OBSERVABLES_POR_EL_BENEFICIARIO,
    }


def _propias_del_comerciante(sesion: Sesion) -> set[str]:
    if sesion.claims.rol != ROL_COMERCIANTE:
        raise Prohibido("Mis apoyos es solo del comerciante.")
    return {b["id"] for b in identidad.listar_beneficiarios(sesion)}


# SIMULADO: lo reemplaza el issue #19
def mis_apoyos(sesion: Sesion) -> list[Fila]:
    """Las entregas del comerciante en estado reportada, confirmada u observada (CA-13, CA-19).

    Cada fila trae `id`, `estado`, `entidad`, `apoyo`, `fecha` de la jornada y si `puede_reportar`
    un problema. No trae puntajes ni datos de otras personas, de otros negocios ni de quien
    entregó. Salen primero las más recientes.

    Las entregas son de la entidad y la política de la tabla no las deja leer al comerciante:
    la simulación las lee con una sesión de entidad por organización
    (`simulacion.sesiones_por_organizacion`) y devuelve solo esas columnas. En PostgreSQL lo
    reemplaza una función SQL con permisos propios (pedido al carril 1).
    """
    if sesion.claims.rol != ROL_COMERCIANTE:
        return []  # como toda lectura: a quien no le corresponde, la lista vacía
    propias = _propias_del_comerciante(sesion)
    filas: list[Fila] = []
    if propias:
        for _, lectura in simulacion.sesiones_por_organizacion(sesion):
            filas += [
                _vista_de_apoyo(lectura, e) for e in listar_entregas(lectura)
                if e["beneficiario_id"] in propias and e["estado"] in _ENTREGADAS
            ]
    filas.sort(key=lambda f: f["id"])
    return sorted(filas, key=lambda f: (f["fecha"] is not None, f["fecha"] or ""), reverse=True)  # recientes primero


# SIMULADO: lo reemplaza el issue #19
def observar_entrega(
    sesion: Sesion, entrega_id: UUID, *, motivo: str, nota: str, clave_idempotencia: str | None = None
) -> Fila:
    """El comerciante dice "No recibí esta entrega" o "Reportar un problema" y la entrega pasa a observada (CA-13).

    `motivo` es `no_recibi` o `problema`; `nota` es un texto breve y obligatorio. Solo desde
    'reportada' o 'confirmada' (`Conflicto` en otro caso). La entrega deja de sumar al puntaje y
    de contar como verificada (CL-5) y la entidad la ve para revisión humana. Una entrega que no
    es suya, o que no existe, es `NoEncontrado` sin distinguir los dos casos (CL-8). Devuelve la
    misma vista que `mis_apoyos`. Repetir con la misma clave devuelve el resultado de la primera.

    El cambio lo escribe una sesión de entidad de la organización dueña de la entrega, porque el
    comerciante no escribe en la tabla (simulación de una función SQL con permisos propios,
    pedido al carril 1). Quien lo pidió queda en el historial y, con su propia sesión, en la
    auditoría. La nota queda en el historial y no en la auditoría.
    """
    propias = _propias_del_comerciante(sesion)
    if motivo not in MOTIVOS_DE_OBSERVACION:
        raise ValorInvalido("El motivo debe ser: " + " o ".join(MOTIVOS_DE_OBSERVACION.values()) + ".")
    texto = _nota(nota)
    llave = _llave(sesion, entrega_id, "observacion", clave_idempotencia)
    previo = _repetida(llave)
    if previo is not None:
        return previo
    objetivo = str(entrega_id)
    resultado: Fila | None = None
    fallo: Exception | None = None
    for _, escritura in simulacion.sesiones_por_organizacion(sesion):  # se recorre completa: no se corta el generador
        entrega = _obtener("entrega", objetivo, escritura)
        if entrega is None or entrega["beneficiario_id"] not in propias or entrega["anulado_en"] is not None:
            continue
        if entrega["estado"] not in _OBSERVABLES_POR_EL_BENEFICIARIO:
            fallo = Conflicto(f"Esta entrega está en estado {NOMBRES_DE_ESTADO[entrega['estado']]} y no se puede reportar.")
            continue
        nueva = escritura.repo("entregas").actualizar("entrega", entrega["id"], {"estado": "observada"})
        escritura.repo("entregas").auditar(
            "entrega.observar", "entrega", entrega["id"],
            {"origen": ORIGEN_BENEFICIARIO, "motivo": motivo, "de": entrega["estado"], "actor_rol": sesion.claims.rol,
             "actor_usuario_id": None if sesion.claims.usuario_id is None else str(sesion.claims.usuario_id)},
        )
        _registrar(sesion, escritura, entrega, "observada", origen=ORIGEN_BENEFICIARIO, motivo=motivo, nota=texto)
        resultado = _vista_de_apoyo(escritura, nueva)
    if fallo is not None:
        raise fallo
    if resultado is None:
        raise NoEncontrado("La entrega no existe o la sesión no puede verla.")
    auditoria.registrar(sesion, "entrega.observar", "entrega", objetivo, {"origen": ORIGEN_BENEFICIARIO, "motivo": motivo})
    with simulacion.lock:
        simulacion.aceptaciones_pendientes.pop(objetivo, None)
    _recordar(llave, resultado)
    return resultado


# ----------------------------------------- posiciones de entregadores en jornada (#21)

VIGENCIA_POSICION_MINUTOS = 30


def registrar_posicion_entregador(sesion: Sesion, *, lat: float, lon: float) -> Fila:
    """Registra la ubicación vigente del entregador durante una jornada activa (#21).

    Solo el rol `entregador` con al menos una entrega activa (`asignada` o `en_camino`).
    La ubicación se asocia únicamente a su organización y nunca sale al observatorio público.
    """
    if sesion.claims.rol != ROL_ENTREGADOR or sesion.claims.usuario_id is None or sesion.claims.organizacion_id is None:
        raise Prohibido("Solo un entregador autenticado puede reportar su ubicación.")
    if not (-90.0 <= float(lat) <= 90.0 and -180.0 <= float(lon) <= 180.0):
        raise ValorInvalido("Coordenadas fuera de rango geográfico válido.")
    activas = [e for e in mis_entregas(sesion) if e.get("estado") in ("asignada", "en_camino")]
    if not activas:
        raise Conflicto("Solo se registra ubicación mientras tiene entregas activas en una jornada.")
    entregador_id = str(sesion.claims.usuario_id)
    registro_pos: Fila = {
        "entregador_usuario_id": entregador_id,
        "organizacion_id": str(sesion.claims.organizacion_id),
        "lat": round(float(lat), 5),
        "lon": round(float(lon), 5),
        "actualizado_en": datetime.now(timezone.utc).isoformat(),
    }
    with simulacion.lock:
        simulacion.posiciones_entregador[entregador_id] = registro_pos
    auditoria.registrar(
        sesion, "entrega.posicion", "entregador", entregador_id,
        {"entregas_activas": len(activas)},
    )
    return dict(registro_pos)


def posiciones_activas(sesion: Sesion) -> list[Fila]:
    """Posiciones vigentes de los entregadores de la organización de la sesión (#21).

    Solo visible para usuarios de la entidad (`entidad`, `admin`, `consulta`) y únicamente para
    su propia organización (regla 5). Otros roles reciben lista vacía.
    """
    if not sesion.claims.es_de_entidad or sesion.claims.organizacion_id is None:
        return []
    org = str(sesion.claims.organizacion_id)
    limite_tiempo = datetime.now(timezone.utc) - timedelta(minutes=VIGENCIA_POSICION_MINUTOS)
    visibles: list[Fila] = []
    with simulacion.lock:
        for pos in simulacion.posiciones_entregador.values():
            if pos.get("organizacion_id") != org:
                continue
            try:
                instante = datetime.fromisoformat(str(pos.get("actualizado_en")))
            except ValueError:
                continue
            if instante >= limite_tiempo:
                visibles.append(dict(pos))
    return visibles


# ----------------------------------------- aceptación desde el celular del comerciante (#25)

def _vigencia_aceptacion_minutos() -> int:
    bloque = configuracion.seccion("entregas")
    valor = bloque.get("vigencia_aceptacion_minutos", VIGENCIA_ACEPTACION_MINUTOS_DEFECTO)
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < 1:
        return VIGENCIA_ACEPTACION_MINUTOS_DEFECTO
    return valor


def _registrar_aceptacion_pendiente(entrega: Fila, vista: Fila, fecha_jornada: str | None) -> None:
    """Registra una aceptación pendiente con vigencia configurable tras un escaneo válido (#25)."""
    ahora = datetime.now(timezone.utc)
    vence = ahora + timedelta(minutes=_vigencia_aceptacion_minutos())
    with simulacion.lock:
        simulacion.aceptaciones_pendientes[entrega["id"]] = {
            "entrega_id": entrega["id"],
            "beneficiario_id": entrega["beneficiario_id"],
            "organizacion_id": entrega["organizacion_id"],
            "entregador_id": entrega["entregador_id"],
            "negocio": vista["negocio"],
            "apoyo": vista["apoyo"],
            "entidad": vista["entidad"],
            "fecha": fecha_jornada,
            "escaneada_en": ahora.isoformat(),
            "vence_en": vence.isoformat(),
        }


def _esta_vigente(entrada: Fila, ahora: datetime) -> bool:
    vence_raw = entrada.get("vence_en")
    if not isinstance(vence_raw, str):
        return False
    try:
        vence = datetime.fromisoformat(vence_raw)
    except ValueError:
        return False
    return vence > ahora


def aceptaciones_pendientes(sesion: Sesion) -> list[Fila]:
    """Entregas del comerciante con un escaneo válido vigente pendiente de aceptar (#25, CA-1, CA-5, CL-1).

    Devuelve únicamente las del comerciante autenticado (para otro rol, lista vacía) que tengan
    escaneo dentro de la ventana de vigencia (10 minutos por omisión) y sigan en estado
    `en_camino` o `reportada`. Nunca devuelve el código QR ni datos de otros beneficiarios.
    """
    if sesion.claims.rol != ROL_COMERCIANTE:
        return []
    propias = _propias_del_comerciante(sesion)
    if not propias:
        return []
    ahora = datetime.now(timezone.utc)
    with simulacion.lock:
        candidatas = [
            dict(p) for p in simulacion.aceptaciones_pendientes.values()
            if p["beneficiario_id"] in propias and _esta_vigente(p, ahora)
        ]
    if not candidatas:
        return []
    por_id = {c["entrega_id"]: c for c in candidatas}
    vigentes: list[Fila] = []
    for _, lectura in simulacion.sesiones_por_organizacion(sesion):
        for eid, pendiente in list(por_id.items()):
            entrega = _obtener("entrega", eid, lectura)
            if entrega is None or entrega["anulado_en"] is not None:
                continue
            if entrega["estado"] not in _ESCANEABLES:
                with simulacion.lock:
                    simulacion.aceptaciones_pendientes.pop(eid, None)
                continue
            vigentes.append({
                "id": entrega["id"],
                "estado": entrega["estado"],
                "negocio": pendiente["negocio"],
                "apoyo": pendiente["apoyo"],
                "entidad": pendiente["entidad"],
                "fecha": pendiente["fecha"],
                "escaneada_en": pendiente["escaneada_en"],
                "vence_en": pendiente["vence_en"],
            })
    vigentes.sort(key=lambda f: f["escaneada_en"], reverse=True)
    return vigentes


def aceptar_confirmacion_como_beneficiario(
    sesion: Sesion,
    entrega_id: UUID,
    *,
    clave_idempotencia: str | None = None,
) -> Fila:
    """El comerciante acepta desde su propia sesión una entrega con escaneo válido pendiente (#25).

    Exige rol `comerciante` con registro vigente (`CL-5`), un escaneo válido dentro de los
    últimos 10 minutos (`CA-3`, `CL-1`) y que la entrega no haya sido confirmada (`CA-4`, `CL-2`)
    ni pasado a observada (`CL-4`: "Esta entrega está en revisión"). Registra
    `sesion_aceptacion="beneficiario"` en el historial y en la auditoría (`CA-2`), con
    idempotencia por `clave_idempotencia` (`CA-6`, `CL-3`).
    """
    propias = _propias_del_comerciante(sesion)
    if not propias:
        raise Prohibido("No tiene un registro de comerciante vigente.")
    llave = _llave(sesion, entrega_id, "aceptacion_beneficiario", clave_idempotencia)
    previo = _repetida(llave)
    if previo is not None:
        return previo
    objetivo = str(entrega_id)
    ahora = datetime.now(timezone.utc)
    with simulacion.lock:
        pendiente = simulacion.aceptaciones_pendientes.get(objetivo)
        pendiente_copia = dict(pendiente) if pendiente is not None else None

    entrega_encontrada: Fila | None = None
    resultado: Fila | None = None
    fallo: Exception | None = None
    for _, escritura in simulacion.sesiones_por_organizacion(sesion):
        entrega = _obtener("entrega", objetivo, escritura)
        if entrega is None or entrega["beneficiario_id"] not in propias or entrega["anulado_en"] is not None:
            continue
        entrega_encontrada = entrega
        if entrega["estado"] == "confirmada":
            fallo = Conflicto(TEXTO_YA_CONFIRMADA)
            continue
        if entrega["estado"] == "observada":
            fallo = Conflicto(TEXTO_EN_REVISION)
            continue
        if pendiente_copia is None or pendiente_copia["beneficiario_id"] not in propias or not _esta_vigente(pendiente_copia, ahora):
            fallo = Conflicto("No hay un escaneo vigente pendiente de aceptar para esta entrega.")
            continue
        if entrega["estado"] not in _ESCANEABLES:
            fallo = Conflicto(_texto_no_escaneable(entrega["estado"]))
            continue
        quien = {"beneficiario_id": entrega["beneficiario_id"], "entregador_id": entrega["entregador_id"]}
        repo = escritura.repo("entregas")
        nueva = repo.actualizar(
            "entrega", entrega["id"], {"estado": "confirmada", "entregador_id": entrega["entregador_id"]}
        )
        repo.auditar(
            "entrega.confirmar", "entrega", entrega["id"],
            {
                "via": "qr",
                "de": entrega["estado"],
                "actor_rol": sesion.claims.rol,
                "actor_usuario_id": None if sesion.claims.usuario_id is None else str(sesion.claims.usuario_id),
                "sesion_aceptacion": SESION_BENEFICIARIO,
                **quien,
            },
        )
        _registrar(
            sesion, escritura, entrega, "confirmada", via="qr", sesion_aceptacion=SESION_BENEFICIARIO, **quien
        )
        resultado = _vista_de_apoyo(escritura, nueva)

    if fallo is not None:
        raise fallo
    if entrega_encontrada is None or resultado is None:
        raise NoEncontrado("La entrega no existe o la sesión no puede verla.")
    auditoria.registrar(
        sesion, "entrega.confirmar", "entrega", objetivo,
        {"via": "qr", "sesion_aceptacion": SESION_BENEFICIARIO},
    )
    with simulacion.lock:
        simulacion.aceptaciones_pendientes.pop(objetivo, None)
    _recordar(llave, resultado)
    return resultado


# ----------------------------------------- posiciones de entregadores en jornada (#21)

VIGENCIA_POSICION_MINUTOS = 30


def registrar_posicion_entregador(sesion: Sesion, *, lat: float, lon: float) -> Fila:
    """Registra la ubicación vigente del entregador durante una jornada activa (#21).

    Solo el rol `entregador` con al menos una entrega activa (`asignada` o `en_camino`).
    La ubicación se asocia únicamente a su organización y nunca sale al observatorio público.
    """
    if sesion.claims.rol != ROL_ENTREGADOR or sesion.claims.usuario_id is None or sesion.claims.organizacion_id is None:
        raise Prohibido("Solo un entregador autenticado puede reportar su ubicación.")
    if not (-90.0 <= float(lat) <= 90.0 and -180.0 <= float(lon) <= 180.0):
        raise ValorInvalido("Coordenadas fuera de rango geográfico válido.")
    activas = [e for e in mis_entregas(sesion) if e.get("estado") in ("asignada", "en_camino")]
    if not activas:
        raise Conflicto("Solo se registra ubicación mientras tiene entregas activas en una jornada.")
    entregador_id = str(sesion.claims.usuario_id)
    registro_pos: Fila = {
        "entregador_usuario_id": entregador_id,
        "organizacion_id": str(sesion.claims.organizacion_id),
        "lat": round(float(lat), 5),
        "lon": round(float(lon), 5),
        "actualizado_en": datetime.now(timezone.utc).isoformat(),
    }
    with simulacion.lock:
        simulacion.posiciones_entregador[entregador_id] = registro_pos
    auditoria.registrar(
        sesion, "entrega.posicion", "entregador", entregador_id,
        {"entregas_activas": len(activas)},
    )
    return dict(registro_pos)


def posiciones_activas(sesion: Sesion) -> list[Fila]:
    """Posiciones vigentes de los entregadores de la organización de la sesión (#21).

    Solo visible para usuarios de la entidad (`entidad`, `admin`, `consulta`) y únicamente para
    su propia organización (regla 5). Otros roles reciben lista vacía.
    """
    if not sesion.claims.es_de_entidad or sesion.claims.organizacion_id is None:
        return []
    org = str(sesion.claims.organizacion_id)
    limite_tiempo = datetime.now(timezone.utc) - timedelta(minutes=VIGENCIA_POSICION_MINUTOS)
    visibles: list[Fila] = []
    with simulacion.lock:
        for pos in simulacion.posiciones_entregador.values():
            if pos.get("organizacion_id") != org:
                continue
            try:
                instante = datetime.fromisoformat(str(pos.get("actualizado_en")))
            except ValueError:
                continue
            if instante >= limite_tiempo:
                visibles.append(dict(pos))
    return visibles


def _observacion_vigente(historial: list[Fila]) -> tuple[Fila | None, bool]:
    """(el evento que dejó la entrega en observada, si ya tiene una resolución)."""
    ultimo = None
    for i, evento in enumerate(historial):
        if evento["estado_nuevo"] == "observada" and evento["estado_anterior"] != "observada":
            ultimo = i
    if ultimo is None:
        return None, False
    return historial[ultimo], any("resolucion" in e for e in historial[ultimo + 1:])


# SIMULADO: lo reemplaza el issue #19
def resolver_observacion(sesion: Sesion, entrega_id: UUID, *, resultado: str, motivo: str) -> Fila:
    """Una persona de la entidad resuelve una entrega observada, con motivo (CA-20).

    `resultado` es `se_sostiene` (la entrega sigue observada y no cuenta) o `se_desestima` (vuelve
    al estado que tenía antes de la observación, según el historial). Una confirmación
    alternativa desestimada vuelve a 'reportada' y nunca a 'confirmada'. Se agrega un evento de
    resolución al historial y una observación se resuelve una sola vez. Si el historial no
    conoce el estado previo (la semilla no trae historial), vuelve a 'reportada': nunca
    se acredita como confirmada sin el escaneo que la confirmó. Una entrega de otra entidad es
    `NoEncontrado` (CL-7); quien solo consulta, `Prohibido`.
    """
    simulacion.exigir_operador(sesion, "Resolver una entrega observada")
    if resultado not in RESULTADOS:
        raise ValorInvalido("El resultado debe ser se_sostiene o se_desestima.")
    texto = " ".join((motivo or "").split())
    if not texto:
        raise ValorInvalido("Resolver una observación exige un motivo.")
    entrega = _entrega(sesion, entrega_id)
    if entrega["estado"] != "observada":
        raise Conflicto("Solo se resuelve una entrega observada.")
    observacion, resuelta = _observacion_vigente(historial_de_entrega(sesion, entrega_id))
    if resuelta:
        raise Conflicto("Esta observación ya fue resuelta.")
    origen = None if observacion is None else observacion.get("origen")
    previo = None if observacion is None else observacion["estado_anterior"]
    sin_historial = previo not in _VUELVE_A
    if sin_historial or (origen == ORIGEN_ALTERNATIVO and previo == "confirmada"):
        previo = "reportada"
    nuevo_estado = previo if resultado == "se_desestima" else "observada"
    repo = sesion.repo("entregas")
    nueva = entrega if nuevo_estado == "observada" else repo.actualizar("entrega", entrega["id"], {"estado": nuevo_estado})
    repo.auditar(
        "entrega.resolver", "entrega", entrega["id"], {"resultado": resultado, "de": "observada", "a": nuevo_estado},
    )
    _registrar(
        sesion, sesion, entrega, nuevo_estado, tipo="resolucion", resolucion=resultado, motivo=texto,
        **({"origen": origen} if origen else {}),
        **({"estado_previo_sin_historial": True} if sin_historial and resultado == "se_desestima" else {}),
    )
    return nueva


# ----------------------------------------------- entregador desactivado (CA-22)

def _entregador_desactivado(sesion: Sesion, entrega: Fila, memoria: dict[str, bool] | None = None) -> bool:
    entregador_id = entrega["entregador_id"]
    if entregador_id is None:
        return False
    if memoria is not None and entregador_id in memoria:
        return memoria[entregador_id]
    fila = identidad.obtener_entregador(sesion, entregador_id)
    desactivado = fila is not None and fila.get("anulado_en") is not None
    if memoria is not None:
        memoria[entregador_id] = desactivado
    return desactivado


def _del_entregador_desactivado(sesion: Sesion, entrega_id: UUID, que: str, motivo: str) -> tuple[Fila, str]:
    simulacion.exigir_operador(sesion, que)
    texto = " ".join((motivo or "").split())
    if not texto:
        raise ValorInvalido(f"{que} exige un motivo.")
    entrega = _entrega(sesion, entrega_id)
    if entrega["estado"] not in _CON_ENTREGADOR_DESACTIVADO:
        raise Conflicto("Solo se atiende una entrega asignada, en camino o reportada.")
    if not _entregador_desactivado(sesion, entrega):
        raise Conflicto("El entregador de esta entrega sigue activo.")
    return entrega, texto


def reasignar_entrega(sesion: Sesion, entrega_id: UUID, entregador_id: UUID, motivo: str) -> Fila:
    """Pasa a otro entregador una entrega en camino o reportada cuyo entregador se desactivó (CA-22).

    Exige motivo. La entrega conserva su estado y se agrega un evento de reasignación al
    historial; nada se borra. El nuevo entregador debe ser vigente y de la organización. Una
    entrega asignada (que aún no salió) se reasigna con `asignar_entregador`.
    """
    entrega, texto = _del_entregador_desactivado(sesion, entrega_id, "Reasignar una entrega", motivo)
    if entrega["estado"] == "asignada":
        raise Conflicto("Una entrega asignada se reasigna con la asignación de entregador.")
    _entregador_vigente(sesion, entregador_id)
    repo = sesion.repo("entregas")
    nueva = repo.actualizar("entrega", entrega["id"], {"entregador_id": str(entregador_id)})
    repo.auditar(
        "entrega.reasignar", "entrega", entrega["id"],
        {"estado": entrega["estado"], "entregador_anterior": entrega["entregador_id"], "entregador_id": str(entregador_id)},
    )
    _registrar(
        sesion, sesion, entrega, entrega["estado"], tipo="reasignacion", motivo=texto,
        entregador_anterior=entrega["entregador_id"], entregador_id=str(entregador_id),
    )
    return nueva


def cancelar_entrega(sesion: Sesion, entrega_id: UUID, motivo: str) -> Fila:
    """Cancela una entrega asignada, en camino o reportada cuyo entregador se desactivó, con motivo (CA-22).

    La entrega se anula con el motivo "cancelada: ..." (autor y fecha incluidos) y su historial
    recibe el evento de cancelación; nada se borra. Deja de contar para el puntaje y para el
    observatorio.
    """
    entrega, texto = _del_entregador_desactivado(sesion, entrega_id, "Cancelar una entrega", motivo)
    repo = sesion.repo("entregas")
    nueva = repo.anular("entrega", entrega["id"], f"cancelada: {texto}")
    repo.auditar("entrega.cancelar", "entrega", entrega["id"], {"estado": entrega["estado"]})
    _registrar(sesion, sesion, entrega, CANCELADA, tipo="cancelacion", motivo=texto)
    return nueva


# ------------------------------------------------- jornada: candidatos e inclusión

def _tipo_normalizado(texto: str) -> str:
    return " ".join((texto or "").strip().lower().split())


def _advertencias(sesion: Sesion, jornada: Fila, tipo_apoyo: str) -> dict[str, list[str]]:
    """Beneficiario -> nombres de OTRAS jornadas abiertas de la entidad con una entrega del mismo apoyo
    que todavía no sale a ruta (CA-14). Solo lee jornadas de la propia entidad: la base no deja ver otras."""
    deseado = _tipo_normalizado(tipo_apoyo)
    programas = {p["id"]: p for p in listar_programas(sesion)}
    jornadas = {
        j["id"]: j for j in sesion.repo("entregas").listar("jornada")
        if j["id"] != jornada["id"]
        and _tipo_normalizado(programas.get(j["programa_id"], {}).get("tipo_apoyo", "")) == deseado
    }
    resultado: dict[str, list[str]] = {}
    for e in listar_entregas(sesion):
        if e["jornada_id"] in jornadas and e["estado"] in _ANTES_DE_SALIR:
            nombres = resultado.setdefault(e["beneficiario_id"], [])
            if jornadas[e["jornada_id"]]["nombre"] not in nombres:
                nombres.append(jornadas[e["jornada_id"]]["nombre"])
    return resultado


def _texto_advertencia(nombres: list[str]) -> str | None:
    if not nombres:
        return None
    return "Ya tiene una entrega programada o asignada de este apoyo en otra jornada abierta: " + "; ".join(nombres) + "."


def candidatos_de_jornada(sesion: Sesion, jornada_id: UUID, *, tipo_apoyo: str | None = None) -> list[Fila]:
    """Quién puede entrar a la jornada: las personas con negocio en su zona que aún no están en ella (CA-2, CA-18).

    Salen de menor a mayor probabilidad de recepción previa del tipo de apoyo pedido (por
    omisión, el del programa; CA-3), que debe ser el de algún programa de la entidad, con la
    probabilidad, los motivos del puntaje y lo declarado del negocio al lado. Cada consulta
    queda en la auditoría con el tipo pedido. Quien no tiene puntaje vale 0 y conserva su lugar
    (CL-3). `declarado` es lo que el registro guardó en la actividad del negocio: afectaciones y
    necesidades en el registro web, el rubro en los registros de otras fuentes; si no hay nada,
    "sin dato", no cero (CL-9). `advertencia` avisa, sin bloquear,
    si la persona ya tiene una entrega del mismo apoyo en otra jornada abierta de la entidad
    (CA-14). El orden es orientativo: nadie queda excluido por su puntaje (reglas 7 y 8).
    Incluye a quienes se registraron por su cuenta y la entidad tomó. Solo la entidad; el
    puntaje no lo ve nadie más. Una lista vacía es "No hay beneficiarios en esta zona." (CL-2).
    """
    from ..puntaje import contrato as puntaje  # import perezoso: puntaje también lee entregas

    simulacion.exigir_entidad(sesion, "Los candidatos de una jornada")
    jornada = _obtener("jornada", jornada_id, sesion)
    if jornada is None:
        raise NoEncontrado("La jornada no existe o la sesión no puede verla.")
    programa = _obtener("programa", jornada["programa_id"], sesion)
    if programa is None:
        raise NoEncontrado("El programa de la jornada no existe o la sesión no puede verlo.")
    tipo = programa["tipo_apoyo"]
    if tipo_apoyo is not None and _tipo_normalizado(tipo_apoyo) != _tipo_normalizado(tipo):
        # Solo los apoyos que la entidad ofrece: un tipo libre dejaría sondear, por la línea
        # "evidencia de otra entidad" del puntaje, qué recibió una persona en otra entidad.
        ofrecidos = {_tipo_normalizado(x["tipo_apoyo"]): x["tipo_apoyo"] for x in listar_programas(sesion)}
        if _tipo_normalizado(tipo_apoyo) not in ofrecidos:
            raise ValorInvalido("El tipo de apoyo no es de ningún programa de la entidad.")
        tipo = ofrecidos[_tipo_normalizado(tipo_apoyo)]
    sesion.repo("entregas").auditar("jornada.candidatos", "jornada", jornada["id"], {"tipo_apoyo": tipo})
    ya = {e["beneficiario_id"] for e in listar_entregas(sesion, jornada_id=jornada["id"])}
    negocios: dict[str, list[Fila]] = {}
    for n in registro.negocios_de_zona(sesion, jornada["zona_codigo"]):
        if n["beneficiario_id"] not in ya:
            negocios.setdefault(n["beneficiario_id"], []).append(n)
    advertencias = _advertencias(sesion, jornada, tipo)
    filas: list[Fila] = []
    for b, propios in negocios.items():
        p = puntaje.puntaje_de(sesion, UUID(b), tipo, UUID(programa["id"]))
        declarado = [n["actividad"] for n in propios if n.get("actividad")]
        filas.append({
            "beneficiario_id": b, "jornada_id": jornada["id"], "zona_codigo": jornada["zona_codigo"],
            "tipo_apoyo": tipo, "negocio_ids": [n["id"] for n in propios],
            "negocios": [n["nombre"] for n in propios],
            "probabilidad": 0.0 if p is None else p["probabilidad"],
            "porcentaje": 0.0 if p is None else p["porcentaje"],
            "motivos": [] if p is None else p["motivos"],
            "declarado": "; ".join(declarado) if declarado else SIN_DATO,
            "advertencia": _texto_advertencia(advertencias.get(b, [])),
        })
    return sorted(filas, key=lambda f: (f["probabilidad"], f["beneficiario_id"]))


def incluir_en_jornada(sesion: Sesion, jornada_id: UUID, beneficiario_ids: list[UUID]) -> list[Fila]:
    """Incluye beneficiarios en la jornada: una entrega 'programada' por cada uno, en el orden recibido.

    Quien ya tiene una entrega vigente en la jornada no se duplica: se devuelve la que tiene.
    Si alguno no existe, no se ve o no tiene negocio en la zona de la jornada, no se incluye
    a nadie (CL-4). La entidad aprueba la lista final y puede incluir a cualquiera, con
    cualquier puntaje y sin justificarlo (CA-4, regla 8); la advertencia de otra jornada
    abierta la muestra `candidatos_de_jornada` y no bloquea (CA-14).
    """
    simulacion.exigir_operador(sesion, "Incluir en una jornada")
    jornada = _jornada_abierta(sesion, jornada_id)
    vigentes = {e["beneficiario_id"]: e for e in listar_entregas(sesion, jornada_id=jornada["id"])}
    en_zona = {n["beneficiario_id"] for n in registro.negocios_de_zona(sesion, jornada["zona_codigo"])}
    for b in beneficiario_ids:  # se valida todo antes de escribir: no entra nadie si uno falla
        if identidad.obtener_beneficiario(sesion, b) is None:
            raise NoEncontrado("Un beneficiario no existe o la sesión no puede verlo.")
        if str(b) not in en_zona and str(b) not in vigentes:
            raise ValorInvalido("Un beneficiario no tiene negocio en la zona de la jornada.")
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


def mis_entregas(sesion: Sesion) -> list[Fila]:
    """Lo que el entregador de la sesión tiene que entregar, en el orden en que lo recorre (CA-7, CA-9).

    Cada fila trae solo lo necesario para entregar: la jornada (nombre y fecha), el apoyo y el
    nombre del negocio, con el estado y la `situacion` ("sigue", "pendiente" o "entregada"). No
    trae puntaje, documento, teléfono, dirección ni ubicación. Sale primero la que sigue (la
    que va en camino o, si ninguna, la primera asignada), luego las pendientes y al final las
    entregadas. Las entregas son las que la base le deja ver: las ajenas no existen para él.
    Para cualquier otro rol la lista sale vacía, como toda ruta de lectura.

    El entregador no puede leer jornadas, programas ni negocios. La simulación de función con
    permisos propios (`simulacion.como_entidad`) los lee para las entregas que su sesión ya
    alcanzó a ver, y solo devuelve esos tres datos. En PostgreSQL lo reemplaza una función SQL
    con permisos propios (deuda en #43).
    """
    if sesion.claims.rol != ROL_ENTREGADOR:
        return []  # como toda lectura: a quien no le corresponde, la lista vacía
    propias = [e for e in listar_entregas(sesion) if e["estado"] in (*_ANTES_DE_SALIR, "en_camino", *_ENTREGADAS)]
    if not propias:
        return []
    with simulacion.como_entidad(sesion) as lectura:
        jornadas = {j: _obtener("jornada", j, lectura) for j in {e["jornada_id"] for e in propias}}
        programas = {
            j["programa_id"]: _obtener("programa", j["programa_id"], lectura) for j in jornadas.values() if j is not None
        }
        negocios: dict[str, list[Fila]] = {}
        for b in {e["beneficiario_id"] for e in propias}:
            negocios[b] = registro.listar_negocios(lectura, UUID(b))
    filas: list[Fila] = []
    for e in propias:
        jornada = jornadas.get(e["jornada_id"]) or {}
        programa = programas.get(jornada.get("programa_id", "")) or {}
        candidatos = negocios.get(e["beneficiario_id"], [])
        en_zona = [n for n in candidatos if n.get("zona_codigo") == jornada.get("zona_codigo")]
        filas.append({
            "id": e["id"], "jornada_id": e["jornada_id"], "estado": e["estado"],
            "jornada": jornada.get("nombre") or SIN_DATO, "fecha": jornada.get("fecha"),
            "apoyo": programa.get("tipo_apoyo") or SIN_DATO,
            "negocio": "; ".join(n["nombre"] for n in en_zona) or SIN_DATO,
        })
    filas.sort(key=lambda f: (f["fecha"] or "9999-12-31", f["jornada"], f["id"]))
    camino = [f for f in filas if f["estado"] == "en_camino"]
    asignadas = [f for f in filas if f["estado"] in _ANTES_DE_SALIR]
    sigue = (camino or asignadas)[:1]
    for f in filas:
        if f in sigue:
            f["situacion"] = "sigue"
        elif f["estado"] in _ENTREGADAS:
            f["situacion"] = "entregada"
        else:
            f["situacion"] = "pendiente"
    orden = {"sigue": 0, "pendiente": 1, "entregada": 2}
    return sorted(filas, key=lambda f: orden[f["situacion"]])


def conteos_confirmadas_por_zona(sesion: Sesion) -> dict[str, dict[str, int]]:
    """Entregas confirmadas por zona de la jornada, de la organización de la sesión, para el observatorio.

    Cada zona trae `entregas` (cuántas) y `personas` (cuántas personas distintas): el
    observatorio publica por personas y suprime con menos de 5. Solo cuentan las
    confirmadas con QR; una reportada nunca suma. Sin las zonas que no tienen ninguna.
    """
    # Con las jornadas canceladas: lo que siguió su curso y se confirmó después también cuenta.
    zona_de = {j["id"]: j["zona_codigo"] for j in sesion.repo("entregas").listar("jornada", incluir_anuladas=True)}
    entregas_por_zona: dict[str, list[str]] = {}
    for e in listar_entregas(sesion):
        if e["estado"] == "confirmada" and e["jornada_id"] in zona_de:
            entregas_por_zona.setdefault(zona_de[e["jornada_id"]], []).append(e["beneficiario_id"])
    return {z: {"entregas": len(b), "personas": len(set(b))} for z, b in sorted(entregas_por_zona.items())}
