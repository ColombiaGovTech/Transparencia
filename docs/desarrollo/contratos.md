# Módulos y contratos

La API es un monolito modular. Cada módulo vive en `src/app/modulos/MODULO/` con `contrato.py` (lo único que otros módulos pueden importar), `rutas.py` (el router que `main.py` monta en `/api/MODULO`) y `migraciones/` (SQL numerado). Lo común vive en `src/app/nucleo/`. Una prueba con `ast` (`src/tests/test_fronteras.py`) hace fallar el CI si un módulo importa los internos de otro, si importa los almacenes de datos o `psycopg`, o si el núcleo importa un módulo.

## Módulos

| Módulo | Carpeta | Contrato | Issue dueño | Tablas que escribe |
| --- | --- | --- | --- | --- |
| Identidad y acceso | `src/app/modulos/identidad/` | `contrato.py` | 3 | `organizacion`, `usuario_organizacion`, `entregador`, `beneficiario` |
| Registro y canales | `src/app/modulos/registro/` | `contrato.py` | 5 a 7 | `negocio` |
| Ingesta | `src/app/modulos/ingesta/` | `contrato.py` | 9 | `registro_ayuda` |
| Conciliación | `src/app/modulos/conciliacion/` | `contrato.py` | 10 | ninguna todavía |
| Puntaje | `src/app/modulos/puntaje/` | `contrato.py` | 11 | ninguna todavía |
| Jornadas y entregas | `src/app/modulos/entregas/` | `contrato.py` | 12 y 13 | `programa`, `jornada`, `entrega` |
| Auditoría | `src/app/modulos/auditoria/` | `contrato.py` | núcleo, ya implementado | `auditoria` (por el repositorio) |
| Observatorio | `src/app/modulos/observatorio/` | `contrato.py` | 14 | `zona` |

Las funciones de cada contrato llevan tipos y docstring. Las que no son del núcleo lanzan `NotImplementedError` con el número del issue que las implementa. Ya están implementadas las de auditoría, `obtener_organizacion` de identidad y `listar_zonas` y `obtener_zona` de observatorio, porque solo leen tablas del núcleo.

También está implementada `emitir_enlace_de_acceso` de identidad (issue #12, CA-25): el canal conversacional la llama al terminar el registro por WhatsApp, con la sesión de un administrador u operador de la organización del comerciante. Quien llama no escoge el teléfono: el enlace queda atado al que está cifrado en el registro del beneficiario, y el canal lo envía solo a `EnlaceEmitido.telefono`, con `EnlaceEmitido.valor` en el fragmento de la URL de la interfaz (`/acceso#<valor>`). El valor es secreto: no se guarda ni se registra. Vale 24 horas y una sola vez, y se consume con POST `/api/identidad/enlace`, nunca con GET, porque la vista previa de WhatsApp abriría el enlace. Si la persona no es comerciante vigente de esa organización, no tiene un beneficiario con teléfono, ya tiene clave o el teléfono es la cuenta de otra persona, lanza `EnlaceNoEmitido`.

Reglas de frontera:

- Un módulo solo escribe y lee sus tablas. Las de otro las pide por el `contrato` de ese módulo; el repositorio lo exige y lanza `TablaAjena`.
- Todas las funciones de contrato reciben la sesión de datos de quien llama, para que un cambio y sus eventos viajen en la misma transacción.
- Para suscribirse a eventos, un módulo define `iniciar()` en su `__init__.py`; `main.py` lo llama al arrancar.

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
- Eventos: `nucleo.eventos` (`BeneficiarioRegistrado`, `ImportacionGuardada`, `CoincidenciaResuelta`, `EntregaCambioEstado`). `publicar(evento, sesion)` entrega el evento a sus manejadores dentro de la misma transacción.

### Cambiar de backend y dónde están los datos

| `datos.backend` | Datos | Cómo se cambia |
| --- | --- | --- |
| `json` (por defecto) | `src/app/datos_simulados/*.json` | `appsettings.json`; `datos.json_persistir` y `datos.json_ruta_estado` guardan los cambios fuera del repositorio |
| `postgres` | PostgreSQL con PostGIS | `make db-up migrar sembrar`; `database.url` apunta a la base con el rol `traza_conexion` |

Archivo y tabla de cada JSON: `organizaciones.json` (`organizacion`), `usuarios.json` (`usuario_organizacion`), `entregadores.json` (`entregador`), `beneficiarios.json` (`beneficiario`), `negocios.json` (`negocio`), `zonas.json` (`zona`), `programas.json` (`programa`), `jornadas.json` (`jornada`), `entregas.json` (`entrega`) y `registros_ayuda.json` (`registro_ayuda`). Todos son ficticios y lo dicen en su encabezado.

### Cuatro lugares que cambian juntos

El esquema de una tabla vive en cuatro sitios que deben coincidir. Las pruebas comparan los tres primeros con la base real y con los archivos de semilla:

1. La migración SQL del módulo dueño, que termina con `SELECT traza.proteger_tabla('traza.TABLA');` (RLS forzado, sin DELETE ni TRUNCATE, permisos mínimos) y sus `CREATE POLICY`.
2. El registro de `src/app/nucleo/datos/esquema.py` (columnas, tipos, dueño, archivo JSON).
3. El archivo JSON de `src/app/datos_simulados/` (mismas columnas, datos ficticios). Se regenera con `make datos-simulados`.
4. Las políticas en Python, `src/app/nucleo/datos/politicas.py`, que emulan en el backend JSON las políticas de SQL.

Una tabla nueva usa los cuatro; una columna nueva, los tres primeros. Una migración ya aplicada no se edita: se escribe otra con el número siguiente.

## Pruebas que protegen a los demás

`make test` corre todo. Estas pruebas fallan si una migración o una tabla nueva rompe las reglas:

- Sin base de datos, y por tanto en el CI: ninguna migración contiene DELETE, TRUNCATE ni DROP TABLE o COLUMN fuera de la región marcada; las fronteras entre módulos; los archivos JSON tienen las columnas del registro de esquema.
- Con la base de `make db-up`: toda tabla del esquema `traza` tiene RLS habilitado y forzado, triggers contra DELETE y TRUNCATE, ningún permiso de borrado para la aplicación y ninguno para el rol público; el esquema registrado es el de la base; el mismo conjunto de pruebas de contrato pasa contra JSON y PostgreSQL. El CI no tiene base todavía y las salta; `pytest -ra` lista cada una con su motivo.
