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


# SIMULADO: lo reemplaza el issue #18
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
