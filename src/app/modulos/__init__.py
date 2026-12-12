"""Los ocho módulos de TRAZA. La lista y el orden viven en `app.nucleo.modulos`.

Cada módulo es un paquete con `contrato.py` (lo único que otros módulos pueden
importar), `rutas.py` (el APIRouter que `main.py` monta en /api/<módulo>) y
`migraciones/` (SQL numerado). Un módulo puede definir `iniciar()` en su
`__init__.py` para suscribirse a eventos; `main.py` lo llama al arrancar.
"""
