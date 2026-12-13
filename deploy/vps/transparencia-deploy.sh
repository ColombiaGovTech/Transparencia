#!/usr/bin/env bash
# Instalado en el VPS como /usr/local/sbin/transparencia-deploy (root:root 0755).
#
# Uso:
#   transparencia-deploy <staging|production> [server_name[,server_name]] [listen_port]
#
# Crea/actualiza la unidad systemd de la API, la unidad independiente del trabajador
# (si existe src/app/trabajador.py) y el site de Nginx por nombre de host del entorno,
# valida nginx y reinicia los servicios. Lo ejecuta el usuario de despliegue mediante
# una regla sudoers acotada a este script.
set -euo pipefail

ENV="${1:-}"
DOMAIN="${2:-}"
LISTEN_PORT="${3:-8000}"
DEPLOY_USER="${DEPLOY_USER:-hackathon}"

case "$ENV" in
  production)
    PORT=3001
    DEFAULT_DOMAIN="api.arkoiot.com"
    ;;
  staging)
    PORT=5001
    DEFAULT_DOMAIN="staging-api.arkoiot.com"
    ;;
  *)
    echo "Uso: $0 <staging|production> [server_name[,server_name]] [listen_port]" >&2
    exit 2
    ;;
esac

[ -n "$DOMAIN" ] && [ "$DOMAIN" != "_" ] || DOMAIN="$DEFAULT_DOMAIN"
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
[ -n "$SERVER_NAMES" ] || SERVER_NAMES="$DEFAULT_DOMAIN"

if ! [[ "$LISTEN_PORT" =~ ^[0-9]+$ ]] || [ "$LISTEN_PORT" -lt 1 ] || [ "$LISTEN_PORT" -gt 65535 ]; then
  echo "Puerto inválido: $LISTEN_PORT" >&2
  exit 2
fi

APP_ROOT="/opt/transparencia-api-${ENV}"
APP_DIR="${APP_ROOT}/src"
VENV="${APP_ROOT}/venv"
APPSETTINGS="${APP_ROOT}/appsettings.json"
SERVICE="transparencia-api-${ENV}"
WORKER_SERVICE="transparencia-worker-${ENV}"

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

# Unidad independiente del proceso trabajador (#49): detener una no detiene la otra.
WORKER_INSTALLED="false"
if [ -f "${APP_DIR}/app/trabajador.py" ]; then
  cat > "/etc/systemd/system/${WORKER_SERVICE}.service" <<EOF
[Unit]
Description=Transparencia Worker (${ENV})
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${DEPLOY_USER}
Group=${DEPLOY_USER}
WorkingDirectory=${APP_DIR}
Environment=PYTHONUNBUFFERED=1
Environment=APPSETTINGS_PATH=${APPSETTINGS}
ExecStart=${VENV}/bin/python -m app.trabajador
Restart=always
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true

[Install]
WantedBy=multi-user.target
EOF
  WORKER_INSTALLED="true"
else
  echo "Aviso: no existe ${APP_DIR}/app/trabajador.py; se omite ${WORKER_SERVICE}."
fi

# Zona compartida de límite de conexiones concurrentes por IP (#43).
cat > "/etc/nginx/conf.d/traza-limites.conf" <<'EOF'
limit_conn_zone $binary_remote_addr zone=traza_conn:10m;
EOF

NGINX_CONF="/etc/nginx/sites-available/transparencia-api-${ENV}.conf"

cat > "$NGINX_CONF" <<EOF
# Sitio Nginx por nombre de host para ${ENV} (#49, ADR 0010, ADR 0012).
# Sin enrutamiento por Origin: cada entorno tiene su propio server_name.
server {
    listen ${LISTEN_PORT};
    listen [::]:${LISTEN_PORT};
    server_name ${SERVER_NAMES};

    limit_conn traza_conn 40;

    gzip on;
    gzip_min_length 1024;
    gzip_types text/plain text/css application/json application/javascript text/javascript application/xml;

    # La interfaz estática vive en Cloudflare Pages (ADR 0012).
    location = / {
        default_type application/json;
        add_header Cache-Control "no-store" always;
        return 200 '{"servicio":"traza-api","entorno":"${ENV}","interfaz":"Cloudflare Pages (ADR 0012)","salud":"/api/health"}';
    }

    # Conserva el prefijo /api y soporta SSE sin buffering (ADR 0010).
    location /api {
        proxy_pass http://127.0.0.1:${PORT};
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_set_header Connection "";
        proxy_buffering off;
        proxy_read_timeout 90s;
    }

    location / {
        return 404;
    }
}
EOF

ln -sf "$NGINX_CONF" "/etc/nginx/sites-enabled/transparencia-api-${ENV}.conf"

# Retirar el archivo único antiguo basado en Origin para no duplicar server blocks.
rm -f /etc/nginx/sites-enabled/transparencia-api.conf \
      /etc/nginx/sites-available/transparencia-api.conf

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

if [ "$WORKER_INSTALLED" = "true" ]; then
  systemctl enable "${WORKER_SERVICE}.service" >/dev/null
  systemctl restart "${WORKER_SERVICE}.service"
  if ! systemctl is-active --quiet "${WORKER_SERVICE}.service"; then
    echo "El servicio ${WORKER_SERVICE} no arrancó. Últimos logs:" >&2
    journalctl -u "${WORKER_SERVICE}.service" -n 40 --no-pager >&2
    exit 1
  fi
fi

systemctl reload nginx
echo "OK: ${SERVICE} en 127.0.0.1:${PORT}; worker=${WORKER_INSTALLED}; Nginx en ${LISTEN_PORT} (server_name ${SERVER_NAMES})"
