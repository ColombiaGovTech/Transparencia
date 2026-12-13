# ADR-0020: Entregador con alias y código asignado por la entidad

- **Estado:** Propuesto
- **Fecha:** 2026-12-13
- **Issue / PR:** #110

## Contexto

El flujo de producto (paso E1) dice que el entregador tiene cuenta propia, con alias y código, creada por la entidad, y que trabaja desde el celular.

Hoy el entregador entra como cualquier usuario de organización, con correo y una contraseña de al menos 12 caracteres. La regla vive en el código (`LARGO_MINIMO_CONTRASENA = 12` en `src/app/nucleo/credenciales.py`, que la describe para "usuario de organización y entregador") y en la pantalla de entrada ("Doce caracteres o más", `frontend/src/comun/entrada.jsx`). Ningún ADR la fija. El resto del acceso es común a todas las cuentas:

- La tabla `cuenta_acceso` admite dos tipos de identificador, teléfono y correo, ambos como índice ciego HMAC (migración `0002_cuentas_y_sesiones.sql` de identidad; `seudonimo.TIPOS_CIEGOS`).
- La clave se guarda con scrypt y una pimienta que no vive en la base, y el inicio de sesión bloquea la cuenta 15 minutos tras 5 intentos fallidos, con límites por IP (`nucleo/configuracion.py`, `nucleo/sesion.py`). La respuesta es la misma para cuenta inexistente y clave errada.
- Solo el administrador de la entidad crea y anula entregadores (migración `0005_solo_admin_crea_cuentas.sql`).
- La pantalla de entrada no pide la organización, así que el identificador debe ser único en toda la plataforma.

Referencia de seguridad: NIST SP 800-63B-4 ([sección 3.1.1 y 3.2.2](https://pages.nist.gov/800-63-4/sp800-63b/authenticators/), consultada el 2026-12-13) pide como mínimo 15 caracteres para una contraseña usada como único factor y 8 si es parte de un esquema multifactor. Admite que la contraseña la elija el suscriptor o la asigne el proveedor al azar, prohíbe imponer reglas de composición y el cambio periódico, y fija en 100 el tope de fallos consecutivos antes de inhabilitar el autenticador (la entidad puede poner un límite menor). La regla de 12 caracteres de TRAZA queda por debajo del mínimo de 15 en ese caso; subirlo es una decisión aparte, que afecta a las dos opciones.

Dato que el repositorio no tiene: si los entregadores cuentan con correo propio. Se infiere que muchos no (voluntarios, personal de una fundación o de un contratista), sin verificar.

## Decisión

Se propone adoptar el flujo (opción B), solo para el entregador. Los usuarios de entidad siguen con correo y contraseña de 12 caracteres.

1. El entregador se identifica con un alias y se autentica con un código. El código lo genera el servidor con un generador criptográfico: 12 símbolos de un alfabeto de 32 sin caracteres ambiguos, es decir 60 bits. Lo ve una sola vez el administrador de la entidad, al crear la cuenta o al regenerar el código, y se muestra en grupos de 4. La entidad no lo escribe.
2. El alias lo compone el servidor con el código de la entidad y un consecutivo. No lleva nombre, documento ni teléfono, y es único en la plataforma. El nombre visible del entregador va aparte.
3. Un alias por persona. Compartirlo rompe la regla 6 (todo deja rastro: quién hizo qué).
4. Las defensas son las de hoy: scrypt con pimienta, bloqueo tras 5 fallos por 15 minutos, límites por IP y la misma respuesta para alias inexistente y código errado. Los parámetros siguen siendo de configuración.
5. Regenerar el código anula el anterior con motivo, autor y fecha, y cierra las sesiones abiertas con motivo. Nada se borra (regla 2).

Razones:

- Un código asignado al azar tiene la entropía que se calcula (60 bits); una contraseña que elige una persona suele tener menos. Esta segunda frase es una inferencia, sin medición propia.
- No pide correo ni obliga a una persona de terreno a inventar una contraseña. La entidad da de alta en un paso y regenera si se pierde.
- El mecanismo de acceso es el mismo. Cambia solo el tipo de identificador y el origen del secreto, y la norma que se tomó como referencia admite secretos asignados.

## Alternativas consideradas

| Opción | A favor | En contra |
|---|---|---|
| A. Mantener correo y contraseña de 12 caracteres | Ya está hecho y probado | Exige un correo del entregador, la contraseña la elige una persona y el alta en terreno es más lenta |
| B. Alias y código generado por el servidor (propuesta) | Sin correo, con secreto al azar y alta en un paso | Código incómodo de teclear, sin recuperación por correo, y quien lo entrega lo conoce |
| Código que escribe la entidad | Alta sin generador | Se descarta: tiende a ser predecible y el administrador queda como autor de un secreto ajeno |
| Enlace de acceso de un solo uso, como el del comerciante | Nada que teclear | Se descarta para el entregador: la sesión dura 12 horas y habría que emitir un enlace por jornada |

## Consecuencias

### En el código

- `nucleo/seudonimo.py` y `nucleo/sesion.py`: el tipo "alias" entra en `TIPOS_CIEGOS` y `TIPOS_DE_CUENTA`. `nucleo/credenciales.py` agrega el generador del código y la validación del formato.
- Migración nueva en identidad: reemplaza el CHECK de `cuenta_acceso.tipo` para admitir "alias". No toca datos ni columnas. Contiene un `DROP CONSTRAINT`, así que hay que comprobar que el guardián de migraciones (`test_migraciones_reglas.py`) lo admita.
- La ruta con la que el administrador crea al entregador devuelve alias y código una sola vez. Una ruta nueva regenera el código.
- `frontend/src/comun/entrada.jsx`: una entrada aparte para el entregador, con alias y código. `docs/producto/actores-y-permisos.md` y el docstring de `credenciales.py` se actualizan.

### En las pruebas

- `test_credenciales.py`: el generador produce 12 símbolos del alfabeto, dos llamadas seguidas no repiten código y el formato inválido se rechaza.
- `test_sesion.py`: bloqueo tras 5 fallos, misma respuesta para alias inexistente y código errado, límites por IP.
- Una prueba comprueba que ninguna ruta ni listado devuelve el código después de su creación y que la base solo guarda el hash.
- Una prueba comprueba que solo el administrador crea y regenera, y que otra organización no puede (regla 5).
- Una prueba comprueba que regenerar el código anula el anterior con motivo y cierra sus sesiones.
- Las pruebas de aislamiento del entregador (solo ve sus entregas) no cambian.

### En los datos y la privacidad

- No se guarda correo del entregador: hay un dato personal menos. El alias no identifica a la persona por construcción.
- El nombre visible y la ubicación durante la jornada siguen siendo datos personales del entregador y siguen bajo la Ley 1581 de 2012, con el permiso explícito que ya exige el [flujo C](../flujos/c-jornada-y-entrega.md).
- El índice ciego del alias usa la llave `indice_ciego` como los otros identificadores.

### Negativas y riesgos

- Sin correo no hay recuperación por correo: la entidad regenera el código. Si el administrador pierde su acceso, nadie regenera.
- Doce símbolos son incómodos en un teclado de celular. Se mitiga mostrando el código en grupos y aceptando minúsculas y espacios.
- Quien entrega el código lo conoce. Si la trazabilidad individual del entregador importa, el primer ingreso debe obligar a cambiarlo por uno propio, que entonces sí pasa por una regla de longitud. Se deja como decisión del líder al abrir el issue.
- Los 60 bits y el límite de 5 intentos por 15 minutos son una defensa en línea. Si se roba la tabla, la pimienta que no vive en la base es lo que impide recorrer los códigos. Ese ataque no se probó aquí.

## Issue que se abriría si se acepta

"feat(identidad): cuenta de entregador con alias y código asignado por la entidad (E1)", con la migración del tipo de identificador, la ruta de regeneración y la entrada del entregador.
