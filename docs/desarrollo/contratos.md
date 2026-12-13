# Módulos y contratos

La API es un monolito modular. Cada módulo vive en `src/app/modulos/MODULO/` con `contrato.py` (lo único que otros módulos pueden importar), `rutas.py` (el router que `main.py` monta en `/api/MODULO`) y `migraciones/` (SQL numerado). Lo común vive en `src/app/nucleo/`. Una prueba con `ast` (`src/tests/test_fronteras.py`) hace fallar el CI si un módulo importa los internos de otro, si importa los almacenes de datos o `psycopg`, o si el núcleo importa un módulo.

## Módulos

| Módulo | Carpeta | Contrato | Issue dueño | Tablas que escribe |
| --- | --- | --- | --- | --- |
| Identidad y acceso | `src/app/modulos/identidad/` | `contrato.py` | #12 y #24 | `organizacion`, `usuario_organizacion`, `entregador`, `beneficiario`, `toma_registro`, `concesion` |
| Registro y canales | `src/app/modulos/registro/` | `contrato.py` | #13 y #23 | `negocio`, `identificador_qr` |
| Registro conversacional | `src/app/modulos/conversacion/` | `contrato.py` | #23 (carril 4b) | ninguna todavía |
| Ingesta | `src/app/modulos/ingesta/` | `contrato.py` | #15 | `registro_ayuda` |
| Conciliación | `src/app/modulos/conciliacion/` | `contrato.py` | #16 | ninguna todavía |
| Puntaje | `src/app/modulos/puntaje/` | `contrato.py` | #17 | ninguna todavía (el historial y la cola viven en memoria hasta que el núcleo tenga la tabla) |
| Jornadas y entregas | `src/app/modulos/entregas/` | `contrato.py` | #18, #19 y #25 | `programa`, `jornada`, `entrega` |
| Auditoría | `src/app/modulos/auditoria/` | `contrato.py` | núcleo, ya implementado | `auditoria` (por el repositorio) |
| Observatorio | `src/app/modulos/observatorio/` | `contrato.py` | #20 | `zona` |
| Oferta | `src/app/modulos/oferta/` | `contrato.py` | #113 (ADR 0016) | `aviso_oferta` (`oferta` es un catálogo público que se carga con la semilla y nadie escribe desde la API) |
| Asistente (Don Dato) | `src/app/modulos/asistente/` | `contrato.py` | #121 ([ADR 0015](../adr/0015-don-dato.md)) | ninguna: no guarda la conversación |

Las funciones de cada contrato llevan tipos y docstring. Son reales las de auditoría, `obtener_organizacion`, `emitir_enlace_de_acceso` y las de concesiones (`conceder_lectura`, `listar_concesiones`, `anular_concesion`, `listar_organizaciones_receptoras`, `listar_padron_concedido` y `obtener_beneficiario_concedido`) de identidad, `registrar_negocio`, `listar_negocios` y `conteos_por_zona` de registro (#39) y `listar_zonas` y `obtener_zona` de observatorio. Las de `conversacion` funcionan desde la Parte 1 del #23, con los borradores en memoria del proceso, y por eso llevan la marca de simulación hasta que la Parte 2 los lleve a tablas. Todas las demás tienen una implementación simulada que devuelve datos coherentes y deterministas por el repositorio de `nucleo/datos`, nunca por archivos, y lleva encima la marca `# SIMULADO: lo reemplaza el issue #N`. Una prueba de `test_fronteras.py` falla si una función pública no es real, no lanza `NotImplementedError` con su issue o no trae esa marca con un issue del módulo. Los issues se citan con su número de GitHub; las versiones anteriores de este documento usaban los números de la especificación (03, 05 a 07, 09 a 14).

También está implementada `emitir_enlace_de_acceso` de identidad (issue #12, CA-25): el canal conversacional la llama al terminar el registro por WhatsApp, con la sesión de un administrador u operador de la organización del comerciante. Quien llama no escoge el teléfono: el enlace queda atado al que está cifrado en el registro del beneficiario, y el canal lo envía solo a `EnlaceEmitido.telefono`, con `EnlaceEmitido.valor` en el fragmento de la URL de la interfaz (`/acceso#` seguido del valor). El valor es secreto: no se guarda ni se registra. Vale 24 horas y una sola vez, y se consume con POST `/api/identidad/enlace`, nunca con GET, porque la vista previa de WhatsApp abriría el enlace. Si la persona no es comerciante vigente de esa organización, no tiene un beneficiario con teléfono, ya tiene clave o el teléfono es la cuenta de otra persona, lanza `EnlaceNoEmitido`.

La tabla `identificador_qr` (QR opaco del #24) es de registro y se crea en el núcleo (`db/migraciones/0006_identificador_qr.sql`) para no depender del orden de los módulos. El comerciante ve, crea y revoca solo el QR de su beneficiario; entidad, consulta, entregador y ciudadanía ven cero filas, y anular un beneficiario anula su QR. Las piezas sin módulo viven en `nucleo/qr.py`: `nuevo_codigo()` (128 bits en base32, 26 caracteres), `huella()` para guardar, `huellas_candidatas()` para resolver con todas las versiones de llave y `cifrar_codigo()`/`descifrar_codigo()` para que el comerciante vuelva a ver su QR. La resolución es `Sesion.resolver_qr(huellas)`: con permisos propios, responde solo a un entregador y solo con el id del beneficiario de un QR vigente; revocado, inexistente o sin permiso dan `None`. Si ese entregador puede usar el QR en una entrega concreta lo valida el escaneo (#19). Las funciones de QR del contrato de identidad (`emitir_qr`, `revocar_qr`, `resolver_qr`, `qr_vigente`, `estado_del_qr`) las reemplaza el #24 sobre esta tabla, con la misma firma.

Reglas de frontera:

- Un módulo solo escribe y lee sus tablas. Las de otro las pide por el `contrato` de ese módulo; el repositorio lo exige y lanza `TablaAjena`.
- Todas las funciones de contrato reciben la sesión de datos de quien llama, para que un cambio y sus eventos viajen en la misma transacción.
- Para suscribirse a eventos, un módulo define `iniciar()` en su `__init__.py`; `main.py` lo llama al arrancar.

## Configuración de un módulo

Un módulo lee su bloque de `appsettings.json` con `nucleo.configuracion.seccion(nombre)`. No abre el archivo ni importa `app.config`: la función usa la misma carga y la misma caché que el resto de la API.

```python
from app.nucleo import configuracion

voz = configuracion.seccion("conversacion").get("voz", {})
if not voz.get("llave"):
    ...  # sin llave la capacidad queda apagada (ADR 0003, punto 6)
```

- Devuelve una copia profunda del bloque de primer nivel con ese nombre, o `{}` si no existe o no es un objeto. Modificar la copia no altera la configuración cargada ni lo que lee otro módulo. Solo cuentan los bloques de primer nivel: `seccion("conversacion.voz")` devuelve `{}`.
- No valida. Qué claves faltan y qué hacer sin ellas lo decide el módulo dueño del bloque. `validar()` solo exige lo que el núcleo ya valida (datos, base, llaves de seguridad, acceso y red).
- No registra ni imprime valores, y el módulo tampoco debe hacerlo: un bloque puede traer llaves (ADR 0003).
- `appsettings.example.json` documenta cada bloque con valores inofensivos. El bloque `conversacion` (ADR 0005 y 0011) trae la voz en Azure AI Speech, región `eastus2` y localización `es-CO`, y la extracción en Anthropic con inferencia en `us`; el modelo de extracción lo fija el primer issue de extracción. Las dos llaves van vacías, así que las capacidades arrancan apagadas, y production no exige nada de ese bloque todavía. Cuando haya llaves reales entrarán como secrets del Environment; el mapeo de secrets del CD aún no las incluye.

## Capa de datos

Un módulo no sabe si hay JSON o PostgreSQL debajo:

```python
from app.nucleo import datos
from app.nucleo.datos import esquema

with datos.sesion(claims) as s:          # una transacción: todo o nada
    repo = s.repo("registro")             # repositorio de SU módulo
    negocios = repo.listar("negocio")
    nuevo = repo.insertar("negocio", {"beneficiario_id": b_id, "nombre": "Local (FICTICIO)"})
    repo.anular("negocio", nuevo["id"], "duplicado de otra captura")
    publica = esquema.proyectar("negocio", nuevo)   # sin columnas sensibles
```

- `listar`, `obtener`, `insertar`, `actualizar`, `anular`, `auditar`. No existe un método de borrado: `anular` marca `anulado_en`, `anulado_por` y `anulado_motivo`, y el registro anulado queda congelado.
- Cada escritura queda en la auditoría sola (acción, tabla, id y nombres de columnas, nunca valores). Quién actúa sale de los claims, no de lo que envíe el módulo.
- Los claims son `Claims(usuario_id, organizacion_id, rol)`. Sin claims no se ve nada.
- Una fila es un `dict` con valores JSON: uuid y fechas como texto, binarios como base64, geometrías como GeoJSON.
- El documento de identidad se guarda con `nucleo.seudonimo.seudonimo_documento()` y el contacto con `cifrar_campo(valor, tabla=..., campo="contacto_cifrado", id_fila=...)`: el `id` de la fila se genera antes de insertar. El texto cifrado no se puede mover a otra fila ni a otro campo.
- Beneficiarios (`identidad.contrato`, reales desde el #12): `aviso_vigente` entrega la versión del aviso de tratamiento que se le muestra a la persona. `crear_beneficiario` guarda el seudónimo, el contacto cifrado, el índice ciego del teléfono y la aceptación del aviso, y publica `BeneficiarioRegistrado`, así que quien lo llama no lo publica de nuevo. La versión aceptada es `aviso_version`; si no se indica se toma `contacto["aviso_version"]` y, si tampoco está, la vigente, y la bitácora (`aviso.aceptado`) dice de dónde salió (`indicada`, `en_el_contacto` o `vigente_por_defecto`). Una versión vacía o no publicada es `AvisoNoAceptado` y no se guarda nada. Una persona es un solo beneficiario vigente por organización (`Conflicto`, con índice único en la base). `buscar_beneficiario_por_documento` compara cada seudónimo con la llave de la versión que guarda y lo recalcula a la versión activa cuando quien busca puede escribir la fila (quien opera la organización o el propio comerciante); nunca baja la versión. `buscar_beneficiario_por_telefono` usa el índice ciego y lanza `TelefonoAmbiguo` si hay más de un beneficiario visible con ese teléfono. Las funciones devuelven la fila del repositorio, con el seudónimo y el contacto cifrado, como el resto del contrato: quien la expone a la API la pasa por `esquema.proyectar`.
- El contacto cifrado se descifra en un solo lugar, `nucleo.contacto.leer_contacto`, que deja la entrada `beneficiario.contacto_consultado` (quién, qué beneficiario por id interno, qué campos y el motivo, sin el dato) y no devuelve nada si no puede escribirla. Dos caminos lo usan: `identidad.consultar_contacto`, que es la consulta de una persona (motivo `consulta`; comerciante el suyo, entidad, administrador y consulta el de su organización, el entregador nada, y un beneficiario anulado es `NoEncontrado`), y `emitir_enlace_de_acceso`, que necesita el teléfono del registro para atar el enlace (motivo `enlace_de_acceso`). Una prueba vigila que ningún otro archivo llame a `descifrar_campo`.
- Eventos: `nucleo.eventos` (`BeneficiarioRegistrado`, `ImportacionGuardada`, `CoincidenciaResuelta`, `EntregaCambioEstado`). `publicar(evento, sesion)` entrega el evento a sus manejadores dentro de la misma transacción.

### Cambiar de backend y dónde están los datos

| `datos.backend` | Datos | Cómo se cambia |
| --- | --- | --- |
| `json` (por defecto) | `src/app/datos_simulados/*.json` | `appsettings.json`; `datos.json_persistir` y `datos.json_ruta_estado` guardan los cambios fuera del repositorio |
| `postgres` | PostgreSQL con PostGIS | `make db-up migrar sembrar`; `database.url` apunta a la base con el rol `traza_conexion` |

Archivo y tabla de cada JSON: `organizaciones.json` (`organizacion`), `usuarios.json` (`usuario_organizacion`), `entregadores.json` (`entregador`), `avisos_tratamiento.json` (`aviso_tratamiento`), `beneficiarios.json` (`beneficiario`), `aceptaciones_aviso.json` (`aceptacion_aviso`), `negocios.json` (`negocio`), `zonas.json` (`zona`), `programas.json` (`programa`), `jornadas.json` (`jornada`), `entregas.json` (`entrega`), `registros_ayuda.json` (`registro_ayuda`), `tomas_registro.json` (`toma_registro`) y `concesiones.json` (`concesion`, vacío: ninguna entidad le concede nada a otra de entrada). Todos son ficticios y lo dicen en su encabezado.

### Cuatro lugares que cambian juntos

El esquema de una tabla vive en cuatro sitios que deben coincidir. Las pruebas comparan los tres primeros con la base real y con los archivos de semilla:

1. La migración SQL del módulo dueño, que termina con `SELECT traza.proteger_tabla('traza.TABLA');` (RLS forzado, sin DELETE ni TRUNCATE, permisos mínimos) y sus `CREATE POLICY`.
2. El registro de `src/app/nucleo/datos/esquema.py` (columnas, tipos, dueño, archivo JSON).
3. El archivo JSON de `src/app/datos_simulados/` (mismas columnas, datos ficticios). Se regenera con `make datos-simulados`.
4. Las políticas en Python, `src/app/nucleo/datos/politicas.py`, que emulan en el backend JSON las políticas de SQL.

Una tabla nueva usa los cuatro; una columna nueva, los tres primeros. Una migración ya aplicada no se edita: se escribe otra con el número siguiente.

## Catálogo único de tipos de apoyo

`src/app/nucleo/catalogos.py` es la única fuente de los valores de `tipo_apoyo` de `programa` y de `registro_ayuda`. Ningún módulo define su propia lista: quien reciba un tipo de apoyo escrito por una persona, un archivo o un chat lo pasa por `normalizar_tipo_apoyo(texto)` y guarda lo que devuelve.

| Valor canónico | Origen | Sinónimos que emparejan (después de normalizar) |
| --- | --- | --- |
| `kit de alimentos` | `programas.json` | kit alimentos, kits de alimentos, kit alimenticio, kit de mercado, mercado, mercado solidario, alimentos, ayuda alimentaria |
| `kit de recuperación` | `programas.json` y glosario | kit de recuperacion, kit recuperacion, kits de recuperacion, kit de herramientas |
| `bono de arriendo` | `programas.json` | bono arriendo, bonos de arriendo, bono para arriendo, arriendo, apoyo de arriendo |
| `herramientas` | glosario | herramienta |
| `dinero` | glosario | efectivo, apoyo en dinero, apoyo economico, transferencia monetaria, subsidio en dinero |

- `normalizar_tipo_apoyo(texto) -> str | None` pasa el texto a minúsculas, le quita las tildes y reduce los espacios a uno. Devuelve el valor canónico, o `None` si no empareja con ningún sinónimo. No hay emparejamiento aproximado y nunca inventa: quien llama decide si pregunta o deja el valor sin clasificar.
- `TIPOS_DE_APOYO` lista los valores canónicos y `sinonimos_de(tipo)` los textos normalizados de uno. Un sinónimo en dos tipos hace fallar la importación del módulo.
- El glosario lista "alimentos" como un tipo; el catálogo lo toma como sinónimo de `kit de alimentos`, porque la semilla solo usa ese valor y `ingesta/_archivos.py` ya lleva "alimentos" a él (`ingesta/mapeo.py` todavía los lista por separado). `kit de herramientas` apunta a `kit de recuperación` porque así lo lee hoy `ingesta/_archivos.py`; si se prefiere que apunte a `herramientas`, se cambia en este archivo.
- Para agregar un tipo o un sinónimo se edita `catalogos.py` y se actualiza esta tabla en el mismo PR. Los valores de `programas.json` salen del generador de datos simulados: un tipo nuevo en la semilla exige agregarlo aquí; una prueba lo comprueba.
- Quién lo adopta: `puntaje` ya lo usa: compara los tipos de apoyo por el valor canónico (`puntaje.motor.normalizar_tipo`) y, si el catálogo no conoce un texto, lo compara como texto simple sin inventarle un tipo. `ingesta` (`mapeo.TIPOS_DE_APOYO`, `_archivos._TIPOS_DE_APOYO`), `conciliacion` y `nucleo/cruce.py` conservan hoy sus propios `_tipo` y listas, y cada carril las reemplaza por este catálogo en su propio PR; este no las toca.

## Funciones simuladas

Los carriles 3 y 4 construyen contra estas funciones sin esperar al carril dueño ni al núcleo. Cada una conserva la firma que dejó el esqueleto. Las funciones que el esqueleto no traía y que otro módulo necesitaba están en la sección siguiente.

**La regla de oro.** El carril dueño reemplaza la simulación sin cambiar la firma, y las pruebas de `tests/test_simulacion_*.py`, `tests/test_cruce.py`, `tests/test_politicas_registro_y_entrega.py` y `tests/test_guion_demo.py` deben seguir en verde. Si una prueba falla porque la simulación decía algo que el diseño real corrige, se acuerda el cambio de contrato en el issue de identidad y se actualiza la prueba en el mismo PR. No se cambia una firma sin dejarlo escrito aquí.

| Módulo | Función | Estado | La reemplaza |
| --- | --- | --- | --- |
| identidad | `obtener_organizacion`, `emitir_enlace_de_acceso` | real | |
| identidad | `aviso_vigente`, `crear_beneficiario`, `buscar_beneficiario_por_documento`, `buscar_beneficiario_por_telefono`, `consultar_contacto` | real (#12) | |
| identidad | `conceder_lectura`, `listar_concesiones`, `anular_concesion`, `listar_organizaciones_receptoras`, `listar_padron_concedido`, `obtener_beneficiario_concedido` (agregadas) | real (#12) | |
| identidad | `rol_en_organizacion` | simulada | #12 |
| identidad | `listar_beneficiarios`, `obtener_beneficiario`, `obtener_entregador` (agregadas) | simulada | #12 |
| identidad | `emitir_qr`, `revocar_qr`, `resolver_qr` | simulada | #24 |
| identidad | `qr_vigente`, `estado_del_qr` (agregadas) | simulada | #24 |
| identidad | `tomar_registro`, `anular_toma`, `listar_tomas` (agregadas) | simulada | #12 |
| registro | `registrar_negocio`, `listar_negocios`, `conteos_por_zona` | real (#39) | |
| registro | `negocios_de_zona` (agregada) | simulada | #13 |
| registro | `registrar_comerciante` (agregada) | simulada | #23 |
| conversacion | `procesar_mensaje`, `obtener_conversacion`, `aviso_previo`, `iniciar_conversacion`, `responder_aviso`, `corregir_campo`, `confirmar` | borrador en memoria (Parte 1) | #23, Parte 2 |
| ingesta | `importar_archivo`, `registros_de_ayuda_de` | simulada | #15 |
| ingesta | `previsualizar_archivo`, `resumen_importacion`, `registros_de_importacion`, `listar_registros_de_ayuda`, `vincular_registro` (agregadas) | simulada | #15 |
| conciliacion | `buscar_coincidencias`, `resolver_coincidencia`, `clasificar_cruce` | simulada | #16 |
| conciliacion | `coincidencias_de`, `senales_de_registro_ciudadano` (agregadas) | simulada | #16 |
| puntaje | `recalcular`, `puntaje_de`, `ordenar_por_puntaje` | cálculo real (#17); siguen marcadas porque el historial está en memoria y la evidencia de otras entidades pasa por `nucleo/cruce.py` simulado | #17 con la tabla del núcleo |
| puntaje | `puntajes_ordenados`, `historial_de`, `encolar_recalculo_de_programa` (agregadas) | cálculo real (#17); el historial y la cola en memoria | #17 con la tabla del núcleo |
| entregas | `crear_programa`, `crear_jornada`, `asignar_entregador`, `asignar_entregador_a_varias`, `quitar_de_jornada`, `cancelar_jornada`, `candidatos_de_jornada`, `incluir_en_jornada`, `mis_entregas` | real | #18 (estado de la jornada, varias celdas e historial en tabla, pedidos al carril 1 en el #12) |
| entregas | `reasignar_entrega`, `cancelar_entrega` (agregadas) | real | #19 (el historial sigue en memoria hasta que exista su tabla) |
| entregas | `cambiar_estado`, `confirmar_con_qr` | simulada | #19 y #25 (historial y claves de idempotencia en memoria; QR simulado; función con permisos propios emulada) |
| entregas | `escanear_qr`, `confirmar_sin_qr`, `resolver_observacion`, `mis_apoyos`, `observar_entrega` (agregadas) | simulada | #19 |
| entregas | `lista_de_jornada`, `conteos_confirmadas_por_zona`, `listar_programas`, `obtener_programa`, `obtener_jornada`, `listar_entregas` (agregadas) | real | #18 |
| entregas | `historial_de_entrega` (agregada) | simulada | #19 |
| auditoria | `registrar`, `consultar`, `verificar_cadena` | real | |
| observatorio | `listar_zonas`, `obtener_zona` | real | |
| observatorio | `publicar_corte`, `cifras_por_zona` | simulada | #20 |
| observatorio | `ultimo_corte` (agregada) | simulada | #20 |
| oferta | `listar_ofertas`, `obtener_oferta`, `ofertas_posibles_para`, `confirmar_aviso`, `anular_aviso`, `listar_avisos` | real | #113 |
| registro | `obtener_negocio` (agregada, para el cruce de oferta) | real | #113 |

El mapa operativo (#21) y el portal de la entidad (#14) no son funciones de contrato: son pantallas que consumen estas rutas.

### Qué hace cada simulación

| Módulo | Qué hace la simulación | Regla que las pruebas fijan |
| --- | --- | --- |
| identidad | Guarda el seudónimo del documento y el contacto cifrado. El QR sale de un identificador y una versión, con una etiqueta que impide inventarlo, y emitir uno nuevo invalida el anterior. Quien se registra por su cuenta recibe su membresía de comerciante en el registro ciudadano; tomar un registro la pasa a la entidad. | El QR de otra organización no resuelve; un QR alterado o inventado no resuelve. El QR simulado trae el identificador dentro del código (en minúsculas, para que el azar no forme un tipo de documento); el real es opaco (regla 2). Una entidad no ve un registro ciudadano que no tomó. |
| registro | `registrar_comerciante` hace el registro propio en una transacción; `negocios_de_zona` lista los negocios que la sesión ve. La zona la asigna `registrar_negocio`, que ya es real (#39). | Un punto fuera de la malla queda sin zona; cinco negocios de una persona cuentan una. |
| ingesta | Lee CSV (coma o punto y coma, UTF-8 o Windows-1252) y XLSX con título antes de los encabezados, propone el mapeo por nombre de columna y valida fila por fila. | Una columna dudosa queda sin mapear; una fila con problema no se guarda y sale con su motivo; repetir la importación no duplica; la certeza de la fuente se topa en 0,90. |
| conciliacion | Usa el motor de `conciliacion/motor.py` (ADR 0006): documento y teléfono exactos, nombre, representante y dirección con comparación difusa, ubicación e identificador de la fuente como apoyo, puntaje con motivos y tres bandas con umbrales por organización. Lo que no tiene tabla (resoluciones y umbrales) vive en memoria. Señala los registros ciudadanos que podrían ser los de personas que la entidad ya conoce. | Ninguna vinculación se crea sin que una persona identificada la confirme; un teléfono compartido solo llega a la banda media, y el mismo teléfono con el mismo nombre de local llega a la muy alta con el motivo "mismo teléfono y mismo local"; el cruce entre entidades devuelve solo "posible duplicado" o "posible complemento"; la señal del registro ciudadano no lleva datos personales. |
| puntaje | Aplica la fórmula del ADR 0007 (`1 - producto de (1 - peso x certeza)`) sobre entregas, ayudas vinculadas y coincidencias sin resolver, más lo que suman otras entidades. | Repetir el cálculo da lo mismo; una evidencia nueva no baja el valor; la evidencia ajena es una sola línea sin detalle; un entregador o un comerciante recibe `Prohibido`. |
| entregas | Valida las transiciones del diagrama de estados, guarda el historial y las claves de idempotencia en memoria y confirma solo con un QR vigente de esa entrega. El escaneo valida sin confirmar y devuelve negocio, apoyo y entidad; Mis apoyos y el reporte del comerciante cruzan organizaciones con una sesión de entidad por organización. | Ningún estado salta a confirmada sin QR; repetir con la misma clave de idempotencia no agrega un evento; un escaneo rechazado queda en la auditoría aunque la transacción se revierta; la confirmación alternativa nunca confirma. |
| observatorio | Calcula cifras por zona y ciudad con k de 5 personas distintas, supresión secundaria y la prueba de reidentificación por diferencia. | Una cifra de 1 a 4 sale como "menos de 5"; el cero se publica; si la prueba falla, no se publica. |

Lo que no tiene tabla vive en memoria del proceso (`nucleo/simulacion.py`): QR emitidos y revocados, resoluciones de coincidencias y umbrales de conciliación, historial de entregas, resumen de importaciones, claves de idempotencia y el último corte. Se pierde al reiniciar y las pruebas lo limpian en cada caso. Los registros, las entregas y los demás datos sí pasan por el repositorio, así que respetan las políticas, la anulación y la auditoría.

### Funciones agregadas a los contratos

El esqueleto no traía funciones para que un módulo leyera lo que necesitaba de otro. Se agregaron sin tocar ninguna firma existente, todas con tipos y docstring. Si el carril dueño prefiere otro nombre, lo cambia y deja aquí la equivalencia.

| Función | La necesita |
| --- | --- |
| `identidad.listar_beneficiarios`, `obtener_beneficiario`, `obtener_entregador` | conciliación, puntaje, entregas, observatorio |
| `identidad.qr_vigente`, `estado_del_qr` | las rutas de QR de `identidad` (simuladas); `confirmar_con_qr` ya no las usa y solo acepta el QR opaco de `registro.resolver_qr` (#106) |
| `identidad.tomar_registro`, `anular_toma`, `listar_tomas` | la entidad que ve un registro ciudadano |
| `identidad.conceder_lectura`, `listar_concesiones`, `anular_concesion`, `listar_organizaciones_receptoras` | el administrador de la entidad dueña de un padrón |
| `identidad.listar_padron_concedido`, `obtener_beneficiario_concedido` | la entidad que recibe la lectura de otro padrón |
| `registro.negocios_de_zona` | los candidatos de una jornada |
| `registro.registrar_comerciante` | el registro propio del comerciante, en una transacción |
| `ingesta.previsualizar_archivo`, `resumen_importacion` | la pantalla de mapeo y revisión |
| `ingesta.registros_de_importacion`, `listar_registros_de_ayuda`, `vincular_registro` | conciliación y puntaje |
| `conciliacion.coincidencias_de` | puntaje |
| `conciliacion.senales_de_registro_ciudadano` | la entidad que debe saber que hay un registro por tomar |
| `conciliacion.detalle_de_coincidencia`, `umbrales_vigentes`, `cambiar_umbrales` | la pantalla de revisión de coincidencias (CA-7 y CA-8) |
| `puntaje.puntajes_ordenados` | la lista de candidatos con su probabilidad |
| `entregas.listar_programas`, `obtener_programa`, `obtener_jornada`, `listar_entregas` | puntaje, conciliación, observatorio |
| `entregas.lista_de_jornada`, `candidatos_de_jornada`, `incluir_en_jornada` | flujo C, paso 1 |
| `entregas.conteos_confirmadas_por_zona`, `historial_de_entrega` | observatorio y auditoría de la entrega |
| `entregas.escanear_qr` | el escaneo del entregador: valida y muestra negocio, apoyo y entidad sin confirmar (CA-3) |
| `entregas.confirmar_sin_qr` | el procedimiento alternativo del entregador (CA-14) |
| `entregas.mis_apoyos`, `observar_entrega` | la página Mis apoyos del comerciante y sus acciones "No recibí esta entrega" y "Reportar un problema" (CA-13, CA-19) |
| `entregas.resolver_observacion` | la entidad que resuelve una entrega observada (CA-20) |
| `entregas.reasignar_entrega`, `cancelar_entrega` | la entidad ante un entregador desactivado (CA-22) |
| `observatorio.ultimo_corte` | la ruta pública y las pruebas |
| `conversacion.voz_disponible`, `aviso_de_voz`, `retirar_sensibles`, `transcribir_nota` | Don Dato: la misma transcripción en memoria (ADR 0005) y el mismo filtro de documento, celular y clave |

### Cambios de comportamiento y de firma

| Función | Cambio |
| --- | --- |
| `entregas.confirmar_con_qr` | Dos parámetros opcionales: `clave_idempotencia` y `aceptacion_beneficiario` (por omisión True). Un segundo intento con otra clave o sin clave es `Conflicto`. Desde el #19 los rechazos llevan los textos fijados en el issue y un QR desconocido es `Conflicto` (409) con el mismo texto que uno ajeno, no `ValorInvalido` (422): el rechazo no revela si el identificador existió. Solo escanean el entregador y quien opera la entidad. |
| `entregas.cambiar_estado` | Parámetro opcional `clave_idempotencia` (por palabra clave). La clave vale para una persona y una operación sobre una entrega; una petición que falla no la consume. La ruta lee la cabecera `Idempotency-Key`. |
| `entregas.lista_de_jornada` | A la entidad, cada fila trae además `entregador_desactivado`, `marca` ("entregador desactivado" en las que están en camino o reportadas) y `disponible_para_reasignar` (asignadas). |
| `identidad.crear_beneficiario` | Si lo llama un comerciante, el registro queda a su nombre en el registro ciudadano y, si no tenía otra, recibe su membresía de comerciante allí. Pedir a nombre de otro es `Prohibido`. Parámetro opcional `aviso_version`; la aceptación se guarda en la organización del beneficiario. |
| `identidad.listar_beneficiarios`, `obtener_beneficiario`, `buscar_beneficiario_por_documento`, `buscar_beneficiario_por_telefono` | Para una entidad incluyen los registros ciudadanos que tiene tomados, y ningún otro; tampoco el padrón de una entidad que le concedió su lectura (eso es `listar_padron_concedido`). |
| `identidad.consultar_contacto` | Para una entidad descifra el contacto de su padrón y, mientras dure una concesión de lectura, el del padrón concedido, con motivo `concesion` en la bitácora (decisión de producto pendiente: ver el PR de las concesiones). |
| `registro.registrar_negocio` | Es real (#39). Esta rama le agregó una línea: si lo llama un comerciante, el negocio queda en el registro ciudadano, junto a su beneficiario. El carril de registro la conserva al tocar la función. |
| `puntaje.puntaje_de`, `recalcular` | Las columnas quedan fijadas en `puntaje.contrato.COLUMNAS`. El valor se llama `probabilidad`. |
| `puntaje.puntaje_de` | El `tipo_apoyo` pedido debe ser el de algún programa de la entidad; otro es `ValorInvalido` (422 en la ruta). Un tipo libre dejaría sondear, por la línea "evidencia de otra entidad", qué recibió una persona en otra (CA-18). Es la misma regla de `entregas.candidatos_de_jornada`. |
| `puntaje.recalcular` | Escribe una fila en el historial, así que exige quien opera la entidad (antes, cualquier entidad): el rol `consulta` recibe `Prohibido`. Quien solo lee usa `puntaje_de` o `historial_de`. |
| `puntaje.historial_de`, `encolar_recalculo_de_programa` | Funciones nuevas. `historial_de(sesion, beneficiario_id, tipo_apoyo, programa_id)` devuelve los cálculos guardados, del más antiguo al más reciente, solo de la organización de la sesión. `encolar_recalculo_de_programa(sesion, programa_id)` anota el pedido de recalcular los puntajes guardados de ese tipo de apoyo y devuelve 1, o 0 si ya estaba anotado; debe llamarla jornadas (#18) cuando una entidad cambia el periodo de un programa; hoy nadie la llama. |
| `puntaje.COLUMNAS`, `AVISO` | `COLUMNAS` no cambia. El `aviso` dice ahora que un valor bajo indica ausencia de evidencia en los datos disponibles y no prueba que la persona no haya recibido. |
| `observatorio.cifras_por_zona` | Una fila por zona con una cifra por métrica: el número, "menos de 5" o "reservado". |
| `conciliacion` | La banda se llama "muy alta", "media" o "baja", como en el ADR 0006. |
| `conciliacion.buscar_coincidencias`, `coincidencias_de` | Ya no hay una sola coincidencia por documento con puntaje 1: un registro puede tener varias, de cualquier banda, y trae las de cualquier estado. El puntaje del documento exacto sigue siendo 1, pero un teléfono compartido o un nombre parecido producen coincidencias de banda media con otra persona del padrón. Quien las consume (puntaje, entregas) no debe suponer una coincidencia por registro ni puntaje 1. Cada fila agrega `accion`, `umbrales`, `limitada_a_baja`, `version_de_parametros`, `resuelta_por` y `resuelta_en`, y cada motivo agrega `similitud` y `aporte` (`distancia_m` en la ubicación, y `texto` en el motivo combinado `telefono_y_local`, de tipo `combinada`, cuyo texto es "mismo teléfono y mismo local"). |
| `conciliacion.resolver_coincidencia` | Una coincidencia de banda baja no se resuelve (`Conflicto`). Repetir la misma resolución devuelve la primera, con su autor; resolver al revés es `Conflicto`. Un rechazo se recuerda por los valores comparados: mientras no cambie alguno, la misma pareja no se vuelve a proponer. |

### Errores de `confirmar_con_qr`

| Situación | Error | HTTP |
| --- | --- | --- |
| Entrega inexistente o ajena al entregador | `NoEncontrado` | 404 |
| Entrega anulada o cancelada | `Conflicto` | 409 |
| Entrega ya confirmada, con otra clave o sin clave | `Conflicto`: "Esta entrega ya fue confirmada." | 409 |
| Entrega que no va en camino ni reportada | `Conflicto`: "Esta entrega está en estado <Estado> y no se puede escanear." | 409 |
| QR que no existe o no se reconoce, revocado, reemplazado por uno nuevo o de otro beneficiario (incluido un código "QRS-..." de la lógica simulada de `identidad`) | `Conflicto`: "Este QR no corresponde a esta entrega." | 409 |
| Misma clave de idempotencia que la primera petición | resultado de la primera, sin evento nuevo | 200 |
| `aceptacion_beneficiario=False` | la entrega pasa a observada y no se confirma | 200 |

Los errores se evalúan en ese orden. `escanear_qr` aplica las mismas validaciones sin confirmar. Cada rechazo posterior a la comprobación de que la entrega es de quien escanea queda en la auditoría como `entrega.escaneo_rechazado`, con el motivo (`ya_confirmada`, `estado_no_escaneable`, `qr_desconocido` o `qr_ajeno`), el estado y la vía; se escribe en una transacción aparte, para que sobreviva a la reversión de la petición, y nunca lleva el código del QR ni datos personales (CL-6, CA-16). Por eso se escribe antes de cualquier escritura de la transacción de la petición.

### Observación, resolución y entregador desactivado (#19)

La observación deja en el historial quién la pidió y de dónde viene: `origen` es "reporte del beneficiario" (el comerciante, con `motivo` `no_recibi` o `problema` y su `nota`), "el beneficiario no aceptó" (el escaneo sin aceptación). La nota queda en el historial y nunca en la auditoría, porque puede traer datos personales.

`confirmar_sin_qr` (el entregador, con `motivo` `sin_telefono`, `sin_qr` o `qr_ilegible` y su `nota`) no observa la entrega: la deja reportada, con `origen` "confirmación alternativa" en el historial (#107). Desde reportada, el QR opaco de la persona (`confirmar_con_qr` o su aceptación en Mis apoyos) la pasa a confirmada; el reporte solo nunca confirma. La entidad la ve como reportada y puede dejarla observada con `cambiar_estado`.

`resolver_observacion` agrega un evento de resolución (`tipo` "resolucion", con `resolucion` `se_sostiene` o `se_desestima` y el motivo). Si se sostiene, la entrega sigue observada y no cuenta; si se desestima, vuelve al estado que tenía antes de la observación según el historial (en camino, reportada o confirmada, nunca asignada ni programada). Una confirmación alternativa desestimada vuelve a reportada. Si el historial no conoce ese estado (la semilla no trae historial y el de la simulación se pierde al reiniciar), vuelve a reportada y el evento lo dice con `estado_previo_sin_historial`: sin el escaneo que la confirmó no se acredita como confirmada. Una observación se resuelve una sola vez.

Ante un entregador desactivado (su fila de `entregador` está anulada), `lista_de_jornada` marca sus entregas y la entidad las atiende con `asignar_entregador` (asignadas, que aún no salieron), `reasignar_entrega` (en camino o reportadas: conserva el estado y cambia solo el entregador) o `cancelar_entrega` (con motivo; la entrega se anula, no se borra).

Pedidos al carril 1 para reemplazar la simulación sin cambiar las firmas:

1. Tabla del historial de la entrega (solo inserciones, con RLS) con las columnas del evento: `entrega_id`, `estado_anterior`, `estado_nuevo`, `ocurrido_en`, `usuario_id`, `rol` y los atributos `tipo`, `via`, `origen`, `motivo`, `nota`, `resolucion`, `beneficiario_id`, `entregador_id`, `entregador_anterior` y `estado_previo_sin_historial`. Hoy viven en `nucleo.simulacion.historial_entregas`.
2. Tabla de claves de idempotencia, única por entrega, operación, usuario y clave, con el resultado de la primera petición. Hoy vive en `nucleo.simulacion.claves_idempotencia`.
3. Función SQL con permisos propios (SECURITY DEFINER) para confirmar con QR: comprueba que la entrega es del entregador de la sesión y que va en camino o reportada, pasa a confirmada u observada y escribe el evento y la auditoría en la misma transacción. Otra para el procedimiento alternativo (en camino a reportada y a observada). Un disparador debe impedir que otra vía llegue a confirmada (CA-10 en la base).
4. Funciones con permisos propios para el comerciante: leer sus entregas de cualquier organización (estado, nombre de la entidad, apoyo y fecha, nada más) y pasar a observada una suya que esté reportada o confirmada. Hoy las simula `simulacion.sesiones_por_organizacion`, que en PostgreSQL solo ve la organización de la sesión: con la base real, Mis apoyos responde vacío y reportar un problema, `NoEncontrado`, hasta que existan.
5. El QR real (#24) debe seguir contestando `estado_del_qr` y `resolver_qr` al entregador sin dejarle ver el padrón.

`tests/test_entregas_escaneo.py` corre el recorrido del entregador y de la entidad contra los dos backends; Mis apoyos y las rutas, solo contra JSON.

### Registro ciudadano, toma y permisos nuevos

Lo que un comerciante registra por su cuenta (web o chat) pertenece a una organización de tipo `ciudadania`, "Registro ciudadano (FICTICIO)" en la semilla. Ninguna entidad lo trae en su padrón y ninguna lo ve por defecto: es una decisión de Efraín sobre la matriz de [actores-y-permisos.md](../producto/actores-y-permisos.md). Una entidad llega a ese registro en tres pasos.

Primero recibe una señal. `conciliacion.senales_de_registro_ciudadano` le avisa solo de los registros que podrían ser los de personas que ya conoce, y devuelve `registro_ciudadano_id`, `clase` y `senal`. La clase es "posible duplicado" si la persona ya está en su padrón y "posible complemento" si solo está en un registro de ayuda de sus archivos; la señal es el documento exacto (`documento`) o el teléfono por su índice ciego (`telefono`, o `telefono y local` si además coincide el nombre del negocio que la entidad tiene junto a ese mismo teléfono; el local solo no da señal). Un teléfono compartido señala todos sus registros. No lleva teléfono, documento, nombre ni negocio. Parte de lo que la entidad ya tiene, incluido lo que ella misma importa: un archivo con documentos o teléfonos inventados también produce señales, y la cuota diaria, el registro de cada cruce y la alerta por lotes del control 9 de `seguridad-y-privacidad.md` todavía no están construidos (#128, CA-3). Es una lectura de las clases del [ADR 0006](../adr/0006-conciliacion-de-registros.md), que las define para ayudas entre entidades; el issue #16 la confirma o la corrige.

Luego lo toma. Una persona de la entidad (rol entidad o admin), identificada y con un motivo, llama `identidad.tomar_registro(sesion, beneficiario_id, motivo)`. Queda una fila de `toma_registro` con quién (`tomado_por`), cuándo (`creado_en`) y por qué (`motivo`), y el asiento de auditoría `registro.tomar`. Desde ahí esa entidad, y ninguna otra, ve el beneficiario y su negocio completos y sin poder escribirlos. Si el registro no existe o no es ciudadano responde `NoEncontrado`, sin distinguir los dos casos; si la entidad ya lo tiene tomado, `Conflicto`.

Si deja de necesitarlo, anula la toma. `identidad.anular_toma(sesion, toma_id, motivo)` marca `anulado_en`, `anulado_por` y `anulado_motivo` y la entidad deja de verlo. Nada se borra: la toma anulada sigue en la tabla y en la auditoría (`registro.soltar`), y la entidad puede tomarlo de nuevo con otra toma.

La cuenta pasa a la entidad. El enlace de acceso de un solo uso (`identidad.emitir_enlace_de_acceso`, #45) exige que el comerciante tenga una única membresía vigente de rol comerciante en la organización de quien lo emite y que su beneficiario, con el teléfono en `contacto_cifrado`, sea visible para esa entidad. Por eso `tomar_registro` también anula la membresía de comerciante que la persona tenía en el registro ciudadano (`anulado_motivo` es "tomado por" seguido del nombre de la organización, y `anulado_por` es la persona de la entidad) y crea una vigente en la entidad, con el mismo nombre visible. Lo hace la función SQL `traza.acceso_tomar_membresia` (SECURITY DEFINER), que `nucleo.sesion.tomar_membresia` llama en la misma transacción, y la emula el backend JSON. Solo mueve la membresía de quien tiene una sola, de comerciante, en el registro ciudadano: si otra entidad lo tomó antes, la cuenta es de la primera y las demás solo ganan la vista. Anular la toma no devuelve la membresía, porque la cuenta ya es de la entidad. `identidad.crear_beneficiario` da esa membresía a quien se registra por su cuenta, con un nombre genérico: el nombre de la persona va solo en su contacto cifrado. `tests/test_enlace.py` prueba el recorrido completo en los dos backends: el comerciante se registra, la entidad no puede emitir el enlace, toma el registro, emite el enlace sin `EnlaceNoEmitido` y el comerciante entra con él.

Las mismas políticas están en `nucleo/datos/politicas.py` (backend JSON) y en SQL (`db/migraciones/0005_registro_ciudadano.sql` (la organización, la toma y el paso de la membresía; el núcleo, porque identidad tiene reservada su numeración), `modulos/registro/migraciones/0002_negocio_propio_y_ciudadano.sql` y `modulos/entregas/migraciones/0002_entregador_actualiza.sql`). `tests/test_politicas_registro_y_entrega.py` corre contra los dos backends y trata de romperlas; `tests/test_postgres.py` lo hace con SQL directo.

| Tabla | Quién | Qué puede |
| --- | --- | --- |
| beneficiario | comerciante | Crear el suyo en el registro ciudadano, con su propio `usuario_id`. No lo modifica ni lo anula. |
| beneficiario | entidad | Ver los del registro ciudadano solo mientras tenga una toma vigente sobre cada uno. No los escribe. |
| negocio | comerciante | Leer y crear los suyos, en el registro ciudadano. |
| negocio | entidad | Ver los del registro ciudadano que tomó. No los escribe. |
| usuario_organizacion | comerciante | Crear su membresía de comerciante en el registro ciudadano, para sí mismo. |
| toma_registro | entidad (rol entidad o admin) | Ver las de su organización (consulta también las lee) y anularlas. Crear una solo a su nombre (`tomado_por` es quien llama), con su organización y sobre un beneficiario que existe y es ciudadano; sobre cualquier otro no deja nada. Una entidad no ve las tomas de otra. |
| toma_registro | todos | Nadie edita `beneficiario_id`, `tomado_por` ni `motivo` (disparador en SQL, repositorio en JSON). Una entidad tiene a lo sumo una toma vigente por registro (índice único parcial). |
| entrega | entregador | Pasar la suya de asignada a en camino y de en camino a reportada. No cambia otra columna ni la anula. |

Una política no distingue columnas, así que en SQL un disparador acota al entregador a la columna `estado` y a esas dos transiciones, y otro deja en la toma solo las marcas de anulación. A confirmada se llega solo con el QR, por una función con permisos propios que define el issue #19; la simulación la imita con una sesión de entidad dentro de `confirmar_con_qr` y la deja marcada. Las funciones SQL `traza.es_registro_ciudadano`, `traza.organizacion_ciudadana`, `traza.es_beneficiario_ciudadano` y `traza.acceso_tomar_membresia` son SECURITY DEFINER con `search_path` fijo y sin permiso para PUBLIC; la sesión pide la organización ciudadana con `sesion.organizacion_ciudadana()`.

Puntos que quedan abiertos, para Efraín y para los issues dueños:

- Una entidad que no conoce a la persona no recibe señal y no puede descubrir su registro. Es la consecuencia de la regla (nadie recorre el registro ciudadano), pero deja sin candidatos de jornada a quienes solo se registraron por su cuenta. El guion de demo lo resuelve dándole a la Alcaldía el identificador de Juan; hace falta decidir una vía real (por ejemplo, que la persona comparta su QR con la entidad).
- Con PostgreSQL la señal no devuelve nada hasta que el issue #16 la entregue como función SECURITY DEFINER (como `nucleo/cruce.py`); la toma y sus políticas ya son reales en los dos backends.
- El comerciante crea su propia membresía en el registro ciudadano al registrarse (política nueva, solo para él mismo y solo allí). Si la regla de que solo el admin crea cuentas (#47, CA-27) debe cubrir también esta membresía, la crearía una función con permisos propios al registrar, en vez de la política.
- `registro.registrar_negocio` (real, #39) comprueba, desde el #43, que el beneficiario sea visible para quien registra: uno de otra organización, uno anulado y uno que no existe reciben el mismo `NoEncontrado`, así que la respuesta no sirve para averiguar quién está registrado. La comprobación es de la función; la política de `negocio` en SQL no la exige por sí sola, y como la llave foránea no pasa por RLS, esa defensa en la base queda para el carril dueño de la tabla.

### Concesión de lectura entre entidades

La entidad dueña de un padrón le concede a otra la lectura de los datos personales de ese padrón (issue #12, CA-26, CL-11 y la parte de CA-27 sobre quién concede). Las reglas de producto están en [actores-y-permisos.md](../producto/actores-y-permisos.md). Aquí va lo que hacen el contrato, la base y las rutas.

| Función de `identidad` | Quién | Qué hace |
| --- | --- | --- |
| `conceder_lectura(sesion, organizacion_receptora_id=, dias=None)` | admin | Crea la concesión de la organización de la sesión a la receptora. `dias` por omisión sale de `seguridad.acceso.vigencia_concesion_dias` (30; de 1 a 365). Si hay una vencida a la misma receptora la anula con su motivo y concede la nueva; si hay una vigente, `Conflicto`. `Prohibido` si no es administrador, `ValorInvalido` si la receptora es la propia o `dias` está fuera de rango, `Conflicto` si la receptora no existe. Audita `concesion.concedida`. |
| `listar_concesiones(sesion, incluir_anuladas=False)` | admin | Las que dio y las que recibió. Cualquier otro rol recibe la lista vacía. |
| `anular_concesion(sesion, concesion_id, motivo)` | admin de la dueña | Marca fecha, autor y motivo. `Prohibido` para el administrador de la receptora, `NoEncontrado` para quien no ve la tabla, `RegistroAnulado` si ya estaba anulada. Audita `concesion.anulada` con la receptora y sin el motivo: es texto libre, la bitácora no se corrige y el motivo ya está en la concesión. |
| `listar_organizaciones_receptoras(sesion)` | admin | `id`, `nombre` y `tipo` de las demás organizaciones vigentes, sin el registro ciudadano. Es lo único que una sesión sabe de las organizaciones ajenas; en SQL lo contesta `traza.organizaciones_receptoras()`. |
| `listar_padron_concedido(sesion, organizacion_duena_id)` | entidad, admin, consulta | Los beneficiarios sin anular del padrón de la dueña mientras la concesión esté vigente; vacío si no la hay. Si devuelve filas deja `beneficiario.consultado_por_concesion` con los identificadores internos (CA-14). |
| `obtener_beneficiario_concedido(sesion, beneficiario_id)` | entidad, admin, consulta | Uno solo, con la misma bitácora; `None` si es del padrón propio o no hay concesión. |

Cómo se hace cumplir. La tabla `concesion` (migración `modulos/identidad/migraciones/0007_concesiones.sql`) tiene RLS forzado. La ven los administradores de las dos organizaciones, la crea y la anula el de la dueña, y sus términos no se editan (disparador en SQL, repositorio en JSON). La función `traza.tiene_concesion(p_org_duena)` (SECURITY DEFINER, `search_path` fijo, sin permiso para PUBLIC) dice si la organización de los claims tiene hoy una concesión vigente de esa dueña, con las dos organizaciones vigentes; solo responde por la organización de quien pregunta. Esta función y `traza.organizaciones_receptoras()` son propiedad de `traza_funciones` (ADR 0002), que solo puede leer `concesion` y `organizacion`, con políticas propias (`concesion_funciones` y `organizacion_funciones`). La política de lectura de `beneficiario` la usa, y la emula `politicas._por_concesion` en el backend JSON. Se evalúa en cada petición: no hay nada que invalidar al vencer, anular la concesión o anular una organización.

La tabla es el registro de lo que se autorizó, así que ni por SQL escrito a mano se puede falsear. Las fechas que escribe la aplicación (`creado_en`, `anulado_en`) se comparan con la hora de la base con un minuto de margen, `vence_en` no pasa de 366 días desde ahora, el autor es quien firma la sesión y una concesión nace sin anular. Un reloj de la aplicación desfasado más de un minuto hace fallar la concesión con un error de permisos en vez de mover el vencimiento sin que nadie lo note. `tests/test_concesiones.py` intenta cada una de esas violaciones con el rol de la aplicación.

Para otro carril que quiera abrir una tabla suya a la concesión: agrega `OR (anulado_en IS NULL AND traza.tiene_concesion(organizacion_id))` a su política de lectura (nunca a la de escritura), la emula en `politicas.py` con `_por_concesion` y declara la tabla en `LEIBLES_POR_CONCESION` de `tests/test_concesiones.py`. Puntaje, conciliación y entregas no la usan: por decisión de producto la concesión no incluye puntajes, coincidencias ni jornadas. Hoy solo `beneficiario` la usa. `tests/test_concesiones.py::test_solo_la_politica_de_beneficiario_consulta_la_concesion` falla si otra política o función la menciona sin decirlo.

El resto de módulos no se entera. `listar_beneficiarios`, `obtener_beneficiario`, `buscar_beneficiario_por_documento` y el descifrado del teléfono al emitir un enlace descartan lo que la sesión lee solo por concesión (`nucleo.sesion.solo_por_concesion`). Sin eso, la conciliación de la receptora calcularía coincidencias contra las personas de la dueña y una persona del padrón ajeno contaría como ya registrada.

La bitácora de una lectura concedida la ve el administrador de la organización de quien consultó, porque la auditoría se ve por la organización de quien actúa. La entidad dueña no ve en la suya quién leyó su padrón.

### Cruce entre entidades sin exponer la fila ajena

El puntaje de una entidad suma evidencia de otra, y el cruce clasifica duplicados, pero ninguna entidad lee filas de otra. `nucleo/cruce.py` es la vía: lee las demás organizaciones por dentro y devuelve un número (`factor_de_otras_entidades`) o un conjunto de tipos de apoyo (`tipos_de_apoyo_en_otras_entidades`). Nunca devuelve una fila, un archivo, una fecha ni el nombre de la entidad. El puntaje muestra esa evidencia como una sola línea, "evidencia de otra entidad".

Con PostgreSQL esas dos funciones devuelven 0 y el conjunto vacío, que es lo seguro. Su versión real es una función SECURITY DEFINER que devuelve el mismo agregado. La entregan los issues #16 y #17, porque su forma depende de cómo guarden esos módulos las coincidencias y las evidencias; aquí no se escribió. `tests/test_cruce.py` fija lo que debe conservar.

El observatorio recorre las organizaciones con una sesión de entidad por organización (`nucleo/simulacion.py`) y lee cada módulo por su contrato. Solo publica agregados, pero ahí las filas pasan por el módulo: en la versión real el corte lo calcula una función SQL (issue #20).

### Los huecos del guion de demo

El guion de demo (`docs/desarrollo/guion-demo.md`, `src/tests/test_guion_demo.py`) encontró nueve puntos que no alcanzaban. Así quedaron.

| # | Hueco | Estado |
| --- | --- | --- |
| 1 | El comerciante no podía escribir su beneficiario ni su negocio | Cerrado: política en los dos backends y organización de registro ciudadano. Queda abierto si el registro de quien no tiene ninguna organización en su sesión debe pasar por un canal sin sesión (hoy exige la sesión de un comerciante). |
| 2 | El comerciante no leía su propio negocio | Cerrado: política de `negocio`. |
| 3 | `puntaje_de` no fijaba columnas | Cerrado: `puntaje.contrato.COLUMNAS`, con `probabilidad`, los motivos propios y la línea agregada. |
| 4 | El puntaje usa evidencia de otra entidad sin exponer su fila | Cerrado en el backend JSON con `nucleo/cruce.py`. En PostgreSQL la entregan #16 y #17. |
| 5 | No había candidatos de jornada ni forma de incluir beneficiarios | Cerrado: `candidatos_de_jornada` e `incluir_en_jornada`; `asignar_entregador` ya tiene entregas sobre qué operar. |
| 6 | El entregador no podía actualizar su entrega | Cerrado: política de `entrega` con disparador, en los dos backends. |
| 7 | `confirmar_con_qr` sin clave de idempotencia, sin aceptación y sin errores definidos | Cerrado: parámetros opcionales y tabla de errores, con pruebas. |
| 8 | Sin conteos de confirmadas por zona ni ruta pública | Cerrado: `conteos_confirmadas_por_zona` y `GET /api/observatorio/cifras` sin sesión. |
| 9 | Menos de 5 personas en la zona de Juan | Cerrado: CALI-001 tiene 12 personas registradas y 5 atendidas. |

La prueba del guion corre ahora sobre las rutas HTTP que propone `guion-demo.md`, `ETAPAS_SIMULADAS` quedó vacía y pasa también con `TRAZA_GUION_ESTRICTO=1`. Dos ajustes de la propia prueba salieron de este trabajo: `Guion.montada` consulta el esquema OpenAPI, porque `app.routes` ya no aplana los routers incluidos, y el puntaje de alimentos se pide con el programa de la Alcaldía, porque un programa de la Fundación no es visible para otra entidad. Que ninguna etapa corra simulada por la prueba no significa que los contratos sean reales: cada función de la tabla de arriba sigue marcada con el issue que la reemplaza.

### Rutas montadas

| Método y ruta | Quién | Contrato |
| --- | --- | --- |
| `POST /api/registro/registros` | comerciante | `registro.registrar_comerciante` |
| `POST /api/identidad/tomas`, `POST /api/identidad/tomas/{id}/anulacion`, `GET /api/identidad/tomas` | entidad | `identidad.tomar_registro`, `anular_toma`, `listar_tomas` |
| `POST /api/identidad/concesiones` (`organizacion_receptora_id`, `dias` opcional), `POST /api/identidad/concesiones/{id}/anulacion` (`motivo`), `GET /api/identidad/concesiones` | admin | `identidad.conceder_lectura`, `anular_concesion`, `listar_concesiones` |
| `GET /api/identidad/receptoras-de-concesion` | admin | `identidad.listar_organizaciones_receptoras` |
| `GET /api/conciliacion/senales-registro-ciudadano` | entidad | `conciliacion.senales_de_registro_ciudadano` |
| `POST /api/identidad/beneficiarios/{id}/qr`, `GET .../qr`, `GET /api/identidad/qr/{codigo}`, `GET /api/identidad/usuarios/{id}/rol` | según el caso | `identidad` |
| `GET /api/registro/negocios/de-beneficiario/{id}`, `GET /api/registro/conteos-por-zona` | entidad | `registro` |
| `POST /api/ingesta/previsualizaciones`, `POST /api/ingesta/importaciones` (multipart, hasta 10 MiB) | entidad | `ingesta.previsualizar_archivo`, `importar_archivo` |
| `GET /api/conciliacion/importaciones/{id}/coincidencias`, `POST /api/conciliacion/coincidencias/{id}/resolucion` | entidad | `conciliacion` |
| `GET /api/puntaje/beneficiarios/{id}?tipo_apoyo=&programa_id=` | entidad | `puntaje.puntaje_de` |
| `POST /api/entregas/programas`, `POST /api/entregas/jornadas`, `GET .../jornadas/{id}/candidatos?tipo_apoyo=`, `POST .../jornadas/{id}/entregas`, `POST .../jornadas/{id}/cancelacion`, `POST /api/entregas/asignaciones`, `POST .../entregas/{id}/retiro` | entidad | `entregas` |
| `GET /api/entregas/mis-entregas` | entregador | `entregas` |
| `POST /api/entregas/entregas/{id}/entregador`, `.../estado`, `.../confirmacion` (cabecera `Idempotency-Key` en las dos últimas) | entidad o entregador | `entregas` |
| `POST /api/entregas/entregas/{id}/escaneo` (el código viaja en el cuerpo) | entregador (o entidad que opera) | `entregas.escanear_qr` |
| `POST /api/entregas/entregas/{id}/confirmacion-alternativa` (`Idempotency-Key`) | entregador | `entregas.confirmar_sin_qr` |
| `GET /api/entregas/entregas/{id}/historial`, `GET /api/entregas/jornadas/{id}/entregas` | entidad | `entregas.historial_de_entrega`, `lista_de_jornada` |
| `POST /api/entregas/entregas/{id}/resolucion`, `.../reasignacion`, `.../cancelacion` | entidad que opera | `entregas.resolver_observacion`, `reasignar_entrega`, `cancelar_entrega` |
| `GET /api/entregas/mis-apoyos`, `POST /api/entregas/mis-apoyos/{id}/observacion` (`Idempotency-Key`) | comerciante | `entregas.mis_apoyos`, `observar_entrega` |
| `GET /api/observatorio/cifras` | cualquiera, sin sesión | `observatorio.cifras_por_zona` |
| `POST /api/observatorio/cortes` | entidad | `observatorio.publicar_corte` |

Las rutas de importación reciben el archivo con `python-multipart` (versión fijada en `requirements.txt`) y rechazan lo que pasa de 10 MiB con 413.

## Datos simulados de la semilla

`scripts/generar_datos_simulados.py` genera todo (`make datos-simulados`); los JSON no se editan a mano. Cali tiene siete zonas.

| Zona | Personas registradas | Atendidas | En el corte público |
| --- | --- | --- | --- |
| CALI-001 | 13 | 5 | las cifras se publican |
| CALI-002 | 7 | 7 | se publican |
| CALI-003 | 14 | 8 | se publican |
| CALI-004 | 3 | 3 | "menos de 5" |
| CALI-005 | 2, una con cinco negocios | 2 | "menos de 5": seis negocios de dos personas no son cinco personas |
| CALI-006 y CALI-007 | 0 | 0 | 0 |

Tres comerciantes se registraron por su cuenta (registro ciudadano) y cada uno tiene su membresía de comerciante allí. El primero es Camila: señal "posible duplicado" para la Alcaldía (ya está en su padrón) y, para la Fundación, que ya lo tomó, la cuenta pasó a la Fundación (su membresía en el registro ciudadano está anulada con "tomado por Fundación Esperanza Ficticia (FICTICIO)" y tiene una vigente en la Fundación). El segundo figura como registro de ayuda sin vincular de la Alcaldía ("posible complemento" para ella) y el tercero no coincide con nadie. Ninguna entidad ve a los dos últimos.

La Alcaldía y la Fundación comparten personas, para probar el cruce: Juan (kit de alimentos de la Fundación, sin vincular), Camila (bono de arriendo) y Diego (entrega confirmada de la Fundación, que para la Alcaldía es evidencia de otra entidad). La jornada 2 de la Alcaldía trae una entrega en cada estado. "Entregada" es el estado `reportada` y "cancelada" es una entrega anulada con motivo, porque el esquema no tiene un estado propio; las fallidas del observatorio operativo son las observadas y las canceladas. La jornada 7 trae cinco candidatos con puntajes de 0, 0,60, 0,70, 0,90 y 0,95 para probar el orden.

Tres archivos de ejemplo para la ingesta, en `src/app/datos_simulados/archivos/`, con encabezados distintos y errores típicos (fecha imposible, monto con letras o con centavos, ciudad o tipo de apoyo vacíos, documento inválido, teléfono corto, fila duplicada, fila en blanco): un CSV con coma (`fundacion_esperanza_diciembre_ficticio.csv`), uno con punto y coma en Windows-1252 (`alcaldia_historico_ficticio.csv`) y un XLSX con título antes de los encabezados (`gremio_comerciantes_ficticio.xlsx`). El XLSX lo escribe `openpyxl` con fechas fijas, así que sus bytes no cambian. Para que sus documentos coincidan con la semilla hay que usar las llaves de `appsettings.example.json`.

## Pruebas que protegen a los demás

`make test` corre todo. Estas pruebas fallan si una migración o una tabla nueva rompe las reglas:

- Sin base de datos, y por tanto en el CI: ninguna migración contiene DELETE, TRUNCATE ni DROP TABLE o COLUMN fuera de la región marcada; las fronteras entre módulos; los archivos JSON tienen las columnas del registro de esquema.
- Con la base de `make db-up`: toda tabla del esquema `traza` tiene RLS habilitado y forzado, triggers contra DELETE y TRUNCATE, ningún permiso de borrado para la aplicación y ninguno para el rol público; el esquema registrado es el de la base; el mismo conjunto de pruebas de contrato pasa contra JSON y PostgreSQL. El CI no tiene base todavía y las salta; `pytest -ra` lista cada una con su motivo.

## Registro conversacional (#23)

`conversacion` no lee ni escribe tablas de otro módulo. Pregunta lo que el motor único de registro dice que falta y, al confirmar, le entrega los campos por `registro.contrato` (`campos_del_registro`, `validar_registro` y `confirmar_registro_de_canal`, PR #65). Mientras ese contrato no exista, las rutas del chat responden 503 con "El registro por chat todavía no está disponible. Puede registrarse con el formulario web.".

| Método y ruta | Quién | Qué hace |
| --- | --- | --- |
| `GET /api/conversacion/aviso` | cualquiera | Aviso previo armado desde los proveedores configurados y capacidades activas |
| `POST /api/conversacion/conversaciones` | cualquiera | Abre una conversación; su primer mensaje es el aviso |
| `POST /api/conversacion/aviso` | quien tiene la conversación | Acepta o rechaza el aviso previo |
| `POST /api/conversacion/mensajes`, `POST /api/conversacion/audio` (multipart, hasta 2 MiB) | quien tiene la conversación | Texto o nota de voz, con `Idempotency-Key` opcional |
| `POST /api/conversacion/campos` | quien tiene la conversación | Fija o corrige un campo con su control propio (clave, documento, Corregir) |
| `POST /api/conversacion/confirmacion` | quien tiene la conversación | Confirma con el aviso de tratamiento aceptado; `Idempotency-Key` obligatoria |

El identificador de la conversación viaja en la cabecera `X-Traza-Conversacion`, nunca en la dirección, para que no quede en los registros de acceso. Cada cliente tiene un tope de 60 mensajes por hora. Transcripción y extracción están detrás de las interfaces `Transcriptor` y `Extractor` de `conversacion/capacidades.py`; sin implementación registrada, cada capacidad queda apagada y el chat sigue campo por campo.
