# Glosario

| Término | Definición |
|---|---|
| Beneficiario | Persona registrada que puede recibir apoyos. Puede tener varios negocios |
| Negocio | Establecimiento o puesto afectado por el sismo |
| Organización o entidad | Alcaldía, gobernación, ministerio, fundación, empresa o veedor que usa el portal de gestión |
| Programa | Línea de apoyo de una organización (por ejemplo, kits de recuperación) |
| Tipo de apoyo | Categoría de lo que se entrega (alimentos, herramientas, kit de recuperación, dinero). El puntaje se calcula por tipo |
| Entregador | Persona con cuenta propia que distribuye apoyos en una jornada |
| Jornada | Campaña de entregas en una zona, con tipo de apoyo, beneficiarios y entregadores |
| Entrega | Cada entrega individual dentro de una jornada, con su estado |
| Canal conversacional | Medio por el que el comerciante conversa con TRAZA: el chat web propio y, cuando el número esté aprobado, WhatsApp. Todos usan el mismo motor de registro |
| Clave de idempotencia | Identificador de un mensaje o de una petición que permite reconocer un reintento y no procesarlo dos veces |
| Importación | Archivo cargado por una entidad, con quién lo cargó y cuándo |
| Registro de origen | Fila original extraída de un archivo, sin modificar |
| Registro de ayuda | Apoyo histórico o nuevo, con fuente y nivel de certeza. Un registro histórico no es una entrega verificada |
| Coincidencia | Posible relación entre dos registros que podrían ser el mismo beneficiario o negocio, con su resolución |
| Banda de coincidencia | Clasificación del puntaje de coincidencia entre dos registros: muy alta, media o baja. Los umbrales entre bandas son configurables y visibles |
| Puntaje de recepción previa | Probabilidad de 0 a 100 % de que un beneficiario ya haya recibido un tipo de apoyo en un periodo. Ordena, no decide |
| Evidencia de otra entidad | Línea única, en los motivos del puntaje, que reúne las evidencias que vienen de otra entidad. No nombra a la entidad ni dice qué entregó |
| Certeza | Valor de 0 a 1 que mide cuánto se confía en una evidencia del puntaje: según la fuente, en un archivo histórico, o según la probabilidad, en una coincidencia |
| Periodo | Ventana de tiempo, configurable por programa, dentro de la cual una ayuda recibida cuenta para el puntaje. El puntaje de una jornada usa el periodo del programa de esa jornada |
| QR opaco | Código con un identificador aleatorio y revocable, sin datos personales |
| Entrega reportada | El entregador dice que entregó. Es información operativa, no verificada |
| Entrega confirmada | El beneficiario confirmó con su QR estando presente. Es lo único que el observatorio cuenta como verificado |
| Entrega observada | El beneficiario niega la entrega o reporta un problema. Requiere revisión humana |
| Entrega fallida | Vista de la capa operativa del observatorio que reúne las entregas observadas o canceladas. No es un estado de la entrega |
| Observatorio | Sitio público con mapa y cifras agregadas por zona. No tiene sesión ni recibe datos personales |
| Zona | Unidad geográfica de agregación pública, una celda hexagonal precalculada |
| Umbral de anonimización | Mínimo de 5 personas distintas por zona para publicar una cifra sin permitir identificar a nadie. Se mide en personas aunque la cifra cuente negocios o entregas |
| Supresión secundaria | Ocultar, además de las cifras por debajo del umbral, las que permitirían deducir una cifra oculta por diferencia |
| Seudónimo | Valor derivado de un dato personal con una llave secreta (HMAC), que permite cruzar sin guardar el dato en claro |
