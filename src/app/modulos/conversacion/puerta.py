"""Puente del chat al motor único de registro, solo por `registro.contrato` (issue #23).

El chat no valida ni guarda por su cuenta: pregunta lo que el motor del registro web (#13) dice
que falta y, al confirmar, le entrega los campos. Así el formulario web, el chat y WhatsApp
producen el mismo registro (CA-15). El carril 3 expone en su contrato `campos_del_registro`,
`validar_registro` y `confirmar_registro_de_canal`; mientras no estén, `PuertaPorContrato`
responde `RegistroNoDisponible` y el chat lo dice, sin simular un registro.
"""

from __future__ import annotations

from typing import Any, Protocol

from ...nucleo.datos.protocolo import Sesion
from ..registro import contrato as registro


class RegistroNoDisponible(RuntimeError):
    """El contrato del registro todavía no expone lo que el chat necesita."""


class PuertaDeRegistro(Protocol):
    def campos(self) -> dict[str, Any]:
        """Catálogos y aviso: {"ciudades": [...], "barrios": {ciudad: [{codigo, nombre}]},
        "afectaciones": [{codigo, etiqueta}], "necesidades": [{codigo, etiqueta}],
        "aviso_tratamiento": {"version", "texto"}}."""
        ...

    def validar(self, campos: dict[str, Any]) -> dict[str, str]:
        """Errores por campo del motor de registro, sin tocar la base."""
        ...

    def confirmar(self, sesion: Sesion, campos: dict[str, Any], *, canal: str, clave_idempotencia: str) -> dict[str, Any]:
        """Crea beneficiario, negocio y QR en una transacción; devuelve estado, mensaje e identificadores."""
        ...


def _funcion(nombre: str) -> Any:
    funcion = getattr(registro, nombre, None)
    if not callable(funcion):
        raise RegistroNoDisponible(f"registro.contrato.{nombre} todavía no existe.")
    return funcion


def catalogo_desde_contrato(respuesta: dict[str, Any]) -> dict[str, Any]:
    """Traduce `registro.campos_del_registro()` a la forma que usa el motor del chat."""
    campos = respuesta.get("campos", {})

    def opciones(nombre: str) -> list[dict[str, str]]:
        return [{"codigo": o["codigo"], "etiqueta": o["nombre"]} for o in campos.get(nombre, {}).get("opciones", [])]

    return {
        "ciudades": [o["nombre"] for o in campos.get("ciudad", {}).get("opciones", [])],
        "barrios": campos.get("barrio", {}).get("opciones_por_ciudad", {}),
        "afectaciones": opciones("afectaciones"),
        "necesidades": opciones("necesidades"),
        "tipos_documento": opciones("tipo_documento"),
        "obligatorios": [n for n, c in campos.items() if c.get("obligatorio")],
        "etiquetas": {n: c.get("etiqueta", n) for n, c in campos.items()},
        "aviso_tratamiento": respuesta.get("aviso", {}),
    }


class PuertaPorContrato:
    """La implementación real: llama al contrato del módulo de registro."""

    def campos(self) -> dict[str, Any]:
        return catalogo_desde_contrato(_funcion("campos_del_registro")())

    def validar(self, campos: dict[str, Any]) -> dict[str, str]:
        return _funcion("validar_registro")(campos)

    def confirmar(self, sesion: Sesion, campos: dict[str, Any], *, canal: str, clave_idempotencia: str) -> dict[str, Any]:
        return _funcion("confirmar_registro_de_canal")(sesion, campos, canal=canal, clave_idempotencia=clave_idempotencia)


_ACTIVA: list[PuertaDeRegistro] = [PuertaPorContrato()]


def activa() -> PuertaDeRegistro:
    return _ACTIVA[0]


def fijar(puerta: PuertaDeRegistro) -> None:
    """Cambia el puente al registro: las pruebas ponen un doble."""
    _ACTIVA[0] = puerta
