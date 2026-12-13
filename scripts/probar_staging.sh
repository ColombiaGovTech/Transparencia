#!/usr/bin/env bash
# Corre contra staging los pasos de LECTURA del guion de demo (docs/desarrollo/guion-demo.md).
# No escribe nada: solo GET. Usa las personas FICTICIAS de la semilla (src/app/datos_simulados).
#
#   TRAZA_STAGING_URL=https://api.arkoiot.com scripts/probar_staging.sh
#
# Antes de probar nada exige que /api/health diga environment=staging: staging y production
# comparten host y Nginx elige por el Origin de la UI; este script envía el Origin de staging.
# Para otro entorno (por ejemplo la API local) se declara con TRAZA_ENTORNO_ESPERADO=local.
#
# Requiere curl y python3. Sale con 1 si alguna comprobación falla. Una ruta que todavía
# no existe (404) se informa como pendiente con su issue y no cuenta como falla.
# La URL la fija el issue [02] #11; no hay valor por defecto.

set -euo pipefail

BASE="${TRAZA_STAGING_URL:?Defina TRAZA_STAGING_URL con la URL de staging (issue [02] #11).}"
BASE="${BASE%/}"
ENTORNO_ESPERADO="${TRAZA_ENTORNO_ESPERADO:-staging}"
ORIGEN="${TRAZA_ORIGEN:-https://staging.transparencia-1ih.pages.dev}"

# Identificadores de la semilla ficticia (uuid5 estables, ya públicos en el repositorio).
ORG_ALCALDIA="b595d26b-c236-58b1-baf0-af13cb3b461a"
USR_ANALISTA="e0381089-5cca-5a3b-9a1f-aece60b587f6"
USR_ADMIN="68e45615-0412-5f7c-b9fa-0e88e6c0e4e0"
USR_ENTREGADOR="f48cb050-c165-58d8-b2a1-b86f69fffc3b"
ENTREGADOR_ID="45064b0a-66e4-5a88-8e57-60b5dad25ab4"
USR_JUAN="9779a7af-efa4-54cd-bfcc-594ab8a1234c"
BENEFICIARIO_JUAN="36eede0e-dfa0-5005-a749-69069c3c2225"

fallas=0
pendientes=0
simulados=0
CABECERAS="$(mktemp)"
TMP="$(mktemp)"
trap 'rm -f "$TMP" "$CABECERAS"' EXIT

ok()        { printf '  ok         %s\n' "$1"; }
falla()     { printf '  FALLA      %s\n' "$1"; fallas=$((fallas + 1)); }
pendiente() { printf '  pendiente  %s\n' "$1"; pendientes=$((pendientes + 1)); }
# La respuesta dice que la calcula una simulación del módulo (campo "simulado"): informa, no falla.
simulado()  {
  if [[ "$(json 'd.get("simulado") is True')" == True ]]; then
    printf '  simulado   %s (lo reemplaza %s)\n' "$1" "$2"; simulados=$((simulados + 1))
  fi
}

# pedir RUTA [ROL USUARIO]: deja el cuerpo en $TMP y devuelve el código HTTP.
pedir() {
  local ruta="$1" rol="${2:-}" usuario="${3:-}"
  local args=(-sS -o "$TMP" -D "$CABECERAS" -w '%{http_code}' --max-time 20)
  args+=(-H "Origin: $ORIGEN")
  if [[ -n "$rol" ]]; then
    args+=(-H "X-Traza-Rol: $rol" -H "X-Traza-Usuario: $usuario" -H "X-Traza-Organizacion: $ORG_ALCALDIA")
  fi
  curl "${args[@]}" "$BASE$ruta" || echo "000"
}

# json EXPRESION: evalúa una expresión de Python sobre el cuerpo (variable d). Imprime True o False.
json() {
  python3 -I -c "import json,sys; d=json.load(open(sys.argv[1])); print(bool($1))" "$TMP" 2>/dev/null || echo False
}

SIN_SENSIBLES='not any(k in f for f in d["datos"] for k in ("seudonimo_documento","contacto_cifrado","version_llave"))'

echo "Guion de demo, pasos de lectura contra $BASE"

# 0. La API responde y dice su backend.
codigo="$(pedir /api/health)"
if [[ "$codigo" == 200 && "$(json 'd["status"]=="ok"')" == True ]]; then
  ENTORNO="$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1])).get("environment",""))' "$TMP" 2>/dev/null || echo '')"
  BACKEND="$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["datos"]["backend"])' "$TMP" 2>/dev/null || echo '?')"
  if [[ "$ENTORNO" != "$ENTORNO_ESPERADO" ]]; then
    falla "0. /api/health dice environment=$ENTORNO y se esperaba $ENTORNO_ESPERADO"
    echo "Se detiene antes de enviar cabeceras de sesión a un entorno que no es el esperado."; exit 2
  fi
  ok "0. /api/health (environment=$ENTORNO, backend=$BACKEND)"
else
  falla "0. /api/health respondió $codigo"
  echo "Sin API no hay nada más que probar."; exit 1
fi

# Sin sesión no se ve nada.
codigo="$(pedir /api/identidad/beneficiarios)"
[[ "$codigo" == 401 ]] && ok "sin sesión, beneficiarios responde 401" || falla "sin sesión, beneficiarios respondió $codigo (se esperaba 401)"

# ¿Staging corre con la sesión simulada? Si no, los pasos privados esperan al issue [03] #12.
codigo="$(pedir /api/observatorio/zonas entidad "$USR_ANALISTA")"
if [[ "$codigo" == 401 ]]; then
  pendiente "pasos privados: staging no tiene sesión simulada; esperan la sesión real ([03] #12)"
else
  [[ "$codigo" == 200 && "$(json 'len(d["datos"])>0')" == True ]] && ok "zonas de la malla visibles con sesión" || falla "zonas respondió $codigo"

  # 2. Juan ve su perfil, sin columnas sensibles.
  codigo="$(pedir "/api/identidad/beneficiarios/$BENEFICIARIO_JUAN" comerciante "$USR_JUAN")"
  [[ "$codigo" == 200 && "$(json 'not {"seudonimo_documento","contacto_cifrado","version_llave"} & set(d)')" == True ]] \
    && ok "2. Juan ve su perfil sin datos sensibles" || falla "2. perfil de Juan respondió $codigo o expuso columnas sensibles"

  # 3. La entidad lee los registros de ayuda importados, sin columnas sensibles.
  codigo="$(pedir /api/ingesta/registros-ayuda entidad "$USR_ANALISTA")"
  [[ "$codigo" == 200 && "$(json "$SIN_SENSIBLES")" == True ]] && ok "3. registros de ayuda sin columnas sensibles" || falla "3. registros de ayuda respondió $codigo"

  # 4. Jornadas y negocios de la entidad.
  for ruta in /api/entregas/jornadas /api/registro/negocios; do
    codigo="$(pedir "$ruta" entidad "$USR_ANALISTA")"
    [[ "$codigo" == 200 ]] && ok "4. $ruta" || falla "4. $ruta respondió $codigo"
  done

  # 5. El entregador solo ve sus entregas.
  codigo="$(pedir /api/entregas/entregas entregador "$USR_ENTREGADOR")"
  [[ "$codigo" == 200 && "$(json "all(e[\"entregador_id\"]==\"$ENTREGADOR_ID\" for e in d[\"datos\"])")" == True ]] \
    && ok "5. el entregador solo ve sus entregas" || falla "5. lista del entregador respondió $codigo o mostró entregas ajenas"

  # 8. La auditoría de la organización y su cadena (solo administrador).
  codigo="$(pedir /api/auditoria/eventos admin "$USR_ADMIN")"
  [[ "$codigo" == 200 ]] && ok "8. auditoría visible para el administrador" || falla "8. auditoría respondió $codigo"
  codigo="$(pedir /api/auditoria/eventos entidad "$USR_ANALISTA")"
  [[ "$codigo" == 200 && "$(json 'd["total"]==0')" == True ]] && ok "8. un analista no ve la auditoría" || falla "8. un analista vio la auditoría ($codigo)"

  # 4b. Candidatos ordenados por puntaje ([12] #18 y [11] #17).
  JORNADA="$(pedir /api/entregas/jornadas entidad "$USR_ANALISTA" >/dev/null; python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1]))["datos"]; print(d[0]["id"] if d else "")' "$TMP" 2>/dev/null || true)"
  if [[ -n "$JORNADA" ]]; then
    codigo="$(pedir "/api/entregas/jornadas/$JORNADA/candidatos" entidad "$USR_ANALISTA")"
    case "$codigo" in
      200)
        simulado "4b. candidatos de la jornada" "#18 y #17"
        [[ "$(json 'd["total"]==len(d["datos"]) and [c["probabilidad"] for c in d["datos"]]==sorted(c["probabilidad"] for c in d["datos"])')" == True ]] \
          && ok "4b. candidatos ordenados de menor a mayor probabilidad, sin excluir a nadie" \
          || falla "4b. candidatos fuera de orden o con exclusiones"
        [[ "$(json 'all("motivos" in c for c in d["datos"])')" == True ]] \
          && ok "4b. cada candidato trae los motivos de su puntaje" \
          || pendiente "4b. los candidatos no traen los motivos del puntaje (criterio de terminado del MVP; #17 y #18)" ;;
      404|405) pendiente "4b. candidatos de la jornada: ruta aún no existe ([12] #18)" ;;
      *) falla "4b. candidatos respondió $codigo" ;;
    esac
  fi
fi

# 9. Cifras públicas del observatorio: sin sesión, sin datos personales ni coordenadas.
codigo="$(pedir /api/observatorio/cifras)"
case "$codigo" in
  200)
    simulado "9. cifras públicas" "#20"
    if python3 -I -c 'import sys; t=open(sys.argv[1]).read(); sys.exit(any(k in t for k in ("coordinates","beneficiario_id","seudonimo","contacto","usuario_id")))' "$TMP"; then
      ok "9. cifras públicas sin datos personales ni coordenadas"
    else
      falla "9. las cifras públicas exponen datos personales o coordenadas"
    fi
    # ADR 0008: con menos de 5 personas en la zona ninguna cifra sale como número mayor que 0.
    [[ "$(json 'd.get("k")==5 and all(not (isinstance(z.get("personas_registradas"),str) and any(isinstance(v,int) and not isinstance(v,bool) and v>0 for k,v in z.items() if k!="zona_codigo")) for z in d["datos"])')" == True ]] \
      && ok "9. k=5 y ninguna zona con menos de 5 personas publica cifras" \
      || falla "9. el corte publica cifras de una zona con menos de 5 personas o k distinto de 5"
    # ADR 0010: el corte se sirve con caché pública y sin Set-Cookie. Mientras la ruta sea la
    # simulación del módulo, que no lo cumpla queda pendiente del #20; con la real es falla.
    CIFRAS_SIMULADAS="$(json 'd.get("simulado") is True')"
    if grep -qi '^cache-control:.*public' "$CABECERAS" && ! grep -qi '^set-cookie:' "$CABECERAS"; then
      ok "9. cifras con Cache-Control público y sin Set-Cookie"
    elif [[ "$CIFRAS_SIMULADAS" == True ]]; then
      pendiente "9. cifras sin Cache-Control público o con Set-Cookie (ADR 0010; #20)"
    else
      falla "9. cifras sin Cache-Control público o con Set-Cookie (ADR 0010)"
    fi
    # ADR 0010: en staging, la segunda lectura del corte sale de la caché de Cloudflare.
    pedir /api/observatorio/cifras >/dev/null
    estado_cf="$(grep -i '^cf-cache-status:' "$CABECERAS" | tr -d '\r' | awk '{print toupper($2)}' || true)"
    case "$estado_cf" in
      HIT) ok "9. segunda lectura de cifras desde la caché de Cloudflare (HIT)" ;;
      "") pendiente "9. sin CF-Cache-Status: la petición no pasó por Cloudflare" ;;
      *) pendiente "9. CF-Cache-Status=$estado_cf en la segunda lectura (ADR 0010; regla de caché de #22 y #20)" ;;
    esac ;;
  404|405) pendiente "9. cifras públicas: ruta aún no existe ([14] #20)" ;;
  *) falla "9. cifras públicas respondió $codigo" ;;
esac

echo
echo "Resultado: $fallas fallas, $pendientes pendientes, $simulados respuestas simuladas en el módulo."
[[ "$fallas" -eq 0 ]]
