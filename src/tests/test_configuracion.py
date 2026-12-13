import base64
import json
from pathlib import Path

import pytest

from app.nucleo import configuracion
from app.nucleo.configuracion import ConfigInvalida, validar

from .conftest import SRC, config_de_prueba


def test_la_configuracion_de_prueba_es_valida():
    validar(config_de_prueba())


def test_el_archivo_de_ejemplo_es_valido_y_completo():
    ejemplo = json.loads((SRC / "appsettings.example.json").read_text(encoding="utf-8"))
    validar(ejemplo)
    assert ejemplo["datos"]["backend"] == "json"


def test_sin_archivo_la_app_arranca_con_los_valores_locales(monkeypatch, tmp_path):
    monkeypatch.delenv("APPSETTINGS_PATH", raising=False)
    from app import config

    monkeypatch.setattr(config, "settings_path", lambda: tmp_path / "no-existe.json")
    validar(config.get_config())


def test_las_claves_faltantes_se_nombran_sin_valores():
    cfg = config_de_prueba()
    del cfg["seguridad"]["cifrado"]
    cfg["seguridad"]["seudonimo"]["llaves"] = {}
    with pytest.raises(ConfigInvalida) as err:
        validar(cfg)
    texto = str(err.value)
    assert "seguridad.cifrado.version_activa" in texto
    assert "seguridad.cifrado.llaves" in texto
    assert "seguridad.seudonimo.llaves" in texto
    assert "seguridad.sesion_simulada" not in texto
    assert err.value.faltantes


def test_el_mensaje_nunca_contiene_el_valor_de_una_llave():
    cfg = config_de_prueba()
    secreto = "esto-no-es-base64-y-es-un-secreto"
    cfg["seguridad"]["cifrado"]["llaves"]["1"] = secreto
    with pytest.raises(ConfigInvalida) as err:
        validar(cfg)
    assert secreto not in str(err.value)
    assert "seguridad.cifrado.llaves.1" in str(err.value)


def test_la_llave_de_cifrado_debe_medir_32_bytes():
    cfg = config_de_prueba()
    cfg["seguridad"]["cifrado"]["llaves"]["1"] = base64.b64encode(b"x" * 16).decode()
    with pytest.raises(ConfigInvalida):
        validar(cfg)


def test_la_version_activa_debe_tener_su_llave():
    cfg = config_de_prueba()
    cfg["seguridad"]["seudonimo"]["version_activa"] = 2
    with pytest.raises(ConfigInvalida) as err:
        validar(cfg)
    assert "seguridad.seudonimo.llaves.2" in err.value.faltantes


def test_backend_postgres_exige_la_url_de_la_base():
    cfg = config_de_prueba(datos__backend="postgres")
    del cfg["database"]["url"]
    with pytest.raises(ConfigInvalida) as err:
        validar(cfg)
    assert err.value.faltantes == ["database.url"]


def test_backend_desconocido_se_rechaza():
    with pytest.raises(ConfigInvalida):
        validar(config_de_prueba(datos__backend="mongo"))


def test_persistir_json_exige_la_ruta_del_estado():
    with pytest.raises(ConfigInvalida) as err:
        validar(config_de_prueba(datos__json_persistir=True))
    assert "datos.json_ruta_estado" in err.value.faltantes


LLAVES_DE_EJEMPLO = json.loads((SRC / "appsettings.example.json").read_text(encoding="utf-8"))["seguridad"]


def test_llaves_de_ejemplo_se_rechazan_con_datos_reales():
    cfg = config_de_prueba(environment="production", datos__backend="postgres", seguridad__sesion_simulada=False)
    cfg["seguridad"]["seudonimo"] = LLAVES_DE_EJEMPLO["seudonimo"]
    with pytest.raises(ConfigInvalida) as err:
        validar(cfg)
    assert any("llave de ejemplo" in x for x in err.value.invalidas)


def test_sesion_simulada_se_rechaza_con_datos_reales():
    cfg = config_de_prueba(environment="production", datos__backend="postgres")
    with pytest.raises(ConfigInvalida) as err:
        validar(cfg)
    assert any("sesion_simulada" in x for x in err.value.invalidas)


def test_con_datos_ficticios_las_llaves_de_ejemplo_solo_advierten(caplog):
    cfg = config_de_prueba(environment="production", datos__backend="json")
    cfg["seguridad"]["cifrado"] = LLAVES_DE_EJEMPLO["cifrado"]
    with caplog.at_level("WARNING", logger="traza.configuracion"):
        validar(cfg)
    assert "llaves de ejemplo" in caplog.text


def test_accesores_leen_la_configuracion_activa():
    assert configuracion.backend_datos() == "json"
    activa, todas = configuracion.llaves("cifrado")
    assert activa == 1 and len(todas[1]) == 32
    assert configuracion.entorno() == "test"


def test_cambiar_de_archivo_con_la_misma_fecha_no_confunde_la_cache(escribir_config):
    primera = escribir_config(environment="uno")
    segunda = escribir_config(environment="dos")
    import os

    os.utime(primera, (1_800_000_000, 1_800_000_000))
    os.utime(segunda, (1_800_000_000, 1_800_000_000))
    assert configuracion.entorno() == "dos"
