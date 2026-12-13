"""Backend JSON: datos simulados en memoria, con las mismas reglas que PostgreSQL.

Carga al arrancar los archivos de `app/datos_simulados/` (nunca los reescribe).
Las escrituras viven en memoria y, si se pide persistir, en un archivo de estado
aparte, fuera del repositorio, que guarda solo las filas que cambiaron respecto de
la semilla. Una sesión es todo o nada: si falla, se revierte, igual que una
transacción. Las políticas por fila se emulan en `politicas.py`.

Es para desarrollo, pruebas y demostración con datos ficticios. No es un almacén
de producción: un solo proceso, sin concurrencia entre procesos.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import os
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from ..claims import Claims
from . import esquema, politicas
from .base import SesionBase, reloj_utc
from .esquema import Tabla
from .politicas import Contexto
from .protocolo import Conflicto, Fila, Prohibido
from .semilla import DIR_SEMILLA, ErrorDeSemilla, leer_semilla

VERSION_ESTADO = 1


def _hash_auditoria(anterior: bytes | None, fila: Fila) -> bytes:
    cuerpo = json.dumps(
        [
            "traza/auditoria/v1", fila["id"], fila["ocurrido_en"], fila["usuario_id"],
            fila["organizacion_id"], fila["rol"], fila["accion"], fila["entidad"],
            fila["entidad_id"], fila["detalle"],
        ],
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    return hashlib.sha256((anterior or b"") + cuerpo.encode("utf-8")).digest()


def _clave_orden(t: Tabla) -> Callable[[Fila], tuple[datetime, str]]:
    return lambda f: (datetime.fromisoformat(f["creado_en"]), str(f[t.pk]))


class AlmacenJson:
    backend = "json"

    def __init__(
        self,
        dir_semilla: Path | None = None,
        *,
        persistir_en: Path | None = None,
        reloj: Callable[[], datetime] = reloj_utc,
    ) -> None:
        self._lock = threading.RLock()
        self._reloj = reloj
        self._persistir_en = persistir_en
        self._tablas: dict[str, dict[str, Fila]] = {}
        self._auditoria: list[Fila] = []
        self._tocadas: dict[str, set[str]] = {nombre: set() for nombre in esquema.TABLAS}
        for nombre, filas in leer_semilla(dir_semilla or DIR_SEMILLA).items():
            self._tablas[nombre] = {f[esquema.TABLAS[nombre].pk]: f for f in filas}
        if persistir_en is not None and persistir_en.exists():
            self._aplicar_estado(persistir_en)

    # -------------------------------------------------------------- sesiones
    @contextmanager
    def sesion(self, claims: Claims) -> Iterator[SesionJson]:
        with self._lock:
            s = SesionJson(self, claims, self._reloj)
            try:
                yield s
            except BaseException:
                s.revertir()
                raise
            if s.hubo_cambios and self._persistir_en is not None:
                self._guardar(self._persistir_en)

    def cerrar(self) -> None:
        return None

    # ------------------------------------------------------------ persistencia
    def _guardar(self, ruta: Path) -> None:
        estado = {
            "version": VERSION_ESTADO,
            "ficticio": True,
            "guardado_en": esquema.normalizar_instante(self._reloj()),
            "filas": {
                nombre: {pk: self._tablas[nombre][pk] for pk in sorted(pks)}
                for nombre, pks in self._tocadas.items() if pks
            },
            "auditoria": self._auditoria,
        }
        ruta.parent.mkdir(parents=True, exist_ok=True)
        temporal = ruta.with_name(ruta.name + ".tmp")
        with open(temporal, "w", encoding="utf-8") as f:
            json.dump(estado, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(temporal, 0o600)
        os.replace(temporal, ruta)

    def _aplicar_estado(self, ruta: Path) -> None:
        try:
            estado = json.loads(ruta.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            # No se ignora en silencio: arrancar sin el estado guardado lo pisaría al primer cambio.
            raise ErrorDeSemilla(f"El archivo de estado {ruta} no es JSON válido: {exc}.") from None
        if estado.get("version") != VERSION_ESTADO:
            raise ErrorDeSemilla(f"El archivo de estado {ruta} tiene una versión desconocida.")
        for nombre, filas in estado.get("filas", {}).items():
            t = esquema.tabla(nombre)
            for pk, cruda in filas.items():
                self._tablas[nombre][pk] = esquema.normalizar_fila(t, cruda, completa=True)
                self._tocadas[nombre].add(pk)
        self._auditoria = list(estado.get("auditoria", []))


class SesionJson(SesionBase):
    def __init__(self, almacen: AlmacenJson, claims: Claims, reloj: Callable[[], datetime]) -> None:
        super().__init__(claims, reloj)
        self._a = almacen
        self._respaldo: dict[str, tuple[dict[str, Fila], set[str]]] = {}
        self._respaldo_auditoria: list[Fila] | None = None
        self.hubo_cambios = False
        self._ctx = Contexto(entregadores_del_usuario=self._entregadores_de)

    # ------------------------------------------------------------- transacción
    def _antes_de_mutar(self, tabla: str) -> None:
        if tabla not in self._respaldo:
            self._respaldo[tabla] = (dict(self._a._tablas[tabla]), set(self._a._tocadas[tabla]))
        self.hubo_cambios = True

    def revertir(self) -> None:
        for tabla, (filas, tocadas) in self._respaldo.items():
            self._a._tablas[tabla] = filas
            self._a._tocadas[tabla] = tocadas
        if self._respaldo_auditoria is not None:
            self._a._auditoria = self._respaldo_auditoria

    def _entregadores_de(self, usuario_id: str) -> set[str]:
        return {pk for pk, f in self._a._tablas["entregador"].items() if f["usuario_id"] == usuario_id}

    # ----------------------------------------------------------------- lectura
    def _ve(self, t: Tabla, fila: Fila) -> bool:
        return politicas.puede_ver(t.nombre, self.claims, fila, self._ctx)

    def leer_todas(self, t: Tabla, filtros: dict[str, Any], incluir_anuladas: bool) -> list[Fila]:
        filas = [
            f for f in self._a._tablas[t.nombre].values()
            if self._ve(t, f)
            and (incluir_anuladas or f["anulado_en"] is None)
            and all(f[k] == v for k, v in filtros.items())
        ]
        filas.sort(key=_clave_orden(t))
        return copy.deepcopy(filas)

    def leer_una(self, t: Tabla, pk: str) -> Fila | None:
        fila = self._a._tablas[t.nombre].get(pk)
        return copy.deepcopy(fila) if fila is not None and self._ve(t, fila) else None

    # --------------------------------------------------------------- escritura
    def _puede_escribir(self, t: Tabla, fila: Fila) -> bool:
        return politicas.puede_escribir(t.nombre, self.claims, fila, self._ctx)

    def _comprobar_referencias(self, t: Tabla, fila: Fila) -> None:
        for col in t.columnas:
            valor = fila[col.nombre]
            if col.referencia is not None and valor is not None and valor not in self._a._tablas[col.referencia]:
                raise Conflicto(f"{t.nombre}.{col.nombre}: {valor} no existe en {col.referencia}.")

    def insertar_fila(self, t: Tabla, fila: Fila) -> Fila:
        # El mismo orden que PostgreSQL: primero la política de acceso, después la llave
        # primaria y las referencias. Quien no puede escribir no se entera de qué existe.
        if not (self._puede_escribir(t, fila) and self._ve(t, fila)):
            raise Prohibido(f"La sesión no puede insertar en {t.nombre} (política de acceso por fila).")
        if fila[t.pk] in self._a._tablas[t.nombre]:
            raise Conflicto(f"{t.nombre}: ya existe {t.pk}={fila[t.pk]}.")
        self._comprobar_referencias(t, fila)
        self._antes_de_mutar(t.nombre)
        self._a._tablas[t.nombre][fila[t.pk]] = copy.deepcopy(fila)
        self._a._tocadas[t.nombre].add(fila[t.pk])
        return copy.deepcopy(fila)

    def _reemplazar(self, t: Tabla, pk: str, nueva: Fila) -> Fila:
        antigua = self._a._tablas[t.nombre][pk]
        if not (self._puede_escribir(t, antigua) and self._puede_escribir(t, nueva) and self._ve(t, nueva)):
            raise Prohibido(f"La sesión no puede modificar {t.nombre} {pk} (política de acceso por fila).")
        self._comprobar_referencias(t, nueva)
        self._antes_de_mutar(t.nombre)
        self._a._tablas[t.nombre][pk] = nueva
        self._a._tocadas[t.nombre].add(pk)
        return copy.deepcopy(nueva)

    def actualizar_fila(self, t: Tabla, pk: str, cambios: Fila) -> Fila:
        return self._reemplazar(t, pk, {**self._a._tablas[t.nombre][pk], **copy.deepcopy(cambios)})

    def anular_fila(self, t: Tabla, pk: str, marcas: Fila) -> Fila:
        return self._reemplazar(t, pk, {**self._a._tablas[t.nombre][pk], **marcas})

    # ---------------------------------------------------------------- auditoría
    def insertar_auditoria(self, accion: str, entidad: str, entidad_id: str | None, detalle: dict[str, Any]) -> None:
        a = self._a
        if self._respaldo_auditoria is None:
            self._respaldo_auditoria = list(a._auditoria)
        anterior = a._auditoria[-1] if a._auditoria else None
        c = self.claims
        fila: Fila = {
            "id": (anterior["id"] if anterior else 0) + 1,
            "ocurrido_en": esquema.normalizar_instante(self.reloj()),
            "usuario_id": None if c.usuario_id is None else str(c.usuario_id),
            "organizacion_id": None if c.organizacion_id is None else str(c.organizacion_id),
            "rol": c.rol,
            "accion": accion,
            "entidad": entidad,
            "entidad_id": entidad_id,
            "detalle": json.loads(json.dumps(detalle)),
            "hash_anterior": anterior["hash"] if anterior else None,
        }
        previo = base64.b64decode(anterior["hash"]) if anterior else None
        fila["hash"] = base64.b64encode(_hash_auditoria(previo, fila)).decode("ascii")
        a._auditoria.append(fila)
        self.hubo_cambios = True

    def leer_auditoria(self) -> list[Fila]:
        return copy.deepcopy([f for f in self._a._auditoria if politicas.puede_ver_auditoria(self.claims, f)])

    def verificar_cadena(self) -> int | None:
        previo_id, previo_hash = 0, None
        for fila in self._a._auditoria:
            if fila["id"] != previo_id + 1 or fila["hash_anterior"] != previo_hash:
                return fila["id"]
            previo = base64.b64decode(previo_hash) if previo_hash else None
            if fila["hash"] != base64.b64encode(_hash_auditoria(previo, fila)).decode("ascii"):
                return fila["id"]
            previo_id, previo_hash = fila["id"], fila["hash"]
        return None
