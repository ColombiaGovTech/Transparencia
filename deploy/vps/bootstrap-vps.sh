#!/usr/bin/env bash
# Aprovisionamiento inicial del VPS (ejecutar como root una sola vez).
#
#   PUBLIC_KEY="ssh-ed25519 AAAA..." bash bootstrap-vps.sh
#
# Crea el usuario de despliegue, las carpetas /opt, instala Node.js y nginx,
# el script transparencia-deploy y la regla sudoers acotada.
set -euo pipefail

DEPLOY_USER="${DEPLOY_USER:-hackathon}"
PUBLIC_KEY="${PUBLIC_KEY:?Debes definir PUBLIC_KEY con la clave pública de CI}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if ! command -v curl >/dev/null 2>&1; then
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y curl
fi

echo "==> Usuario ${DEPLOY_USER}"
if ! id "$DEPLOY_USER" >/dev/null 2>&1; then
  adduser --disabled-password --gecos "Deploy user" "$DEPLOY_USER"
fi

install -d -m 700 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "/home/${DEPLOY_USER}/.ssh"
printf '%s\n' "$PUBLIC_KEY" > "/home/${DEPLOY_USER}/.ssh/authorized_keys"
chown "$DEPLOY_USER:$DEPLOY_USER" "/home/${DEPLOY_USER}/.ssh/authorized_keys"
chmod 600 "/home/${DEPLOY_USER}/.ssh/authorized_keys"

echo "==> Carpetas /opt"
for env in staging production; do
  install -d -m 750 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "/opt/transparencia-api-${env}"
done

echo "==> Node.js"
if ! command -v node >/dev/null 2>&1; then
  if ! (curl -fsSL https://deb.nodesource.com/setup_24.x | bash - && \
        DEBIAN_FRONTEND=noninteractive apt-get install -y nodejs); then
    echo "NodeSource no disponible; usando nodejs de Ubuntu" >&2
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y nodejs
  fi
fi
node --version

echo "==> nginx"
if ! command -v nginx >/dev/null 2>&1; then
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y nginx
fi
rm -f /etc/nginx/sites-enabled/default
systemctl enable --now nginx

echo "==> Script de despliegue"
install -m 755 -o root -g root "${SCRIPT_DIR}/transparencia-deploy.sh" /usr/local/sbin/transparencia-deploy

echo "==> sudoers"
cat > /etc/sudoers.d/transparencia-deploy <<EOF
${DEPLOY_USER} ALL=(root) NOPASSWD: /usr/local/sbin/transparencia-deploy
EOF
chmod 440 /etc/sudoers.d/transparencia-deploy
visudo -cf /etc/sudoers.d/transparencia-deploy

echo "==> Firewall (si ufw está activo)"
if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then
  ufw allow 80/tcp
  ufw allow 443/tcp
fi

echo "Bootstrap completado para ${DEPLOY_USER}"
echo "Prueba: ssh -i <clave> ${DEPLOY_USER}@<host> 'ls -ld /opt/transparencia-api-*'"
