# ADR-0003: Configuración en appsettings.json y llaves solo como secrets

- **Estado:** Aceptado
- **Fecha:** 2026-12-12
- **Issue / PR:** #9

## Contexto

El CD de la API arma `appsettings.json` a partir de `src/appsettings.example.json` y de las variables del GitHub Environment. Hoy solo `DATABASE_URL` sale de un secret; el resto sale de variables. El archivo queda en el servidor con permisos 600.

TRAZA exige llaves que protegen datos personales (regla 5): la llave HMAC del seudónimo del documento, la llave maestra del cifrado por campo, la contraseña del rol de aplicación de la base, el token y el secreto del canal conversacional y las llaves de los proveedores de IA y de transcripción. Una variable de GitHub se muestra sin enmascarar en los registros de la ejecución y la documentación recomienda secrets para contraseñas ([variables](https://docs.github.com/en/actions/concepts/workflows-and-actions/variables)). GitHub redacta el contenido de los secrets en esos registros, aunque aclara que no lo garantiza ([secrets](https://docs.github.com/en/actions/concepts/security/secrets)).

## Decisión

1. `appsettings.json` es el único archivo de configuración de la API. El CD lo genera a partir de `appsettings.example.json` y lo deja en el servidor con permisos 600.
2. Toda llave, contraseña o token es un secret del GitHub Environment y entra al archivo por el mapeo de secrets del CD, igual que `DATABASE_URL`. Nunca es una variable. Staging y production tienen valores distintos.
3. La credencial del rol administrador de la base se usa solo en el paso de migraciones del CD y no se escribe en `appsettings.json`.
4. `appsettings.example.json` lista todas las claves con valores de ejemplo inofensivos.
5. Al arrancar, la API valida las claves obligatorias. Si faltan, se detiene y registra solo sus nombres, nunca sus valores.
6. Las capacidades de IA (extracción y transcripción) quedan apagadas si falta su llave, y el resto de la aplicación sigue funcionando.
7. gitleaks corre en el CI de cada PR y el CI falla si encuentra un secreto.

## Alternativas consideradas

- **Variables de entorno de systemd:** la documentación de systemd advierte que no sirven para pasar secretos, porque quedan expuestas a clientes sin privilegios por D-Bus ([systemd.exec](https://man7.org/linux/man-pages/man5/systemd.exec.5.html)).
- **Credenciales de systemd (`LoadCredential=` y `LoadCredentialEncrypted=`):** la misma página de systemd las recomienda para pasar datos sensibles a una unidad. La unidad recibe cada llave como un archivo de solo lectura, accesible solo al usuario de la unidad y al superusuario, y la variante cifrada guarda la llave cifrada en disco y la descifra al arrancar la unidad ([systemd.exec](https://man7.org/linux/man-pages/man5/systemd.exec.5.html)). Resolverían la llave en texto plano de `appsettings.json`, pero obligan a que el CD cifre cada llave en la VPS, a leerla desde un directorio de credenciales además del archivo de configuración y a reescribir la unidad de `transparencia-deploy.sh`: dos caminos de configuración en lugar de uno. Se descartan para el MVP con datos ficticios y se reevalúan antes de un piloto con datos reales.
- **Todo en variables de GitHub:** se muestran sin enmascarar en los registros de la ejecución.
- **Gestor de secretos externo:** es más sólido, pero agrega un proveedor y un costo que el MVP no necesita. Se reevalúa antes de un piloto con datos reales.

## Consecuencias

### Positivas
- Hay una sola forma de configurar, que el equipo ya conoce.
- Las llaves no aparecen en los registros de Actions ni en el repositorio, y el archivo de ejemplo documenta qué claves existen sin exponer valores.

### Negativas / Trade-offs
- Cada llave nueva exige ampliar el mapeo de secrets en `cd-api.yml`.
- Rotar una llave exige volver a desplegar.
- El archivo del servidor guarda las llaves en texto plano: quien llegue a la cuenta de despliegue o a root las lee. Las credenciales cifradas de systemd lo evitarían y quedan como la primera opción para el piloto.

### Riesgos o acciones de seguimiento
- Ajustar el CD: hoy las variables tienen prioridad sobre los secrets y se admite `APPSETTINGS_OVERRIDES`, que es una variable. El despliegue debe fallar si una clave secreta llega por variable.
- Ampliar el mapeo antes del primer issue que use una llave, y mantener que el paso que lista las claves del archivo imprima solo nombres.
- Antes de un piloto con datos reales, evaluar las credenciales cifradas de systemd para la llave HMAC y la llave maestra, o un gestor de secretos que guarde la llave maestra fuera del servidor de la aplicación; `appsettings.json` conservaría lo que no es secreto.
- El README de gitleaks indica que está completo en funciones y recibirá solo parches de seguridad ([gitleaks](https://github.com/gitleaks/gitleaks)); revisar su mantenimiento al fijar la versión.
