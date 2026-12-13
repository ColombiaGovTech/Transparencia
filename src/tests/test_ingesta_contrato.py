"""Pruebas del contrato real de la ingesta: vista previa, confirmación y descarte (issue [15] #15).

Todo corre contra el backend JSON, sin modelo real. Los datos son ficticios (documentos 10990xxxxx y
teléfonos 31055xxxxx no existen). Queda fuera, por decisión pendiente o por depender de otro issue:
CA-5 y CL-7 (conservar la fila de origen, B1), CA-12 (cola y trabajador), CA-14 completo y CA-18 (llave del
proveedor, #11), CA-17 (puntaje) y CA-20 (zona, #20).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from uuid import UUID

import pytest

from app.modulos.auditoria import contrato as auditoria
from app.modulos.ingesta import contrato as ingesta
from app.modulos.ingesta.limites import MAX_BYTES_ARCHIVO, MENSAJE_FORMATO, MENSAJE_SIN_FILAS, MENSAJE_TAMANO
from app.modulos.ingesta.modelo import ControlDeCosto, RespuestaDelModelo
from app.nucleo import datos, eventos, seudonimo, simulacion
from app.nucleo.claims import Claims
from app.nucleo.datos.protocolo import Conflicto, NoEncontrado, Prohibido, ValorInvalido

from .ayuda_ingesta import construir_csv, construir_xlsx

# --- CONSTANTS ------------------------------------------------------------

ENCABEZADOS = ["Cédula", "Nombre completo", "Celular", "Nombre del local", "Ciudad", "Dirección", "Tipo de ayuda", "Monto", "Fecha entrega", "Estado"]
POSICION_CIUDAD = 4
POSICION_TIPO = 6
POSICION_MONTO = 7
POSICION_FECHA = 8
CERTEZA = 0.8
PERSONAL = ("1099000001", "Persona Ficticia 1", "3105500001", "Local Ficticio 1")


# --- HELPERS --------------------------------------------------------------

# A fictitious data row; `cambios` replaces cells by their position in ENCABEZADOS.
def _fila(numero: int, **cambios: str) -> list[str]:
    fila = [
        f"10990{numero:05d}", f"Persona Ficticia {numero}", f"31055{numero:05d}", f"Local Ficticio {numero}",
        "Cali", f"Calle Ficticia {numero} # 1-01", "kit de alimentos", "150000", "2026-12-01", "Entregado",
    ]
    for clave, valor in cambios.items():
        fila[int(clave.removeprefix("c"))] = valor
    return fila


# A CSV with the standard headers and the given rows.
def _csv(filas: list[list[str]], encabezados: list[str] | None = None) -> bytes:
    return construir_csv([encabezados or ENCABEZADOS, *filas])


# Preview with the default decisions.
def _previa(claims: Claims, nombre: str, contenido: bytes, **decisiones: object) -> dict:
    with datos.sesion(claims) as s:
        return ingesta.previsualizar_importacion(s, nombre_archivo=nombre, contenido=contenido, **decisiones)  # type: ignore[arg-type]


# Confirms an import and returns its id.
def _importar(claims: Claims, nombre: str, contenido: bytes, certeza: float = CERTEZA, **decisiones: object) -> UUID:
    with datos.sesion(claims) as s:
        return ingesta.confirmar_importacion(
            s, nombre_archivo=nombre, contenido=contenido, certeza_fuente=certeza, **decisiones  # type: ignore[arg-type]
        )


# The records of an import, as the organization sees them.
def _registros(claims: Claims, importacion: UUID) -> list[dict]:
    with datos.sesion(claims) as s:
        return ingesta.registros_de_importacion(s, importacion)


# The summary of an import, as its organization reads it.
def _resumen(claims: Claims, importacion: UUID) -> dict | None:
    with datos.sesion(claims) as s:
        return ingesta.resumen_importacion(s, importacion)


# Every record of the organization, including annulled ones.
def _todos(claims: Claims) -> list[dict]:
    with datos.sesion(claims) as s:
        return s.repo("ingesta").listar("registro_ayuda", incluir_anuladas=True)


# Decrypts the contact of a record.
def _contacto(registro: dict) -> dict:
    import base64

    claro = seudonimo.descifrar_campo(
        base64.b64decode(registro["contacto_cifrado"]), tabla="registro_ayuda", campo="contacto_cifrado", id_fila=registro["id"]
    )
    return json.loads(claro)


# Audit facts of an action, read by the organization's admin.
def _hechos(personas: dict, accion: str) -> list[dict]:
    with datos.sesion(personas["admin_a"]) as s:
        return [h for h in auditoria.consultar(s) if h["accion"] == accion]


# Test double for the language model: records every request and answers what it is told.
@dataclass
class DobleDeModelo:
    respuesta: RespuestaDelModelo | None = None
    error: Exception | None = None
    estimado: float = 0.01
    proveedor: str = "Proveedor de prueba"
    pais: str = "País de prueba"
    solicitudes: list[str] = field(default_factory=list)

    # Fixed estimate, so the budget is exact.
    def costo_estimado(self, solicitud: str) -> float:
        return self.estimado

    # Records the request and answers, or fails as a provider would.
    def proponer_mapeo(self, solicitud: str) -> RespuestaDelModelo:
        self.solicitudes.append(solicitud)
        if self.error is not None:
            raise self.error
        assert self.respuesta is not None
        return self.respuesta


# --- CA-1, CA-2, CA-11: reading, mapping and the person's edits ------------

# CA-1: a CSV and an XLSX with the same data and different headers give the same records.
def test_csv_y_xlsx_con_encabezados_distintos_dan_los_mismos_registros(personas):
    filas = [_fila(1), _fila(2, c8="25/03/2026", c2="+57 310-550-0002"), _fila(3, c4="PEREIRA")]
    csv = _csv(filas)
    otros = ["NIT / CC", "Representante", "Tel.", "Establecimiento", "Municipio", "Dir.", "Tipo de apoyo", "Valor", "Fecha de entrega", "Estado"]
    xlsx = construir_xlsx({"Ayudas": [otros, *filas]})
    entidad = personas["entidad_a"]
    previa_csv = _previa(entidad, "a.csv", csv)
    previa_xlsx = _previa(entidad, "b.xlsx", xlsx)
    assert previa_csv["estado"] == previa_xlsx["estado"] == "listo"
    assert [m["campo"] for m in previa_csv["mapeo"]] == [m["campo"] for m in previa_xlsx["mapeo"]]
    a, b = _importar(entidad, "a.csv", csv), _importar(entidad, "b.xlsx", xlsx)

    def esencia(registro: dict) -> tuple:
        return (registro["seudonimo_documento"], registro["ciudad"], registro["tipo_apoyo"], registro["fecha"], registro["monto_cop"])

    assert sorted(map(esencia, _registros(entidad, a))) == sorted(map(esencia, _registros(entidad, b)))
    assert len(_registros(entidad, a)) == 3


# CA-2: the person's mapping replaces the proposed one; a column without certainty arrives unmapped.
def test_el_mapeo_editado_reemplaza_al_propuesto_y_lo_dudoso_llega_sin_mapear(personas):
    encabezados = ["Cédula", "Ciudad", "Rubro entregado", "Valor"]
    filas = [["1099000001", "Cali", "kit de alimentos", "150000"], ["1099000002", "Cali", "bono de arriendo", "300000"]]
    contenido = construir_csv([encabezados, *filas])
    entidad = personas["entidad_a"]
    previa = _previa(entidad, "dudoso.csv", contenido)
    assert previa["sin_mapear"] == ["Rubro entregado"], "la columna sin certeza no se adivina"
    assert previa["obligatorios_sin_columna"] == ["tipo_apoyo"]
    assert previa["filas_listas"] == 0
    # Con la propuesta sola no hay nada que guardar; con el mapeo editado, sí, y sin monto porque la persona lo dejó sin usar.
    with pytest.raises(ValorInvalido, match="Ninguna fila está lista"):
        _importar(entidad, "dudoso.csv", contenido)
    importacion = _importar(entidad, "dudoso.csv", contenido, mapeo={"2": "tipo_apoyo", "3": None})
    registros = _registros(entidad, importacion)
    assert sorted(r["tipo_apoyo"] for r in registros) == ["bono de arriendo", "kit de alimentos"]
    assert {r["monto_cop"] for r in registros} == {None}


# CA-11: without an AI key the whole path works with rules only, and no provider notice appears.
def test_sin_llave_de_ia_el_recorrido_completo_funciona_con_reglas(personas):
    contenido = _csv([_fila(1)])
    previa = _previa(personas["entidad_a"], "reglas.csv", contenido)
    assert previa["origen_del_mapeo"] == "solo_reglas" and previa["aviso_de_proveedor"] is None
    assert len(_registros(personas["entidad_a"], _importar(personas["entidad_a"], "reglas.csv", contenido))) == 1


# CL-8: two columns on the same field must be resolved before saving.
def test_dos_columnas_en_el_mismo_campo_exigen_resolverse_antes_de_guardar(personas):
    encabezados = ["Cédula", "Ciudad", "Municipio", "Tipo de ayuda"]
    contenido = construir_csv([encabezados, ["1099000001", "Cali", "Cali", "kit de alimentos"]])
    entidad = personas["entidad_a"]
    previa = _previa(entidad, "doble.csv", contenido)
    assert previa["estado"] == "requiere_resolver_mapeo" and previa["conflictos"] == {"ciudad": [1, 2]}
    with pytest.raises(ValorInvalido, match="mismo campo"):
        _importar(entidad, "doble.csv", contenido)
    assert [r for r in _todos(entidad) if r["archivo_origen"] == "doble.csv"] == []
    resuelta = _importar(entidad, "doble.csv", contenido, mapeo={"2": None})
    assert len(_registros(entidad, resuelta)) == 1


# CL-7 and B1: a column with no TRAZA field stays unused; its content is NOT kept anywhere yet.
def test_la_columna_sin_campo_queda_sin_usar_y_su_contenido_no_se_copia(personas):
    contenido = _csv([_fila(1)], ENCABEZADOS[:-1] + ["Observaciones"])
    contenido = contenido.replace(b"Entregado", b"Nota interna ficticia")
    entidad = personas["entidad_a"]
    previa = _previa(entidad, "obs.csv", contenido)
    assert previa["sin_mapear"] == ["Observaciones"]
    importacion = _importar(entidad, "obs.csv", contenido)
    assert "Nota interna ficticia" not in json.dumps(_registros(entidad, importacion))  # PENDIENTE-REVISION B1


# --- CA-3, CA-4, CA-6, CL-6, CL-9: validation and what is not saved --------

# CA-3: rows without city or support type are counted apart, carry their reason and are not saved.
def test_las_filas_sin_ciudad_o_sin_tipo_quedan_por_revisar_con_su_motivo(personas):
    filas = [_fila(1), _fila(2, c4=""), _fila(3, c6=""), _fila(4, c4="Bogotá")]
    entidad = personas["entidad_a"]
    previa = _previa(entidad, "revisar.csv", _csv(filas))
    assert (previa["filas_listas"], previa["filas_por_revisar"], previa["filas_excluidas"]) == (1, 3, 0)
    motivos = {fila["fila"]: fila["motivos"] for fila in previa["filas_con_problemas"]}
    assert motivos[2] == ["Falta la ciudad."] and motivos[3] == ["Falta el tipo de apoyo."]
    assert "no se pudo clasificar" in motivos[4][0]
    importacion = _importar(entidad, "revisar.csv", _csv(filas))
    assert len(_registros(entidad, importacion)) == 1
    resumen = _resumen(entidad, importacion)
    assert (resumen["filas_listas"], resumen["filas_por_revisar"], resumen["guardadas"]) == (1, 3, 1)


# CA-4: a preview, and every import that is still undecided, save nothing.
def test_ninguna_vista_previa_ni_decision_pendiente_guarda_registros(personas):
    entidad = personas["entidad_a"]
    antes = len(_todos(entidad))
    _previa(entidad, "previa.csv", _csv([_fila(1)]))
    sin_encabezado = construir_csv([_fila(1), _fila(2)])
    dos_hojas = construir_xlsx({"Uno": [ENCABEZADOS, _fila(1)], "Dos": [ENCABEZADOS, _fila(2)]})
    en_conflicto = construir_csv([["Cédula", "Ciudad", "Municipio", "Tipo de ayuda"], ["1099000001", "Cali", "Cali", "alimentos"]])
    for nombre, contenido in (("sin.csv", sin_encabezado), ("hojas.xlsx", dos_hojas), ("conflicto.csv", en_conflicto)):
        with pytest.raises(ValorInvalido):
            _importar(entidad, nombre, contenido)
    assert len(_todos(entidad)) == antes
    assert _hechos(personas, "importacion.guardar") == []


# CL-4: several sheets ask the person to choose one; each import takes a single sheet.
def test_un_libro_con_varias_hojas_pide_elegir_y_cada_importacion_toma_una(personas):
    libro = construir_xlsx({"Uno": [ENCABEZADOS, _fila(1)], "Dos": [ENCABEZADOS, _fila(2), _fila(3)]})
    entidad = personas["entidad_a"]
    previa = _previa(entidad, "libro.xlsx", libro)
    assert previa["estado"] == "requiere_hoja" and previa["hojas"] == ["Uno", "Dos"] and previa["filas_listas"] is None
    with pytest.raises(ValorInvalido, match="Uno, Dos"):
        _importar(entidad, "libro.xlsx", libro)
    uno, dos = _importar(entidad, "libro.xlsx", libro, hoja="Uno"), _importar(entidad, "libro.xlsx", libro, hoja="Dos")
    assert uno != dos and (len(_registros(entidad, uno)), len(_registros(entidad, dos))) == (1, 2)


# CA-6: a row without phone or address saves them empty, and nothing is filled in by guess.
def test_sin_telefono_ni_direccion_los_campos_quedan_vacios(personas):
    entidad = personas["entidad_a"]
    contenido = _csv([_fila(1, c2="", c5="")])
    registro = _registros(entidad, _importar(entidad, "vacios.csv", contenido))[0]
    assert registro["direccion"] is None and "telefono" not in _contacto(registro)


# CL-5: a formula without a cached value leaves the cell empty and the row for review.
def test_una_formula_sin_valor_guardado_deja_la_fila_por_revisar(personas):
    filas: list[list[object]] = [ENCABEZADOS, _fila(1), [*_fila(2)[:7], ("f", None), *_fila(2)[8:]]]  # type: ignore[list-item]
    libro = construir_xlsx({"Ayudas": filas})
    previa = _previa(personas["entidad_a"], "formula.xlsx", libro)
    assert (previa["filas_listas"], previa["filas_por_revisar"]) == (1, 1)
    assert any("fórmula" in motivo for fila in previa["filas_con_problemas"] for motivo in fila["motivos"])


# CL-6: an impossible date, or text that is not a date, goes to review; 03/04/2026 is April 3rd.
def test_las_fechas_imposibles_van_a_revisar_y_la_barra_es_dia_mes_anio(personas):
    # Tres de cada cuatro celdas con forma de fecha bastan para que la columna siga mapeada (PROPORCION_MINIMA_DE_FORMA).
    filas = [_fila(1, c8="03/04/2026"), _fila(2, c8="2026-01-15"), _fila(3, c8="31/02/2026"), _fila(4, c8="ayer")]
    entidad = personas["entidad_a"]
    previa = _previa(entidad, "fechas.csv", _csv(filas))
    assert (previa["filas_listas"], previa["filas_por_revisar"]) == (2, 2)
    registros = _registros(entidad, _importar(entidad, "fechas.csv", _csv(filas)))
    assert sorted(r["fecha"] for r in registros) == ["2026-01-15", "2026-04-03"]


# CL-9: identical rows in the same file are flagged and only the first is kept.
def test_las_filas_identicas_quedan_excluidas_como_posibles_duplicados(personas):
    entidad = personas["entidad_a"]
    contenido = _csv([_fila(1), _fila(2), _fila(1)])
    previa = _previa(entidad, "dup.csv", contenido)
    assert (previa["filas_listas"], previa["filas_excluidas"]) == (2, 1)
    assert previa["filas_con_problemas"] == [{"fila": 3, "estado": "excluida", "motivos": ["Duplicada de la fila 1."]}]
    assert len(_registros(entidad, _importar(entidad, "dup.csv", contenido))) == 2


# --- CA-7, CA-8, CA-9, CL-3: protected data, normalization, source and certainty -----

# CA-7: the document is saved only as a pseudonym, and no table or log holds it in clear.
def test_el_documento_y_el_telefono_no_aparecen_en_claro_en_ningun_lado(personas):
    entidad = personas["entidad_a"]
    importacion = _importar(entidad, "doc.csv", _csv([_fila(1)]))
    todos = [r for r in _todos(entidad) if r["archivo_origen"] == "doc.csv"]
    with datos.sesion(personas["admin_a"]) as s:
        rastro = json.dumps(auditoria.consultar(s), default=str)
    volcado = json.dumps(todos, default=str) + rastro + json.dumps(_resumen(entidad, importacion), default=str)
    for dato in PERSONAL:
        assert dato not in volcado, dato
    sello, _ = seudonimo.seudonimo_documento("CC", PERSONAL[0])
    import base64

    assert todos[0]["seudonimo_documento"] == base64.b64encode(sello).decode()
    assert _contacto(todos[0]) == {"nombre": "Persona Ficticia 1", "negocio": "Local Ficticio 1", "telefono": "3105500001"}


# CA-8: mixed dates, phones and cities end up in a single format.
def test_fechas_telefonos_y_ciudades_mezclados_quedan_en_un_solo_formato(personas):
    filas = [
        _fila(1, c8="2026-03-25", c2="310 550 0001", c4="CALI"),
        _fila(2, c8="25/03/2026", c2="+57 310-550-0002", c4="calí"),
        _fila(3, c8="25-03-2026", c2="(310) 550.0003", c4=" Cali "),
    ]
    entidad = personas["entidad_a"]
    registros = _registros(entidad, _importar(entidad, "formatos.csv", _csv(filas)))
    assert {r["fecha"] for r in registros} == {"2026-03-25"} and {r["ciudad"] for r in registros} == {"Cali"}
    assert sorted(_contacto(r)["telefono"] for r in registros) == ["3105500001", "3105500002", "3105500003"]


# CL-3: a comma or semicolon CSV, UTF-8 or Latin-1, keeps accents and eñes intact.
@pytest.mark.parametrize("separador,codificacion", [(",", "utf-8"), (";", "utf-8"), (";", "latin-1")])
def test_los_csv_con_tildes_y_enies_se_leen_intactos(personas, separador, codificacion):
    fila = _fila(1, c1="Peña Muñoz Ñandú (ficticia)", c3="Panadería Ñoño")
    contenido = construir_csv([ENCABEZADOS, fila], separador=separador, codificacion=codificacion)
    entidad = personas["entidad_a"]
    contacto = _contacto(_registros(entidad, _importar(entidad, "tildes.csv", contenido))[0])
    assert contacto["nombre"] == "Peña Muñoz Ñandú (ficticia)" and contacto["negocio"] == "Panadería Ñoño"


# CA-9: the record keeps its source, date and a certainty capped at 0.90; the delivery state is canonical.
def test_el_registro_conserva_fuente_fecha_y_certeza_topada_y_el_estado_es_canonico(personas):
    filas = [_fila(1, c9="Sí"), _fila(2, c9="NO"), _fila(3, c9="Pendiente"), _fila(4, c9="")]
    entidad = personas["entidad_a"]
    registros = _registros(entidad, _importar(entidad, "fuente.csv", _csv(filas), certeza=0.95))
    assert {r["archivo_origen"] for r in registros} == {"fuente.csv"} and {r["certeza"] for r in registros} == {0.9}
    assert sorted(str(r["estado_entrega"]) for r in registros) == ["None", "entregado", "no entregado", "pendiente"]
    otras = _registros(entidad, _importar(entidad, "otra.csv", _csv([_fila(9)]), certeza=0.5))
    assert otras[0]["certeza"] == 0.5 and ingesta.CERTEZA_MAXIMA_DE_FUENTE == 0.9


# CL-12 and CL-14: a missing or out-of-range certainty stops the import and saves nothing.
@pytest.mark.parametrize("certeza", [None, -0.01, 1.01, float("nan"), "0.5", True])
def test_la_certeza_ausente_o_fuera_de_rango_rechaza_la_importacion(personas, certeza):
    entidad = personas["entidad_a"]
    with pytest.raises(ValorInvalido, match="certeza"):
        _importar(entidad, "certeza.csv", _csv([_fila(1)]), certeza=certeza)  # type: ignore[arg-type]
    assert [r for r in _todos(entidad) if r["archivo_origen"] == "certeza.csv"] == []


# --- CA-13: one pass per row ------------------------------------------------

# CA-13: repeating an import changes nothing, and the summary says so.
def test_repetir_la_importacion_no_duplica_ni_cambia_el_id(personas):
    entidad = personas["entidad_a"]
    contenido = _csv([_fila(n) for n in range(1, 4)])
    primera, segunda = _importar(entidad, "repetir.csv", contenido), _importar(entidad, "repetir.csv", contenido)
    assert primera == segunda and len(_registros(entidad, primera)) == 3
    with datos.sesion(entidad) as s:
        resumen = ingesta.resumen_importacion(s, primera)
    assert (resumen["guardadas"], resumen["ya_existian"]) == (0, 3)


# CA-13: a run that dies between two parts leaves nothing half-saved, and the retry saves each row once.
def test_una_importacion_interrumpida_en_una_parte_se_repite_sin_duplicar(personas, monkeypatch):
    from app.modulos.ingesta import guardado

    contenido = _csv([_fila(n) for n in range(1, 1101)])  # tres partes de 500, 500 y 100 filas
    entidad = personas["entidad_a"]
    original = guardado.AlmacenDeRegistros.guardar_parte
    llamadas: list[int] = []

    def muere_en_la_parte_uno(self, avance, parte, filas_validadas):
        llamadas.append(parte)
        if parte == 1:
            raise RuntimeError("el proceso murió")
        original(self, avance, parte, filas_validadas)

    monkeypatch.setattr(guardado.AlmacenDeRegistros, "guardar_parte", muere_en_la_parte_uno)
    with pytest.raises(RuntimeError), datos.sesion(entidad) as s:
        ingesta.confirmar_importacion(s, nombre_archivo="parte.csv", contenido=contenido, certeza_fuente=CERTEZA)
    assert llamadas == [0, 1] and [r for r in _todos(entidad) if r["archivo_origen"] == "parte.csv"] == []
    monkeypatch.setattr(guardado.AlmacenDeRegistros, "guardar_parte", original)
    importacion = _importar(entidad, "parte.csv", contenido)
    registros = _registros(entidad, importacion)
    assert len(registros) == 1100 and len({r["id"] for r in registros}) == 1100


# CA-13: when an earlier run did commit its first parts, the retry skips them and saves the rest once.
def test_retomar_tras_guardar_las_primeras_partes_no_repite_las_filas(personas):
    from app.modulos.ingesta import guardado
    from app.modulos.ingesta.analisis import preparar_importacion
    from app.modulos.ingesta.trabajador import procesar_importacion

    class SeMuere(guardado.AlmacenDeRegistros):
        def guardar_parte(self, avance, parte, filas):
            if parte == 1:
                raise RuntimeError("el proceso murió")
            super().guardar_parte(avance, parte, filas)

    contenido = _csv([_fila(n) for n in range(1, 26)])
    entidad = personas["entidad_a"]
    preparacion = preparar_importacion("retomar.csv", contenido, certeza_fuente=CERTEZA)
    importacion_id = guardado.id_de_importacion(entidad.organizacion_id, "retomar.csv", hashlib.sha256(contenido).hexdigest(), None)
    with datos.sesion(entidad) as s:
        almacen = SeMuere(s.repo("ingesta"), importacion_id, "retomar.csv")
        with pytest.raises(RuntimeError):
            procesar_importacion(importacion_id, preparacion.registros, preparacion.resultado.propuesta, CERTEZA, almacen, filas_por_parte=10)
    assert len([r for r in _todos(entidad) if r["archivo_origen"] == "retomar.csv"]) == 10
    assert _importar(entidad, "retomar.csv", contenido) == importacion_id
    registros = [r for r in _todos(entidad) if r["archivo_origen"] == "retomar.csv"]
    assert len(registros) == 25 and len({r["id"] for r in registros}) == 25
    with datos.sesion(entidad) as s:
        resumen = ingesta.resumen_importacion(s, importacion_id)
    assert (resumen["guardadas"], resumen["ya_existian"]) == (15, 10)


# CA-12: up to 1.000 rows go inside the request; more are processed by parts and say which mode they need.
def test_un_archivo_grande_se_procesa_por_partes_y_dice_su_modo(personas):
    entidad = personas["entidad_a"]
    pequeno, grande = _csv([_fila(n) for n in range(1, 4)]), _csv([_fila(n) for n in range(1, 1202)])
    assert _previa(entidad, "pequeno.csv", pequeno)["modo"] == "en_peticion"
    importacion = _importar(entidad, "grande.csv", grande)
    with datos.sesion(entidad) as s:
        resumen = ingesta.resumen_importacion(s, importacion)
    assert resumen["modo"] == "trabajador" and resumen["avance"]["estado"] == "terminada"
    assert resumen["avance"]["partes_completas"] == [0, 1, 2] and resumen["guardadas"] == 1201


# --- CA-15, CA-16, CL-11: audit, isolation and permission --------------------

# CA-15: uploading, confirming and discarding are audited, with the counts and without personal data.
def test_subir_confirmar_y_descartar_quedan_en_la_auditoria_con_conteos(personas):
    entidad = personas["entidad_a"]
    contenido = _csv([_fila(1), _fila(2, c4=""), _fila(1)])
    previa = _previa(entidad, "audit.csv", contenido)
    _previa(entidad, "audit.csv", contenido)  # la misma subida vista otra vez no es otra subida
    importacion = _importar(entidad, "audit.csv", contenido)
    with datos.sesion(entidad) as s:
        ingesta.descartar_importacion(s, importacion, "Archivo de prueba")
    subir, guardar, descartar = (_hechos(personas, a) for a in ("importacion.subir", "importacion.guardar", "importacion.descartar"))
    assert (len(subir), len(guardar), len(descartar)) == (1, 1, 1)
    assert subir[0]["detalle"]["listas"] == 1 and subir[0]["entidad_id"] == previa["importacion_id"]
    assert {k: guardar[0]["detalle"][k] for k in ("leidas", "listas", "por_revisar", "excluidas", "guardadas")} == {
        "leidas": 3, "listas": 1, "por_revisar": 1, "excluidas": 1, "guardadas": 1}
    assert descartar[0]["detalle"]["anuladas"] == 1
    assert all(h["usuario_id"] == str(entidad.usuario_id) and h["ocurrido_en"] for h in (*subir, *guardar, *descartar))
    assert not any(dato in json.dumps([*subir, *guardar, *descartar], default=str) for dato in PERSONAL)


# CA-16: an entity never sees the imports of another.
def test_una_entidad_no_ve_las_importaciones_de_otra(personas):
    contenido = _csv([_fila(1)])
    a, b = personas["entidad_a"], personas["entidad_b"]
    importacion = _importar(a, "aislada.csv", contenido)
    with datos.sesion(b) as s:
        assert ingesta.resumen_importacion(s, importacion) is None and ingesta.registros_de_importacion(s, importacion) == []
        with pytest.raises(NoEncontrado):
            ingesta.descartar_importacion(s, importacion, "intento ajeno")
    propia = _importar(b, "aislada.csv", contenido)
    assert propia != importacion and len(_registros(b, propia)) == 1
    assert {r["organizacion_id"] for r in _todos(b)} == {str(b.organizacion_id)}


# CL-11: whoever cannot import is rejected at every step, and nothing is recorded.
@pytest.mark.parametrize("quien", ["entregador_a", "comerciante_a"])
def test_quien_no_opera_una_entidad_no_sube_confirma_ni_descarta(personas, quien):
    claims = personas[quien]
    for accion in (
        lambda s: ingesta.previsualizar_archivo(s, nombre_archivo="x.csv", contenido=_csv([_fila(1)])),
        lambda s: ingesta.importar_archivo(s, nombre_archivo="x.csv", contenido=_csv([_fila(1)]), certeza_fuente=CERTEZA),
        lambda s: ingesta.descartar_importacion(s, UUID(int=1), "motivo"),
    ):
        with datos.sesion(claims) as s, pytest.raises(Prohibido):
            accion(s)
    assert simulacion.importaciones == {}


# CL-11: the read-only role of an entity cannot import either.
def test_el_rol_consulta_solo_lee(personas):
    consulta = Claims(personas["entidad_a"].usuario_id, personas["entidad_a"].organizacion_id, "consulta")
    with datos.sesion(consulta) as s, pytest.raises(Prohibido):
        ingesta.importar_archivo(s, nombre_archivo="x.csv", contenido=_csv([_fila(1)]), certeza_fuente=CERTEZA)


# --- CA-19, CL-1, CL-2: the file itself --------------------------------------

# CA-19: a file of exactly 10 MiB is accepted; one more byte is rejected with its text and creates nothing.
def test_diez_mib_exactos_se_aceptan_y_un_byte_mas_se_rechaza(personas):
    base = _csv([_fila(1)])
    faltan = MAX_BYTES_ARCHIVO - len(base)
    # El relleno son líneas de solo espacios, que el lector salta: el archivo pesa justo 10 MiB sin cambiar su contenido.
    exacto = base + b"\n" + (b" " * 999 + b"\n") * ((faltan - 1) // 1000) + b" " * ((faltan - 1) % 1000)
    entidad = personas["entidad_a"]
    assert len(exacto) == MAX_BYTES_ARCHIVO and _previa(entidad, "exacto.csv", exacto)["estado"] == "listo"
    simulacion.limpiar()
    with datos.sesion(entidad) as s, pytest.raises(ValorInvalido) as error:
        ingesta.previsualizar_archivo(s, nombre_archivo="pasado.csv", contenido=exacto + b" ")
    assert str(error.value) == MENSAJE_TAMANO == "El archivo supera el tamaño máximo de 10 MiB."
    assert simulacion.importaciones == {}
    assert [h for h in _hechos(personas, "importacion.subir") if h["detalle"]["archivo"] == "pasado.csv"] == []


# CL-1: anything that is not .csv or .xlsx is rejected with its text, and nothing is processed.
@pytest.mark.parametrize("nombre", ["datos.xls", "informe.pdf", "carta.docx", "macros.xlsm", "sin_extension"])
def test_los_formatos_no_admitidos_se_rechazan(personas, nombre):
    with datos.sesion(personas["entidad_a"]) as s, pytest.raises(ValorInvalido) as error:
        ingesta.previsualizar_archivo(s, nombre_archivo=nombre, contenido=_csv([_fila(1)]))
    assert str(error.value) == MENSAJE_FORMATO == "Solo se admiten archivos .csv y .xlsx."
    assert simulacion.importaciones == {}


# CL-2: an empty file, or one with only headers, says so and creates no import.
@pytest.mark.parametrize("contenido", [b"", construir_csv([ENCABEZADOS]), b"\n\n"])
def test_un_archivo_vacio_o_solo_con_encabezados_no_crea_importacion(personas, contenido):
    with datos.sesion(personas["entidad_a"]) as s:
        with pytest.raises(ValorInvalido) as error:
            ingesta.previsualizar_archivo(s, nombre_archivo="vacio.csv", contenido=contenido)
        assert str(error.value) == MENSAJE_SIN_FILAS
    assert simulacion.importaciones == {}


# The first row is data and the person has not said so: the system asks instead of guessing.
def test_una_primera_fila_de_datos_pide_confirmar_el_encabezado(personas):
    contenido = construir_csv([["1099000001", "3105500001", "2026-12-01", "150000"], ["1099000002", "3105500002", "2026-12-02", "300000"]])
    entidad = personas["entidad_a"]
    antes = len(_todos(entidad))
    previa = _previa(entidad, "sin_encabezado.csv", contenido)
    assert previa["estado"] == "requiere_confirmacion_de_encabezado" and previa["estado_de_la_importacion"] is None
    assert previa["encabezados"][:2] == ["columna_1", "columna_2"]
    assert simulacion.importaciones == {} and len(_todos(entidad)) == antes


# A title above the headers is skipped, and the preview says how many rows were skipped.
def test_un_titulo_sobre_los_encabezados_se_omite_y_se_informa(personas):
    entidad = personas["entidad_a"]
    contenido = b"Reporte ficticio de ayudas\n" + _csv([_fila(1), _fila(2)])
    previa = _previa(entidad, "titulo.csv", contenido)
    assert previa["filas_de_titulo"] == 1 and previa["encabezados"][0] == "Cédula" and previa["filas_listas"] == 2
    assert len(_registros(entidad, _importar(entidad, "titulo.csv", contenido))) == 2
    with_explicit = _previa(entidad, "titulo.csv", contenido, primera_fila_es_encabezado=False)
    assert with_explicit["filas_de_titulo"] == 0


# A single-column file is read, but no row is ready, so it cannot be imported.
def test_un_archivo_de_una_sola_columna_no_se_puede_importar(personas):
    entidad = personas["entidad_a"]
    contenido = b"solo\nuna\n"
    assert _previa(entidad, "una.csv", contenido)["filas_listas"] == 0
    with pytest.raises(ValorInvalido, match="Ninguna fila está lista"):
        _importar(entidad, "una.csv", contenido)


# A bad mapping edit (unknown column or field, wrong type) is rejected as an invalid value.
@pytest.mark.parametrize("mapeo", [{"99": "ciudad"}, {"0": "no_existe"}, {"x": "ciudad"}, {"0": 5}, ["ciudad"]])
def test_un_mapeo_editado_invalido_se_rechaza(personas, mapeo):
    with datos.sesion(personas["entidad_a"]) as s, pytest.raises(ValorInvalido):
        ingesta.previsualizar_importacion(s, nombre_archivo="m.csv", contenido=_csv([_fila(1)]), mapeo=mapeo)


# --- CL-13: the same file twice ----------------------------------------------

# CL-13: after an import, previewing the same file and sheet warns with its text and date.
def test_un_archivo_ya_importado_avisa_en_la_vista_previa(personas):
    entidad, contenido = personas["entidad_a"], _csv([_fila(1)])
    assert _previa(entidad, "dos.csv", contenido)["aviso_archivo_repetido"] is None
    _importar(entidad, "dos.csv", contenido)
    aviso = _previa(entidad, "renombrado.csv", contenido)["aviso_archivo_repetido"]
    assert aviso.startswith("Este archivo ya fue importado el ") and aviso.endswith(". ¿Desea importarlo de nuevo?")
    assert _previa(personas["entidad_b"], "dos.csv", contenido)["aviso_archivo_repetido"] is None


# --- The evento and the same transaction ---------------------------------------

# The event goes out with the import id and organization, in the same operation.
def test_confirmar_publica_importacion_guardada_una_vez(personas):
    recibidos: list = []
    eventos.suscribir(eventos.ImportacionGuardada, lambda evento, sesion: recibidos.append(evento))
    entidad = personas["entidad_a"]
    importacion = _importar(entidad, "evento.csv", _csv([_fila(1)]))
    assert [(e.importacion_id, e.organizacion_id) for e in recibidos] == [(importacion, entidad.organizacion_id)]


# If a handler of the event fails, the whole import is rolled back: it was one operation.
def test_si_falla_un_manejador_del_evento_no_queda_nada_guardado(personas):
    def roto(evento, sesion):
        raise RuntimeError("el recálculo falló")

    eventos.suscribir(eventos.ImportacionGuardada, roto)
    entidad = personas["entidad_a"]
    with pytest.raises(RuntimeError), datos.sesion(entidad) as s:
        ingesta.importar_archivo(s, nombre_archivo="atomica.csv", contenido=_csv([_fila(1)]), certeza_fuente=CERTEZA)
    assert [r for r in _todos(entidad) if r["archivo_origen"] == "atomica.csv"] == []
    assert not any(r["archivo"] == "atomica.csv" and r["estado"] == "confirmada" for r in simulacion.importaciones.values())
    assert _hechos(personas, "importacion.guardar") == []


# --- Descartar ------------------------------------------------------------------

# Discarding a saved import annuls its records with the reason; nothing is deleted.
def test_descartar_anula_los_registros_con_su_motivo_y_no_borra_nada(personas):
    entidad, contenido = personas["entidad_a"], _csv([_fila(1), _fila(2)])
    importacion = _importar(entidad, "descartar.csv", contenido)
    with datos.sesion(entidad) as s:
        resumen = ingesta.descartar_importacion(s, importacion, " Archivo equivocado ")
        repetido = ingesta.descartar_importacion(s, importacion, "otra vez")
        assert ingesta.registros_de_importacion(s, importacion) == []
    assert resumen["estado"] == "descartada" and resumen["anuladas"] == 2 and repetido["motivo_del_descarte"] == "Archivo equivocado"
    anulados = [r for r in _todos(entidad) if r["archivo_origen"] == "descartar.csv"]
    assert len(anulados) == 2 and all(r["anulado_motivo"] == "Importación descartada: Archivo equivocado" for r in anulados)
    assert len(_hechos(personas, "importacion.descartar")) == 1
    # The discarded import stays as it was and the same file can be imported again as a new one.
    nueva = _importar(entidad, "descartar.csv", contenido)
    assert nueva != importacion and len(_registros(entidad, nueva)) == 2 and _registros(entidad, importacion) == []
    assert _resumen(entidad, importacion)["estado"] == "descartada" and _resumen(entidad, nueva)["estado"] == "confirmada"
    assert len([r for r in _todos(entidad) if r["archivo_origen"] == "descartar.csv"]) == 4


# Discarding needs a reason and a known import; one only uploaded has nothing to annul.
def test_descartar_exige_motivo_y_una_importacion_conocida(personas):
    entidad = personas["entidad_a"]
    previa = _previa(entidad, "subida.csv", _csv([_fila(1)]))
    with datos.sesion(entidad) as s:
        with pytest.raises(ValorInvalido, match="motivo"):
            ingesta.descartar_importacion(s, UUID(previa["importacion_id"]), "  ")
        with pytest.raises(NoEncontrado):
            ingesta.descartar_importacion(s, UUID(int=5), "no existe")
        assert ingesta.descartar_importacion(s, UUID(previa["importacion_id"]), "La subí por error")["anuladas"] == 0
    # A discarded upload does not lock the file: the next upload is a new import.
    de_nuevo = _previa(entidad, "subida.csv", _csv([_fila(1)]))
    assert de_nuevo["estado_de_la_importacion"] == "subida" and de_nuevo["importacion_id"] != previa["importacion_id"]
    assert _resumen(entidad, UUID(previa["importacion_id"]))["estado"] == "descartada"
    assert len(_registros(entidad, _importar(entidad, "subida.csv", _csv([_fila(1)])))) == 1


# A record already linked to a beneficiary blocks the discard, and nothing is annulled.
def test_no_se_descarta_una_importacion_con_registros_vinculados(personas, ids):
    entidad = personas["entidad_a"]
    importacion = _importar(entidad, "vinculada.csv", _csv([_fila(1), _fila(2)]))
    with datos.sesion(entidad) as s:
        primero = ingesta.registros_de_importacion(s, importacion)[0]
        ingesta.vincular_registro(s, primero["id"], ids.b("z3-11"))
        with pytest.raises(Conflicto, match="vinculados"):
            ingesta.descartar_importacion(s, importacion, "intento")
        assert len(ingesta.registros_de_importacion(s, importacion)) == 2


# --- AI assistance (with a test double; the real call arrives with #11) ----------

ENCABEZADOS_CON_RUBRO = ["Cédula", "Nombre completo", "Celular", "Ciudad", "Rubro", "Fecha entrega"]


# A file where one header is unknown to the rules, so only the model can suggest its field.
def _archivo_con_rubro() -> bytes:
    return construir_csv([ENCABEZADOS_CON_RUBRO, ["1099000001", "Persona Ficticia 1", "3105500001", "Cali", "kit de alimentos", "2026-12-01"]])


# CA-10 and CA-18: the model gets headers, catalogs and shapes only; the screen names the provider before uploading.
def test_el_modelo_recibe_solo_encabezados_catalogos_y_formas_y_se_avisa_el_proveedor(personas, monkeypatch):
    doble = DobleDeModelo(respuesta=RespuestaDelModelo({4: "tipo_apoyo"}, 0.01))
    monkeypatch.setattr(ingesta, "_asistencia_de_ia", lambda: (doble, ControlDeCosto(limite_usd=1.0)))
    entidad = personas["entidad_a"]
    previa = _previa(entidad, "ia.csv", _archivo_con_rubro())
    antes = len(_todos(entidad))
    assert previa["origen_del_mapeo"] == "asistido" and previa["sin_mapear"] == []
    assert previa["aviso_de_proveedor"] and "Proveedor de prueba" in previa["aviso_de_proveedor"] and "País de prueba" in previa["aviso_de_proveedor"]
    assert len(doble.solicitudes) == 1
    for dato in (*PERSONAL, "Persona Ficticia", "3105500001", "1099000001"):
        assert dato not in doble.solicitudes[0], dato
    assert "Rubro" in doble.solicitudes[0] and "9999999999" in doble.solicitudes[0]
    # Lo que propone el modelo lo confirma una persona: sin su confirmación no hay ningún registro nuevo.
    assert len(_todos(entidad)) == antes


# CL-10: if the provider fails, the import goes on with rules, says the proposal is partial and keeps the file.
def test_si_el_proveedor_falla_sigue_con_reglas_y_avisa_que_es_parcial(personas, monkeypatch):
    doble = DobleDeModelo(error=TimeoutError("sin respuesta"))
    monkeypatch.setattr(ingesta, "_asistencia_de_ia", lambda: (doble, ControlDeCosto(limite_usd=1.0)))
    previa = _previa(personas["entidad_a"], "parcial.csv", _archivo_con_rubro())
    assert previa["origen_del_mapeo"] == "parcial" and "no respondió" in previa["aviso"]
    assert previa["sin_mapear"] == ["Rubro"] and previa["estado"] == "listo"


# CA-14 (partial): at the cost limit the import pauses before calling the model, with its reason, and saves nothing.
def test_al_llegar_al_limite_de_costo_se_pausa_y_no_se_guarda_nada(personas, monkeypatch):
    doble = DobleDeModelo(respuesta=RespuestaDelModelo({4: "tipo_apoyo"}, 0.01), estimado=0.5)
    monkeypatch.setattr(ingesta, "_asistencia_de_ia", lambda: (doble, ControlDeCosto(limite_usd=0.1)))
    entidad = personas["entidad_a"]
    antes = len(_todos(entidad))
    previa = _previa(entidad, "costo.csv", _archivo_con_rubro())
    assert previa["estado"] == "pausada_por_costo" and "límite de costo" in previa["aviso"] and doble.solicitudes == []
    with pytest.raises(ValorInvalido, match="límite de costo"):
        _importar(entidad, "costo.csv", _archivo_con_rubro())
    assert len(_todos(entidad)) == antes
