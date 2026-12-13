"""Pruebas del motor de conciliación del #16: similitud, puntaje, bandas y cruce (ADR 0006).

Datos ficticios. El motor no usa red ni modelo: ninguna prueba necesita proveedor externo (CA-14).
"""

from __future__ import annotations

import socket
from dataclasses import replace

import pytest

from app.modulos.conciliacion.motor import (
    ACCION_MANTENER_SEPARADOS,
    ACCION_PROPONER_VINCULACION,
    ACCION_REVISION_HUMANA,
    BANDA_BAJA,
    BANDA_MEDIA,
    BANDA_MUY_ALTA,
    CAMPO_DIRECCION,
    CAMPO_NEGOCIO,
    CAMPO_TELEFONO_Y_LOCAL,
    CAMPO_UBICACION,
    CLASE_POSIBLE_COMPLEMENTO,
    CLASE_POSIBLE_DUPLICADO,
    Pesos,
    RegistroComparable,
    Umbrales,
    banda_de,
    clase_de_cruce,
    comparar,
    conciliar,
    pares_candidatos,
)
from app.modulos.conciliacion.similitud import (
    normalizar_direccion,
    normalizar_texto,
    similitud_indel,
    similitud_token_sort,
)
from app.nucleo import seudonimo

# --- CONSTANTS ------------------------------------------------------------

ENTIDAD_A = "org-a"
ENTIDAD_B = "org-b"
# Two points in Cali (fictitious): about 40 m and about 2 km apart from the base point.
PUNTO_BASE = (3.451600, -76.532000)
PUNTO_A_40_M = (3.451960, -76.532000)
PUNTO_A_2_KM = (3.469600, -76.532000)


# --- HELPERS --------------------------------------------------------------

# Fictitious record in Cali for entity A; any field can be overridden.
def _registro(id: str, **campos: object) -> RegistroComparable:
    base: dict[str, object] = {"id": id, "organizacion_id": ENTIDAD_A, "ciudad": "Cali"}
    return RegistroComparable(**{**base, **campos})  # type: ignore[arg-type]


# Document pseudonym, as stored: HMAC over type and number, never the number itself.
def _documento(tipo: str, numero: str) -> bytes:
    return seudonimo.seudonimo_documento(tipo, numero)[0]


# Phone blind index, as stored: HMAC over the normalized number.
def _telefono(texto: str) -> bytes:
    return seudonimo.indice_ciego("telefono", texto)[0]


# --- SIMILARITY -----------------------------------------------------------

# The Indel and token-sort values match rapidfuzz's definitions on hand-computed cases.
def test_la_similitud_reproduce_la_metrica_de_rapidfuzz() -> None:
    assert similitud_indel("abc", "abd") == pytest.approx(4 / 6)
    assert similitud_indel("", "") == 1.0
    assert similitud_token_sort("sol el", "el sol") == 1.0
    # "el panaderia sol" (16) vs "panaderia" (9), common subsequence of 9: 18 / 25.
    assert similitud_token_sort("panaderia", "panaderia el sol") == pytest.approx(18 / 25)


# CA-3: case, accents, punctuation and spaces do not change the business name comparison.
def test_nombres_que_solo_difieren_en_forma_puntuan_como_identicos() -> None:
    assert normalizar_texto("Panadería La 5ta") == normalizar_texto("PANADERIA  LA 5TA.")
    iguales = comparar(_registro("1", nombre_negocio="Panadería La 5ta"), _registro("2", nombre_negocio="Panadería La 5ta"))
    forma = comparar(_registro("1", nombre_negocio="Panadería La 5ta"), _registro("2", nombre_negocio="PANADERIA  LA 5TA"))
    assert forma.puntaje == iguales.puntaje


# CA-4: street abbreviations are expanded, so the address compares as identical.
def test_direcciones_con_abreviaturas_puntuan_como_identicas() -> None:
    assert normalizar_direccion("Cl 5 # 10-20") == normalizar_direccion("Calle 5 No. 10 20")
    corta = comparar(_registro("1", direccion="Cl 5 Cra 10"), _registro("2", direccion="Calle 5 Carrera 10"))
    motivo = next(m for m in corta.motivos if m.campo == CAMPO_DIRECCION)
    assert motivo.similitud == 1.0


# CL-3: a name contained in another does not score as identical.
def test_un_nombre_contenido_en_otro_no_es_identico() -> None:
    resultado = comparar(_registro("1", nombre_negocio="Panadería"), _registro("2", nombre_negocio="Panadería El Sol"))
    motivo = next(m for m in resultado.motivos if m.campo == CAMPO_NEGOCIO)
    assert motivo.similitud < 1.0


# --- EXACT EVIDENCE -------------------------------------------------------

# CA-2: three spellings of the same phone produce the same blind index.
def test_tres_escrituras_del_mismo_telefono_son_el_mismo() -> None:
    assert _telefono("+57 300 000 0001") == _telefono("300-000-0001") == _telefono("3000000001")


# CA-1 and CL-2: same type and number match by pseudonym; same number with another type does not.
def test_el_documento_coincide_por_seudonimo_y_tipo() -> None:
    a = _registro("1", seudonimo_documento=_documento("CC", "1000000001"))
    assert comparar(a, _registro("2", seudonimo_documento=_documento("CC", "1000000001"))).banda == BANDA_MUY_ALTA
    otro_tipo = comparar(a, _registro("2", seudonimo_documento=_documento("CE", "1000000001")))
    assert otro_tipo.banda == BANDA_BAJA and otro_tipo.puntaje == 0.0
    assert b"1000000001" not in a.seudonimo_documento  # type: ignore[operator]


# CA-5 and CL-4: document outweighs phone, and a shared phone alone never reaches the very high band.
def test_el_documento_pesa_mas_que_el_telefono() -> None:
    por_documento = comparar(
        _registro("1", seudonimo_documento=_documento("CC", "1000000002"), nombre_negocio="Tienda Uno"),
        _registro("2", seudonimo_documento=_documento("CC", "1000000002"), nombre_negocio="Ferretería Dos"),
    )
    por_telefono = comparar(
        _registro("1", indice_telefono=_telefono("3000000002"), nombre_negocio="Tienda Uno"),
        _registro("2", indice_telefono=_telefono("3000000002"), nombre_negocio="Ferretería Dos"),
    )
    assert por_documento.puntaje > por_telefono.puntaje
    assert por_telefono.banda != BANDA_MUY_ALTA


# --- SUPPORT SIGNALS ------------------------------------------------------

# CA-17: with the same name, the pair 40 m apart scores higher and the reason shows meters, not coordinates.
def test_la_cercania_sube_el_puntaje_y_se_muestra_en_metros() -> None:
    cerca = comparar(_registro("1", nombre_negocio="Miscelánea Sol", ubicacion=PUNTO_BASE),
                     _registro("2", nombre_negocio="Miscelánea Sol", ubicacion=PUNTO_A_40_M))
    lejos = comparar(_registro("1", nombre_negocio="Miscelánea Sol", ubicacion=PUNTO_BASE),
                     _registro("2", nombre_negocio="Miscelánea Sol", ubicacion=PUNTO_A_2_KM))
    assert cerca.puntaje > lejos.puntaje
    motivo = next(m for m in cerca.motivos if m.campo == CAMPO_UBICACION)
    assert motivo.distancia_m == pytest.approx(40, abs=2)
    assert str(PUNTO_BASE[0]) not in repr(cerca.motivos)


# CA-18: the same source identifier adds only within one entity.
def test_el_identificador_de_la_fuente_solo_suma_en_la_misma_entidad() -> None:
    base = {"nombre_negocio": "Droguería Norte"}
    igual = comparar(_registro("1", identificador_fuente="R-77", **base), _registro("2", identificador_fuente="R-77", **base))
    distinto = comparar(_registro("1", identificador_fuente="R-77", **base), _registro("2", identificador_fuente="R-78", **base))
    otra_entidad = comparar(
        _registro("1", identificador_fuente="R-77", **base),
        _registro("2", identificador_fuente="R-77", organizacion_id=ENTIDAD_B, **base),
    )
    assert igual.puntaje > distinto.puntaje
    assert otra_entidad.puntaje == distinto.puntaje


# CA-19: nearby location plus same identifier, without exact evidence or name similarity, stays low.
def test_las_senales_de_apoyo_solas_no_pasan_de_la_banda_baja() -> None:
    pesos = Pesos(documento=0.99, telefono=0.98, ubicacion=0.97, identificador_fuente=0.97)
    resultado = comparar(
        _registro("1", identificador_fuente="R-1", ubicacion=PUNTO_BASE, nombre_negocio="Taller Uno"),
        _registro("2", identificador_fuente="R-1", ubicacion=PUNTO_BASE, nombre_negocio="Peluquería Dos"),
        pesos=pesos,
    )
    assert resultado.puntaje >= Umbrales().media and resultado.banda == BANDA_BAJA and resultado.limitada_a_baja


# CL-1: a field missing on either side is not compared and not filled in.
def test_un_campo_ausente_no_se_compara() -> None:
    resultado = comparar(_registro("1", direccion="Calle 5"), _registro("2"))
    assert resultado.motivos == () and resultado.puntaje == 0.0


# --- BANDS AND ACTIONS ----------------------------------------------------

# CA-6 and CA-7: each score falls in exactly one band, and a new threshold moves it.
def test_cada_puntaje_cae_en_una_banda_y_el_umbral_la_mueve() -> None:
    umbrales = Umbrales()
    assert [banda_de(p, umbrales) for p in (0.95, 0.85, 0.7, 0.6, 0.59, 0.0)] == [
        BANDA_MUY_ALTA, BANDA_MUY_ALTA, BANDA_MEDIA, BANDA_MEDIA, BANDA_BAJA, BANDA_BAJA
    ]
    assert banda_de(0.7, Umbrales(muy_alta=0.7, media=0.5)) == BANDA_MUY_ALTA
    for invalidos in ((0.6, 0.6), (0.5, 0.0), (1.2, 0.6)):
        with pytest.raises(ValueError):
            Umbrales(muy_alta=invalidos[0], media=invalidos[1])


# CA-9 and CL-5: very high only proposes, and a record with two very high matches goes to human review.
def test_dos_muy_altas_del_mismo_registro_van_a_revision_humana() -> None:
    documento = _documento("CC", "1000000003")
    registros = [_registro(str(n), seudonimo_documento=documento) for n in (1, 2, 3)]
    resultado = conciliar(registros)
    assert len(resultado) == 3 and all(c.banda == BANDA_MUY_ALTA for c in resultado)
    assert all(c.accion == ACCION_REVISION_HUMANA for c in resultado)
    unica = conciliar(registros[:2])
    assert [c.accion for c in unica] == [ACCION_PROPONER_VINCULACION]


# A low-band pair is kept separate.
def test_la_banda_baja_mantiene_los_registros_separados() -> None:
    resultado = conciliar([_registro("1", nombre_negocio="Taller Uno"), _registro("2", nombre_negocio="Peluquería Dos")])
    assert [c.accion for c in resultado] == [ACCION_MANTENER_SEPARADOS]


# --- CANDIDATES -----------------------------------------------------------

# CA-20 and CL-6: other cities pair only by document; voided records never pair.
def test_los_candidatos_se_acotan_por_ciudad_o_documento() -> None:
    documento = _documento("CC", "1000000004")
    cali = _registro("1", seudonimo_documento=documento)
    pereira_otro = _registro("2", ciudad="Pereira", seudonimo_documento=_documento("CC", "1000000005"))
    pereira_mismo = _registro("3", ciudad="Pereira", seudonimo_documento=documento)
    anulado = replace(_registro("4"), anulado=True)
    pares = {(a.id, b.id) for a, b in pares_candidatos([cali, pereira_otro, pereira_mismo, anulado])}
    # 1. 1-2: other city, other document, not paired. 1-3: same document. 2-3: same city.
    assert pares == {("1", "3"), ("2", "3")}


# --- CROSS-ENTITY ---------------------------------------------------------

# CA-12: the cross-entity answer is only the class, by support type.
def test_el_cruce_entre_entidades_solo_da_la_clase() -> None:
    assert clase_de_cruce("Kit de alimentos", "kit de alimentos") == CLASE_POSIBLE_DUPLICADO
    assert clase_de_cruce("kit de alimentos", "bono de arriendo") == CLASE_POSIBLE_COMPLEMENTO
    assert clase_de_cruce(None, None) == CLASE_POSIBLE_COMPLEMENTO


# --- NO NETWORK (CA-14) ---------------------------------------------------

# The engine runs with network sockets disabled: nothing leaves the server.
def test_concilia_sin_red(monkeypatch: pytest.MonkeyPatch) -> None:
    def _sin_red(*args: object, **kwargs: object) -> None:
        raise AssertionError("El motor intentó abrir una conexión de red.")

    monkeypatch.setattr(socket, "socket", _sin_red)
    documento = _documento("CC", "1000000006")
    resultado = conciliar([_registro("1", seudonimo_documento=documento), _registro("2", seudonimo_documento=documento)])
    assert resultado[0].banda == BANDA_MUY_ALTA


# --- REVIEW FIXES ---------------------------------------------------------

# A shared phone stops at the middle band even with an extreme phone weight (CL-4).
def test_el_telefono_solo_no_llega_a_muy_alta_ni_con_peso_alto() -> None:
    pesos = Pesos(documento=0.999, telefono=0.99)
    resultado = comparar(
        _registro("1", indice_telefono=_telefono("3000000009")), _registro("2", indice_telefono=_telefono("3000000009")), pesos=pesos
    )
    assert resultado.puntaje >= Umbrales().muy_alta and resultado.banda == BANDA_MEDIA


# Weights must keep document > phone > each support signal (ADR 0006).
@pytest.mark.parametrize("cambios", [{"telefono": 1.0}, {"ubicacion": 0.6}, {"identificador_fuente": 0.5}])
def test_los_pesos_respetan_el_orden_del_adr(cambios: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        Pesos(**cambios)


# Infinite or NaN coordinates count as missing instead of breaking the run or leaking nan.
@pytest.mark.parametrize("punto", [(float("inf"), 0.0), (float("nan"), -76.5), (91.0, 0.0)])
def test_una_ubicacion_invalida_cuenta_como_ausente(punto: tuple[float, float]) -> None:
    resultado = conciliar([_registro("1", ubicacion=punto, nombre_negocio="Sol"), _registro("2", ubicacion=PUNTO_BASE, nombre_negocio="Sol")])
    assert all(m.campo != CAMPO_UBICACION for c in resultado for m in c.motivos)


# Records of two entities are never scored together; that cross only returns a class (ADR 0006).
def test_no_se_puntuan_registros_de_dos_entidades() -> None:
    documento = _documento("CC", "1000000007")
    a = _registro("1", seudonimo_documento=documento)
    b = _registro("2", seudonimo_documento=documento, organizacion_id=ENTIDAD_B)
    ciudadano = _registro("3", seudonimo_documento=documento, organizacion_id="")
    pares = {(x.id, y.id) for x, y in pares_candidatos([a, b, ciudadano])}
    assert pares == {("1", "3"), ("2", "3")}


# Filler values such as "N/A" or "#" are not evidence, so they cannot push a pair up (rule 7).
def test_los_valores_de_relleno_no_son_evidencia() -> None:
    relleno = {"nombre_negocio": "N/A", "representante": "sin dato", "direccion": "#"}
    resultado = comparar(_registro("1", **relleno), _registro("2", **relleno))
    assert resultado.motivos == () and resultado.banda == BANDA_BAJA


# The same id twice and an empty pseudonym never produce a match.
def test_ids_repetidos_y_seudonimos_vacios_no_coinciden() -> None:
    assert pares_candidatos([_registro("1"), _registro("1")]) == []
    vacio = comparar(_registro("1", seudonimo_documento=b""), _registro("2", seudonimo_documento=b""))
    assert vacio.motivos == ()



# --- PHONE AND LOCAL (#109) -----------------------------------------------

# Fictitious pair that shares what the test says it shares; the phone is the same blind index when it is given.
def _par_de_juan(
    *, telefono_a: str | None = "3000000010", telefono_b: str | None = "3000000010",
    local_a: str | None = "Donde Juancho", local_b: str | None = "Donde Juancho",
) -> tuple[RegistroComparable, RegistroComparable]:
    a = _registro("1", indice_telefono=telefono_a and _telefono(telefono_a), nombre_negocio=local_a)
    b = _registro("2", indice_telefono=telefono_b and _telefono(telefono_b), nombre_negocio=local_b)
    return a, b


# CA-1 (#109): same phone and same local reach the very high band, with its written reason and as a proposal only.
# Measured before the change with the same pair: score 0.775, band "media" (0.50 phone + 0.55 name, noisy-OR).
def test_mismo_telefono_y_mismo_local_sale_como_muy_alta_con_su_motivo() -> None:
    a, b = _par_de_juan()
    resultado = comparar(a, b)
    assert resultado.banda == BANDA_MUY_ALTA and resultado.puntaje == 0.91
    combinado = next(m for m in resultado.motivos if m.campo == CAMPO_TELEFONO_Y_LOCAL)
    assert combinado.texto == "mismo teléfono y mismo local" and combinado.aporte == Pesos().telefono_y_local
    # Phone and name keep their own contributions: the combination is one more reason, not a replacement.
    assert {m.campo: m.aporte for m in resultado.motivos if m.campo != CAMPO_TELEFONO_Y_LOCAL} == {"telefono": 0.5, "nombre_negocio": 0.55}
    assert [c.accion for c in conciliar([a, b])] == [ACCION_PROPONER_VINCULACION]
    assert resultado.version_de_parametros == Pesos().version == "2026-12-13.1"


# CA-1: the local is "the same" after normalizing case, accents and punctuation, as in the fuzzy comparison.
def test_el_mismo_local_escrito_distinto_cuenta_como_el_mismo() -> None:
    a, b = _par_de_juan(local_a="Panadería  El Sol.", local_b="PANADERIA el sol")
    assert comparar(a, b).banda == BANDA_MUY_ALTA


# CA-2 (#109): the phone alone, or the local alone, never reach the very high band, and neither gets the combined reason.
@pytest.mark.parametrize(
    "cambios, banda, puntaje",
    [
        ({"local_a": None, "local_b": None}, BANDA_BAJA, 0.5),  # solo el teléfono
        ({"local_a": "Taller Uno", "local_b": "Peluquería Dos"}, BANDA_BAJA, 0.5),  # teléfono con locales distintos
        ({"telefono_a": None, "telefono_b": None}, BANDA_BAJA, 0.55),  # solo el local
        ({"telefono_b": "3000000011"}, BANDA_BAJA, 0.55),  # el mismo local con otro teléfono
    ],
)
def test_solo_el_telefono_o_solo_el_local_no_llegan_a_muy_alta(cambios: dict[str, str | None], banda: str, puntaje: float) -> None:
    resultado = comparar(*_par_de_juan(**cambios))
    assert (resultado.banda, resultado.puntaje) == (banda, puntaje)
    assert all(m.campo != CAMPO_TELEFONO_Y_LOCAL for m in resultado.motivos)


# CA-2: a name that is only similar ("Tienda Uno" inside "Tienda Uno Centro") is not "the same local".
def test_un_local_parecido_pero_no_el_mismo_no_activa_la_combinacion() -> None:
    resultado = comparar(*_par_de_juan(local_a="Tienda Uno", local_b="Tienda Uno Centro"))
    assert resultado.banda != BANDA_MUY_ALTA and all(m.campo != CAMPO_TELEFONO_Y_LOCAL for m in resultado.motivos)


# The representative is not the local: same phone and same representative does not trigger the combination.
def test_el_mismo_representante_no_es_el_mismo_local() -> None:
    a = _registro("1", indice_telefono=_telefono("3000000012"), representante="Juan Pérez")
    b = _registro("2", indice_telefono=_telefono("3000000012"), representante="Juan Pérez")
    resultado = comparar(a, b)
    assert all(m.campo != CAMPO_TELEFONO_Y_LOCAL for m in resultado.motivos) and resultado.banda != BANDA_MUY_ALTA


# Filler names ("N/A", "sin dato") never count as the same local (rule 7).
def test_un_local_de_relleno_no_activa_la_combinacion() -> None:
    resultado = comparar(*_par_de_juan(local_a="N/A", local_b="N/A"))
    assert all(m.campo != CAMPO_TELEFONO_Y_LOCAL for m in resultado.motivos) and resultado.banda == BANDA_BAJA


# The visible thresholds keep deciding: with a stricter very high threshold the pair goes back to the middle band.
def test_el_umbral_sigue_mandando_sobre_la_combinacion() -> None:
    a, b = _par_de_juan()
    assert comparar(a, b, umbrales=Umbrales(muy_alta=0.95, media=0.60)).banda == BANDA_MEDIA
    assert comparar(a, b, umbrales=Umbrales(muy_alta=0.90, media=0.60)).banda == BANDA_MUY_ALTA


# The document still outweighs phone and local together (ADR 0006), and the weight order is checked.
def test_el_documento_sigue_pesando_mas_que_telefono_y_local() -> None:
    por_documento = comparar(
        _registro("1", seudonimo_documento=_documento("CC", "1000000010")),
        _registro("2", seudonimo_documento=_documento("CC", "1000000010")),
    )
    assert por_documento.puntaje > comparar(*_par_de_juan()).puntaje
    with pytest.raises(ValueError):
        Pesos(telefono_y_local=1.0)
