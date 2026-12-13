"""Reglas de los archivos de migración (no necesitan base de datos)."""

import pytest

from app.nucleo import migrar
from app.nucleo.migrar import MigracionInvalida, descubrir, infracciones
from app.nucleo.modulos import MODULOS


@pytest.mark.parametrize(
    "sql,esperada",
    [
        ("DELETE FROM traza.beneficiario;", "DELETE"),
        ("delete from traza.beneficiario where id = 1;", "DELETE"),
        ("TRUNCATE traza.auditoria;", "TRUNCATE"),
        ("DROP TABLE traza.negocio;", "DROP TABLE"),
        ("drop   table if exists traza.negocio;", "DROP TABLE"),
        ("ALTER TABLE traza.negocio DROP COLUMN nombre;", "DROP COLUMN"),
        ("DROP SCHEMA traza CASCADE;", "DROP SCHEMA"),
        ("DROP DATABASE traza;", "DROP DATABASE"),
        ("ALTER TABLE traza.negocio DISABLE TRIGGER trg_no_delete;", "DISABLE TRIGGER"),
        ("ALTER TABLE traza.negocio DISABLE ROW LEVEL SECURITY;", "DISABLE ROW LEVEL SECURITY"),
        ("ALTER TABLE traza.negocio NO FORCE ROW LEVEL SECURITY;", "NO FORCE ROW LEVEL SECURITY"),
        ("CREATE FUNCTION f() RETURNS void AS $$ BEGIN DELETE FROM traza.x; END $$ LANGUAGE plpgsql;", "DELETE"),
        ("CREATE TABLE t (a int REFERENCES u (id) ON DELETE CASCADE);", "DELETE"),
    ],
)
def test_rechaza_lo_que_borra_o_desarma_barreras(sql, esperada):
    assert esperada in infracciones(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "CREATE TABLE traza.x (id int);",
        "-- este comentario menciona DELETE y TRUNCATE y DROP TABLE\nSELECT 1;",
        "/* DROP COLUMN en un comentario de bloque */ SELECT 1;",
        "ALTER TABLE traza.x ADD COLUMN nota text;",
        "SELECT traza.proteger_tabla('traza.x');",
        "CREATE INDEX x_idx ON traza.x (id);",
    ],
)
def test_permite_migraciones_que_no_borran(sql):
    assert infracciones(sql) == []


MARCADA = """
-- traza:anti-borrado:inicio
CREATE FUNCTION traza.bloquear_borrado() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'No se permite DELETE ni TRUNCATE'; END $$ LANGUAGE plpgsql;
-- traza:anti-borrado:fin
"""


def test_la_region_marcada_del_trigger_anti_borrado_se_permite():
    assert infracciones(MARCADA) == []


def test_fuera_de_la_region_marcada_se_sigue_rechazando():
    assert infracciones(MARCADA + "\nDELETE FROM traza.x;") == ["DELETE"]
    assert infracciones("DELETE FROM traza.x;\n" + MARCADA) == ["DELETE"]


@pytest.mark.parametrize(
    "sql",
    [
        "-- traza:anti-borrado:inicio\nDELETE FROM x;",  # nunca se cierra: se traga el resto
        "-- traza:anti-borrado:fin\n-- traza:anti-borrado:inicio\nDELETE FROM x;",  # al revés
        "-- traza:anti-borrado:fin",
    ],
)
def test_marcadores_desbalanceados_se_rechazan(sql):
    assert infracciones(sql)


def test_todas_las_migraciones_del_repositorio_cumplen_las_reglas():
    todas = descubrir()
    assert len(todas) >= 7
    for m in todas:
        assert infracciones(m.texto) == [], m.clave


def test_el_orden_es_nucleo_primero_y_luego_cada_modulo():
    claves = [m.clave for m in descubrir()]
    assert claves[0].startswith("nucleo/0001")
    origenes = [c.split("/")[0] for c in claves]
    vistos: list[str] = []
    for o in origenes:
        if not vistos or vistos[-1] != o:
            vistos.append(o)
    assert vistos[0] == "nucleo"
    assert vistos[1:] == [m for m in MODULOS if m in vistos]  # el orden de nucleo.modulos
    assert len(vistos) == len(set(vistos)), "los orígenes no se intercalan"


def test_los_numeros_no_se_repiten(tmp_path):
    (tmp_path / "base").mkdir()
    (tmp_path / "base" / "0001_a.sql").write_text("SELECT 1;")
    (tmp_path / "base" / "0001_b.sql").write_text("SELECT 1;")
    with pytest.raises(MigracionInvalida, match="repetidos"):
        descubrir(tmp_path / "base", tmp_path / "modulos", ())


@pytest.mark.parametrize("nombre", ["1_a.sql", "0001_A.sql", "0001-a.sql", "0001_a b.sql", "inicial.sql"])
def test_un_nombre_mal_formado_se_rechaza(tmp_path, nombre):
    (tmp_path / "base").mkdir()
    (tmp_path / "base" / nombre).write_text("SELECT 1;")
    with pytest.raises(MigracionInvalida, match="NNNN_descripcion"):
        descubrir(tmp_path / "base", tmp_path / "modulos", ())


def test_el_checksum_ignora_el_formato_de_fin_de_linea(tmp_path):
    (tmp_path / "base").mkdir()
    archivo = tmp_path / "base" / "0001_a.sql"
    archivo.write_bytes(b"SELECT 1;\nSELECT 2;\n")
    lf = descubrir(tmp_path / "base", tmp_path / "modulos", ())[0].checksum
    archivo.write_bytes(b"SELECT 1;\r\nSELECT 2;\r\n")
    assert descubrir(tmp_path / "base", tmp_path / "modulos", ())[0].checksum == lf


def test_el_migrador_expone_su_cli():
    assert callable(migrar.main)
