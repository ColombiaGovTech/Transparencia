#!/usr/bin/env bash
# Se ejecuta en la VPS desde el CD. El CD define TARGET_ENV y SRC_DIR y, antes
# de este script, lee por la entrada estándar:
#   ADMIN_URL, RESPALDO_URL, TRAZA_RESPALDO_PUBLICA y TRAZA_RESPALDO_DESTINO.
#
# Hace un respaldo con el rol de respaldo, lo verifica con pg_restore y con una
# restauración real en una base temporal, lo cifra con age y lo copia fuera de la
# VPS (rclone si hay destino; el CD además publica el archivo cifrado como
# artefacto). Solo después aplica las migraciones como el administrador del
# entorno. No toca el código de la API en ejecución: el CD sube las migraciones a
# /opt/transparencia-api-<entorno>/migraciones/latest.
set -euo pipefail

: "${TARGET_ENV:?Falta TARGET_ENV}"
: "${ADMIN_URL:?Falta ADMIN_URL}"
: "${RESPALDO_URL:?Falta RESPALDO_URL}"
: "${TRAZA_RESPALDO_PUBLICA:?Falta TRAZA_RESPALDO_PUBLICA}"

ROOT="/opt/transparencia-api-${TARGET_ENV}"
SRC="${SRC_DIR:-${ROOT}/migraciones/latest}"
VENV="${ROOT}/venv"
BACKUPS="${ROOT}/backups"
RESPALDO_ROL="traza_respaldo_${TARGET_ENV}"
ADMIN_ROL="traza_admin_${TARGET_ENV}"
BASE_ESPERADA="traza_${TARGET_ENV}"
DUMP=""

if [ ! -f "${SRC}/app/main.py" ]; then
  echo "No existe ${SRC}/app/main.py. Sube las migraciones antes de migrar." >&2
  exit 1
fi

cargar_url() {
  local url="$1" salida
  salida="$(URL="$url" python3 - <<'PY'
import os
import shlex
import urllib.parse

url = urllib.parse.urlsplit(os.environ["URL"])
if url.scheme not in ("postgresql", "postgres"):
    raise SystemExit("La URL debe empezar por postgresql://")
db = (url.path or "").lstrip("/")
if not db:
    raise SystemExit("La URL no incluye base de datos")
if not url.hostname:
    raise SystemExit("La URL no incluye servidor")
usuario = urllib.parse.unquote(url.username or "")
clave = urllib.parse.unquote(url.password or "")
if not usuario or not clave:
    raise SystemExit("La URL no incluye usuario y clave")
print(f"export PGHOST={shlex.quote(url.hostname)}")
print(f"export PGPORT={shlex.quote(str(url.port or 5432))}")
print(f"export PGUSER={shlex.quote(usuario)}")
print(f"export PGPASSWORD={shlex.quote(clave)}")
print(f"export PGDATABASE={shlex.quote(db)}")
PY
)" || { echo "No se pudo interpretar la URL de conexión." >&2; return 1; }
  [ -n "$salida" ] || { echo "La URL de conexión quedó vacía." >&2; return 1; }
  eval "$salida"
}

comprobar_rol() {
  local esperado="$1" atributo="$2" valor_esperado="$3"
  if [ "$PGUSER" != "$esperado" ]; then
    echo "Se esperaba el rol ${esperado}; la URL usa ${PGUSER}." >&2
    exit 1
  fi
  local valor
  valor="$(psql -tAc "SELECT ${atributo} FROM pg_roles WHERE rolname = current_user")"
  if [ "$valor" != "$valor_esperado" ]; then
    echo "El rol ${PGUSER} no tiene ${atributo}=${valor_esperado} (valor: ${valor})." >&2
    exit 1
  fi
}

mkdir -p "${BACKUPS}"
umask 077
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DUMP="${BACKUPS}/traza-${TARGET_ENV}-${STAMP}.dump"

echo "==> Respaldo previo: ${DUMP}"
cargar_url "${RESPALDO_URL}"
[ "$PGDATABASE" = "$BASE_ESPERADA" ] || { echo "El respaldo apunta a ${PGDATABASE}, no a ${BASE_ESPERADA}." >&2; exit 1; }
comprobar_rol "$RESPALDO_ROL" rolbypassrls t

pg_dump -Fc -f "${DUMP}"
chmod 600 "${DUMP}"
pg_restore --list "${DUMP}" >/dev/null
echo "Respaldo verificado con pg_restore --list"

echo "==> Restauración de prueba en una base temporal"
if [ ! -x /usr/local/sbin/traza-restaurar-prueba ]; then
  echo "Falta /usr/local/sbin/traza-restaurar-prueba. Instálalo con deploy/postgres/instalar.sh." >&2
  exit 1
fi
if ! sudo -n /usr/local/sbin/traza-restaurar-prueba "${DUMP}"; then
  echo "La restauración de prueba falló; no se aplican migraciones." >&2
  exit 1
fi

echo "==> Cifrado del respaldo"
if ! command -v age >/dev/null 2>&1; then
  echo "age no está instalado; el respaldo no se puede cifrar." >&2
  exit 1
fi
age -r "${TRAZA_RESPALDO_PUBLICA}" -o "${DUMP}.age" "${DUMP}"
chmod 600 "${DUMP}.age"
cp -f "${DUMP}.age" "${BACKUPS}/ultimo-${TARGET_ENV}.dump.age"
echo "Respaldo cifrado: ${DUMP}.age"

if [ -n "${TRAZA_RESPALDO_DESTINO:-}" ]; then
  if ! command -v rclone >/dev/null 2>&1; then
    echo "TRAZA_RESPALDO_DESTINO está definido pero rclone no está instalado." >&2
    exit 1
  fi
  rclone copy "${DUMP}.age" "${TRAZA_RESPALDO_DESTINO}"
  echo "Respaldo copiado a ${TRAZA_RESPALDO_DESTINO}"
fi

# El volcado plano es temporal. El respaldo que se conserva es el cifrado; el
# CD además lo publica como artefacto fuera de la VPS.
if [ "${TRAZA_CONSERVAR_VOLCADO_PLANO:-0}" = "1" ]; then
  echo "Se conserva el volcado plano por solicitud (TRAZA_CONSERVAR_VOLCADO_PLANO=1)."
else
  rm -f -- "${DUMP}"
  echo "Se retira el volcado plano temporal; queda ${DUMP}.age."
fi

if [ ! -x "${VENV}/bin/python" ]; then
  echo "==> Creando venv"
  python3 -m venv "${VENV}"
  "${VENV}/bin/pip" install --upgrade pip
fi
"${VENV}/bin/pip" install -r "${SRC}/requirements.txt" >/dev/null

echo "==> Comprobando el administrador de migraciones"
cargar_url "${ADMIN_URL}"
[ "$PGDATABASE" = "$BASE_ESPERADA" ] || { echo "El administrador apunta a ${PGDATABASE}, no a ${BASE_ESPERADA}." >&2; exit 1; }
if [ "${TRAZA_PERMITIR_SUPERUSUARIO:-0}" != "1" ]; then
  comprobar_rol "$ADMIN_ROL" rolsuper f
fi

echo "==> Aplicando migraciones"
cd "${SRC}"
TRAZA_ADMIN_DATABASE_URL="${ADMIN_URL}" "${VENV}/bin/python" -m app.nucleo.migrar
TRAZA_ADMIN_DATABASE_URL="${ADMIN_URL}" "${VENV}/bin/python" -m app.nucleo.migrar --estado | tail -20

echo "==> Permisos del rol de respaldo"
psql -v ON_ERROR_STOP=1 <<SQL
GRANT USAGE ON SCHEMA traza TO "${RESPALDO_ROL}";
GRANT SELECT ON ALL TABLES IN SCHEMA traza TO "${RESPALDO_ROL}";
GRANT SELECT, USAGE ON ALL SEQUENCES IN SCHEMA traza TO "${RESPALDO_ROL}";
SQL

echo "==> Migraciones aplicadas en ${TARGET_ENV}"
