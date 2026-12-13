"""Los datos simulados: ficticios, completos y con el esquema del SQL."""

import base64
import json
import re
from pathlib import Path

import pytest

from app.nucleo import seudonimo
from app.nucleo.datos import esquema
from app.nucleo.datos.semilla import DIR_SEMILLA, ErrorDeSemilla, leer_semilla

from .conftest import SRC


# La semilla no concede nada a propósito: por defecto ninguna entidad lee el padrón de otra (CA-2).
VACIAS_A_PROPOSITO = {"concesion"}


def test_hay_un_archivo_por_tabla_con_exactamente_sus_columnas():
    for t in esquema.TABLAS.values():
        doc = json.loads((DIR_SEMILLA / t.archivo).read_text(encoding="utf-8"))
        assert doc["tabla"] == t.nombre
        assert doc["filas"] or t.nombre in VACIAS_A_PROPOSITO, f"{t.archivo} no trae filas"
        for fila in doc["filas"]:
            assert set(fila) == set(t.nombres), t.archivo


def test_todos_los_archivos_se_declaran_ficticios():
    for t in esquema.TABLAS.values():
        doc = json.loads((DIR_SEMILLA / t.archivo).read_text(encoding="utf-8"))
        if t.publica:  # catálogo de datos públicos con fuente por fila (ADR 0016)
            assert doc["ficticio"] is False and doc["publico"] is True and doc["aviso"]
            continue
        assert doc["ficticio"] is True
        assert "FICTICIOS" in doc["aviso"]


def test_no_hay_documentos_ni_telefonos_en_claro():
    for t in esquema.TABLAS.values():
        texto = (DIR_SEMILLA / t.archivo).read_text(encoding="utf-8")
        assert not re.search(r"\b3\d{9}\b", texto), f"{t.archivo}: parece un teléfono en claro"
        assert not re.search(r"\b1000000\d{3}\b", texto), f"{t.archivo}: parece un documento en claro"
        assert '"telefono"' not in texto


def test_los_nombres_de_personas_y_negocios_llevan_la_marca_ficticio():
    semilla = leer_semilla()
    for tabla, columna in (
        ("organizacion", "nombre"), ("usuario_organizacion", "nombre_visible"),
        ("negocio", "nombre"), ("programa", "nombre"), ("jornada", "nombre"),
    ):
        for fila in semilla[tabla]:
            assert "FICTICI" in fila[columna].upper(), (tabla, fila[columna])


def test_la_alcaldia_tiene_un_veedor_de_consulta():
    semilla = leer_semilla()
    alcaldia = next(f["id"] for f in semilla["organizacion"] if f["nombre"].startswith("Alcaldía"))
    veedores = [f for f in semilla["usuario_organizacion"] if f["rol"] == "consulta" and f["anulado_en"] is None]
    assert [(v["nombre_visible"], v["organizacion_id"]) for v in veedores] == [("Veedor Alcaldía (FICTICIO)", alcaldia)]


def test_el_seudonimo_y_el_contacto_se_verifican_con_las_llaves_de_ejemplo(monkeypatch):
    monkeypatch.setenv("APPSETTINGS_PATH", str(SRC / "appsettings.example.json"))
    semilla = leer_semilla()
    juan, otro = semilla["beneficiario"][0], semilla["beneficiario"][1]
    esperado, version = seudonimo.seudonimo_documento("CC", "1000000001")
    assert base64.b64decode(juan["seudonimo_documento"]) == esperado
    assert juan["version_llave"] == version
    contacto = seudonimo.descifrar_campo(
        base64.b64decode(juan["contacto_cifrado"]),
        tabla="beneficiario", campo="contacto_cifrado", id_fila=juan["id"],
    )
    assert json.loads(contacto)["telefono"] == "3000000001"
    # El contacto cifrado de un beneficiario no se descifra como si fuera de otro.
    with pytest.raises(seudonimo.CifradoInvalido):
        seudonimo.descifrar_campo(
            base64.b64decode(juan["contacto_cifrado"]),
            tabla="beneficiario", campo="contacto_cifrado", id_fila=otro["id"],
        )


def test_el_mismo_documento_aparece_en_dos_organizaciones_para_la_conciliacion():
    semilla = leer_semilla()
    juan = semilla["beneficiario"][0]
    en_registros = [r for r in semilla["registro_ayuda"] if r["seudonimo_documento"] == juan["seudonimo_documento"]]
    assert len(en_registros) == 1
    assert en_registros[0]["organizacion_id"] != juan["organizacion_id"]


# Caja de cada ciudad en grados (lon mínima, lon máxima, lat mínima, lat máxima).
CAJAS = {"Cali": (-76.6, -76.4, 3.3, 3.6), "Pereira": (-75.8, -75.6, 4.7, 4.9), "Manizales": (-75.6, -75.4, 5.0, 5.1)}


def test_las_zonas_son_hexagonos_cerrados_dentro_de_su_ciudad():
    zonas = leer_semilla()["zona"]
    assert {z["ciudad"] for z in zonas} == set(CAJAS)
    for zona in zonas:
        anillo = zona["geom"]["coordinates"][0]
        assert len(anillo) == 7 and anillo[0] == anillo[-1]
        lon, lat = anillo[0]
        lon_min, lon_max, lat_min, lat_max = CAJAS[zona["ciudad"]]
        assert lon_min < lon < lon_max and lat_min < lat < lat_max


def _copiar(tmp_path: Path, nombre: str = "semilla") -> Path:
    destino = tmp_path / nombre
    destino.mkdir()
    for archivo in DIR_SEMILLA.glob("*.json"):
        (destino / archivo.name).write_text(archivo.read_text(encoding="utf-8"), encoding="utf-8")
    return destino


def _editar(directorio: Path, archivo: str, cambio) -> None:
    ruta = directorio / archivo
    doc = json.loads(ruta.read_text(encoding="utf-8"))
    cambio(doc)
    ruta.write_text(json.dumps(doc), encoding="utf-8")


def test_la_semilla_rechaza_una_columna_de_mas(tmp_path):
    d = _copiar(tmp_path)
    _editar(d, "organizaciones.json", lambda doc: doc["filas"][0].update(telefono="3000000000"))
    with pytest.raises(ErrorDeSemilla, match="columnas deben ser exactamente"):
        leer_semilla(d)


def test_la_semilla_rechaza_una_columna_de_menos(tmp_path):
    d = _copiar(tmp_path)
    _editar(d, "organizaciones.json", lambda doc: doc["filas"][0].pop("tipo"))
    with pytest.raises(ErrorDeSemilla):
        leer_semilla(d)


def test_la_semilla_rechaza_un_archivo_que_no_se_declara_ficticio(tmp_path):
    d = _copiar(tmp_path)
    _editar(d, "zonas.json", lambda doc: doc.update(ficticio=False))
    with pytest.raises(ErrorDeSemilla, match="ficticio"):
        leer_semilla(d)


def test_la_semilla_rechaza_una_referencia_rota(tmp_path):
    d = _copiar(tmp_path)
    _editar(d, "negocios.json", lambda doc: doc["filas"][0].update(beneficiario_id="00000000-0000-4000-8000-000000000000"))
    with pytest.raises(ErrorDeSemilla, match="no existe en beneficiario"):
        leer_semilla(d)


def test_la_semilla_rechaza_un_valor_fuera_del_esquema(tmp_path):
    d = _copiar(tmp_path)
    _editar(d, "entregas.json", lambda doc: doc["filas"][0].update(estado="entregada_y_listo"))
    with pytest.raises(ErrorDeSemilla):
        leer_semilla(d)


def test_la_semilla_rechaza_un_archivo_faltante(tmp_path):
    d = _copiar(tmp_path)
    (d / "entregas.json").rename(d / "otra_cosa.json")
    with pytest.raises(ErrorDeSemilla, match="Falta el archivo"):
        leer_semilla(d)
