"""Ingesta y conciliación simuladas, con los tres archivos de ejemplo de la semilla."""

from __future__ import annotations

import base64
import json
from uuid import UUID

import pytest

from app.modulos.conciliacion import contrato as conciliacion
from app.modulos.identidad import contrato as identidad
from app.modulos.ingesta import contrato as ingesta
from app.nucleo import datos, eventos, seudonimo
from app.nucleo.claims import Claims
from app.nucleo.datos.protocolo import Conflicto, NoEncontrado, Prohibido, ValorInvalido
from app.nucleo.datos.semilla import DIR_SEMILLA

from .conftest import documento

pytestmark = pytest.mark.usefixtures("llaves_de_ejemplo")

ARCHIVOS = DIR_SEMILLA / "archivos"
COMA = "fundacion_esperanza_diciembre_ficticio.csv"
PUNTO_Y_COMA = "alcaldia_historico_ficticio.csv"
XLSX = "gremio_comerciantes_ficticio.xlsx"


def contenido(nombre: str) -> bytes:
    return (ARCHIVOS / nombre).read_bytes()


# Con el contrato real (#15) el XLSX ya no se adivina: trae dos hojas y dos columnas caen en el mismo campo
# (Establecimiento y Localidad), así que la persona elige la hoja y deja Localidad sin usar y Concepto como tipo de apoyo.
DECISIONES = {XLSX: {"hoja": "Ayudas", "mapeo": {5: None, 7: "tipo_apoyo"}}}


def previsualizar(sesion, nombre: str) -> dict:
    return ingesta.previsualizar_importacion(
        sesion, nombre_archivo=nombre, contenido=contenido(nombre), **DECISIONES.get(nombre, {}))


def importar(sesion, nombre: str, certeza: float = 0.8) -> UUID:
    return ingesta.confirmar_importacion(
        sesion, nombre_archivo=nombre, contenido=contenido(nombre), certeza_fuente=certeza, **DECISIONES.get(nombre, {}))


def campos(prev: dict) -> dict[str, str | None]:
    return {m["encabezado"]: m["campo"] for m in prev["mapeo"]}


# ------------------------------------------------------------- mapeo asistido

def test_los_tres_archivos_traen_encabezados_distintos_y_cada_uno_se_mapea_sin_editarlo(personas):
    with datos.sesion(personas["entidad_b"]) as s:
        a, b, c = (previsualizar(s, n) for n in (COMA, PUNTO_Y_COMA, XLSX))
    assert (a["formato"], b["formato"], c["formato"]) == ("csv", "csv", "xlsx")
    assert len({tuple(x["encabezados"]) for x in (a, b, c)}) == 3
    for prev in (a, b, c):
        asignados = [m["campo"] for m in prev["mapeo"] if m["campo"]]
        assert len(asignados) == len(set(asignados)), "un campo de TRAZA no se asigna a dos columnas"
        assert {"documento", "ciudad", "tipo_apoyo"} <= set(asignados)
    assert campos(a)["Cédula"] == "documento" and campos(a)["Tipo de ayuda"] == "tipo_apoyo"
    assert campos(b)["Documento"] == "documento" and campos(b)["Monto (COP)"] == "monto_cop"
    assert campos(b)["Tipo Doc"] == "tipo_documento" and campos(c)["NIT / CC"] == "documento"


def test_una_columna_dudosa_queda_sin_mapear_y_no_se_adivina(personas):
    with datos.sesion(personas["entidad_b"]) as s:
        b, c = previsualizar(s, PUNTO_Y_COMA), previsualizar(s, XLSX)
    assert set(b["sin_mapear"]) == {"Observaciones", "Código interno"}
    # Localidad puede ser barrio o ciudad: lo asigna la entidad. Las reglas la confunden con el negocio y la
    # persona la deja sin usar (ver test_ingesta_contrato: el conflicto se exige resolver antes de guardar).
    assert set(c["sin_mapear"]) == {"Localidad", "Cant.", "¿Entregado?"}
    assert campos(c)["Localidad"] is None


def test_un_titulo_antes_de_los_encabezados_no_los_confunde(personas):
    with datos.sesion(personas["entidad_b"]) as s:
        c = previsualizar(s, XLSX)
    assert c["encabezados"][0] == "NIT / CC" and c["filas_leidas"] == 8


# Las filas en blanco las salta el lector y ya no se cuentan.
@pytest.mark.parametrize("nombre,leidas,validas", [(COMA, 14, 6), (PUNTO_Y_COMA, 11, 6), (XLSX, 8, 4)])
def test_las_filas_con_errores_quedan_marcadas_y_el_resto_pasa(personas, nombre, leidas, validas):
    with datos.sesion(personas["entidad_b"]) as s:
        prev = previsualizar(s, nombre)
    assert (prev["filas_leidas"], prev["filas_validas"]) == (leidas, validas)
    assert len(prev["filas_con_problemas"]) == leidas - validas
    assert all(e["motivos"] and all(e["motivos"]) for e in prev["filas_con_problemas"])


def test_los_errores_tipicos_se_nombran_con_su_motivo(personas):
    with datos.sesion(personas["entidad_b"]) as s:
        por_archivo = {n: previsualizar(s, n) for n in (COMA, PUNTO_Y_COMA, XLSX)}

    def motivos(nombre: str) -> set[str]:
        return {m for e in por_archivo[nombre]["filas_con_problemas"] for m in e["motivos"]}

    assert motivos(COMA) == {
        "La fecha no es válida.", "El monto no es válido.", "Falta la ciudad.", "Falta el tipo de apoyo.",
        "El documento no es válido.", "El teléfono no es válido.", "Duplicada de la fila 4.",
    }
    assert motivos(PUNTO_Y_COMA) == {
        "El tipo de documento no es válido.", "El documento no es válido.", "La fecha no es válida.",
        "El monto no es válido.",
    }
    assert motivos(XLSX) == {
        "La fecha no es válida.", "Falta el tipo de apoyo.", "El documento no es válido.", "Duplicada de la fila 1.",
    }


def test_la_vista_previa_no_trae_documentos_nombres_ni_telefonos(personas):
    with datos.sesion(personas["entidad_b"]) as s:
        for nombre in (COMA, PUNTO_Y_COMA, XLSX):
            texto = json.dumps(previsualizar(s, nombre), ensure_ascii=False)
            assert not any(dato in texto for dato in ("1000000003", "3000000003", "Pedro", "Persona"))
    # Lo que se ve de las celdas es su forma: dígitos como 9, letras como a o A.
    with datos.sesion(personas["entidad_b"]) as s:
        assert previsualizar(s, COMA)["forma_de_celdas"][0][:3] == ["9999999999", "Aaaaa Aaaaaa…", "9999999999"]


def test_se_leen_las_codificaciones_y_formatos_de_los_archivos(personas):
    crudo = contenido(PUNTO_Y_COMA)
    assert b"\xc3" not in crudo[:200], "este archivo se guarda en Windows-1252, no en UTF-8"
    with datos.sesion(personas["entidad_b"]) as s:
        assert "Teléfono" in previsualizar(s, PUNTO_Y_COMA)["encabezados"]
        assert "Cédula" in previsualizar(s, COMA)["encabezados"]


@pytest.mark.parametrize("nombre,cuerpo", [("vacio.csv", b""), ("datos.pdf", b"%PDF-1.4"), ("roto.xlsx", b"no es un zip")])
def test_un_archivo_que_no_se_puede_leer_se_rechaza(personas, nombre, cuerpo):
    with datos.sesion(personas["entidad_b"]) as s:
        with pytest.raises(ValorInvalido):
            ingesta.previsualizar_archivo(s, nombre_archivo=nombre, contenido=cuerpo)


# --------------------------------------------------------------- importación

def test_importar_guarda_solo_las_filas_sin_problemas_con_su_origen_y_certeza(personas):
    recibidos = []
    eventos.suscribir(eventos.ImportacionGuardada, lambda e, s: recibidos.append(e))
    with datos.sesion(personas["entidad_b"]) as s:
        importacion = importar(s, COMA, certeza=0.95)
        registros = ingesta.registros_de_importacion(s, importacion)
        resumen = ingesta.resumen_importacion(s, importacion)
    assert len(registros) == 6 == resumen["guardadas"] and resumen["con_problemas"] == 8
    assert {r["archivo_origen"] for r in registros} == {COMA}
    assert {r["certeza"] for r in registros} == {0.9}, "la certeza de la fuente se topa en 0,90"
    assert {r["organizacion_id"] for r in registros} == {str(personas["entidad_b"].organizacion_id)}
    assert [(e.importacion_id, e.organizacion_id) for e in recibidos] == [(importacion, personas["entidad_b"].organizacion_id)]
    assert sum(1 for r in registros if r["seudonimo_documento"] is None) == 1  # la fila sin documento no se inventa


def test_importar_guarda_el_documento_como_seudonimo_y_el_contacto_cifrado(personas):
    with datos.sesion(personas["entidad_b"]) as s:
        importacion = importar(s, COMA)
        registros = ingesta.registros_de_importacion(s, importacion)
    texto = json.dumps(registros)
    assert "1000000901" not in texto and "3000000901" not in texto
    uno = next(r for r in registros if r["seudonimo_documento"] == base64.b64encode(seudonimo.seudonimo_documento("CC", "1000000901")[0]).decode())
    contacto = json.loads(seudonimo.descifrar_campo(
        base64.b64decode(uno["contacto_cifrado"]), tabla="registro_ayuda", campo="contacto_cifrado", id_fila=uno["id"]))
    assert contacto["telefono"] == "3000000901"
    assert (uno["monto_cop"], uno["fecha"], uno["tipo_apoyo"], uno["estado_entrega"]) == (300000, "2026-12-01", "bono de arriendo", "entregado")


def test_los_tipos_de_apoyo_y_formatos_distintos_se_normalizan(personas):
    with datos.sesion(personas["entidad_b"]) as s:
        registros = ingesta.registros_de_importacion(s, importar(s, COMA))
    assert {r["tipo_apoyo"] for r in registros} == {"kit de alimentos", "bono de arriendo"}  # "Mercado" es kit de alimentos
    assert {r["fecha"] for r in registros} == {"2026-12-02", "2026-12-03", "2026-12-05", "2026-12-01", "2026-11-28", "2026-12-04"}
    assert {r["monto_cop"] for r in registros} == {150000, 300000}  # "$ 150.000" y "300.000,00"


def test_repetir_la_importacion_no_duplica_registros(personas):
    with datos.sesion(personas["entidad_b"]) as s:
        primera = importar(s, COMA)
        antes = len(ingesta.listar_registros_de_ayuda(s))
        segunda = importar(s, COMA)
        despues = len(ingesta.listar_registros_de_ayuda(s))
        resumen = ingesta.resumen_importacion(s, segunda)
    assert primera == segunda and antes == despues
    assert (resumen["guardadas"], resumen["ya_existian"]) == (0, 6)


def test_otro_contenido_o_otra_organizacion_es_otra_importacion(personas):
    with datos.sesion(personas["entidad_b"]) as s:
        a = importar(s, COMA)
        otra = ingesta.importar_archivo(s, nombre_archivo=COMA, contenido=contenido(COMA) + b"\n", certeza_fuente=0.8)
    with datos.sesion(personas["entidad_a"]) as s:
        propia = importar(s, COMA)
    assert len({a, otra, propia}) == 3


def test_el_resumen_y_los_registros_de_una_importacion_son_de_su_organizacion(personas):
    with datos.sesion(personas["entidad_b"]) as s:
        importacion = importar(s, COMA)
    with datos.sesion(personas["entidad_a"]) as s:
        assert ingesta.resumen_importacion(s, importacion) is None
        assert ingesta.registros_de_importacion(s, importacion) == []


def test_importar_exige_entidad_y_una_certeza_valida(personas):
    for quien in ("entregador_a", "comerciante_a"):
        with datos.sesion(personas[quien]) as s, pytest.raises(Prohibido):
            importar(s, COMA)
    with datos.sesion(personas["entidad_b"]) as s:
        for malo in (-0.1, 1.5, "alta", True):
            with pytest.raises(ValorInvalido):
                importar(s, COMA, certeza=malo)


def test_la_importacion_deja_su_rastro_sin_datos_personales(personas):
    with datos.sesion(personas["admin_a"]) as s:
        importar(s, PUNTO_Y_COMA)
        from app.modulos.auditoria import contrato as auditoria

        hechos = [h for h in auditoria.consultar(s) if h["accion"] == "importacion.guardar"]
    assert len(hechos) == 1 and hechos[0]["detalle"]["guardadas"] == 6
    assert "1000000" not in json.dumps(hechos)


def test_el_xlsx_y_el_csv_con_punto_y_coma_se_importan_como_el_csv_con_coma(personas):
    with datos.sesion(personas["entidad_a"]) as s:
        a, b = importar(s, PUNTO_Y_COMA), importar(s, XLSX)
        assert len(ingesta.registros_de_importacion(s, a)) == 6 and len(ingesta.registros_de_importacion(s, b)) == 4
        grande = next(r for r in ingesta.registros_de_importacion(s, a) if r["monto_cop"] == 1500000)
        assert grande["tipo_apoyo"] == "kit de recuperación" and grande["fecha"] == "2026-12-01"
        hoja = ingesta.registros_de_importacion(s, b)
        assert {r["fecha"] for r in hoja} == {"2026-12-04", "2026-12-05"} and {r["monto_cop"] for r in hoja} == {300000, 150000}


# -------------------------------------------------------- registros de ayuda

def test_registros_de_ayuda_de_trae_solo_los_vinculados_de_la_organizacion(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        elena = ingesta.registros_de_ayuda_de(s, UUID(ids.b("z3-08")))
        assert [r["archivo_origen"] for r in elena] == ["alcaldia_historico_ficticio.csv"]
        assert ingesta.registros_de_ayuda_de(s, UUID(ids.b("z3-09"))) == []  # Fabio: coincidencia sin confirmar
    with datos.sesion(personas["entidad_b"]) as s:
        assert ingesta.registros_de_ayuda_de(s, UUID(ids.b("z3-08"))) == []
        assert len(ingesta.registros_de_ayuda_de(s, UUID(ids.b("lucia")))) == 2


# ---------------------------------------------------------------- conciliación

def importar_a(personas) -> UUID:
    with datos.sesion(personas["entidad_a"]) as s:
        return importar(s, PUNTO_Y_COMA, certeza=0.7)


def test_la_conciliacion_propone_por_coincidencia_exacta_de_seudonimo_y_nada_mas(personas, ids):
    importacion = importar_a(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        coincidencias = conciliacion.buscar_coincidencias(s, importacion)
    por_documento = [c for c in coincidencias if c["motivos"][0]["campo"] == "documento" and c["motivos"][0]["aporte"] > 0]
    assert {c["beneficiario_id"] for c in por_documento} == {ids.b(k) for k in ("z3-09", "z3-11", "z1-01", "z1-02", "z2-01")}
    assert all(c["puntaje"] == 1.0 and c["banda"] == "muy alta" and c["estado"] == "pendiente" for c in por_documento)
    assert all(c["accion"] == "proponer_vinculacion" for c in por_documento)
    assert all(c["motivos"][0] == {"campo": "documento", "tipo": "exacta", "peso": 1.0, "similitud": 1.0, "aporte": 1.0}
               for c in por_documento)
    # El documento 1000000999 no está en el padrón: ese registro no tiene coincidencia por documento.
    assert len({c["registro_ayuda_id"] for c in por_documento}) == 5
    # Con el motor real, un registro que ya coincide por documento con una persona comparte además el teléfono y un
    # nombre parecido con otra persona del padrón: esa segunda coincidencia solo llega a revisión humana (banda media).
    otras = [c for c in coincidencias if c not in por_documento]
    assert len(otras) == 1
    assert (otras[0]["banda"], otras[0]["accion"], otras[0]["estado"]) == ("media", "revision_humana", "pendiente")
    del_documento = {c["beneficiario_id"] for c in por_documento if c["registro_ayuda_id"] == otras[0]["registro_ayuda_id"]}
    assert len(del_documento) == 1 and otras[0]["beneficiario_id"] not in del_documento
    assert next(m for m in otras[0]["motivos"] if m["campo"] == "documento")["aporte"] == 0.0
    assert next(m for m in otras[0]["motivos"] if m["campo"] == "telefono")["aporte"] > 0.0


def test_ninguna_vinculacion_se_crea_sin_la_confirmacion_de_una_persona(personas, ids):
    importacion = importar_a(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        conciliacion.buscar_coincidencias(s, importacion)
        assert ingesta.registros_de_ayuda_de(s, UUID(ids.b("z3-11"))) == []


def test_confirmar_vincula_el_registro_y_publica_el_evento(personas, ids):
    importacion = importar_a(personas)
    recibidos = []
    eventos.suscribir(eventos.CoincidenciaResuelta, lambda e, s: recibidos.append(e))
    with datos.sesion(personas["entidad_a"]) as s:
        gina = next(c for c in conciliacion.buscar_coincidencias(s, importacion) if c["beneficiario_id"] == ids.b("z3-11"))
        resuelta = conciliacion.resolver_coincidencia(s, UUID(gina["id"]), "confirmada")
        assert resuelta["estado"] == "confirmada"
        vinculados = ingesta.registros_de_ayuda_de(s, UUID(ids.b("z3-11")))
        assert [r["id"] for r in vinculados] == [gina["registro_ayuda_id"]]
        # Repetir la misma resolución no cambia nada ni publica otro evento; la contraria es un conflicto.
        assert conciliacion.resolver_coincidencia(s, UUID(gina["id"]), "confirmada")["estado"] == "confirmada"
        with pytest.raises(Conflicto):
            conciliacion.resolver_coincidencia(s, UUID(gina["id"]), "rechazada")
        otra_vez = {c["id"]: c["estado"] for c in conciliacion.buscar_coincidencias(s, importacion)}
        assert otra_vez[gina["id"]] == "confirmada"
    assert [(e.coincidencia_id, e.resolucion) for e in recibidos] == [(UUID(gina["id"]), "confirmada")]


def test_rechazar_la_deja_sin_vinculo_y_se_recuerda(personas, ids):
    importacion = importar_a(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        camila = next(c for c in conciliacion.buscar_coincidencias(s, importacion) if c["beneficiario_id"] == ids.b("z2-01"))
        assert conciliacion.resolver_coincidencia(s, UUID(camila["id"]), "rechazada")["estado"] == "rechazada"
        assert ingesta.registros_de_ayuda_de(s, UUID(ids.b("z2-01"))) == []
        estados = {c["id"]: c["estado"] for c in conciliacion.coincidencias_de(s, UUID(ids.b("z2-01")))}
        assert estados[camila["id"]] == "rechazada"
        with pytest.raises(Conflicto):
            conciliacion.resolver_coincidencia(s, UUID(camila["id"]), "confirmada")


def test_resolver_exige_una_persona_de_la_entidad_y_una_resolucion_valida(personas):
    importacion = importar_a(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        una = conciliacion.buscar_coincidencias(s, importacion)[0]
        with pytest.raises(ValorInvalido):
            conciliacion.resolver_coincidencia(s, UUID(una["id"]), "tal vez")  # type: ignore[arg-type]
        with pytest.raises(NoEncontrado):
            conciliacion.resolver_coincidencia(s, UUID(int=1), "confirmada")
    for quien in ("entregador_a", "comerciante_a"):
        with datos.sesion(personas[quien]) as s, pytest.raises(Prohibido):
            conciliacion.resolver_coincidencia(s, UUID(una["id"]), "confirmada")
    sin_persona = Claims(None, personas["entidad_a"].organizacion_id, "entidad")
    with datos.sesion(sin_persona) as s, pytest.raises(Prohibido):
        conciliacion.resolver_coincidencia(s, UUID(una["id"]), "confirmada")


def test_otra_entidad_no_ve_ni_resuelve_las_coincidencias_ajenas(personas):
    importacion = importar_a(personas)
    with datos.sesion(personas["entidad_a"]) as s:
        una = conciliacion.buscar_coincidencias(s, importacion)[0]
    with datos.sesion(personas["entidad_b"]) as s:
        with pytest.raises(NoEncontrado):
            conciliacion.buscar_coincidencias(s, importacion)
        with pytest.raises(NoEncontrado):
            conciliacion.resolver_coincidencia(s, UUID(una["id"]), "confirmada")


def test_una_importacion_sin_coincidencias_devuelve_lista_vacia_y_una_inexistente_falla(personas):
    with datos.sesion(personas["entidad_b"]) as s:
        importacion = importar(s, XLSX)  # ninguna persona del padrón de la Fundación
        assert conciliacion.buscar_coincidencias(s, importacion) == []
        with pytest.raises(NoEncontrado):
            conciliacion.buscar_coincidencias(s, UUID(int=7))


# ----------------------------------------------------------- cruce entre entidades

@pytest.mark.parametrize("doc,apoyo,esperado", [
    ("1000000001", "kit de alimentos", "posible duplicado"),    # la Fundación le entregó un kit de alimentos a Juan
    ("1000000001", "kit de recuperación", "posible complemento"),
    ("1000000001", "Kit de Alimentos", "posible duplicado"),
    (documento("z2-01"), "bono de arriendo", "posible duplicado"),    # Camila: bono de arriendo en la Fundación
    (documento("z2-01"), "kit de alimentos", "posible complemento"),
    ("1000000002", "kit de alimentos", None),                   # Marta: nada en otra entidad
    ("1000000999", "kit de alimentos", None),                   # no está en el padrón de la Alcaldía
    ("1000000003", "kit de alimentos", None),                   # Pedro es de la Fundación, no del padrón de la Alcaldía
])
def test_clasificar_cruce_devuelve_solo_la_clase(personas, doc, apoyo, esperado):
    with datos.sesion(personas["entidad_a"]) as s:
        resultado = conciliacion.clasificar_cruce(s, "CC", doc, apoyo)
    assert resultado == esperado
    assert resultado is None or isinstance(resultado, str) and resultado in ("posible duplicado", "posible complemento")


def test_el_cruce_cuenta_las_entregas_de_la_otra_entidad_no_solo_sus_archivos(personas):
    # Diego tiene una entrega confirmada de kit de alimentos en la Fundación y ningún registro de ayuda allá.
    with datos.sesion(personas["entidad_a"]) as s:
        assert conciliacion.clasificar_cruce(s, "CC", documento("diego_b"), "kit de alimentos") == "posible duplicado"
        assert conciliacion.clasificar_cruce(s, "CC", documento("diego_b"), "bono de arriendo") == "posible complemento"


def test_el_cruce_parte_del_padron_de_quien_pregunta_y_solo_lo_consulta_una_entidad(personas):
    with datos.sesion(personas["entidad_b"]) as s:
        assert conciliacion.clasificar_cruce(s, "CC", "1000000001", "kit de alimentos") is None  # Juan no es del padrón de B
    for quien in ("entregador_a", "comerciante_a"):
        with datos.sesion(personas[quien]) as s, pytest.raises(Prohibido):
            conciliacion.clasificar_cruce(s, "CC", "1000000001", "kit de alimentos")


# ------------------------------------------- señales del registro ciudadano (ADR 0006)

def senales(sesion) -> dict[str, dict]:
    return {f["registro_ciudadano_id"]: f for f in conciliacion.senales_de_registro_ciudadano(sesion)}


def test_la_entidad_ve_un_registro_ciudadano_solo_como_posible_duplicado_o_complemento(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        vistas = senales(s)
        # Camila ya está en el padrón de la Alcaldía: posible duplicado. La persona del registro de
        # ayuda "ajeno" no está en su padrón: posible complemento. La tercera no la conoce nadie.
        assert vistas[ids.ciudadano1]["clase"] == "posible duplicado"
        assert vistas[ids.ciudadano2]["clase"] == "posible complemento"
        assert ids.ciudadano3 not in vistas
        assert all(set(f) == {"registro_ciudadano_id", "clase", "senal"} and f["senal"] == "documento" for f in vistas.values())
        assert list(senales(s)) == sorted(vistas), "van ordenadas, sin nada que cambie entre llamadas"
        texto = json.dumps(list(vistas.values()))
        for dato in ("Ciudadan", "FICTICIO", "3000", "1000000", "Local", "CALI"):
            assert dato not in texto, dato
        # Ver la señal no abre el registro: sigue sin verlo.
        assert identidad.obtener_beneficiario(s, UUID(ids.ciudadano1)) is None


def test_la_entidad_que_ya_tomo_el_registro_no_recibe_la_senal_y_si_la_anula_vuelve(personas, ids):
    with datos.sesion(personas["entidad_b"]) as s:
        assert ids.ciudadano1 not in senales(s), "la Fundación ya lo tiene tomado"
        identidad.anular_toma(s, UUID(ids.toma_fundacion), "prueba de la señal (FICTICIO)")
        # Camila no está en el padrón de la Fundación, solo en uno de sus archivos: posible complemento.
        assert senales(s)[ids.ciudadano1]["clase"] == "posible complemento"


def test_con_la_senal_la_entidad_toma_el_registro_y_lo_ve_completo(personas, ids):
    with datos.sesion(personas["entidad_a"]) as s:
        elegido = senales(s)[ids.ciudadano2]
        assert identidad.obtener_beneficiario(s, UUID(elegido["registro_ciudadano_id"])) is None
        identidad.tomar_registro(s, UUID(elegido["registro_ciudadano_id"]), "Aparece en nuestro archivo histórico (FICTICIO)")
        assert identidad.obtener_beneficiario(s, UUID(ids.ciudadano2)) is not None
        assert ids.ciudadano2 not in senales(s)


def test_sin_registro_propio_de_la_persona_no_hay_senal_y_nadie_recorre_el_registro_ciudadano(personas, ids):
    from uuid import uuid4

    claims = Claims(uuid4(), None, "comerciante")
    with datos.sesion(claims) as s:
        from app.modulos.registro import contrato as registro

        creado = registro.registrar_comerciante(
            s, tipo_documento="CC", numero_documento="FICTICIO601", contacto={"telefono": "3000000601"},
            negocio={"nombre": "Local nuevo (FICTICIO)", "ubicacion": {"type": "Point", "coordinates": [-76.5309, 3.4512]}},
            acepta_tratamiento=True)
    for persona in ("entidad_a", "entidad_b", "admin_a"):
        with datos.sesion(personas[persona]) as s:
            assert creado["beneficiario_id"] not in senales(s), persona


def test_la_senal_es_solo_de_las_entidades(personas):
    for persona in ("comerciante_a", "entregador_a"):
        with datos.sesion(personas[persona]) as s, pytest.raises(Prohibido):
            conciliacion.senales_de_registro_ciudadano(s)
    with datos.sesion(Claims()) as s, pytest.raises(Prohibido):
        conciliacion.senales_de_registro_ciudadano(s)
