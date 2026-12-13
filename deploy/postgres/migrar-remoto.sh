#!/usr/bin/env bash
# Se ejecuta en la VPS desde el CD, con TARGET_ENV definido y ADMIN_URL leída de
# la entrada estándar. Hace un respaldo previo, lo verifica y aplica migraciones.
#
# El CD envía este script por SSH así:
#   { echo 'read -r ADMIN_URL'; printf '%s\n' "$ADMIN_URL"; cat migrar-remoto.sh; } \
#     | ssh usuario@host "TARGET_ENV=staging bash -s"
#
# La URL del administrador no viaja en argumentos ni en disco.
set -euo pipefail

: "${TARGET_ENV:?Falta TARGET_ENV}"
: "${ADMIN_URL:?Falta ADMIN_URL}"

ROOT="/opt/transparencia-api-${TARGET_ENV}"
SRC="${ROOT}/src"
VENV="${ROOT}/venv"
BACKUPS="${ROOT}/backups"

if [ ! -f "${SRC}/app/main.py" ]; then
  echo "No existe ${SRC}/app/main.py. Sube el código antes de migrar." >&2
  exit 1
fi

mkdir -p "${BACKUPS}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DUMP="${BACKUPS}/traza-${TARGET_ENV}-${STAMP}.dump"

echo "==> Respaldo previo: ${DUMP}"
# Descompone la URL en variables PG* para que la credencial no aparezca en argv.
eval "$(
  ADMIN_URL="${ADMIN_URL}" python3 - <<'PY'
import os
import shlex
import urllib.parse

url = urllib.parse.urlsplit(os.environ["ADMIN_URL"])
if url.scheme not in ("postgresql", "postgres"):
    raise SystemExit("ADMIN_URL debe empezar por postgresql://")
db = (url.path or "").lstrip("/")
if not db:
    raise SystemExit("ADMIN_URL no incluye base de datos")
print(f"export PGHOST={shlex.quote(url.hostname or '127.0.0.1')}")
print(f"export PGPORT={shlex.quote(str(url.port or 5432))}")
print(f"export PGUSER={shlex.quote(urllib.parse.unquote(url.username or ''))}")
print(f"export PGPASSWORD={shlex.quote(urllib.parse.unquote(url.password or ''))}")
print(f"export PGDATABASE={shlex.quote(db)}")
PY
)"

pg_dump -Fc -f "${DUMP}"
pg_restore --list "${DUMP}" >/dev/null
echo "Respaldo verificado con pg_restore --list"

# Retención local de respaldos previos a migración.
find "${BACKUPS}" -name 'traza-*.dump' -type f -mtime +14 -delete

if [ ! -x "${VENV}/bin/python" ]; then
  echo "==> Creando venv"
  python3 -m venv "${VENV}"
  "${VENV}/bin/pip" install --upgrade pip
fi
"${VENV}/bin/pip" install -r "${SRC}/requirements.txt" >/dev/null

echo "==> Aplicando migraciones"
cd "${SRC}"
TRAZA_ADMIN_DATABASE_URL="${ADMIN_URL}" "${VENV}/bin/python" -m app.nucleo.migrar
TRAZA_ADMIN_DATABASE_URL="${ADMIN_URL}" "${VENV}/bin/python" -m app.nucleo.migrar --estado | tail -20
