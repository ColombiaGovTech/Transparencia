# Las ocho reglas de TRAZA

Valen para todos los flujos. Si una opción técnica incumple alguna, se descarta. Un PR que las rompa no se fusiona, aunque pase las pruebas.

| # | Regla | Qué significa en concreto | Dónde se comprueba |
|---|---|---|---|
| 1 | La IA propone, una persona confirma | Extracción, mapeo y coincidencias son sugerencias. Guardar, vincular y excluir lo decide una persona | Flujos A y B |
| 2 | QR opaco y revocable | El código lleva un identificador aleatorio, sin datos personales, y se puede invalidar | Flujos A y C |
| 3 | Confirmar exige presencia | Solo el escaneo con el beneficiario presente confirma. Sin QR, la entrega queda en revisión | Flujo C |
| 4 | Nada público es personal | El observatorio solo muestra agregados por zona | Flujo D |
| 5 | Acceso por autorización | Cada entidad y cada entregador ven solo los registros que les corresponden | Todos |
| 6 | Todo deja rastro | Quién hizo qué y cuándo: importaciones, vinculaciones, cambios de estado y confirmaciones | Todos |
| 7 | No se inventa ni se excluye | Ningún campo se rellena por suposición y nadie queda fuera de una jornada de forma automática | Flujos B y C |
| 8 | El puntaje ordena, no decide | La probabilidad de recepción previa sirve para ver primero a quien no ha recibido; nunca bloquea ni excluye a nadie | Puntaje y flujo C |

## Cómo se hacen cumplir

Las reglas 4, 5 y 6 se hacen cumplir en la base de datos y no solo en la aplicación: permisos por fila, agregados calculados en la base y una bitácora que solo admite inserciones (ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md)). Un error de filtrado en una pantalla o en una ruta no debe poder romperlas. Lo que la base no puede impedir es un error al fijar la identidad del usuario: por eso esa identidad se fija en un solo punto del código, con prueba. El detalle está en [arquitectura/seguridad-y-privacidad.md](../arquitectura/seguridad-y-privacidad.md).

Las reglas 1, 7 y 8 se comprueban con pruebas de aceptación en cada issue: ninguna ruta crea una vinculación, una exclusión o una entrega confirmada sin una acción humana registrada.

## Exigencias técnicas que se derivan

Decisión del equipo: las ocho reglas vienen de la propuesta; las exigencias de esta tabla las añadió el equipo para cumplirlas, y la última columna remite al ADR que decide cada una. Valen para todo el código.

| Exigencia | Razón | Regla | Decisión |
|---|---|---|---|
| La IA recibe de un archivo importado solo encabezados, valores de catálogo y la forma de cada celda (dígitos como 9, letras como a o A), nunca documento, nombre ni teléfono. La comparación de datos personales se hace en el servidor, sin modelo de lenguaje | Un proveedor externo no debe ver datos de personas afectadas, y una celda con instrucciones maliciosas no encuentra nada privado que filtrar | 1 y 5 | ADR [0006](../adr/0006-conciliacion-de-registros.md) y [0011](../adr/0011-modelo-de-lenguaje-para-la-extraccion.md) |
| El texto del comerciante, escrito o transcrito, llega al modelo de lenguaje solo después de un aviso que nombra al proveedor y su país. El documento de identidad no pasa por el modelo: se pide en un campo propio y lo valida el servidor con reglas | Ese texto trae nombre, negocio, dirección y afectaciones, y viaja a un proveedor externo | 1 y 5 | ADR [0005](../adr/0005-transcripcion-de-audio.md) y [0011](../adr/0011-modelo-de-lenguaje-para-la-extraccion.md) |
| Si falta la llave de una capacidad de IA, esa capacidad se apaga y la aplicación sigue funcionando | La operación y la demostración no dependen de un proveedor | 1 | ADR [0003](../adr/0003-configuracion-y-secretos.md) |
| El documento de identidad se guarda solo como seudónimo HMAC-SHA256 con llave versionada y separada | Hay pocas cédulas posibles: un hash simple se revierte en segundos | 5 | ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md) |
| El cruce entre entidades responde solo "posible duplicado" o "posible complemento", y solo sobre registros del padrón de la propia entidad. En los motivos del puntaje, la evidencia de otra entidad aparece como una sola línea, sin nombrar la entidad ni lo que entregó | Detecta duplicidades sin convertir el cruce ni los motivos del puntaje en un buscador de personas | 5 | ADR [0006](../adr/0006-conciliacion-de-registros.md) y [0007](../adr/0007-calculo-del-puntaje-de-recepcion-previa.md) |
| Los agregados públicos se calculan en la base, con un mínimo por zona y supresión secundaria | Ningún dato individual sale del servidor, aunque falle el navegador o la capa pública | 4 | ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md) y [0008](../adr/0008-umbral-de-anonimizacion-en-agregados-publicos.md) |
| Todo mensaje entrante de un canal externo lleva una clave de idempotencia, y reintentar una importación o una confirmación no duplica registros | Los proveedores reenvían mensajes y una conexión lenta repite peticiones | 3 y 6 | ADR [0004](../adr/0004-canal-conversacional.md) |
| Nada se borra: los registros se anulan con fecha, autor y motivo | Los datos son evidencia y su trazabilidad no se recupera después de un borrado | 6 | ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md) |
| El registro del comerciante funciona sin JavaScript | Un celular de gama baja con conexión lenta debe poder completarlo | Criterio de acceso | ADR [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md) |
