"""Fronteras entre módulos: ningún módulo importa los internos de otro.

Un módulo solo puede importar su propio paquete, el `contrato` de otro módulo y el
núcleo. No toca los almacenes ni la conexión (`json_store`, `postgres_store`, `db`):
los módulos no saben qué backend de datos hay. El núcleo nunca importa un módulo.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from app.nucleo.modulos import MODULOS

from .conftest import SRC

APP = SRC / "app"

# Del núcleo, un módulo no puede tocar el almacenamiento ni las migraciones.
NUCLEO_PROHIBIDO = (
    "app.nucleo.db",
    "app.nucleo.migrar",
    "app.nucleo.datos.json_store",
    "app.nucleo.datos.postgres_store",
    "app.nucleo.datos.politicas",
    "app.nucleo.datos.base",
    "app.nucleo.datos.semilla",
)
TERCEROS_PROHIBIDOS = ("psycopg", "psycopg_pool")
IMPORTACION_DINAMICA = {"import_module", "__import__"}


def _paquete(ruta: Path) -> list[str]:
    """Partes del paquete que contiene el archivo, p. ej. ['app', 'modulos', 'registro']."""
    return list(ruta.relative_to(SRC).parent.parts)


def importaciones(ruta_relativa: str, codigo: str) -> tuple[list[str], list[str]]:
    """(objetivos absolutos importados, usos de importación dinámica)."""
    paquete = _paquete(SRC / ruta_relativa)
    arbol = ast.parse(codigo)
    objetivos: list[str] = []
    dinamicas: list[str] = []
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            objetivos += [a.name for a in nodo.names]
        elif isinstance(nodo, ast.ImportFrom):
            if nodo.level:
                base = paquete[: len(paquete) - (nodo.level - 1)]
                if nodo.module:
                    base = base + nodo.module.split(".")
            else:
                base = (nodo.module or "").split(".")
            # `from a.b import c` puede importar el submódulo a.b.c: se evalúa cada nombre.
            objetivos += [".".join(base + [a.name]) for a in nodo.names]
        elif isinstance(nodo, ast.Call):
            f = nodo.func
            nombre = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
            if nombre in IMPORTACION_DINAMICA:
                dinamicas.append(nombre)
    return objetivos, dinamicas


def violaciones_de_modulo(modulo: str, ruta_relativa: str, codigo: str) -> list[str]:
    objetivos, dinamicas = importaciones(ruta_relativa, codigo)
    malas = [f"importación dinámica ({d})" for d in dinamicas]
    for objetivo in objetivos:
        partes = objetivo.split(".")
        if partes[0] in TERCEROS_PROHIBIDOS:
            malas.append(f"{objetivo}: un módulo no usa la base directamente")
        elif objetivo.startswith("app.modulos"):
            dueno = partes[2] if len(partes) > 2 else None
            if dueno == modulo:
                continue
            if dueno in MODULOS and len(partes) >= 4 and partes[3] == "contrato":
                continue
            malas.append(f"{objetivo}: de otro módulo solo se importa su contrato")
        elif objetivo.startswith("app.nucleo"):
            if any(objetivo == p or objetivo.startswith(p + ".") for p in NUCLEO_PROHIBIDO):
                malas.append(f"{objetivo}: un módulo no conoce el backend de datos")
        elif partes[0] == "app":
            malas.append(f"{objetivo}: los módulos usan el núcleo, no la aplicación")
    return malas


def violaciones_de_nucleo(ruta_relativa: str, codigo: str) -> list[str]:
    objetivos, _ = importaciones(ruta_relativa, codigo)
    return [
        f"{o}: el núcleo no importa módulos ni la aplicación"
        for o in objetivos
        if o.startswith(("app.modulos", "app.main"))
    ]


# ------------------------------------------------------- el verificador funciona

@pytest.mark.parametrize(
    "codigo",
    [
        "from ..identidad.rutas import router",
        "from ..identidad import rutas",
        "from app.modulos.identidad.migraciones import x",
        "from app.modulos import identidad",
        "import app.modulos.identidad.contrato_interno",
        "from ...nucleo.datos.json_store import AlmacenJson",
        "from ...nucleo import db",
        "from ...nucleo.datos import postgres_store",
        "import psycopg",
        "from psycopg_pool import ConnectionPool",
        "from ... import main",
        "from ...config import get_config",
        "import importlib\nimportlib.import_module('app.modulos.identidad.rutas')",
        "__import__('app.modulos.identidad.rutas')",
    ],
)
def test_el_verificador_detecta_una_violacion(codigo):
    assert violaciones_de_modulo("registro", "app/modulos/registro/x.py", codigo)


@pytest.mark.parametrize(
    "codigo",
    [
        "from ..identidad import contrato",
        "from ..identidad.contrato import crear_beneficiario",
        "from app.modulos.identidad.contrato import crear_beneficiario",
        "from ...nucleo import datos",
        "from ...nucleo.datos.protocolo import Sesion",
        "from ...nucleo.datos import esquema",
        "from ...nucleo.eventos import BeneficiarioRegistrado",
        "from ...nucleo.seudonimo import seudonimo_documento",
        "from . import contrato",
        "from .contrato import ISSUES",
        "import json, hashlib",
        "from fastapi import APIRouter",
    ],
)
def test_el_verificador_permite_lo_legitimo(codigo):
    assert violaciones_de_modulo("registro", "app/modulos/registro/x.py", codigo) == []


def test_el_verificador_resuelve_importaciones_relativas_de_un_init():
    # En un __init__.py el paquete es la propia carpeta.
    assert violaciones_de_modulo("registro", "app/modulos/registro/__init__.py", "from ..puntaje import rutas")
    assert violaciones_de_modulo("registro", "app/modulos/registro/__init__.py", "from . import rutas") == []


def test_el_nucleo_no_puede_importar_modulos():
    assert violaciones_de_nucleo("app/nucleo/x.py", "from ..modulos.identidad import contrato")
    assert violaciones_de_nucleo("app/nucleo/x.py", "from app.main import app")
    assert violaciones_de_nucleo("app/nucleo/x.py", "from ..config import get_config") == []


# ------------------------------------------------------------- el árbol real

def _archivos(carpeta: Path) -> list[Path]:
    return sorted(p for p in carpeta.rglob("*.py"))


@pytest.mark.parametrize("modulo", MODULOS)
def test_ningun_modulo_importa_los_internos_de_otro(modulo):
    problemas = []
    for ruta in _archivos(APP / "modulos" / modulo):
        relativa = str(ruta.relative_to(SRC))
        for mala in violaciones_de_modulo(modulo, relativa, ruta.read_text(encoding="utf-8")):
            problemas.append(f"{relativa}: {mala}")
    assert problemas == []


def test_el_nucleo_no_importa_modulos():
    problemas = []
    for ruta in _archivos(APP / "nucleo"):
        relativa = str(ruta.relative_to(SRC))
        for mala in violaciones_de_nucleo(relativa, ruta.read_text(encoding="utf-8")):
            problemas.append(f"{relativa}: {mala}")
    assert problemas == []


# ----------------------------------------------------- forma de cada módulo

NUMEROS_DE_ISSUE = {
    "identidad": {12, 24},
    "registro": {13, 23},
    "conversacion": {23},
    "ingesta": {15},
    "conciliacion": {16},
    "puntaje": {17},
    "entregas": {18, 19, 25},
    "observatorio": {20},
}


@pytest.mark.parametrize("modulo", MODULOS)
def test_cada_modulo_tiene_su_forma(modulo):
    carpeta = APP / "modulos" / modulo
    for archivo in ("__init__.py", "contrato.py", "rutas.py"):
        assert (carpeta / archivo).is_file(), f"{modulo}/{archivo}"
    assert (carpeta / "migraciones").is_dir()
    assert "router" in (carpeta / "rutas.py").read_text(encoding="utf-8")


def _funciones_publicas(ruta: Path) -> list[ast.FunctionDef]:
    return [n for n in ast.parse(ruta.read_text(encoding="utf-8")).body
            if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")]


def _lanza_no_implementado(f: ast.FunctionDef) -> ast.Raise | None:
    cuerpo = [n for n in f.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
    if len(cuerpo) == 1 and isinstance(cuerpo[0], ast.Raise):
        exc = cuerpo[0].exc
        if isinstance(exc, ast.Call) and getattr(exc.func, "id", "") == "NotImplementedError":
            return cuerpo[0]
    return None


@pytest.mark.parametrize("modulo", MODULOS)
def test_el_contrato_tiene_tipos_docstring_y_el_issue_que_lo_implementa(modulo):
    funciones = _funciones_publicas(APP / "modulos" / modulo / "contrato.py")
    assert funciones, f"{modulo} no declara funciones públicas"
    for f in funciones:
        assert ast.get_docstring(f), f"{modulo}.{f.name}: falta docstring"
        argumentos = [a for a in f.args.args + f.args.kwonlyargs]
        assert all(a.annotation for a in argumentos), f"{modulo}.{f.name}: argumentos sin tipo"
        assert f.returns is not None, f"{modulo}.{f.name}: sin tipo de retorno"
        pendiente = _lanza_no_implementado(f)
        if pendiente is not None:
            mensaje = ast.literal_eval(pendiente.exc.args[0])
            numeros = {int(n) for n in re.findall(r"\b(\d+)\b", mensaje)}
            assert numeros & NUMEROS_DE_ISSUE[modulo], f"{modulo}.{f.name}: el mensaje no nombra su issue ({mensaje})"


# ------------------------------------------------ lo simulado lleva su marca

# Funciones que ya son reales: leen tablas del núcleo, sin simulación.
REALES = {
    "auditoria": None,  # todo el módulo
    "asistente": None,  # Don Dato (ADR 0015): sin funciones simuladas
    "conversacion": {"voz_disponible", "aviso_de_voz", "retirar_sensibles", "transcribir_nota", "voz_de_salida_disponible", "sintetizar_voz", "respuesta_libre_disponible", "responder_don_dato"},  # para Don Dato
    "identidad": {  # reales desde el #12: los datos personales del beneficiario y las concesiones
        "obtener_organizacion", "emitir_enlace_de_acceso", "aviso_vigente", "crear_beneficiario",
        "buscar_beneficiario_por_documento", "buscar_beneficiario_por_telefono", "consultar_contacto",
        "existe_beneficiario_ciudadano_por_documento",  # duplicados del registro ciudadano
        # Concesiones de lectura entre entidades (#12, CA-26): reales, leen y escriben sus tablas.
        "conceder_lectura", "listar_concesiones", "anular_concesion",
        "listar_padron_concedido", "obtener_beneficiario_concedido", "listar_organizaciones_receptoras",
        "normalizar_numero_solicitud", "formatear_numero_solicitud", "buscar_solicitud",  # #108
    },
    "registro": {  # reales desde el #39; los de canal, para el #23; el QR, desde el #24
        "registrar_negocio", "listar_negocios", "conteos_por_zona",
        "campos_del_registro", "validar_registro", "confirmar_registro_de_canal",
        "qr_vigente", "emitir_qr", "revocar_qr", "resolver_qr", "emitir_qr_al_registrar", "qr_del_comerciante",
        "obtener_negocio",  # para el cruce de oferta (ADR 0016)
    },
    "observatorio": {"listar_zonas", "obtener_zona"},
    "oferta": {  # reales desde su creación (ADR 0016)
        "listar_ofertas", "obtener_oferta", "ofertas_posibles_para", "confirmar_aviso", "anular_aviso", "listar_avisos",
        "entidades_con_oferta",  # lista del filtro por entidad del catálogo (T5)
        # la entidad publica su oferta con contacto institucional (ADR 0023, T8 y T13)
        "crear_oferta", "publicar_oferta", "cerrar_oferta", "anular_oferta", "ofertas_de_mi_organizacion",
        "validar_contacto",
    },
    "entregas": {  # reales desde el #18
        "crear_programa", "crear_jornada", "asignar_entregador", "asignar_entregador_a_varias",
        "quitar_de_jornada", "cancelar_jornada", "candidatos_de_jornada", "incluir_en_jornada", "mis_entregas",
        "reasignar_entrega", "cancelar_entrega",  # reales desde el #19 (CA-22)
        "listar_programas", "obtener_programa", "obtener_jornada", "listar_entregas", "lista_de_jornada",
        "conteos_confirmadas_por_zona",
        "aceptaciones_pendientes", "aceptar_confirmacion_como_beneficiario",  # reales desde el #25
        "registrar_posicion_entregador", "posiciones_activas",  # reales desde el #21
        "estado_de_solicitud",  # lectura mínima para "seguir mi apoyo" (#108)
    },
}
MARCA = re.compile(r"^# SIMULADO: lo reemplaza el issue #(\d+)$")


@pytest.mark.parametrize("modulo", MODULOS)
def test_toda_funcion_simulada_dice_que_issue_la_reemplaza(modulo):
    """Cada función pública del contrato es real, lanza NotImplementedError con su issue o lleva
    `# SIMULADO: lo reemplaza el issue #N` justo encima, con N uno de los issues del módulo."""
    ruta = APP / "modulos" / modulo / "contrato.py"
    lineas = ruta.read_text(encoding="utf-8").splitlines()
    for f in _funciones_publicas(ruta):
        reales = REALES.get(modulo, set())
        if reales is None or f.name in reales or _lanza_no_implementado(f) is not None:
            continue
        marca = MARCA.match(lineas[f.lineno - 2].strip()) if f.lineno >= 2 else None
        assert marca, f"{modulo}.{f.name}: falta '# SIMULADO: lo reemplaza el issue #N' encima de la función"
        assert int(marca.group(1)) in NUMEROS_DE_ISSUE[modulo], f"{modulo}.{f.name}: el issue #{marca.group(1)} no es de {modulo}"
