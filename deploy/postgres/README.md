# PostgreSQL en la VPS

Scripts del issue 10, endurecidos en el issue 38. Instalan PostgreSQL con PostGIS,
crean los roles del clúster, despliegan migraciones desde el CD y cargan la
semilla ficticia. La ingesta de datos reales desde CSV es otro issue.

## Orden de uso

1. Instalar PostgreSQL, PostGIS, `age` y el verificador de restauraciones (una
   vez, root):

   ```bash
   sudo TRAZA_SSH_USER=hackathon bash deploy/postgres/instalar.sh
   ```

2. Crear los roles, la base de cada entorno, extensiones y permisos (root, una
   vez por entorno). Las claves se pasan por variables de entorno y no se
   escriben en disco ni en argumentos:

   ```bash
   TRAZA_ADMIN_CLAVE='...' TRAZA_CONEXION_CLAVE='...' TRAZA_RESPALDO_CLAVE='...' \
     sudo -E bash deploy/postgres/provision.sh staging
   TRAZA_ADMIN_CLAVE='...' TRAZA_CONEXION_CLAVE='...' TRAZA_RESPALDO_CLAVE='...' \
     sudo -E bash deploy/postgres/provision.sh production
   ```

   El primer pase crea `traza_admin_<entorno>`, `traza_conexion_<entorno>` y
   `traza_respaldo_<entorno>` y deja vivos los roles históricos para no cortar el
   despliegue. Después de cambiar los secrets (paso 3) se repite con
   `TRAZA_DESACTIVAR_LEGADO=1` para dejar `traza_admin` y `traza_conexion` sin
   login ni contraseña.

3. Configurar en el GitHub Environment de cada entorno los secrets:

   - `TRAZA_ADMIN_DATABASE_URL`:
     `postgresql://traza_admin_<entorno>:<clave>@127.0.0.1:5432/traza_<entorno>`
   - `DATABASE_URL`:
     `postgresql://traza_conexion_<entorno>:<clave>@127.0.0.1:5432/traza_<entorno>`
   - `TRAZA_RESPALDO_DATABASE_URL`:
     `postgresql://traza_respaldo_<entorno>:<clave>@127.0.0.1:5432/traza_<entorno>`
   - `TRAZA_RESPALDO_PUBLICA`: llave pública de `age` para cifrar los respaldos.
   - `TRAZA_RESPALDO_DESTINO` (opcional): destino de `rclone` fuera de la VPS.
   - `VPS_KNOWN_HOSTS`, `VPS_SSH_KEY`, `VPS_HOST`, `VPS_USER`.

   La llave privada de `age` no se guarda en la VPS: se conserva como secret
   `TRAZA_RESPALDO_PRIVADA` del Environment para una restauración manual.

4. Ejecutar `CI Pipeline - DB` en un PR que toque migraciones o esquema. El CI
   crea el rol dueño `traza_admin_ci` (NOSUPERUSER), instala PostGIS como
   superusuario y aplica las migraciones como ese dueño.

5. Ejecutar `CD Pipeline - DB` con `staging` o `production`. Descarga el
   artefacto de una ejecución exitosa de `ci-api.yml` en `main`, lo sube a
   `migraciones/latest` (sin tocar el código de la API en ejecución), hace un
   `pg_dump` con el rol de respaldo, verifica con `pg_restore --list` y con una
   restauración en una base temporal, cifra con `age`, aplica las migraciones,
   carga la semilla ficticia de forma idempotente y publica el archivo cifrado
   como artefacto fuera de la VPS. La semilla necesita el `appsettings.json` del
   entorno ya desplegado; las cuentas de prueba solo se crean en local, test y
   staging.

## Archivos

| Archivo | Qué hace |
|---|---|
| `instalar.sh` | Instala PostgreSQL 18, PostGIS 3.7 y `age`; copia `restaurar-prueba.sh` a `/usr/local/sbin` y autoriza al usuario del CD en sudoers. |
| `roles.sql` | Crea los roles compartidos sin login (`traza_aplicacion`, `traza_publico`, `traza_funciones`) y el rol histórico `traza_conexion`. |
| `provision.sh` | Crea la base y los roles con login de cada entorno, extensiones, permisos, respaldo y transición del legado. |
| `migrar-remoto.sh` | Respaldo, restauración de prueba, cifrado y migraciones; lo invoca el CD por SSH. |
| `sembrar-remoto.sh` | Carga la semilla ficticia de `app/datos_simulados/`; idempotente y sin cuentas de prueba en production. |
| `restaurar-prueba.sh` | Restaura un volcado en una base temporal y la descarta. Solo root y solo rutas de respaldo de los dos entornos. |
| `preparar-ci.sh` | Prepara el PostgreSQL del CI con un dueño NOSUPERUSER. |

## Reglas

- PostgreSQL solo escucha en `localhost`; el puerto 5432 no se publica.
- La contraseña del administrador de migraciones solo la usa el CD. No va en
  `appsettings.json`, ni en argumentos, ni en archivos de la VPS.
- `traza_admin_<entorno>` es NOSUPERUSER, NOCREATEROLE y NOBYPASSRLS; hereda los
  objetos históricos de `traza_admin`, que queda sin login.
- `traza_conexion_<entorno>` es el único rol con el que se conecta la aplicación;
  por sí mismo no lee nada y usa `SET LOCAL ROLE` en cada transacción.
- `traza_respaldo_<entorno>` tiene BYPASSRLS y solo SELECT: es el único que puede
  volcar todas las filas con RLS forzado. No es dueño de objetos.
- Las funciones SECURITY DEFINER pertenecen a `traza_funciones` (NOLOGIN, sin
  superusuario ni BYPASSRLS).
- Nada se borra: las migraciones solo avanzan y el trigger de las tablas lo
  impide. El único borrado permitido es la base temporal de la restauración de
  prueba, que se crea para verificar el volcado.
- El volcado plano es temporal: se cifra y se retira; el respaldo que se conserva
  es el `.dump.age`. Si hace falta conservar el plano, se usa
  `TRAZA_CONSERVAR_VOLCADO_PLANO=1` y se deja constancia escrita.
