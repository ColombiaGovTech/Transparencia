#!/usr/bin/env bash
# Instalado en el VPS como /usr/local/sbin/transparencia-deploy (root:root 0755).
#
# Uso:
#   transparencia-deploy <staging|production> [server_name[,server_name]] [listen_port]
#
# Crea/actualiza la unidad systemd y el site de nginx para el ambiente,
# valida nginx y reinicia el servicio. Lo ejecuta el usuario de despliegue
# mediante una regla sudoers acotada a este script.
set -euo pipefail

ENV="${1:-}"
DOMAIN="${2:-_}"
LISTEN_PORT="${3:-8000}"
DEPLOY_USER="${DEPLOY_USER:-hackathon}"

case "$ENV" in
  production) PORT=3001 ;;
  staging) PORT=5001 ;;
  *)
    echo "Uso: $0 <staging|production> [server_name[,server_name]] [listen_port]" >&2
    exit 2
    ;;
esac

[ -n "$DOMAIN" ] || DOMAIN="_"
SERVER_NAMES=""
IFS=',' read -r -a DOMAIN_LIST <<< "$DOMAIN"
for name in "${DOMAIN_LIST[@]}"; do
  name="$(echo "$name" | tr -d '[:space:]')"
  [ -n "$name" ] || continue
  if ! [[ "$name" =~ ^[A-Za-z0-9._*-]+$ ]]; then
    echo "Dominio inválido: $name" >&2
    exit 2
  fi
  SERVER_NAMES+="${name} "
done
SERVER_NAMES="${SERVER_NAMES% }"
[ -n "$SERVER_NAMES" ] || SERVER_NAMES="_"

if ! [[ "$LISTEN_PORT" =~ ^[0-9]+$ ]] || [ "$LISTEN_PORT" -lt 1 ] || [ "$LISTEN_PORT" -gt 65535 ]; then
  echo "Puerto inválido: $LISTEN_PORT" >&2
  exit 2
fi

APP_ROOT="/opt/transparencia-api-${ENV}"
APP_DIR="${APP_ROOT}/server"
APPSETTINGS="${APP_ROOT}/appsettings.json"
SERVICE="transparencia-api-${ENV}"

if [ ! -f "${APP_DIR}/server.js" ]; then
  echo "No existe ${APP_DIR}/server.js. Despliega el código antes de instalar el servicio." >&2
  exit 1
fi

install -d -m 750 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "$APP_ROOT"

if [ -f "${APPSETTINGS}" ]; then
  chown "${DEPLOY_USER}:${DEPLOY_USER}" "${APPSETTINGS}"
  chmod 600 "${APPSETTINGS}"
fi

cat > "/etc/systemd/system/${SERVICE}.service" <<EOF
[Unit]
Description=Transparencia API (${ENV})
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${DEPLOY_USER}
Group=${DEPLOY_USER}
WorkingDirectory=${APP_DIR}
Environment=NODE_ENV=production
Environment=PORT=${PORT}
Environment=HOSTNAME=127.0.0.1
Environment=APPSETTINGS_PATH=${APPSETTINGS}
ExecStart=/usr/bin/node ${APP_DIR}/server.js
Restart=always
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true

[Install]
WantedBy=multi-user.target
EOF

cat > "/etc/nginx/sites-available/${SERVICE}.conf" <<EOF
server {
    listen ${LISTEN_PORT};
    listen [::]:${LISTEN_PORT};
    server_name ${SERVER_NAMES};

    location / {
        proxy_pass http://127.0.0.1:${PORT};
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_read_timeout 60s;
    }
}
EOF

ln -sf "/etc/nginx/sites-available/${SERVICE}.conf" "/etc/nginx/sites-enabled/${SERVICE}.conf"

# Validar nginx antes de tocar los servicios.
nginx -t

systemctl daemon-reload
systemctl enable "${SERVICE}.service" >/dev/null
systemctl restart "${SERVICE}.service"

if ! systemctl is-active --quiet "${SERVICE}.service"; then
  echo "El servicio ${SERVICE} no arrancó. Últimos logs:" >&2
  journalctl -u "${SERVICE}.service" -n 40 --no-pager >&2
  exit 1
fi

systemctl reload nginx
echo "OK: ${SERVICE} escuchando en 127.0.0.1:${PORT}; Nginx en ${LISTEN_PORT} (server_name ${SERVER_NAMES})"
