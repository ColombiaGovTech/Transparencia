#!/usr/bin/env bash
# Prepara el PostgreSQL desechable del CI para que las migraciones corran con un
# dueño NOSUPERUSER, como en la VPS.
#
# Uso:
#   CI_SUPERUSER_URL=postgresql://postgres:...@127.0.0.1:5432/postgres \
#     bash deploy/postgres/preparar-ci.sh
#
# El dueño del CI tiene CREATEROLE para que la prueba del migrador pueda fijar la
# clave de traza_conexion; en la VPS el administrador es NOCREATEROLE y la clave
# la fija provision.sh. Ninguno de los dos es superusuario ni tiene BYPASSRLS.
set -euo pipefail

: "${CI_SUPERUSER_URL:?Falta CI_SUPERUSER_URL}"
CI_OWNER_ROL="${CI_OWNER_ROL:-traza_admin_ci}"
CI_OWNER_CLAVE="${CI_OWNER_CLAVE:-traza_admin_ci}"
CI_CONEXION_CLAVE="${CI_CONEXION_CLAVE:-traza_conexion_ci}"
CI_DB="${CI_DB:-traza}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

psql "${CI_SUPERUSER_URL}" -v ON_ERROR_STOP=1 -f "${SCRIPT_DIR}/roles.sql" >/dev/null

OWNER_SQL="${CI_OWNER_CLAVE//\'/\'\'}"
CONEXION_SQL="${CI_CONEXION_CLAVE//\'/\'\'}"
psql "${CI_SUPERUSER_URL}" -v ON_ERROR_STOP=1 >/dev/null <<SQL
DO \$\$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '${CI_OWNER_ROL}') THEN
        CREATE ROLE "${CI_OWNER_ROL}";
    END IF;
END
\$\$;

ALTER ROLE "${CI_OWNER_ROL}" LOGIN NOSUPERUSER CREATEDB CREATEROLE NOBYPASSRLS;
ALTER ROLE "${CI_OWNER_ROL}" PASSWORD '${OWNER_SQL}';
ALTER ROLE traza_conexion PASSWORD '${CONEXION_SQL}';

GRANT traza_funciones TO "${CI_OWNER_ROL}";
GRANT traza_conexion TO "${CI_OWNER_ROL}" WITH ADMIN OPTION;
GRANT traza_aplicacion, traza_publico TO "${CI_OWNER_ROL}" WITH ADMIN OPTION;
SQL

if ! psql "${CI_SUPERUSER_URL}" -tAc "SELECT 1 FROM pg_database WHERE datname = '${CI_DB}'" | grep -q 1; then
  createdb --maintenance-db="${CI_SUPERUSER_URL}" -O "${CI_OWNER_ROL}" "${CI_DB}"
fi

# PostGIS no es una extensión confiable: la instala el superusuario. El dueño de
# las migraciones la encuentra ya creada y CREATE EXTENSION IF NOT EXISTS no
# vuelve a pedir privilegios.
psql "${CI_SUPERUSER_URL}" -d "${CI_DB}" -v ON_ERROR_STOP=1 >/dev/null <<SQL
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS postgis;
REVOKE ALL ON DATABASE "${CI_DB}" FROM PUBLIC;
GRANT CONNECT ON DATABASE "${CI_DB}" TO "${CI_OWNER_ROL}", traza_conexion;
SQL

echo "CI PostgreSQL listo: dueño ${CI_OWNER_ROL} (NOSUPERUSER), base ${CI_DB}"
