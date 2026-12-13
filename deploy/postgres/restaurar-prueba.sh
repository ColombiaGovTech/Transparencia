#!/usr/bin/env bash
# Restaura un respaldo de TRAZA en una base temporal y la descarta. Lo ejecuta el
# CD como root (regla de sudoers limitada a este script) para comprobar que el
# volcado sirve, no solo que pg_restore puede listarlo.
#
# No toca staging ni production: crea traza_restore_<marca>, restaura con
# --no-owner --no-privileges y la suelta al terminar. Solo acepta volcados de los
# directorios de respaldo de los dos entornos.
set -euo pipefail

DUMP="${1:-}"
case "$DUMP" in
  /opt/transparencia-api-staging/backups/traza-staging-*.dump) ;;
  /opt/transparencia-api-production/backups/traza-production-*.dump) ;;
  *)
    echo "Ruta de respaldo no permitida: ${DUMP}" >&2
    exit 2
    ;;
esac

if [ ! -f "$DUMP" ]; then
  echo "No existe el respaldo: ${DUMP}" >&2
  exit 1
fi

if [ "$(id -u)" -ne 0 ]; then
  echo "Este script se ejecuta como root (sudo)." >&2
  exit 1
fi

TMP="traza_restore_$(date -u +%Y%m%dT%H%M%S)_${RANDOM}"
limpiar() {
  sudo -u postgres dropdb --if-exists --force "$TMP" >/dev/null 2>&1 || true
}
trap limpiar EXIT

sudo -u postgres createdb "$TMP"
# El volcado es 600 del usuario del CD; root lo abre y se lo pasa por stdin a
# pg_restore, que corre como postgres.
sudo -u postgres pg_restore --exit-on-error --no-owner --no-privileges -d "$TMP" < "$DUMP"

MIGRACIONES="$(sudo -u postgres psql -d "$TMP" -tAc "SELECT count(*) FROM traza.migracion_aplicada")"
TABLAS="$(sudo -u postgres psql -d "$TMP" -tAc "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'traza' AND c.relkind = 'r'")"

if [ "${MIGRACIONES:-0}" -lt 1 ] || [ "${TABLAS:-0}" -lt 1 ]; then
  echo "La restauración no trajo migraciones ni tablas (${MIGRACIONES}/${TABLAS})." >&2
  exit 1
fi

echo "Restauración de prueba OK: ${MIGRACIONES} migraciones y ${TABLAS} tablas"
