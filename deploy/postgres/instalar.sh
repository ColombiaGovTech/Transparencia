#!/usr/bin/env bash
# Instala PostgreSQL 18 con PostGIS 3.7 desde PGDG (Ubuntu 24.04/26.04 arm64)
# y lo deja escuchando solo en localhost.
#
# Uso (root, una sola vez):
#   sudo bash deploy/postgres/instalar.sh
#
# Si el paquete no existe para esta versión de Ubuntu o arquitectura, el script
# se detiene antes de crear bases (CL-7 del issue 10).
set -euo pipefail

PG_MAJOR="${PG_MAJOR:-18}"
PG_CODENAME="$(. /etc/os-release && echo "${VERSION_CODENAME:-}")"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ "$(id -u)" -ne 0 ]; then
  echo "Ejecuta este script como root." >&2
  exit 1
fi

echo "==> Capacidad disponible antes de instalar (CA-19)"
free -m | awk '/Mem:/{printf "memoria total: %s MB\n", $2}'
free -m | awk '/Mem:/{printf "memoria disponible: %s MB\n", $7}'
df -h / | awk 'NR==2{printf "disco libre: %s\n", $4}'

if ! command -v curl >/dev/null 2>&1; then
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y curl ca-certificates gnupg
fi

echo "==> Repositorio PGDG (${PG_CODENAME})"
install -d /usr/share/postgresql-common/pgdg
curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc \
  -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc
echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt ${PG_CODENAME}-pgdg main" \
  > /etc/apt/sources.list.d/pgdg.list

apt-get update

if ! apt-cache show "postgresql-${PG_MAJOR}" >/dev/null 2>&1; then
  echo "No existe postgresql-${PG_MAJOR} para ${PG_CODENAME} en PGDG." >&2
  echo "Revisa CL-7: elige la versión mayor anterior que sí exista." >&2
  exit 1
fi

echo "==> Instalando PostgreSQL ${PG_MAJOR} + PostGIS"
DEBIAN_FRONTEND=noninteractive apt-get install -y \
  "postgresql-${PG_MAJOR}" "postgresql-${PG_MAJOR}-postgis-3" "postgresql-client-${PG_MAJOR}" age

echo "==> Configuración de escucha y registros"
pg_conftool "${PG_MAJOR}" main set listen_addresses localhost
pg_conftool "${PG_MAJOR}" main set password_encryption scram-sha-256
pg_conftool "${PG_MAJOR}" main set log_statement none
pg_conftool "${PG_MAJOR}" main set log_parameter_max_length 0
pg_conftool "${PG_MAJOR}" main set log_parameter_max_length_on_error 0

HBA="/etc/postgresql/${PG_MAJOR}/main/pg_hba.conf"
if ! grep -q "host all all 127.0.0.1/32 scram-sha-256" "$HBA"; then
  printf '\nhost all all 127.0.0.1/32 scram-sha-256\nhost all all ::1/128 scram-sha-256\n' >> "$HBA"
fi

systemctl enable --now postgresql
systemctl restart postgresql

echo "==> Verificador de restauración de respaldos"
install -m 755 "${SCRIPT_DIR}/restaurar-prueba.sh" /usr/local/sbin/traza-restaurar-prueba
TRAZA_SSH_USER="${TRAZA_SSH_USER:-hackathon}"
cat > /etc/sudoers.d/traza-restaurar-prueba <<EOF
${TRAZA_SSH_USER} ALL=(root) NOPASSWD: /usr/local/sbin/traza-restaurar-prueba *
EOF
chmod 440 /etc/sudoers.d/traza-restaurar-prueba
visudo -cf /etc/sudoers.d/traza-restaurar-prueba

echo "==> Versiones instaladas"
sudo -u postgres psql -tAc "SELECT version();"
sudo -u postgres psql -tAc "SELECT default_version FROM pg_available_extensions WHERE name = 'postgis';"
echo "PostgreSQL ${PG_MAJOR} listo. Siguiente: deploy/postgres/provision.sh <staging|production>"
