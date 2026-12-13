"""Pruebas del resumen de importación tras la revisión del frente 15 (issue [15] #15).

Cubren lo que la revisión independiente encontró: los motivos no repiten celdas, el resumen solo lo leen
las personas de la entidad, repetir una importación con otra decisión es un conflicto, descartar no
bloquea el archivo, el resumen en memoria sigue a la transacción y la subida directa queda en la
auditoría. Todo corre contra el backend JSON, con datos ficticios.
"""

from __future__ import annotations

import hashlib
import json
from uuid import UUID

import pytest

from app.modulos.auditoria import contrato as auditoria
from app.modulos.ingesta import contrato as ingesta
from app.modulos.ingesta import guardado
from app.nucleo import datos, simulacion
from app.nucleo.claims import Claims
from app.nucleo.datos.protocolo import Conflicto, ValorInvalido

from .ayuda_ingesta import construir_csv

# --- CONSTANTS ------------------------------------------------------------

ENCABEZADOS = ["Cédula", "Nombre completo", "Celular", "Nombre del local", "Ciudad", "Dirección", "Tipo de ayuda", "Monto", "Fecha entrega"]
CERTEZA = 0.8
PERSONAL = ("1099000001", "Persona Ficticia 1", "3105500001", "Local Ficticio 1", "Calle Ficticia 1 # 1-01")
RECHAZO_DEL_COMMIT = "la transacción se revirtió"


# --- HELPERS --------------------------------------------------------------

# A fictitious data row, with its personal data in the first columns.
def _fila(numero: int, **cambios: str) -> list[str]:
    fila = [
        f"10990{numero:05d}", f"Persona Ficticia {numero}", f"31055{numero:05d}", f"Local Ficticio {numero}",
        "Cali", f"Calle Ficticia {numero} # 1-01", "kit de alimentos", "150000", "2026-12-01",
    ]
    for clave, valor in cambios.items():
        fila[int(clave.removeprefix("c"))] = valor
    return fila


# A CSV with the standard headers and the given rows.
def _csv(filas: list[list[str]]) -> bytes:
    return construir_csv([ENCABEZADOS, *filas])


# Preview with the default decisions or the given ones.
def _previa(claims: Claims, nombre: str, contenido: bytes, **decisiones: object) -> dict:
    with datos.sesion(claims) as s:
        return ingesta.previsualizar_importacion(s, nombre_archivo=nombre, contenido=contenido, **decisiones)  # type: ignore[arg-type]


# Confirms an import and returns its id.
def _importar(claims: Claims, nombre: str, contenido: bytes, certeza: float = CERTEZA, **decisiones: object) -> UUID:
    with datos.sesion(claims) as s:
        return ingesta.confirmar_importacion(
            s, nombre_archivo=nombre, contenido=contenido, certeza_fuente=certeza, **decisiones  # type: ignore[arg-type]
        )


# The summary of an import, as the entity reads it.
def _resumen(claims: Claims, importacion: UUID | str) -> dict | None:
    with datos.sesion(claims) as s:
        return ingesta.resumen_importacion(s, UUID(str(importacion)))


# The records of an import, as the entity sees them.
def _registros(claims: Claims, importacion: UUID | str) -> list[dict]:
    with datos.sesion(claims) as s:
        return ingesta.registros_de_importacion(s, UUID(str(importacion)))


# Every record of a file, annulled ones included.
def _del_archivo(claims: Claims, nombre: str) -> list[dict]:
    with datos.sesion(claims) as s:
        return [r for r in s.repo("ingesta").listar("registro_ayuda", incluir_anuladas=True) if r["archivo_origen"] == nombre]


# Audit facts of an action, read by the organization's admin.
def _hechos(personas: dict, accion: str) -> list[dict]:
    with datos.sesion(personas["admin_a"]) as s:
        return [h for h in auditoria.consultar(s) if h["accion"] == accion]


# --- Motives without cell values (finding 1) ---------------------------------

# A column put on the wrong field must not copy a name or an address into the reasons, the summary or the preview.
def test_ningun_motivo_repite_el_valor_de_la_celda(personas):
    entidad = personas["entidad_a"]
    contenido = _csv([_fila(1), _fila(2)])
    # Name read as date, address read as document type, city read as support type: everything is wrong on purpose.
    mapeo = {"1": "fecha", "5": "tipo_documento", "4": "tipo_apoyo", "6": "ciudad", "8": None}
    previa = _previa(entidad, "mal.csv", contenido, mapeo=mapeo)
    motivos = {m for e in previa["filas_con_problemas"] for m in e["motivos"]}
    assert {"La fecha no es válida.", "El tipo de documento no es válido."} <= motivos
    assert not any(dato in json.dumps(previa, default=str) for dato in PERSONAL)


# The same holds once the import is confirmed: the stored summary carries reasons, never cells.
def test_el_resumen_guardado_no_lleva_celdas_en_sus_motivos(personas):
    entidad = personas["entidad_a"]
    contenido = _csv([_fila(1), _fila(2, c8="no es fecha", c6="bicicleta")])
    importacion = _importar(entidad, "motivos.csv", contenido, mapeo={"8": "fecha"})
    resumen = _resumen(entidad, importacion)
    assert resumen is not None and resumen["filas_con_problemas"][0]["fila"] == 2
    motivos = [m for e in resumen["filas_con_problemas"] for m in e["motivos"]]
    assert "La fecha no es válida." in motivos and "El tipo de apoyo no se pudo clasificar." in motivos
    assert not any(valor in json.dumps(resumen, default=str) for valor in ("no es fecha", "bicicleta", *PERSONAL))


# --- Who reads the summary (finding 1) ----------------------------------------

# Only the people of the entity read the summary; a merchant, a deliverer or another entity gets nothing.
def test_el_resumen_solo_lo_leen_las_personas_de_la_entidad(personas):
    importacion = _importar(personas["entidad_a"], "lectura.csv", _csv([_fila(1)]))
    consulta = Claims(personas["entidad_a"].usuario_id, personas["entidad_a"].organizacion_id, "consulta")
    for quien in (personas["entidad_a"], personas["admin_a"], consulta):
        assert _resumen(quien, importacion) is not None
    for quien in (personas["comerciante_a"], personas["entregador_a"], personas["entidad_b"]):
        assert _resumen(quien, importacion) is None


# --- Repeating with another decision (finding 2) -------------------------------

# The same file confirmed again with another mapping or certainty is a conflict that changes nothing.
def test_repetir_con_otro_mapeo_o_otra_certeza_es_un_conflicto_y_no_cambia_nada(personas):
    entidad, contenido = personas["entidad_a"], _csv([_fila(1), _fila(2)])
    importacion = _importar(entidad, "decision.csv", contenido, mapeo={"7": None})
    antes = _resumen(entidad, importacion)
    assert antes is not None and all(r["monto_cop"] is None for r in _registros(entidad, importacion))
    with pytest.raises(Conflicto, match="otro mapeo o con otra certeza"):
        _importar(entidad, "decision.csv", contenido)  # the default mapping would read the amount column
    with pytest.raises(Conflicto, match="otro mapeo o con otra certeza"):
        _importar(entidad, "decision.csv", contenido, certeza=0.5, mapeo={"7": None})
    assert _resumen(entidad, importacion) == antes and len(_registros(entidad, importacion)) == 2
    # The same decisions are a harmless repeat.
    assert _importar(entidad, "decision.csv", contenido, mapeo={"7": None}) == importacion


# --- Discarding does not lock the file (finding 3) ------------------------------

# An import that was only previewed can be discarded and uploaded again with a corrected mapping.
def test_descartar_una_subida_permite_volver_a_cargar_el_archivo(personas):
    entidad, contenido = personas["entidad_a"], _csv([_fila(1)])
    previa = _previa(entidad, "retoque.csv", contenido)
    with datos.sesion(entidad) as s:
        ingesta.descartar_importacion(s, UUID(previa["importacion_id"]), "El mapeo estaba mal")
    de_nuevo = _previa(entidad, "retoque.csv", contenido, mapeo={"7": None})
    assert de_nuevo["importacion_id"] != previa["importacion_id"] and de_nuevo["estado_de_la_importacion"] == "subida"
    importacion = _importar(entidad, "retoque.csv", contenido, mapeo={"7": None})
    assert str(importacion) == de_nuevo["importacion_id"] and len(_registros(entidad, importacion)) == 1
    assert _resumen(entidad, previa["importacion_id"])["estado"] == "descartada"


# A saved import can be discarded and loaded again with the right mapping: new records, the old ones stay annulled.
def test_descartar_una_importacion_guardada_permite_reimportarla_con_otro_mapeo(personas):
    entidad, contenido = personas["entidad_a"], _csv([_fila(1), _fila(2)])
    primera = _importar(entidad, "reimportar.csv", contenido)
    with datos.sesion(entidad) as s:
        ingesta.descartar_importacion(s, primera, "Sin monto")
    segunda = _importar(entidad, "reimportar.csv", contenido, mapeo={"7": None})
    vigentes = _registros(entidad, segunda)
    assert segunda != primera and len(vigentes) == 2 and all(r["monto_cop"] is None for r in vigentes)
    assert _registros(entidad, primera) == []
    todos = _del_archivo(entidad, "reimportar.csv")
    assert len(todos) == 4 and sum(1 for r in todos if r["anulado_en"] is not None) == 2
    # A third round starts from the second one: the file is the same, so the discard of the first does not count twice.
    with datos.sesion(entidad) as s:
        ingesta.descartar_importacion(s, segunda, "Otra vez")
    tercera = _importar(entidad, "reimportar.csv", contenido)
    assert tercera not in (primera, segunda) and len(_registros(entidad, tercera)) == 2


# --- The summary follows the transaction (finding 4) ----------------------------

# Runs `accion` in a session and rolls the transaction back afterwards, as a failing commit would.
def _y_revertir(claims: Claims, accion) -> object:
    resultado: dict[str, object] = {}
    with pytest.raises(RuntimeError, match=RECHAZO_DEL_COMMIT), datos.sesion(claims) as s:
        resultado["valor"] = accion(s)
        raise RuntimeError(RECHAZO_DEL_COMMIT)
    return resultado["valor"]


# A discard whose transaction is rolled back leaves the import as it was, and the discard can be retried.
def test_un_descarte_revertido_no_deja_el_resumen_descartado_y_se_puede_repetir(personas):
    entidad = personas["entidad_a"]
    importacion = _importar(entidad, "revertir_descarte.csv", _csv([_fila(1)]))
    _y_revertir(entidad, lambda s: ingesta.descartar_importacion(s, importacion, "Se revierte"))
    assert _resumen(entidad, importacion)["estado"] == "confirmada" and len(_registros(entidad, importacion)) == 1
    # The file is still the one in force: it is not another generation, and the same decisions repeat harmlessly.
    assert _importar(entidad, "revertir_descarte.csv", _csv([_fila(1)])) == importacion
    with datos.sesion(entidad) as s:
        assert ingesta.descartar_importacion(s, importacion, "Esta vez sí")["anuladas"] == 1
    assert _registros(entidad, importacion) == [] and _resumen(entidad, importacion)["estado"] == "descartada"


# A confirmation whose transaction is rolled back leaves the upload as it was and no false "already imported".
def test_una_confirmacion_revertida_vuelve_a_la_subida_y_no_avisa_archivo_repetido(personas):
    entidad, contenido = personas["entidad_a"], _csv([_fila(1)])
    previa = _previa(entidad, "revertir_confirmar.csv", contenido)
    _y_revertir(
        entidad,
        lambda s: ingesta.confirmar_importacion(s, nombre_archivo="revertir_confirmar.csv", contenido=contenido, certeza_fuente=CERTEZA),
    )
    assert _resumen(entidad, previa["importacion_id"])["estado"] == "subida"
    assert _del_archivo(entidad, "revertir_confirmar.csv") == []
    assert _previa(entidad, "revertir_confirmar.csv", contenido)["aviso_archivo_repetido"] is None
    assert len(_registros(entidad, _importar(entidad, "revertir_confirmar.csv", contenido))) == 1


# A direct confirmation that is rolled back leaves no summary and no records: another name is not a repeat.
def test_una_confirmacion_directa_revertida_no_deja_resumen(personas):
    entidad, contenido = personas["entidad_a"], _csv([_fila(1)])
    importacion = _y_revertir(
        entidad,
        lambda s: ingesta.confirmar_importacion(s, nombre_archivo="directa.csv", contenido=contenido, certeza_fuente=CERTEZA),
    )
    assert _resumen(entidad, importacion) is None and _del_archivo(entidad, "directa.csv") == []
    assert len(_registros(entidad, _importar(entidad, "otro_nombre.csv", contenido))) == 1


# --- Upload audited without a preview (finding 5) --------------------------------

# Confirming straight away leaves the upload in the audit once; with a preview first it is still once.
def test_confirmar_sin_vista_previa_audita_la_subida(personas):
    entidad = personas["entidad_a"]
    directa = _importar(entidad, "sin_previa.csv", _csv([_fila(1), _fila(2)]))
    con_previa = _csv([_fila(3)])
    previa = _previa(entidad, "con_previa.csv", con_previa)
    _importar(entidad, "con_previa.csv", con_previa)
    subidas = {h["entidad_id"]: h for h in _hechos(personas, "importacion.subir")}
    assert set(subidas) == {str(directa), previa["importacion_id"]}
    assert subidas[str(directa)]["detalle"]["archivo"] == "sin_previa.csv" and subidas[str(directa)]["detalle"]["leidas"] == 2
    assert len(_hechos(personas, "importacion.guardar")) == 2
    assert _resumen(entidad, directa)["cargado_en"] <= _resumen(entidad, directa)["confirmado_en"]


# --- The same content under another name (finding 6) -----------------------------

# The same content under another name asks for a yes before it is saved again.
def test_el_mismo_contenido_con_otro_nombre_exige_confirmar_la_repeticion(personas):
    entidad, contenido = personas["entidad_a"], _csv([_fila(1)])
    _importar(entidad, "primero.csv", contenido)
    with pytest.raises(Conflicto, match="confirme la repetición"):
        _importar(entidad, "segundo.csv", contenido)
    assert _del_archivo(entidad, "segundo.csv") == []
    repetida = _importar(entidad, "segundo.csv", contenido, confirmar_repeticion=True)
    assert len(_registros(entidad, repetida)) == 1
    # The same name is the same import: repeating it needs no yes and adds nothing.
    assert _importar(entidad, "primero.csv", contenido) != repetida and len(_del_archivo(entidad, "primero.csv")) == 1


# After a discard the content is not "already imported" any more, so no yes is needed.
def test_tras_descartar_el_mismo_contenido_con_otro_nombre_no_pide_confirmar(personas):
    entidad, contenido = personas["entidad_a"], _csv([_fila(1)])
    primera = _importar(entidad, "antes.csv", contenido)
    with datos.sesion(entidad) as s:
        ingesta.descartar_importacion(s, primera, "Era de prueba")
    assert _previa(entidad, "despues.csv", contenido)["aviso_archivo_repetido"] is None
    assert len(_registros(entidad, _importar(entidad, "despues.csv", contenido))) == 1


# --- Internals stay internal -----------------------------------------------------

# The summary never shows the witness record, the older versions or the server keys.
def test_el_resumen_publico_no_trae_las_claves_internas(personas):
    entidad = personas["entidad_a"]
    contenido = _csv([_fila(1)])
    _previa(entidad, "claves.csv", contenido)
    importacion = _importar(entidad, "claves.csv", contenido)
    with datos.sesion(entidad) as s:
        descartada = ingesta.descartar_importacion(s, importacion, "Para ver las claves")
    for resumen in (_resumen(entidad, importacion), descartada):
        assert resumen is not None
        assert not {"organizacion_id", "suma_de_verificacion", "registro_testigo", "_anterior"} & set(resumen)
    # The first generation of a file keeps the id it always had, so stored ids and other tests keep working.
    assert importacion == guardado.id_de_importacion(entidad.organizacion_id, "claves.csv", hashlib.sha256(contenido).hexdigest(), None)
    assert simulacion.importaciones[str(importacion)]["estado"] == "descartada"


# A mapping that is not valid keeps being a 422 even when an earlier version of the import exists.
def test_un_mapeo_invalido_sigue_siendo_valor_invalido(personas):
    entidad, contenido = personas["entidad_a"], _csv([_fila(1)])
    _previa(entidad, "invalido.csv", contenido)
    with pytest.raises(ValorInvalido):
        _importar(entidad, "invalido.csv", contenido, mapeo={"99": "ciudad"})
