# PostgreSQL en la VPS

Scripts del issue 10. Instalan PostgreSQL con PostGIS, crean los roles del clúster
y despliegan migraciones desde el CD. **No cargan datos**: la ingesta de CSV es
otro issue.

## Orden de uso

1. Instalar PostgreSQL y PostGIS (una vez, root):

   ```bash
   sudo bash deploy/postgres/instalar.sh
   ```

2. Crear los roles, la base de cada entorno, extensiones y permisos (root, una
   vez por entorno). Las claves se pasan por variables de entorno y no se
   escriben en disco:

   ```bash
   TRAZA_ADMIN_CLAVE='...' TRAZA_CONEXION_CLAVE='...' \
     sudo -E bash deploy/postgres/provision.sh staging
   TRAZA_ADMIN_CLAVE='...' TRAZA_CONEXION_CLAVE='...' \
     sudo -E bash deploy/postgres/provision.sh production
   ```

3. Configurar en el GitHub Environment los secrets:

   - `TRAZA_ADMIN_DATABASE_URL`: `postgresql://traza_admin:<clave>@127.0.0.1:5432/traza_<entorno>`
   - `DATABASE_URL`: `postgresql://traza_conexion:<clave>@127.0.0.1:5432/traza_<entorno>`
   - `VPS_HOST`, `VPS_USER`, `VPS_SSH_KEY`, `VPS_KNOWN_HOSTS` (ya existentes).

4. Ejecutar `CI Pipeline - DB` en un PR que toque migraciones o esquema. El CI
   levanta un PostGIS desechable, aplica las migraciones y corre las pruebas.

5. Ejecutar `CD Pipeline - DB` con `staging` o `production`. Descarga el
   artefacto `api-source`, lo sube a la VPS, hace un `pg_dump` previo, verifica
   el respaldo con `pg_restore --list` y aplica las migraciones pendientes.

## Archivos

| Archivo | Qué hace |
|---|---|
| `instalar.sh` | Instala PostgreSQL 18 + PostGIS 3.7 desde PGDG y configura la escucha local y los registros. |
| `roles.sql` | Crea/ajusta los cinco roles del clúster de forma idempotente. |
| `provision.sh` | Crea la base del entorno, extensiones, permisos y contraseñas. |
| `migrar-remoto.sh` | Respaldo previo + migraciones; lo invoca el CD por SSH. |

## Reglas

- PostgreSQL solo escucha en `localhost`; el puerto 5432 no se publica.
- La contraseña del administrador de migraciones solo la usa el CD. No va en
  `appsettings.json`, ni en argumentos, ni en archivos de la VPS.
- `traza_conexion` es el único rol con el que se conecta la aplicación; por sí
  mismo no lee nada y usa `SET LOCAL ROLE` en cada transacción.
- `traza_admin` tiene `BYPASSRLS` para que `pg_dump` pueda leer las tablas con
  RLS forzado. La aplicación nunca se conecta con ese rol.
- Nada se borra: las migraciones solo avanzan y el trigger de las tablas lo
  impide.
- El respaldo diario cifrado a almacenamiento externo y la restauración de
  prueba son pasos manuales que se registran en
  `docs/arquitectura/despliegue.md`; este pipeline deja el respaldo local previo
  a cada migración.
