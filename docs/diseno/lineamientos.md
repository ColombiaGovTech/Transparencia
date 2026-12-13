# TRAZA coordina entregas y muestra qué se confirmó

Versión 1.0 · 12 de diciembre de 2026 · Decisión de formato del dueño del producto.

## Propósito y alcance

Los tres equipos construyen con una misma jerarquía, vocabulario y contrato de tokens. El comerciante debe poder registrarse, corregir lo declarado y consultar sus apoyos desde un celular de gama baja; la entidad prepara y revisa entregas; el entregador registra lo ocurrido con la persona presente. La ciudadanía consulta cobertura verificada por zona, sin datos personales.

Este criterio cubre el observatorio público, las interfaces privadas de comerciante, entidad y entregador, y el registro HTML sin JavaScript. La [referencia estática](referencia.html) muestra componentes con datos ficticios; no registra personas, no escanea códigos y no confirma entregas. Los [tokens compartidos](tokens.css) son el contrato visual, sin dependencias. Los permisos y las transiciones los deciden los flujos, los ADR y sus issues, nunca el aspecto de un control.

| Equipo consumidor | Responsabilidad visual | Contratos del producto |
|---|---|---|
| Registro y comerciante | Pregunta, resumen corregible, perfil, QR y Mis apoyos | [Registro #13](https://github.com/ColombiaGovTech/Transparencia/issues/13), [QR #24](https://github.com/ColombiaGovTech/Transparencia/issues/24), [escaneo #19](https://github.com/ColombiaGovTech/Transparencia/issues/19) |
| Entidad y entregador | Portal, importación, conciliación, jornada, escaneo y mapa operativo | [Portal #14](https://github.com/ColombiaGovTech/Transparencia/issues/14), [jornada #18](https://github.com/ColombiaGovTech/Transparencia/issues/18), [escaneo #19](https://github.com/ColombiaGovTech/Transparencia/issues/19), [mapa #21](https://github.com/ColombiaGovTech/Transparencia/issues/21) |
| Observatorio | Agregados, mapas, gráficos, tablas y descarga pública | [Observatorio #20](https://github.com/ColombiaGovTech/Transparencia/issues/20) |

Los issues se consultaron en GitHub el 2026-12-12; no hay copias de sus especificaciones dentro de docs. Los números entre corchetes de sus títulos son identificadores de planificación y difieren del número de GitHub. Si un criterio cambia, se revisa allí y se comprueba su efecto en estas reglas.

## Referentes y decisiones de uso

Consulta en línea del 2026-12-12. Una referencia de comportamiento no autoriza copiar identidad, textos o datos.

| Referente y URL | Verificación | Aplicación en TRAZA |
|---|---|---|
| [GOV.UK Design System](https://design-system.service.gov.uk/), [páginas de preguntas](https://design-system.service.gov.uk/patterns/question-pages/) y [resumen de errores](https://design-system.service.gov.uk/components/error-summary/) | Páginas leídas | Una tarea o pregunta por pantalla, etiquetas persistentes, error local y resumen enlazado al campo |
| [Mejora progresiva](https://www.gov.uk/service-manual/technology/using-progressive-enhancement) y [accesibilidad del sistema](https://design-system.service.gov.uk/accessibility-statement/) | Texto leído; declara WCAG 2.2 AA | HTML funcional antes de añadir mejoras y prueba con JavaScript desactivado. Se toma el comportamiento; TRAZA conserva su identidad |
| [ForeignAssistance.gov](https://foreignassistance.gov/), [descargas](https://foreignassistance.gov/data) y [descripción del sitio](https://foreignassistance.gov/donor/about) | Portada sin texto accesible al lector automático. Extractos indexados verifican mapas, consultas, descargas y diccionario; disposición visual sin verificar | Vincular territorio, consulta tabular, definiciones y datos descargables. El orden exacto mapa y tabla es una decisión de TRAZA |
| [POGO COVID Relief Spending Tracker](https://covidtracker.pogo.org/), [metodología](https://covidtracker.pogo.org/data-methodology) y [preguntas](https://covidtracker.pogo.org/faq) | Apertura devuelve una exigencia de JavaScript. Extractos indexados verifican metodología y orientación a fuentes para descarga masiva; disposición visual sin verificar | Explicar cobertura, límites y procedencia. Descargar agregados propios de TRAZA es decisión del producto; no se atribuye a POGO una descarga integral directa |
| [Greeney Environmental Conservation Website](https://dribbble.com/shots/26538149) | Sin verificar en línea; la apertura falló. La descripción visual proviene del dueño del producto | Fondo gris claro, blancos amplios, titular ligero, etiquetas con píldora pequeña, botones con chip de flecha, listas con reglas y pie oscuro |
| [Ancízar Sans en Google Fonts](https://fonts.google.com/specimen/Ancizar+Sans) y [archivos oficiales](https://github.com/google/fonts/tree/main/ofl/ancizarsans) | Catálogo y archivos consultados | Una familia colombiana para pantalla; regular y seminegrita, con cursiva opcional de portada. Archivos latinos locales y licencia OFL en fuentes/ |
| [WCAG 2.2](https://www.w3.org/TR/WCAG22/) | Recomendación W3C leída | Objetivo AA, contraste calculado y revisión de teclado, ampliación, errores y avisos |

## Identidad de TRAZA

El logotipo es la palabra TRAZA en Ancízar Sans seminegrita, mayúsculas, espaciado de 0,06 em y sin símbolo. Su tamaño mínimo es 1,5 rem y el aire alrededor equivale a una altura de letra. Se presenta en tinta sobre blanco o gris claro; en el pie, en blanco sobre tinta. El nombre conserva una alternativa textual cuando enlace al inicio.

El color de marca es el Azul trazado #0A5F8C, de la familia del acento cielo (decisión del 2026-12-13, que reemplaza al verde #285653). Se reserva a enlaces y acciones principales sobre superficies claras. Los datos habituales usan grises; la alarma tiene un rojo propio, independiente de la marca. El carácter tecnológico sale de identificadores legibles, dígitos tabulares, separación precisa y procedencia visible. No se usa barra ni paleta de GOV.CO.

El observatorio puede abrir con una composición asimétrica de texto e imagen de datos. La interfaz privada abre con la tarea, paneles planos y listas o tablas. Se excluyen vidrio esmerilado, fotografías de banco o generadas, degradados, brillos, violeta, índigo, destellos, semáforos y logos de hexágono u orbe. Una fila seleccionada tiene fondo hundido y seminegrita; ninguna caja ni fila recibe una barra lateral de color.

## Color y contraste medido

| Token de color | Hex | Uso permitido |
|---|---|---|
| fondo | #F2F2F2 | Lienzo claro |
| panel e inverso | #FFFFFF | Superficie y texto invertido |
| hundido | #E8E8E8 | Fila seleccionada y controles inactivos |
| tinta | #171919 | Texto, chip negro y fondo del pie |
| secundario | #555959 | Ayudas, fechas y procedencia |
| regla | #D2D4D4 | Separadores decorativos, nunca único límite de un campo |
| control | #747878 | Borde de campo y límite de botón secundario |
| marca | #0A5F8C | Enlace y botón principal |
| marca-hover | #08557C | Acción principal bajo cursor |
| marca-activa | #064263 | Acción principal presionada |
| alarma | #A52A36 | Error, entrega observada o actualización fallida |
| alarma-fondo | #FFF3F4 | Superficie de error |
| cielo | #8FCDEF | Acento de superficie: punto de la marca, regla superior de tiras de cifras y de detalle, relleno de mapa. Nunca texto |
| cielo-fondo | #EAF6FD | Fila o elemento seleccionado y fondo de Confirmada por beneficiario |
| cielo-medio | #3D9BD1 | Marca gráfica: barras, puntos confirmados y clase alta del mapa |
| cielo-tinta | #0B6A9A | Texto de acento (antetítulo, enlace de la tira de cifras, Confirmada) y bordes de marcas gráficas |
| pie-secundario | #C5C9C9 | Texto auxiliar del pie |
| pie-marca | #858989 | Palabra TRAZA de fondo en el pie |

Cada par de texto y fondo permitido figura en la tabla siguiente. Los tokens de la tabla anterior llevan el prefijo CSS `--tr-`. Se exige 4,5 a 1 para todo texto, incluso el auxiliar, y 3 a 1 para límites de controles y marcas de foco. Una regla decorativa puede tener menor contraste porque no transmite significado. No se reduce la opacidad de texto o de datos conservados durante una carga.

| Uso | Primer plano | Fondo | Razón | Umbral | Resultado |
|---|---|---|---|---|---|
| Texto | tinta #171919 | panel #FFFFFF | 17,65 a 1 | 4,5 a 1 | Cumple |
| Texto | secundario #555959 | panel #FFFFFF | 7,10 a 1 | 4,5 a 1 | Cumple |
| Texto | marca #0A5F8C | panel #FFFFFF | 6,93 a 1 | 4,5 a 1 | Cumple |
| Texto | alarma #A52A36 | panel #FFFFFF | 7,04 a 1 | 4,5 a 1 | Cumple |
| Texto | tinta #171919 | fondo #F2F2F2 | 15,77 a 1 | 4,5 a 1 | Cumple |
| Texto | secundario #555959 | fondo #F2F2F2 | 6,34 a 1 | 4,5 a 1 | Cumple |
| Texto | marca #0A5F8C | fondo #F2F2F2 | 6,19 a 1 | 4,5 a 1 | Cumple |
| Texto | alarma #A52A36 | fondo #F2F2F2 | 6,29 a 1 | 4,5 a 1 | Cumple |
| Texto | tinta #171919 | hundido #E8E8E8 | 14,41 a 1 | 4,5 a 1 | Cumple |
| Texto | secundario #555959 | hundido #E8E8E8 | 5,79 a 1 | 4,5 a 1 | Cumple |
| Texto | marca #0A5F8C | hundido #E8E8E8 | 5,66 a 1 | 4,5 a 1 | Cumple |
| Texto | alarma #A52A36 | hundido #E8E8E8 | 5,74 a 1 | 4,5 a 1 | Cumple |
| Texto | tinta #171919 | alarma-fondo #FFF3F4 | 16,29 a 1 | 4,5 a 1 | Cumple |
| Texto | secundario #555959 | alarma-fondo #FFF3F4 | 6,55 a 1 | 4,5 a 1 | Cumple |
| Texto | marca #0A5F8C | alarma-fondo #FFF3F4 | 6,40 a 1 | 4,5 a 1 | Cumple |
| Texto | alarma #A52A36 | alarma-fondo #FFF3F4 | 6,49 a 1 | 4,5 a 1 | Cumple |
| Texto invertido | inverso #FFFFFF | tinta #171919 | 17,65 a 1 | 4,5 a 1 | Cumple |
| Texto invertido | inverso #FFFFFF | marca #0A5F8C | 6,93 a 1 | 4,5 a 1 | Cumple |
| Texto invertido | inverso #FFFFFF | marca-hover #08557C | 8,07 a 1 | 4,5 a 1 | Cumple |
| Texto invertido | inverso #FFFFFF | marca-activa #064263 | 10,68 a 1 | 4,5 a 1 | Cumple |
| Texto invertido | inverso #FFFFFF | secundario #555959 | 7,10 a 1 | 4,5 a 1 | Cumple |
| Texto del pie | pie-secundario #C5C9C9 | tinta #171919 | 10,57 a 1 | 4,5 a 1 | Cumple |
| Texto del pie | pie-marca #858989 | tinta #171919 | 4,99 a 1 | 4,5 a 1 | Cumple |
| Límite de control | control #747878 | panel #FFFFFF | 4,47 a 1 | 3 a 1 | Cumple |
| Foco oscuro | tinta #171919 | panel #FFFFFF | 17,65 a 1 | 3 a 1 | Cumple |
| Límite de control | control #747878 | fondo #F2F2F2 | 3,99 a 1 | 3 a 1 | Cumple |
| Foco oscuro | tinta #171919 | fondo #F2F2F2 | 15,77 a 1 | 3 a 1 | Cumple |
| Límite de control | control #747878 | hundido #E8E8E8 | 3,65 a 1 | 3 a 1 | Cumple |
| Foco oscuro | tinta #171919 | hundido #E8E8E8 | 14,41 a 1 | 3 a 1 | Cumple |
| Foco del pie | inverso #FFFFFF | tinta #171919 | 17,65 a 1 | 3 a 1 | Cumple |
| Texto de acento | cielo-tinta #0B6A9A | panel #FFFFFF | 5,93 a 1 | 4,5 a 1 | Cumple |
| Texto de acento | cielo-tinta #0B6A9A | fondo #F2F2F2 | 5,30 a 1 | 4,5 a 1 | Cumple |
| Texto de acento | cielo-tinta #0B6A9A | cielo-fondo #EAF6FD | 5,39 a 1 | 4,5 a 1 | Cumple |
| Texto sobre selección | tinta #171919 | cielo-fondo #EAF6FD | 16,06 a 1 | 4,5 a 1 | Cumple |
| Texto sobre selección | secundario #555959 | cielo-fondo #EAF6FD | 6,45 a 1 | 4,5 a 1 | Cumple |
| Texto sobre relleno cielo | tinta #171919 | cielo #8FCDEF | 10,21 a 1 | 4,5 a 1 | Cumple |
| Marca gráfica | cielo-medio #3D9BD1 | panel #FFFFFF | 3,08 a 1 | 3 a 1 | Cumple |
| Borde de marca gráfica | cielo-tinta #0B6A9A | panel #FFFFFF | 5,93 a 1 | 3 a 1 | Cumple |

Cálculo del 2026-12-12 con sRGB linealizado y fórmula WCAG, ejecutable con `python3 docs/diseno/verificar_contraste.py`. Se comparan valores sin redondear; la tabla muestra dos decimales. Blanco invertido se usa solo sobre tinta, marca y sus estados. El rojo se limita a fondos claros autorizados. El foco claro se usa sobre el pie oscuro; el foco oscuro sobre superficies claras. Ningún otro cruce queda autorizado por esta tabla.

## Tipografía y jerarquía

Raíz de 16 px, sin fijar el tamaño del navegador. Familia CSS `Ancizar Sans`, presentación editorial Ancízar Sans; reserva `sans-serif` si falla la fuente. Regular 400 y seminegrita 600, sin pesos simulados. Cursiva real 400 solo en palabras de un titular público y sin cambio de color. Los códigos, fechas y montos conservan esta misma familia, con `font-variant-numeric: tabular-nums lining-nums`. La prueba del archivo latino servido encontró que el cero ocupa un ancho ligeramente distinto aun con esa función activa. Para alineación estricta, los valores, códigos y fechas se componen en servidor o compilación con cada dígito en un elemento en línea de ancho 0,56 em, clase `tr-digito`, sin espacios añadidos ni cambios al texto accesible. La referencia incluye esa compensación y la prueba mide los diez anchos. No se modifica la fuente ni se añade otra familia.

| Nivel | Tamaño en rem | Peso | Interlineado y uso |
|---|---|---|---|
| Procedencia | 0,875 | 400 | 1,5; nunca menor de 14 px con raíz de referencia |
| Tabla, etiqueta y ayuda | 1 | 400 o 600 | 1,5; encabezado 600 |
| Cuerpo y campo | 1,125 | 400 | 1,5 |
| Título de bloque | 1,5 | 600 | 1,2 |
| Título de tarea | 2 | 600 | 1,2; móvil y privado |
| Título de sección pública | 3 | 400 | 1,08; reducir a 2 en móvil |
| Portada pública | 2,5 a 5 | 400 | 1,08; tamaño fluido, sin comprimir el espaciado |

La etiqueta de sección puede usar mayúsculas y una píldora negra breve cuando orienta. Evitar repetir etiqueta, número y subtítulo en todos los bloques. La numeración 01., 02. acompaña una secuencia real; usa tinta secundaria legible, sin gris desvanecido. Los gráficos concluyen en su título con una afirmación que sostienen los datos; las pantallas de tarea nombran la acción o el dato pedido.

## Espaciado y retícula

Base de 4 px para ajustes, ritmo de 8 px. Escala compartida de 4, 8, 12, 16, 24, 32, 48, 64 y 96 px, expresada en rem. Separar etiqueta y campo por 8 px, campos relacionados por 24 px y secciones por 48 a 96 px según jerarquía. La interfaz privada usa el extremo menor para que la operación siga visible.

Ancho máximo de 80 rem. A 1.440 px, márgenes de al menos 48 px y 12 columnas con calles de 24 px; a partir de 48 rem se admiten dos zonas desiguales. A 375 px, una columna, margen de 16 px y separación vertical de 24 px. El formulario mide hasta 40 rem. El mapa compacto ocupa de 38 a 48 % del ancho útil cuando comparte zona con una lista; la tabla equivalente va debajo. En móvil, mapa antes de tabla, sin reducir el cuerpo de letra. Evitar desplazamiento horizontal de página; tablas anchas usan una región desplazable identificada y accesible por teclado.

## Forma y material

Superficies mates. Reglas de 1 px. Campos con radio de 3 px, chips de 8 px, panel público de hasta 20 px y botones o etiquetas en píldora. Una sola profundidad de panel: sin tarjetas anidadas. La sombra muy difusa se admite solo en el panel público de primer nivel, sin borde simultáneo. En privado no hay sombra y los paneles son planos. El pie oscuro puede llevar TRAZA a gran tamaño en gris, con contraste legible; la marca de fondo se oculta a tecnologías de apoyo cuando ya existe una firma textual.

Una flecha funcional se dibuja con SVG de trazo uniforme dentro de un chip negro, con nombre accesible en el enlace que acompaña. El chip no tiene acción independiente. Se admite un chip intercalado en el titular público si enlaza a una sección real, mide al menos 44 px y su nombre explica el destino. No parte palabras ni cambia el orden de lectura.

Las imágenes proceden de datos propios: fragmentos de malla, códigos QR opacos, secuencias de estados y cifras documentadas, dibujados en SVG monocromo. Un esquema se rotula como esquema, sin hacerlo pasar por cartografía. Las rutas ilustradas no implican que el MVP calcule recorridos. Una foto solo entra si es real, de comercio, calles o entregas de las tres ciudades, con qué muestra, lugar, fecha, autor y licencia; con personas identificables requiere autorización. Mientras no exista ese material, se usa imagen de datos con rótulo de datos ficticios.

## Componentes y estados

| Componente | Reposo y acción | Estados y comprobación |
|---|---|---|
| Botón | Verbo concreto; una acción principal. Principal de marca con texto blanco; secundario blanco, borde control y chip negro opcional | Bajo cursor usa marca-hover; presionado marca-activa; foco de 3 px separado 3 px. Inactivo usa hundido y texto secundario, con motivo visible. Enviando conserva el ancho, dice Guardando y evita doble envío sin ocultar el resultado |
| Campo | Etiqueta persistente, ayuda antes de escribir, borde control y alto mínimo de 44 px | Foco visible, valor conservado, lectura sola identificada. Error con texto, borde de alarma y `aria-invalid`; ayuda y error mediante `aria-describedby`. El marcador de posición nunca sustituye la etiqueta |
| Error | Resume el problema arriba y enlaza cada campo afectado; mensaje al lado del campo | Indica qué falló, qué se conservó y qué hacer. En HTML recibido del servidor el título comienza con Error y el resumen está al inicio del contenido. Con mejora JavaScript el foco llega al resumen |
| Aviso | Regla horizontal, título y mensaje; neutral en tinta | Alarma solo ante una anomalía real, sin barra izquierda. Éxito en tinta con texto Guardado y fecha, sin verde. Una noticia de estado se anuncia una vez con `role=status`; errores dinámicos urgentes usan `role=alert` |
| Tabla | Título o caption, encabezados semánticos, reglas finas entre filas, texto a izquierda y cifras a derecha | Selección por fondo hundido, seminegrita y control de selección explícito. Nunca depender del clic en toda la fila. Orden mediante botón y `aria-sort`; paginación con total, sin carga infinita obligatoria |
| Tira de cifras | Lista de definición horizontal con reglas; cada cifra conserva etiqueta, unidad y período | Se apila en móvil. Procedencia común solo si todas las cifras comparten fuente y corte. Sin recuadros aislados; sin ceros como sustituto de carga o falta de información |
| Filtro | Etiqueta, selección nativa y botón Aplicar filtros; total y Limpiar filtros | Sin resultados conserva opciones y ofrece limpiar. Mientras consulta mantiene el corte anterior sin atenuarlo. En móvil los campos se apilan; no usar solo iconos |
| Etiqueta de estado | Texto completo, alto de contenido flexible; no es un botón | Programada, Asignada, En camino y Reportada como entregada son neutras. Confirmada por beneficiario, la única que cuenta como verificada, usa cielo-tinta sobre cielo-fondo. Observada usa alarma y explicación de revisión humana. El estado siempre se escribe |
| Línea de procedencia | Fuente, corte, ámbito, unidad y base cuando aplica; 0,875 rem en secundario | Ejemplo sintético de formato: Fuente TRAZA · datos ficticios · corte 12/12/2026 10:00 Bogotá · Cali · entregas. En privado respetar permisos sobre autor y origen |
| Estado vacío | Explica qué no hay y ofrece la acción disponible | Distinguir primera visita, filtro sin coincidencias, sin dato y cero. Portal nuevo usa Todavía no hay registros en esta área. No ofrecer acciones fuera del rol |
| Cargando | Texto específico, por ejemplo Cargando jornadas, y círculo CSS en movimiento | `aria-busy` en región afectada; anuncio de estado separado. Sin esqueletos que parpadeen, datos falsos o porcentaje inventado. Con reducción de movimiento queda círculo fijo y texto; sin JavaScript la navegación HTML sigue nativa |
| Sin conexión | Explica que no se pudo actualizar y fecha el último dato válido | Reintentar accesible. No confirmar una escritura hasta recibir resultado del servidor. Mantener datos en pantalla no implica guardarlos sin conexión ni crear una cola local |

Toda acción táctil tiene un área mínima de 44 por 44 px, incluidos filtros, enlaces de fila, cámara, cierre y paginación. La etiqueta no interactiva no necesita esa altura. La tabla de escritorio admite filas de 36 px solo si no contienen acciones; con controles, al menos 44 px. Los avisos largos no se ocultan solos.

## Patrones por interfaz

Registro del comerciante. Una pregunta o grupo inseparable por pantalla, con Volver, Continuar y progreso textual de pasos reales. Es una propuesta de organización sobre #13; no reduce sus campos ni convierte los pasos en altas parciales. Ciudad y barrio se eligen con HTML y respuesta del servidor; dirección escrita, sin mapa obligatorio. Afectaciones con selección múltiple y necesidades opcionales. Teléfono, documento y clave no llevan separadores de miles. El resumen permite Corregir cada sección y exige aceptar el aviso de tratamiento antes de Confirmar registro. Las respuestas se conservan salvo la clave, que se vuelve a pedir. QR y perfil aparecen después del guardado confirmado. Las mejoras de conversación tienen alternativa campo por campo.

Comerciante autenticado. Mis apoyos muestra exclusivamente sus entregas reportadas, confirmadas u observadas, con entidad y tipo de apoyo. Ofrece No recibí esta entrega y Reportar un problema; no muestra puntaje individual. El QR se sirve como SVG negro sobre blanco, margen de cuatro módulos y tamaño inicial de 240 px, sin recorte ni icono superpuesto. #24 exige probar lectura a 30 cm, brillo al 30 %, diez intentos de diez. No hay un QR utilizable en la maqueta pública.

Escaneo del entregador. Elegir entrega asignada, iniciar cámara con permiso, encuadrar, validar en servidor y mostrar negocio, apoyo y entidad. La persona presente acepta en un segundo paso explícito; el escaneo solo no confirma. Al recibir la respuesta se muestra Confirmada por beneficiario con hora. QR desconocido o ajeno, revocado, ilegible, cámara denegada y entrega ya confirmada tienen mensajes y salidas según #19. Sin teléfono o QR, el procedimiento alternativo pide motivo y nota, deja la entrega observada para revisión y no la cuenta como verificada. No se conserva ni muestra el identificador escaneado. Al perder la red se informa el resultado sin comprobar y se permite reintentar con la misma solicitud, sin duplicar. Aceptación desde el celular del comerciante pertenece a [#25](https://github.com/ColombiaGovTech/Transparencia/issues/25), mejora adicional con su propio criterio.

Lista de jornada. En escritorio usa filas con fecha en píldora, jornada, zona, responsables y acción Ver con chip de flecha; en móvil agrupa esos mismos campos en filas verticales. La entidad revisa candidatos por menor probabilidad de recepción previa y ve necesidades y motivos; puede incluir a cualquiera, sin exclusión automática. Aprueba la lista y asigna entregadores. El entregador solo ve sus asignaciones, con próxima entrega y estado escrito; nunca puntajes. La ruta del MVP es una lista de asignaciones, no un recorrido calculado. Los nombres de estados y visibilidad se contrastan con [estados de entrega](../flujos/estados-de-la-entrega.md) y #19, que añade Mis apoyos para el comerciante.

Portal de entidad. Encabezado mínimo con marca, organización y sesión; módulos en menú lateral plegable, convertido en cajón móvil. Importaciones, coincidencias, jornadas y entregas usan tablas, filtros y detalle accesible; un formulario de detalle puede ocupar página completa en móvil para evitar una burbuja fuera de pantalla. Importación propone mapeos antes de guardar; conciliación exige confirmación humana. El puntaje muestra motivos propios y solo la expresión evidencia de otra entidad para fuentes ajenas. El rol oculta acciones y la API verifica acceso; datos ajenos no aparecen ni en estados vacíos. Anular exige motivo y confirmación, conserva el registro y su historia. Nunca usar Borrar.

Observatorio público. Encabezado mínimo con Menú, logotipo centrado y acceso a Ingresar; el acceso privado no comparte datos con la portada. Mostrar primero el hallazgo, tira de cifras con procedencia y mapa con filtros, después gráficos y tablas equivalentes. Filtros de ciudad, período y tipo de apoyo se conservan al pasar entre vistas. Programadas, reportadas y confirmadas se presentan por separado. Solo las confirmadas cuentan como verificadas; archivos históricos no aumentan ese conteo. Glosario y descarga CSV usan el mismo corte, filtros y supresión que mapa y tabla. La fecha del corte siempre es visible; no se promete actualización instantánea.

## Mapas y gráficos

Aplican [ADR 0009](../adr/0009-mapas-y-graficas.md), [ADR 0008](../adr/0008-umbral-de-anonimizacion-en-agregados-publicos.md) y [ADR 0010](../adr/0010-actualizacion-en-vivo.md). Leaflet 1.9.4 dibuja la malla hexagonal generada en PostGIS sobre el área completa de cada ciudad, incluso zonas sin registros. El GeoJSON versionado y con caché llega separado de las cifras; se unen por identificador estable y versión compatible. La geometría de servicio no se dibuja a mano. El tamaño inicial de celda de #20 es 500 m; el ajuste sigue su contrato y no es una decisión estética.

El fondo de demostración es OpenStreetMap, con atribución visible, escala y norte. Capas en un selector desplegable dentro del mapa; filtros de datos arriba de la zona que afectan. Ampliar conserva filtros y devuelve el foco al control de origen al cerrar. Zoom, capas y ampliación se pueden operar con teclado. El mapa no atrapa el desplazamiento de página; la tabla permite consultar todos los valores sin arrastrar ni usar cursor. Selección sincronizada mapa y fila, con borde y texto; en táctil, toque para resumen y acción para detalle.

La magnitud usa clases planas de cielo (cero en fondo gris, luego #D4ECFA, cielo y cielo-medio) con cortes numéricos escritos, sin degradado continuo. Todos los rellenos tienen borde cielo-tinta legible; los valores se consultan en texto y tabla. Cero, sin dato y supresión tienen nombres distintos. Para 1 a 4 personas distintas se escribe menos de 5. La representación del corte debe distinguir la supresión secundaria para presentarla como Dato protegido, con explicación de que se evita deducir una cifra protegida; nunca se rotula menos de 5 una celda secundaria que puede contener más personas. Se conserva la representación que entregue el contrato de agregados. La base realiza ambas supresiones antes de publicar, también en totales, complementos, gráficos, detalles y descargas. El navegador nunca calcula ni recibe cifras individuales para ocultarlas.

Las capas públicas no llevan ubicaciones exactas, puntajes, nombres ni rutas. Las capas operativas viven solo en privado y muestran estado escrito por entrega, jornada y hora del último dato. Un negocio sin ubicación permanece en la lista como Sin ubicación. Compartir posición exige permiso del entregador, control Detener y jornada activa; tres intervalos sin posición muestran Sin señal desde y hora. El sondeo de respaldo es de 15 segundos. Conexión perdida o actualización fallida conserva el último dato y lo fecha; una posición vieja no aparece como actual.

El corte público inicial de demostración es de 60 segundos y puede tardar hasta dos intervalos en reflejar una confirmación. Mostrar corte y aviso si no se actualiza. La gráfica usa Chartist 2.4.0, barras y líneas en SVG, según ADR 0009. Comparaciones en barras desde cero; evolución temporal en líneas con huecos ante datos ausentes. Sin tortas, donas, 3D ni dos escalas verticales. Rótulos en tinta, series diferenciadas por posición, trazo y nombre. Cada mapa y cada gráfico tienen título que concluye, unidad, período, procedencia y tabla equivalente del mismo corte. La tabla operativa de una tarea puede presentarse directamente cuando no responde una pregunta analítica.

## Accesibilidad

El objetivo es WCAG 2.2 AA. El contraste de esta guía no certifica por sí solo una interfaz. Comprobar estructura semántica, un título principal, regiones, salto al contenido y orden de lectura coincidente con el visual. Formularios con etiquetas, grupos y leyendas; errores enlazados y texto de corrección. Usar botones para acciones y enlaces para destinos; evitar iconos sin nombre y controles dependientes del cursor.

Prueba de teclado completa, foco siempre visible y sin quedar detrás de encabezados; modales devuelven el foco y permiten cerrar con Esc. Objetivos de 44 px son una decisión de TRAZA más exigente que el mínimo de 24 px de WCAG 2.2 AA. A 200 % de ampliación y ancho equivalente a 320 px no se pierde contenido; a 400 % la página se reorganiza, con la excepción de tablas y mapas que requieren dos dimensiones. Probar espaciado de texto ampliado, lector de pantalla, contraste forzado y reducción de movimiento. El color nunca decide por sí solo un estado, selección o error.

## Rendimiento en gama baja

La fuente de aceptación es #13, no un presupuesto distinto por equipo. Sus páginas HTML sin JavaScript tienen máximo 100 KB transferidos, incluyendo HTML, CSS, fuentes y QR. Se adopta 1 KB igual a 1.024 bytes, como en el cálculo del issue. Propuesta de reparto para el registro: HTML 24 KB, CSS 8 KB, fuente regular y seminegrita compartida hasta 30 KB, QR y otros SVG hasta 18 KB, margen 20 KB. La cursiva se omite del registro. Los bytes se miden con caché vacía; una fuente externa también cuenta.

Las páginas con JavaScript respetan 130 KB de JavaScript y 170 KB totales de ruta crítica. #20 fija además 150.000 bytes comprimidos en la primera carga del observatorio sin teselas; se cumple el menor límite aplicable. Las teselas se miden aparte y no quedan fuera del tiempo de uso. Cargar solo ciudad activa y diferir cámara y mapas cuando no sean la tarea inicial. Las fuentes WOFF2 se sirven localmente con `font-display: swap` y licencia; sin paquetes de iconos ni videos de fondo. Las fotografías se sirven en WebP a 800 y 1.600 px con `srcset` y carga diferida, salvo la que abre la pantalla; ninguna viaja en la primera carga del observatorio. Tokens no descarga fuentes ni librerías.

Perfil #13: Android Chrome, 412 por 823 px, escala 1,75, CPU cuatro veces más lenta; red base de 150 ms y 1.638,4 Kbps, estrés de 400 ms y 400 Kbps. Mediana de tres ejecuciones: LCP máximo 2,5 s e INP máximo 200 ms en red base, primera carga utilizable en máximo 5 s y siguientes en 2 s bajo estrés. El PR anota herramienta, versión, comando, modelo Android real y sus resultados. La prueba de uso con tres personas ajenas al equipo que completan registro sin ayuda sigue siendo criterio de #13; una captura no la sustituye.

## Redacción de interfaz

Se trata de usted al comerciante para mantener respeto y una instrucción uniforme entre registro, error y entrega. Usar frases como Revise sus datos, Muestre su QR y Sus respuestas siguen en el formulario. Evitar alternar tuteo y usted. En entidad y entregador predominan verbos de acción sin pronombre, como Importar archivo, Revisar coincidencia y Escanear QR.

El mensaje describe el hecho con la certeza disponible. Usar Reportada como entregada hasta que exista confirmación; Sin dato cuando no existe información; cero solo cuando se midió ausencia. No afirmar que se guardó si falta respuesta del servidor. Conservar los textos de error fijados en los issues. Un aviso de tratamiento ficticio se rotula como tal y no sustituye un aviso aprobado para personas reales.

Números colombianos con miles en punto, decimales en coma y espacio antes de porcentaje; base y período visibles. En importes y cantidades grandes con JavaScript, formatear mientras se escribe, mantener el cursor y conservar valor numérico separado. Sin JavaScript aceptar texto con separadores colombianos y normalizar en servidor, conservando la respuesta tras cada paso. Nunca aplicar esa máscara a teléfono, documento, clave, QR o identificadores. Fechas dd/mm/aaaa, hora de 24 horas y Bogotá junto al corte. Códigos en la misma familia, con cifras tabulares.

## Desviaciones autorizadas

El dueño del producto autorizó estas decisiones el 2026-12-12. Su alcance es TRAZA y no modifica otros productos.

| Decisión | Alcance y razón |
|---|---|
| Paneles de hasta 20 px y píldoras | Identidad pública tomada del referente elegido; los formularios conservan campos de 3 px y la operación usa superficies planas |
| Sombra muy difusa | Solo panel público de primer nivel, sin borde simultáneo; separa el blanco del lienzo gris |
| Cursiva en palabras del titular | Misma familia, mismo color y tamaño; se permite en portada y no en tablas, códigos o tareas |
| Chip funcional intercalado en titular | Destino real, nombre accesible y objetivo de 44 px; uso opcional, nunca decoración ni sustituto de palabras |
| Una sola familia de pantalla | Ancízar Sans con jerarquía de escala y peso, según la decisión expresa del producto |
| Encabezado público mínimo y pie oscuro | Menú, marca y acceso; navegación de tareas privadas sigue lateral plegable. La marca grande del pie no reduce la lectura del contenido |
| Imagen de datos como recurso principal | SVG monocromo y datos ficticios rotulados; fotografía únicamente real y documentada |
| Mapa de calles y hexágonos | ADR 0009 fija Leaflet, OpenStreetMap y malla PostGIS; no se añade satélite ni otra librería por criterio visual |
| Numeración 01. y etiquetas con píldora | Solo secuencias reales o etiquetas que orienten. El gris mantiene contraste de texto; no se reproduce el tono pálido del referente |
| Gráficos Chartist | ADR 0009 fija barras y líneas SVG; su presentación se controla con estos tokens |
| Acento azul cielo (2026-12-13) | Cuatro tokens cielo con contraste calculado, usados en detalles: punto de la marca, antetítulo, selección, regla superior de tiras de cifras, Confirmada por beneficiario, barras y clases del mapa. El rojo sigue reservado a la alarma y la marca azul a la acción principal. El fondo del mapa arranca en calles en gris, con selector de capas (fondo gris o a color y capas de datos); sin satélite, por ADR 0009 |
| Vida de la interfaz (2026-12-13) | La acción principal pasa del verde #285653 al Azul trazado #0A5F8C, con estados #08557C y #064263. Entrada, registro por chat, Mi registro y las cabeceras de entidad y entregador llevan una fotografía real de comercio popular o calle de Cali, Pereira o Manizales, de Wikimedia Commons con licencia CC BY o CC BY-SA, con pie de qué, dónde, autor y licencia y su fila en `frontend/public/fotos/CREDITOS.md`; sin personas reconocibles en primer plano. Las cabeceras llevan la malla hexagonal en azul cielo como textura tenue, detrás del título y sin texto que dependa de ella. Movimiento admitido: fundido de la foto al cargar, entrada de la pantalla con desplazamiento de 6 px en 320 ms y botón que cede al presionarlo; todo se anula con reducción de movimiento |

## Compuerta antes de fusionar un PR de interfaz

1. Comprobar el issue y los flujos aplicables, permisos por actor, transiciones y rótulo visible de datos ficticios. Ninguna captura pública usa datos personales ni QR vigentes.
2. Capturar a 375 px y 1.440 px, revisar y corregir en dos o tres pasadas. Adjuntar capturas legibles con pantalla, estado y ancho. Revisar desbordes, orden, densidad, textos largos, vacío, carga, error y red perdida. Capturas de maqueta acreditan presentación, no operación ni despliegue.
3. Calcular todos los pares de texto y fondo, incluidos cursor, selección, alarma y pie, con valores finales opacos. Revisar controles y foco con umbral de 3 a 1. Un color nuevo exige token, cálculo y actualización de la tabla.
4. Recorrer con teclado, lector de pantalla, ampliación y reducción de movimiento. Comprobar áreas de 44 px y errores relacionados con campos. Registro, resumen y Mis apoyos se prueban con JavaScript desactivado.
5. Verificar procedencia bajo cada cifra, tabla, gráfico y mapa; supresión primaria y secundaria idéntica en mapa, tabla, detalle y descarga. Confirmación, reporte y observación nunca se suman como si fueran lo mismo.
6. Medir bytes y tiempos con el perfil de #13; el escáner se prueba con cámara real y el mapa con la tabla disponible aunque fallen geometría o biblioteca. No declarar cumplidos los tiempos por el tamaño del HTML.
7. Ejecutar el detector editorial local sobre los documentos y HTML modificados. Exigir cero marcas o una excepción específica y autorizada; revisar además visualmente los vetos de color, vidrio, sombras fuera de alcance, rejilla de cifras y barras laterales. Revisar que el diff no contenga rutas personales, nombres de documentación interna ni secretos.
8. Mantener CI en verde y revisión de agente antes de fusionar, como exige AGENTS.md. Una revisión visual no sustituye pruebas de permisos. Tokens se importan desde una única fuente por ambos proyectos; los equipos conectan la importación en su propio carril. Esta entrega no cambia esas carpetas ni publica la página.

Desde una hoja en la carpeta src de cualquiera de los dos proyectos Vite, el equipo incorpora `@import "../../docs/diseno/tokens.css";` antes de sus reglas. El empaquetador debe incluir ese archivo en su seguimiento de cambios. El registro servido por la API recibe una copia del mismo recurso en su compilación, sin exponer el árbol docs como directorio público. Se comprueba igualdad de contenido o hash en la integración. Los nombres de tokens se conservan; cada equipo define estilos de componente sin redefinir la paleta en línea.

Las fuentes locales de referencia son archivos latinos servidos por Google Fonts, descargados el 2026-12-12 desde [su hoja oficial](https://fonts.googleapis.com/css2?family=Ancizar+Sans:ital,wght@0,400;0,600;1,400&display=swap), conservados sin modificaciones, con licencia en `fuentes/OFL.txt`. El archivo regular compartido declara pesos 400 a 600; la cursiva se usa solo en portada. Al integrarlos se conserva su licencia y se prueba cobertura de tildes, eñes y cifras tabulares.

## Verificación de esta referencia

Comprobación local del 2026-12-12 sobre la página estática. Las capturas finales se conservan en [375 px](capturas/referencia-375.png) y [1.440 px](capturas/referencia-1440.png), después de tres pasadas de presentación. Los controles se instrumentaron con Playwright sin habilitar JavaScript en la página.

| Comprobación | Resultado observado |
|---|---|
| Cálculo WCAG | 30 cruces autorizados aprobados; texto desde 4,99 a 1, controles desde 3,65 a 1 |
| Detector editorial local | Cero marcas en lineamientos y referencia HTML; sin exenciones del detector |
| Anchos | 320, 375 y 1.440 px sin desborde horizontal de página; tabla ancha dentro de su región desplazable |
| Objetivos táctiles | Acciones visibles habilitadas con al menos 44 por 44 px |
| Teclado | Acordeón abre y cierra con Enter; enlace del error lleva el foco al campo |
| Formulario sin JavaScript | Envío HTML nativo a la muestra comprobado; no hay API ni persistencia |
| Reducción de movimiento | El indicador de carga queda fijo; la foto aparece sin fundido y la pantalla sin desplazamiento |
| Tipografía | Ancízar cargada en pesos 400 y 600; diez dígitos de ancho idéntico con la compensación documentada |
| Peso local | 68.458 bytes sin compresión para HTML, tokens y ambas fuentes, sin depender de red externa |
| Contenido público | Revisión de rutas personales y referencias internas sin coincidencias; análisis de secretos sin hallazgos |

Para repetir la captura y sus comprobaciones se ejecuta `python3 docs/diseno/verificar_referencia.py` con Playwright y Chromium disponibles. El peso indicado corresponde a los archivos de la referencia; no mide cabeceras, tiempos de red, LCP ni INP. No se probó un Android físico ni lector de pantalla en esta entrega. La compuerta de cada interfaz conserva esas exigencias. Los lineamientos y la maqueta quedan listos para integrar en los carriles; esta revisión no acredita funcionalidad de registro, escaneo, mapa ni despliegue.
