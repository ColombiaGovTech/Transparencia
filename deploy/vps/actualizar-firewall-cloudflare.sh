#!/usr/bin/env bash
# Actualiza el firewall de la VPS para que el 443 solo acepte Cloudflare y los
# puertos 80, 8000 y 5432 queden cerrados. Se ejecuta como root:
#
#   sudo bash deploy/vps/actualizar-firewall-cloudflare.sh
#
# Con TRAZA_FIREWALL_SIMULAR=1 descarga y valida los rangos, imprime las reglas
# que aplicaría y no toca el firewall.
#
# Requiere ufw activo. No lo activa: si está inactivo, se configura primero el
# acceso SSH y se activa a mano. El firewall de Hetzner Cloud se ajusta en su
# panel con la misma lista; este script no usa la API de Hetzner.
set -euo pipefail

SIMULAR="${TRAZA_FIREWALL_SIMULAR:-0}"
PUERTOS_A_CERRAR="80 443 8000 5432"

if [ "$(id -u)" -ne 0 ]; then
  echo "Ejecuta este script como root (sudo)." >&2
  exit 1
fi
if ! command -v ufw >/dev/null 2>&1; then
  echo "ufw no está instalado. Instálalo antes de aplicar las reglas." >&2
  exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
  echo "Falta python3 para validar los rangos de Cloudflare." >&2
  exit 1
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "==> Descargando rangos publicados por Cloudflare"
curl -fsSL --max-time 20 https://www.cloudflare.com/ips-v4 -o "${TMP}/v4"
curl -fsSL --max-time 20 https://www.cloudflare.com/ips-v6 -o "${TMP}/v6"

# Si la descarga o la validación fallan, se sale antes de tocar nada.
python3 - "${TMP}/v4" "${TMP}/v6" <<'PY'
import ipaddress
import sys

for ruta, version in ((sys.argv[1], 4), (sys.argv[2], 6)):
    with open(ruta, encoding="utf-8") as archivo:
        rangos = [linea.strip() for linea in archivo if linea.strip()]
    if not rangos:
        raise SystemExit(f"{ruta}: la publicación de Cloudflare llegó vacía")
    for rango in rangos:
        red = ipaddress.ip_network(rango, strict=False)
        if red.version != version:
            raise SystemExit(f"{ruta}: {rango} no es IPv{version}")
print("Rangos de Cloudflare válidos")
PY

mapfile -t RANGOS_V4 < "${TMP}/v4"
mapfile -t RANGOS_V6 < "${TMP}/v6"

if [ "$SIMULAR" = "1" ]; then
  echo "==> Simulación: no se modifica el firewall"
  echo "Se cerrarían las reglas de los puertos ${PUERTOS_A_CERRAR} y se permitiría 443 solo desde:"
  for rango in "${RANGOS_V4[@]}" "${RANGOS_V6[@]}"; do
    echo "  ${rango}"
  done
  exit 0
fi

if ! ufw status | grep -q "Status: active"; then
  echo "ufw está inactivo. Configura el acceso SSH y actívalo antes de ejecutar este script." >&2
  exit 1
fi

# El acceso SSH se asegura antes de borrar reglas para no quedar fuera del VPS.
ufw allow 22/tcp >/dev/null

echo "==> Retirando reglas de 80, 443, 8000 y 5432"
declare -a NUMEROS=()
while IFS= read -r linea; do
  if [[ "$linea" =~ ^\[\ *([0-9]+)\]\ +(.+)$ ]]; then
    numero="${BASH_REMATCH[1]}"
    regla="${BASH_REMATCH[2]}"
    for puerto in $PUERTOS_A_CERRAR; do
      if [[ "$regla" =~ (^|[[:space:]])${puerto}/tcp([[:space:]]|$) ]]; then
        NUMEROS+=("$numero")
        break
      fi
    done
  fi
done < <(LC_ALL=C ufw status numbered)

for ((i=${#NUMEROS[@]}-1; i>=0; i--)); do
  LC_ALL=C ufw --force delete "${NUMEROS[$i]}" >/dev/null
done

echo "==> Permitiendo 443 solo desde Cloudflare"
for rango in "${RANGOS_V4[@]}" "${RANGOS_V6[@]}"; do
  ufw allow from "$rango" to any port 443 proto tcp >/dev/null
done

ufw default deny incoming >/dev/null
ufw default allow outgoing >/dev/null
ufw --force enable >/dev/null
ufw reload >/dev/null

echo "Firewall actualizado: ${#RANGOS_V4[@]} rangos IPv4 y ${#RANGOS_V6[@]} IPv6; 443 solo Cloudflare."
echo "Comprueba desde fuera: el 80, 8000 y 5432 no responden y el 443 no responde fuera de Cloudflare."
