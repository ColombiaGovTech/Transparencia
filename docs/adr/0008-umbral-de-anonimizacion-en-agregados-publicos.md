# ADR-0008: Mínimo de 5 personas por zona en toda cifra pública

- **Estado:** Aceptado
- **Fecha:** 2026-12-12
- **Issue / PR:** #9

## Contexto

La regla 4 de TRAZA dice que nada público es personal, y el observatorio publica cifras por zona ([flujo D](../flujos/d-observatorio.md)). Una cifra pequeña en una zona pequeña señala a una persona: "1 negocio atendido" en una celda identifica a quien conozca el barrio. Esconder la celda tampoco basta. Si se publican el total de una ciudad y todas sus zonas menos una, la resta devuelve la que falta. Si se publican las entregas de una zona y las confirmadas de esa misma zona, la diferencia revela cuántas no se han confirmado.

El criterio de partida es el k-anonimato: cada persona debe ser indistinguible de al menos otras k − 1 en lo que se publica ([Sweeney, 2002](https://dataprivacylab.org/projects/kanonymity/)). Otros publicadores usan umbrales más altos y exigen que ningún valor pequeño se pueda deducir de otras celdas: la política de CMS, en Estados Unidos, no permite publicar valores de 1 a 10 ni derivarlos, y acepta el cero ([ResDAC, versión del 26 de enero de 2024](https://resdac.org/node/1506)). Además, la regla tiene que vivir en la base: si el navegador o la capa pública calculan la cifra, el dato individual ya salió del servidor.

## Decisión

1. Ninguna cifra pública cubre menos de 5 personas distintas (beneficiarios, no registros). k se mide en personas aunque la cifra cuente negocios o entregas: cinco negocios de una misma persona no cumplen. Una celda con 1 a 4 se publica como "menos de 5"; el cero se publica. k vale 5 de forma inicial y es un parámetro de configuración: la base rechaza valores menores que 5 y se puede subir.

2. Supresión secundaria y de complementos. Cuando dentro de un total publicado queda suprimida una sola celda, se suprime también la siguiente más pequeña. Cuando se publican dos cifras y una contiene a la otra (el total de la ciudad y sus zonas, las entregas de una zona y sus confirmadas), la diferencia debe ser 0 o al menos 5; si no, se suprime la parte. Las capas derivadas, como "necesidad reportada y poca atención", se calculan solo con cifras ya publicadas.

3. El cálculo ocurre en la base. Una función del módulo observatorio lee los datos individuales y escribe los agregados ya suprimidos en una tabla propia; el endpoint público solo lee esa tabla. Las etiquetas (zona, ciudad, tipo de apoyo, estado) salen de catálogos, nunca de texto libre. La ubicación exacta de un negocio se convierte en identificador de zona dentro de la base y no sale de ella ([ADR 0009](./0009-mapas-y-graficas.md)).

4. Antes de cada publicación, y en el CI con datos sintéticos de casos borde (zonas con 4, 5 y 6 personas, un total con una sola celda suprimida), una prueba intenta reidentificar por diferencia:
   - ninguna cifra publicada está entre 1 y 4;
   - para cada par de cifras relacionadas del mismo corte, la diferencia no está entre 1 y 4;
   - el JSON no contiene identificadores, documentos, teléfonos ni nombres.

   Si falla, no se publica: queda el último corte válido y el fallo se registra en la auditoría, sin datos personales.

5. La prueba compara también cada corte con el anterior y registra las celdas que cambiaron en 1 a 4 como advertencia, sin bloquear la publicación. Bloquearla impediría mostrar una sola entrega nueva. El control de ese riesgo es el intervalo entre cortes ([ADR 0010](./0010-actualizacion-en-vivo.md)).

## Alternativas consideradas

- **k = 3:** publica celdas con muy pocas personas, lejos de lo que aplica CMS, que no publica valores de 1 a 10.
- **k = 10:** protege más, pero suprimiría más celdas, sobre todo en las ciudades con menos registros. Como k es configurable, se puede subir cuando los datos lo permitan.
- **Solo supresión primaria:** se burla restando totales y partes.
- **Ruido aleatorio sobre las cifras:** un veedor ya no podría verificar los conteos, y TRAZA existe para mostrar qué se entregó.

## Consecuencias

### Positivas
- La regla 4 se cumple en la base y una pantalla con errores no puede romperla.
- La prueba de diferencia corre sola antes de cada publicación.

### Negativas / Trade-offs
- Las zonas con pocos beneficiarios quedan en "menos de 5" y la supresión secundaria oculta además celdas que sí llegaban a 5.
- El mapa pierde detalle justo donde hay pocas personas; las entidades autorizadas ven las cifras completas en su portal.

### Riesgos o acciones de seguimiento
- Con cortes frecuentes, la diferencia entre dos cortes puede delatar un cambio de 1 a 4. Con datos reales, el intervalo mínimo se fija con el responsable de privacidad antes de publicar.
- k mide cuántas personas hay, no si comparten el estado: cinco personas de una celda, todas sin atender, siguen informando sobre cada una. Se añade ese caso a los datos sintéticos de la prueba y se decide la regla antes del piloto.
