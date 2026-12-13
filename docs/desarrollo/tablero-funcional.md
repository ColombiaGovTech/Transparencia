# Tablero de lo que sigue simulado

TRAZA está funcional cuando el guion de Juan corre en modo estricto sin ninguna etapa simulada y el inventario de abajo queda vacío. Este tablero dice cuánto falta y en qué issue vive cada pieza. Es un corte con fecha: se regenera con los dos comandos del final.

Corte: `main` en `6613432`, 12 de diciembre de 2026, 22:10 (Bogotá). Datos ficticios, backend JSON.

## El guion tiene 10 etapas simuladas en 9 issues

Resultado de `TRAZA_GUION_ESTRICTO=1` sobre `src/tests/test_guion_demo.py`. Ya corren reales crear la jornada (4a), incluir a Juan (4c) y asignar el entregador (5), desde el #61. El aviso de proximidad (7) es diferenciador y se omite.

| Etapa | Pasos del guion | Issue | Carril de la noche |
|---|---|---|---|
| beneficiario | 1. registro por chat | #12, #13, #23 | traza-identidad, traza-carril3, traza-carril4b |
| qr | 2. QR del beneficiario (la tabla del QR opaco ya existe desde el #57) | #24 | traza-carril3 |
| importacion | 3a. importación de la fundación | #15 | traza-carril4 |
| conciliacion | 3b. señal y coincidencias, 3c. confirmación | #16 | traza-carril4 |
| toma | 3b y 3d. una entidad toma el registro ciudadano | #12 | traza-identidad |
| puntaje | puntaje por tipo de apoyo | #17 | traza-carril4 |
| candidatos | 4b. candidatos ordenados por puntaje | #17 | traza-carril4 |
| estado | 6. iniciar ruta | #19 | traza-carril3 |
| confirmacion | 8. confirmación con QR | #19, #25 | traza-carril3 |
| observatorio | 0 y 9. corte y cifras públicas | #20, #18 | traza-carril4b, traza-carril3 |

La conciliación tiene motor desde el #53 (`conciliacion/motor.py`), pero las funciones del contrato que usa el guion todavía no lo llaman. El observatorio depende además de `entregas.conteos_confirmadas_por_zona`, que sigue marcada con el #18.

## La API tiene 61 elementos simulados en 11 issues

Salida de `scripts/tablero_simulaciones.py`. Incluye lo que el guion no recorre. Un elemento es una función de contrato, una ruta o un módulo entero marcado SIMULADO; `nucleo/cruce` cuenta en el #16 y en el #17.

| Issue | Elementos | Dónde |
|---|---|---|
| #12 | 11 | identidad: `crear_beneficiario`, `buscar_beneficiario_por_documento`, `listar_beneficiarios`, `obtener_beneficiario`, `obtener_entregador`, `rol_en_organizacion`, `tomar_registro`, `anular_toma`, `listar_tomas`; rutas `tomar_registro` y `anular_toma` |
| #13 | 2 | registro: `negocios_de_zona`; ruta `registrar` |
| #15 | 10 | ingesta: módulo `_archivos`, `previsualizar_archivo`, `importar_archivo`, `resumen_importacion`, `registros_de_importacion`, `listar_registros_de_ayuda`, `vincular_registro`, `registros_de_ayuda_de`; rutas `previsualizar` e `importar` |
| #16 | 9 | conciliación: `buscar_coincidencias`, `coincidencias_de`, `resolver_coincidencia`, `clasificar_cruce`, `senales_de_registro_ciudadano`; rutas `coincidencias`, `resolver` y `senales_de_registro_ciudadano`; módulo `nucleo/cruce` |
| #17 | 6 | puntaje: `recalcular`, `puntaje_de`, `puntajes_ordenados`, `ordenar_por_puntaje`; ruta `puntaje_del_beneficiario`; módulo `nucleo/cruce` |
| #18 | 6 | entregas: `listar_programas`, `obtener_programa`, `obtener_jornada`, `listar_entregas`, `lista_de_jornada`, `conteos_confirmadas_por_zona` |
| #19 | 5 | entregas: `historial_de_entrega`, `cambiar_estado`, `confirmar_con_qr`; rutas `cambiar_estado` y `confirmar` |
| #20 | 5 | observatorio: módulo `_calculo`, `publicar_corte`, `ultimo_corte`, `cifras_por_zona`; ruta `cifras` |
| #23 | 2 | registro: `registrar_comerciante`; ruta `registrar` |
| #24 | 7 | identidad: `qr_vigente`, `emitir_qr`, `revocar_qr`, `estado_del_qr`, `resolver_qr`; rutas `qr_del_beneficiario` y `emitir_qr` |
| #25 | 1 | entregas: ruta `confirmar` |

Las cinco lecturas del #18 (`listar_programas` a `lista_de_jornada`) son consultas directas al repositorio del propio módulo. Si son la versión definitiva, basta con quitarles la marca al cerrar el #18.

El portal de entidades (#14) y el mapa operativo (#21) no tienen funciones marcadas: son interfaz y no aparecen en este inventario.

## Cómo se regenera

```bash
# Etapas del guion que siguen simuladas (falla y las nombra con su issue)
cd src && TRAZA_GUION_ESTRICTO=1 TRAZA_TEST_ADMIN_URL="postgresql://x:y@127.0.0.1:1/postgres" \
  ~/.venvs/traza/bin/python -m pytest tests/test_guion_demo.py -q

# Inventario completo por issue (Markdown; con --json para comparar cortes)
python3 scripts/tablero_simulaciones.py
```

`TRAZA_TEST_ADMIN_URL` apunta a un puerto sin servidor para que las pruebas de PostgreSQL se salten y no se creen bases en la traza-db compartida; PostgreSQL lo prueba el CI.
