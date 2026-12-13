#!/usr/bin/env python3
"""Genera los archivos de src/app/datos_simulados/ (todos ficticios).

Los identificadores son deterministas (uuid5) para que los archivos no cambien de
un commit a otro. Lo único que varía al regenerar es el texto cifrado del
contacto, porque AES-GCM usa un nonce aleatorio por cada cifrado.

Además de las tablas, escribe tres archivos de ejemplo para la ingesta en
src/app/datos_simulados/archivos/ (un CSV con coma, uno con punto y coma y un XLSX,
con encabezados distintos entre sí y filas con errores típicos). El XLSX lo genera
openpyxl con fechas fijas, así que sus bytes no cambian entre ejecuciones.

La semilla cuenta una historia que las pruebas y las pantallas pueden recorrer:
- Cali tiene siete zonas. CALI-001, 002 y 003 reúnen cinco o más personas atendidas;
  CALI-004 (tres) y 005 (dos, una de ellas con cinco negocios) menos de cinco, para
  probar la supresión del observatorio; CALI-006 y 007 no tienen a nadie. Las dos zonas
  pequeñas suman cinco en cada cifra, así que el corte de la semilla no necesita
  supresión secundaria; los casos que la exigen se prueban con datos sintéticos.
- La Alcaldía (A) y la Fundación (B) comparten personas: Juan, Camila y Diego aparecen
  en las dos, para probar "posible duplicado" y "posible complemento".
- La jornada 2 de la Alcaldía trae una entrega en cada estado de
  docs/flujos/estados-de-la-entrega.md. "Entregada" es el estado reportada y
  "cancelada" es una entrega anulada con motivo (el esquema no tiene un estado propio).
- La jornada 7 es la lista de candidatos ordenada por puntaje: cinco personas con
  evidencias de distinta fuerza.

El seudónimo y el cifrado salen de las llaves de EJEMPLO de appsettings.example.json:
sirven para este entorno ficticio y para nada más.

Uso, desde la raíz del repositorio:
    python scripts/generar_datos_simulados.py
"""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import math
import os
import sys
import uuid
import zipfile
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SRC = RAIZ / "src"
os.environ["APPSETTINGS_PATH"] = str(SRC / "appsettings.example.json")
sys.path.insert(0, str(SRC))

from app.nucleo import seudonimo  # noqa: E402

DESTINO = SRC / "app" / "datos_simulados"
ESPACIO = uuid.UUID("5d0f1a52-7b6e-4a07-9a53-0f6e5a1c2d11")  # solo para derivar ids estables
AVISO = (
    "DATOS FICTICIOS para desarrollo y pruebas de TRAZA. Ninguna persona, documento, "
    "teléfono, negocio ni organización de este archivo es real."
)
CREADO = "2026-12-12T12:00:00+00:00"
# Texto ficticio del aviso de tratamiento de datos (Ley 1581 de 2012). Es el mismo que muestra el
# formulario de registro; antes de un piloto con datos reales lo revisa un abogado.
AVISO_VERSION = "v1-mvp-ficticio"
AVISO_TEXTO = (
    "Aviso de tratamiento de datos (versión de prueba con datos ficticios — Ley 1581 de 2012): "
    "TRAZA usa la información que usted declara únicamente para coordinar y verificar entregas "
    "de apoyo tras el sismo en Cali, Pereira y Manizales. Su negocio podrá aparecer como candidato "
    "en las jornadas de las entidades que atienden su zona. Si declara su documento, se guarda solo "
    "como seudónimo; su teléfono se guarda cifrado y nunca se publica. El observatorio público solo "
    "muestra cifras agregadas por zona, sin datos personales."
)
ANULACION = {"anulado_en": None, "anulado_por": None, "anulado_motivo": None}


def uid(nombre: str) -> str:
    return str(uuid.uuid5(ESPACIO, nombre))


# Alfabeto sin caracteres ambiguos (0/O, 1/I/L) para el número de solicitud (#108).
ALFABETO_SOLICITUD = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def numero_solicitud(identificador: str) -> str:
    """Código determinista de 10 caracteres para la semilla; en la API se genera al azar."""
    resumen = hashlib.sha256(identificador.encode("utf-8")).digest()
    return "SOL" + "".join(ALFABETO_SOLICITUD[b % 32] for b in resumen[:10])


def b64(crudo: bytes) -> str:
    return base64.b64encode(crudo).decode("ascii")


def contacto(tabla: str, id_fila: str, nombre: str, telefono: str) -> str:
    cuerpo = json.dumps({"nombre": nombre, "telefono": telefono}, ensure_ascii=False)
    return b64(seudonimo.cifrar_campo(cuerpo, tabla=tabla, campo="contacto_cifrado", id_fila=id_fila))


def doc(tipo: str, numero: str) -> tuple[str, int]:
    valor, version = seudonimo.seudonimo_documento(tipo, numero)
    return b64(valor), version


def escribir(tabla: str, archivo: str, filas: list[dict]) -> None:
    contenido = {"ficticio": True, "aviso": AVISO, "tabla": tabla, "filas": filas}
    (DESTINO / archivo).write_text(
        json.dumps(contenido, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"{archivo:24} {len(filas)} filas")


def hexagono(centro: tuple[float, float], radio: float) -> list[list[float]]:
    """Hexágono de vértice arriba en grados (la distorsión a esta latitud es despreciable)."""
    anillo = [
        [round(centro[0] + radio * math.cos(math.radians(30 + 60 * k)), 6),
         round(centro[1] + radio * math.sin(math.radians(30 + 60 * k)), 6)]
        for k in range(6)
    ]
    return anillo + [anillo[0]]


DESTINO_ARCHIVOS = DESTINO / "archivos"
FECHA_FIJA = (2026, 12, 12, 12, 0, 0)

# Negocios ficticios: (nombre, actividad). Se reparten en orden entre las personas.
TIPOS_NEGOCIO = [
    ("Panadería", "panadería"), ("Papelería", "papelería"), ("Ferretería", "ferretería"),
    ("Peluquería", "peluquería"), ("Miscelánea", "miscelánea"), ("Frutería", "venta de frutas"),
    ("Taller de calzado", "reparación de calzado"), ("Cafetería", "cafetería"),
    ("Lavandería", "lavandería"), ("Tienda de barrio", "tienda de barrio"),
]
# Personas con historia propia (clave -> nombre de pila ficticio).
CON_HISTORIA = {
    "z2-01": "Camila", "z3-07": "Diego", "z3-08": "Elena", "z3-09": "Fabio", "z3-10": "Hugo", "z3-11": "Gina",
}


# Pereira y Manizales: siete zonas cada una alrededor de la cabecera municipal (coordenada de la
# DIVIPOLA, datos.gov.co gdxc-w37w, consultada el 2026-12-11). Cada ciudad tiene su secretaría ficticia.
# Por zona, el estado de la entrega de cada persona: c confirmada, r reportada, p programada y
# - sin entrega. Pereira publica el embudo completo; en Manizales "con apoyo" queda a 4 personas de
# "registrados" y sale como dato protegido, y sus zonas 4 y 6 tienen menos de cinco personas.
OTRAS_CIUDADES = {
    "Pereira": {"prefijo": "PEREIRA", "cabecera": (-75.719711, 4.804985), "org": "Secretaría Ficticia de Desarrollo Económico de Pereira (FICTICIO)",
                "zonas": {1: "ccccc" "rr" "ppp", 2: "cccccc", 3: "rrr" "ppppp", 4: "ccc", 5: "cc"}},
    "Manizales": {"prefijo": "MANIZALES", "cabecera": (-75.491025, 5.057657), "org": "Secretaría Ficticia de Desarrollo Económico de Manizales (FICTICIO)",
                  "zonas": {1: "ccccc" "ppppp", 2: "ccccccc", 3: "pppppp", 4: "----", 6: "c"}},
}
ESTADO_POR_LETRA = {"c": "confirmada", "r": "reportada", "p": "programada"}
MALLA = [(0, 0), (1, 0), (0, 1), (-1, 1), (-1, 0), (0, -1), (1, -1)]


def desplazamiento(i: int) -> tuple[float, float]:
    """Punto dentro del hexágono, determinista: nunca se sale (radio 0,0045 grados)."""
    return ((i * 37) % 7 - 3) * 0.0004, ((i * 53) % 7 - 3) * 0.0003


def main() -> None:
    DESTINO.mkdir(parents=True, exist_ok=True)

    # ---- organizaciones y usuarios
    org_a, org_b, org_c = uid("org/alcaldia"), uid("org/fundacion"), uid("org/ciudadania")
    escribir("organizacion", "organizaciones.json", [
        {"id": org_a, "nombre": "Alcaldía Ficticia de Cali (FICTICIO)", "tipo": "alcaldia", "creado_en": CREADO, **ANULACION},
        {"id": org_b, "nombre": "Fundación Esperanza Ficticia (FICTICIO)", "tipo": "fundacion", "creado_en": CREADO, **ANULACION},
        # Dueña de lo que un comerciante registra por su cuenta: ninguna entidad lo trae en su padrón.
        {"id": org_c, "nombre": "Registro ciudadano (FICTICIO)", "tipo": "ciudadania", "creado_en": CREADO, **ANULACION},
        *[{"id": uid(f"org/{c['prefijo'].lower()}"), "nombre": c["org"], "tipo": "alcaldia", "creado_en": CREADO, **ANULACION}
          for c in OTRAS_CIUDADES.values()],
    ])
    org_ciudad = {ciudad: uid(f"org/{c['prefijo'].lower()}") for ciudad, c in OTRAS_CIUDADES.items()}

    # El orden importa: las pruebas toman al primer entregador y al primer analista por rol.
    personas = {
        "admin_a": ("admin", org_a, "Admin Alcaldía (FICTICIO)"),
        "entidad_a": ("entidad", org_a, "Analista Alcaldía (FICTICIO)"),
        "entidad_b": ("entidad", org_b, "Analista Fundación (FICTICIO)"),
        "entregador_a": ("entregador", org_a, "Entregador Uno (FICTICIO)"),
        "comerciante_a": ("comerciante", org_a, "Juan Comerciante (FICTICIO)"),
        "entregador_a2": ("entregador", org_a, "Entregador Dos (FICTICIO)"),
        "entregador_a3": ("entregador", org_a, "Entregador Tres (FICTICIO)"),
        "entregador_b": ("entregador", org_b, "Entregador Fundación (FICTICIO)"),
        # Veedor: rol de solo lectura en la Alcaldía (decisión del 2026-12-12, CA-27).
        "consulta_a": ("consulta", org_a, "Veedor Alcaldía (FICTICIO)"),
        # Al final para no cambiar quién es el primero de cada rol.
        **{f"entregador_{c['prefijo'].lower()}": ("entregador", org_ciudad[ciudad], f"Entregador {ciudad} (FICTICIO)")
           for ciudad, c in OTRAS_CIUDADES.items()},
    }
    usuario = {clave: uid(f"usuario/{clave}") for clave in personas}
    filas_usuarios = [
        {"id": uid(f"usuario_organizacion/{clave}"), "usuario_id": usuario[clave], "organizacion_id": org,
         "rol": rol, "nombre_visible": nombre, "creado_en": CREADO, **ANULACION}
        for clave, (rol, org, nombre) in personas.items()
    ]
    # Los tres comerciantes que se registraron por su cuenta tienen su membresía en el registro
    # ciudadano. La Fundación tomó al primero: su membresía en el registro ciudadano está anulada
    # ("tomado por ...") y tiene una vigente en la Fundación, que puede emitirle su enlace de acceso.
    nombre_b = "Fundación Esperanza Ficticia (FICTICIO)"
    for k in (1, 2, 3):
        propia = {"id": uid(f"usuario_organizacion/ciudadano{k}"), "usuario_id": uid(f"usuario/ciudadano{k}"),
                  "organizacion_id": org_c, "rol": "comerciante", "nombre_visible": "Comerciante del registro ciudadano (FICTICIO)",
                  "creado_en": CREADO, **ANULACION}
        if k == 1:
            propia.update(anulado_en=CREADO, anulado_por=usuario["entidad_b"], anulado_motivo=f"tomado por {nombre_b}")
        filas_usuarios.append(propia)
    filas_usuarios.append({
        "id": uid("usuario_organizacion/ciudadano1/fundacion"), "usuario_id": uid("usuario/ciudadano1"),
        "organizacion_id": org_b, "rol": "comerciante", "nombre_visible": "Comerciante del registro ciudadano (FICTICIO)",
        "creado_en": CREADO, **ANULACION})
    escribir("usuario_organizacion", "usuarios.json", filas_usuarios)

    entregador = {clave: uid(f"entregador/{clave}") for clave in ("a", "a2", "a3", "b")}
    entregador["a"] = uid("entregador/a")  # el id original
    orgs_entregador = {"a": org_a, "a2": org_a, "a3": org_a, "b": org_b}
    for ciudad, c in OTRAS_CIUDADES.items():
        k = c["prefijo"].lower()
        entregador[k], orgs_entregador[k] = uid(f"entregador/{k}"), org_ciudad[ciudad]
    escribir("entregador", "entregadores.json", [
        {"id": entregador[k], "organizacion_id": orgs_entregador[k], "usuario_id": usuario[f"entregador_{k}"],
         "creado_en": CREADO, **ANULACION}
        for k in ("a", "a2", "a3", "b", *(c["prefijo"].lower() for c in OTRAS_CIUDADES.values()))
    ])

    # ---- zonas: siete hexágonos de 500 m de lado alrededor del centro de Cali
    centro, radio = (-76.532, 3.4516), 0.0045
    zonas = []
    for indice, (q, r) in enumerate([(0, 0), (1, 0), (0, 1), (-1, 1), (-1, 0), (0, -1), (1, -1)], start=1):
        c = (centro[0] + radio * math.sqrt(3) * (q + r / 2), centro[1] + radio * 1.5 * r)
        zonas.append({
            "codigo": f"CALI-{indice:03d}", "ciudad": "Cali", "tamano_celda_m": 500,
            "geom": {"type": "Polygon", "coordinates": [hexagono(c, radio)]},
            "creado_en": CREADO, **ANULACION,
            "_centro": c,
        })
    for ciudad, datos_ciudad in OTRAS_CIUDADES.items():
        cx, cy = datos_ciudad["cabecera"]
        for indice, (q, r) in enumerate(MALLA, start=1):
            c = (round(cx + radio * math.sqrt(3) * (q + r / 2), 6), round(cy + radio * 1.5 * r, 6))
            zonas.append({
                "codigo": f"{datos_ciudad['prefijo']}-{indice:03d}", "ciudad": ciudad, "tamano_celda_m": 500,
                "geom": {"type": "Polygon", "coordinates": [hexagono(c, radio)]},
                "creado_en": CREADO, **ANULACION,
                "_centro": c,
            })
    centros = {z["codigo"]: z.pop("_centro") for z in zonas}
    escribir("zona", "zonas.json", zonas)

    # ---- personas: (clave, organización, zona, documento, nombre de pila o None, negocios)
    # Juan, Marta y Pedro son los tres originales (documentos 1000000001 a 1000000003).
    personas_ben: list[dict] = [
        {"clave": "juan", "org": org_a, "zona": "CALI-001", "doc": "1000000001", "nombre": "Juan Comerciante (FICTICIO)", "tel": "3000000001", "usuario": usuario["comerciante_a"]},
        {"clave": "marta", "org": org_a, "zona": "CALI-002", "doc": "1000000002", "nombre": "Marta Vendedora (FICTICIO)", "tel": "3000000002"},
        {"clave": "pedro", "org": org_b, "zona": "CALI-003", "doc": "1000000003", "nombre": "Pedro Artesano (FICTICIO)", "tel": "3000000003"},
    ]
    siguiente = 101
    for zona, cuantas in (("CALI-001", 11), ("CALI-002", 6), ("CALI-003", 11), ("CALI-004", 3), ("CALI-005", 2)):
        for k in range(1, cuantas + 1):
            clave = f"z{zona[-1]}-{k:02d}"
            p = {"clave": clave, "org": org_a, "zona": zona, "doc": f"{1000000000 + siguiente}"}
            if clave in CON_HISTORIA:
                p.update(nombre=f"{CON_HISTORIA[clave]} Ficticia ({clave}) (FICTICIO)", tel=f"30000{siguiente:05d}")
            personas_ben.append(p)
            siguiente += 1
    por_clave = {p["clave"]: p for p in personas_ben}
    # La Fundación tiene a Lucía y a Diego (la misma persona que Diego en la Alcaldía).
    personas_ben.append({"clave": "lucia", "org": org_b, "zona": "CALI-003", "doc": f"{1000000000 + siguiente}",
                         "nombre": "Lucía Ficticia (lucia) (FICTICIO)", "tel": f"30000{siguiente:05d}"})
    siguiente += 1
    personas_ben.append({"clave": "diego_b", "org": org_b, "zona": "CALI-003", "doc": por_clave["z3-07"]["doc"],
                         "nombre": "Diego Ficticia (z3-07) (FICTICIO)", "tel": por_clave["z3-07"]["tel"]})
    # Tres comerciantes que se registraron por su cuenta (organización de registro ciudadano). Ninguna
    # entidad los ve por defecto. El primero es Camila (de la Alcaldía, y con un registro de ayuda sin
    # vincular en la Fundación): señal "posible duplicado" para la Alcaldía y "posible complemento"
    # para la Fundación, que ya lo tomó. El segundo figura solo como registro de ayuda de la Alcaldía
    # (posible complemento para ella); el tercero no coincide con nadie.
    por_clave = {p["clave"]: p for p in personas_ben}
    for k, (zona, numero, nombre) in enumerate((
        ("CALI-002", por_clave["z2-01"]["doc"], "Ciudadana Uno"),
        ("CALI-003", "1000000999", "Ciudadano Dos"),
        ("CALI-001", "1000000998", "Ciudadana Tres"),
    ), start=1):
        personas_ben.append({
            "clave": f"ciudadano{k}", "org": org_c, "zona": zona, "doc": numero,
            "nombre": f"{nombre} (FICTICIO)", "tel": f"30009{k:05d}", "usuario": uid(f"usuario/ciudadano{k}"),
        })
    # Pereira y Manizales: personas sin nombre ni teléfono, cada una con un negocio en su zona.
    plan_otras: list[tuple[str, str, str]] = []  # (zona, persona, estado o "-")
    documento_otras = 1000005001
    for ciudad, datos_ciudad in OTRAS_CIUDADES.items():
        for indice, estados in datos_ciudad["zonas"].items():
            zona = f"{datos_ciudad['prefijo']}-{indice:03d}"
            for n, letra in enumerate(estados, start=1):
                clave = f"{zona.lower()}-{n:02d}"
                personas_ben.append({"clave": clave, "org": org_ciudad[ciudad], "zona": zona, "doc": str(documento_otras)})
                documento_otras += 1
                plan_otras.append((zona, clave, letra))
    por_clave = {p["clave"]: p for p in personas_ben}
    ben = {p["clave"]: uid(f"beneficiario/{p['clave']}") for p in personas_ben}

    # ---- versión del aviso de tratamiento de datos
    escribir("aviso_tratamiento", "avisos_tratamiento.json", [
        {"version": AVISO_VERSION, "texto": AVISO_TEXTO,
         "hash_contenido": b64(hashlib.sha256(AVISO_TEXTO.encode("utf-8")).digest()),
         "vigente_desde": CREADO, "creado_en": CREADO, **ANULACION},
    ])

    filas_ben = []
    for p in personas_ben:
        seud, version = doc("CC", p["doc"])
        indice, version_indice = seudonimo.indice_ciego("telefono", p["tel"]) if p.get("tel") else (None, None)
        filas_ben.append({
            "id": ben[p["clave"]], "organizacion_id": p["org"], "usuario_id": p.get("usuario"),
            "seudonimo_documento": seud, "version_llave": version,
            "numero_solicitud": numero_solicitud(ben[p["clave"]]),
            "contacto_cifrado": contacto("beneficiario", ben[p["clave"]], p["nombre"], p["tel"]) if p.get("tel") else None,
            "creado_en": CREADO, **ANULACION,
            "telefono_indice_ciego": None if indice is None else b64(indice), "telefono_version_indice": version_indice,
        })
    escribir("beneficiario", "beneficiarios.json", filas_ben)
    # Todos los beneficiarios de la semilla aceptaron la versión vigente del aviso (CA-19).
    escribir("aceptacion_aviso", "aceptaciones_aviso.json", [
        {"id": uid(f"aceptacion_aviso/{p['clave']}"), "organizacion_id": p["org"], "beneficiario_id": ben[p["clave"]],
         "aviso_version": AVISO_VERSION, "aceptado_en": CREADO, "creado_en": CREADO, **ANULACION}
        for p in personas_ben
    ])

    # Una entidad "toma" un registro ciudadano para verlo completo: queda quién, cuándo y por qué.
    escribir("toma_registro", "tomas_registro.json", [
        {"id": uid("toma/fundacion/ciudadano1"), "organizacion_id": org_b, "beneficiario_id": ben["ciudadano1"],
         "tomado_por": usuario["entidad_b"],
         "motivo": "Figura en nuestro archivo de diciembre con un bono de arriendo (FICTICIO)",
         "creado_en": CREADO, **ANULACION},
    ])

    # Ninguna entidad le concede nada a otra de entrada: por defecto una entidad no lee el padrón
    # de otra. Las concesiones las crea el administrador de la dueña del padrón (CA-26).
    escribir("concesion", "concesiones.json", [])

    filas_neg = []
    for indice, p in enumerate(personas_ben):
        nombre_tipo, actividad = TIPOS_NEGOCIO[indice % len(TIPOS_NEGOCIO)]
        nombres = {
            "juan": ("Tienda La Esquina (FICTICIO)", "tienda de barrio"),
            "marta": ("Frutas Marta (FICTICIO)", "venta de frutas"),
            "pedro": ("Artesanías Pedro (FICTICIO)", "artesanías"),
        }
        nombre, act = nombres.get(p["clave"], (f"{nombre_tipo} {p['clave']} (FICTICIO)", actividad))
        # CALI-005 tiene una sola persona con cinco negocios: cinco negocios no son cinco personas.
        cuantos = 5 if p["clave"] == "z5-01" else 1
        for n in range(cuantos):
            dx, dy = desplazamiento(indice * 5 + n)
            ident = uid(f"negocio/{p['clave']}") if n == 0 else uid(f"negocio/{p['clave']}/{n + 1}")
            filas_neg.append({
                "id": ident, "organizacion_id": p["org"], "beneficiario_id": ben[p["clave"]],
                "nombre": nombre if n == 0 else f"{nombre_tipo} {p['clave']} sucursal {n + 1} (FICTICIO)",
                "actividad": act, "zona_codigo": p["zona"],
                "ubicacion": {"type": "Point", "coordinates": [round(centros[p["zona"]][0] + 0.0008 + dx, 6),
                                                                 round(centros[p["zona"]][1] - 0.0006 + dy, 6)]},
                "creado_en": CREADO, **ANULACION,
            })
    escribir("negocio", "negocios.json", filas_neg)

    # ---- programas
    prog_a, prog_b = uid("programa/a"), uid("programa/b")
    prog_a2, prog_a3 = uid("programa/a2"), uid("programa/a3")
    escribir("programa", "programas.json", [
        {"id": prog_a, "organizacion_id": org_a, "nombre": "Kits de recuperación (FICTICIO)", "tipo_apoyo": "kit de recuperación",
         "periodo_inicio": "2026-12-01", "periodo_fin": "2027-03-31", "creado_en": CREADO, **ANULACION},
        {"id": prog_b, "organizacion_id": org_b, "nombre": "Alimentos (FICTICIO)", "tipo_apoyo": "kit de alimentos",
         "periodo_inicio": "2026-11-01", "periodo_fin": "2027-02-28", "creado_en": CREADO, **ANULACION},
        {"id": prog_a2, "organizacion_id": org_a, "nombre": "Bonos de arriendo (FICTICIO)", "tipo_apoyo": "bono de arriendo",
         "periodo_inicio": "2026-12-01", "periodo_fin": "2027-03-31", "creado_en": CREADO, **ANULACION},
        {"id": prog_a3, "organizacion_id": org_a, "nombre": "Mercado solidario (FICTICIO)", "tipo_apoyo": "kit de alimentos",
         "periodo_inicio": "2026-11-01", "periodo_fin": "2027-02-28", "creado_en": CREADO, **ANULACION},
        *[{"id": uid(f"programa/{c['prefijo'].lower()}"), "organizacion_id": org_ciudad[ciudad],
           "nombre": f"Apoyo al comercio de {ciudad} (FICTICIO)", "tipo_apoyo": "kit de recuperación",
           "periodo_inicio": "2026-12-01", "periodo_fin": "2027-03-31", "creado_en": CREADO, **ANULACION}
          for ciudad, c in OTRAS_CIUDADES.items()],
    ])

    # ---- jornadas: (clave) -> (organización, programa, zona, nombre, fecha)
    jornadas = {
        "a1": (org_a, prog_a, "CALI-001", "Jornada ficticia 1", "2026-12-20"),
        "a2": (org_a, prog_a, "CALI-001", "Jornada ficticia 2, una entrega en cada estado", "2026-12-08"),
        "a3": (org_a, prog_a2, "CALI-002", "Jornada ficticia 3", "2026-12-09"),
        "a4": (org_a, prog_a3, "CALI-003", "Jornada ficticia 4", "2026-12-06"),
        "a5": (org_a, prog_a2, "CALI-004", "Jornada ficticia 5", "2026-12-10"),
        "a6": (org_a, prog_a2, "CALI-005", "Jornada ficticia 6", "2026-12-10"),
        "a7": (org_a, prog_a3, "CALI-003", "Jornada ficticia 7, candidatos por puntaje", "2026-12-28"),
        "b1": (org_b, prog_b, "CALI-003", "Jornada ficticia de la Fundación", "2026-11-22"),
    }
    for ciudad, c in OTRAS_CIUDADES.items():
        for indice in c["zonas"]:
            zona = f"{c['prefijo']}-{indice:03d}"
            jornadas[zona.lower()] = (org_ciudad[ciudad], uid(f"programa/{c['prefijo'].lower()}"), zona,
                                      f"Jornada ficticia {ciudad} zona {indice}", "2026-12-07")
    jid = {k: uid(f"jornada/{k}") for k in jornadas}
    jid["a1"] = uid("jornada/a1")
    escribir("jornada", "jornadas.json", [
        {"id": jid[k], "organizacion_id": o, "programa_id": pr, "zona_codigo": z, "nombre": n, "fecha": f,
         "creado_en": CREADO, **ANULACION}
        for k, (o, pr, z, n, f) in jornadas.items()
    ])

    # ---- entregas: (jornada, persona, estado, entregador o None)
    motivo_cancelada = "cancelada: el beneficiario no estaba en el negocio (FICTICIO)"
    plan: list[tuple[str, str, str, str | None]] = [
        ("a1", "juan", "asignada", "a"), ("a1", "marta", "programada", None),
        *[("a2", f"z1-{k:02d}", "confirmada", "a2" if k % 2 else "a3") for k in range(1, 6)],
        ("a2", "z1-06", "reportada", "a2"), ("a2", "z1-07", "en_camino", "a3"), ("a2", "z1-08", "asignada", "a2"),
        ("a2", "z1-09", "programada", None), ("a2", "z1-10", "observada", "a3"), ("a2", "z1-11", "asignada", "a2"),
        ("a3", "marta", "confirmada", "a2"), *[("a3", f"z2-{k:02d}", "confirmada", "a2") for k in range(1, 7)],
        *[("a4", f"z3-{k:02d}", "confirmada", "a3") for k in range(1, 7)], ("a4", "z3-10", "reportada", "a3"),
        ("a5", "z4-01", "confirmada", "a3"), ("a5", "z4-02", "confirmada", "a3"), ("a5", "z4-03", "confirmada", "a3"),
        ("a6", "z5-01", "confirmada", "a3"), ("a6", "z5-02", "confirmada", "a3"),
        *[("a7", f"z3-{k:02d}", "programada", None) for k in range(7, 12)],
        ("b1", "pedro", "confirmada", "b"), ("b1", "diego_b", "confirmada", "b"), ("b1", "lucia", "reportada", "b"),
        *[(zona.lower(), persona, ESTADO_POR_LETRA[letra],
           None if letra == "p" else zona.split("-")[0].lower())
          for zona, persona, letra in plan_otras if letra != "-"],
    ]
    filas_entrega = []
    for j, persona, estado, quien in plan:
        o = jornadas[j][0]
        identificador = uid(f"entrega/{persona}") if j == "a1" else uid(f"entrega/{j}/{persona}")
        fila = {"id": identificador, "organizacion_id": o, "jornada_id": jid[j], "beneficiario_id": ben[persona],
                "entregador_id": None if quien is None else entregador[quien], "estado": estado,
                "creado_en": CREADO, **ANULACION}
        if (j, persona) == ("a2", "z1-11"):  # la cancelada es una entrega anulada con motivo
            fila.update(anulado_en="2026-12-08T09:00:00+00:00", anulado_por=usuario["entidad_a"], anulado_motivo=motivo_cancelada)
        filas_entrega.append(fila)
    escribir("entrega", "entregas.json", filas_entrega)

    # ---- registros de ayuda
    seud_juan, version = doc("CC", "1000000001")
    r1, r2 = uid("registro_ayuda/1"), uid("registro_ayuda/2")

    def registro(clave: str, org: str, *, persona: str | None, vinculado: bool, doc_numero: str | None, tipo: str,
                 fecha: str | None, certeza: float, archivo: str, monto: int | None = 150000,
                 descripcion: str | None = None, tel: str | None = None) -> dict:
        ident = uid(f"registro_ayuda/{clave}")
        seud, ver = doc("CC", doc_numero) if doc_numero else (None, None)
        return {
            "id": ident, "organizacion_id": org, "beneficiario_id": ben[persona] if vinculado and persona else None,
            "negocio_id": None, "seudonimo_documento": seud, "version_llave": ver,
            "contacto_cifrado": contacto("registro_ayuda", ident, "Persona del archivo (FICTICIO)", tel) if tel else None,
            "ciudad": "Cali", "direccion": None, "tipo_apoyo": tipo, "descripcion": descripcion, "monto_cop": monto,
            "fecha": fecha, "estado_entrega": "entregado", "archivo_origen": archivo, "certeza": certeza,
            "creado_en": CREADO, **ANULACION,
        }

    camila, elena, fabio = por_clave["z2-01"], por_clave["z3-08"], por_clave["z3-09"]
    registros = [
        # Los dos originales: uno sin vincular (mismo documento que Juan, de otra entidad) y uno vinculado.
        {"id": r1, "organizacion_id": org_b, "beneficiario_id": None, "negocio_id": None,
         "seudonimo_documento": seud_juan, "version_llave": version,
         "contacto_cifrado": contacto("registro_ayuda", r1, "Juan C. (FICTICIO)", "3000000001"),
         "ciudad": "Cali", "direccion": "Calle Ficticia 1 # 1-01", "tipo_apoyo": "kit de alimentos",
         "descripcion": "Kit de alimentos entregado en noviembre", "monto_cop": 150000, "fecha": "2026-11-20",
         "estado_entrega": "entregado", "archivo_origen": "fundacion_esperanza_noviembre_ficticio.xlsx",
         "certeza": 0.8, "creado_en": CREADO, **ANULACION},
        {"id": r2, "organizacion_id": org_b, "beneficiario_id": ben["pedro"], "negocio_id": uid("negocio/pedro"),
         "seudonimo_documento": None, "version_llave": None, "contacto_cifrado": None,
         "ciudad": "Cali", "direccion": None, "tipo_apoyo": "bono de arriendo",
         "descripcion": "Bono de arriendo, un mes", "monto_cop": 300000, "fecha": "2026-11-25",
         "estado_entrega": "entregado", "archivo_origen": "fundacion_esperanza_noviembre_ficticio.xlsx",
         "certeza": 0.9, "creado_en": CREADO, **ANULACION},
        # La Fundación entregó un bono de arriendo a Camila (persona de la Alcaldía): posible complemento o duplicado.
        registro("camila", org_b, persona=None, vinculado=False, doc_numero=camila["doc"], tipo="bono de arriendo",
                 fecha="2026-12-03", certeza=0.7, archivo="fundacion_esperanza_diciembre_ficticio.csv", monto=300000,
                 descripcion="Bono de arriendo, un mes"),
        # Dos ayudas de Lucía que no cuentan: una de antes del periodo y una sin fecha.
        registro("lucia-antes", org_b, persona="lucia", vinculado=True, doc_numero=None, tipo="kit de alimentos",
                 fecha="2026-10-20", certeza=0.9, archivo="fundacion_esperanza_octubre_ficticio.csv"),
        registro("lucia-sin-fecha", org_b, persona="lucia", vinculado=True, doc_numero=None, tipo="kit de alimentos",
                 fecha=None, certeza=0.6, archivo="fundacion_esperanza_octubre_ficticio.csv"),
        # La Alcaldía: Elena con ayuda vinculada, Fabio con una coincidencia pendiente y alguien que no está en su padrón.
        registro("elena", org_a, persona="z3-08", vinculado=True, doc_numero=elena["doc"], tipo="kit de alimentos",
                 fecha="2026-11-15", certeza=0.9, archivo="alcaldia_historico_ficticio.csv"),
        registro("fabio", org_a, persona="z3-09", vinculado=False, doc_numero=fabio["doc"], tipo="kit de alimentos",
                 fecha="2026-11-18", certeza=0.7, archivo="alcaldia_historico_ficticio.csv"),
        registro("ajeno", org_a, persona=None, vinculado=False, doc_numero="1000000999", tipo="kit de alimentos",
                 fecha="2026-11-19", certeza=0.7, archivo="alcaldia_historico_ficticio.csv"),
    ]
    escribir("registro_ayuda", "registros_ayuda.json", registros)

    escribir_archivos_de_ejemplo(por_clave)


# ------------------------------------------------------- archivos para la ingesta

def escribir_csv(nombre: str, filas: list[list[str]], *, delimitador: str, codificacion: str) -> None:
    DESTINO_ARCHIVOS.mkdir(parents=True, exist_ok=True)
    memoria = io.StringIO()
    csv.writer(memoria, delimiter=delimitador, lineterminator="\r\n").writerows(filas)
    (DESTINO_ARCHIVOS / nombre).write_bytes(memoria.getvalue().encode(codificacion))
    print(f"archivos/{nombre:44} {len(filas) - 1} filas")


def escribir_xlsx(nombre: str, hoja: list[list[object]], notas: list[list[object]]) -> None:
    """XLSX con openpyxl y bytes estables: fechas fijas en las propiedades y en el ZIP."""
    from openpyxl import Workbook

    libro = Workbook()
    libro.properties.creator = "TRAZA (datos ficticios)"
    libro.properties.created = libro.properties.modified = datetime(*FECHA_FIJA)
    h = libro.active
    h.title = "Ayudas"
    for fila in hoja:
        h.append(fila)
    n = libro.create_sheet("Notas")
    for fila in notas:
        n.append(fila)
    memoria = io.BytesIO()
    libro.save(memoria)
    DESTINO_ARCHIVOS.mkdir(parents=True, exist_ok=True)
    salida = io.BytesIO()
    with zipfile.ZipFile(memoria) as origen, zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as destino:
        for info in origen.infolist():
            nueva = zipfile.ZipInfo(info.filename, date_time=FECHA_FIJA)
            nueva.compress_type = zipfile.ZIP_DEFLATED
            destino.writestr(nueva, origen.read(info.filename))
    (DESTINO_ARCHIVOS / nombre).write_bytes(salida.getvalue())
    print(f"archivos/{nombre:44} {len(hoja) - 2} filas")


def escribir_archivos_de_ejemplo(p: dict[str, dict]) -> None:
    """Tres archivos de tres entidades ficticias, con encabezados distintos y errores típicos."""
    d = {k: v["doc"] for k, v in p.items()}

    # 1. Coma, UTF-8 con marca de orden de bytes (como lo guarda Excel).
    encabezado = ["Cédula", "Nombre completo", "Celular", "Nombre del local", "Ciudad", "Dirección",
                  "Tipo de ayuda", "Valor", "Fecha entrega", "Estado"]
    filas = [
        [d["pedro"], "Pedro Artesano (FICTICIO)", "3000000003", "Artesanías Pedro (FICTICIO)", "Cali", "Calle Ficticia 3 # 3-03", "Kit de alimentos", "$ 150.000", "2026-12-02", "Entregado"],
        [d["lucia"], "Lucía Ficticia (FICTICIO)", "300 000 0120", "Local de Lucía (FICTICIO)", "Cali", "Carrera Ficticia 4 # 5-06", "kit de alimentos", "150000", "03/12/2026", "Entregado"],
        [d["diego_b"], "Diego Ficticia (FICTICIO)", "3000000107", "Local de Diego (FICTICIO)", "Cali", "Calle Ficticia 7 # 8-09", "Mercado", "150.000", "05-12-2026", "ENTREGADO"],
        ["1000000901", "Persona Uno (FICTICIO)", "3000000901", "Local Uno (FICTICIO)", "Cali", "Calle Ficticia 9 # 1-01", "Bono de arriendo", "300.000,00", "2026-12-01", "Entregado"],
        ["1000000902", "Persona Dos (FICTICIO)", "3000000902", "Local Dos (FICTICIO)", "Cali", "Calle Ficticia 9 # 2-02", "Kit de alimentos", "150000", "2026-11-28", "Pendiente"],
        ["", "Persona sin documento (FICTICIO)", "3000000903", "Local Tres (FICTICIO)", "Cali", "", "Kit de alimentos", "150000", "2026-12-04", "Entregado"],
        # Errores típicos: cada uno debe quedar marcado con su motivo y sin guardarse.
        ["1000000904", "Persona Cuatro (FICTICIO)", "3000000904", "Local Cuatro (FICTICIO)", "Cali", "Calle Ficticia 9 # 4-04", "Kit de alimentos", "150000", "31/02/2026", "Entregado"],
        ["1000000905", "Persona Cinco (FICTICIO)", "3000000905", "Local Cinco (FICTICIO)", "Cali", "Calle Ficticia 9 # 5-05", "Kit de alimentos", "abc", "2026-12-04", "Entregado"],
        ["1000000906", "Persona Seis (FICTICIO)", "3000000906", "Local Seis (FICTICIO)", "", "Calle Ficticia 9 # 6-06", "Kit de alimentos", "150000", "2026-12-04", "Entregado"],
        ["1000000907", "Persona Siete (FICTICIO)", "3000000907", "Local Siete (FICTICIO)", "Cali", "Calle Ficticia 9 # 7-07", "", "150000", "2026-12-04", "Entregado"],
        ["N/A", "Persona Ocho (FICTICIO)", "3000000908", "Local Ocho (FICTICIO)", "Cali", "Calle Ficticia 9 # 8-08", "Kit de alimentos", "150000", "2026-12-04", "Entregado"],
        ["1000000909", "Persona Nueve (FICTICIO)", "300123", "Local Nueve (FICTICIO)", "Cali", "Calle Ficticia 9 # 9-09", "Kit de alimentos", "150000", "2026-12-04", "Entregado"],
        ["1000000901", "Persona Uno (FICTICIO)", "3000000901", "Local Uno (FICTICIO)", "Cali", "Calle Ficticia 9 # 1-01", "Bono de arriendo", "300.000,00", "2026-12-01", "Entregado"],
        ["", "", "", "", "", "", "", "", "", ""],
        ["1000000910", "Persona Diez (FICTICIO)", "3000000910", "Local Diez (FICTICIO)", "Cali", "Calle Ficticia 9 # 10-10", "Kit de alimentos", "-50000", "2026-12-04", "Entregado"],
    ]
    escribir_csv("fundacion_esperanza_diciembre_ficticio.csv", [encabezado, *filas], delimitador=",", codificacion="utf-8-sig")

    # 2. Punto y coma, Windows-1252 (así guarda Excel en español), otro orden y columnas sin equivalente.
    encabezado = ["Tipo Doc", "Documento", "Beneficiario", "Teléfono", "Negocio", "Municipio", "Barrio/Dirección",
                  "Apoyo entregado", "Descripción", "Monto (COP)", "Fecha", "Observaciones", "Código interno"]
    filas = [
        ["CC", d["z3-09"], "Fabio Ficticia (FICTICIO)", "3000000109", "Cafetería Fabio (FICTICIO)", "Cali", "Barrio Ficticio 1", "Kit de alimentos", "Mercado para una familia", "150.000", "2026-11-18", "", "A-001"],
        ["CC", d["z3-11"], "Gina Ficticia (FICTICIO)", "3000000111", "Tienda Gina (FICTICIO)", "Cali", "Barrio Ficticio 2", "Bono de arriendo", "Un mes de arriendo", "300.000", "18/11/2026", "Entrega en el local", "A-002"],
        ["CC", d["z1-01"], "Persona z1-01 (FICTICIO)", "3000000112", "Local z1-01 (FICTICIO)", "Cali", "Barrio Ficticio 3", "Kit de recuperación", "Kit de herramientas", "1.500.000,00", "2026-12-01", "", "A-003"],
        ["CC", d["z1-02"], "Persona z1-02 (FICTICIO)", "", "Local z1-02 (FICTICIO)", "Cali", "Barrio Ficticio 4", "Kit de recuperación", "Kit de herramientas", "1.500.000", "2026-12-01", "", "A-004"],
        ["CC", "1000000999", "Persona Ajena (FICTICIO)", "3000000999", "Local Ajeno (FICTICIO)", "Cali", "Barrio Ficticio 5", "Kit de alimentos", "Mercado para una familia", "150.000", "2026-11-19", "No está en el padrón", "A-005"],
        ["CC", d["z2-01"], "Camila Ficticia (FICTICIO)", "3000000102", "Local de Camila (FICTICIO)", "Cali", "Barrio Ficticio 6", "Kit de alimentos", "Mercado para una familia", "150.000", "2026-11-30", "", "A-006"],
        # Errores típicos de este archivo.
        ["X", "1000000911", "Persona Once (FICTICIO)", "3000000911", "Local Once (FICTICIO)", "Cali", "Barrio Ficticio 7", "Kit de alimentos", "", "150.000", "2026-11-18", "", "A-007"],
        ["CC", "ABC", "Persona Doce (FICTICIO)", "3000000912", "Local Doce (FICTICIO)", "Cali", "Barrio Ficticio 8", "Kit de alimentos", "", "150.000", "2026-11-18", "", "A-008"],
        ["CC", "1000000913", "Persona Trece (FICTICIO)", "3000000913", "Local Trece (FICTICIO)", "Cali", "Barrio Ficticio 9", "Kit de alimentos", "", "150.000", "ayer", "", "A-009"],
        ["CC", "1000000914", "Persona Catorce (FICTICIO)", "3000000914", "Local Catorce (FICTICIO)", "Cali", "Barrio Ficticio 10", "Kit de alimentos", "", "1.5.0", "2026-11-18", "", "A-010"],
        ["CC", "1000000915", "Persona Quince (FICTICIO)", "3000000915", "Local Quince (FICTICIO)", "Cali", "Barrio Ficticio 11", "Kit de alimentos", "", "150.000,75", "2026-11-18", "monto con centavos", "A-011"],
    ]
    escribir_csv("alcaldia_historico_ficticio.csv", [encabezado, *filas], delimitador=";", codificacion="cp1252")

    # 3. XLSX con un título antes de los encabezados, celdas con tipo real y una segunda hoja de notas.
    encabezado = ["NIT / CC", "Representante", "Tel.", "Establecimiento", "Municipio", "Localidad", "Dir.", "Concepto",
                  "Cant.", "Valor total", "Fecha de entrega", "¿Entregado?"]
    hoja = [
        ["Gremio de comerciantes ficticio, reporte de ayudas de diciembre (datos ficticios)"],
        encabezado,
        [int(d["z2-02"]), "Persona z2-02 (FICTICIO)", 3000000103, "Local z2-02 (FICTICIO)", "Cali", "Comuna 3", "Carrera Ficticia 1 # 1-1", "Bono de arriendo", 1, 300000, datetime(2026, 12, 4), "Sí"],
        [int(d["z2-03"]), "Persona z2-03 (FICTICIO)", 3000000104, "Local z2-03 (FICTICIO)", "Cali", "Comuna 3", "Carrera Ficticia 2 # 2-2", "Bono de arriendo", 1, 300000, datetime(2026, 12, 4), "Sí"],
        [d["z1-03"], "Persona z1-03 (FICTICIO)", "3000000113", "Local z1-03 (FICTICIO)", "Cali", "Comuna 9", "Carrera Ficticia 3 # 3-3", "Kit de alimentos", 2, 300000, datetime(2026, 12, 5), "Sí"],
        [d["z1-04"], "Persona z1-04 (FICTICIO)", "3000000114", "Local z1-04 (FICTICIO)", "Cali", "Comuna 9", "Carrera Ficticia 4 # 4-4", "Kit de alimentos", 1, "$ 150.000", datetime(2026, 12, 5), "No"],
        # Errores típicos: fecha escrita en texto, cantidad ilegible, documento con letras, fila duplicada.
        ["1000000916", "Persona Dieciséis (FICTICIO)", "3000000916", "Local Dieciséis (FICTICIO)", "Cali", "Comuna 2", "Carrera Ficticia 5 # 5-5", "Kit de alimentos", 1, 150000, "pronto", "Sí"],
        ["1000000917", "Persona Diecisiete (FICTICIO)", "3000000917", "Local Diecisiete (FICTICIO)", "Cali", "Comuna 2", "Carrera Ficticia 6 # 6-6", "", 1, 150000, datetime(2026, 12, 5), "Sí"],
        ["1000000918 #", "Persona Dieciocho (FICTICIO)", "3000000918", "Local Dieciocho (FICTICIO)", "Cali", "Comuna 2", "Carrera Ficticia 7 # 7-7", "Kit de alimentos", 1, 150000, datetime(2026, 12, 5), "Sí"],
        [int(d["z2-02"]), "Persona z2-02 (FICTICIO)", 3000000103, "Local z2-02 (FICTICIO)", "Cali", "Comuna 3", "Carrera Ficticia 1 # 1-1", "Bono de arriendo", 1, 300000, datetime(2026, 12, 4), "Sí"],
    ]
    notas = [["Archivo ficticio para probar la importación de TRAZA. La hoja Ayudas trae el título antes de los encabezados."]]
    escribir_xlsx("gremio_comerciantes_ficticio.xlsx", hoja, notas)


if __name__ == "__main__":
    main()
