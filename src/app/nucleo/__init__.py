"""Núcleo común de TRAZA.

Lo que comparten los ocho módulos: configuración validada, claims, eventos
internos, seudónimo y cifrado de campos, conexión a PostgreSQL, migraciones y la
capa de datos (`nucleo.datos`) con sus dos backends intercambiables.

El núcleo no importa nunca un módulo de `app.modulos`.
"""
