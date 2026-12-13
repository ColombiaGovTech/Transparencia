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
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from collections.abc import Sequence
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from ..claims import ROL_ADMIN, ROL_ENTREGADOR, Claims
from . import esquema, politicas
from .base import SesionBase, reloj_utc
from .esquema import Tabla
from .politicas import Contexto
from .protocolo import Conflicto, CuentaAcceso, EnlaceAcceso, Fila, Prohibido, SesionAcceso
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


_INSTANTES_DE_ACCESO = ("bloqueada_hasta", "creado_en", "anulado_en", "vence_en", "cerrada_en", "usado_en")


def _a_json(fila: dict[str, Any]) -> dict[str, Any]:
    return {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in fila.items()}


def _de_json(fila: dict[str, Any]) -> dict[str, Any]:
    return {
        k: (datetime.fromisoformat(v) if k in _INSTANTES_DE_ACCESO and v is not None else v)
        for k, v in fila.items()
    }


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
        # Tablas internas de acceso (cuenta_acceso y sesion_acceso en PostgreSQL).
        # Binarios en base64, instantes como datetime en UTC.
        self._cuentas: dict[str, dict[str, Any]] = {}
        self._sesiones: dict[str, dict[str, Any]] = {}  # por token_hmac en base64
        self._enlaces: dict[str, dict[str, Any]] = {}  # por token_hmac en base64
        for nombre, filas in leer_semilla(dir_semilla or DIR_SEMILLA).items():
            self._tablas[nombre] = {f[esquema.TABLAS[nombre].pk]: f for f in filas}
        if persistir_en is not None and persistir_en.exists():
            self._aplicar_estado(persistir_en)
        if not self._cuentas:
            # Las cuentas ficticias de la semilla solo existen en local, pruebas y staging.
            from .cuentas_ficticias import cuentas_ficticias

            for cuenta in cuentas_ficticias():
                self.crear_cuenta(**cuenta)

    def crear_cuenta(
        self, *, usuario_id: str, tipo: str, indice: bytes, version_indice: int, hash_clave: str | None,
    ) -> str | None:
        """Equivale a crear la cuenta con el administrador en PostgreSQL. Idempotente por usuario."""
        with self._lock:
            ind = base64.b64encode(indice).decode("ascii")
            for c in self._cuentas.values():
                if c["anulado_en"] is None and (c["usuario_id"] == usuario_id or (c["tipo"], c["indice_ciego"]) == (tipo, ind)):
                    return None
            cuenta_id = str(uuid.uuid4())
            self._cuentas[cuenta_id] = {
                "id": cuenta_id, "usuario_id": usuario_id, "tipo": tipo, "indice_ciego": ind,
                "version_indice": version_indice, "hash_clave": hash_clave, "intentos_fallidos": 0,
                "bloqueada_hasta": None, "creado_en": self._reloj(), "anulado_en": None,
            }
            return cuenta_id

    def anular_cuenta(self, cuenta_id: str) -> None:
        """Para pruebas: equivale a la anulación de la cuenta por el administrador."""
        with self._lock:
            self._cuentas[cuenta_id]["anulado_en"] = self._reloj()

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

    def ids_de_organizaciones(self) -> list[str]:
        """Organizaciones vigentes de la semilla, para las simulaciones que cruzan entidades.

        En PostgreSQL el equivalente es `traza.organizaciones_para_simulacion()`: la
        aplicación no enumera la tabla, pero la función con permisos propios devuelve
        solo los ids y cada lectura sigue sujeta a RLS.
        """
        with self._lock:
            return sorted(pk for pk, f in self._tablas["organizacion"].items() if f["anulado_en"] is None)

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
            "acceso": {
                "cuentas": [_a_json(c) for c in self._cuentas.values()],
                "sesiones": [_a_json(x) for x in self._sesiones.values()],
                "enlaces": [_a_json(e) for e in self._enlaces.values()],
            },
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
        acceso = estado.get("acceso") or {}
        self._cuentas = {c["id"]: _de_json(c) for c in acceso.get("cuentas", [])}
        self._sesiones = {x["token_hmac"]: _de_json(x) for x in acceso.get("sesiones", [])}
        self._enlaces = {e["token_hmac"]: _de_json(e) for e in acceso.get("enlaces", [])}


class SesionJson(SesionBase):
    def __init__(self, almacen: AlmacenJson, claims: Claims, reloj: Callable[[], datetime]) -> None:
        super().__init__(claims, reloj)
        self._a = almacen
        self._respaldo: dict[str, tuple[dict[str, Fila], set[str]]] = {}
        self._respaldo_auditoria: list[Fila] | None = None
        self._respaldo_acceso: tuple[dict[str, dict[str, Any]], ...] | None = None
        self.hubo_cambios = False
        self._ctx = Contexto(
            entregadores_del_usuario=self._entregadores_de,
            beneficiarios_del_usuario=self._beneficiarios_de,
            es_registro_ciudadano=self._es_registro_ciudadano,
            registros_tomados=self._registros_tomados,
            es_beneficiario_ciudadano=self._es_beneficiario_ciudadano,
            concesion_vigente=self._concesion_vigente,
            organizacion_del_beneficiario_vigente=self._organizacion_del_beneficiario_vigente,
        )

    def acceso(self) -> AccesoJson:
        return AccesoJson(self)

    def _antes_de_mutar_acceso(self) -> None:
        if self._respaldo_acceso is None:
            self._respaldo_acceso = (
                copy.deepcopy(self._a._cuentas), copy.deepcopy(self._a._sesiones), copy.deepcopy(self._a._enlaces)
            )
        self.hubo_cambios = True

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
        if self._respaldo_acceso is not None:
            self._a._cuentas, self._a._sesiones, self._a._enlaces = self._respaldo_acceso

    def _entregadores_de(self, usuario_id: str) -> set[str]:
        return {pk for pk, f in self._a._tablas["entregador"].items() if f["usuario_id"] == usuario_id}

    def _beneficiarios_de(self, usuario_id: str) -> set[str]:
        return {pk for pk, f in self._a._tablas["beneficiario"].items() if f["usuario_id"] == usuario_id}

    def _es_registro_ciudadano(self, organizacion_id: str | None) -> bool:
        fila = self._a._tablas["organizacion"].get(organizacion_id) if organizacion_id else None
        return fila is not None and fila["tipo"] == "ciudadania" and fila["anulado_en"] is None

    def _registros_tomados(self, organizacion_id: str) -> set[str]:
        return {
            f["beneficiario_id"] for f in self._a._tablas["toma_registro"].values()
            if f["organizacion_id"] == organizacion_id and f["anulado_en"] is None
        }

    def _organizacion_del_beneficiario_vigente(self, beneficiario_id: str | None) -> str | None:
        fila = self._a._tablas["beneficiario"].get(beneficiario_id) if beneficiario_id else None
        return None if fila is None or fila["anulado_en"] is not None else fila["organizacion_id"]

    def _es_beneficiario_ciudadano(self, beneficiario_id: str | None) -> bool:
        fila = self._a._tablas["beneficiario"].get(beneficiario_id) if beneficiario_id else None
        return fila is not None and self._es_registro_ciudadano(fila["organizacion_id"])

    def resolver_qr(self, huellas: Sequence[bytes]) -> str | None:
        """Emula traza.resolver_qr (núcleo 0006)."""
        buscadas = {base64.b64encode(h).decode("ascii") for h in huellas}
        c = self.claims
        if c.rol != ROL_ENTREGADOR or c.organizacion_id is None or c.usuario_id is None:
            return None
        org = str(c.organizacion_id)
        for q in self._a._tablas["identificador_qr"].values():
            if q["anulado_en"] is None and q["codigo_hmac"] in buscadas:
                if q["organizacion_id"] == org or q["beneficiario_id"] in self._registros_tomados(org):
                    return str(q["beneficiario_id"])
                return None
        return None

    def organizacion_ciudadana(self) -> str | None:
        ciudadanas = [f for f in self._a._tablas["organizacion"].values() if f["tipo"] == "ciudadania" and f["anulado_en"] is None]
        return min(ciudadanas, key=lambda f: (f["creado_en"], f["id"]))["id"] if ciudadanas else None

    def existe_beneficiario_ciudadano(self, seudonimos: Sequence[bytes]) -> bool:
        """Emula traza.beneficiario_ciudadano_por_documento: solo responde sí o no."""
        ciudadana = self.organizacion_ciudadana()
        if ciudadana is None or not seudonimos:
            return False
        buscados = {base64.b64encode(s).decode("ascii") for s in seudonimos}
        return any(
            b["anulado_en"] is None
            and b["organizacion_id"] == ciudadana
            and b.get("seudonimo_documento") in buscados
            for b in self._a._tablas["beneficiario"].values()
        )

    def solicitud_por_numero_y_telefono(
        self, numero: str, indices: Sequence[bytes]
    ) -> tuple[str, str] | None:
        """Emula traza.solicitud_por_numero_y_telefono: solo el número y el teléfono correctos."""
        buscados = {base64.b64encode(i).decode("ascii") for i in indices}
        for b in self._a._tablas["beneficiario"].values():
            if (
                b["anulado_en"] is None
                and b.get("numero_solicitud") == numero
                and b.get("telefono_indice_ciego") in buscados
            ):
                return str(b["id"]), str(b["organizacion_id"])
        return None

    def organizaciones_receptoras(self) -> list[Fila]:
        """Equivale a traza.organizaciones_receptoras(): solo para un administrador, y solo id, nombre y tipo."""
        c = self.claims
        if c.rol != ROL_ADMIN or c.organizacion_id is None:
            return []
        otras = [
            {"id": f["id"], "nombre": f["nombre"], "tipo": f["tipo"]}
            for f in self._a._tablas["organizacion"].values()
            if f["anulado_en"] is None and f["tipo"] != "ciudadania" and f["id"] != str(c.organizacion_id)
        ]
        return sorted(otras, key=lambda f: (f["nombre"], f["id"]))

    def _concesion_vigente(self, receptora: str, duena: str) -> bool:
        """Equivale a traza.tiene_concesion: concesión sin anular ni vencida, con ambas organizaciones vigentes.

        Lee las tablas sin pasar por las políticas, como la función del dueño en PostgreSQL.
        """
        organizaciones = self._a._tablas["organizacion"]
        for org in (receptora, duena):
            if org not in organizaciones or organizaciones[org]["anulado_en"] is not None:
                return False
        ahora = self.reloj()
        return any(
            c["organizacion_id"] == duena
            and c["organizacion_receptora_id"] == receptora
            and c["alcance"] == "datos_personales_padron"
            and c["anulado_en"] is None
            and datetime.fromisoformat(c["vence_en"]) > ahora
            for c in self._a._tablas["concesion"].values()
        )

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
    def _puede_insertar(self, t: Tabla, fila: Fila) -> bool:
        return politicas.puede_insertar(t.nombre, self.claims, fila, self._ctx)

    def _comprobar_referencias(self, t: Tabla, fila: Fila) -> None:
        for col in t.columnas:
            valor = fila[col.nombre]
            if col.referencia is not None and valor is not None and valor not in self._a._tablas[col.referencia]:
                raise Conflicto(f"{t.nombre}.{col.nombre}: {valor} no existe en {col.referencia}.")

    def _comprobar_unico_vigente(self, t: Tabla, fila: Fila) -> None:
        """El índice único parcial (WHERE anulado_en IS NULL) de PostgreSQL, sobre todas las filas, vistas o no."""
        unico = esquema.UNICOS_VIGENTES.get(t.nombre)
        if unico is None or fila["anulado_en"] is not None:
            return
        if any(
            f[t.pk] != fila[t.pk] and f["anulado_en"] is None and all(f[c] == fila[c] for c in unico)
            for f in self._a._tablas[t.nombre].values()
        ):
            raise Conflicto(f"{t.nombre}: ya hay una vigente con esos valores ({', '.join(unico)}).")

    def insertar_fila(self, t: Tabla, fila: Fila) -> Fila:
        # El mismo orden que PostgreSQL: primero la política de acceso, después la llave
        # primaria y las referencias. Quien no puede escribir no se entera de qué existe.
        if not (self._puede_insertar(t, fila) and self._ve(t, fila)):
            raise Prohibido(f"La sesión no puede insertar en {t.nombre} (política de acceso por fila).")
        if fila[t.pk] in self._a._tablas[t.nombre]:
            raise Conflicto(f"{t.nombre}: ya existe {t.pk}={fila[t.pk]}.")
        self._comprobar_unico_vigente(t, fila)
        self._comprobar_referencias(t, fila)
        self._antes_de_mutar(t.nombre)
        self._a._tablas[t.nombre][fila[t.pk]] = copy.deepcopy(fila)
        self._a._tocadas[t.nombre].add(fila[t.pk])
        return copy.deepcopy(fila)

    def _reemplazar(self, t: Tabla, pk: str, nueva: Fila) -> Fila:
        antigua = self._a._tablas[t.nombre][pk]
        if not (politicas.puede_actualizar(t.nombre, self.claims, antigua, nueva, self._ctx) and self._ve(t, nueva)):
            raise Prohibido(f"La sesión no puede modificar {t.nombre} {pk} (política de acceso por fila).")
        self._comprobar_unico_vigente(t, nueva)
        self._comprobar_referencias(t, nueva)
        self._antes_de_mutar(t.nombre)
        self._a._tablas[t.nombre][pk] = nueva
        self._a._tocadas[t.nombre].add(pk)
        return copy.deepcopy(nueva)

    def actualizar_fila(self, t: Tabla, pk: str, cambios: Fila) -> Fila:
        return self._reemplazar(t, pk, {**self._a._tablas[t.nombre][pk], **copy.deepcopy(cambios)})

    def anular_fila(self, t: Tabla, pk: str, marcas: Fila) -> Fila:
        anulada = self._reemplazar(t, pk, {**self._a._tablas[t.nombre][pk], **marcas})
        if t.nombre == "beneficiario":
            self._anular_qr_del_beneficiario(pk, marcas)
        return anulada

    def _anular_qr_del_beneficiario(self, beneficiario_id: str, marcas: Fila) -> None:
        """Emula el trigger trg_anular_qr_del_beneficiario (núcleo 0006): sin registro no hay QR."""
        for pk, q in self._a._tablas["identificador_qr"].items():
            if q["beneficiario_id"] == beneficiario_id and q["anulado_en"] is None:
                self._antes_de_mutar("identificador_qr")
                self.insertar_auditoria("identificador_qr.anular", "identificador_qr", pk, {
                    "motivo": "se anuló el registro del beneficiario", "beneficiario_id": beneficiario_id,
                })
                self._a._tablas["identificador_qr"][pk] = {
                    **q, "anulado_en": marcas["anulado_en"], "anulado_por": marcas["anulado_por"],
                    "anulado_motivo": "se anuló el registro del beneficiario",
                }
                self._a._tocadas["identificador_qr"].add(pk)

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


class AccesoJson:
    """Emulación de las funciones de acceso de PostgreSQL (migración 0002 de identidad)."""

    def __init__(self, sesion: SesionJson) -> None:
        self._s = sesion
        self._a = sesion._a

    def _ahora(self) -> datetime:
        return self._s.reloj()

    def _membresia(self, usuario_id: str) -> Fila | None:
        """Exactamente una membresía activa, en una organización vigente (acceso_membresia)."""
        activas = [
            m for m in self._a._tablas["usuario_organizacion"].values()
            if m["usuario_id"] == usuario_id and m["anulado_en"] is None
        ]
        if len(activas) != 1:
            return None
        org = self._a._tablas["organizacion"].get(activas[0]["organizacion_id"])
        return activas[0] if org is not None and org["anulado_en"] is None else None

    def buscar_cuenta(self, tipo: str, indices: Sequence[bytes]) -> CuentaAcceso | None:
        buscados = {base64.b64encode(i).decode("ascii") for i in indices}
        candidatas = sorted(
            (c for c in self._a._cuentas.values()
             if c["tipo"] == tipo and c["indice_ciego"] in buscados and c["anulado_en"] is None),
            key=lambda c: c["creado_en"],
        )
        if not candidatas:
            return None
        c = candidatas[0]
        return CuentaAcceso(id=c["id"], usuario_id=c["usuario_id"], hash_clave=c["hash_clave"],
                            bloqueada_hasta=c["bloqueada_hasta"])

    def registrar_fallo(self, cuenta_id: str, maximo: int, bloqueo: timedelta) -> datetime | None:
        if maximo < 1 or bloqueo <= timedelta(0) or bloqueo > timedelta(days=1):
            raise ValueError("Parámetros de bloqueo fuera de rango.")
        c = self._a._cuentas.get(cuenta_id)
        if c is None or c["anulado_en"] is not None:
            return None
        self._s._antes_de_mutar_acceso()
        c = self._a._cuentas[cuenta_id]
        if c["intentos_fallidos"] + 1 >= maximo:
            c["intentos_fallidos"] = 0
            c["bloqueada_hasta"] = self._ahora() + bloqueo
            return c["bloqueada_hasta"]
        c["intentos_fallidos"] += 1
        return None

    def _resolver(self, clave: str) -> SesionAcceso | None:
        x = self._a._sesiones.get(clave)
        if x is None or x["cerrada_en"] is not None or x["vence_en"] <= self._ahora():
            return None
        c = self._a._cuentas.get(x["cuenta_id"])
        if c is None or c["anulado_en"] is not None:
            return None
        m = self._membresia(c["usuario_id"])
        if m is None:
            return None
        return SesionAcceso(id=x["id"], cuenta_id=c["id"], usuario_id=c["usuario_id"],
                            organizacion_id=m["organizacion_id"], rol=m["rol"],
                            nombre_visible=m["nombre_visible"], vence_en=x["vence_en"])

    def abrir_sesion(self, cuenta_id: str, token_hmac: bytes, version: int, duracion: timedelta) -> SesionAcceso | None:
        if duracion <= timedelta(0) or duracion > timedelta(days=30):
            raise ValueError("Duración de sesión fuera de rango.")
        c = self._a._cuentas.get(cuenta_id)
        ahora = self._ahora()
        if c is None or c["anulado_en"] is not None or (c["bloqueada_hasta"] is not None and c["bloqueada_hasta"] > ahora):
            return None
        if self._membresia(c["usuario_id"]) is None:
            return None
        clave = base64.b64encode(token_hmac).decode("ascii")
        if clave in self._a._sesiones:
            raise Conflicto("token de sesión repetido")
        self._s._antes_de_mutar_acceso()
        self._a._cuentas[cuenta_id]["intentos_fallidos"] = 0
        self._a._sesiones[clave] = {
            "id": str(uuid.uuid4()), "cuenta_id": cuenta_id, "token_hmac": clave, "version_llave": version,
            "creado_en": ahora, "vence_en": ahora + duracion, "cerrada_en": None, "cerrada_motivo": None,
        }
        return self._resolver(clave)

    def resolver_sesion(self, token_hmac: bytes) -> SesionAcceso | None:
        return self._resolver(base64.b64encode(token_hmac).decode("ascii"))

    def cerrar_sesion(self, token_hmac: bytes, motivo: str) -> str | None:
        clave = base64.b64encode(token_hmac).decode("ascii")
        x = self._a._sesiones.get(clave)
        if x is None or x["cerrada_en"] is not None:
            return None
        self._s._antes_de_mutar_acceso()
        x = self._a._sesiones[clave]
        x["cerrada_en"], x["cerrada_motivo"] = self._ahora(), motivo
        return x["id"]

    # ------------------------------------------------- enlace de un solo uso (0004)
    def emitir_enlace(
        self, usuario_id: str, indice: bytes, version_indice: int, token_hmac: bytes, version: int,
        duracion: timedelta,
    ) -> EnlaceAcceso | None:
        if duracion <= timedelta(0) or duracion > timedelta(days=7):
            raise ValueError("Vigencia del enlace fuera de rango.")
        claims = self._s.claims
        if not claims.opera_su_organizacion or claims.usuario_id is None:
            return None
        m = self._membresia(usuario_id)
        if m is None or m["rol"] != "comerciante" or m["organizacion_id"] != str(claims.organizacion_id):
            return None
        ind = base64.b64encode(indice).decode("ascii")
        for c in self._a._cuentas.values():
            if c["anulado_en"] is not None:
                continue
            if c["usuario_id"] == usuario_id and c["hash_clave"] is not None:
                return None
            if (c["tipo"], c["indice_ciego"]) == ("telefono", ind) and c["usuario_id"] != usuario_id:
                return None
        clave = base64.b64encode(token_hmac).decode("ascii")
        if clave in self._a._enlaces:
            raise Conflicto("token de enlace repetido")
        self._s._antes_de_mutar_acceso()
        ahora = self._ahora()
        for e in self._a._enlaces.values():
            if e["usuario_id"] == usuario_id and e["usado_en"] is None and e["anulado_en"] is None:
                e["anulado_en"], e["anulado_por"] = ahora, str(claims.usuario_id)
                e["anulado_motivo"] = "reemplazado por un enlace nuevo"
        enlace = {
            "id": str(uuid.uuid4()), "usuario_id": usuario_id, "organizacion_id": str(claims.organizacion_id),
            "tipo": "telefono", "indice_ciego": ind, "version_indice": version_indice, "token_hmac": clave,
            "version_llave": version, "creado_en": ahora, "creado_por": str(claims.usuario_id),
            "vence_en": ahora + duracion, "usado_en": None, "sesion_id": None,
            "anulado_en": None, "anulado_por": None, "anulado_motivo": None,
        }
        self._a._enlaces[clave] = enlace
        return EnlaceAcceso(id=enlace["id"], vence_en=enlace["vence_en"])

    def tomar_membresia(self, beneficiario_id: str) -> bool:
        claims = self._s.claims
        if not claims.opera_su_organizacion or claims.usuario_id is None:
            return False
        organizacion = str(claims.organizacion_id)
        if beneficiario_id not in self._s._registros_tomados(organizacion):
            return False
        b = self._a._tablas["beneficiario"].get(beneficiario_id)
        if b is None or b["anulado_en"] is not None or b["usuario_id"] is None:
            return False
        if not self._s._es_registro_ciudadano(b["organizacion_id"]):
            return False
        activas = [
            m for m in self._a._tablas["usuario_organizacion"].values()
            if m["usuario_id"] == b["usuario_id"] and m["anulado_en"] is None
        ]
        if len(activas) != 1:
            return False
        vieja = activas[0]
        if vieja["rol"] != "comerciante" or not self._s._es_registro_ciudadano(vieja["organizacion_id"]):
            return False
        ahora = esquema.normalizar_instante(self._ahora())
        entidad = self._a._tablas["organizacion"][organizacion]["nombre"]
        self._s._antes_de_mutar("usuario_organizacion")
        tabla = self._a._tablas["usuario_organizacion"]
        tabla[vieja["id"]] = {
            **vieja, "anulado_en": ahora, "anulado_por": str(claims.usuario_id), "anulado_motivo": f"tomado por {entidad}",
        }
        nueva = {
            "id": str(uuid.uuid4()), "usuario_id": vieja["usuario_id"], "organizacion_id": organizacion,
            "rol": "comerciante", "nombre_visible": vieja["nombre_visible"], "creado_en": ahora,
            "anulado_en": None, "anulado_por": None, "anulado_motivo": None,
        }
        tabla[nueva["id"]] = nueva
        self._a._tocadas["usuario_organizacion"].update({vieja["id"], nueva["id"]})
        return True

    def consumir_enlace(
        self, token_hmac: bytes, token_sesion: bytes, version: int, duracion: timedelta
    ) -> SesionAcceso | None:
        e = self._a._enlaces.get(base64.b64encode(token_hmac).decode("ascii"))
        if e is None or e["usado_en"] is not None or e["anulado_en"] is not None or e["vence_en"] <= self._ahora():
            return None
        m = self._membresia(e["usuario_id"])
        if m is None or m["rol"] != "comerciante" or m["organizacion_id"] != e["organizacion_id"]:
            return None
        vigentes = [c for c in self._a._cuentas.values() if c["anulado_en"] is None]
        propia = next((c for c in vigentes if c["usuario_id"] == e["usuario_id"]), None)
        if propia is not None and propia["hash_clave"] is not None:
            return None
        self._s._antes_de_mutar_acceso()
        if propia is None:
            if any((c["tipo"], c["indice_ciego"]) == ("telefono", e["indice_ciego"]) for c in vigentes):
                return None
            cuenta_id = self._a.crear_cuenta(
                usuario_id=e["usuario_id"], tipo="telefono", indice=base64.b64decode(e["indice_ciego"]),
                version_indice=e["version_indice"], hash_clave=None,
            )
            assert cuenta_id is not None
        else:
            cuenta_id = propia["id"]
        abierta = self.abrir_sesion(cuenta_id, token_sesion, version, duracion)
        if abierta is None:
            return None
        e = self._a._enlaces[base64.b64encode(token_hmac).decode("ascii")]
        e["usado_en"], e["sesion_id"] = self._ahora(), abierta.id
        return abierta

    def _cuenta_de_sesion(self, token_hmac: bytes) -> dict[str, Any] | None:
        x = self._a._sesiones.get(base64.b64encode(token_hmac).decode("ascii"))
        if x is None or x["cerrada_en"] is not None or x["vence_en"] <= self._ahora():
            return None
        c = self._a._cuentas.get(x["cuenta_id"])
        return None if c is None or c["anulado_en"] is not None else c

    def sesion_sin_clave(self, token_hmac: bytes) -> bool:
        c = self._cuenta_de_sesion(token_hmac)
        return c is not None and c["hash_clave"] is None

    def crear_clave(self, token_hmac: bytes, hash_clave: str) -> str | None:
        if not hash_clave or not hash_clave.startswith("scrypt$v1$"):
            raise ValueError("Hash de clave con formato inesperado.")
        c = self._cuenta_de_sesion(token_hmac)
        if c is None or c["tipo"] != "telefono" or c["hash_clave"] is not None:
            return None
        self._s._antes_de_mutar_acceso()
        self._a._cuentas[c["id"]]["hash_clave"] = hash_clave
        return c["id"]
