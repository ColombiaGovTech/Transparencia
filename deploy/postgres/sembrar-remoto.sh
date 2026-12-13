#!/usr/bin/env bash
# Carga la semilla ficticia en la base del entorno desde el CD. Es idempotente:
# las filas que ya existen no se duplican y las cuentas ficticias solo se crean
# en local, test y staging. Production no recibe cuentas de prueba.
#
# Se ejecuta en la VPS. El CD define TARGET_ENV y SRC_DIR y, antes de este
# script, lee por la entrada estándar:
#   ADMIN_URL
#
# Requiere que la API del entorno ya se haya desplegado: la semilla calcula los
# seudónimos y los hashes con las llaves de /opt/transparencia-api-<entorno>/appsettings.json.
set -euo pipefail

: "${TARGET_ENV:?Falta TARGET_ENV}"
: "${ADMIN_URL:?Falta ADMIN_URL}"

ROOT="/opt/transparencia-api-${TARGET_ENV}"
SRC="${SRC_DIR:-${ROOT}/migraciones/latest}"
VENV="${ROOT}/venv"
APPSETTINGS="${ROOT}/appsettings.json"
BASE_ESPERADA="traza_${TARGET_ENV}"

if [ ! -f "${SRC}/app/main.py" ]; then
  echo "No existe ${SRC}/app/main.py. Sube el código antes de sembrar." >&2
  exit 1
fi
if [ ! -f "${APPSETTINGS}" ]; then
  echo "No existe ${APPSETTINGS}. Despliega la API de ${TARGET_ENV} antes de sembrar: la semilla necesita sus llaves." >&2
  exit 1
fi

# La URL del administrador debe apuntar a la base y al rol del entorno.
IDENTIDAD="$(URL="${ADMIN_URL}" python3 - <<'PY'
import os
import urllib.parse

url = urllib.parse.urlsplit(os.environ["URL"])
if url.scheme not in ("postgresql", "postgres"):
    raise SystemExit("La URL debe empezar por postgresql://")
usuario = urllib.parse.unquote(url.username or "")
base = (url.path or "").lstrip("/")
if not usuario or not base:
    raise SystemExit("La URL no incluye usuario y base de datos")
print(f"{usuario}\t{base}")
PY
)" || { echo "No se pudo interpretar la URL del administrador." >&2; exit 1; }
ROL="${IDENTIDAD%%$'\t'*}"
BASE="${IDENTIDAD#*$'\t'}"
[ "${BASE}" = "${BASE_ESPERADA}" ] || {
  echo "La URL apunta a ${BASE}, no a ${BASE_ESPERADA}." >&2
  exit 1
}
[ "${ROL}" = "traza_admin_${TARGET_ENV}" ] || {
  echo "La URL usa el rol ${ROL}, no traza_admin_${TARGET_ENV}." >&2
  exit 1
}

if [ ! -x "${VENV}/bin/python" ]; then
  echo "==> Creando venv"
  python3 -m venv "${VENV}"
  "${VENV}/bin/pip" install --upgrade pip
fi
"${VENV}/bin/pip" install -r "${SRC}/requirements.txt" >/dev/null

echo "==> Cargando semilla ficticia en ${BASE} (entorno ${TARGET_ENV})"
cd "${SRC}"
APPSETTINGS_PATH="${APPSETTINGS}" TRAZA_ADMIN_DATABASE_URL="${ADMIN_URL}" \
  "${VENV}/bin/python" -m app.nucleo.datos.semilla

echo "==> Semilla cargada en ${TARGET_ENV}"
