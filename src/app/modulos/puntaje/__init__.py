"""Módulo puntaje: probabilidad de recepción previa por beneficiario, tipo de apoyo y periodo."""


def iniciar() -> None:
    """Suscribe el recálculo a los cuatro eventos del ADR 0007. `main.py` lo llama al arrancar."""
    from .suscripciones import suscribir_eventos

    suscribir_eventos()
