"""Reglas y hash de las claves de acceso, e índice ciego del teléfono y el correo."""

from __future__ import annotations

import pytest

from app.nucleo import credenciales, seudonimo
from app.nucleo.credenciales import ClaveInvalida

from .conftest import config_de_prueba, llave_aleatoria


@pytest.mark.parametrize("clave", ["000000", "999999", "123456", "654321", "345678", "987654"])
def test_la_clave_del_comerciante_no_admite_iguales_ni_seguidos(clave):
    """CL-9."""
    with pytest.raises(ClaveInvalida):
        credenciales.validar_clave_comerciante(clave)


@pytest.mark.parametrize("clave", ["12345", "1234567", "12a456", " 24681", "", "２４６８１３"])
def test_la_clave_del_comerciante_son_seis_digitos(clave):
    with pytest.raises(ClaveInvalida):
        credenciales.validar_clave_comerciante(clave)


@pytest.mark.parametrize("clave", ["246813", "135790", "112233", "123457", "909090"])
def test_claves_validas_del_comerciante(clave):
    assert credenciales.validar_clave_comerciante(clave) == clave


def test_la_contrasena_tiene_al_menos_12_caracteres():
    with pytest.raises(ClaveInvalida):
        credenciales.validar_contrasena("once-letras")
    assert credenciales.validar_contrasena("doce-letras!")
    with pytest.raises(ClaveInvalida):
        credenciales.validar_contrasena("x" * 257)


def test_el_hash_verifica_y_no_contiene_la_clave():
    guardado = credenciales.hash_clave("246813")
    assert guardado.startswith("scrypt$v1$1$1024$8$1$") and "246813" not in guardado
    assert credenciales.verificar_clave("246813", guardado)
    assert not credenciales.verificar_clave("246814", guardado)
    assert credenciales.hash_clave("246813") != guardado, "cada hash lleva su propia sal"


@pytest.mark.parametrize("guardado", ["", "x", "scrypt$v1$1$1024$8$1$@@$@@", "bcrypt$2b$...", "scrypt$v1$9$1024$8$1$AA==$AA=="])
def test_un_hash_ilegible_es_un_no_y_nunca_un_error(guardado):
    assert credenciales.verificar_clave("246813", guardado) is False


def test_sin_la_llave_de_sesion_el_hash_no_sirve(escribir_config):
    """La pimienta: con otra llave (una copia de la base sin la configuración) no verifica."""
    guardado = credenciales.hash_clave("246813")
    otra = config_de_prueba()
    otra["seguridad"]["sesion"]["llaves"]["1"] = llave_aleatoria(32)
    escribir_config(otra)
    assert not credenciales.verificar_clave("246813", guardado)


def test_el_hash_sobrevive_a_la_rotacion_de_la_llave_de_sesion(escribir_config):
    guardado = credenciales.hash_clave("246813")
    rotada = config_de_prueba()
    import json
    from app.config import settings_path

    actual = json.loads(settings_path().read_text())
    rotada["seguridad"]["sesion"] = {"version_activa": 2, "llaves": {
        "1": actual["seguridad"]["sesion"]["llaves"]["1"], "2": llave_aleatoria(32)}}
    escribir_config(rotada)
    assert credenciales.verificar_clave("246813", guardado)
    assert credenciales.hash_clave("246813").startswith("scrypt$v1$2$")


# ---------------------------------------------------------------- índice ciego

@pytest.mark.parametrize("variante", ["3990000001", "+57 399 000 0001", "57-399-000-0001", "(399) 000.0001"])
def test_el_telefono_se_normaliza_antes_del_indice(variante):
    assert seudonimo.indice_ciego("telefono", variante) == seudonimo.indice_ciego("telefono", "3990000001")


def test_el_correo_se_normaliza_antes_del_indice():
    assert seudonimo.indice_ciego("correo", "  Admin@Ficticio.TEST ") == seudonimo.indice_ciego("correo", "admin@ficticio.test")


@pytest.mark.parametrize("tipo,valor", [("telefono", "12"), ("telefono", "abc"), ("correo", "sin-arroba"), ("correo", "a@b")])
def test_identificadores_malformados_se_rechazan(tipo, valor):
    with pytest.raises(seudonimo.ContactoInvalido):
        seudonimo.indice_ciego(tipo, valor)


def test_el_indice_ciego_usa_una_llave_distinta_de_la_del_documento(escribir_config):
    """CA-17: cambiar la llave del documento no cambia el índice, y al revés."""
    antes_indice, _ = seudonimo.indice_ciego("telefono", "3990000001")
    antes_doc, _ = seudonimo.seudonimo_documento("CC", "3990000001")
    import json
    from app.config import settings_path

    cfg = json.loads(settings_path().read_text())
    cfg["seguridad"]["seudonimo"]["llaves"]["1"] = llave_aleatoria(32)
    escribir_config(cfg)
    assert seudonimo.indice_ciego("telefono", "3990000001")[0] == antes_indice
    assert seudonimo.seudonimo_documento("CC", "3990000001")[0] != antes_doc
    assert antes_indice != antes_doc


def test_el_indice_ciego_distingue_telefono_de_correo():
    assert seudonimo.indice_ciego("telefono", "3990000001")[0] != seudonimo.indice_ciego("correo", "3990000001@x.test")[0]
