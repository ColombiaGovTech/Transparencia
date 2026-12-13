import hashlib
import hmac
import struct
import uuid

import pytest

from app.nucleo import configuracion, seudonimo
from app.nucleo.seudonimo import CifradoInvalido, DocumentoInvalido


def _llave_hmac(version: int = 1) -> bytes:
    return configuracion.llaves("seudonimo")[1][version]


def test_el_seudonimo_es_hmac_sha256_sobre_tipo_y_numero_normalizados():
    # Cálculo independiente con la biblioteca estándar, sin reutilizar el código probado.
    esperado = hmac.new(
        _llave_hmac(), b"traza/documento\x1fCC\x1f1234567", hashlib.sha256
    ).digest()
    valor, version = seudonimo.seudonimo_documento("cc", "1.234.567")
    assert valor == esperado
    assert version == 1
    assert len(valor) == 32


def test_es_determinista_y_distingue_tipo_y_numero():
    a, _ = seudonimo.seudonimo_documento("CC", "1234567")
    assert seudonimo.seudonimo_documento("CC", "1234567")[0] == a
    assert seudonimo.seudonimo_documento("CE", "1234567")[0] != a
    assert seudonimo.seudonimo_documento("CC", "1234568")[0] != a


@pytest.mark.parametrize("variante", ["1.234.567", " 1234567 ", "1-234-567", "001234567", "1 234 567"])
def test_normaliza_separadores_y_ceros_a_la_izquierda(variante):
    base, _ = seudonimo.seudonimo_documento("CC", "1234567")
    assert seudonimo.seudonimo_documento("CC", variante)[0] == base


def test_el_pasaporte_alfanumerico_se_pasa_a_mayusculas():
    assert (
        seudonimo.seudonimo_documento("PA", "ab123456")[0]
        == seudonimo.seudonimo_documento("pa", "AB-123456")[0]
    )


@pytest.mark.parametrize("tipo,numero", [("", "123456"), ("C", "123456"), ("CC", ""), ("CC", "12"), ("CC", "12$456")])
def test_rechaza_documentos_invalidos(tipo, numero):
    with pytest.raises(DocumentoInvalido):
        seudonimo.seudonimo_documento(tipo, numero)


def test_el_seudonimo_cambia_con_la_version_de_la_llave(escribir_config):
    import base64
    import os

    cfg = {
        "seudonimo": {"version_activa": 2, "llaves": {
            "1": base64.b64encode(os.urandom(32)).decode(),
            "2": base64.b64encode(os.urandom(32)).decode(),
        }},
    }
    from .conftest import config_de_prueba

    config = config_de_prueba()
    config["seguridad"]["seudonimo"] = cfg["seudonimo"]
    escribir_config(config)

    v1, ver1 = seudonimo.seudonimo_documento("CC", "1234567", version=1)
    v2, ver2 = seudonimo.seudonimo_documento("CC", "1234567")
    assert (ver1, ver2) == (1, 2)
    assert v1 != v2
    assert [v for _, v in seudonimo.seudonimos_candidatos("CC", "1234567")] == [1, 2]
    with pytest.raises(configuracion.ConfigInvalida):
        seudonimo.seudonimo_documento("CC", "1234567", version=9)


def test_cifrado_ida_y_vuelta():
    fila = uuid.uuid4()
    blob = seudonimo.cifrar_campo("3001234567", tabla="beneficiario", campo="contacto", id_fila=fila)
    assert b"3001234567" not in blob
    assert seudonimo.descifrar_campo(blob, tabla="beneficiario", campo="contacto", id_fila=fila) == b"3001234567"


def test_el_texto_cifrado_lleva_formato_y_version_de_llave():
    blob = seudonimo.cifrar_campo(b"x", tabla="t", campo="c", id_fila="1")
    formato, version = struct.unpack(">BH", blob[:3])
    assert (formato, version) == (1, 1)


def test_dos_cifrados_del_mismo_valor_son_distintos():
    fila = uuid.uuid4()
    a = seudonimo.cifrar_campo(b"dato", tabla="t", campo="c", id_fila=fila)
    b = seudonimo.cifrar_campo(b"dato", tabla="t", campo="c", id_fila=fila)
    assert a != b


def test_el_cifrado_no_se_puede_mover_a_otra_fila_campo_o_tabla():
    fila = uuid.uuid4()
    blob = seudonimo.cifrar_campo(b"dato", tabla="beneficiario", campo="contacto", id_fila=fila)
    for cambio in (
        {"id_fila": uuid.uuid4()},
        {"campo": "otro"},
        {"tabla": "negocio"},
    ):
        argumentos = {"tabla": "beneficiario", "campo": "contacto", "id_fila": fila} | cambio
        with pytest.raises(CifradoInvalido):
            seudonimo.descifrar_campo(blob, **argumentos)


def test_un_texto_alterado_no_descifra():
    fila = uuid.uuid4()
    blob = bytearray(seudonimo.cifrar_campo(b"dato", tabla="t", campo="c", id_fila=fila))
    blob[-1] ^= 0x01
    with pytest.raises(CifradoInvalido):
        seudonimo.descifrar_campo(bytes(blob), tabla="t", campo="c", id_fila=fila)
    with pytest.raises(CifradoInvalido):
        seudonimo.descifrar_campo(b"corto", tabla="t", campo="c", id_fila=fila)
