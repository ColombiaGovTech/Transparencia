# Actores y permisos

TRAZA es una sola plataforma con cuatro áreas de trabajo, no cuatro aplicaciones. Los permisos son parte del alcance desde el primer issue, no un detalle posterior.

| Actor | Entra por | Puede | No puede ver |
|---|---|---|---|
| Comerciante (beneficiario) | Web ligera o chat | Registrarse, consultar su QR y sus apoyos, confirmar recepciones | Datos de otros beneficiarios ni de la operación |
| Entidad (alcaldía, fundación, empresa, veedor) | Portal de gestión | Importar datos, revisar coincidencias, ver el puntaje de recepción previa y sus motivos, crear jornadas, asignar entregadores, ver su mapa operativo | Registros de otras entidades para los que no tiene autorización |
| Entregador | Web móvil | Ver sus entregas asignadas, marcar avance, escanear QR, registrar la entrega | Jornadas o beneficiarios que no le fueron asignados, ni puntajes |
| Ciudadanía | Observatorio público | Consultar mapas y cifras agregadas | Cualquier dato personal, puntajes individuales, ubicación exacta de comerciantes o de entregadores |

## Dónde se atiende cada área

Decisión del equipo (ADR [0012](../adr/0012-interfaz-unica-en-cloudflare-pages.md), que reemplaza en esto al [0001](../adr/0001-topologia-y-lenguaje-de-la-api.md)): toda la interfaz va en una sola aplicación en Cloudflare Pages, que llama a la API con CORS y credenciales. El observatorio es un área pública, sin sesión, que solo recibe agregados; las demás áreas exigen sesión en la API.

| Actor | Dónde entra |
|---|---|
| Comerciante | Formulario de registro sin JavaScript, servido por la API, y chat web propio (ADR [0004](../adr/0004-canal-conversacional.md)) |
| Entidad | Área de la entidad, con su mapa operativo |
| Entregador | Área del entregador, en versión web móvil |
| Ciudadanía | Observatorio público en Cloudflare Pages |

## Matriz de acceso por dato

Esta matriz es una inferencia del equipo a partir de la tabla anterior y de las reglas de los flujos; la propuesta no la incluye. El issue de identidad y permisos la confirma o la corrige antes de implementarla.

| Dato | Comerciante | Entidad | Entregador | Ciudadanía |
|---|---|---|---|---|
| Datos personales del beneficiario | Solo los suyos | Los de su padrón y los registros ciudadanos que tomó. Los del padrón de otra entidad, solo mientras esa entidad le tenga concedida su lectura | Lo necesario para la entrega asignada (negocio, apoyo) | No |
| Registro que el comerciante hizo por su cuenta (registro ciudadano) | Los suyos | Ninguno por defecto. Si ya conoce a la persona, solo la señal "posible duplicado" o "posible complemento", sin teléfono, documento ni negocio. Completo únicamente mientras tenga una toma vigente | No | No |
| QR | El suyo | No | Lo escanea; no lo almacena | No |
| Puntaje de recepción previa | No | Sí. Los motivos de su propia entidad, con detalle; los de otra entidad, como una sola línea "evidencia de otra entidad" (ADR [0007](../adr/0007-calculo-del-puntaje-de-recepcion-previa.md)) | No | No |
| Coincidencias entre registros | No | Las de sus registros; con registros de otra entidad o del registro ciudadano, solo "posible duplicado" o "posible complemento" (ADR [0006](../adr/0006-conciliacion-de-registros.md)) | No | No |
| Jornadas y entregas | Las suyas | Las de su entidad | Las asignadas a él | Solo agregados por zona |
| Ubicación del entregador | No | Durante la jornada, en su mapa operativo | La propia | No |
| Cifras por zona | Sí | Sí | Sí | Sí, con umbral de anonimización (ADR [0008](../adr/0008-umbral-de-anonimizacion-en-agregados-publicos.md)) |

Cada fila de esta matriz se convierte en una política de acceso en la base de datos (ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md)) y en una prueba automática que intenta romperla.

## Toma de un registro ciudadano

Lo que un comerciante registra por su cuenta, por la web o por el chat, queda en una organización propia, el registro ciudadano, y no en el padrón de ninguna entidad. Ninguna entidad lo ve por defecto. Una entidad que ya conoce a esa persona recibe del módulo de conciliación una señal, sin datos personales, de que existe un registro que podría ser el mismo. Si quiere verlo completo, una persona de la entidad con rol entidad o admin lo toma e indica por qué.

- La toma queda registrada con quién la hizo, cuándo y por qué, y se audita. Desde ese momento solo esa entidad ve el beneficiario y su negocio, sin poder modificarlos.
- Anular la toma devuelve el registro a la reserva: la entidad deja de verlo y la fila de la toma queda con `anulado_en`, `anulado_por` y `anulado_motivo`. Nada se borra.
- La cuenta del comerciante pasa a la entidad: su membresía en el registro ciudadano se anula con el motivo "tomado por" y el nombre de la entidad, y se crea una vigente en la entidad, que así puede emitirle el enlace de acceso. Si otra entidad toma el mismo registro después, solo gana la vista.
- La política vive en la base, con una prueba que intenta romperla: una entidad que no tomó el registro no puede leer sus datos personales, y nadie toma un registro a nombre de otra persona ni de otra entidad.

Las funciones, las tablas y las pruebas están en [contratos.md](../desarrollo/contratos.md).

## Concesión de lectura entre entidades

Una entidad puede concederle a otra la lectura de los datos personales de su propio padrón. Decisión de producto del 12 de diciembre de 2026, comentada en el issue #12.

- La concede el administrador de la entidad dueña del padrón. Ningún otro rol la da ni la anula; el administrador de la entidad receptora la ve, sin poder cambiarla.
- Cubre los datos personales de ese padrón, hoy los beneficiarios. No incluye sus negocios, los registros de ayuda que importó, los puntajes, las coincidencias, las jornadas ni las entregas, que siguen siendo de cada entidad. La receptora nunca escribe en el padrón ajeno.
- Leen con ella los usuarios de la receptora con rol entidad, admin o consulta. El entregador y el comerciante de la receptora no.
- Vence siempre: 30 días si no se indica otro plazo, con un tope de un año. El plazo por defecto se configura en `seguridad.acceso.vigencia_concesion_dias`.
- Se anula con fecha, autor y motivo, y la receptora deja de leer en la siguiente petición. Vencida o anulada, la receptora obtiene cero filas, y lo mismo pasa si se anula cualquiera de las dos organizaciones. Nada se borra.
- Hay una sola concesión sin anular por pareja de entidades. No se encadena: la receptora solo concede lo de su propio padrón, no lo que recibió.
- Cada consulta del padrón concedido deja una entrada de bitácora con quién consultó, qué beneficiarios (por identificador interno) y cuándo, sin copiar el dato. La bitácora la ve el administrador de la organización de quien consultó.
- Las funciones con las que el resto de módulos recorre el padrón (`listar_beneficiarios`, `obtener_beneficiario`) siguen entregando solo el padrón propio. La concesión no mete a las personas de otra entidad en las coincidencias, el puntaje ni las jornadas de la receptora.
- Un administrador escoge la receptora de una lista que trae solo el identificador, el nombre y el tipo de las demás organizaciones vigentes.

La política vive en la base, con una prueba que intenta romperla: una entidad sin concesión no lee el padrón de otra, una concesión vencida o anulada no abre nada, y la tabla de concesiones no se puede fechar ni anular a nombre de otra persona ni siquiera con SQL escrito a mano. Las funciones, las tablas y las rutas están en [contratos.md](../desarrollo/contratos.md).
