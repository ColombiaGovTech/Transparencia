"""Guardado de una importación confirmada en `registro_ayuda`, solo por el repositorio.

Cada parte del trabajador pasa por `AlmacenDeRegistros`: guarda las filas listas con identificadores
que salen de la importación y del número de fila, así que repetir o retomar una importación no
duplica nada (CA-13). El documento entra solo como seudónimo y el contacto, cifrado. Las filas por
revisar y las excluidas no se guardan: solo se cuentan y se anotan con su motivo.

PENDIENTE-REVISION B1: aquí no se guarda la fila de origen ni copia alguna de la fila original
(tabla `fila_origen`): depende de la decisión B1, que aún no tiene visto bueno. El punto de extensión
es `_guardar_fila_de_origen`.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from uuid import UUID, uuid5

from ...nucleo import seudonimo
from ...nucleo.datos.protocolo import Conflicto, Fila, Repositorio
from .trabajador import AvanceDeImportacion
from .validacion import ESTADO_EXCLUIDA, ESTADO_LISTA, ESTADO_POR_REVISAR, FilaValidada

# --- CONSTANTS ------------------------------------------------------------

TABLA_DE_REGISTROS = "registro_ayuda"
# Namespace only to derive stable ids: the same file in the same organization always gives the same ids.
ESPACIO_IMPORTACION = UUID("0b1f9c1e-5a3a-4c52-9f0e-7c5f0a1d2e33")
TIPO_DE_DOCUMENTO_POR_DEFECTO = "CC"
MAX_FILAS_CON_MOTIVO = 1_000
ENTREGADO = "entregado"
NO_ENTREGADO = "no entregado"
ESTADOS_ENTREGADO = frozenset({"entregado", "entregada", "si", "x", "ok", "1"})
ESTADOS_NO_ENTREGADO = frozenset({"no", "no entregado", "no entregada"})
CAMPOS_DE_CONTACTO = (("nombre", "nombre_beneficiario"), ("telefono", "telefono"), ("negocio", "nombre_negocio"), ("correo", "correo"))
MENSAJE_REGISTRO_ANULADO = (
    "Un registro de esta importación ya existe y está anulado (la importación se descartó): "
    "un registro anulado no se reabre."
)


# --- MODELS ---------------------------------------------------------------

# A row that was not saved, with its status and reasons, for the summary shown to the entity.
@dataclass(frozen=True)
class FilaConMotivo:
    fila: int
    estado: str
    motivos: tuple[str, ...]

    # Plain values only, ready for the summary.
    def a_dict(self) -> dict[str, object]:
        return {"fila": self.fila, "estado": self.estado, "motivos": list(self.motivos)}


# Saves the ready rows of each part through the repository and counts what happened to every row.
@dataclass
class AlmacenDeRegistros:
    repo: Repositorio
    importacion_id: UUID
    archivo_origen: str
    listas: int = 0
    por_revisar: int = 0
    excluidas: int = 0
    guardadas: int = 0
    ya_existian: int = 0
    con_motivo: list[FilaConMotivo] = field(default_factory=list)
    omitidas_con_motivo: int = 0
    # Id of the first ready row of this import: the summary checks it to know the import was really saved.
    registro_testigo: str | None = None
    _avance: AvanceDeImportacion | None = field(default=None, init=False, repr=False)
    _partes: set[int] = field(default_factory=set, init=False, repr=False)

    # Progress of this run; the stored progress needs the importacion tables (PENDIENTE-REVISION, issue 03).
    def avance(self, importacion_id: UUID) -> AvanceDeImportacion | None:
        return self._avance if importacion_id == self.importacion_id else None

    # Saves a part's ready rows and notes its progress; a part already saved is ignored.
    def guardar_parte(self, avance: AvanceDeImportacion, parte: int, filas: list[FilaValidada]) -> None:
        # 1. Retrying a part changes nothing: neither the counts nor the rows.
        if parte in self._partes:
            return
        for fila in filas:
            self._contar(fila)
            if fila.estado == ESTADO_LISTA:
                self._guardar_fila(fila)
        self._partes.add(parte)
        self._avance = avance

    # Counts the row by status and remembers why it was not saved, up to a limit.
    def _contar(self, fila: FilaValidada) -> None:
        if fila.estado == ESTADO_LISTA:
            self.listas += 1
            return
        if fila.estado == ESTADO_POR_REVISAR:
            self.por_revisar += 1
        elif fila.estado == ESTADO_EXCLUIDA:
            self.excluidas += 1
        if len(self.con_motivo) < MAX_FILAS_CON_MOTIVO:
            self.con_motivo.append(FilaConMotivo(fila.fila.indice, fila.estado, tuple(fila.motivos)))
        else:
            self.omitidas_con_motivo += 1

    # Inserts one ready row, or counts it as already there when a previous attempt saved it.
    def _guardar_fila(self, fila: FilaValidada) -> None:
        identificador = id_de_registro(self.importacion_id, fila.fila.indice)
        if self.registro_testigo is None:
            self.registro_testigo = identificador
        existente = self.repo.obtener(TABLA_DE_REGISTROS, identificador)
        # 1. A row saved before (retry or resume) is skipped; one that was annulled is never reopened.
        if existente is not None:
            if existente["anulado_en"] is not None:
                raise Conflicto(MENSAJE_REGISTRO_ANULADO)
            self.ya_existian += 1
            return
        self.repo.insertar(TABLA_DE_REGISTROS, valores_de_registro(fila, identificador, self.archivo_origen))
        self._guardar_fila_de_origen(fila, identificador)
        self.guardadas += 1

    # PENDIENTE-REVISION B1: the original row (masked) is not stored until the coordinator approves B1.
    def _guardar_fila_de_origen(self, fila: FilaValidada, identificador: str) -> None:
        return None


# --- HELPERS --------------------------------------------------------------

# Removes accents and lowercases, for comparing delivery states.
def _sin_tildes(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c)).lower().strip()


# Reduces the delivery state to its two known values, or to the file's own word without accents.
def estado_de_entrega(texto: str) -> str | None:
    clave = re.sub(r"\s+", " ", _sin_tildes(texto))
    if not clave:
        return None
    if clave in ESTADOS_ENTREGADO:
        return ENTREGADO
    if clave in ESTADOS_NO_ENTREGADO:
        return NO_ENTREGADO
    return clave


# Encrypts name, phone, business and email together, tied to the row id; None when the row has none.
def _contacto_cifrado(fila: FilaValidada, identificador: str) -> bytes | None:
    contacto = {clave: fila.fila.valores[campo] for clave, campo in CAMPOS_DE_CONTACTO if campo in fila.fila.valores}
    if not contacto:
        return None
    return seudonimo.cifrar_campo(
        json.dumps(contacto, ensure_ascii=False, sort_keys=True),
        tabla=TABLA_DE_REGISTROS, campo="contacto_cifrado", id_fila=identificador,
    )


# --- MAIN -----------------------------------------------------------------

# Stable id of an import: same organization, file name, content, sheet and generation give the same id.
# Generation 0 is the first import of the file; each discard opens the next one, so a corrected import
# gets its own records and never touches the annulled ones.
def id_de_importacion(
    organizacion_id: UUID, nombre_archivo: str, suma_de_verificacion: str, hoja: str | None, generacion: int = 0
) -> UUID:
    base = f"{organizacion_id}|{nombre_archivo}|{suma_de_verificacion}|{hoja or ''}"
    return uuid5(ESPACIO_IMPORTACION, base if generacion == 0 else f"{base}|g{generacion}")


# Stable id of the record made from one row of an import.
def id_de_registro(importacion_id: UUID, fila: int) -> str:
    return str(uuid5(importacion_id, f"fila:{fila}"))


# Builds the registro_ayuda values of a ready row: document only as pseudonym, contact encrypted.
def valores_de_registro(fila: FilaValidada, identificador: str, archivo_origen: str) -> Fila:
    valores = fila.fila.valores
    registro: Fila = {
        "id": identificador,
        "ciudad": valores["ciudad"],
        "direccion": valores.get("direccion"),
        "tipo_apoyo": valores["tipo_apoyo"],
        "descripcion": valores.get("descripcion"),
        "monto_cop": valores.get("monto_cop"),
        "fecha": valores.get("fecha"),
        "estado_entrega": estado_de_entrega(str(valores.get("estado_entrega", ""))),
        "archivo_origen": archivo_origen,
        "certeza": fila.certeza,
    }
    # 1. The document never reaches the table in clear. PENDIENTE-REVISION: without a type column, CC is assumed.
    if "documento" in valores:
        tipo = str(valores.get("tipo_documento", TIPO_DE_DOCUMENTO_POR_DEFECTO))
        sello, version = seudonimo.seudonimo_documento(tipo, str(valores["documento"]))
        registro.update(seudonimo_documento=sello, version_llave=version)
    # 2. Name, phone, business and email only live encrypted, as in the simulated version.
    cifrado = _contacto_cifrado(fila, identificador)
    if cifrado is not None:
        registro["contacto_cifrado"] = cifrado
    return registro
