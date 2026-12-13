"""Rutas HTTP del módulo conversacion (issue 23): las monta main.py bajo /api/conversacion.

Todavía no expone ninguna; las agrega el issue #23.
"""

from fastapi import APIRouter

router = APIRouter(tags=["conversacion"])
