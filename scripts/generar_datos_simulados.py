#!/usr/bin/env python3
"""Genera los archivos de src/app/datos_simulados/ (todos ficticios).

Los identificadores son deterministas (uuid5) para que los archivos no cambien de
un commit a otro. Lo único que varía al regenerar es el texto cifrado del
contacto, porque AES-GCM usa un nonce aleatorio por cada cifrado.

El seudónimo y el cifrado salen de las llaves de EJEMPLO de appsettings.example.json:
sirven para este entorno ficticio y para nada más.

Uso, desde la raíz del repositorio:
    python scripts/generar_datos_simulados.py
"""

from __future__ import annotations

import base64
import json
import math
import os
import sys
import uuid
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
ANULACION = {"anulado_en": None, "anulado_por": None, "anulado_motivo": None}


def uid(nombre: str) -> str:
    return str(uuid.uuid5(ESPACIO, nombre))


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


def main() -> None:
    DESTINO.mkdir(parents=True, exist_ok=True)

    # ---- organizaciones y usuarios
    org_a, org_b = uid("org/alcaldia"), uid("org/fundacion")
    escribir("organizacion", "organizaciones.json", [
        {"id": org_a, "nombre": "Alcaldía Ficticia de Cali (FICTICIO)", "tipo": "alcaldia", "creado_en": CREADO, **ANULACION},
        {"id": org_b, "nombre": "Fundación Esperanza Ficticia (FICTICIO)", "tipo": "fundacion", "creado_en": CREADO, **ANULACION},
    ])

    personas = {
        "admin_a": ("admin", org_a, "Admin Alcaldía (FICTICIO)"),
        "entidad_a": ("entidad", org_a, "Analista Alcaldía (FICTICIO)"),
        "entidad_b": ("entidad", org_b, "Analista Fundación (FICTICIO)"),
        "entregador_a": ("entregador", org_a, "Entregador Uno (FICTICIO)"),
        "comerciante_a": ("comerciante", org_a, "Juan Comerciante (FICTICIO)"),
    }
    usuario = {clave: uid(f"usuario/{clave}") for clave in personas}
    escribir("usuario_organizacion", "usuarios.json", [
        {"id": uid(f"usuario_organizacion/{clave}"), "usuario_id": usuario[clave], "organizacion_id": org,
         "rol": rol, "nombre_visible": nombre, "creado_en": CREADO, **ANULACION}
        for clave, (rol, org, nombre) in personas.items()
    ])

    entregador_a = uid("entregador/a")
    escribir("entregador", "entregadores.json", [
        {"id": entregador_a, "organizacion_id": org_a, "usuario_id": usuario["entregador_a"],
         "creado_en": CREADO, **ANULACION},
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
    centros = {z["codigo"]: z.pop("_centro") for z in zonas}
    escribir("zona", "zonas.json", zonas)

    # ---- beneficiarios (documentos ficticios 1000000001...) y sus negocios
    ben = {"juan": uid("beneficiario/juan"), "marta": uid("beneficiario/marta"), "pedro": uid("beneficiario/pedro")}
    datos_ben = [
        ("juan", org_a, usuario["comerciante_a"], "1000000001", "Juan Comerciante (FICTICIO)", "3000000001"),
        ("marta", org_a, None, "1000000002", "Marta Vendedora (FICTICIO)", "3000000002"),
        ("pedro", org_b, None, "1000000003", "Pedro Artesano (FICTICIO)", "3000000003"),
    ]
    filas_ben = []
    for clave, org, usuario_id, numero, nombre, telefono in datos_ben:
        seud, version = doc("CC", numero)
        filas_ben.append({
            "id": ben[clave], "organizacion_id": org, "usuario_id": usuario_id,
            "seudonimo_documento": seud, "version_llave": version,
            "contacto_cifrado": contacto("beneficiario", ben[clave], nombre, telefono),
            "creado_en": CREADO, **ANULACION,
        })
    escribir("beneficiario", "beneficiarios.json", filas_ben)

    negocios = [
        ("juan", org_a, "Tienda La Esquina (FICTICIO)", "tienda de barrio", "CALI-001"),
        ("marta", org_a, "Frutas Marta (FICTICIO)", "venta de frutas", "CALI-002"),
        ("pedro", org_b, "Artesanías Pedro (FICTICIO)", "artesanías", "CALI-003"),
    ]
    escribir("negocio", "negocios.json", [
        {"id": uid(f"negocio/{clave}"), "organizacion_id": org, "beneficiario_id": ben[clave], "nombre": nombre,
         "actividad": actividad, "zona_codigo": zona,
         "ubicacion": {"type": "Point", "coordinates": [round(centros[zona][0] + 0.0008, 6), round(centros[zona][1] - 0.0006, 6)]},
         "creado_en": CREADO, **ANULACION}
        for clave, org, nombre, actividad, zona in negocios
    ])

    # ---- programas, jornadas y entregas
    prog_a, prog_b = uid("programa/a"), uid("programa/b")
    escribir("programa", "programas.json", [
        {"id": prog_a, "organizacion_id": org_a, "nombre": "Kits de recuperación (FICTICIO)", "tipo_apoyo": "kit de recuperación",
         "periodo_inicio": "2026-12-01", "periodo_fin": "2027-03-31", "creado_en": CREADO, **ANULACION},
        {"id": prog_b, "organizacion_id": org_b, "nombre": "Alimentos (FICTICIO)", "tipo_apoyo": "kit de alimentos",
         "periodo_inicio": "2026-11-01", "periodo_fin": "2027-02-28", "creado_en": CREADO, **ANULACION},
    ])
    jornada_a = uid("jornada/a1")
    escribir("jornada", "jornadas.json", [
        {"id": jornada_a, "organizacion_id": org_a, "programa_id": prog_a, "zona_codigo": "CALI-001",
         "nombre": "Jornada ficticia 1", "fecha": "2026-12-20", "creado_en": CREADO, **ANULACION},
    ])
    escribir("entrega", "entregas.json", [
        {"id": uid("entrega/juan"), "organizacion_id": org_a, "jornada_id": jornada_a, "beneficiario_id": ben["juan"],
         "entregador_id": entregador_a, "estado": "asignada", "creado_en": CREADO, **ANULACION},
        {"id": uid("entrega/marta"), "organizacion_id": org_a, "jornada_id": jornada_a, "beneficiario_id": ben["marta"],
         "entregador_id": None, "estado": "programada", "creado_en": CREADO, **ANULACION},
    ])

    # ---- registros de ayuda de la fundación: uno sin vincular (mismo documento que Juan) y uno vinculado
    seud_juan, version = doc("CC", "1000000001")
    r1, r2 = uid("registro_ayuda/1"), uid("registro_ayuda/2")
    escribir("registro_ayuda", "registros_ayuda.json", [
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
    ])


if __name__ == "__main__":
    main()
