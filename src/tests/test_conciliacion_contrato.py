"""Contrato de conciliación del #16 sobre el motor: coincidencias, bandas, motivos, resolución y aislamiento.

Todo es ficticio. Cada caso arma su propio escenario con la API de los contratos (padrón, negocios y
un CSV importado), de modo que lo que se prueba es lo que verá la pantalla de revisión. Los criterios
CA y CL que cubre cada prueba van en su comentario; el cruce entre entidades está en
`test_conciliacion_cruce.py` y los umbrales en `test_conciliacion_umbrales.py`.
"""

from __future__ import annotations

import ast
import json
import socket
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from app.modulos.auditoria import contrato as auditoria
from app.modulos.conciliacion import contrato as conciliacion
from app.modulos.identidad import contrato as identidad
from app.modulos.ingesta import contrato as ingesta
from app.modulos.registro import contrato as registro
from app.nucleo import datos, eventos, simulacion
from app.nucleo.claims import Claims
from app.nucleo.datos import esquema
from app.nucleo.datos.protocolo import Conflicto, NoEncontrado, Prohibido, ValorInvalido

pytestmark = pytest.mark.usefixtures("llaves_de_ejemplo")

# --- CONSTANTS ------------------------------------------------------------

PUNTO_EN_CALI = {"type": "Point", "coordinates": [-76.5324, 3.4501]}  # dentro de la zona CALI-001
ENCABEZADO = "Tipo Doc,Documento,Beneficiario,Telefono,Negocio,Municipio,Direccion,Apoyo entregado,Fecha\n"
CARPETA_DEL_MODULO = Path(__file__).resolve().parent.parent / "app" / "modulos" / "conciliacion"
IMPORTACIONES_PROHIBIDAS = {
    "socket", "ssl", "http", "urllib", "urllib3", "requests", "httpx", "aiohttp", "websockets",
    "anthropic", "openai", "google", "cohere", "mistralai", "ollama", "langchain",
}


# --- HELPERS --------------------------------------------------------------

# One CSV row of a fictitious file; the date doubles as the key to find its coincidence afterwards.
def _fila(fecha: str, *, doc: str = "", nombre: str = "", telefono: str = "", negocio: str = "",
          direccion: str = "", tipo: str = "CC", ciudad: str = "Cali", apoyo: str = "kit de alimentos") -> str:
    return f'{tipo if doc else ""},{doc},"{nombre}",{telefono},"{negocio}",{ciudad},"{direccion}",{apoyo},{fecha}\n'


# Imports a fictitious CSV as the session's organization and returns the importation id.
def _importar(s: Any, filas: list[str], archivo: str = "prueba_conciliacion_ficticia.csv") -> UUID:
    contenido = (ENCABEZADO + "".join(filas)).encode("utf-8")
    return ingesta.importar_archivo(s, nombre_archivo=archivo, contenido=contenido, certeza_fuente=0.8)


# Creates a padrón member with its contact and, optionally, a business inside zone CALI-001.
def _miembro(s: Any, doc: str, nombre: str, telefono: str, *, negocio: str | None = None,
             direccion: str | None = None, tipo: str = "CC") -> dict[str, Any]:
    contacto = {"nombre": nombre, "telefono": telefono}
    if direccion:
        contacto["direccion"] = direccion
    b = identidad.crear_beneficiario(s, tipo_documento=tipo, numero_documento=doc, contacto=contacto)
    if negocio:
        registro.registrar_negocio(s, beneficiario_id=UUID(b["id"]), nombre=negocio, ubicacion=PUNTO_EN_CALI)
    return b


# Coincidences of an importation keyed by the date of their row.
def _por_fecha(s: Any, importacion: UUID) -> dict[str, dict[str, Any]]:
    registros = {r["id"]: r["fecha"] for r in ingesta.registros_de_importacion(s, importacion)}
    return {registros[c["registro_ayuda_id"]]: c for c in conciliacion.buscar_coincidencias(s, importacion)}


# Base scenario: Rosalba (padrón) and five records that point at her by different evidence: the document, the same phone
# and the same local (twice, written differently), the phone alone, and the phone with the same person but no local.
def _escenario_rosalba(personas: dict[str, Claims]) -> tuple[UUID, dict[str, Any]]:
    with datos.sesion(personas["entidad_a"]) as s:
        rosalba = _miembro(s, "2000000001", "Rosalba Mejía Ocampo", "+57 300 999 0001",
                           negocio="Panadería La 5ta", direccion="Calle 5 Carrera 10")
        importacion = _importar(s, [
            _fila("2026-11-01", doc="2000000001", nombre="Rosalba Mejia", negocio="Panaderia La Quinta", direccion="Cl 5 Cra 10"),
            _fila("2026-11-02", nombre="Hernán Pardo", telefono="300-999-0001", negocio="PANADERIA  LA 5TA", direccion="Cl 5 Cra 10"),
            _fila("2026-11-03", nombre="Hernán Pardo", telefono="3009990001", negocio="Panadería La 5ta", direccion="Calle 5 Carrera 10"),
            _fila("2026-11-04", nombre="Otra Persona", telefono="3009990001"),
            _fila("2026-11-07", nombre="Rosalba Mejía Ocampo", telefono="+57 300 999 0001"),
        ])
    return importacion, rosalba


# Reasons of a match keyed by field.
def _tabla_de_motivos(c: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {m["campo"]: m for m in c["motivos"]}


# --- EVIDENCE: CA-1 to CA-5, CL-2 to CL-4 ----------------------------------

# CA-1: the same document type and number match, and the document is in clear in no table, response or audit row.
def test_el_mismo_documento_da_una_coincidencia_y_no_queda_en_claro(personas):
    importacion, rosalba = _escenario_rosalba(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        por_fecha = _por_fecha(s, importacion)
        exacta = por_fecha["2026-11-01"]
        assert exacta["beneficiario_id"] == rosalba["id"] and exacta["banda"] == "muy alta"
        assert _tabla_de_motivos(exacta)["documento"]["similitud"] == 1.0
        volcado = {t: s.repo(esquema.PROPIETARIO[t]).listar(t, incluir_anuladas=True) for t in esquema.TABLAS}
        respuesta = conciliacion.buscar_coincidencias(s, importacion)
    with datos.sesion(personas["admin_a"]) as s:
        hechos = auditoria.consultar(s)
    for donde, contenido in {"tablas": volcado, "respuesta": respuesta, "auditoría": hechos}.items():
        assert "2000000001" not in json.dumps(contenido, default=str, ensure_ascii=False), donde


# CA-2: "+57 300 999 0001", "300-999-0001" and "3009990001" are the same phone.
def test_tres_escrituras_del_teléfono_son_el_mismo(personas):
    importacion, _ = _escenario_rosalba(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        por_fecha = _por_fecha(s, importacion)
    for fecha in ("2026-11-02", "2026-11-03", "2026-11-04"):
        telefono = _tabla_de_motivos(por_fecha[fecha])["telefono"]
        assert (telefono["similitud"], telefono["aporte"]) == (1.0, 0.5), fecha


# CA-3 and CA-4: case, accents, punctuation and abbreviations do not change the name or address comparison.
def test_nombre_y_direccion_escritos_distinto_puntuan_como_identicos(personas):
    importacion, _ = _escenario_rosalba(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        por_fecha = _por_fecha(s, importacion)
    distinto, identico = por_fecha["2026-11-02"], por_fecha["2026-11-03"]
    for campo in ("nombre_negocio", "direccion"):
        assert _tabla_de_motivos(distinto)[campo]["similitud"] == 1.0
        assert _tabla_de_motivos(distinto)[campo] == _tabla_de_motivos(identico)[campo]
    assert distinto["puntaje"] == identico["puntaje"]


# CL-3: a name contained in another does not score as identical.
def test_un_nombre_dentro_de_otro_no_es_identico(personas):
    with datos.sesion(personas["entidad_a"]) as s:
        _miembro(s, "2000000005", "Dora Quintero", "3009990005", negocio="Panadería El Sol")
        importacion = _importar(s, [_fila("2026-11-05", nombre="Persona Sola", telefono="3009990005", negocio="Panadería")])
        coincidencia = _por_fecha(s, importacion)["2026-11-05"]
    assert _tabla_de_motivos(coincidencia)["nombre_negocio"]["similitud"] < 1.0


# CA-5 and CL-4: the document outweighs the phone, and a shared phone alone stays out of the high bands.
def test_el_documento_pesa_mas_que_el_telefono_y_el_telefono_solo_no_sube(personas):
    importacion, _ = _escenario_rosalba(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        por_fecha = _por_fecha(s, importacion)
    por_documento, solo_telefono = por_fecha["2026-11-01"], por_fecha["2026-11-04"]
    assert por_documento["puntaje"] > solo_telefono["puntaje"]
    assert solo_telefono["banda"] == "baja" and solo_telefono["accion"] == "mantener_separados"
    assert [m["campo"] for m in solo_telefono["motivos"] if m["aporte"] > 0] == ["telefono"]


# CL-2: the same number under another document type does not match by document.
def test_el_mismo_numero_con_otro_tipo_de_documento_no_coincide(personas):
    with datos.sesion(personas["entidad_a"]) as s:
        _miembro(s, "2000000006", "Elsa Ríos", "3009990006", tipo="CE")
        importacion = _importar(s, [_fila("2026-11-06", doc="2000000006", tipo="CC", nombre="Otra Elsa")])
        assert conciliacion.buscar_coincidencias(s, importacion) == []


# --- BANDS AND DETAIL: CA-6, CA-8, CA-17 ------------------------------------

# CA-6: each match falls in one band and each band carries its action.
def test_cada_coincidencia_queda_en_una_banda_con_su_accion(personas):
    importacion, rosalba = _escenario_rosalba(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        por_fecha = _por_fecha(s, importacion)
    assert [por_fecha[f]["banda"] for f in ("2026-11-01", "2026-11-02", "2026-11-03", "2026-11-04", "2026-11-07")] == [
        "muy alta", "muy alta", "muy alta", "baja", "media"]
    # CL-5: three very high matches point at Rosalba, so none is a direct proposal; the middle band is reviewed too.
    assert {por_fecha[f]["accion"] for f in ("2026-11-01", "2026-11-02", "2026-11-03", "2026-11-07")} == {"revision_humana"}
    assert por_fecha["2026-11-04"]["accion"] == "mantener_separados"
    assert {c["beneficiario_id"] for c in por_fecha.values()} == {rosalba["id"]}
    assert all(0 <= c["puntaje"] <= 1 and c["umbrales"] == {"muy_alta": 0.85, "media": 0.60} for c in por_fecha.values())


# CA-8: the detail shows thresholds, score, band and, per field, the entity's own values with their similarity.
def test_el_detalle_muestra_umbrales_puntaje_banda_y_valores_propios(personas):
    importacion, _ = _escenario_rosalba(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        lista = _por_fecha(s, importacion)["2026-11-02"]
        detalle = conciliacion.detalle_de_coincidencia(s, UUID(lista["id"]))
    assert (detalle["puntaje"], detalle["banda"], detalle["umbrales"]) == (lista["puntaje"], "muy alta", {"muy_alta": 0.85, "media": 0.60})
    motivos = _tabla_de_motivos(detalle)
    assert motivos["telefono_y_local"]["texto"] == "mismo teléfono y mismo local" and motivos["telefono_y_local"]["tipo"] == "combinada"
    assert (motivos["nombre_negocio"]["valor_registro"], motivos["nombre_negocio"]["valor_padron"]) == ("Panaderia la 5ta", "Panadería La 5ta")
    assert (motivos["direccion"]["valor_registro"], motivos["direccion"]["valor_padron"]) == ("Cl 5 Cra 10", "Calle 5 Carrera 10")
    assert "valor_registro" not in motivos["telefono"] and "valor_padron" not in motivos["telefono"]
    assert all("valor_registro" not in m for m in lista["motivos"]), "la lista no lleva valores personales"


# #109 CA-1 to CA-3: the same phone and the same local is a very high match with its written reason; the phone alone or
# the local alone is not; and the match only proposes: nobody is linked or left out until a person decides, on record.
def test_mismo_telefono_y_mismo_local_es_muy_alta_y_la_decide_una_persona(personas):
    recibidos: list[Any] = []
    eventos.suscribir(eventos.CoincidenciaResuelta, lambda e, s: recibidos.append(e.resolucion))
    with datos.sesion(personas["entidad_a"]) as s:
        juan = _miembro(s, "2000000090", "Juan Pérez", "3009990090", negocio="Donde Juancho")
        importacion = _importar(s, [
            _fila("2026-11-30", nombre="Juan P.", telefono="300 999 0090", negocio="DONDE JUANCHO"),
            _fila("2026-12-01", nombre="Otra Persona", telefono="3009990090", negocio="Un Local Distinto"),
            _fila("2026-12-02", nombre="Otra Persona", telefono="3009990099", negocio="Donde Juancho"),
        ])
        por_fecha = _por_fecha(s, importacion)
        mismo = por_fecha["2026-11-30"]
        # CA-1: very high, with the reason written next to the phone and the name of the local.
        assert (mismo["beneficiario_id"], mismo["banda"], mismo["estado"]) == (juan["id"], "muy alta", "pendiente")
        combinado = _tabla_de_motivos(mismo)["telefono_y_local"]
        assert combinado["texto"] == "mismo teléfono y mismo local" and combinado["aporte"] > 0
        assert {"telefono", "nombre_negocio"} <= set(_tabla_de_motivos(mismo))
        # CA-2: only the phone, or only the local, never reaches the very high band and carries no combined reason.
        assert por_fecha["2026-12-01"]["banda"] != "muy alta" and "telefono_y_local" not in _tabla_de_motivos(por_fecha["2026-12-01"])
        assert "2026-12-02" not in por_fecha or por_fecha["2026-12-02"]["banda"] != "muy alta"
        # CA-3: the search leaves everybody unlinked and no event; only a person's resolution links, and it is audited.
        assert all(r["beneficiario_id"] is None for r in ingesta.registros_de_importacion(s, importacion)) and recibidos == []
        confirmada = conciliacion.resolver_coincidencia(s, UUID(mismo["id"]), "confirmada")
        assert confirmada["estado"] == "confirmada" and recibidos == ["confirmada"]
        assert [r["fecha"] for r in ingesta.registros_de_ayuda_de(s, UUID(juan["id"]))] == ["2026-11-30"]
    with datos.sesion(personas["admin_a"]) as s:
        hechos = [h for h in auditoria.consultar(s) if h["accion"] == "coincidencia.resolver"]
    assert [(h["detalle"], h["usuario_id"]) for h in hechos] == [({"resolucion": "confirmada"}, str(personas["entidad_a"].usuario_id))]


# CA-8 and CA-17: with a location on both sides the reason shows meters and never the coordinates.
def test_la_distancia_se_muestra_en_metros_sin_coordenadas(personas, monkeypatch):
    original = conciliacion._comparable_de_registro
    monkeypatch.setattr(conciliacion, "_comparable_de_registro", lambda fila: replace(original(fila), ubicacion=(3.45046, -76.5324)))
    importacion, _ = _escenario_rosalba(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        detalle = conciliacion.detalle_de_coincidencia(s, UUID(_por_fecha(s, importacion)["2026-11-02"]["id"]))
    ubicacion = _tabla_de_motivos(detalle)["ubicacion"]
    assert 38 <= ubicacion["distancia_m"] <= 42 and ubicacion["tipo"] == "apoyo"
    texto = json.dumps(detalle)
    assert "3.4501" not in texto and "3.45046" not in texto and "-76.5324" not in texto


# --- RESOLUTION: CA-9, CA-10 -------------------------------------------------

# CA-9: searching never links, not even the very high band, and emits no events.
def test_ninguna_banda_vincula_por_si_sola(personas):
    recibidos: list[Any] = []
    eventos.suscribir(eventos.CoincidenciaResuelta, lambda e, s: recibidos.append(e))
    importacion, rosalba = _escenario_rosalba(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        assert _por_fecha(s, importacion)["2026-11-01"]["banda"] == "muy alta"
        assert all(r["beneficiario_id"] is None for r in ingesta.registros_de_importacion(s, importacion))
        assert ingesta.registros_de_ayuda_de(s, UUID(rosalba["id"])) == []
    assert recibidos == []


# CA-10: confirming links and emits the event; rejecting does not link, emits the event and stops counting; both audited.
def test_confirmar_y_rechazar_dejan_el_hecho_el_evento_y_la_auditoria(personas):
    recibidos: list[Any] = []
    eventos.suscribir(eventos.CoincidenciaResuelta, lambda e, s: recibidos.append((e.coincidencia_id, e.resolucion)))
    importacion, rosalba = _escenario_rosalba(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        por_fecha = _por_fecha(s, importacion)
        confirmada = conciliacion.resolver_coincidencia(s, UUID(por_fecha["2026-11-01"]["id"]), "confirmada")
        rechazada = conciliacion.resolver_coincidencia(s, UUID(por_fecha["2026-11-02"]["id"]), "rechazada")
        assert [r["fecha"] for r in ingesta.registros_de_ayuda_de(s, UUID(rosalba["id"]))] == ["2026-11-01"]
        estados = {c["id"]: c["estado"] for c in conciliacion.coincidencias_de(s, UUID(rosalba["id"]))}
    assert (confirmada["estado"], rechazada["estado"]) == ("confirmada", "rechazada")
    assert estados[por_fecha["2026-11-01"]["id"]] == "confirmada" and estados[por_fecha["2026-11-02"]["id"]] == "rechazada"
    assert recibidos == [(UUID(por_fecha["2026-11-01"]["id"]), "confirmada"), (UUID(por_fecha["2026-11-02"]["id"]), "rechazada")]
    with datos.sesion(personas["admin_a"]) as s:
        hechos = [h for h in auditoria.consultar(s) if h["accion"] == "coincidencia.resolver"]
    assert [h["detalle"] for h in hechos] == [{"resolucion": "confirmada"}, {"resolucion": "rechazada"}]
    assert all(h["usuario_id"] == str(personas["entidad_a"].usuario_id) and h["ocurrido_en"] for h in hechos)


# The low band keeps records apart: it is neither confirmed nor rejected.
def test_una_coincidencia_de_banda_baja_no_se_resuelve(personas):
    importacion, _ = _escenario_rosalba(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        baja = _por_fecha(s, importacion)["2026-11-04"]
        with pytest.raises(Conflicto):
            conciliacion.resolver_coincidencia(s, UUID(baja["id"]), "confirmada")
        assert all(r["beneficiario_id"] is None for r in ingesta.registros_de_importacion(s, importacion))


# --- AMBIGUITY: CL-5 ---------------------------------------------------------

# CL-5: a record with two very high matches goes to human review, none as a direct proposal.
def test_dos_muy_altas_del_mismo_registro_van_a_revision_humana(personas):
    with datos.sesion(personas["entidad_a"]) as s:
        _miembro(s, "2000000002", "Mario Salazar", "3009990002", negocio="Ferretería Salazar")
        _miembro(s, "2000000003", "Irene Cobo", "3009990003", negocio="Papelería Cobo")
        # Y un registro que solo apunta a una persona, para ver la propuesta directa.
        _miembro(s, "2000000004", "Teresa Vélez", "3009990004", negocio="Floristería Vélez")
        importacion = _importar(s, [
            _fila("2026-11-10", doc="2000000002", nombre="Irene Cobo", telefono="3009990003", negocio="Papelería Cobo"),
            _fila("2026-11-11", doc="2000000004", nombre="Otro Nombre Completo", negocio="Un Local Distinto"),
        ])
        coincidencias = conciliacion.buscar_coincidencias(s, importacion)
    dobles = [c for c in coincidencias if c["banda"] == "muy alta" and c["accion"] == "revision_humana"]
    assert len(dobles) == 2 and len({c["beneficiario_id"] for c in dobles}) == 2
    sencilla = next(c for c in coincidencias if c["fecha"] == "2026-11-11")
    assert (sencilla["banda"], sencilla["accion"]) == ("muy alta", "proponer_vinculacion")


# --- VOIDED RECORDS: CL-6 ----------------------------------------------------

# CL-6: a voided record or person generates no new matches.
def test_lo_anulado_no_genera_coincidencias(personas):
    importacion, rosalba = _escenario_rosalba(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        registro_exacto = next(r for r in ingesta.registros_de_importacion(s, importacion) if r["fecha"] == "2026-11-01")
        s.repo("ingesta").anular("registro_ayuda", registro_exacto["id"], "prueba de anulación")
        assert "2026-11-01" not in _por_fecha(s, importacion)
        s.repo("identidad").anular("beneficiario", rosalba["id"], "prueba de anulación")
        assert conciliacion.buscar_coincidencias(s, importacion) == []


# --- PERMISSIONS AND REPEATS: CL-7, CL-9, CL-10 ------------------------------

# CL-7: without permission nothing is confirmed or rejected and the state does not change.
def test_quien_no_opera_la_entidad_no_resuelve(personas):
    importacion, rosalba = _escenario_rosalba(personas)
    consulta = Claims(personas["entidad_a"].usuario_id, personas["entidad_a"].organizacion_id, "consulta")
    sin_usuario = Claims(None, personas["entidad_a"].organizacion_id, "entidad")
    with datos.sesion(personas["entidad_a"]) as s:
        exacta = _por_fecha(s, importacion)["2026-11-01"]
    for quien in (personas["entregador_a"], personas["comerciante_a"], consulta, sin_usuario):
        with datos.sesion(quien) as s, pytest.raises(Prohibido):
            conciliacion.resolver_coincidencia(s, UUID(exacta["id"]), "confirmada")
    with datos.sesion(personas["entidad_a"]) as s:
        assert _por_fecha(s, importacion)["2026-11-01"]["estado"] == "pendiente"
        assert ingesta.registros_de_ayuda_de(s, UUID(rosalba["id"])) == []
        with pytest.raises(ValorInvalido):
            conciliacion.resolver_coincidencia(s, UUID(exacta["id"]), "tal vez")  # type: ignore[arg-type]
    with datos.sesion(personas["admin_a"]) as s:
        assert [h for h in auditoria.consultar(s) if h["accion"] == "coincidencia.resolver"] == []


# CL-9: a second resolution is not applied; the first keeps its author and the opposite one is a conflict.
def test_una_coincidencia_resuelta_no_se_resuelve_otra_vez(personas):
    recibidos: list[Any] = []
    eventos.suscribir(eventos.CoincidenciaResuelta, lambda e, s: recibidos.append(e.resolucion))
    importacion, _ = _escenario_rosalba(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        primera = conciliacion.resolver_coincidencia(s, UUID(_por_fecha(s, importacion)["2026-11-01"]["id"]), "confirmada")
    with datos.sesion(personas["admin_a"]) as s:
        otra = conciliacion.resolver_coincidencia(s, UUID(primera["id"]), "confirmada")
        with pytest.raises(Conflicto):
            conciliacion.resolver_coincidencia(s, UUID(primera["id"]), "rechazada")
        hechos = [h for h in auditoria.consultar(s) if h["accion"] == "coincidencia.resolver"]
    assert primera["resuelta_por"] == str(personas["entidad_a"].usuario_id)
    assert otra["resuelta_por"] == primera["resuelta_por"] and otra["resuelta_en"] == primera["resuelta_en"]
    assert recibidos == ["confirmada"] and len(hechos) == 1


# CL-10: a rejected pair is not proposed again on re-import unless a compared value changes.
def test_un_par_rechazado_no_se_repropone_mientras_no_cambie_un_valor(personas):
    importacion, _ = _escenario_rosalba(personas)
    fila_igual = _fila("2026-11-02", nombre="Hernán Pardo", telefono="300-999-0001", negocio="PANADERIA  LA 5TA", direccion="Cl 5 Cra 10")
    fila_otra_fecha = fila_igual.replace("2026-11-02", "2026-12-02")
    with datos.sesion(personas["entidad_a"]) as s:
        conciliacion.resolver_coincidencia(s, UUID(_por_fecha(s, importacion)["2026-11-02"]["id"]), "rechazada")
        # El mismo contenido llega en otro archivo (otro registro): sigue rechazado.
        igual = _por_fecha(s, _importar(s, [fila_otra_fecha], "reimportado_ficticio.csv"))["2026-12-02"]
        assert (igual["estado"], igual["accion"]) == ("rechazada", None)
        # Cambia un valor comparado (la dirección): es otra propuesta y vuelve a la cola.
        cambiada = _por_fecha(s, _importar(s, [fila_otra_fecha.replace("Cl 5 Cra 10", "Carrera 30 Calle 40")], "cambiado_ficticio.csv"))["2026-12-02"]
        assert cambiada["estado"] == "pendiente"
        # Mayúsculas y tildes no son un valor distinto.
        mayusculas = _por_fecha(s, _importar(s, [fila_otra_fecha.replace("PANADERIA  LA 5TA", "Panadería La 5TA")], "mayusculas_ficticio.csv"))["2026-12-02"]
        assert mayusculas["estado"] == "rechazada"


# --- NO NETWORK AND ISOLATION: CA-14, CA-16 ----------------------------------

# CA-14: with no outbound access the result is the same, and the module imports no network or model clients.
def test_concilia_igual_sin_salida_a_servicios_externos(personas, monkeypatch):
    importacion, _ = _escenario_rosalba(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        con_red = conciliacion.buscar_coincidencias(s, importacion)

    def sin_red(*args: object, **kwargs: object) -> None:
        raise AssertionError("La conciliación intentó abrir una conexión de red.")

    monkeypatch.setattr(socket.socket, "connect", sin_red)
    monkeypatch.setattr(socket, "create_connection", sin_red)
    monkeypatch.setattr(socket, "getaddrinfo", sin_red)
    with datos.sesion(personas["entidad_a"]) as s:
        assert conciliacion.buscar_coincidencias(s, importacion) == con_red
    importados: set[str] = set()
    for ruta in CARPETA_DEL_MODULO.glob("*.py"):
        for nodo in ast.walk(ast.parse(ruta.read_text(encoding="utf-8"))):
            if isinstance(nodo, ast.Import):
                importados |= {n.name.split(".")[0] for n in nodo.names}
            elif isinstance(nodo, ast.ImportFrom) and nodo.module and nodo.level == 0:
                importados.add(nodo.module.split(".")[0])
    assert importados & IMPORTACIONES_PROHIBIDAS == set()


# CA-16: another entity neither sees nor resolves the matches; delivery staff and merchants cannot query them.
def test_cada_entidad_ve_solo_las_suyas_y_los_demas_roles_no_consultan(personas):
    importacion, _ = _escenario_rosalba(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        propia = _por_fecha(s, importacion)["2026-11-01"]
    with datos.sesion(personas["entidad_b"]) as s:
        with pytest.raises(NoEncontrado):
            conciliacion.buscar_coincidencias(s, importacion)
        with pytest.raises(NoEncontrado):
            conciliacion.resolver_coincidencia(s, UUID(propia["id"]), "confirmada")
        with pytest.raises(NoEncontrado):
            conciliacion.detalle_de_coincidencia(s, UUID(propia["id"]))
        assert conciliacion.coincidencias_de(s, UUID(propia["beneficiario_id"])) == []
    for quien in (personas["entregador_a"], personas["comerciante_a"]):
        with datos.sesion(quien) as s:
            for llamada in (
                lambda: conciliacion.buscar_coincidencias(s, importacion),
                lambda: conciliacion.coincidencias_de(s, UUID(propia["beneficiario_id"])),
                lambda: conciliacion.detalle_de_coincidencia(s, UUID(propia["id"])),
                lambda: conciliacion.umbrales_vigentes(s),
            ):
                with pytest.raises(Prohibido):
                    llamada()


# The read-only role reads its organization's matches but cannot resolve them.
def test_el_rol_consulta_lee_y_no_resuelve(personas):
    importacion, _ = _escenario_rosalba(personas)
    consulta = Claims(personas["entidad_a"].usuario_id, personas["entidad_a"].organizacion_id, "consulta")
    with datos.sesion(consulta) as s:
        coincidencias = conciliacion.buscar_coincidencias(s, importacion)
        assert len(coincidencias) == 5
        with pytest.raises(Prohibido):
            conciliacion.resolver_coincidencia(s, UUID(coincidencias[0]["id"]), "rechazada")


# --- PADRÓN OF THE ENTITY: CITIZEN RECORDS IT TOOK ----------------------------

# CA-11: a citizen record the entity took is in its padrón, so a file that includes the person matches by document.
def test_un_registro_ciudadano_tomado_coincide_con_el_archivo_de_la_entidad(personas):
    with datos.sesion(Claims(uuid4(), None, "comerciante")) as s:
        creado = registro.registrar_comerciante(
            s, tipo_documento="CC", numero_documento="2000000060", contacto={"nombre": "Nelly Prado", "telefono": "3009990060"},
            negocio={"nombre": "Tienda Prado", "ubicacion": PUNTO_EN_CALI}, acepta_tratamiento=True)
    with datos.sesion(personas["entidad_b"]) as s:
        importacion_b = _importar(s, [_fila("2026-11-22", doc="2000000060", nombre="Nelly Prado")], "otra_entidad_ficticia.csv")
        assert conciliacion.buscar_coincidencias(s, importacion_b) == []  # sin tomarlo, el registro ciudadano no es de su padrón
    with datos.sesion(personas["entidad_a"]) as s:
        importacion = _importar(s, [_fila("2026-11-22", doc="2000000060", nombre="Nelly Prado")])
        assert conciliacion.buscar_coincidencias(s, importacion) == []
        identidad.tomar_registro(s, UUID(creado["beneficiario_id"]), "Aparece en el archivo de la entidad (prueba)")
        encontradas = conciliacion.buscar_coincidencias(s, importacion)
        propias = conciliacion.coincidencias_de(s, UUID(creado["beneficiario_id"]))
    assert [(c["beneficiario_id"], c["banda"], c["estado"]) for c in encontradas] == [(creado["beneficiario_id"], "muy alta", "pendiente")]
    assert propias == encontradas


# --- THE PER-MEMBER READ EQUALS THE FULL SEARCH ---------------------------------

# The read puntaje uses (one member) gives exactly what the full search gives for that member, including the CL-5 actions.
def test_coincidencias_de_da_lo_mismo_que_la_busqueda_completa(personas):
    importacion, rosalba = _escenario_rosalba(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        otros = [_miembro(s, "2000000002", "Mario Salazar", "3009990002", negocio="Ferretería Salazar"),
                 _miembro(s, "2000000003", "Irene Cobo", "3009990003", negocio="Papelería Cobo"),
                 _miembro(s, "2000000004", "Teresa Vélez", "3009990004", negocio="Floristería Vélez")]
        segunda = _importar(s, [
            _fila("2026-11-10", doc="2000000002", nombre="Irene Cobo", telefono="3009990003", negocio="Papelería Cobo"),
            _fila("2026-11-11", doc="2000000004", nombre="Otro Nombre Completo", negocio="Un Local Distinto"),
        ], "segundo_ficticio.csv")
        todas = [*conciliacion.buscar_coincidencias(s, importacion), *conciliacion.buscar_coincidencias(s, segunda)]
        for miembro in (rosalba, *otros):
            esperadas = sorted((c for c in todas if c["beneficiario_id"] == miembro["id"]), key=lambda c: (-c["puntaje"], c["id"]))
            assert conciliacion.coincidencias_de(s, UUID(miembro["id"])) == esperadas, miembro["id"]
        assert {c["accion"] for c in todas if c["banda"] == "muy alta"} == {"revision_humana", "proponer_vinculacion"}


# A member with no very high match is scored without walking the padrón: only its own businesses are read.
def test_coincidencias_de_sin_muy_alta_no_recorre_el_padron(personas, monkeypatch):
    with datos.sesion(personas["entidad_a"]) as s:
        objetivo = _miembro(s, "2000000070", "Ana Lucía Pinto", "3009990070", negocio="Zapatería Pinto")
        for n in range(8):
            _miembro(s, f"20000001{n:02d}", f"Persona Número {n}", f"30099902{n:02d}", negocio=f"Local Número {n}")
        # Solo el teléfono coincide: banda media como máximo, nunca muy alta (CL-4).
        _importar(s, [_fila("2026-11-23", nombre="Alguien Distinto", telefono="3009990070", negocio="Otro Negocio")])
        llamadas: list[object] = []
        original = registro.listar_negocios
        monkeypatch.setattr(registro, "listar_negocios", lambda sesion, b: (llamadas.append(b), original(sesion, b))[1])
        coincidencias = conciliacion.coincidencias_de(s, UUID(objetivo["id"]))
    assert [c["banda"] for c in coincidencias] != [] and all(c["banda"] != "muy alta" for c in coincidencias)
    assert len(llamadas) == 1


# --- FAILURES AND REPEATED REJECTIONS ------------------------------------------

# A failure while resolving leaves no trace: the rejection is forgotten and the pair stays pending.
def test_si_la_resolucion_falla_no_queda_nada_recordado(personas, monkeypatch):
    importacion, _ = _escenario_rosalba(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        par = _por_fecha(s, importacion)["2026-11-02"]

    def falla(evento: object, sesion: object = None) -> int:
        raise RuntimeError("falla de un suscriptor (prueba)")

    monkeypatch.setattr(eventos, "publicar", falla)
    with datos.sesion(personas["entidad_a"]) as s, pytest.raises(RuntimeError):
        conciliacion.resolver_coincidencia(s, UUID(par["id"]), "rechazada")
    assert [k for k in simulacion.coincidencias_rechazadas if k.startswith("resolucion|")] == []
    monkeypatch.undo()
    with datos.sesion(personas["entidad_a"]) as s:
        assert _por_fecha(s, importacion)["2026-11-02"]["estado"] == "pendiente"


# A pair rejected twice with different values keeps both rejections: going back to the first values keeps it rejected.
def test_dos_rechazos_del_mismo_par_con_otros_valores_se_conservan(personas):
    with datos.sesion(personas["entidad_a"]) as s:
        persona = _miembro(s, "2000000080", "Gilberto Mora", "3009990080", negocio="Tienda Uno Centro")
        importacion = _importar(s, [_fila("2026-11-24", nombre="Otro Nombre", telefono="3009990080", negocio="Tienda Uno")])
        primera = _por_fecha(s, importacion)["2026-11-24"]
        assert (primera["banda"], primera["estado"]) == ("media", "pendiente")
        conciliacion.resolver_coincidencia(s, UUID(primera["id"]), "rechazada")
        # Un negocio nuevo parecido al del registro cambia lo que se compara: otra propuesta, que se rechaza también.
        nuevo = registro.registrar_negocio(s, beneficiario_id=UUID(persona["id"]), nombre="Tienda Uno", ubicacion=PUNTO_EN_CALI)
        segunda = _por_fecha(s, importacion)["2026-11-24"]
        assert segunda["id"] == primera["id"] and segunda["estado"] == "pendiente"
        conciliacion.resolver_coincidencia(s, UUID(segunda["id"]), "rechazada")
        assert _por_fecha(s, importacion)["2026-11-24"]["estado"] == "rechazada"
        # Con el negocio anulado vuelven los valores del primer rechazo, que sigue vigente.
        s.repo("registro").anular("negocio", nuevo["id"], "prueba de anulación")
        assert _por_fecha(s, importacion)["2026-11-24"]["estado"] == "rechazada"
    with datos.sesion(personas["admin_a"]) as s:
        assert len([h for h in auditoria.consultar(s) if h["accion"] == "coincidencia.resolver"]) == 2
