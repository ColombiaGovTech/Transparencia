"""Particularidades del backend JSON: estado persistido aparte y semilla intacta."""

import json
import os
import stat

import pytest

from app.nucleo import datos
from app.nucleo.datos.json_store import AlmacenJson
from app.nucleo.datos.postgres_store import AlmacenPostgres
from app.nucleo.datos.protocolo import Almacen
from app.nucleo.datos.semilla import DIR_SEMILLA, ErrorDeSemilla


def beneficiario_nuevo(org: str) -> dict:
    return {"organizacion_id": org, "seudonimo_documento": os.urandom(32), "version_llave": 1}


def test_ambos_almacenes_cumplen_el_protocolo():
    assert isinstance(AlmacenJson(), Almacen)
    assert isinstance(AlmacenPostgres(), Almacen)


def test_el_estado_se_guarda_aparte_y_solo_con_lo_que_cambio(tmp_path, personas, ids):
    semilla_antes = {p.name: p.read_bytes() for p in DIR_SEMILLA.glob("*.json")}
    estado = tmp_path / "fuera" / "estado.json"
    almacen = AlmacenJson(persistir_en=estado)
    with almacen.sesion(personas["entidad_a"]) as s:
        nuevo = s.repo("identidad").insertar("beneficiario", beneficiario_nuevo(ids.org_a))
        s.repo("registro").anular("negocio", ids.negocios[ids.marta], "duplicado")
    contenido = json.loads(estado.read_text())
    assert set(contenido["filas"]) == {"beneficiario", "negocio"}
    assert list(contenido["filas"]["beneficiario"]) == [nuevo["id"]]
    assert len(contenido["auditoria"]) == 2
    if os.name != "nt":
        assert stat.S_IMODE(estado.stat().st_mode) == 0o600
    assert {p.name: p.read_bytes() for p in DIR_SEMILLA.glob("*.json")} == semilla_antes, "la semilla nunca se reescribe"

    # Un proceso nuevo retoma exactamente donde quedó, auditoría incluida.
    reabierto = AlmacenJson(persistir_en=estado)
    with reabierto.sesion(personas["admin_a"]) as s:
        assert s.repo("identidad").obtener("beneficiario", nuevo["id"]) == nuevo
        assert s.repo("registro").obtener("negocio", ids.negocios[ids.marta])["anulado_motivo"] == "duplicado"
        assert len(s.repo("auditoria").listar_auditoria()) == 2
        assert s.repo("auditoria").verificar_auditoria() is None


def test_una_sesion_revertida_no_toca_el_archivo_de_estado(tmp_path, personas, ids):
    estado = tmp_path / "estado.json"
    almacen = AlmacenJson(persistir_en=estado)
    with pytest.raises(RuntimeError):
        with almacen.sesion(personas["entidad_a"]) as s:
            s.repo("identidad").insertar("beneficiario", beneficiario_nuevo(ids.org_a))
            raise RuntimeError
    assert not estado.exists()


def test_una_sesion_de_solo_lectura_no_escribe_nada(tmp_path, personas):
    estado = tmp_path / "estado.json"
    with AlmacenJson(persistir_en=estado).sesion(personas["entidad_a"]) as s:
        s.repo("identidad").listar("beneficiario")
    assert not estado.exists()


def test_un_estado_corrupto_no_se_ignora_en_silencio(tmp_path):
    estado = tmp_path / "estado.json"
    estado.write_text("{no es json")
    with pytest.raises(ErrorDeSemilla, match="no es JSON válido"):
        AlmacenJson(persistir_en=estado)
    estado.write_text(json.dumps({"version": 99}))
    with pytest.raises(ErrorDeSemilla, match="versión desconocida"):
        AlmacenJson(persistir_en=estado)


def test_lo_que_devuelve_el_repositorio_es_una_copia(personas, ids):
    almacen = AlmacenJson()
    with almacen.sesion(personas["entidad_a"]) as s:
        fila = s.repo("identidad").obtener("beneficiario", ids.juan)
        fila["version_llave"] = 99
        s.repo("identidad").listar("beneficiario")[0]["version_llave"] = 99
    with almacen.sesion(personas["entidad_a"]) as s:
        assert s.repo("identidad").obtener("beneficiario", ids.juan)["version_llave"] == 1


def test_dos_almacenes_json_son_independientes(personas, ids):
    uno, otro = AlmacenJson(), AlmacenJson()
    with uno.sesion(personas["entidad_a"]) as s:
        s.repo("identidad").anular("beneficiario", ids.marta, "solo en uno")
    with otro.sesion(personas["entidad_a"]) as s:
        assert s.repo("identidad").obtener("beneficiario", ids.marta)["anulado_en"] is None


def test_la_fachada_elige_el_backend_por_configuracion(escribir_config, tmp_path):
    assert datos.almacen().backend == "json"
    escribir_config(datos__backend="postgres")
    datos.reiniciar()
    assert datos.almacen().backend == "postgres"
    escribir_config(datos__json_persistir=True, datos__json_ruta_estado=str(tmp_path / "e.json"))
    datos.reiniciar()
    assert datos.almacen().backend == "json" and datos.almacen()._persistir_en == tmp_path / "e.json"


def test_la_fachada_rechaza_un_backend_desconocido_al_validar(escribir_config):
    from app.nucleo.configuracion import ConfigInvalida, validar

    escribir_config(datos__backend="excel")
    with pytest.raises(ConfigInvalida, match="datos.backend"):
        validar()


def test_sesiones_concurrentes_no_se_pisan(personas, ids):
    import threading

    almacen = AlmacenJson()
    errores = []

    def trabajo():
        try:
            for _ in range(10):
                with almacen.sesion(personas["admin_a"]) as s:
                    s.repo("identidad").insertar("beneficiario", beneficiario_nuevo(ids.org_a))
        except Exception as exc:  # pragma: no cover
            errores.append(exc)

    hilos = [threading.Thread(target=trabajo) for _ in range(5)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    assert errores == []
    with almacen.sesion(personas["admin_a"]) as s:
        assert len(s.repo("identidad").listar("beneficiario")) == 35 + 50
        assert len(s.repo("auditoria").listar_auditoria()) == 50
        assert s.repo("auditoria").verificar_auditoria() is None
