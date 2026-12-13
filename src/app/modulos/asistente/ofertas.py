"""Puerto de ofertas de Don Dato (ADR 0015).

Don Dato lee las ofertas solo por las dos funciones del contrato del módulo `oferta`:

- `listar_ofertas(filtros) -> list[OfertaPublica]`: catálogo vigente, sin datos personales.
- `ofertas_posibles_para(negocio_id) -> list[{oferta_codigo, motivos}]`: cruce por reglas.

La fuente se inyecta al arrancar (`fijar`). Hasta que `oferta` llegue a `main`, se usa
`OfertasDePrueba`, con ofertas FICTICIAS rotuladas como tales.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol


class FuenteDeOfertas(Protocol):
    def listar_ofertas(self, filtros: Mapping[str, Any] | None = None) -> list[Mapping[str, Any]]: ...

    def ofertas_posibles_para(self, negocio_id: str) -> list[Mapping[str, Any]]: ...


_CATALOGO_FICTICIO: tuple[dict[str, Any], ...] = (
    {
        "codigo": "FICT-CAPITAL-SEMILLA", "nombre": "Capital semilla para reabrir el local (ficticio)",
        "entidad": "Entidad de ejemplo A", "lugar": "Cali", "foco": "Capital de trabajo",
        "fuente": "Datos ficticios de prueba", "fecha": "2026-12-13",
    },
    {
        "codigo": "FICT-INVENTARIO", "nombre": "Reposición de inventario para tiendas (ficticio)",
        "entidad": "Entidad de ejemplo B", "lugar": "Cali, Pereira y Manizales", "foco": "Inventario",
        "fuente": "Datos ficticios de prueba", "fecha": "2026-12-13",
    },
    {
        "codigo": "FICT-ASESORIA", "nombre": "Asesoría para recuperar ventas (ficticio)",
        "entidad": "Entidad de ejemplo C", "lugar": "Pereira", "foco": "Formación y asesoría",
        "fuente": "Datos ficticios de prueba", "fecha": "2026-12-13",
    },
)


@dataclass
class OfertasDePrueba:
    """Doble con la firma del contrato de `oferta`. Guarda los negocios consultados, nunca datos personales."""

    catalogo: tuple[dict[str, Any], ...] = _CATALOGO_FICTICIO
    consultados: list[str] = field(default_factory=list)

    def listar_ofertas(self, filtros: Mapping[str, Any] | None = None) -> list[Mapping[str, Any]]:
        return [dict(o) for o in self.catalogo]

    def ofertas_posibles_para(self, negocio_id: str) -> list[Mapping[str, Any]]:
        self.consultados.append(str(negocio_id))
        return [
            {"oferta_codigo": "FICT-INVENTARIO", "motivos": ["Su negocio reportó inventario perdido (simulado).", "La oferta aplica en su ciudad (simulado)."]},
            {"oferta_codigo": "FICT-CAPITAL-SEMILLA", "motivos": ["La oferta es para negocios con local afectado (simulado)."]},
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
        "lugar": str(o.get("lugar") or o.get("territorio") or ""),
        "foco": str(o.get("foco") or o.get("tipo") or ""),
        "fuente": str(o.get("fuente") or ""),
        "fecha": str(o.get("fecha") or o.get("fecha_corte") or ""),
    }
