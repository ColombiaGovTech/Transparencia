#!/usr/bin/env bash
# Aprovisiona una base de TRAZA en la VPS: roles del clúster, base del entorno,
# extensiones, permisos y parámetros de registro. No carga datos.
#
# Uso (root, una sola vez por entorno):
#   TRAZA_ADMIN_CLAVE='...' TRAZA_CONEXION_CLAVE='...' \
#     sudo -E bash deploy/postgres/provision.sh staging
#
# Las claves llegan por variables de entorno para esta ejecución; no se escriben
# en el repositorio ni en un archivo. El CD no ejecuta este script.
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

ADMIN_CLAVE="${TRAZA_ADMIN_CLAVE:?Falta TRAZA_ADMIN_CLAVE}"
CONEXION_CLAVE="${TRAZA_CONEXION_CLAVE:?Falta TRAZA_CONEXION_CLAVE}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if ! [[ "$DB" =~ ^[a-z0-9_]+$ ]]; then
  echo "Nombre de base inválido: $DB" >&2
  exit 2
fi

echo "==> Roles del clúster"
sudo -u postgres psql -v ON_ERROR_STOP=1 < "${SCRIPT_DIR}/roles.sql"

# Las contraseñas se pasan por la entrada estándar de psql: no quedan en
# argumentos ni en disco.
ADMIN_SQL="${ADMIN_CLAVE//\'/\'\'}"
CONEXION_SQL="${CONEXION_CLAVE//\'/\'\'}"
sudo -u postgres psql -v ON_ERROR_STOP=1 >/dev/null <<SQL
ALTER ROLE traza_admin PASSWORD '${ADMIN_SQL}';
ALTER ROLE traza_conexion PASSWORD '${CONEXION_SQL}';
SQL

echo "==> Base ${DB}"
if ! sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname = '${DB}'" | grep -q 1; then
  sudo -u postgres createdb -O traza_admin "${DB}"
fi

echo "==> Extensiones"
sudo -u postgres psql -d "${DB}" -v ON_ERROR_STOP=1 -c \
  "CREATE EXTENSION IF NOT EXISTS pgcrypto; CREATE EXTENSION IF NOT EXISTS postgis;" >/dev/null

echo "==> Permisos y parámetros"
sudo -u postgres psql -d "${DB}" -v ON_ERROR_STOP=1 >/dev/null <<SQL
REVOKE ALL ON DATABASE "${DB}" FROM PUBLIC;
GRANT CONNECT ON DATABASE "${DB}" TO traza_admin, traza_conexion;
GRANT USAGE, CREATE ON SCHEMA public TO traza_admin;
ALTER DATABASE "${DB}" SET log_statement = 'none';
ALTER DATABASE "${DB}" SET log_parameter_max_length = 0;
ALTER DATABASE "${DB}" SET log_parameter_max_length_on_error = 0;
SQL

echo "==> Listo: ${DB}"
echo "Roles: traza_admin, traza_conexion, traza_aplicacion, traza_publico, traza_funciones"
echo "Connection URL de la app: postgresql://traza_conexion:<clave>@127.0.0.1:5432/${DB}"
echo "Migra con: TRAZA_ADMIN_DATABASE_URL=... python -m app.nucleo.migrar"
