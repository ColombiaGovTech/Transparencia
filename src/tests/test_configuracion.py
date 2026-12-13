import base64
import json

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


def test_el_ejemplo_incluye_las_rutas_que_el_cd_mapea_como_secret():
    """El mapeo explícito de cd-api.yml debe apuntar a claves que el ejemplo lista."""
    ejemplo = json.loads((SRC / "appsettings.example.json").read_text(encoding="utf-8"))
    for ruta in (
        "database.url",
        "seguridad.seudonimo.llaves.1",
        "seguridad.cifrado.llaves.1",
        "seguridad.indice_ciego.llaves.1",
        "seguridad.sesion.llaves.1",
    ):
        assert configuracion._obtener(ejemplo, ruta) is not None, ruta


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
    ("duracion_sesion_horas", True), ("vigencia_concesion_dias", 0), ("vigencia_concesion_dias", 366),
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
        "vigencia_enlace_horas": 24, "vigencia_concesion_dias": 30, "scrypt_n": 2**17, "verificaciones_simultaneas": 2,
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


# ------------------------------------------------------------------ seccion()

def test_seccion_devuelve_el_bloque_de_primer_nivel(escribir_config):
    escribir_config(conversacion__voz__region="eastus2", conversacion__extraccion__modelo="m-1")
    assert configuracion.seccion("conversacion") == {
        "voz": {"region": "eastus2"},
        "extraccion": {"modelo": "m-1"},
    }


def test_seccion_lee_la_configuracion_ya_cargada(monkeypatch):
    # No abre el archivo por su cuenta: usa la carga y la caché de app.config.
    monkeypatch.setattr(configuracion, "get_config", lambda: {"x": {"a": 1}})
    assert configuracion.seccion("x") == {"a": 1}


@pytest.mark.parametrize("nombre", ["no_existe", "", "conversacion.voz", "seguridad.sesion"])
def test_seccion_inexistente_devuelve_un_dict_vacio(nombre):
    # Solo cuentan los bloques de primer nivel: una ruta con puntos no baja a los anidados.
    assert configuracion.seccion(nombre) == {}


@pytest.mark.parametrize("valor", [None, "texto", 7, True, ["lista"]])
def test_seccion_que_no_es_un_objeto_devuelve_un_dict_vacio(escribir_config, valor):
    escribir_config(otra=valor)
    assert configuracion.seccion("otra") == {}


def test_la_copia_de_seccion_no_permite_mutar_la_configuracion_cargada(escribir_config):
    escribir_config(conversacion__voz__llave="EJEMPLO-INSEGURO-1", conversacion__voz__lista=["a"])
    original = json.loads(json.dumps(configuracion.get_config()["conversacion"]))

    copia = configuracion.seccion("conversacion")
    copia["voz"]["llave"] = "otra"
    copia["voz"]["lista"].append("b")
    copia["extraccion"] = {"llave": "nueva"}
    copia.clear()

    assert configuracion.get_config()["conversacion"] == original
    assert configuracion.seccion("conversacion") == original
    # Dos lecturas seguidas devuelven objetos distintos: ningún módulo ve lo que cambió otro.
    assert configuracion.seccion("conversacion") is not configuracion.seccion("conversacion")


def test_la_copia_de_seccion_no_altera_los_valores_por_defecto(escribir_config):
    # Un archivo sin "features" hereda el bloque por defecto, que vive en app.config.
    from app import config

    cfg = config_de_prueba()
    del cfg["features"]
    escribir_config(cfg)
    assert configuracion.seccion("features") == {"debug": True}
    configuracion.seccion("features")["debug"] = "alterado"
    assert config._DEFAULT_CONFIG["features"] == {"debug": True}
    assert configuracion.seccion("features") == {"debug": True}


def test_seccion_no_registra_ni_imprime_valores(escribir_config, caplog, capsys):
    secreto = "EJEMPLO-INSEGURO-valor-que-no-debe-salir"
    escribir_config(conversacion__extraccion__llave=secreto)
    with caplog.at_level("DEBUG"):
        configuracion.seccion("conversacion")
    salida = capsys.readouterr()
    assert secreto not in caplog.text
    assert secreto not in salida.out and secreto not in salida.err


def test_el_bloque_conversacion_del_ejemplo_viene_apagado():
    ejemplo = json.loads((SRC / "appsettings.example.json").read_text(encoding="utf-8"))
    bloque = ejemplo["conversacion"]
    # ADR 0005: voz con Azure AI Speech en eastus2 y es-CO; ADR 0011: inferencia en Estados Unidos.
    assert bloque["voz"]["region"] == "eastus2" and bloque["voz"]["localizacion"] == "es-CO"
    assert bloque["extraccion"]["region"] == "us"
    for capacidad in ("voz", "extraccion"):
        assert bloque[capacidad]["proveedor"] and bloque[capacidad]["pais"]
        # Sin llave real la capacidad queda apagada (ADR 0003, punto 6).
        llave = bloque[capacidad]["llave"]
        assert llave == "" or llave.startswith("EJEMPLO-INSEGURO")


@pytest.mark.parametrize("entorno", ["staging", "production"])
def test_el_bloque_conversacion_del_ejemplo_no_exige_nada_en_staging_ni_production(entorno):
    ejemplo = json.loads((SRC / "appsettings.example.json").read_text(encoding="utf-8"))
    cfg = config_de_prueba(environment=entorno, seguridad__sesion_simulada=False)
    cfg["conversacion"] = ejemplo["conversacion"]
    validar(cfg)  # no lanza: el bloque no se valida ni se exige todavía


def test_sin_el_bloque_conversacion_el_arranque_sigue_siendo_valido():
    cfg = config_de_prueba(environment="production", seguridad__sesion_simulada=False)
    assert "conversacion" not in cfg
    validar(cfg)
