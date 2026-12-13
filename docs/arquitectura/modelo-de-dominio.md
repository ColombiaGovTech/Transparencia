# Modelo de dominio

Entidades del dominio, no un esquema de base de datos. Personas, negocios, ayudas y entregas van por separado. El esquema físico lo definen las migraciones SQL de cada módulo (ADR [0002](../adr/0002-postgresql-con-permisos-en-la-base.md)).

```mermaid
erDiagram
  BENEFICIARIO ||--o{ NEGOCIO : tiene
  BENEFICIARIO ||--o{ IDENTIFICADOR_QR : "tiene, uno vigente"
  BENEFICIARIO ||--o{ ACEPTACION_AVISO : acepta
  AVISO_TRATAMIENTO ||--o{ ACEPTACION_AVISO : "versión aceptada"
  BENEFICIARIO ||--o{ PUNTAJE : "por tipo de apoyo y periodo"
  PUNTAJE ||--o{ MOTIVO_PUNTAJE : explica
  NEGOCIO }o--|| ZONA : "se ubica en"
  ORGANIZACION ||--o{ USUARIO_ORGANIZACION : tiene
  ORGANIZACION ||--o{ CONCESION : "concede la lectura de su padrón"
  ORGANIZACION ||--o{ CONCESION : "recibe la lectura de otro padrón"
  ORGANIZACION ||--o{ PROGRAMA : ofrece
  ORGANIZACION ||--o{ IMPORTACION : carga
  IMPORTACION ||--o{ REGISTRO_ORIGEN : contiene
  REGISTRO_ORIGEN ||--o{ COINCIDENCIA : genera
  REGISTRO_ORIGEN ||--o{ REGISTRO_AYUDA : produce
  BENEFICIARIO ||--o{ REGISTRO_AYUDA : recibe
  PROGRAMA ||--o{ JORNADA : organiza
  JORNADA }o--|| ZONA : "se realiza en"
  JORNADA ||--o{ ENTREGA : incluye
  ENTREGADOR ||--o{ ENTREGA : realiza
  BENEFICIARIO ||--o{ ENTREGA : recibe
  ENTREGA ||--o{ EVENTO_ENTREGA : historial
  ENTREGADOR ||--o{ POSICION : "durante una jornada"
  ZONA ||--o{ CORTE_PUBLICO : "cifras por zona"
```

| Grupo | Entidad | Qué es | Módulo dueño |
|---|---|---|---|
| Quién recibe | Beneficiario | Persona registrada. Su documento se guarda como seudónimo y sus datos de contacto, cifrados | Identidad y acceso |
| | Aviso de tratamiento de datos | Cada versión del texto que se le muestra a la persona, con su fecha de vigencia y el hash de su contenido. Una versión publicada no cambia | Identidad y acceso |
| | Aceptación del aviso | Cuándo y qué versión del aviso aceptó cada beneficiario. El registro la exige antes de guardar | Identidad y acceso |
| | Negocio | Establecimiento afectado; un beneficiario puede tener varios. Pertenece a una zona | Registro y canales |
| | Identificador QR | Código opaco y revocable de cada beneficiario; solo uno vigente | Identidad y acceso |
| | Puntaje de recepción previa | Probabilidad por tipo de apoyo y periodo. Cada recálculo agrega una fila con el valor, la fecha y la versión de los parámetros; nada se sobrescribe | Puntaje |
| | Motivo del puntaje | Evidencia que cuenta o que no cuenta, con su peso, su certeza, su fuente y, si no cuenta, la razón. La entidad ve el detalle de las suyas; las de otras entidades solo como una línea agregada | Puntaje |
| Quién ayuda | Organización | Alcaldía, fundación, empresa o veedor | Identidad y acceso |
| | Usuario de organización | Persona con un rol dentro de una entidad | Identidad y acceso |
| | Concesión | Permiso de una entidad (dueña del padrón) para que otra lea los datos personales de ese padrón. Vence siempre, se anula con fecha, autor y motivo, y no incluye puntajes, coincidencias ni jornadas | Identidad y acceso |
| | Programa | Línea de apoyo de una organización; define el periodo del puntaje | Jornadas y entregas |
| | Entregador | Persona con cuenta propia que distribuye | Identidad y acceso |
| De dónde viene el dato | Importación | Archivo cargado, quién lo cargó y cuándo, y su avance por partes para poder retomarla | Ingesta |
| | Registro de origen | Fila original extraída, sin modificar | Ingesta |
| | Coincidencia | Posible relación entre registros, su puntaje de coincidencia, su banda (muy alta, media o baja) y su resolución | Conciliación |
| | Registro de ayuda | Apoyo histórico o nuevo, con fuente y nivel de certeza | Ingesta |
| Qué pasó en terreno | Jornada | Campaña de entregas en una zona | Jornadas y entregas |
| | Entrega | Cada entrega individual y su estado vigente | Jornadas y entregas |
| | Evento de entrega | Historial de cambios de estado; solo se agregan | Jornadas y entregas |
| | Posición | Ubicaciones del entregador durante una jornada | Jornadas y entregas |
| Territorio y publicación | Zona | Celda hexagonal de la malla que cubre el área de la ciudad, con identificador estable; unidad de agregación pública | Observatorio |
| | Corte público | Cifras por zona publicadas en una fecha, con el umbral aplicado | Observatorio |
| Transversal | Auditoría | Quién hizo qué y cuándo; solo se agrega | Auditoría |

Las relaciones del diagrama y el módulo dueño de cada entidad los fija este documento sobre las entidades que define el producto. Cada tabla la escribe únicamente su módulo dueño.

## Reglas del modelo

- Un registro de ayuda que viene de un archivo histórico no es una entrega verificada por TRAZA. Conserva su fuente, fecha y nivel de certeza, y entra al puntaje según esa certeza.
- Campos mínimos de un registro de ayuda: beneficiario, documento, negocio, teléfono, ciudad, dirección, tipo y descripción del apoyo, monto, fecha y estado de entrega, archivo de origen. Solo la ciudad, el tipo de apoyo y el origen son obligatorios.
- El documento de identidad no se guarda en claro: se guarda su seudónimo HMAC-SHA256, calculado con el tipo y el número del documento y una llave versionada, y la versión de la llave queda en cada fila. Los datos de contacto se guardan cifrados por campo. Ver [seguridad-y-privacidad.md](./seguridad-y-privacidad.md).
- Nada se borra. Los registros se anulan con fecha, autor y motivo, y dejan de contar sin desaparecer. Un trigger bloquea DELETE y TRUNCATE, y la aplicación no tiene permiso DELETE.
- Una concesión no se edita: sus términos (a quién, hasta cuándo, qué alcance, quién la dio) quedan como se concedieron y solo cambia su anulación. Hay una sola sin anular por pareja de entidades.
- Los eventos de entrega y la auditoría solo se insertan. Un cambio de estado agrega un evento y nunca sobrescribe el anterior.
- La zona de un negocio la asigna PostGIS al registrarlo o importarlo. La geometría de las zonas no lleva cifras.

## Coincidencias

La conciliación compara con reglas exactas el seudónimo del documento y el teléfono normalizado, y con comparación difusa el nombre del negocio, el representante y la dirección, ya normalizados. La distancia entre las ubicaciones de los negocios y los identificadores de la fuente suman como señales de apoyo, sin bastar por sí solas. El resultado es un puntaje de coincidencia de 0 a 1 con tres bandas, cuyos umbrales son configurables y visibles para la entidad (ADR [0006](../adr/0006-conciliacion-de-registros.md)). Mientras no se calibre, mide similitud y no es todavía una probabilidad.

| Banda | Acción | Efecto en el puntaje |
|---|---|---|
| Muy alta | Proponer vinculación | Genera una evidencia que cuenta según su puntaje de coincidencia mientras se confirma |
| Media | Enviar a revisión humana | Genera una evidencia que cuenta según su puntaje de coincidencia hasta que una persona la resuelva |
| Baja | Mantener los registros separados | No genera evidencia |

Toda vinculación la confirma una persona. Una coincidencia confirmada cuenta completa; una rechazada deja de contar. El cruce entre entidades devuelve solo la clase: "posible duplicado" (el mismo beneficiario con el mismo tipo de apoyo en otra entidad) o "posible complemento" (con otro tipo de apoyo). Nunca devuelve la entidad, el apoyo ni el puntaje, y solo opera sobre registros del padrón de la propia entidad.

## Puntaje de recepción previa

El puntaje es la probabilidad de que un beneficiario ya haya recibido un tipo de apoyo en un periodo. Combina evidencias que se tratan como causas independientes, con el modelo noisy-OR (ADR [0007](../adr/0007-calculo-del-puntaje-de-recepcion-previa.md)):

```
f = peso × certeza
P = 1 − (1 − f1) × (1 − f2) × … × (1 − fn)
```

Sin evidencias, P vale 0. Cada evidencia aporta un factor f entre 0 y 1, y una evidencia nueva nunca baja P.

| Evidencia | Peso inicial | Certeza |
|---|---|---|
| Entrega confirmada con QR en TRAZA | 0,95 | 1 |
| Entrega reportada sin confirmar | 0,6 | 1 |
| Ayuda histórica con vínculo exacto o confirmado | Certeza de la fuente | 1 |
| Coincidencia sin resolver por una persona (banda muy alta o media) | Certeza de la fuente | Puntaje de coincidencia, de 0 a 1 |
| Entrega programada, asignada u observada | 0 | No aplica |

- Los pesos son valores iniciales, configurables, y se calibran con la operación.
- La certeza de la fuente va de 0 a 1, se registra con la importación y tiene un máximo configurable, inicialmente 0,90, para que una entrega confirmada pese siempre más que una histórica.
- Cada programa fija su periodo con fecha de inicio y de fin. El puntaje se calcula con el periodo del programa de la jornada que lo consulta, y una evidencia cuenta si su fecha cae dentro de ese periodo, sea cual sea el programa o la entidad de origen. Una evidencia fuera del periodo o sin fecha no entra al cálculo y se muestra como tal.
- Una entrega o una ayuda cuenta una sola vez, con su estado más avanzado: la confirmada reemplaza a la reportada. Si dos registros describen la misma ayuda (mismo beneficiario, tipo de apoyo, entidad y fecha), cuenta el de mayor factor.
- El puntaje se recalcula por eventos (beneficiario registrado, importación guardada, coincidencia resuelta y cambio de estado de una entrega), siempre desde todas las evidencias vigentes y no de forma incremental, de modo que repetir un evento no cambia el resultado.
- Cada recálculo guarda P, las evidencias que cuentan y las que no (con la razón), la fecha y la versión de los parámetros.
- Nunca excluye a nadie: ordena la lista de la jornada, de menor a mayor probabilidad, y la entidad decide. Un puntaje bajo indica ausencia de evidencia en los datos disponibles, no prueba de que no haya recibido.
- Solo lo ven las entidades autorizadas, con sus motivos. Cada entidad ve el detalle (tipo, archivo de origen, fecha, certeza y factor) únicamente de sus propias evidencias. Las evidencias de otras entidades que cuentan aparecen como una sola línea, "evidencia de otra entidad", sin nombrarla ni decir qué entregó; las de otras entidades que no cuentan no se muestran. El puntaje total incluye ambas.
