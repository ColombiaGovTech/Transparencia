#!/usr/bin/env bash
# Instalado en la VPS como /usr/local/sbin/transparencia-deploy (root:root 0755).
#
# Uso:
#   transparencia-deploy <staging|production> <server_name[,server_name]> [listen_port] [cert] [key]
#   transparencia-deploy --version
#   transparencia-deploy --retirar-legado
#
# Crea/actualiza la unidad systemd y el site TLS de Nginx para el ambiente,
# valida el certificado y la configuración de Nginx, y solo entonces reinicia la
# API y recarga Nginx. El sitio histórico de 8000 se conserva hasta que se
# ejecuta `--retirar-legado`, para no cortar el otro entorno durante la
# transición. Lo ejecuta el usuario de despliegue mediante una regla sudoers
# acotada a este script.
set -euo pipefail

ENV="${1:-}"
DOMAIN="${2:-}"
LISTEN_PORT="${3:-443}"
TLS_CERT="${4:-${TLS_CERT_PATH:-/etc/nginx/tls/origin.crt}}"
TLS_KEY="${5:-${TLS_KEY_PATH:-/etc/nginx/tls/origin.key}}"
DEPLOY_USER="${DEPLOY_USER:-hackathon}"

if [ "$ENV" = "--version" ]; then
  echo "2"
  exit 0
fi
if [ "$ENV" = "--retirar-legado" ]; then
  rm -f /etc/nginx/sites-enabled/transparencia-api.conf \
        /etc/nginx/sites-available/transparencia-api.conf
  nginx -t
  systemctl reload nginx
  echo "Sitio histórico de 8000 retirado; Nginx recargado."
  exit 0
fi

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
    echo "Uso: $0 <staging|production> <server_name[,server_name]> [listen_port] [cert] [key]" >&2
    exit 2
    ;;
esac

if [ -z "$DOMAIN" ] || [ "$DOMAIN" = "_" ]; then
  echo "Falta NGINX_SERVER_NAME para ${ENV}." >&2
  exit 2
fi
if ! [[ "$TLS_CERT" =~ ^/[A-Za-z0-9._/-]+$ ]] || ! [[ "$TLS_KEY" =~ ^/[A-Za-z0-9._/-]+$ ]]; then
  echo "Ruta de certificado o llave inválida." >&2
  exit 2
fi
if [ ! -r "$TLS_CERT" ] || [ ! -r "$TLS_KEY" ]; then
  echo "No se puede leer el certificado (${TLS_CERT}) o su llave (${TLS_KEY})." >&2
  exit 1
fi
if ! openssl x509 -in "$TLS_CERT" -noout -checkend 0 >/dev/null 2>&1; then
  echo "El certificado de origen está vencido o no es un X.509 válido." >&2
  exit 1
fi

CERT_PUB="$(openssl x509 -in "$TLS_CERT" -noout -pubkey 2>/dev/null | openssl pkey -pubin -outform DER 2>/dev/null | sha256sum | cut -d' ' -f1)"
KEY_PUB="$(openssl pkey -in "$TLS_KEY" -pubout -outform DER 2>/dev/null | sha256sum | cut -d' ' -f1)"
if [ -z "$CERT_PUB" ] || [ "$CERT_PUB" != "$KEY_PUB" ]; then
  echo "La llave privada no corresponde al certificado de origen." >&2
  exit 1
fi

read -r -a DOMAIN_LIST <<< "${DOMAIN//,/ }"
SERVER_NAMES=""
for name in "${DOMAIN_LIST[@]}"; do
  name="$(echo "$name" | tr -d '[:space:]')"
  [ -n "$name" ] || continue
  if ! [[ "$name" =~ ^[A-Za-z0-9*._-]+$ ]]; then
    echo "Dominio inválido: $name" >&2
    exit 2
  fi
  SERVER_NAMES+="${name} "
done
SERVER_NAMES="${SERVER_NAMES% }"
if [ -z "$SERVER_NAMES" ]; then
  echo "NGINX_SERVER_NAME no contiene ningún nombre válido." >&2
  exit 2
fi

if ! [[ "$LISTEN_PORT" =~ ^[0-9]+$ ]] || [ "$LISTEN_PORT" -lt 1 ] || [ "$LISTEN_PORT" -gt 65535 ]; then
  echo "Puerto inválido: $LISTEN_PORT" >&2
  exit 2
fi

# Nombres que cubre el certificado (SAN; si no hay SAN, el CN).
SANS=()
while IFS= read -r san; do
  [ -n "$san" ] && SANS+=("$san")
done < <(
  openssl x509 -in "$TLS_CERT" -noout -ext subjectAltName 2>/dev/null \
    | sed '1d' | tr ',' '\n' | sed -n 's/^[[:space:]]*DNS://p' | tr -d ' '
)
if [ "${#SANS[@]}" -eq 0 ]; then
  CN="$(openssl x509 -in "$TLS_CERT" -noout -subject 2>/dev/null | sed -n 's/.*CN[[:space:]]*=[[:space:]]*//p' | head -1)"
  [ -n "$CN" ] && SANS+=("$CN")
fi

cubre_nombre() {
  local host="$1" san sufijo prefijo
  for san in "${SANS[@]}"; do
    [ "$san" = "$host" ] && return 0
    if [[ "$san" == \*.* ]]; then
      sufijo="${san#\*.}"
      if [[ "$host" == *."$sufijo" ]]; then
        prefijo="${host%."$sufijo"}"
        [[ "$prefijo" != *.* ]] && return 0
      fi
    fi
  done
  return 1
}

for name in "${DOMAIN_LIST[@]}"; do
  name="$(echo "$name" | tr -d '[:space:]')"
  [ -n "$name" ] || continue
  if ! cubre_nombre "$name"; then
    echo "El certificado de origen no cubre ${name}. Nombres del certificado: ${SANS[*]:-ninguno}." >&2
    exit 1
  fi
done

if [ "${TRAZA_DEPLOY_SOLO_VALIDAR:-0}" = "1" ]; then
  echo "Certificado y nombres válidos para ${SERVER_NAMES}"
  exit 0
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

NGINX_AVAILABLE="/etc/nginx/sites-available"
NGINX_ENABLED="/etc/nginx/sites-enabled"
NGINX_CONF_D="/etc/nginx/conf.d"
install -d -m 755 "$NGINX_AVAILABLE" "$NGINX_ENABLED" "$NGINX_CONF_D"

# Un solo site TLS para los dos entornos. El host es el mismo; el `Origin` de
# la UI decide si la petición va a production (3001) o a staging (5001). El
# sitio por defecto cierra la conexión de cualquier otro host.
cat > "${NGINX_CONF_D}/transparencia-origin.conf" <<'EOF'
map $http_origin $transparencia_api_tls_upstream {
    default                                       http://127.0.0.1:3001;
    "https://hackathon.arkoiot.com"               http://127.0.0.1:3001;
    "https://transparencia-1ih.pages.dev"         http://127.0.0.1:3001;
    "https://staging.transparencia-1ih.pages.dev" http://127.0.0.1:5001;
    "http://localhost:5173"                       http://127.0.0.1:3001;
}
EOF

cat > "${NGINX_AVAILABLE}/transparencia-api-tls.conf" <<EOF
server {
    listen ${LISTEN_PORT} ssl http2;
    listen [::]:${LISTEN_PORT} ssl http2;
    server_name ${SERVER_NAMES};

    ssl_certificate ${TLS_CERT};
    ssl_certificate_key ${TLS_KEY};
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_session_cache shared:SSL:10m;
    ssl_session_timeout 10m;
    server_tokens off;

    gzip on;
    gzip_min_length 1024;
    gzip_types text/plain text/css application/json application/javascript text/javascript application/xml;

    location / {
        proxy_pass \$transparencia_api_tls_upstream;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header X-Forwarded-Host \$host;
        proxy_set_header Connection "";
        proxy_buffering off;
        proxy_read_timeout 65s;
    }
}
EOF

cat > "${NGINX_AVAILABLE}/transparencia-default.conf" <<EOF
# Cierra conexiones cuyo Host no sea uno de los nombres de TRAZA. El firewall
# solo deja llegar aquí a Cloudflare, y Cloudflare solo reenvía los hosts con
# proxy activo.
server {
    listen ${LISTEN_PORT} ssl default_server;
    listen [::]:${LISTEN_PORT} ssl default_server;
    server_name _;

    ssl_certificate ${TLS_CERT};
    ssl_certificate_key ${TLS_KEY};
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_session_cache shared:SSL:10m;
    ssl_session_timeout 10m;
    server_tokens off;

    return 444;
}
EOF

ln -sfn "${NGINX_AVAILABLE}/transparencia-api-tls.conf" "${NGINX_ENABLED}/transparencia-api-tls.conf"
ln -sfn "${NGINX_AVAILABLE}/transparencia-default.conf" "${NGINX_ENABLED}/transparencia-default.conf"

# Retira configuraciones por entorno de versiones intermedias, si existen.
rm -f "${NGINX_ENABLED}/transparencia-api-staging.conf" \
      "${NGINX_ENABLED}/transparencia-api-production.conf" \
      "${NGINX_AVAILABLE}/transparencia-api-staging.conf" \
      "${NGINX_AVAILABLE}/transparencia-api-production.conf"

# El sitio histórico de 8000 se conserva durante la transición para no cortar
# el tráfico mientras el otro entorno todavía no sirve TLS. Se retira con
# `transparencia-deploy --retirar-legado` cuando ambos entornos ya están en 443.
rm -f "${NGINX_ENABLED}/default"
if [ "${TRANSPARENCIA_RETIRAR_LEGADO:-0}" = "1" ]; then
  rm -f "${NGINX_ENABLED}/transparencia-api.conf" \
        "${NGINX_AVAILABLE}/transparencia-api.conf"
fi

# Validar certificado, configuración y nombres antes de tocar la API.
nginx -t

systemctl daemon-reload
systemctl enable "${SERVICE}.service" >/dev/null
systemctl restart "${SERVICE}.service"

if ! systemctl is-active --quiet "${SERVICE}.service"; then
  echo "El servicio ${SERVICE} no arrancó. Ultimos logs:" >&2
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
echo "OK: ${SERVICE} en 127.0.0.1:${PORT}; Nginx TLS en ${LISTEN_PORT} para ${SERVER_NAMES}"
