"""Registro de esquema y políticas: coherencia interna y normalización de valores."""

from datetime import datetime, timezone

import pytest

from app.nucleo.datos import esquema, politicas
from app.nucleo.datos.protocolo import ValorInvalido
from app.nucleo.modulos import MODULOS


def test_cada_tabla_tiene_dueno_politica_y_columnas_coherentes():
    assert set(politicas.POLITICAS) == set(esquema.TABLAS)
    for nombre, t in esquema.TABLAS.items():
        assert t.modulo in MODULOS, nombre
        assert t.pk in t.nombres
        assert t.archivo.endswith(".json")
        assert {"creado_en", "anulado_en", "anulado_por", "anulado_motivo"} <= set(t.nombres), nombre
        for col in t.columnas:
            assert col.referencia is None or col.referencia in esquema.TABLAS
        assert len(set(t.nombres)) == len(t.nombres)


def test_las_tablas_se_declaran_despues_de_las_que_referencian():
    vistas: set[str] = set()
    for nombre, t in esquema.TABLAS.items():
        for col in t.columnas:
            assert col.referencia is None or col.referencia in vistas, f"{nombre}.{col.nombre} -> {col.referencia}"
        vistas.add(nombre)


def test_los_archivos_json_no_se_repiten():
    archivos = [t.archivo for t in esquema.TABLAS.values()]
    assert len(set(archivos)) == len(archivos) == len(esquema.TABLAS)


def test_los_sensibles_son_el_seudonimo_la_version_el_contacto_y_el_indice_del_telefono():
    assert set(esquema.tabla("beneficiario").sensibles) == {
        "seudonimo_documento", "version_llave", "contacto_cifrado",
        "telefono_indice_ciego", "telefono_version_indice", "numero_solicitud",
    }
    assert set(esquema.tabla("registro_ayuda").sensibles) == {"seudonimo_documento", "version_llave", "contacto_cifrado"}
    assert esquema.tabla("negocio").sensibles == ()


@pytest.mark.parametrize("bueno", ["36eede0e-dfa0-5005-a749-69069c3c2225", "36EEDE0E-DFA0-5005-A749-69069C3C2225"])
def test_uuid_se_canoniza_en_minusculas(bueno):
    assert esquema.normalizar_uuid(bueno) == "36eede0e-dfa0-5005-a749-69069c3c2225"


@pytest.mark.parametrize("malo", ["", "123", None, 7, "36eede0e-dfa0-5005-a749"])
def test_uuid_invalido(malo):
    with pytest.raises(ValorInvalido):
        esquema.normalizar_uuid(malo)


def test_los_instantes_exigen_zona_y_se_guardan_en_utc():
    asumido = datetime(2026, 12, 12, 7, 0, tzinfo=timezone.utc).astimezone()
    assert esquema.normalizar_instante(asumido) == "2026-12-12T07:00:00+00:00"
    assert esquema.normalizar_instante("2026-12-12T02:00:00-05:00") == "2026-12-12T07:00:00+00:00"
    assert esquema.normalizar_instante("2026-12-12T07:00:00Z") == "2026-12-12T07:00:00+00:00"
    for malo in ("2026-12-12T07:00:00", datetime(2026, 12, 12), "ayer", 5):
        with pytest.raises(ValorInvalido):
            esquema.normalizar_instante(malo)


def test_las_fechas_no_aceptan_hora():
    assert esquema.normalizar_fecha("2026-12-20") == "2026-12-20"
    with pytest.raises(ValorInvalido):
        esquema.normalizar_fecha(datetime(2026, 12, 20, 10, 0))
    with pytest.raises(ValorInvalido):
        esquema.normalizar_fecha("20/12/2026")


def test_los_binarios_van_en_base64_con_su_longitud():
    assert esquema.a_base64(b"\x00\x01") == "AAE="
    assert esquema.a_base64("AAE=") == "AAE="
    assert esquema.a_base64(bytes(32), 32)
    for malo, largo in ((b"corto", 32), ("no es base64!", None), (12, None)):
        with pytest.raises(ValorInvalido):
            esquema.a_base64(malo, largo)


def test_las_geometrias_se_redondean_a_seis_decimales_y_exigen_su_tipo():
    punto = esquema.normalizar_geometria({"type": "Point", "coordinates": [-76.53200001, 3.45160009]}, "punto")
    assert punto == {"type": "Point", "coordinates": [-76.532, 3.4516]}
    with pytest.raises(ValorInvalido):
        esquema.normalizar_geometria({"type": "Point", "coordinates": [1, 2]}, "poligono")
    with pytest.raises(ValorInvalido):
        esquema.normalizar_geometria({"type": "Point", "coordinates": ["a", "b"]}, "punto")
    with pytest.raises(ValorInvalido):
        esquema.normalizar_geometria("POINT(1 2)", "punto")


def test_los_enteros_y_flotantes_se_validan_con_sus_limites():
    ayuda = esquema.tabla("registro_ayuda").por_nombre
    assert esquema.normalizar_valor(ayuda["certeza"], 1) == 1.0
    for columna, malo in (("certeza", 1.5), ("certeza", -0.1), ("certeza", True), ("monto_cop", -1),
                          ("monto_cop", 1.5), ("monto_cop", True), ("monto_cop", "10")):
        with pytest.raises(ValorInvalido):
            esquema.normalizar_valor(ayuda[columna], malo)


def test_la_anulacion_va_completa_o_no_va():
    t = esquema.tabla("organizacion")
    base = {"id": "36eede0e-dfa0-5005-a749-69069c3c2225", "nombre": "X (FICTICIO)", "tipo": "alcaldia",
            "creado_en": "2026-12-12T12:00:00+00:00", "anulado_en": None, "anulado_por": None, "anulado_motivo": None}
    esquema.verificar_chequeos(t, base)
    with pytest.raises(ValorInvalido, match="van juntos"):
        esquema.verificar_chequeos(t, {**base, "anulado_en": "2026-12-12T12:00:00+00:00"})
