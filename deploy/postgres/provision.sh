#!/usr/bin/env bash
# Aprovisiona una base de TRAZA en la VPS: roles compartidos, roles con login
# por entorno, base, extensiones, permisos y parámetros de registro. No carga
# datos.
#
# Uso (root, una vez por entorno). Las claves se leen de variables de entorno y
# nunca se pasan como argumentos:
#   TRAZA_ADMIN_CLAVE=... TRAZA_CONEXION_CLAVE=... TRAZA_RESPALDO_CLAVE=... \
#     bash deploy/postgres/provision.sh staging
#
# Transición desde el rol compartido traza_admin:
#   1. Ejecutar este script con TRAZA_DESACTIVAR_LEGADO=0 (valor por defecto).
#   2. Cambiar los secrets del Environment a los roles traza_admin_<entorno>,
#      traza_conexion_<entorno> y traza_respaldo_<entorno>.
#   3. Volver a ejecutar con TRAZA_DESACTIVAR_LEGADO=1 para dejar traza_admin y
#      traza_conexion sin login ni contraseña.
set -euo pipefail

ENTORNO="${1:-}"
case "$ENTORNO" in
  staging) DB="traza_staging" ;;
  production) DB="traza_production" ;;
  *) echo "Uso: $0 <staging|production>" >&2; exit 2 ;;
esac

if [ "$(id -u)" -ne 0 ]; then
  echo "Ejecuta este script como root (usa sudo)." >&2
  exit 1
fi

ADMIN_ROL="traza_admin_${ENTORNO}"
CONEXION_ROL="traza_conexion_${ENTORNO}"
RESPALDO_ROL="traza_respaldo_${ENTORNO}"
LEGADO_ADMIN="traza_admin"
LEGADO_CONEXION="traza_conexion"

ADMIN_CLAVE="${TRAZA_ADMIN_CLAVE:?Falta TRAZA_ADMIN_CLAVE}"
CONEXION_CLAVE="${TRAZA_CONEXION_CLAVE:?Falta TRAZA_CONEXION_CLAVE}"
RESPALDO_CLAVE="${TRAZA_RESPALDO_CLAVE:?Falta TRAZA_RESPALDO_CLAVE}"
DESACTIVAR_LEGADO="${TRAZA_DESACTIVAR_LEGADO:-0}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "==> Roles compartidos"
sudo -u postgres psql -v ON_ERROR_STOP=1 < "${SCRIPT_DIR}/roles.sql"

echo "==> Roles del entorno ${ENTORNO}"
sudo -u postgres psql -v ON_ERROR_STOP=1 >/dev/null <<SQL
DO \$\$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${ADMIN_ROL}') THEN
        CREATE ROLE "${ADMIN_ROL}";
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${CONEXION_ROL}') THEN
        CREATE ROLE "${CONEXION_ROL}";
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${RESPALDO_ROL}') THEN
        CREATE ROLE "${RESPALDO_ROL}";
    END IF;
END
\$\$;

ALTER ROLE "${ADMIN_ROL}"    LOGIN NOSUPERUSER CREATEDB NOCREATEROLE NOBYPASSRLS;
ALTER ROLE "${CONEXION_ROL}" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT;
-- El respaldo necesita leer todas las filas aunque RLS esté forzado.
ALTER ROLE "${RESPALDO_ROL}" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE BYPASSRLS NOINHERIT;

GRANT traza_aplicacion, traza_publico TO "${CONEXION_ROL}";
GRANT traza_aplicacion, traza_publico TO "${ADMIN_ROL}" WITH ADMIN OPTION;
GRANT traza_funciones TO "${ADMIN_ROL}";
GRANT traza_conexion TO "${ADMIN_ROL}" WITH ADMIN OPTION;

-- Si la base viene de la versión anterior, el administrador del entorno hereda
-- los privilegios del dueño histórico (traza_admin). No se reasignan objetos:
-- REASSIGN OWNED tocaría también la base del otro entorno.
DO \$\$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${LEGADO_ADMIN}') THEN
        EXECUTE 'GRANT ${LEGADO_ADMIN} TO "${ADMIN_ROL}"';
        EXECUTE 'ALTER ROLE ${LEGADO_ADMIN} NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE';
    END IF;
END
\$\$;
SQL

# Las claves viajan por la entrada estándar de psql, nunca por argumentos.
ADMIN_SQL="${ADMIN_CLAVE//\'/\'\'}"
CONEXION_SQL="${CONEXION_CLAVE//\'/\'\'}"
RESPALDO_SQL="${RESPALDO_CLAVE//\'/\'\'}"
sudo -u postgres psql -v ON_ERROR_STOP=1 >/dev/null <<SQL
ALTER ROLE "${ADMIN_ROL}" PASSWORD '${ADMIN_SQL}';
ALTER ROLE "${CONEXION_ROL}" PASSWORD '${CONEXION_SQL}';
ALTER ROLE "${RESPALDO_ROL}" PASSWORD '${RESPALDO_SQL}';
SQL

echo "==> Base ${DB}"
if ! sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname = '${DB}'" | grep -q 1; then
  sudo -u postgres createdb -O "${ADMIN_ROL}" "${DB}"
fi
sudo -u postgres psql -v ON_ERROR_STOP=1 -c \
  "ALTER DATABASE \"${DB}\" OWNER TO \"${ADMIN_ROL}\";" >/dev/null

echo "==> Extensiones y esquema"
sudo -u postgres psql -d "${DB}" -v ON_ERROR_STOP=1 -c \
  "CREATE EXTENSION IF NOT EXISTS pgcrypto; CREATE EXTENSION IF NOT EXISTS postgis;" >/dev/null
sudo -u postgres psql -d "${DB}" -v ON_ERROR_STOP=1 >/dev/null <<SQL
DO \$\$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'traza') THEN
        EXECUTE 'CREATE SCHEMA traza AUTHORIZATION "${ADMIN_ROL}"';
    END IF;
END
\$\$;
GRANT USAGE, CREATE ON SCHEMA traza TO "${ADMIN_ROL}";
GRANT USAGE ON SCHEMA traza TO "${RESPALDO_ROL}";
GRANT USAGE, CREATE ON SCHEMA traza TO traza_funciones;
SQL

echo "==> Permisos y parámetros"
sudo -u postgres psql -d "${DB}" -v ON_ERROR_STOP=1 >/dev/null <<SQL
REVOKE ALL ON DATABASE "${DB}" FROM PUBLIC;
GRANT CONNECT ON DATABASE "${DB}" TO "${ADMIN_ROL}", "${CONEXION_ROL}", "${RESPALDO_ROL}";
GRANT USAGE, CREATE ON SCHEMA public TO "${ADMIN_ROL}";
GRANT SELECT ON ALL TABLES IN SCHEMA traza TO "${RESPALDO_ROL}";
GRANT SELECT, USAGE ON ALL SEQUENCES IN SCHEMA traza TO "${RESPALDO_ROL}";

ALTER DEFAULT PRIVILEGES FOR ROLE "${ADMIN_ROL}" IN SCHEMA traza
    GRANT SELECT ON TABLES TO "${RESPALDO_ROL}";
ALTER DEFAULT PRIVILEGES FOR ROLE "${ADMIN_ROL}" IN SCHEMA traza
    GRANT SELECT, USAGE ON SEQUENCES TO "${RESPALDO_ROL}";

ALTER DATABASE "${DB}" SET log_statement = 'none';
ALTER DATABASE "${DB}" SET log_parameter_max_length = 0;
ALTER DATABASE "${DB}" SET log_parameter_max_length_on_error = 0;

-- Mientras no se pida desactivar el legado, los roles históricos conservan la
-- conexión para que un despliegue en curso no se corte.
DO \$\$
BEGIN
    IF '${DESACTIVAR_LEGADO}' <> '1' THEN
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${LEGADO_ADMIN}') THEN
            EXECUTE 'GRANT CONNECT ON DATABASE "${DB}" TO ${LEGADO_ADMIN}';
        END IF;
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${LEGADO_CONEXION}') THEN
            EXECUTE 'GRANT CONNECT ON DATABASE "${DB}" TO ${LEGADO_CONEXION}';
        END IF;
    END IF;
END
\$\$;
SQL

# Los objetos históricos son de traza_admin; sus tablas nuevas también deben
# quedar legibles por el rol de respaldo mientras dure la transición.
sudo -u postgres psql -d "${DB}" -v ON_ERROR_STOP=1 >/dev/null <<SQL
DO \$\$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${LEGADO_ADMIN}') THEN
        EXECUTE 'ALTER DEFAULT PRIVILEGES FOR ROLE ${LEGADO_ADMIN} IN SCHEMA traza '
                'GRANT SELECT ON TABLES TO "${RESPALDO_ROL}"';
        EXECUTE 'ALTER DEFAULT PRIVILEGES FOR ROLE ${LEGADO_ADMIN} IN SCHEMA traza '
                'GRANT SELECT, USAGE ON SEQUENCES TO "${RESPALDO_ROL}"';
    END IF;
END
\$\$;
SQL

if [ "${DESACTIVAR_LEGADO}" = "1" ]; then
  echo "==> Desactivando roles históricos compartidos"
  sudo -u postgres psql -v ON_ERROR_STOP=1 >/dev/null <<SQL
DO \$\$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${LEGADO_ADMIN}') THEN
        EXECUTE 'ALTER ROLE ${LEGADO_ADMIN} NOLOGIN NOBYPASSRLS PASSWORD NULL';
    END IF;
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${LEGADO_CONEXION}') THEN
        EXECUTE 'ALTER ROLE ${LEGADO_CONEXION} NOLOGIN PASSWORD NULL';
    END IF;
END
\$\$;
REVOKE CONNECT ON DATABASE "${DB}" FROM "${LEGADO_CONEXION}";
REVOKE CONNECT ON DATABASE "${DB}" FROM "${LEGADO_ADMIN}";
SQL
fi

echo "==> Listo: ${DB}"
echo "Roles con login: ${ADMIN_ROL}, ${CONEXION_ROL}, ${RESPALDO_ROL}"
echo "URL admin:    postgresql://${ADMIN_ROL}:<clave>@127.0.0.1:5432/${DB}"
echo "URL app:      postgresql://${CONEXION_ROL}:<clave>@127.0.0.1:5432/${DB}"
echo "URL respaldo: postgresql://${RESPALDO_ROL}:<clave>@127.0.0.1:5432/${DB}"
echo "Legado desactivado: ${DESACTIVAR_LEGADO}"
