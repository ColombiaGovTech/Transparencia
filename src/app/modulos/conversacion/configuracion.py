"""Proveedores de voz y de extracción del chat, leídos de appsettings.json (ADR 0003, 0005, 0011).

El bloque es opcional: sin él, o sin la llave de una capacidad, esa capacidad queda apagada y
el chat sigue campo por campo (CA-13 y CA-14). Los valores de las llaves nunca se registran.

  "conversacion": {
    "voz":        { "proveedor": "Microsoft (Azure AI Speech)", "pais": "Estados Unidos",
                    "region": "eastus2", "localizacion": "es-CO", "llave": "" },
    "extraccion": { "proveedor": "Anthropic", "pais": "Estados Unidos", "modelo": "", "llave": "" }
  }
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ...nucleo import configuracion as _nucleo

VOZ_POR_DEFECTO = {
    "proveedor": "Microsoft (Azure AI Speech)",
    "pais": "Estados Unidos",
    "region": "eastus2",
    "localizacion": "es-CO",
    # Voz de Don Dato para hablar (ADR 0015): hombre, español de Colombia. Verificada en
    # https://learn.microsoft.com/en-us/azure/ai-services/speech-service/language-support?tabs=tts (2026-12-13).
    "voz_sintesis": "es-CO-GonzaloNeural",
}
EXTRACCION_POR_DEFECTO = {"proveedor": "Anthropic", "pais": "Estados Unidos", "modelo": ""}


@dataclass(frozen=True)
class Proveedor:
    proveedor: str
    pais: str
    llave: str
    region: str = ""
    localizacion: str = "es-CO"
    modelo: str = ""
    voz_sintesis: str = ""

    @property
    def disponible(self) -> bool:
        return bool(self.llave.strip())


def _seccion() -> dict[str, Any]:
    """El bloque "conversacion" de la configuración, por el acceso del núcleo.

    Si el núcleo todavía no expone `seccion` (pedido a carril 1 para el #23), no hay llaves y las
    dos capacidades quedan apagadas: el chat sigue campo por campo (CA-13, CA-14).
    """
    seccion = getattr(_nucleo, "seccion", None)
    valor = seccion("conversacion") if callable(seccion) else None
    return valor if isinstance(valor, dict) else {}


def _bloque(nombre: str, por_defecto: dict[str, str]) -> Proveedor:
    crudo: Any = _seccion().get(nombre) or {}
    valores = {**por_defecto, **{k: v for k, v in crudo.items() if isinstance(v, str)}}
    return Proveedor(
        proveedor=valores.get("proveedor", ""),
        pais=valores.get("pais", ""),
        llave=valores.get("llave", ""),
        region=valores.get("region", ""),
        localizacion=valores.get("localizacion", "es-CO") or "es-CO",
        modelo=valores.get("modelo", ""),
        voz_sintesis=valores.get("voz_sintesis", ""),
    )


def voz() -> Proveedor:
    return _bloque("voz", VOZ_POR_DEFECTO)


def extraccion() -> Proveedor:
    return _bloque("extraccion", EXTRACCION_POR_DEFECTO)
