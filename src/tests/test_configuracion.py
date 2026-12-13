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


@pytest.mark.parametrize("backend", ["postgres", "json"])
def test_sesion_simulada_se_rechaza_en_production_con_cualquier_backend(backend):
    cfg = config_de_prueba(environment="production", datos__backend=backend)
    with pytest.raises(ConfigInvalida) as err:
        validar(cfg)
    assert any("sesion_simulada" in x for x in err.value.invalidas)


@pytest.mark.parametrize("entorno", ["produccion", "prod", "demo", "Production"])
def test_sesion_simulada_se_rechaza_en_un_entorno_desconocido(entorno):
    cfg = config_de_prueba(environment=entorno)
    with pytest.raises(ConfigInvalida):
        validar(cfg)


@pytest.mark.parametrize("entorno", ["local", "test", "staging"])
def test_sesion_simulada_se_admite_en_entornos_ficticios(entorno):
    validar(config_de_prueba(environment=entorno))


def test_aunque_se_salte_la_validacion_la_sesion_simulada_no_vale_en_production(escribir_config):
    escribir_config(environment="production")  # sin validar: el accesor tiene su propio cerrojo
    assert configuracion.sesion_simulada() is False


@pytest.mark.parametrize("bloque", ["indice_ciego", "sesion"])
def test_las_llaves_de_indice_ciego_y_sesion_son_obligatorias(bloque):
    cfg = config_de_prueba()
    del cfg["seguridad"][bloque]
    with pytest.raises(ConfigInvalida) as err:
        validar(cfg)
    assert f"seguridad.{bloque}.llaves" in err.value.faltantes


@pytest.mark.parametrize("clave,valor", [
    ("intentos_maximos", 0), ("bloqueo_minutos", "15"), ("scrypt_n", 2**30), ("otra", 1),
    ("duracion_sesion_horas", True),
])
def test_los_parametros_de_acceso_se_validan(clave, valor):
    cfg = config_de_prueba()
    cfg["seguridad"]["acceso"][clave] = valor
    with pytest.raises(ConfigInvalida) as err:
        validar(cfg)
    assert f"seguridad.acceso.{clave}" in err.value.invalidas


def test_los_parametros_de_acceso_tienen_valores_por_defecto(escribir_config):
    cfg = config_de_prueba()
    del cfg["seguridad"]["acceso"]
    escribir_config(cfg)
    assert configuracion.acceso() == {
        "duracion_sesion_horas": 12, "intentos_maximos": 5, "bloqueo_minutos": 15,
        "vigencia_enlace_horas": 24, "scrypt_n": 2**17, "verificaciones_simultaneas": 2,
        "espera_verificacion_segundos": 3, "fallos_por_ip": 20, "exitos_por_ip": 30,
        "exitos_por_cuenta": 10, "fallos_globales": 500, "demora_maxima_segundos": 5,
        "ventana_limite_minutos": 15,
    }


@pytest.mark.parametrize("red,error", [
    ({"cabecera_ip_cliente": "CF-Connecting-IP"}, "red.proxies_confiables"),
    ({"cabecera_ip_cliente": "CF-Connecting-IP", "proxies_confiables": []}, "red.proxies_confiables"),
    ({"cabecera_ip_cliente": "CF-Connecting-IP", "proxies_confiables": ["no-es-una-red"]}, "red.proxies_confiables"),
    ({"cabecera_ip_cliente": "", "proxies_confiables": ["10.0.0.0/8"]}, "red.cabecera_ip_cliente"),
    ({"otra": 1}, "red"),
])
def test_la_cabecera_de_ip_exige_proxies_confiables_validos(red, error):
    cfg = config_de_prueba()
    cfg["red"] = red
    with pytest.raises(ConfigInvalida) as err:
        validar(cfg)
    assert error in err.value.faltantes + err.value.invalidas


def test_la_red_con_cloudflare_es_valida():
    cfg = config_de_prueba()
    cfg["red"] = {"cabecera_ip_cliente": "CF-Connecting-IP", "proxies_confiables": ["173.245.48.0/20", "2400:cb00::/32"]}
    validar(cfg)


def test_en_production_las_llaves_de_ejemplo_se_rechazan_tambien_con_json():
    cfg = config_de_prueba(environment="production", datos__backend="json", seguridad__sesion_simulada=False)
    cfg["seguridad"]["sesion"] = LLAVES_DE_EJEMPLO["sesion"]
    with pytest.raises(ConfigInvalida) as err:
        validar(cfg)
    assert "seguridad.sesion.llaves.1 (llave de ejemplo)" in err.value.invalidas


def test_con_datos_ficticios_las_llaves_de_ejemplo_solo_advierten(caplog):
    cfg = config_de_prueba(environment="staging", datos__backend="json")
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
