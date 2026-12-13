# Guion de demo del MVP

Este documento baja a pantallas y rutas de la API la historia de Juan que define el MVP ([mvp-traza.md](../producto/mvp-traza.md)). Cada carril ve aquí qué paso le toca, qué ruta se espera de él y qué prueba lo verifica. El guion corre hoy de punta a punta contra el backend JSON en `src/tests/test_guion_demo.py`; los pasos que todavía no existen corren simulados y llevan el issue que los hace reales.

Juan, su documento, su teléfono, su negocio y el archivo de la fundación son ficticios. La prueba registra a un Juan nuevo en cada corrida (documento `CC FICTICIO001`, negocio "Miscelánea Juan (FICTICIO)" en la zona `CALI-001`); el Juan de la semilla y sus vecinos quedan como fondo.

## Personas y sesiones

Mientras la autenticación real del issue [03] (#12) no exista, cada persona entra con la sesión simulada: las cabeceras `X-Traza-Usuario`, `X-Traza-Organizacion` y `X-Traza-Rol` ([nucleo/sesion.py](../../src/app/nucleo/sesion.py)). Las personas son las de la semilla ([datos_simulados](../../src/app/datos_simulados/)).

| Persona | Rol | Organización | Área de la interfaz |
|---|---|---|---|
| Juan Comerciante (FICTICIO) | comerciante | Alcaldía Ficticia de Cali | comerciante: mi registro |
| Analista Alcaldía (FICTICIO) | entidad | Alcaldía Ficticia de Cali | entidad: registros de ayuda |
| Analista Fundación (FICTICIO) | entidad | Fundación Esperanza Ficticia | entidad: registros de ayuda |
| Entregador Uno (FICTICIO) | entregador | Alcaldía Ficticia de Cali | entregador: mis entregas |
| Admin Alcaldía (FICTICIO) | admin | Alcaldía Ficticia de Cali | auditoría |

La interfaz se construye en `frontend/` y consume la API con `VITE_API_BASE_URL`; las pantallas se nombran por área y función porque sus rutas las fija el PR que reincorpora las áreas.

Los issues llevan dos números: el de la spec entre corchetes, que usan los contratos (`[09]`), y el de GitHub (`#15`).

## Los pasos

Las rutas de escritura no están fijadas en ningún issue. Las de la tabla son la propuesta de integración: la prueba las usa en cuanto aparezcan montadas con ese método y esa ruta. Si un carril elige otra, la prueba cae al contrato y sigue pasando, pero el frontend y este documento deben actualizarse con la ruta elegida.

| # | Qué pasa | Quién y en qué pantalla | Ruta de la API | Lectura que lo verifica | Lo hace real |
|---|---|---|---|---|---|
| 0 | Corte público antes de empezar | Ciudadano, observatorio público | `GET /api/observatorio/cifras` (sin sesión) | la misma | [14] #20 |
| 1 | Juan se registra por chat y envía un audio con los daños de su local; confirma el resumen | Juan, chat web (pantalla nueva del área comerciante) | `POST /api/registro/registros` | `GET /api/identidad/beneficiarios/{id}` y `GET /api/registro/negocios` como Juan, con la zona que asigna el contrato; ninguna entidad los ve todavía (404 y lista sin Juan); `GET /api/registro/web` responde el formulario | beneficiario [03] #12, chat [06] #23; el negocio y su zona son reales desde el #39 |
| 2 | Recibe su perfil y su QR | Juan, área comerciante, mi registro | `POST /api/identidad/beneficiarios/{id}/qr` | el QR resuelve a Juan y no contiene documento, teléfono, nombre ni id | [07] #24 |
| 3a | La fundación sube su archivo sin adaptarlo | Analista Fundación, área entidad (pantalla de importación nueva) | `POST /api/ingesta/importaciones` (multipart) | `GET /api/ingesta/registros-ayuda` sin columnas sensibles | [09] #15 |
| 3b | La Fundación recibe la señal de que existe un registro que podría ser el de Juan, y lo toma. Después el motor propone que Juan aparece con un kit de alimentos | Analista Fundación, revisión de coincidencias | `GET /api/conciliacion/senales-registro-ciudadano`, `POST /api/identidad/tomas`, `GET /api/conciliacion/importaciones/{id}/coincidencias` | la señal no lleva datos personales y la Alcaldía no la recibe; tras la toma la Fundación ve el perfil de Juan y la Alcaldía sigue sin verlo; banda muy alta o media | [10] #16, [03] #12 |
| 3c | Una persona confirma la coincidencia | Analista Fundación | `POST /api/conciliacion/coincidencias/{id}/resolucion` | auditoría | [10] #16 |
| 3d | La Alcaldía toma el registro de Juan con su propio motivo (el guion le da el identificador: hoy no hay otra vía para descubrir un registro que no coincide con nada suyo). Sube su puntaje de alimentos y no el de kits de recuperación | Analista Alcaldía | `POST /api/identidad/tomas`; `GET /api/puntaje/beneficiarios/{id}?tipo_apoyo=&programa_id=` | la Alcaldía ve el perfil de Juan; alimentos mayor que 0; recuperación igual a 0 | [03] #12, [11] #17 |
| 4a | La alcaldía crea una jornada de kits de recuperación en `CALI-001` | Analista Alcaldía, área entidad | `POST /api/entregas/jornadas` | `GET /api/entregas/jornadas/{id}` | [12] #18 |
| 4b | La lista sale ordenada por puntaje y Juan queda arriba | Analista Alcaldía | `GET /api/entregas/jornadas/{id}/candidatos` | nadie queda excluido; ninguno tiene menor puntaje que Juan | [12] #18, [11] #17 |
| 4c | La alcaldía incluye a Juan | Analista Alcaldía | `POST /api/entregas/jornadas/{id}/entregas` | `GET /api/entregas/entregas/{id}` en estado programada | [12] #18 |
| 5 | Asigna un entregador; el entregador lo ve en su lista | Analista Alcaldía; Entregador Uno, área entregador, mis entregas | `POST /api/entregas/entregas/{id}/entregador` | `GET /api/entregas/entregas` como entregador: la ve asignada y no ve ajenas | [12] #18 |
| 6 | El entregador inicia la ruta | Entregador Uno | `POST /api/entregas/entregas/{id}/estado` | estado en camino; el mapa operativo es diferenciador | [13] #19; mapa [16] #21 |
| 7 | Juan recibe el aviso de proximidad | Juan, chat web | ninguna | se omite; el guion salta al 8 | diferenciador sin issue |
| 8 | Se escanea el QR y se confirma | Entregador Uno con la cámara; Juan acepta | `POST /api/entregas/entregas/{id}/confirmacion` con `Idempotency-Key` | QR ajeno rechazado; estado confirmada; un segundo intento no agrega eventos; sube el puntaje de recuperación; auditoría con cadena íntegra | [13] #19, [15] #25 |
| 9 | El observatorio se actualiza en el siguiente corte | Ciudadano, observatorio público | `GET /api/observatorio/cifras` (sin sesión) | ningún dato personal ni coordenada; sube la cifra de confirmadas o queda como "menos de 5" | [14] #20 |

## Cómo corre la prueba

Cada escritura se intenta en tres niveles: la ruta propuesta si ya está montada, la función del `contrato.py` del módulo dueño si ya no lanza `NotImplementedError`, y una simulación. La simulación escribe solo en las tablas del módulo dueño, con el repositorio del núcleo, así que respeta las políticas y deja su rastro en la auditoría. Las verificaciones van siempre por la API real con la sesión simulada.

```bash
cd src && ~/.venvs/traza/bin/python -m pytest tests/test_guion_demo.py -s
```

Con `-s` la prueba imprime el nivel que corrió cada paso. Desde el #50 todos corren por la API, pero detrás de cada ruta hay una simulación del módulo dueño, y la bitácora lo dice así: `API POST /api/entregas/jornadas, SIMULADO en el módulo hasta #18`. El guion está listo cuando ninguno de los pasos 1 a 6, 8 y 9 dice SIMULADO.

En modo simulado las reglas del paso (un QR ajeno se rechaza, una entrega no se confirma dos veces) se comprueban contra la simulación y no prueban nada del sistema. Hay simulación en dos lugares: la que hace la propia prueba cuando no hay ruta ni contrato, y la que trae cada módulo detrás de su contrato desde el #50. Tres controles evitan que pase inadvertida:

- `ETAPAS_SIMULADAS`, al inicio de la prueba, lista cada etapa que hoy puede correr simulada con el issue que la hace real. Quien cierra el issue quita la etapa de la lista en el mismo PR; desde entonces la prueba falla si esa etapa vuelve a correr simulada. Si una etapa ya corre real y sigue en la lista, la prueba emite un aviso para quitarla.
- `DEPENDENCIAS` nombra las funciones de contrato de cada etapa. El guion busca la marca `# SIMULADO: lo reemplaza el issue #N` en esas funciones y la palabra SIMULADO en la docstring de la ruta que usó, que FastAPI publica en el esquema OpenAPI. Cuando el carril dueño entrega la versión real y quita la marca, la etapa deja de contar como simulada sin tocar la prueba.
- Con `TRAZA_GUION_ESTRICTO=1` la prueba falla si queda cualquier etapa simulada y nombra cada una con su issue. Es la comprobación del criterio de terminado del MVP: el guion corre sin pasos simulados en la parte imprescindible.

```bash
cd src && TRAZA_GUION_ESTRICTO=1 ~/.venvs/traza/bin/python -m pytest tests/test_guion_demo.py
```

Cuando un carril reemplaza su simulación y la prueba falla, la falla señala un desajuste entre su implementación y lo que el guion necesita: se corrige la implementación o se acuerda el cambio de contrato en el issue #12, no se ajusta la prueba para que pase.

## Pasos de lectura contra staging

`scripts/probar_staging.sh` corre contra staging las lecturas del guion. No escribe nada y usa las personas ficticias de la semilla. La URL la fija el issue [04] (#22).

```bash
TRAZA_STAGING_URL=https://staging-api.arkoiot.com scripts/probar_staging.sh
```

Antes de probar nada exige que `/api/health` diga `environment=staging` y, si no, se detiene sin enviar cabeceras de sesión: staging y production llegaron a compartir host, y un cliente sin navegador caía en production. Contra la API local se declara `TRAZA_ENTORNO_ESPERADO=local`. Comprueba la salud de la API, que sin sesión no se vea nada, el perfil de Juan sin columnas sensibles, los registros de ayuda, jornadas y negocios de la entidad, que el entregador solo vea sus entregas y que la auditoría la vea solo el administrador. En los candidatos de una jornada comprueba el orden de menor a mayor probabilidad, que nadie quede excluido y que cada uno traiga los motivos de su puntaje. En las cifras públicas comprueba que no haya datos personales ni coordenadas, que k valga 5, que ninguna zona con menos de 5 personas publique cifras, la caché pública sin `Set-Cookie` y que la segunda lectura salga de la caché de Cloudflare (ADR 0008 y 0010). Una ruta que todavía no existe, o una regla que la simulación del módulo aún no cumple, sale como pendiente con su issue y no cuenta como falla. Las respuestas que dicen `simulado` se cuentan aparte. Si staging corre sin la sesión simulada, los pasos privados quedan pendientes de la sesión real del issue [03] (#12).

## Lo que el guion necesita de los contratos

La prueba se armó con los contratos de `main` al 12 de diciembre de 2026. Estos puntos no alcanzan para el guion. Se reportaron a la coordinación para que el carril interesado los pida en el issue #12; la simulación los cubre mientras tanto.

| Paso | Necesidad | Dónde |
|---|---|---|
| 1 | El comerciante que se registra solo no puede escribir `beneficiario` ni `negocio`: la política lo permite solo a la entidad, y `crear_beneficiario` usa la organización de la sesión. La organización del registro propio quedó decidida en #12 ("Registro ciudadano") y su implementación está en #43. Cerrado en la base de simulaciones: ninguna entidad lo ve por defecto, solo por señal y toma (ver [contratos.md](./contratos.md)) | `politicas.py`, `identidad.crear_beneficiario` |
| 2 | Juan no puede leer su propio negocio: la política de `negocio` no incluye al comerciante dueño | `politicas.py` |
| 3d | `puntaje_de` devuelve una fila sin columnas definidas; la prueba lee `probabilidad` | `puntaje.contrato` |
| 3b, 3d | El puntaje de la alcaldía usa evidencia de la fundación; con permisos por organización hace falta una vía de la base para ese cruce que no exponga la fila ajena | [10] #16, [11] #17 |
| 4b, 4c | No hay función para listar los candidatos de una jornada ni para incluir beneficiarios en ella; `asignar_entregador` exige una entrega que nadie crea | `entregas.contrato` |
| 6, 8 | El entregador no puede escribir `entrega`: la política lo permite solo a la entidad | `politicas.py` |
| 8 | `confirmar_con_qr` no recibe la clave de idempotencia ni la aceptación de Juan, y no fija qué error lanza ante un QR ajeno o un segundo intento | `entregas.contrato`, [15] #25 |
| 9 | `entregas` no expone conteos de confirmadas por zona para el observatorio, y no hay ruta pública sin sesión | `entregas.contrato`, [14] #20 |
| 9 | La semilla tiene menos de 5 personas por zona, así que en la demo en vivo la cifra pública de `CALI-001` sale como "menos de 5" y no se ve subir | `generar_datos_simulados.py` |
