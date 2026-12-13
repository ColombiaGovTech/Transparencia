"""Observatorio simulado: k de 5 personas distintas, supresión secundaria y ruta pública sin sesión."""

from __future__ import annotations

import json
import re
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.modulos.entregas import contrato as entregas
from app.modulos.observatorio import _calculo, contrato as observatorio
from app.nucleo import datos, simulacion
from app.nucleo.claims import SIN_CLAIMS
from app.nucleo.datos.protocolo import Prohibido

from .ayuda_qr import qr_real

pytestmark = pytest.mark.usefixtures("llaves_de_ejemplo")

ZONAS = {"Z1": "Cali", "Z2": "Cali", "Z3": "Cali", "Z4": "Cali"}


def personas_en(zona: str, n: int, desde: int = 0) -> list[tuple[str, str]]:
    return [(zona, f"p{zona}-{k}") for k in range(desde, desde + n)]


def corte(zonas=ZONAS, negocios=(), atendidas=(), entregas_=(), k=5):
    return _calculo.calcular(zonas, list(negocios), set(atendidas), list(entregas_), k)


def cifra(c, zona: str, metrica: str):
    z = next(x for x in c["zonas"] if x["zona_codigo"] == zona)
    return z["cifras"][metrica]


# ------------------------------------------------------- el cálculo puro (ADR 0008)

@pytest.mark.parametrize("personas,publicada", [(0, True), (1, False), (4, False), (5, True), (6, True)])
def test_una_zona_publica_su_cifra_solo_con_cinco_o_mas_personas_y_el_cero_se_publica(personas, publicada):
    c = corte(negocios=personas_en("Z1", personas) + personas_en("Z2", 9))
    celda = cifra(c, "Z1", "personas_registradas")
    assert (celda["valor"] is not None) is publicada
    assert celda["valor"] == (personas if publicada else None)
    if not publicada:
        assert celda["etiqueta"] == "menos de 5"


def test_k_cuenta_personas_distintas_no_registros():
    cinco_negocios_de_una = [("Z1", "una-persona")] * 5
    c = corte(negocios=cinco_negocios_de_una + personas_en("Z2", 8))
    assert cifra(c, "Z1", "negocios_registrados")["etiqueta"] == "menos de 5"
    entregas_ = [("Z1", "entregas_confirmadas", "una-persona")] * 7 + [("Z2", "entregas_confirmadas", f"q{k}") for k in range(8)]
    assert cifra(corte(negocios=cinco_negocios_de_una + personas_en("Z2", 8), entregas_=entregas_), "Z1", "entregas_confirmadas")["valor"] is None


def test_k_no_baja_de_cinco():
    with pytest.raises(ValueError):
        corte(k=3)


def test_si_una_sola_celda_queda_suprimida_se_suprime_tambien_la_siguiente_mas_pequena():
    # Z1 tiene 3 (suprimida), Z2 tiene 6, Z3 tiene 9. Con el total de la ciudad (18) se deduciría Z1 = 3.
    negocios = personas_en("Z1", 3) + personas_en("Z2", 6) + personas_en("Z3", 9)
    c = corte(negocios=negocios)
    assert cifra(c, "Z1", "personas_registradas")["suprimida"] == "primaria"
    assert cifra(c, "Z2", "personas_registradas")["suprimida"] == "secundaria"  # la siguiente más pequeña
    assert cifra(c, "Z3", "personas_registradas")["valor"] == 9
    assert c["ciudades"][0]["cifras"]["personas_registradas"]["valor"] == 18
    assert _calculo.verificar({**c, "k": 5}) == []


def test_dos_celdas_pequenas_que_suman_cinco_o_mas_no_piden_otra_supresion():
    negocios = personas_en("Z1", 3) + personas_en("Z2", 2) + personas_en("Z3", 7)
    c = corte(negocios=negocios)
    assert [cifra(c, z, "personas_registradas")["suprimida"] for z in ("Z1", "Z2", "Z3")] == ["primaria", "primaria", None]
    assert _calculo.verificar(c) == []


def test_dos_celdas_pequenas_que_suman_menos_de_cinco_piden_suprimir_otra():
    negocios = personas_en("Z1", 2) + personas_en("Z2", 2) + personas_en("Z3", 7) + personas_en("Z4", 10)
    c = corte(negocios=negocios)
    assert cifra(c, "Z3", "personas_registradas")["suprimida"] == "secundaria"  # 2 + 2 = 4 se deducía por diferencia
    assert _calculo.verificar(c) == []


def test_registradas_menos_atendidas_es_cero_o_al_menos_cinco():
    negocios = personas_en("Z1", 8) + personas_en("Z2", 12)
    atendidas = personas_en("Z1", 5) + personas_en("Z2", 12)  # Z1: 8 - 5 = 3 se deduciría; Z2: 12 - 12 = 0
    c = corte(negocios=negocios, atendidas=atendidas)
    assert cifra(c, "Z1", "personas_atendidas")["suprimida"] == "complemento"
    assert cifra(c, "Z1", "personas_registradas")["valor"] == 8
    assert cifra(c, "Z2", "personas_atendidas")["valor"] == 12
    assert _calculo.verificar(c) == []


def test_un_total_que_no_se_puede_proteger_se_suprime():
    # Una zona pequeña y ninguna otra con cifra: restar daría la suprimida, así que se esconde el total.
    c = corte(negocios=personas_en("Z1", 3), zonas={"Z1": "Cali"})
    assert c["ciudades"][0]["cifras"]["personas_registradas"]["valor"] is None
    assert _calculo.verificar(c) == []


def test_las_entregas_distintas_se_publican_por_separado():
    entregas_ = ([("Z1", "entregas_confirmadas", f"c{k}") for k in range(6)]
                 + [("Z1", "entregas_reportadas", f"r{k}") for k in range(2)]
                 + [("Z1", "entregas_programadas", f"p{k}") for k in range(5)])
    c = corte(entregas_=entregas_)
    assert (cifra(c, "Z1", "entregas_confirmadas")["valor"], cifra(c, "Z1", "entregas_programadas")["valor"]) == (6, 5)
    assert cifra(c, "Z1", "entregas_reportadas")["etiqueta"] == "menos de 5"  # una reportada nunca suma como confirmada


def test_el_verificador_atrapa_la_reidentificacion_por_diferencia_y_los_datos_personales():
    bueno = corte(negocios=personas_en("Z1", 6))
    malo = json.loads(json.dumps(bueno))
    malo["zonas"][0]["cifras"]["personas_registradas"] = {"valor": 3, "etiqueta": "3", "suprimida": None}
    assert any("entre 1 y 4" in p for p in _calculo.verificar(malo))
    diferencia = json.loads(json.dumps(bueno))
    diferencia["ciudades"][0]["cifras"]["personas_registradas"]["valor"] = 9  # 9 - 6 = 3 sin publicar
    assert any("deja 3" in p for p in _calculo.verificar(diferencia))
    con_dato = json.loads(json.dumps(bueno))
    con_dato["zonas"][0]["telefono"] = "3000000000"
    con_dato["zonas"][1]["id"] = str(uuid4())
    assert len(_calculo.verificar(con_dato)) == 2


# ----------------------------------------------------------- el corte de la semilla

def en_zona(corte_publico, zona: str) -> dict:
    return next(z for z in corte_publico if z["zona_codigo"] == zona)


def test_la_semilla_tiene_tres_zonas_con_cifra_y_dos_que_se_suprimen(personas):
    with datos.sesion(personas["entidad_a"]) as s:
        resultado = observatorio.publicar_corte(s)
    assert resultado["publicado"] and resultado["problemas"] == []
    filas = observatorio.cifras_por_zona  # noqa: F841 - la lectura pública se prueba abajo
    zonas = {z["zona_codigo"]: z for z in resultado["corte"]["zonas"]}
    atendidas = {z: c["cifras"]["personas_atendidas"] for z, c in zonas.items()}
    assert [atendidas[z]["valor"] for z in ("CALI-001", "CALI-002", "CALI-003")] == [5, 7, 8]
    assert [atendidas[z]["etiqueta"] for z in ("CALI-004", "CALI-005")] == ["menos de 5", "menos de 5"]
    assert [atendidas[z]["valor"] for z in ("CALI-006", "CALI-007")] == [0, 0]
    negocios = zonas["CALI-005"]["cifras"]["negocios_registrados"]
    assert negocios["etiqueta"] == "menos de 5", "seis negocios de dos personas no son cinco personas"
    assert _calculo.verificar({**resultado["corte"]}) == []


def test_cualquier_sesion_incluso_sin_claims_lee_el_mismo_corte_publico(personas):
    with datos.sesion(personas["entidad_a"]) as s:
        observatorio.publicar_corte(s)
    lecturas = []
    for claims in (SIN_CLAIMS, personas["comerciante_a"], personas["entregador_a"], personas["entidad_b"]):
        with datos.sesion(claims) as s:
            lecturas.append(observatorio.cifras_por_zona(s))
    assert all(lectura == lecturas[0] for lectura in lecturas)
    zona = en_zona(lecturas[0], "CALI-001")
    assert zona["entregas_confirmadas"] == 5 and en_zona(lecturas[0], "CALI-004")["entregas_confirmadas"] == "menos de 5"


def test_el_corte_publico_no_trae_datos_personales_ni_coordenadas_ni_identificadores(personas):
    with datos.sesion(SIN_CLAIMS) as s:
        texto = json.dumps(observatorio.ultimo_corte(s), ensure_ascii=False)
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", texto)
    for prohibido in ("coordinates", "seudonimo", "contacto", "documento", "telefono", "nombre", "FICTICIO", "usuario"):
        assert prohibido not in texto, prohibido


def test_solo_una_entidad_ordena_un_corte(personas):
    for quien in ("comerciante_a", "entregador_a"):
        with datos.sesion(personas[quien]) as s, pytest.raises(Prohibido):
            observatorio.publicar_corte(s)
    with datos.sesion(SIN_CLAIMS) as s, pytest.raises(Prohibido):
        observatorio.publicar_corte(s)


def test_confirmar_una_entrega_sube_la_cifra_en_el_siguiente_corte_y_una_reportada_no(personas, ids):
    qr = qr_real(personas, ids.b("z1-07"))
    with datos.sesion(personas["entidad_a"]) as s:
        observatorio.publicar_corte(s)
        antes = en_zona(observatorio.cifras_por_zona(s), "CALI-001")["entregas_confirmadas"]
    with datos.sesion(personas["entregador_a3"]) as s:
        entregas.confirmar_con_qr(s, UUID(ids.entrega("a2", "z1-07")), qr)
    with datos.sesion(SIN_CLAIMS) as s:  # todavía no hay corte nuevo
        assert en_zona(observatorio.cifras_por_zona(s), "CALI-001")["entregas_confirmadas"] == antes == 5
    with datos.sesion(personas["entidad_a"]) as s:
        observatorio.publicar_corte(s)
    with datos.sesion(SIN_CLAIMS) as s:
        zona = en_zona(observatorio.cifras_por_zona(s), "CALI-001")
    assert zona["entregas_confirmadas"] == 6
    assert zona["entregas_reportadas"] == "menos de 5"


def test_si_la_prueba_de_reidentificacion_falla_no_se_publica_y_queda_el_ultimo_corte(personas, monkeypatch):
    with datos.sesion(personas["admin_a"]) as s:
        primero = observatorio.publicar_corte(s)["corte"]
        monkeypatch.setattr(_calculo, "verificar", lambda c: ["una cifra delata a alguien"])
        resultado = observatorio.publicar_corte(s)
        assert resultado["publicado"] is False and resultado["problemas"] == ["una cifra delata a alguien"]
        assert resultado["corte"] == primero == simulacion.ultimo_corte
        from app.modulos.auditoria import contrato as auditoria

        assert "corte.rechazado" in {h["accion"] for h in auditoria.consultar(s)}


# ------------------------------------------------------------------ la ruta pública

@pytest.fixture
def api():
    with TestClient(crear_app()) as cliente:
        yield cliente


def test_la_ruta_publica_responde_sin_sesion_y_solo_con_agregados(api):
    r = api.get("/api/observatorio/cifras")
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["k"] == 5 and cuerpo["total"] == 21 and cuerpo["simulado"] is True
    assert {"zona_codigo", "ciudad", *_calculo.METRICAS} == set(cuerpo["datos"][0])
    for zona in cuerpo["datos"]:
        for m in _calculo.METRICAS:
            valor = zona[m]
            assert valor in ("menos de 5", "reservado") or (isinstance(valor, int) and (valor == 0 or valor >= 5)), (zona["zona_codigo"], m, valor)
    texto = r.text
    for prohibido in ("coordinates", "seudonimo", "contacto", "FICTICIO", "usuario"):
        assert prohibido not in texto


def test_la_ruta_publica_acepta_una_sesion_pero_no_la_necesita(api, personas):
    sin = api.get("/api/observatorio/cifras").json()["datos"]
    con = api.get("/api/observatorio/cifras", headers={
        "X-Traza-Usuario": str(personas["comerciante_a"].usuario_id),
        "X-Traza-Organizacion": str(personas["comerciante_a"].organizacion_id), "X-Traza-Rol": "comerciante"}).json()["datos"]
    assert sin == con


def test_publicar_por_la_api_exige_una_entidad(api, personas):
    def cab(c):
        return {"X-Traza-Usuario": str(c.usuario_id), "X-Traza-Organizacion": str(c.organizacion_id), "X-Traza-Rol": c.rol}

    assert api.post("/api/observatorio/cortes").status_code == 401
    assert api.post("/api/observatorio/cortes", headers=cab(personas["comerciante_a"])).status_code == 403
    r = api.post("/api/observatorio/cortes", headers=cab(personas["entidad_a"]))
    assert r.status_code == 201 and r.json()["publicado"] is True and r.json()["problemas"] == []


# ------------------------------------------------- embudo por ciudad (pasos I4 y C2)

def embudo(c, ciudad: str = "Cali") -> dict:
    total = next(x for x in c["ciudades"] if x["ciudad"] == ciudad)["cifras"]
    return {m: total[m] for m in _calculo.EMBUDO}


def corte_con_embudo(registradas: int, con_apoyo: int, con_entrega: int, atendidas: int):
    """Una ciudad de dos zonas grandes; cada paso del embudo toma a los primeros del anterior."""
    negocios = personas_en("Z1", registradas)
    zonas = {"Z1": "Cali"}
    return _calculo.calcular(
        zonas, negocios, set(negocios[:atendidas]), [], 5,
        con_apoyo=set(negocios[:con_apoyo]), con_entrega=set(negocios[:con_entrega]),
    )


def test_el_embudo_cuenta_personas_y_cada_paso_cabe_en_el_anterior():
    c = corte_con_embudo(30, 24, 18, 12)
    assert [v["valor"] for v in embudo(c).values()] == [30, 24, 18, 12]
    assert _calculo.verificar(c) == []


def test_el_embudo_usa_las_mismas_celdas_de_la_tira_de_la_ciudad():
    c = corte_con_embudo(30, 24, 18, 12)
    total = c["ciudades"][0]["cifras"]
    assert embudo(c)["personas_registradas"] is total["personas_registradas"]
    assert embudo(c)["personas_atendidas"] is total["personas_atendidas"]


def test_un_paso_a_menos_de_cinco_personas_del_anterior_oculta_los_dos_pasos_del_medio():
    c = corte_con_embudo(28, 24, 13, 13)
    pasos = embudo(c)
    for m in _calculo.SOLO_CIUDAD:
        assert pasos[m]["valor"] is None and pasos[m]["etiqueta"] == "reservado"
    assert [pasos[m]["valor"] for m in ("personas_registradas", "personas_atendidas")] == [28, 13]
    assert _calculo.verificar(c) == []


def test_ante_una_diferencia_chica_se_protege_el_paso_del_medio_y_la_tira_conserva_lo_confirmado():
    c = corte_con_embudo(30, 20, 15, 12)
    assert embudo(c)["personas_con_entrega"]["suprimida"] == _calculo.COMPLEMENTO
    assert c["ciudades"][0]["cifras"]["personas_atendidas"]["valor"] == 12
    assert _calculo.verificar(c) == []


def test_si_lo_confirmado_se_protege_en_la_tira_el_embudo_tampoco_lo_publica():
    c = corte_con_embudo(8, 8, 8, 5)
    assert c["ciudades"][0]["cifras"]["personas_atendidas"]["valor"] is None
    assert embudo(c)["personas_atendidas"]["valor"] is None
    assert _calculo.verificar(c) == []


def test_los_pasos_del_medio_no_se_publican_por_zona():
    c = corte_con_embudo(30, 24, 18, 12)
    for z in c["zonas"]:
        assert not set(_calculo.SOLO_CIUDAD) & set(z["cifras"])


def test_la_prueba_de_reidentificacion_detecta_una_diferencia_chica_en_el_embudo():
    c = corte_con_embudo(30, 24, 18, 12)
    c["ciudades"][0]["cifras"]["personas_con_entrega"] = {"valor": 21, "etiqueta": "21", "suprimida": None}
    assert any("personas_con_apoyo menos personas_con_entrega deja 3" in p for p in _calculo.verificar(c))


def test_pereira_y_manizales_tienen_zonas_y_embudo_en_el_corte_de_la_semilla(personas):
    with datos.sesion(personas["entidad_a"]) as s:
        resultado = observatorio.publicar_corte(s)
    assert resultado["publicado"] and resultado["problemas"] == []
    c = resultado["corte"]
    assert {x["ciudad"] for x in c["ciudades"]} == {"Cali", "Manizales", "Pereira"}
    for ciudad in ("Pereira", "Manizales"):
        assert sum(1 for z in c["zonas"] if z["ciudad"] == ciudad) == 7
    assert [v["valor"] for v in embudo(c, "Pereira").values()] == [29, 29, 21, 16]
    manizales = embudo(c, "Manizales")
    assert [manizales[m]["etiqueta"] for m in _calculo.SOLO_CIUDAD] == ["reservado", "reservado"]
    assert [manizales[m]["valor"] for m in ("personas_registradas", "personas_atendidas")] == [28, 13]


def test_un_total_oculto_no_se_reconstruye_sumando_las_zonas():
    """Revisión del 13-dic: confirmados de la ciudad ocultos y zonas 5, 0 y 6 publicadas dejaban sumar 11."""
    zonas = {"Z1": "X", "Z2": "X", "Z3": "X"}
    negocios = personas_en("Z1", 5) + personas_en("Z2", 2) + personas_en("Z3", 6)
    conf = set(personas_en("Z1", 5) + personas_en("Z3", 6))
    rep = set(personas_en("Z2", 2))
    entregas_ = [(z, "entregas_confirmadas", p) for z, p in conf] + [(z, "entregas_reportadas", p) for z, p in rep]
    c = _calculo.calcular(zonas, negocios, conf, entregas_, 5, con_apoyo=conf | rep, con_entrega=conf | rep)
    assert _calculo.verificar(c) == []
    ciudad = c["ciudades"][0]["cifras"]["personas_atendidas"]
    if ciudad["valor"] is None:
        assert any(z["cifras"]["personas_atendidas"]["valor"] is None for z in c["zonas"])


def test_las_cotas_de_las_entregas_no_dejan_deducir_un_grupo_chico():
    """Revisión del 13-dic: registrados 28, con apoyo reservado y 24 entregas dejaban deducir exactamente 4."""
    conocidos = {"personas_registradas": 28, "personas_con_apoyo": None, "personas_con_entrega": 13, "personas_atendidas": 13,
                 "entregas_programadas": 11, "entregas_reportadas": 0, "entregas_confirmadas": 13}
    conocidos["personas_con_entrega"] = None
    assert _calculo.fugas_del_embudo(conocidos, {"personas_con_apoyo", "personas_con_entrega"}, 5) == []
    # Con 27 entregas y nada más oculto, la diferencia exacta con registrados sí queda a la vista.
    exacto = {**conocidos, "personas_con_apoyo": None, "personas_con_entrega": 27, "personas_atendidas": 27,
              "entregas_programadas": 0, "entregas_reportadas": 0, "entregas_confirmadas": 27}
    assert _calculo.fugas_del_embudo(exacto, {"personas_con_apoyo"}, 5)


@pytest.mark.parametrize("semilla", range(300))
def test_ningun_corte_al_azar_deja_deducir_un_grupo_chico(semilla):
    import random
    azar = random.Random(semilla)
    zonas = {f"Z{i}": "X" for i in range(azar.randint(1, 4))}
    negocios, atendidas, apoyo, entrega, entregas_ = [], set(), set(), set(), []
    for z in zonas:
        for n in range(azar.choice([0, 1, 2, 3, 5, 6, 8, 12])):
            persona = (z, f"{z}-{n}")
            negocios.append(persona)
            estado = azar.choice(["-", "p", "r", "c", "c"])
            if estado != "-":
                apoyo.add(persona)
                grupo = {"p": "entregas_programadas", "r": "entregas_reportadas", "c": "entregas_confirmadas"}[estado]
                entregas_.append((z, grupo, persona[1]))
            if estado in "rc" and estado != "-":
                entrega.add(persona)
            if estado == "c":
                atendidas.add(persona)
    desgloses = [("X", dim, azar.choice(["a", "b", "c"]), p, g) for z, g, p in entregas_ if g != "entregas_programadas"
                 for dim in _calculo.DESGLOSES]
    c = _calculo.calcular(zonas, negocios, atendidas, entregas_, 5, con_apoyo=apoyo, con_entrega=entrega, desgloses=desgloses)
    assert _calculo.verificar(c) == []


def test_el_desglose_de_entregas_cuida_k_y_no_deja_restar_contra_el_total():
    hechos = ([("X", "que", "kit", f"a{i}", "entregas_confirmadas") for i in range(8)]
              + [("X", "que", "bono", f"b{i}", "entregas_confirmadas") for i in range(3)])
    d = _calculo.desglosar(hechos, {"X": 11}, 5)["X"]["que"]
    por = {f["categoria"]: f for f in d}
    assert por["bono"]["etiqueta"] == "menos de 5"
    assert por["kit"]["valor"] is None, "11 menos 8 dejaría 3: se oculta también la más pequeña publicada"


def test_el_corte_de_la_semilla_responde_que_quien_y_cuando_sin_nombres(personas):
    with datos.sesion(personas["entidad_a"]) as s:
        resultado = observatorio.publicar_corte(s)
    assert resultado["publicado"] and resultado["problemas"] == []
    pereira = next(c for c in resultado["corte"]["ciudades"] if c["ciudad"] == "Pereira")
    assert set(pereira["desgloses"]) == set(_calculo.DESGLOSES)
    assert [f["categoria"] for f in pereira["desgloses"]["quien_entrega"]] == ["Alcaldía o secretaría municipal"]
    assert "FICTICIO" not in json.dumps(resultado["corte"], ensure_ascii=False)


def test_sin_total_en_la_tira_ninguna_dimension_sale_completa():
    """Cali, 13-dic: "qué" sumaba 28 y dejaba deducir 3 reportadas que la tira mostraba como "menos de 5"."""
    hechos = ([("X", "que", "bono", f"a{i}", "c") for i in range(12)] + [("X", "que", "kit", f"b{i}", "c") for i in range(10)]
              + [("X", "quien_entrega", "Alcaldía", f"a{i}", "c") for i in range(22)])
    d = _calculo.desglosar(hechos, {"X": None}, 5)["X"]
    for dim in ("que", "quien_entrega"):
        assert any(f["valor"] is None for f in d[dim] if f["etiqueta"] != "0")
