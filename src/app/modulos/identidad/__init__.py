"""Módulo identidad: organizaciones, usuarios, roles, entregadores, QR opaco y beneficiarios."""

from ...nucleo import credenciales


def iniciar() -> None:
    """Al arrancar: calcula ya el hash señuelo de las cuentas inexistentes.

    Si se calculara en el primer intento con una cuenta inexistente, esa respuesta
    tardaría el doble que la de una clave errónea y delataría que la cuenta no existe.
    """
    credenciales.gastar_tiempo_como_si_verificara("")
