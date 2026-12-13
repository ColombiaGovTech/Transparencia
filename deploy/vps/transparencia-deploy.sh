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
APP_DIR="${APP_ROOT}/src"
VENV="${APP_ROOT}/venv"
APPSETTINGS="${APP_ROOT}/appsettings.json"
SERVICE="transparencia-api-${ENV}"

if [ ! -f "${APP_DIR}/app/main.py" ]; then
  echo "No existe ${APP_DIR}/app/main.py. Despliega el código antes de instalar el servicio." >&2
  exit 1
fi

if [ ! -x "${VENV}/bin/uvicorn" ]; then
  echo "No existe ${VENV}/bin/uvicorn. Instala el venv con pip install -r requirements.txt." >&2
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
Environment=PYTHONUNBUFFERED=1
Environment=PORT=${PORT}
Environment=APPSETTINGS_PATH=${APPSETTINGS}
ExecStart=${VENV}/bin/uvicorn app.main:app --host 127.0.0.1 --port ${PORT}
Restart=always
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true

[Install]
WantedBy=multi-user.target
EOF

NGINX_CONF="/etc/nginx/sites-available/transparencia-api.conf"

cat > "$NGINX_CONF" <<EOF
# Enruta según el Origin de la UI:
#   staging  -> 127.0.0.1:5001
#   resto    -> 127.0.0.1:3001 (production)
map \$http_origin \$transparencia_api_upstream {
    default                                       http://127.0.0.1:3001;
    "https://hackathon.arkoiot.com"               http://127.0.0.1:3001;
    "https://transparencia-1ih.pages.dev"         http://127.0.0.1:3001;
    "https://staging.transparencia-1ih.pages.dev" http://127.0.0.1:5001;
    "http://localhost:5173"                       http://127.0.0.1:3001;
}

server {
    listen ${LISTEN_PORT};
    listen [::]:${LISTEN_PORT};
    server_name ${SERVER_NAMES};

    gzip on;
    gzip_min_length 1024;
    gzip_types text/plain text/css application/json application/javascript text/javascript application/xml;

    location / {
        proxy_pass \$transparencia_api_upstream;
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

ln -sf "$NGINX_CONF" "/etc/nginx/sites-enabled/transparencia-api.conf"

# Eliminar las configuraciones antiguas por ambiente para no duplicar
# server blocks escuchando en el mismo puerto.
rm -f /etc/nginx/sites-enabled/transparencia-api-staging.conf \
      /etc/nginx/sites-enabled/transparencia-api-production.conf \
      /etc/nginx/sites-available/transparencia-api-staging.conf \
      /etc/nginx/sites-available/transparencia-api-production.conf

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
