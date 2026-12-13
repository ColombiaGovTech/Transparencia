"""Quién ve el puntaje, qué ve de otras entidades y que nunca excluye a nadie (issue 17: CA-13, 14, 17 y 18).

Cada prueba nombra el criterio que cubre. Todo con datos ficticios de la semilla.
"""

from __future__ import annotations

import ast
import json
from datetime import date
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from app.main import crear_app
from app.modulos.entregas import contrato as entregas
from app.modulos.identidad import contrato as identidad
from app.modulos.puntaje import calculo
from app.modulos.puntaje import contrato as puntaje
from app.nucleo import datos
from app.nucleo.claims import Claims
from app.nucleo.datos.protocolo import Prohibido, ValorInvalido

from .conftest import SRC
from .test_fronteras import APP, violaciones_de_modulo
from .test_puntaje_ayuda import (
    KIT_ALIMENTOS,
    nueva_jornada,
    parametros_iniciales,  # noqa: F401  (fixture autouse que restablece los parámetros)
    puntaje_de,
)

pytestmark = pytest.mark.usefixtures("llaves_de_ejemplo")

MODULO = APP / "modulos" / "puntaje"
PALABRAS_DEL_PUNTAJE = ("probabilidad", "porcentaje", "puntaje", "motivos", "evidencia")


@pytest.fixture
def api():
    with TestClient(crear_app()) as cliente:
        yield cliente


def cab(c: Claims) -> dict[str, str]:
    return {"X-Traza-Usuario": str(c.usuario_id), "X-Traza-Organizacion": str(c.organizacion_id), "X-Traza-Rol": c.rol}


def ruta(ids, persona: str) -> str:
    return f"/api/puntaje/beneficiarios/{ids.b(persona)}"


def parametros_de(ids, programa: str = "a3", tipo: str = KIT_ALIMENTOS) -> dict[str, str]:
    return {"tipo_apoyo": tipo, "programa_id": ids.programa(programa)}


# ------------------------------------------------------------------------ CA-13

@pytest.mark.parametrize("quien", ["comerciante_a", "entregador_a"])
def test_ca13_un_comerciante_o_un_entregador_no_obtienen_un_puntaje_por_la_api(api, personas, ids, quien):
    r = api.get(ruta(ids, "z3-09"), headers=cab(personas[quien]), params=parametros_de(ids))
    assert r.status_code == 403
    assert not any(p in r.text.lower() for p in ("probabilidad", "motivos", "evidencia"))


def test_ca13_sin_sesion_tampoco_y_la_entidad_si_recibe_las_columnas_del_contrato(api, personas, ids):
    assert api.get(ruta(ids, "z3-09"), params=parametros_de(ids)).status_code == 401
    r = api.get(ruta(ids, "z3-09"), headers=cab(personas["entidad_a"]), params=parametros_de(ids))
    assert r.status_code == 200 and tuple(r.json()) == puntaje.COLUMNAS


@pytest.mark.parametrize("quien", ["comerciante_a", "entregador_a"])
def test_ca13_ninguna_funcion_del_contrato_responde_a_un_comerciante_ni_a_un_entregador(personas, ids, quien):
    b, p = UUID(ids.b("z3-09")), UUID(ids.programa("a3"))
    with datos.sesion(personas[quien]) as s:
        for llamada in (
            lambda: puntaje.puntaje_de(s, b, KIT_ALIMENTOS, p),
            lambda: puntaje.puntajes_ordenados(s, p, [b]),
            lambda: puntaje.ordenar_por_puntaje(s, p, [b]),
            lambda: puntaje.recalcular(s, b),
            lambda: puntaje.historial_de(s, b, KIT_ALIMENTOS, p),
            lambda: puntaje.encolar_recalculo_de_programa(s, p),
        ):
            with pytest.raises(Prohibido):
                llamada()


def test_ca13_la_unica_ruta_publica_no_trae_puntajes_individuales(api, personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        puntaje.recalcular(s, UUID(ids.b("z3-09")))  # hay puntajes guardados cuando se consulta lo público
    r = api.get("/api/observatorio/cifras")
    assert r.status_code == 200
    assert not any(p in r.text.lower() for p in PALABRAS_DEL_PUNTAJE)


def test_ca13_ninguna_otra_ruta_sale_sin_sesion_salvo_la_salud_y_las_cifras(api):
    abiertas = []
    for path, metodos in crear_app().openapi()["paths"].items():
        if "get" in metodos and "{" not in path and api.get(path).status_code not in (401, 403, 404, 405, 422):
            abiertas.append(path)
    # El catálogo de oferta es público: datos de las entidades con su fuente, sin datos personales (ADR 0016).
    # El saludo de Don Dato es texto curado, sin datos (ADR 0015).
    assert sorted(abiertas) == ["/api/asistente/bienvenida", "/api/conversacion/aviso", "/api/health", "/api/hello",
                                "/api/observatorio/cifras", "/api/oferta/ofertas"]
    for abierta in ("/api/conversacion/aviso", "/api/asistente/bienvenida"):
        assert not any(p in api.get(abierta).text.lower() for p in PALABRAS_DEL_PUNTAJE)


# ------------------------------------------------------------------------ CA-18

SECRETOS_DE_B = ("Fundación", "Fundacion", "Esperanza", "fundacion_esperanza", "archivo_secreto_de_b.csv", "12345678",
                 "2026-12-02", "2026-11-22")


def _secretos(ids) -> list[str]:
    return [ids.org_b, ids.b("diego_b"), *SECRETOS_DE_B]


def _agregar_evidencia_de_b(personas, ids, tipo: str = KIT_ALIMENTOS) -> None:
    """Una ayuda histórica más de Diego en la Fundación, con su documento (así la cruza la simulación) y un monto."""
    with datos.sesion(personas["entidad_b"]) as sb:
        diego = identidad.obtener_beneficiario(sb, ids.b("diego_b"))
        sb.repo("ingesta").insertar("registro_ayuda", {
            "beneficiario_id": ids.b("diego_b"), "seudonimo_documento": diego["seudonimo_documento"],
            "version_llave": diego["version_llave"], "ciudad": "Cali", "tipo_apoyo": tipo, "fecha": "2026-12-02",
            "estado_entrega": "entregado", "archivo_origen": "archivo_secreto_de_b.csv", "certeza": 0.8, "monto_cop": 12345678})


def test_ca18_la_entidad_a_no_obtiene_nada_de_la_entidad_b_ni_por_la_api_ni_por_lo_guardado(api, personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        antes = puntaje_de(s, ids, "z3-07")
    _agregar_evidencia_de_b(personas, ids)  # B tiene ahora dos evidencias de Diego, una confirmada y una histórica
    with datos.sesion(personas["entidad_a"]) as s:
        despues = puntaje_de(s, ids, "z3-07")
        puntaje.recalcular(s, UUID(ids.b("z3-07")))
        guardado = puntaje.historial_de(s, UUID(ids.b("z3-07")), KIT_ALIMENTOS, UUID(ids.programa("a3")))
        ordenado = puntaje.puntajes_ordenados(s, UUID(ids.programa("a3")), [UUID(ids.b("z3-07"))])
    por_la_api = api.get(ruta(ids, "z3-07"), headers=cab(personas["entidad_a"]), params=parametros_de(ids))
    assert por_la_api.status_code == 200
    for fuente in (antes, despues, guardado, ordenado, por_la_api.json()):
        texto = json.dumps(fuente, ensure_ascii=False)
        for secreto in _secretos(ids):
            assert secreto not in texto, secreto
    assert por_la_api.json() == despues


def test_ca18_la_cantidad_de_evidencias_de_b_no_se_deja_ver_solo_el_efecto_en_el_total(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        una = puntaje_de(s, ids, "z3-07")
    _agregar_evidencia_de_b(personas, ids)
    with datos.sesion(personas["entidad_a"]) as s:
        dos = puntaje_de(s, ids, "z3-07")
    ajena = {"origen": "otra entidad", "tipo": "evidencia de otra entidad", "cuenta": True}
    assert [m for m in una["motivos"] if m["origen"] == "otra entidad"] == [ajena]
    assert [m for m in dos["motivos"] if m["origen"] == "otra entidad"] == [ajena]
    assert una["motivos"] == dos["motivos"], "la lista de motivos no cambia con la cantidad de evidencias ajenas"
    assert una["probabilidad"] == pytest.approx(0.95) and dos["probabilidad"] == pytest.approx(1 - 0.05 * 0.20)


SONDA = "subsidio de transporte"  # un apoyo que la Alcaldía no ofrece y que la Fundación sí registró para Diego


def test_ca18_un_tipo_de_apoyo_que_la_entidad_no_ofrece_no_sirve_para_sondear_a_otra(api, personas, ids, monkeypatch):
    _agregar_evidencia_de_b(personas, ids, tipo=SONDA)
    with monkeypatch.context() as sin_control:  # sin la validación, el sondeo funciona: la prueba tiene dientes
        sin_control.setattr(calculo, "exigir_tipo_ofrecido", lambda *_: None)
        with datos.sesion(personas["entidad_a"]) as s:
            fuga = puntaje.puntaje_de(s, UUID(ids.b("z3-07")), SONDA, UUID(ids.programa("a3")))
    assert fuga is not None and fuga["probabilidad"] == pytest.approx(0.80), "sin el control se vería qué recibió en B"
    with datos.sesion(personas["entidad_a"]) as s:
        for tipo in (SONDA, "tipo inventado", ""):
            with pytest.raises(ValorInvalido, match="ningún programa de la entidad"):
                puntaje.puntaje_de(s, UUID(ids.b("z3-07")), tipo, UUID(ids.programa("a3")))
        # Los tipos de sus propios programas y sus sinónimos del catálogo siguen siendo válidos.
        for tipo in (KIT_ALIMENTOS, "Kit de Mercado", "kit de recuperación"):
            assert puntaje.puntaje_de(s, UUID(ids.b("z3-07")), tipo, UUID(ids.programa("a3"))) is not None
    for tipo in (SONDA, "tipo inventado"):
        r = api.get(ruta(ids, "z3-07"), headers=cab(personas["entidad_a"]), params=parametros_de(ids, tipo=tipo))
        assert r.status_code == 422
        assert not any(p in r.text.lower() for p in ("probabilidad", "motivos", "evidencia", "0.8"))
    # La Fundación pide lo suyo, con su propio programa, y la validación no la afecta.
    with datos.sesion(personas["entidad_b"]) as s:
        assert puntaje.puntaje_de(s, UUID(ids.b("diego_b")), KIT_ALIMENTOS, UUID(ids.programa("b"))) is not None


def test_ca18_la_evidencia_ajena_que_no_cuenta_no_se_muestra(personas, ids):
    # Para la Fundación, Diego tiene una entrega confirmada propia y una programada de la Alcaldía: la
    # programada pesa 0, no cuenta y no aparece; el valor sale solo de lo propio.
    with datos.sesion(personas["entidad_b"]) as s:
        fila = puntaje.puntaje_de(s, UUID(ids.b("diego_b")), KIT_ALIMENTOS, UUID(ids.programa("b")))
    assert fila is not None and fila["probabilidad"] == pytest.approx(0.95)
    assert [m["origen"] for m in fila["motivos"]] == ["propia"]
    texto = json.dumps(fila, ensure_ascii=False)
    for dato in (ids.org_a, "Alcaldía", "Alcaldia", "alcaldia_historico", ids.b("z3-07")):
        assert dato not in texto, dato


def test_ca18_una_entidad_no_pide_el_puntaje_ni_el_historial_de_una_persona_de_otra(api, personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        puntaje.recalcular(s, UUID(ids.b("z3-09")))  # Fabio es solo de la Alcaldía
    with datos.sesion(personas["entidad_b"]) as s:
        assert puntaje.puntaje_de(s, UUID(ids.b("z3-09")), KIT_ALIMENTOS, UUID(ids.programa("b"))) is None
        assert puntaje.puntajes_ordenados(s, UUID(ids.programa("b")), [UUID(ids.b("z3-09"))])[0]["motivos"] == []
    r = api.get(ruta(ids, "z3-09"), headers=cab(personas["entidad_b"]), params=parametros_de(ids, "b"))
    assert r.status_code == 404


# ------------------------------------------------------------------------ CA-14

def test_ca14_un_beneficiario_con_puntaje_alto_se_anade_a_una_jornada_sin_restriccion(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        personas_altas = ("z3-01", "z3-02", "z3-07", "z3-08")  # 0,95 propia, 0,95 propia, 0,95 de otra entidad y 0,90
        alto = [UUID(ids.b(p)) for p in personas_altas]
        jornada = nueva_jornada(s, ids, "a3", date(2026, 12, 20))
        assert min(puntaje_de(s, ids, p)["probabilidad"] for p in personas_altas) >= 0.90
        creadas = entregas.incluir_en_jornada(s, UUID(jornada["id"]), alto)
        quedan = {c["beneficiario_id"] for c in entregas.candidatos_de_jornada(s, UUID(nueva_jornada(s, ids, "a3", date(2026, 12, 21))["id"]))}
    assert [e["beneficiario_id"] for e in creadas] == [str(b) for b in alto]
    assert {str(b) for b in alto} <= quedan, "los de puntaje alto siguen apareciendo como candidatos, al final de la lista"


def test_ca14_ni_el_codigo_ni_la_configuracion_tienen_un_umbral_que_filtre_por_puntaje():
    comparados = []
    for archivo in sorted(MODULO.glob("*.py")):
        for nodo in ast.walk(ast.parse(archivo.read_text(encoding="utf-8"))):
            if isinstance(nodo, ast.Compare) and any(isinstance(o, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)) for o in nodo.ops):
                texto = ast.unparse(nodo)
                if any(p in texto for p in ("probabilidad", "porcentaje", "puntaje")):
                    comparados.append(f"{archivo.name}: {texto}")
    assert comparados == []
    for configuracion in sorted(SRC.glob("appsettings*.json")):
        texto = configuracion.read_text(encoding="utf-8").lower()
        assert not any(p in texto for p in ("umbral_de_puntaje", "puntaje_maximo", "puntaje_minimo", "excluir_por_puntaje"))


# ------------------------------------------------------------------------ CA-17

def test_ca17_el_modulo_no_importa_los_internos_de_otro_y_no_toca_la_base_ni_los_archivos():
    problemas = []
    for archivo in sorted(MODULO.rglob("*.py")):
        relativa = str(archivo.relative_to(SRC))
        problemas += [f"{relativa}: {m}" for m in violaciones_de_modulo("puntaje", relativa, archivo.read_text(encoding="utf-8"))]
    assert problemas == []


def test_ca17_el_calculo_lee_por_los_contratos_de_los_demas_nunca_por_su_repositorio_ni_abre_archivos():
    for archivo in sorted(MODULO.glob("*.py")):
        arbol = ast.parse(archivo.read_text(encoding="utf-8"))
        for nodo in ast.walk(arbol):
            if isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Attribute):
                assert nodo.func.attr != "repo", f"{archivo.name}: lee la tabla de otro módulo sin pasar por su contrato"
            if isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Name):
                assert nodo.func.id not in ("open", "exec", "eval"), archivo.name


def test_el_modulo_no_trae_migraciones_que_borren_nada():
    sql = sorted((MODULO / "migraciones").glob("*.sql"))
    for archivo in sql:
        texto = archivo.read_text(encoding="utf-8").lower()
        assert not any(p in texto for p in ("delete ", "truncate", "drop table", "drop column"))
