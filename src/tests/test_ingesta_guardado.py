"""Pruebas del guardado de la ingesta: almacén de registros, ids derivados y valores del registro (issue [15] #15).

Datos ficticios. La fila de origen no se guarda (PENDIENTE-REVISION B1).
"""

from __future__ import annotations

import base64
import json
from uuid import UUID

import pytest

from app.modulos.ingesta import guardado
from app.modulos.ingesta.analisis import analizar_archivo
from app.modulos.ingesta.guardado import AlmacenDeRegistros, estado_de_entrega, id_de_importacion, id_de_registro, valores_de_registro
from app.modulos.ingesta.mapeo import proponer_mapeo
from app.modulos.ingesta.normalizacion import normalizar_fila
from app.modulos.ingesta.trabajador import procesar_importacion
from app.modulos.ingesta.validacion import ESTADO_LISTA, validar_filas
from app.nucleo import datos, seudonimo
from app.nucleo.datos import esquema
from app.nucleo.datos.protocolo import Conflicto

from .ayuda_ingesta import construir_csv

# --- CONSTANTS ------------------------------------------------------------

CERTEZA = 0.7
ENCABEZADOS = ["Tipo Doc", "Documento", "Nombre completo", "Celular", "Correo", "Ciudad", "Tipo de ayuda", "Monto"]
FILA = ["CC", "1099000001", "Ana Ficticia", "3105500001", "Ana.Ficticia@Example.org", "Cali", "kit de alimentos", "150000"]


# --- HELPERS --------------------------------------------------------------

# The first validated row of a one-row file, normalized and validated like the worker does.
def _fila_validada(fila: list[str] = FILA):
    mapeo = proponer_mapeo(ENCABEZADOS, [fila])
    informe = validar_filas([normalizar_fila(1, fila, mapeo)], CERTEZA)
    return informe.filas[0]


# --- IDS ------------------------------------------------------------------

# The ids come from the import and the row, so they are the same on every attempt and on every machine.
def test_los_ids_de_importacion_y_de_registro_son_estables_y_dependen_de_lo_que_corresponde() -> None:
    organizacion = UUID(int=7)
    base = id_de_importacion(organizacion, "a.csv", "abc", None)
    assert base == id_de_importacion(organizacion, "a.csv", "abc", None)
    otros = {
        id_de_importacion(UUID(int=8), "a.csv", "abc", None),
        id_de_importacion(organizacion, "b.csv", "abc", None),
        id_de_importacion(organizacion, "a.csv", "abd", None),
        id_de_importacion(organizacion, "a.csv", "abc", "Hoja 2"),
    }
    assert base not in otros and len(otros) == 4
    assert id_de_registro(base, 1) == id_de_registro(base, 1) != id_de_registro(base, 2)
    assert UUID(id_de_registro(base, 1)).version == 5


# --- ESTADO DE ENTREGA ----------------------------------------------------

# The delivery state is reduced to two known values, or kept as the file's own word without accents.
@pytest.mark.parametrize(
    "texto,esperado",
    [("Sí", "entregado"), ("ENTREGADA", "entregado"), ("x", "entregado"), ("1", "entregado"), ("No", "no entregado"),
     ("No entregada", "no entregado"), ("  Pendiente  ", "pendiente"), ("En Tránsito", "en transito"), ("", None), ("   ", None)],
)
def test_el_estado_de_entrega_se_reduce_a_valores_conocidos(texto: str, esperado: str | None) -> None:
    assert estado_de_entrega(texto) == esperado


# --- VALORES DEL REGISTRO -------------------------------------------------

# The document only goes in as a pseudonym; name, phone, business and email only go in encrypted.
def test_el_registro_lleva_el_documento_como_seudonimo_y_el_contacto_cifrado() -> None:
    fila = _fila_validada()
    assert fila.estado == ESTADO_LISTA
    identificador = id_de_registro(UUID(int=1), 1)
    valores = valores_de_registro(fila, identificador, "ana.csv")
    assert valores["seudonimo_documento"] == seudonimo.seudonimo_documento("CC", "1099000001")[0]
    assert (valores["ciudad"], valores["tipo_apoyo"], valores["monto_cop"], valores["archivo_origen"]) == ("Cali", "kit de alimentos", 150000, "ana.csv")
    assert "1099000001" not in json.dumps(valores, default=str) and "3105500001" not in json.dumps(valores, default=str)
    contacto = json.loads(
        seudonimo.descifrar_campo(valores["contacto_cifrado"], tabla="registro_ayuda", campo="contacto_cifrado", id_fila=identificador)
    )
    assert contacto == {"nombre": "Ana Ficticia", "telefono": "3105500001", "correo": "ana.ficticia@example.org"}


# The type of document in the file decides the pseudonym; without that column CC is assumed (PENDIENTE-REVISION).
def test_el_tipo_de_documento_del_archivo_cambia_el_seudonimo_y_sin_columna_se_asume_cc() -> None:
    con_ce = valores_de_registro(_fila_validada(["CE", *FILA[1:]]), id_de_registro(UUID(int=1), 1), "x.csv")
    con_cc = valores_de_registro(_fila_validada(), id_de_registro(UUID(int=1), 1), "x.csv")
    assert con_ce["seudonimo_documento"] != con_cc["seudonimo_documento"]
    sin_tipo = ["Documento", "Ciudad", "Tipo de ayuda"], ["1099000001", "Cali", "kit de alimentos"]
    informe = validar_filas([normalizar_fila(1, sin_tipo[1], proponer_mapeo(*[sin_tipo[0], [sin_tipo[1]]]))], CERTEZA)
    sin_columna = valores_de_registro(informe.filas[0], id_de_registro(UUID(int=1), 1), "x.csv")
    assert sin_columna["seudonimo_documento"] == con_cc["seudonimo_documento"]


# A row without name, phone, business, email or document gets no contact and no pseudonym.
def test_una_fila_sin_datos_personales_no_inventa_contacto_ni_seudonimo() -> None:
    mapeo = proponer_mapeo(["Ciudad", "Tipo de ayuda"], [["Cali", "kit de alimentos"]])
    fila = validar_filas([normalizar_fila(1, ["Cali", "kit de alimentos"], mapeo)], CERTEZA).filas[0]
    valores = valores_de_registro(fila, id_de_registro(UUID(int=1), 1), "x.csv")
    assert "contacto_cifrado" not in valores and "seudonimo_documento" not in valores
    assert (valores["direccion"], valores["monto_cop"], valores["fecha"], valores["estado_entrega"]) == (None, None, None, None)


# --- ALMACÉN --------------------------------------------------------------

# Saving a part twice, or the whole run twice, leaves one record per row; an annulled one is never reopened.
def test_el_almacen_guarda_cada_fila_una_vez_y_no_reabre_un_registro_anulado(personas) -> None:
    contenido = construir_csv([ENCABEZADOS, FILA, ["CC", "1099000002", "Luis Ficticio", "3105500002", "", "Cali", "bono de arriendo", "300000"]])
    resultado = analizar_archivo("almacen.csv", contenido, certeza_fuente=CERTEZA)
    from app.modulos.ingesta.analisis import preparar_importacion

    preparacion = preparar_importacion("almacen.csv", contenido, certeza_fuente=CERTEZA)
    identificador = UUID(int=3)
    entidad = personas["entidad_a"]
    with datos.sesion(entidad) as s:
        almacen = AlmacenDeRegistros(s.repo("ingesta"), identificador, "almacen.csv")
        procesar_importacion(identificador, preparacion.registros, resultado.propuesta, CERTEZA, almacen)
        assert (almacen.listas, almacen.guardadas, almacen.ya_existian) == (2, 2, 0)
        segundo = AlmacenDeRegistros(s.repo("ingesta"), identificador, "almacen.csv")
        procesar_importacion(identificador, preparacion.registros, resultado.propuesta, CERTEZA, segundo)
        assert (segundo.guardadas, segundo.ya_existian) == (0, 2)
        primero = id_de_registro(identificador, 1)
        s.repo("ingesta").anular("registro_ayuda", primero, "prueba")
        tercero = AlmacenDeRegistros(s.repo("ingesta"), identificador, "almacen.csv")
        with pytest.raises(Conflicto, match="anulado"):
            procesar_importacion(identificador, preparacion.registros, resultado.propuesta, CERTEZA, tercero)


# The store keeps the same part from being saved twice and exposes the progress of this run only.
def test_el_almacen_ignora_una_parte_ya_guardada_y_solo_conoce_su_importacion(personas) -> None:
    from app.modulos.ingesta.analisis import preparar_importacion
    from app.modulos.ingesta.trabajador import AvanceDeImportacion

    contenido = construir_csv([ENCABEZADOS, FILA])
    preparacion = preparar_importacion("p.csv", contenido, certeza_fuente=CERTEZA)
    filas = validar_filas(
        [normalizar_fila(1, preparacion.registros[0], preparacion.resultado.propuesta)], CERTEZA
    ).filas
    identificador = UUID(int=4)
    with datos.sesion(personas["entidad_a"]) as s:
        almacen = AlmacenDeRegistros(s.repo("ingesta"), identificador, "p.csv")
        assert almacen.avance(identificador) is None
        avance = AvanceDeImportacion(identificador, 1, 500).con_parte(0)
        almacen.guardar_parte(avance, 0, filas)
        almacen.guardar_parte(avance, 0, filas)
        assert (almacen.listas, almacen.guardadas) == (1, 1) and almacen.avance(identificador) == avance
        assert almacen.avance(UUID(int=5)) is None


# The reasons of rows that were not saved are capped, and the cap says how many were left out.
def test_los_motivos_de_las_filas_no_guardadas_tienen_tope_y_se_cuentan(personas, monkeypatch) -> None:
    monkeypatch.setattr(guardado, "MAX_FILAS_CON_MOTIVO", 2)
    mapeo = proponer_mapeo(["Ciudad", "Tipo de ayuda"], [["Cali", "kit de alimentos"]])
    tipos = ["alimentos", "herramientas", "dinero", "kit de recuperación", "bono de arriendo"]
    filas = validar_filas([normalizar_fila(n, ["", tipo], mapeo) for n, tipo in enumerate(tipos, start=1)], CERTEZA).filas
    with datos.sesion(personas["entidad_a"]) as s:
        almacen = AlmacenDeRegistros(s.repo("ingesta"), UUID(int=6), "tope.csv")
        from app.modulos.ingesta.trabajador import AvanceDeImportacion

        almacen.guardar_parte(AvanceDeImportacion(UUID(int=6), 5, 500).con_parte(0), 0, filas)
    assert almacen.por_revisar == 5 and len(almacen.con_motivo) == 2 and almacen.omitidas_con_motivo == 3


# --- B1: LA FILA DE ORIGEN NO SE GUARDA ------------------------------------

# PENDIENTE-REVISION B1: no table and no copy of the original row until the coordinator approves it.
def test_no_existe_tabla_ni_copia_de_la_fila_original_hasta_que_se_decida_b1(personas) -> None:
    assert "fila_origen" not in esquema.TABLAS
    contenido = construir_csv([ENCABEZADOS, ["CC", "1099000001", "ANA FICTICIA", "3105500001", "", "Cali", "kit de alimentos", "150000"]])
    with datos.sesion(personas["entidad_a"]) as s:
        from app.modulos.ingesta import contrato

        importacion = contrato.importar_archivo(s, nombre_archivo="b1.csv", contenido=contenido, certeza_fuente=CERTEZA)
        registro = contrato.registros_de_importacion(s, importacion)[0]
    assert set(registro) <= {columna.nombre for columna in esquema.TABLAS["registro_ayuda"].columnas}
    # El nombre queda normalizado y cifrado; la celda tal como venía ("ANA FICTICIA") no se guarda en ninguna parte.
    assert "ANA FICTICIA" not in json.dumps(registro, default=str)
    assert json.loads(seudonimo.descifrar_campo(
        base64.b64decode(registro["contacto_cifrado"]), tabla="registro_ayuda", campo="contacto_cifrado", id_fila=registro["id"]
    ))["nombre"] == "Ana Ficticia"
