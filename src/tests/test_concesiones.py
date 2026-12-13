"""Concesión de lectura entre entidades (issue #12: CA-26, CL-11 y la parte de CA-27 sobre quién concede).

Decisión de producto del 2026-12-12: la concede el administrador de la entidad dueña del
padrón (A) a otra entidad (B), solo para leer los datos personales de ese padrón (hoy, la
tabla `beneficiario`), con vencimiento obligatorio y anulable con fecha, autor y motivo. No
da puntajes, coincidencias ni jornadas, y B nunca escribe en lo de A.

Cada prueba corre con JSON y con PostgreSQL (esta última se salta si no hay base). En JSON el
tiempo avanza con un reloj controlado; en PostgreSQL se mueven las fechas de la concesión con
la conexión del administrador, que es el único rol que puede corregir fechas.
"""

from __future__ import annotations

import base64
import json
import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from psycopg import errors

from app.modulos.conciliacion import contrato as conciliacion
from app.modulos.identidad import contrato
from app.nucleo import db, seudonimo
from app.nucleo.claims import SIN_CLAIMS, Claims
from app.nucleo.datos import esquema
from app.nucleo.datos.json_store import AlmacenJson
from app.nucleo.datos.postgres_store import AlmacenPostgres
from app.nucleo.datos.protocolo import Conflicto, NoEncontrado, Prohibido, RegistroAnulado, ValorInvalido
from app.nucleo.sesion import EnlaceNoEmitido

from .conftest import documento

# Tablas cuyas filas de otra organización se leen por concesión. Una tabla nueva que la use se
# declara aquí a propósito, con la decisión de producto detrás. Puntajes, coincidencias,
# jornadas y entregas no entran (CA-26).
LEIBLES_POR_CONCESION = {"beneficiario"}


class Reloj:
    def __init__(self) -> None:
        self.ahora = datetime(2026, 12, 12, 15, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.ahora


class Entorno:
    """Un backend con forma de pasar el tiempo y de anular o crear organizaciones, como lo haría el administrador."""

    def __init__(self, backend: str, almacen: Any, *, reloj: Reloj | None = None, base: Any = None) -> None:
        self.backend, self.almacen, self._reloj, self.base = backend, almacen, reloj, base

    def sesion(self, claims: Claims):
        return self.almacen.sesion(claims)

    def envejecer(self, delta: timedelta) -> None:
        if self._reloj is not None:
            self._reloj.ahora += delta
            return
        with self.base.admin() as conn:
            conn.execute("UPDATE traza.concesion SET creado_en = creado_en - %s, vence_en = vence_en - %s", (delta, delta))

    def anular_organizacion(self, org: str) -> None:
        if self.backend == "json":
            self.almacen._tablas["organizacion"][org].update(
                anulado_en=self._reloj().isoformat(), anulado_por=str(uuid.uuid4()), anulado_motivo="prueba de CL-11")
            return
        with self.base.admin() as conn:
            conn.execute("UPDATE traza.organizacion SET anulado_en = now(), anulado_por = gen_random_uuid(),"
                         " anulado_motivo = 'prueba de CL-11' WHERE id = %s", (org,))

    def crear_organizacion(self, nombre: str = "Tercera entidad (FICTICIA)") -> str:
        org = str(uuid.uuid4())
        if self.backend == "json":
            self.almacen._tablas["organizacion"][org] = {
                "id": org, "nombre": nombre, "tipo": "fundacion", "creado_en": self._reloj().isoformat(),
                "anulado_en": None, "anulado_por": None, "anulado_motivo": None}
            return org
        with self.base.admin() as conn:
            conn.execute("INSERT INTO traza.organizacion (id, nombre, tipo) VALUES (%s, %s, 'fundacion')", (org, nombre))
        return org


@pytest.fixture(params=["json", "postgres"])
def entorno(request) -> Iterator[Entorno]:
    if request.param == "json":
        reloj = Reloj()
        yield Entorno("json", AlmacenJson(reloj=reloj), reloj=reloj)
    else:
        base = request.getfixturevalue("base_pg")
        yield Entorno("postgres", AlmacenPostgres(pool=base.pool), base=base)


@pytest.fixture
def b(ids) -> str:
    return ids.org_b


def de(org: str, rol: str) -> Claims:
    return Claims(uuid.uuid4(), uuid.UUID(org), rol)


@pytest.fixture
def admin_a(personas) -> Claims:
    return personas["admin_a"]


@pytest.fixture
def admin_b(ids) -> Claims:
    return de(ids.org_b, "admin")


@pytest.fixture
def consulta_b(ids) -> Claims:
    return de(ids.org_b, "consulta")


def conceder(entorno: Entorno, admin: Claims, receptora: str, **kw) -> dict:
    with entorno.sesion(admin) as s:
        return contrato.conceder_lectura(s, organizacion_receptora_id=receptora, **kw)


def leer(entorno: Entorno, claims: Claims, tabla: str, modulo: str = "identidad", **kw) -> list[dict]:
    with entorno.sesion(claims) as s:
        return s.repo(modulo).listar(tabla, **kw)


def contrato_listar(entorno: Entorno, claims: Claims, **kw) -> list[dict]:
    with entorno.sesion(claims) as s:
        return contrato.listar_concesiones(s, **kw)


def beneficiarios(entorno: Entorno, claims: Claims) -> set[str]:
    return {f["id"] for f in leer(entorno, claims, "beneficiario")}


def duracion(concesion: dict) -> timedelta:
    return datetime.fromisoformat(concesion["vence_en"]) - datetime.fromisoformat(concesion["creado_en"])


def dura(concesion: dict, dias: int) -> bool:
    """Dura `dias` días, con la tolerancia del reloj de PostgreSQL (el vencimiento se calcula un instante antes)."""
    return abs(duracion(concesion) - timedelta(days=dias)) < timedelta(seconds=5)


def _beneficiarios_de(semilla, org: str) -> set[str]:
    return {f["id"] for f in semilla["beneficiario"] if f["organizacion_id"] == org and f["anulado_en"] is None}


@pytest.fixture
def padron_a(semilla, ids) -> set[str]:
    """Todo el padrón de A (la Alcaldía), sin anular."""
    return _beneficiarios_de(semilla, ids.org_a)


@pytest.fixture
def padron_b(semilla, ids) -> set[str]:
    """El padrón propio de B (la Fundación): lo que B puede conceder."""
    return _beneficiarios_de(semilla, ids.org_b)


@pytest.fixture
def propios_b(padron_b, ids) -> set[str]:
    """Lo que un usuario de B lee sin ninguna concesión: su padrón y el registro ciudadano que tomó."""
    return padron_b | {ids.ciudadano1}


# ------------------------------------------------------------------- CA-26, lectura

def test_sin_concesion_b_no_lee_el_padron_de_a(entorno, ids, personas, propios_b):
    assert beneficiarios(entorno, personas["entidad_b"]) == propios_b
    assert ids.pedro in propios_b and ids.juan not in propios_b


@pytest.mark.parametrize("quien", ["entidad_b", "admin_b", "consulta_b"])
def test_con_concesion_vigente_b_lee_el_padron_de_a_ademas_del_suyo(entorno, ids, personas, admin_a, admin_b, consulta_b, padron_a, propios_b, quien):
    conceder(entorno, admin_a, ids.org_b)
    claims = {"entidad_b": personas["entidad_b"], "admin_b": admin_b, "consulta_b": consulta_b}[quien]
    assert beneficiarios(entorno, claims) == padron_a | propios_b
    with entorno.sesion(claims) as s:
        fila = s.repo("identidad").obtener("beneficiario", ids.juan)
    assert fila is not None and fila["organizacion_id"] == ids.org_a


def test_la_concesion_no_alcanza_al_entregador_ni_al_comerciante_de_b(entorno, ids, admin_a):
    conceder(entorno, admin_a, ids.org_b)
    for rol in ("entregador", "comerciante"):
        assert beneficiarios(entorno, de(ids.org_b, rol)) == set(), rol


def test_la_concesion_es_de_un_solo_sentido(entorno, ids, personas, admin_a, padron_a):
    conceder(entorno, admin_a, ids.org_b)
    assert beneficiarios(entorno, personas["entidad_a"]) == padron_a


def test_la_concesion_no_da_acceso_a_una_tercera_entidad_ni_se_encadena(entorno, ids, admin_a, admin_b, padron_b):
    c = entorno.crear_organizacion()
    de_c = de(c, "entidad")
    conceder(entorno, admin_a, ids.org_b)
    assert beneficiarios(entorno, de_c) == set(), "A le concedió a B, no a C"
    conceder(entorno, admin_b, c)  # B concede a C lo que es de B
    assert beneficiarios(entorno, de_c) == padron_b, "C lee el padrón de B y no el de A, que B no le puede conceder"


@pytest.mark.parametrize("quien", ["entidad_b", "admin_b", "consulta_b"])
def test_b_nunca_escribe_en_el_padron_de_a(entorno, ids, personas, admin_a, admin_b, consulta_b, quien):
    conceder(entorno, admin_a, ids.org_b)
    claims = {"entidad_b": personas["entidad_b"], "admin_b": admin_b, "consulta_b": consulta_b}[quien]
    nuevo = {"organizacion_id": ids.org_a, "seudonimo_documento": bytes(32), "version_llave": 1}
    with pytest.raises(Prohibido):
        with entorno.sesion(claims) as s:
            s.repo("identidad").insertar("beneficiario", nuevo)
    with pytest.raises(Prohibido):
        with entorno.sesion(claims) as s:
            s.repo("identidad").actualizar("beneficiario", ids.juan, {"version_llave": 2})
    with pytest.raises(Prohibido):
        with entorno.sesion(claims) as s:
            s.repo("identidad").anular("beneficiario", ids.juan, "no me corresponde")
    with entorno.sesion(personas["entidad_a"]) as s:
        juan = s.repo("identidad").obtener("beneficiario", ids.juan)
    assert juan["anulado_en"] is None and juan["version_llave"] == 1


def test_un_beneficiario_anulado_de_a_no_se_lee_por_concesion(entorno, ids, personas, admin_a, padron_a, propios_b):
    conceder(entorno, admin_a, ids.org_b)
    with entorno.sesion(personas["entidad_a"]) as s:
        s.repo("identidad").anular("beneficiario", ids.marta, "dato duplicado (prueba)")
    esperado = (padron_a - {ids.marta}) | propios_b
    assert beneficiarios(entorno, personas["entidad_b"]) == esperado
    assert {f["id"] for f in leer(entorno, personas["entidad_b"], "beneficiario", incluir_anuladas=True)} == esperado


@pytest.mark.parametrize("quien", ["entidad_b", "admin_b", "consulta_b"])
def test_b_no_ve_nada_mas_de_a_ni_puntajes_ni_jornadas_ni_coincidencias(entorno, ids, personas, admin_a, admin_b, consulta_b, quien):
    """Con la concesión vigente, de todas las tablas solo el padrón de A cruza la frontera.

    Los registros de ayuda de A (`registro_ayuda`, de ingesta) siguen cerrados para B: abrirlos es
    cosa de ingesta, que agrega `traza.tiene_concesion` a su política y declara su tabla en
    `LEIBLES_POR_CONCESION`; mientras tanto esta prueba falla si otra tabla se abre sin decirlo.
    """
    with entorno.sesion(personas["entidad_a"]) as s:  # A tiene un registro de ayuda propio
        s.repo("ingesta").insertar("registro_ayuda", {
            "ciudad": "Cali", "tipo_apoyo": "mercado", "archivo_origen": "prueba-concesiones.csv"})
    conceder(entorno, admin_a, ids.org_b)
    claims = {"entidad_b": personas["entidad_b"], "admin_b": admin_b, "consulta_b": consulta_b}[quien]
    permitido = LEIBLES_POR_CONCESION | ({"concesion"} if quien == "admin_b" else set())
    with entorno.sesion(claims) as s:
        for t in esquema.TABLAS.values():
            ajenas = [f for f in s.repo(t.modulo).listar(t.nombre, incluir_anuladas=True)
                      if f.get("organizacion_id") == ids.org_a]
            if t.nombre in permitido:
                assert ajenas, f"{t.nombre}: la concesión debería abrir esta tabla"
            else:
                assert ajenas == [], f"{t.nombre}: no se lee por concesión"
        with pytest.raises(NoEncontrado):
            s.repo("entregas").actualizar("jornada", ids.jornada, {"nombre": "Otra (FICTICIA)"})


# ---------------------------------------------------- CA-26, vencida y anulada, y CL-11

def test_vencida_b_obtiene_cero_filas_del_padron_de_a(entorno, ids, personas, admin_a, padron_a, propios_b):
    conceder(entorno, admin_a, ids.org_b)
    entorno.envejecer(timedelta(days=29))
    assert beneficiarios(entorno, personas["entidad_b"]) == padron_a | propios_b, "faltaba un día"
    entorno.envejecer(timedelta(days=2))
    assert beneficiarios(entorno, personas["entidad_b"]) == propios_b


def test_anulada_b_obtiene_cero_filas_y_la_anulacion_deja_fecha_autor_y_motivo(entorno, ids, personas, admin_a, propios_b):
    c = conceder(entorno, admin_a, ids.org_b)
    with entorno.sesion(admin_a) as s:
        contrato.anular_concesion(s, c["id"], "se terminó el convenio de apoyo")
    assert beneficiarios(entorno, personas["entidad_b"]) == propios_b
    with entorno.sesion(admin_a) as s:
        (fila,) = contrato.listar_concesiones(s, incluir_anuladas=True)
    assert fila["id"] == c["id"], "la fila permanece: nada se borra"
    assert fila["anulado_por"] == str(admin_a.usuario_id) and fila["anulado_motivo"] == "se terminó el convenio de apoyo"
    assert fila["anulado_en"] is not None
    assert contrato_listar(entorno, admin_a) == []


@pytest.mark.parametrize("anulada", ["duena", "receptora"])
def test_si_se_anula_una_de_las_organizaciones_la_concesion_deja_de_valer(entorno, ids, personas, admin_a, padron_a, anulada):
    """CL-11: en la siguiente petición, sin tocar la concesión."""
    conceder(entorno, admin_a, ids.org_b)
    assert padron_a <= beneficiarios(entorno, personas["entidad_b"])
    entorno.anular_organizacion(ids.org_a if anulada == "duena" else ids.org_b)
    assert beneficiarios(entorno, personas["entidad_b"]) & padron_a == set()
    with entorno.sesion(admin_a) as s:
        assert [f["id"] for f in contrato.listar_concesiones(s)], "la concesión sigue registrada"


# ---------------------------------------------------------- quién concede (CA-27)

@pytest.mark.parametrize("quien", ["entidad_a", "consulta_a", "entregador_a", "comerciante_a"])
def test_solo_el_admin_concede(entorno, ids, personas, quien):
    claims = personas[quien] if quien in personas else de(ids.org_a, quien.split("_")[0])
    with pytest.raises(Prohibido):
        conceder(entorno, claims, ids.org_b)
    # Y tampoco escribiendo la fila a mano, sin pasar por el contrato.
    fila = {"organizacion_receptora_id": ids.org_b, "alcance": contrato.ALCANCE_DATOS_PERSONALES,
            "creado_por": str(claims.usuario_id), "vence_en": datetime(2027, 1, 1, tzinfo=timezone.utc)}
    with pytest.raises(Prohibido):
        with entorno.sesion(claims) as s:
            s.repo("identidad").insertar("concesion", fila)
    with entorno.sesion(Claims(uuid.uuid4(), uuid.UUID(ids.org_a), "admin")) as s:
        assert contrato.listar_concesiones(s) == []


def test_el_admin_de_b_no_concede_el_padron_de_a(entorno, ids, admin_b, propios_b):
    fila = {"organizacion_id": ids.org_a, "organizacion_receptora_id": ids.org_b,
            "alcance": contrato.ALCANCE_DATOS_PERSONALES, "creado_por": str(admin_b.usuario_id),
            "vence_en": datetime(2027, 1, 1, tzinfo=timezone.utc)}
    with pytest.raises(Prohibido):
        with entorno.sesion(admin_b) as s:
            s.repo("identidad").insertar("concesion", fila)
    assert beneficiarios(entorno, de(ids.org_b, "entidad")) == propios_b


def test_el_autor_de_la_concesion_es_quien_la_da(entorno, ids, admin_a):
    fila = {"organizacion_receptora_id": ids.org_b, "alcance": contrato.ALCANCE_DATOS_PERSONALES,
            "creado_por": str(uuid.uuid4()), "vence_en": datetime(2027, 1, 1, tzinfo=timezone.utc)}
    with pytest.raises(Prohibido):
        with entorno.sesion(admin_a) as s:
            s.repo("identidad").insertar("concesion", fila)


def test_la_tabla_de_concesiones_la_ven_solo_los_admins_de_las_dos_organizaciones(entorno, ids, personas, admin_a, admin_b):
    c = entorno.crear_organizacion()
    conceder(entorno, admin_a, ids.org_b)
    for claims in (admin_a, admin_b):
        assert len(leer(entorno, claims, "concesion")) == 1
    quienes = [personas["entidad_a"], personas["entidad_b"], personas["entregador_a"], personas["comerciante_a"],
               de(ids.org_a, "consulta"), de(ids.org_b, "consulta"), de(c, "admin"), SIN_CLAIMS]
    for claims in quienes:
        assert leer(entorno, claims, "concesion", incluir_anuladas=True) == [], claims.rol


@pytest.mark.parametrize("igual", [False, True], ids=["otro valor", "el mismo valor"])
@pytest.mark.parametrize("campo", ["vence_en", "organizacion_receptora_id", "creado_por", "alcance"])
def test_los_terminos_de_una_concesion_no_se_editan(entorno, ids, admin_a, campo, igual):
    """Ni cambiándolos ni reescribiéndolos igual: los dos backends responden lo mismo."""
    c = conceder(entorno, admin_a, ids.org_b)
    otro = {"vence_en": datetime(2027, 6, 1, tzinfo=timezone.utc), "organizacion_receptora_id": entorno.crear_organizacion(),
            "creado_por": str(uuid.uuid4()), "alcance": "datos_personales_padron"}[campo]
    with pytest.raises(ValorInvalido):
        with entorno.sesion(admin_a) as s:
            s.repo("identidad").actualizar("concesion", c["id"], {campo: c[campo] if igual else otro})
    assert leer(entorno, admin_a, "concesion") == [c]


def test_b_ve_la_concesion_pero_no_la_anula_y_un_operador_ni_la_ve(entorno, ids, personas, admin_a, admin_b, padron_a):
    c = conceder(entorno, admin_a, ids.org_b)
    with pytest.raises(Prohibido):
        with entorno.sesion(admin_b) as s:
            contrato.anular_concesion(s, c["id"], "no me corresponde")
    with pytest.raises(NoEncontrado):
        with entorno.sesion(personas["entidad_a"]) as s:
            contrato.anular_concesion(s, c["id"], "un operador no anula")
    assert padron_a <= beneficiarios(entorno, personas["entidad_b"])


# ------------------------------------------------------------------------ contrato

def test_el_vencimiento_es_obligatorio_y_por_defecto_de_30_dias(entorno, ids, admin_a):
    c = conceder(entorno, admin_a, ids.org_b)
    assert c["organizacion_id"] == ids.org_a and c["organizacion_receptora_id"] == ids.org_b
    assert c["alcance"] == "datos_personales_padron" and c["creado_por"] == str(admin_a.usuario_id)
    assert dura(c, 30)
    sin_vencimiento = {"organizacion_receptora_id": ids.org_b, "alcance": contrato.ALCANCE_DATOS_PERSONALES,
                       "creado_por": str(admin_a.usuario_id)}
    with pytest.raises(ValorInvalido):
        with entorno.sesion(admin_a) as s:
            s.repo("identidad").insertar("concesion", sin_vencimiento)


def test_la_vigencia_por_defecto_sale_de_la_configuracion(entorno, ids, admin_a, escribir_config):
    escribir_config(seguridad__acceso__vigencia_concesion_dias=10)
    c = conceder(entorno, admin_a, ids.org_b)
    assert dura(c, 10)


@pytest.mark.parametrize("dias", [0, -1, 366, True, "30", 2.5])
def test_una_vigencia_fuera_de_rango_se_rechaza(entorno, ids, admin_a, dias):
    with pytest.raises(ValorInvalido):
        conceder(entorno, admin_a, ids.org_b, dias=dias)
    assert contrato_listar(entorno, admin_a) == []


@pytest.mark.parametrize("dias", [1, 7, 365])
def test_el_admin_puede_escoger_la_vigencia_dentro_del_rango(entorno, ids, admin_a, dias):
    c = conceder(entorno, admin_a, ids.org_b, dias=dias)
    assert dura(c, dias)


def test_no_se_concede_a_si_misma_ni_a_una_organizacion_inexistente(entorno, ids, admin_a):
    with pytest.raises(ValorInvalido):
        conceder(entorno, admin_a, ids.org_a)
    with pytest.raises(Conflicto):
        conceder(entorno, admin_a, str(uuid.uuid4()))
    with pytest.raises(ValorInvalido):
        conceder(entorno, admin_a, "no-es-un-uuid")
    assert contrato_listar(entorno, admin_a) == []


def test_conceder_a_una_organizacion_anulada_no_da_acceso(entorno, ids, personas, admin_a, padron_a):
    entorno.anular_organizacion(ids.org_b)
    conceder(entorno, admin_a, ids.org_b)
    assert beneficiarios(entorno, personas["entidad_b"]) & padron_a == set()


def test_hay_una_sola_concesion_por_pareja_y_la_vencida_se_reemplaza(entorno, ids, personas, admin_a, padron_a, propios_b):
    primera = conceder(entorno, admin_a, ids.org_b)
    with pytest.raises(Conflicto):
        conceder(entorno, admin_a, ids.org_b)
    entorno.envejecer(timedelta(days=31))
    assert beneficiarios(entorno, personas["entidad_b"]) == propios_b
    segunda = conceder(entorno, admin_a, ids.org_b)  # la vencida se anula en la misma transacción
    assert segunda["id"] != primera["id"]
    assert padron_a <= beneficiarios(entorno, personas["entidad_b"])
    todas = {f["id"]: f for f in contrato_listar(entorno, admin_a, incluir_anuladas=True)}
    assert todas[primera["id"]]["anulado_motivo"].startswith("venció el ")
    assert todas[segunda["id"]]["anulado_en"] is None
    # Anulada a mano, se puede conceder otra enseguida.
    with entorno.sesion(admin_a) as s:
        contrato.anular_concesion(s, segunda["id"], "cambio de alcance del convenio")
    assert conceder(entorno, admin_a, ids.org_b)["id"] not in todas


def test_listar_concesiones_muestra_las_dadas_y_las_recibidas_solo_al_admin(entorno, ids, personas, admin_a, admin_b):
    c = conceder(entorno, admin_a, ids.org_b)
    recibida_por_a = conceder(entorno, admin_b, ids.org_a)
    assert {f["id"] for f in contrato_listar(entorno, admin_a)} == {c["id"], recibida_por_a["id"]}
    assert {f["id"] for f in contrato_listar(entorno, admin_b)} == {c["id"], recibida_por_a["id"]}
    assert contrato_listar(entorno, personas["entidad_a"]) == []
    assert contrato_listar(entorno, SIN_CLAIMS) == []


def test_anular_exige_motivo_y_no_se_anula_dos_veces(entorno, ids, admin_a):
    c = conceder(entorno, admin_a, ids.org_b)
    for motivo in ("", "   "):
        with pytest.raises(ValorInvalido):
            with entorno.sesion(admin_a) as s:
                contrato.anular_concesion(s, c["id"], motivo)
    with entorno.sesion(admin_a) as s:
        contrato.anular_concesion(s, c["id"], "ya no se necesita")
    with pytest.raises(RegistroAnulado):
        with entorno.sesion(admin_a) as s:
            contrato.anular_concesion(s, c["id"], "otra vez")


def acciones_de_la_concesion(entorno: Entorno, admin: Claims) -> list[dict]:
    with entorno.sesion(admin) as s:
        return [f for f in s.repo("auditoria").listar_auditoria() if f["accion"].startswith("concesion.")]


def test_conceder_y_anular_dejan_auditoria_en_la_misma_transaccion(entorno, ids, admin_a):
    c = conceder(entorno, admin_a, ids.org_b)
    with entorno.sesion(admin_a) as s:
        contrato.anular_concesion(s, c["id"], "ya no se necesita")
    eventos = {f["accion"]: f for f in acciones_de_la_concesion(entorno, admin_a)}
    concedida, anulada = eventos["concesion.concedida"], eventos["concesion.anulada"]
    assert concedida["usuario_id"] == str(admin_a.usuario_id) and concedida["organizacion_id"] == ids.org_a
    assert concedida["entidad_id"] == c["id"]
    assert concedida["detalle"] == {"organizacion_receptora_id": ids.org_b, "alcance": "datos_personales_padron",
                                    "vence_en": c["vence_en"]}
    # El motivo es texto libre y la bitácora no se corrige: queda en la concesión, no se copia aquí.
    assert anulada["detalle"] == {"organizacion_receptora_id": ids.org_b}
    assert "ya no se necesita" not in json.dumps(eventos)


def test_si_la_transaccion_falla_no_quedan_ni_la_concesion_ni_su_auditoria(entorno, ids, personas, admin_a, propios_b):
    with pytest.raises(RuntimeError):
        with entorno.sesion(admin_a) as s:
            contrato.conceder_lectura(s, organizacion_receptora_id=ids.org_b)
            raise RuntimeError("falla después de conceder")
    assert contrato_listar(entorno, admin_a) == []
    assert acciones_de_la_concesion(entorno, admin_a) == []
    assert beneficiarios(entorno, personas["entidad_b"]) == propios_b


# ------------------------------------------- lo que la concesión no le abre al resto de módulos

def test_el_padron_general_de_b_no_incluye_el_de_a_aunque_la_base_lo_deje_leer(entorno, ids, personas, admin_a, propios_b):
    """`listar_beneficiarios` es el padrón de la sesión (conciliación, puntaje y observatorio lo usan sin filtrar)."""
    conceder(entorno, admin_a, ids.org_b)
    with entorno.sesion(personas["entidad_b"]) as s:
        assert {f["id"] for f in contrato.listar_beneficiarios(s)} == propios_b
        assert contrato.obtener_beneficiario(s, ids.juan) is None
        assert contrato.obtener_beneficiario(s, ids.pedro)["id"] == ids.pedro
        # La base sí lo deja leer: la exclusión es del contrato, no un efecto de que la concesión falle.
        assert s.repo("identidad").obtener("beneficiario", ids.juan)["id"] == ids.juan


@pytest.mark.usefixtures("llaves_de_ejemplo")
def test_una_persona_del_padron_de_a_no_cuenta_como_ya_registrada_en_b(entorno, ids, personas, admin_a, admin_b):
    conceder(entorno, admin_a, ids.org_b)
    with entorno.sesion(personas["entidad_b"]) as s:
        assert contrato.buscar_beneficiario_por_documento(s, "CC", documento("juan")) is None
        nuevo = contrato.crear_beneficiario(
            s, tipo_documento="CC", numero_documento=documento("juan"),
            contacto={"nombre": "Juan (FICTICIO)", "telefono": "3990000199"})
    assert nuevo["organizacion_id"] == ids.org_b and nuevo["id"] != ids.juan


@pytest.mark.usefixtures("llaves_de_ejemplo")
def test_las_coincidencias_de_b_no_se_calculan_contra_el_padron_de_a(entorno, ids, personas, admin_a):
    """Conciliación cruza los registros de B con `listar_beneficiarios`: la concesión no le suma personas de A."""
    sello, version = seudonimo.seudonimo_documento("CC", documento("juan"))
    with entorno.sesion(personas["entidad_b"]) as s:
        s.repo("ingesta").insertar("registro_ayuda", {
            "ciudad": "Cali", "tipo_apoyo": "mercado", "archivo_origen": "prueba-concesiones.csv",
            "seudonimo_documento": sello, "version_llave": version})
    conceder(entorno, admin_a, ids.org_b)
    with entorno.sesion(personas["entidad_b"]) as s:
        assert conciliacion.coincidencias_de(s, ids.juan) == []
        assert s.repo("identidad").obtener("beneficiario", ids.juan) is not None


def comerciante_de_a_con_telefono(entorno: Entorno, admin_a: Claims) -> str:
    """Una membresía de comerciante en A y su beneficiario con el teléfono cifrado, como los deja el registro por chat."""
    usuario, beneficiario = str(uuid.uuid4()), str(uuid.uuid4())
    documento_sello, version = seudonimo.seudonimo_documento("CC", str(10**9 + uuid.uuid4().int % 10**8))
    cuerpo = json.dumps({"nombre": "Comerciante (FICTICIO)", "telefono": "3990000077"})
    contacto = base64.b64encode(seudonimo.cifrar_campo(
        cuerpo, tabla="beneficiario", campo="contacto_cifrado", id_fila=beneficiario)).decode()
    with entorno.sesion(admin_a) as s:
        s.repo("identidad").insertar("usuario_organizacion", {
            "usuario_id": usuario, "organizacion_id": str(admin_a.organizacion_id), "rol": "comerciante",
            "nombre_visible": "Comerciante (FICTICIO)"})
        s.repo("identidad").insertar("beneficiario", {
            "id": beneficiario, "organizacion_id": str(admin_a.organizacion_id), "usuario_id": usuario,
            "seudonimo_documento": base64.b64encode(documento_sello).decode(), "version_llave": version,
            "contacto_cifrado": contacto})
    return usuario


def test_b_no_descifra_el_telefono_de_un_comerciante_de_a_al_emitir_un_enlace(entorno, ids, admin_a, admin_b, monkeypatch):
    """El enlace ya exigía que el comerciante fuera de la organización de quien emite; además no se descifra su contacto."""
    usuario = comerciante_de_a_con_telefono(entorno, admin_a)
    descifrados: list[str] = []
    original = seudonimo.descifrar_campo
    monkeypatch.setattr(seudonimo, "descifrar_campo",
                        lambda *a, **k: descifrados.append(k.get("id_fila", "")) or original(*a, **k))
    with entorno.sesion(admin_a) as s:  # control: A sí lo emite y para eso descifra
        assert contrato.emitir_enlace_de_acceso(s, usuario_id=uuid.UUID(usuario)).telefono == "3990000077"
    assert len(descifrados) == 1
    conceder(entorno, admin_a, ids.org_b)
    descifrados.clear()
    with pytest.raises(EnlaceNoEmitido):
        with entorno.sesion(admin_b) as s:
            contrato.emitir_enlace_de_acceso(s, usuario_id=uuid.UUID(usuario))
    assert descifrados == []


# ------------------------------------------------ CA-14: leer el padrón de A queda en la bitácora

def consultas_por_concesion(entorno: Entorno, admin: Claims) -> list[dict]:
    with entorno.sesion(admin) as s:
        return [f for f in s.repo("auditoria").listar_auditoria() if f["accion"] == "beneficiario.consultado_por_concesion"]


@pytest.mark.parametrize("quien", ["entidad_b", "admin_b", "consulta_b"])
def test_leer_el_padron_concedido_deja_quien_que_beneficiarios_y_cuando_sin_copiar_datos(
    entorno, ids, personas, admin_a, admin_b, consulta_b, padron_a, quien,
):
    conceder(entorno, admin_a, ids.org_b)
    claims = {"entidad_b": personas["entidad_b"], "admin_b": admin_b, "consulta_b": consulta_b}[quien]
    with entorno.sesion(claims) as s:
        filas = contrato.listar_padron_concedido(s, ids.org_a)
    assert {f["id"] for f in filas} == padron_a
    (hecho,) = consultas_por_concesion(entorno, admin_b)
    assert hecho["usuario_id"] == str(claims.usuario_id) and hecho["organizacion_id"] == ids.org_b
    assert hecho["rol"] == quien.split("_")[0] and hecho["ocurrido_en"]
    assert hecho["entidad"] == "organizacion" and hecho["entidad_id"] == ids.org_a
    assert set(hecho["detalle"]) == {"beneficiario_ids"} and set(hecho["detalle"]["beneficiario_ids"]) == padron_a
    assert "contacto" not in json.dumps(hecho) and "seudonimo" not in json.dumps(hecho)


def test_leer_un_beneficiario_concedido_deja_su_identificador_en_la_bitacora(entorno, ids, personas, admin_a, admin_b):
    conceder(entorno, admin_a, ids.org_b)
    with entorno.sesion(personas["entidad_b"]) as s:
        fila = contrato.obtener_beneficiario_concedido(s, ids.juan)
        assert fila is not None and fila["id"] == ids.juan and fila["organizacion_id"] == ids.org_a
        assert contrato.obtener_beneficiario_concedido(s, ids.pedro) is None, "el propio no es de concesión"
        assert contrato.obtener_beneficiario_concedido(s, "no-es-un-uuid") is None
    (hecho,) = consultas_por_concesion(entorno, admin_b)
    assert hecho["entidad"] == "beneficiario" and hecho["entidad_id"] == ids.juan
    assert hecho["detalle"] == {"organizacion_duena_id": ids.org_a}


def test_sin_concesion_vigente_no_hay_lectura_ni_rastro(entorno, ids, personas, admin_a, admin_b):
    with entorno.sesion(personas["entidad_b"]) as s:
        assert contrato.listar_padron_concedido(s, ids.org_a) == []
        assert contrato.obtener_beneficiario_concedido(s, ids.juan) is None
    c = conceder(entorno, admin_a, ids.org_b)
    entorno.envejecer(timedelta(days=31))
    with entorno.sesion(personas["entidad_b"]) as s:
        assert contrato.listar_padron_concedido(s, ids.org_a) == [], "vencida"
    conceder(entorno, admin_a, ids.org_b)  # reemplaza a la vencida
    with entorno.sesion(admin_a) as s:
        contrato.anular_concesion(s, leer(entorno, admin_a, "concesion")[0]["id"], "se terminó el convenio")
    with entorno.sesion(personas["entidad_b"]) as s:
        assert contrato.listar_padron_concedido(s, ids.org_a) == [], "anulada"
    assert c["id"] and consultas_por_concesion(entorno, admin_b) == []


def test_la_lectura_concedida_es_solo_de_entidad_y_no_del_propio_padron(entorno, ids, personas, admin_a):
    conceder(entorno, admin_a, ids.org_b)
    for rol in ("entregador", "comerciante"):
        with entorno.sesion(de(ids.org_b, rol)) as s:
            assert contrato.listar_padron_concedido(s, ids.org_a) == [], rol
    with entorno.sesion(personas["entidad_b"]) as s:
        with pytest.raises(ValorInvalido):
            contrato.listar_padron_concedido(s, ids.org_b)
        with pytest.raises(ValorInvalido):
            contrato.listar_padron_concedido(s, "no-es-un-uuid")
    with entorno.sesion(personas["entidad_a"]) as s:  # A lee lo suyo sin bitácora de concesión
        assert contrato.obtener_beneficiario_concedido(s, ids.juan) is None


def test_las_marcas_de_anulacion_las_pone_quien_anula_en_los_dos_backends(entorno, ids, admin_a):
    """Aunque se pida al almacén directamente, no se anula a nombre de otra persona."""
    c = conceder(entorno, admin_a, ids.org_b)
    t = esquema.tabla("concesion")
    ahora = esquema.normalizar_instante(datetime.now(timezone.utc))
    with pytest.raises(Prohibido):
        with entorno.sesion(admin_a) as s:
            s.anular_fila(t, c["id"], {"anulado_en": ahora, "anulado_por": str(uuid.uuid4()), "anulado_motivo": "x"})
    assert leer(entorno, admin_a, "concesion")[0]["anulado_en"] is None
    with entorno.sesion(admin_a) as s:
        s.anular_fila(t, c["id"], {"anulado_en": ahora, "anulado_por": str(admin_a.usuario_id), "anulado_motivo": "x"})
    assert leer(entorno, admin_a, "concesion") == []


def test_la_lista_de_receptoras_es_del_admin_y_trae_solo_id_nombre_y_tipo(entorno, ids, semilla, personas, admin_a, admin_b):
    def receptoras_de(propia: str) -> list[dict]:
        """Todas las organizaciones vigentes de la semilla menos la propia y el registro ciudadano, por nombre."""
        filas = [f for f in semilla["organizacion"] if f["id"] != propia and f["tipo"] != "ciudadania" and not f["anulado_en"]]
        return [{"id": f["id"], "nombre": f["nombre"], "tipo": f["tipo"]} for f in sorted(filas, key=lambda f: f["nombre"])]

    esperado = receptoras_de(ids.org_a)

    def lista(claims: Claims) -> list[dict]:
        with entorno.sesion(claims) as s:
            return contrato.listar_organizaciones_receptoras(s)

    assert lista(admin_a) == esperado, "ni la propia ni el registro ciudadano"
    tercera = entorno.crear_organizacion("Aaa tercera (FICTICIA)")
    assert [f["id"] for f in lista(admin_a)] == [tercera, *(f["id"] for f in esperado)], "por nombre"
    assert [f["id"] for f in lista(admin_b)] == [tercera, *(f["id"] for f in receptoras_de(ids.org_b))]
    entorno.anular_organizacion(tercera)
    assert lista(admin_a) == esperado, "una organización anulada no recibe"
    for claims in (personas["entidad_a"], de(ids.org_a, "consulta"), personas["entregador_a"], personas["comerciante_a"], SIN_CLAIMS):
        assert lista(claims) == [], claims.rol


# ------------------------------------------------------------------- PostgreSQL

def consulta_sql(base, claims: Claims, consulta: str, params: tuple = ()) -> list[Any]:
    with db.transaccion(claims, pool=base.pool) as conn:
        return conn.execute(consulta, params).fetchall()


@pytest.mark.postgres
def test_tiene_concesion_responde_solo_por_la_organizacion_de_los_claims(base_pg, ids, personas, admin_a, admin_b, consulta_b):
    entorno = Entorno("postgres", AlmacenPostgres(pool=base_pg.pool), base=base_pg)
    pregunta = "SELECT traza.tiene_concesion(%s::uuid) AS vale"
    conceder(entorno, admin_a, ids.org_b)
    esperado = {
        "admin_b": (admin_b, True), "consulta_b": (consulta_b, True), "entidad_b": (personas["entidad_b"], True),
        "entregador_b": (de(ids.org_b, "entregador"), False), "comerciante_b": (de(ids.org_b, "comerciante"), False),
        "entidad_a": (personas["entidad_a"], False),  # A no recibió nada de A
        "sin_claims": (SIN_CLAIMS, False),
    }
    for nombre, (claims, vale) in esperado.items():
        assert consulta_sql(base_pg, claims, pregunta, (ids.org_a,))[0]["vale"] is vale, nombre
    # B no tiene concesión de sí misma ni de una organización inexistente.
    assert consulta_sql(base_pg, admin_b, pregunta, (ids.org_b,))[0]["vale"] is False
    assert consulta_sql(base_pg, admin_b, pregunta, (str(uuid.uuid4()),))[0]["vale"] is False
    assert consulta_sql(base_pg, admin_b, pregunta, (None,))[0]["vale"] is False


@pytest.mark.postgres
@pytest.mark.parametrize("firma", ["traza.tiene_concesion(uuid)", "traza.organizaciones_receptoras()"])
def test_las_funciones_con_privilegios_del_dueno_estan_endurecidas(base_pg, firma):
    with base_pg.admin() as conn:
        definer, config, publico, conexion, aplicacion = conn.execute(
            "SELECT p.prosecdef, p.proconfig, has_function_privilege('traza_publico', p.oid, 'EXECUTE'),"
            " has_function_privilege('traza_conexion', p.oid, 'EXECUTE'),"
            " has_function_privilege('traza_aplicacion', p.oid, 'EXECUTE')"
            " FROM pg_proc p WHERE p.oid = %s::regprocedure", (firma,)).fetchone()
    assert definer and config == ["search_path=pg_catalog, pg_temp"]
    assert (publico, conexion, aplicacion) == (False, False, True)


@pytest.mark.postgres
def test_solo_la_politica_de_beneficiario_consulta_la_concesion(base_pg):
    """Puntajes, coincidencias, jornadas, entregas y negocios no pueden abrirse por concesión sin que esta prueba lo note."""
    with base_pg.admin() as conn:
        usan = {r[0] for r in conn.execute(
            "SELECT tablename FROM pg_policies WHERE schemaname = 'traza'"
            " AND (qual LIKE '%tiene_concesion%' OR with_check LIKE '%tiene_concesion%')").fetchall()}
        funciones = {r[0] for r in conn.execute(
            "SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace"
            " WHERE n.nspname = 'traza' AND p.prosrc LIKE '%tiene_concesion%' AND p.proname <> 'tiene_concesion'").fetchall()}
    assert usan == LEIBLES_POR_CONCESION
    assert funciones == set(), "ninguna otra función del esquema depende de la concesión"


def insertar_directo(
    base, claims: Claims, *, concede: str, receptora: str, alcance: str = "datos_personales_padron",
    autor: str | None = None, creado_en: str | None = None, vence_en: str = "now() + interval '30 days'",
    anulada: bool = False,
) -> None:
    """INSERT escrito a mano con el rol de la aplicación y los claims dados: lo que haría un error de la aplicación."""
    columnas = ["organizacion_id", "organizacion_receptora_id", "alcance", "creado_por", "vence_en"]
    valores = ["%s", "%s", "%s", "%s", vence_en]
    params = [concede, receptora, alcance, autor or str(claims.usuario_id)]
    if creado_en is not None:
        columnas.append("creado_en")
        valores.append(creado_en)
    if anulada:
        columnas += ["anulado_en", "anulado_por", "anulado_motivo"]
        valores += ["now()", "%s", "'x'"]
        params.append(str(claims.usuario_id))
    with db.transaccion(claims, pool=base.pool) as conn:
        conn.execute(f"INSERT INTO traza.concesion ({', '.join(columnas)}) VALUES ({', '.join(valores)})", params)


INTENTOS = [
    "operador", "consulta", "admin de la receptora concede el padron de A", "autor falsificado", "sin vencimiento",
    "vence antes de crearse", "vence en dos anos", "vence mas de 366 dias despues de crearse",
    "creado_en once anos al futuro", "creado_en dos horas al futuro", "creado_en cinco anos al pasado",
    "nace anulada", "a si misma", "alcance que no existe",
]


def _intentos(ids, personas, admin_a, admin_b) -> dict[str, tuple[Claims, dict[str, Any], type[Exception]]]:
    duena = {"concede": ids.org_a, "receptora": ids.org_b}
    return {
        "operador": (personas["entidad_a"], duena, errors.InsufficientPrivilege),
        "consulta": (de(ids.org_a, "consulta"), duena, errors.InsufficientPrivilege),
        "admin de la receptora concede el padron de A": (admin_b, duena, errors.InsufficientPrivilege),
        "autor falsificado": (admin_a, {**duena, "autor": str(uuid.uuid4())}, errors.InsufficientPrivilege),
        "sin vencimiento": (admin_a, {**duena, "vence_en": "NULL"}, errors.InsufficientPrivilege),
        "vence antes de crearse": (admin_a, {**duena, "vence_en": "now() - interval '1 day'"}, errors.CheckViolation),
        "vence en dos anos": (admin_a, {**duena, "vence_en": "now() + interval '730 days'"}, errors.InsufficientPrivilege),
        # La CHECK de 366 días se mide contra creado_en; con creado_en dentro de la ventana de la base
        # y vence_en dentro del tope absoluto, solo ella la rechaza.
        "vence mas de 366 dias despues de crearse": (admin_a, {
            **duena, "creado_en": "now() - interval '30 seconds'",
            "vence_en": "now() + interval '366 days' - interval '10 seconds'"}, errors.CheckViolation),
        # El caso del revisor: creado_en y vence_en corridos once años al futuro, a 366 días entre sí.
        "creado_en once anos al futuro": (admin_a, {
            **duena, "creado_en": "now() + interval '3650 days'",
            "vence_en": "now() + interval '3650 days' + interval '366 days'"}, errors.InsufficientPrivilege),
        "creado_en dos horas al futuro": (admin_a, {**duena, "creado_en": "now() + interval '2 hours'"},
                                          errors.InsufficientPrivilege),
        "creado_en cinco anos al pasado": (admin_a, {
            **duena, "creado_en": "now() - interval '5 years'",
            "vence_en": "now() - interval '5 years' + interval '30 days'"}, errors.InsufficientPrivilege),
        "nace anulada": (admin_a, {**duena, "anulada": True}, errors.InsufficientPrivilege),
        "a si misma": (admin_a, {"concede": ids.org_a, "receptora": ids.org_a}, errors.CheckViolation),
        "alcance que no existe": (admin_a, {**duena, "alcance": "puntajes"}, errors.CheckViolation),
    }


@pytest.mark.postgres
@pytest.mark.parametrize("intento", INTENTOS)
def test_las_politicas_de_la_tabla_de_concesiones_resisten_sql_directo(base_pg, ids, personas, admin_a, admin_b, intento):
    claims, args, esperado = _intentos(ids, personas, admin_a, admin_b)[intento]
    with pytest.raises(esperado):
        insertar_directo(base_pg, claims, **args)
    with base_pg.admin() as conn:
        assert conn.execute("SELECT count(*) FROM traza.concesion").fetchone()[0] == 0


@pytest.mark.postgres
def test_el_insert_valido_escrito_a_mano_si_pasa_y_el_vencimiento_es_obligatorio(base_pg, ids, admin_a):
    """Control de las anteriores: lo que falla, falla por la política y no porque el INSERT esté mal escrito."""
    insertar_directo(base_pg, admin_a, concede=ids.org_a, receptora=ids.org_b, creado_en="now()",
                     vence_en="now() + interval '366 days'")
    with base_pg.admin() as conn:
        assert conn.execute("SELECT count(*) FROM traza.concesion").fetchone()[0] == 1
        assert conn.execute(
            "SELECT is_nullable FROM information_schema.columns"
            " WHERE table_schema = 'traza' AND table_name = 'concesion' AND column_name = 'vence_en'").fetchone()[0] == "NO"


@pytest.mark.postgres
def test_en_la_base_solo_se_anula_y_solo_quien_concede(base_pg, ids, personas, admin_a, admin_b):
    entorno = Entorno("postgres", AlmacenPostgres(pool=base_pg.pool), base=base_pg)
    c = conceder(entorno, admin_a, ids.org_b)
    anular = ("UPDATE traza.concesion SET anulado_en = now(), anulado_por = %s::uuid, anulado_motivo = 'prueba'"
              " WHERE id = %s::uuid RETURNING id")
    # Quien no es el administrador de la dueña no anula nada: cero filas.
    for claims in (admin_b, personas["entidad_a"], de(ids.org_a, "consulta"), personas["entidad_b"]):
        assert consulta_sql(base_pg, claims, anular, (str(claims.usuario_id), c["id"])) == [], claims.rol
    # El administrador de la dueña no cambia los términos...
    for columna, valor in (("vence_en", "now() + interval '100 days'"), ("alcance", "'otro'"),
                           ("organizacion_receptora_id", f"'{uuid.uuid4()}'::uuid"), ("creado_por", f"'{uuid.uuid4()}'::uuid"),
                           ("creado_en", "now() - interval '1 hour'")):
        with pytest.raises(errors.InsufficientPrivilege):
            consulta_sql(base_pg, admin_a, f"UPDATE traza.concesion SET {columna} = {valor} WHERE id = %s::uuid", (c["id"],))
    # Tampoco anula a nombre de otra persona, con fecha falsa ni sin motivo: la tabla es el registro de
    # lo que se autorizó y una concesión anulada queda congelada, así que lo falso no se podría corregir.
    yo = str(admin_a.usuario_id)
    for sets, params in (
        ("anulado_en = now(), anulado_por = %s::uuid, anulado_motivo = 'x'", (str(uuid.uuid4()),)),
        ("anulado_en = now() - interval '5 years', anulado_por = %s::uuid, anulado_motivo = 'x'", (yo,)),
        ("anulado_en = now() + interval '1 day', anulado_por = %s::uuid, anulado_motivo = 'x'", (yo,)),
        ("anulado_en = now() - interval '2 minutes', anulado_por = %s::uuid, anulado_motivo = 'x'", (yo,)),
    ):
        with pytest.raises(errors.InsufficientPrivilege):
            consulta_sql(base_pg, admin_a, f"UPDATE traza.concesion SET {sets} WHERE id = %s::uuid", (*params, c["id"]))
    with pytest.raises(errors.CheckViolation):
        consulta_sql(base_pg, admin_a, "UPDATE traza.concesion SET anulado_en = now(), anulado_por = %s::uuid,"
                     " anulado_motivo = '   ' WHERE id = %s::uuid", (yo, c["id"]))
    # Reescribir un término con el mismo valor no cambia nada: la base lo deja pasar, el repositorio no (ver
    # test_los_terminos_de_una_concesion_no_se_editan).
    assert len(consulta_sql(base_pg, admin_a, "UPDATE traza.concesion SET alcance = alcance WHERE id = %s::uuid"
                            " RETURNING id", (c["id"],))) == 1
    with base_pg.admin() as conn:
        assert conn.execute("SELECT anulado_en FROM traza.concesion").fetchone()[0] is None
    # ...pero sí la anula, y una vez anulada queda congelada.
    assert len(consulta_sql(base_pg, admin_a, anular, (str(admin_a.usuario_id), c["id"]))) == 1
    with pytest.raises(errors.RestrictViolation):
        consulta_sql(base_pg, admin_a, "UPDATE traza.concesion SET anulado_motivo = 'reescrito' WHERE id = %s::uuid", (c["id"],))
    with base_pg.admin() as conn:
        assert conn.execute("SELECT count(*) FROM traza.concesion").fetchone()[0] == 1
        with pytest.raises(errors.RestrictViolation):
            conn.execute("DELETE FROM traza.concesion")


@pytest.mark.postgres
def test_en_la_base_b_lee_el_padron_de_a_y_no_escribe(base_pg, ids, personas, admin_a, padron_a, propios_b):
    entorno = Entorno("postgres", AlmacenPostgres(pool=base_pg.pool), base=base_pg)
    conceder(entorno, admin_a, ids.org_b)
    entidad_b = personas["entidad_b"]
    assert len(consulta_sql(base_pg, entidad_b, "SELECT id FROM traza.beneficiario")) == len(padron_a | propios_b)
    assert consulta_sql(base_pg, entidad_b, "UPDATE traza.beneficiario SET version_llave = 2 WHERE organizacion_id = %s RETURNING id",
                        (ids.org_a,)) == []
    with pytest.raises(errors.InsufficientPrivilege):
        consulta_sql(base_pg, entidad_b, "INSERT INTO traza.beneficiario (organizacion_id, seudonimo_documento, version_llave)"
                     " VALUES (%s, %s, 1)", (ids.org_a, bytes(32)))
    # Con la concesión vencida, la misma consulta de B devuelve solo lo suyo.
    entorno.envejecer(timedelta(days=31))
    assert len(consulta_sql(base_pg, entidad_b, "SELECT id FROM traza.beneficiario")) == len(propios_b)


@pytest.mark.postgres
def test_en_postgres_la_vigencia_se_compara_con_la_hora_de_la_base(base_pg, ids, personas, admin_a, padron_a, propios_b):
    """La vigencia se compara con la hora de la base: una concesión que vence en un segundo deja de valer."""
    entorno = Entorno("postgres", AlmacenPostgres(pool=base_pg.pool), base=base_pg)
    conceder(entorno, admin_a, ids.org_b)
    with base_pg.admin() as conn:
        conn.execute("UPDATE traza.concesion SET creado_en = now() - interval '1 hour',"
                     " vence_en = now() + interval '1 second'")
    assert len(consulta_sql(base_pg, personas["entidad_b"], "SELECT id FROM traza.beneficiario")) == len(padron_a | propios_b)
    with base_pg.admin() as conn:
        conn.execute("SELECT pg_sleep(1.2)")
    assert len(consulta_sql(base_pg, personas["entidad_b"], "SELECT id FROM traza.beneficiario")) == len(propios_b)
