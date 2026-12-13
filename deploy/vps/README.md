# VPS: TLS de origen, firewall y despliegue

Este directorio contiene el wrapper de despliegue y el script de firewall del
issue #11. El certificado de origen lo genera y lo instala quien administra
Cloudflare y la VPS: no viaja en el repositorio ni en el CD.

## 1. Certificado de origen

1. En Cloudflare, genera un **Origin CA Certificate** que cubra
   `api.arkoiot.com` y `hackathon.arkoiot.com`. El certificado admite varios
   nombres y comodines de un solo nivel.
2. Guárdalo en la VPS, fuera del repositorio:

   ```bash
   sudo install -d -m 700 -o root -g root /etc/nginx/tls
   sudo install -m 600 -o root -g root origin.pem /etc/nginx/tls/origin.crt
   sudo install -m 600 -o root -g root origin.key /etc/nginx/tls/origin.key
   ```

3. Verifica que la llave corresponde al certificado y que no está vencido:

   ```bash
   sudo openssl x509 -in /etc/nginx/tls/origin.crt -noout -subject -enddate
   sudo openssl pkey -in /etc/nginx/tls/origin.key -pubout | sha256sum
   sudo openssl x509 -in /etc/nginx/tls/origin.crt -noout -pubkey | sha256sum
   ```

4. Anota la fecha de vencimiento en el calendario de operación. Cloudflare no
   envía avisos de vencimiento.

## 2. Variables del GitHub Environment

Ambos entornos comparten el host de la API (`api.arkoiot.com`); Nginx elige
staging o production por el `Origin` de la interfaz. El certificado debe cubrir
`api.arkoiot.com` y `hackathon.arkoiot.com`.

| Variable | production | staging |
|---|---|---|
| `NGINX_SERVER_NAME` | `api.arkoiot.com,hackathon.arkoiot.com` | `api.arkoiot.com,hackathon.arkoiot.com` |
| `NGINX_LISTEN_PORT` | `443` | `443` |
| `TLS_CERT_PATH` | `/etc/nginx/tls/origin.crt` | `/etc/nginx/tls/origin.crt` |
| `TLS_KEY_PATH` | `/etc/nginx/tls/origin.key` | `/etc/nginx/tls/origin.key` |

No uses `staging.transparencia-1ih.pages.dev` como host de la API: ese host lo
sirve Cloudflare Pages. Staging se selecciona por su `Origin`.

Cloudflare debe quedar en modo **Full (strict)** para ambos hosts. Un registro
sin proxy no confía en el certificado de origen y además queda fuera del
firewall.

> **Salvedad:** mientras el certificado sea autofirmado (solo para validar el
> pipeline), **no actives Full (strict)**: Cloudflare lo rechaza. Full (strict)
> solo se activa con el Origin CA Certificate real. Hasta entonces, deja el
> tráfico externo en el sitio legado de 8000.

## 3. Firewall

El script descarga los rangos publicados por Cloudflare, valida que sean CIDR y
solo entonces reemplaza las reglas del 443. Cierra 80, 8000 y 5432, y conserva
SSH.

```bash
# Ver qué haría, sin tocar el firewall
sudo TRAZA_FIREWALL_SIMULAR=1 bash deploy/vps/actualizar-firewall-cloudflare.sh

# Aplicar (ufw debe estar activo y SSH permitido)
sudo bash deploy/vps/actualizar-firewall-cloudflare.sh
```

El firewall de Hetzner Cloud se ajusta en su panel con la misma lista: 22/443
desde los rangos de Cloudflare, y 80, 8000 y 5432 cerrados. El script no usa la
API de Hetzner.

Después de aplicarlo, comprueba desde fuera de Cloudflare que 80, 8000 y 5432 no
responden, y que el 443 no completa la conexión desde una IP que no sea de
Cloudflare.

> **Transición:** el wrapper conserva el sitio histórico de 8000 hasta que ambos
> entornos ya sirven TLS. Aplica el firewall y retira el sitio viejo solo después
> de desplegar production y staging:
>
> ```bash
> sudo /usr/local/sbin/transparencia-deploy --retirar-legado
> ```

## 4. Wrapper de despliegue

El CD exige la versión 2 del wrapper (`transparencia-deploy --version`). Para
instalarla en una VPS existente:

```bash
sudo install -m 755 -o root -g root \
  deploy/vps/transparencia-deploy.sh /usr/local/sbin/transparencia-deploy
sudo install -m 755 -o root -g root \
  deploy/vps/actualizar-firewall-cloudflare.sh /usr/local/sbin/transparencia-firewall
```

En una VPS nueva, `bootstrap-vps.sh` instala ambos y crea `/etc/nginx/tls`.
Aplica el firewall solo con `TRAZA_APLICAR_FIREWALL=1`; en una VPS en transición
deja el 8000 abierto hasta que ambos entornos sirvan TLS.

El wrapper escribe un solo site TLS en
`/etc/nginx/sites-available/transparencia-api-tls.conf`, con el `map $http_origin`
que envía staging al 5001 y el resto al 3001, exige un certificado vigente que
cubra el host y valida `nginx -t` antes de reiniciar la API. El sitio por defecto
responde 444 a cualquier otro host.

Si usas un túnel de Cloudflare (`cloudflared`) en vez de un registro proxy
directo, apunta el origen del túnel a `https://127.0.0.1:443` con
`noTLSVerify: true` o con el nombre de origen configurado. En ese caso el túnel
ya cifra el tramo; el firewall puede dejar el 443 cerrado a Internet y aun así
el wrapper y el certificado siguen siendo válidos para el túnel.

## 5. Secrets de la API

El CD exige estos secrets del Environment, distintos entre staging y production:

- `DATABASE_URL`
- `TRAZA_SEUDONIMO_LLAVE_V1`
- `TRAZA_CIFRADO_LLAVE_V1`
- `TRAZA_INDICE_CIEGO_LLAVE_V1`
- `TRAZA_SESION_LLAVE_V1`

La credencial de migraciones (`TRAZA_ADMIN_DATABASE_URL`) y la de respaldo
(`TRAZA_RESPALDO_DATABASE_URL`) las usa el CD de la base, no `appsettings.json`.
Si una de esas claves llega como variable o por `APPSETTINGS_OVERRIDES`, el CD
falla con el nombre de la ruta, nunca con el valor.

## 6. Verificación

```bash
# Certificado presentado por el origen (desde la VPS o desde Cloudflare)
openssl s_client -connect 127.0.0.1:443 -servername api.arkoiot.com </dev/null 2>/dev/null \
  | openssl x509 -noout -subject -enddate

# La API responde por HTTPS a través de Cloudflare (staging con Origin)
curl -fsS https://api.arkoiot.com/api/health
curl -fsS -H "Origin: https://staging.transparencia-1ih.pages.dev" https://api.arkoiot.com/api/health

# El puerto viejo ya no escucha
ss -ltnp | grep -E ':(80|8000|5432)\b' || true
```
