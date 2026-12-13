"""Puerto de ofertas de Don Dato (ADR 0015).

Don Dato lee las ofertas solo por las dos funciones del contrato del módulo `oferta`:

- `listar_ofertas(sesion, filtros) -> list[oferta pública]`: catálogo vigente, sin datos personales.
- `ofertas_posibles_para(sesion, negocio_id) -> list[{oferta_codigo, motivos, por_confirmar}]`: cruce por reglas.

La fuente se inyecta al arrancar (`fijar`): en la API es `oferta.contrato`. `OfertasDePrueba`,
con ofertas FICTICIAS rotuladas como tales, queda para las pruebas.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol

from ...nucleo.datos.protocolo import Sesion


class FuenteDeOfertas(Protocol):
    def listar_ofertas(self, sesion: Sesion, filtros: Mapping[str, Any] | None = None) -> list[Mapping[str, Any]]: ...

    def ofertas_posibles_para(self, sesion: Sesion, negocio_id: str) -> list[Mapping[str, Any]]: ...


_CATALOGO_FICTICIO: tuple[dict[str, Any], ...] = (
    {
        "codigo": "FICT-CAPITAL-SEMILLA", "nombre": "Capital semilla para reabrir el local (ficticio)",
        "oferente": "Entidad de ejemplo A", "lugar": "Cali", "foco_etiqueta": "Capital de trabajo",
        "url_fuente": "Datos ficticios de prueba", "fecha_consulta": "2026-12-13",
    },
    {
        "codigo": "FICT-INVENTARIO", "nombre": "Reposición de inventario para tiendas (ficticio)",
        "oferente": "Entidad de ejemplo B", "lugar": "Cali, Pereira y Manizales", "foco_etiqueta": "Inventario",
        "url_fuente": "Datos ficticios de prueba", "fecha_consulta": "2026-12-13",
    },
    {
        "codigo": "FICT-ASESORIA", "nombre": "Asesoría para recuperar ventas (ficticio)",
        "oferente": "Entidad de ejemplo C", "lugar": "Pereira", "foco_etiqueta": "Formación y asesoría",
        "url_fuente": "Datos ficticios de prueba", "fecha_consulta": "2026-12-13",
    },
)


@dataclass
class OfertasDePrueba:
    """Doble con la firma del contrato de `oferta`. Guarda los negocios consultados, nunca datos personales."""

    catalogo: tuple[dict[str, Any], ...] = _CATALOGO_FICTICIO
    consultados: list[str] = field(default_factory=list)

    def listar_ofertas(self, sesion: Sesion, filtros: Mapping[str, Any] | None = None) -> list[Mapping[str, Any]]:
        return [dict(o) for o in self.catalogo]

    def ofertas_posibles_para(self, sesion: Sesion, negocio_id: str) -> list[Mapping[str, Any]]:
        self.consultados.append(str(negocio_id))
        return [
            {"oferta_codigo": "FICT-INVENTARIO", "motivos": ["La oferta aplica en su ciudad (simulado)."], "por_confirmar": ["Que el inventario perdido esté en su registro (simulado)."]},
            {"oferta_codigo": "FICT-CAPITAL-SEMILLA", "motivos": ["La oferta es para negocios con local afectado (simulado)."], "por_confirmar": []},
        ]


_FUENTE: list[FuenteDeOfertas] = [OfertasDePrueba()]


def fijar(fuente: FuenteDeOfertas) -> None:
    _FUENTE[0] = fuente


def activa() -> FuenteDeOfertas:
    return _FUENTE[0]


def publica(o: Mapping[str, Any]) -> dict[str, Any]:
    """Solo los campos públicos de una oferta, con nombres estables para la interfaz."""
    return {
        "codigo": str(o.get("codigo") or o.get("oferta_codigo") or ""),
        "nombre": str(o.get("nombre") or o.get("titulo") or ""),
        "entidad": str(o.get("entidad") or o.get("oferente") or ""),
        "lugar": str(o.get("lugar") or ""),
        "foco": str(o.get("foco_etiqueta") or o.get("foco") or ""),
        # Varias fuentes llegan separadas por " | ": se muestra la primera.
        "fuente": str(o.get("fuente") or o.get("url_fuente") or "").split(" | ")[0].strip(),
        "fecha": str(o.get("fecha") or o.get("fecha_consulta") or ""),
    }
