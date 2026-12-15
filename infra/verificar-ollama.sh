#!/usr/bin/env bash
# Verifica que Ollama tiene los modelos y mide latencias de embedding y generación.
# Sirve como evidencia para la Entrega 2 (sección 7) y para fijar IA_TIMEOUT_S (ADR-003).
#
# Uso (desde la raíz del repo, con `docker compose up -d ollama ollama-init` ya hecho):
#   bash infra/verificar-ollama.sh                 # vía contenedor curl en la red de Compose
#   N=10 bash infra/verificar-ollama.sh            # más corridas
#   OLLAMA_HOST_URL=http://127.0.0.1:11434 bash infra/verificar-ollama.sh
#       # desde el host con curl (requiere docker-compose.dev.yml, puerto solo en 127.0.0.1)
#
# Variables: N (corridas, default 5), NUM_PREDICT (tokens de salida, default 120 - ADR-003 b),
#            AIMA_RED (red de Docker, default aima_default).
# Lee de .env solo IA_MODELO_LLM, IA_MODELO_EMB, IA_CPUS e IA_TIMEOUT_S (nunca secretos).
# Usa solo texto sintético; no imprime respuestas del modelo completas.
set -euo pipefail
export MSYS_NO_PATHCONV=1   # Git Bash en Windows: no reescribir rutas

leer_env() {  # leer_env CLAVE -> valor en .env (vacío si no está)
  [ -f .env ] || return 0
  grep -E "^$1=" .env | tail -n1 | cut -d= -f2- | tr -d '\r' || true
}

LLM="${IA_MODELO_LLM:-$(leer_env IA_MODELO_LLM)}"; LLM="${LLM:-qwen2.5:3b-instruct}"
EMB="${IA_MODELO_EMB:-$(leer_env IA_MODELO_EMB)}"; EMB="${EMB:-bge-m3}"
TIMEOUT="${IA_TIMEOUT_S:-$(leer_env IA_TIMEOUT_S)}"; TIMEOUT="${TIMEOUT:-8.5}"
N="${N:-5}"
NUM_PREDICT="${NUM_PREDICT:-120}"
# Mismos hilos que usa la app (ADR-021); sin esto se mediría otra cosa.
CPUS="${IA_CPUS:-$(leer_env IA_CPUS)}"; CPUS="${CPUS:-0}"; HILOS=""
if [ "$CPUS" != "0" ]; then H="${CPUS%%.*}"; [ "$H" = "0" ] && H=1; HILOS=",\"num_thread\":$H"; fi
RED="${AIMA_RED:-aima_default}"
CURL_IMG="curlimages/curl:8.11.1"

# http METODO RUTA [JSON] -> imprime cuerpo y una última línea "__T=<seg> __C=<http>"
if [ -n "${OLLAMA_HOST_URL:-}" ]; then
  MODO="host ($OLLAMA_HOST_URL)"
  http() {
    # shellcheck disable=SC2086  # split intencional: ${3:+...} agrega -H/-d solo si hay cuerpo
    curl -sS -m 300 -X "$1" "$OLLAMA_HOST_URL$2" ${3:+-H 'Content-Type: application/json' -d "$3"} \
      -w '\n__T=%{time_total} __C=%{http_code}\n'
  }
else
  MODO="contenedor $CURL_IMG en la red $RED"
  http() {
    # shellcheck disable=SC2086  # split intencional: ${3:+...} agrega -H/-d solo si hay cuerpo
    docker run --rm --network "$RED" "$CURL_IMG" -sS -m 300 -X "$1" "http://ollama:11434$2" \
      ${3:+-H 'Content-Type: application/json' -d "$3"} \
      -w '\n__T=%{time_total} __C=%{http_code}\n'
  }
fi

campo_num() { sed -n "s/.*\"$1\":\([0-9.]*\).*/\1/p" | head -n1; }
tiempo()    { sed -n 's/.*__T=\([0-9.]*\).*/\1/p' | tail -n1; }
codigo()    { sed -n 's/.*__C=\([0-9]*\).*/\1/p' | tail -n1; }

# estadisticas "<v1> <v2> ..." -> "mediana p95 min max" (p95 por rango más cercano)
estadisticas() {
  # shellcheck disable=SC2086  # split intencional: $1 es una lista separada por espacios
  printf '%s\n' $1 | sort -n | awk '
    { v[NR]=$1 }
    END {
      n=NR; if (n==0) { print "- - - -"; exit }
      med = (n%2) ? v[(n+1)/2] : (v[n/2]+v[n/2+1])/2
      r = int(0.95*n); if (r < 0.95*n) r++; if (r < 1) r = 1
      printf "%.2f %.2f %.2f %.2f\n", med, v[r], v[1], v[n]
    }'
}

falla() { echo "ERROR: $*" >&2; exit 1; }

echo "=================================================================="
echo " AIMA - verificación de Ollama ($(date '+%Y-%m-%d %H:%M:%S'))"
echo "=================================================================="
echo "Acceso:        $MODO"
echo "LLM:           $LLM"
echo "Embeddings:    $EMB"
echo "IA_TIMEOUT_S:  $TIMEOUT s"
echo "Corridas (N):  $N   | tokens de salida máx.: $NUM_PREDICT"
echo "Host:          $(uname -s) | CPUs: $(nproc 2>/dev/null || echo '?')"
# Si Ollama no responde, cortar con mensaje claro (sin que set -e aborte con el error crudo de curl).
R_VER="$(http GET /api/version 2>/dev/null || true)"
if [ "$(printf '%s' "$R_VER" | codigo)" != "200" ]; then
  falla "Ollama no responde ($MODO). Verificá que el servicio esté levantado (docker compose up -d ollama) y la URL o red configurada."
fi
VER="$(printf '%s' "$R_VER" | sed -n 's/.*"version":"\([^"]*\)".*/\1/p')"
echo "Ollama:        ${VER:-desconocida}"

echo
echo "== 1. Modelos instalados"
TAGS="$(http GET /api/tags 2>/dev/null || true)"
[ "$(printf '%s' "$TAGS" | codigo)" = "200" ] || falla "Ollama no responde (/api/tags)."
FALTAN=0
for m in "$EMB" "$LLM"; do
  case "$m" in *:*) buscar="$m" ;; *) buscar="$m:latest" ;; esac
  if grep -q "\"name\":\"$buscar\"" <<<"$TAGS"; then
    echo "  [OK]    $buscar"
  else
    echo "  [FALTA] $buscar  -> docker compose up ollama-init"; FALTAN=1
  fi
done
[ "$FALTAN" = 0 ] || falla "faltan modelos."

# --- Embeddings ---------------------------------------------------------
TXT_EMB="Error B-412 al cargar una autorización de práctica en el sistema SIA para el afiliado [AFILIADO_1]."
BODY_EMB="{\"model\":\"$EMB\",\"input\":\"$TXT_EMB\",\"options\":{\"temperature\":0$HILOS}}"

echo
echo "== 2. Embeddings ($EMB) - dimensión esperada 1024"
R="$(http POST /api/embed "$BODY_EMB")"
[ "$(printf '%s' "$R" | codigo)" = "200" ] || falla "/api/embed devolvió error."
DIM="$(printf '%s' "$R" | sed -n 's/.*"embeddings":\[\[\([^]]*\)\]\].*/\1/p' | tr ',' '\n' | grep -c . || true)"
EMB_FRIO="$(printf '%s' "$R" | tiempo)"
echo "  dimensión: $DIM $( [ "$DIM" = 1024 ] && echo '[OK]' || echo '[DISTINTA de 1024: revisar esquema vector(1024)]')"
echo "  primera llamada (incluye carga si estaba descargado): ${EMB_FRIO}s"
T_EMB=""
for i in $(seq 1 "$N"); do
  t="$(http POST /api/embed "$BODY_EMB" | tiempo)"; T_EMB="$T_EMB $t"
  printf '  corrida %2d: %ss\n' "$i" "$t"
done

# --- Generación ---------------------------------------------------------
PROMPT="Sos asistente de una mesa de ayuda. Respondé en dos oraciones, sin inventar datos: ¿qué debe verificar un operador cuando el sistema SIA rechaza una autorización con el error B-412?"
BODY_GEN="{\"model\":\"$LLM\",\"prompt\":\"$PROMPT\",\"stream\":false,\"options\":{\"temperature\":0,\"seed\":42,\"num_predict\":$NUM_PREDICT$HILOS}}"

echo
echo "== 3. Generación corta ($LLM, hasta $NUM_PREDICT tokens)"
R="$(http POST /api/generate "$BODY_GEN")"
[ "$(printf '%s' "$R" | codigo)" = "200" ] || falla "/api/generate devolvió error."
GEN_FRIO="$(printf '%s' "$R" | tiempo)"
CARGA_NS="$(printf '%s' "$R" | campo_num load_duration)"
echo "  primera llamada (incluye carga si estaba descargado): ${GEN_FRIO}s (carga del modelo: $(awk -v x="${CARGA_NS:-0}" 'BEGIN{printf "%.2f", x/1e9}')s)"
echo "  muestra de respuesta: $(printf '%s' "$R" | sed -n 's/.*"response":"\([^"]*\)".*/\1/p' | cut -c1-110)..."
T_GEN=""; PE_RATE=""; EV_RATE=""; TOKS=""
for i in $(seq 1 "$N"); do
  R="$(http POST /api/generate "$BODY_GEN")"
  t="$(printf '%s' "$R" | tiempo)"; T_GEN="$T_GEN $t"
  pc="$(printf '%s' "$R" | campo_num prompt_eval_count)"; pd="$(printf '%s' "$R" | campo_num prompt_eval_duration)"
  ec="$(printf '%s' "$R" | campo_num eval_count)";        ed="$(printf '%s' "$R" | campo_num eval_duration)"
  pr="$(awk -v c="${pc:-0}" -v d="${pd:-0}" 'BEGIN{ if (d>0) printf "%.1f", c/(d/1e9); else print "" }')"
  er="$(awk -v c="${ec:-0}" -v d="${ed:-0}" 'BEGIN{ if (d>0) printf "%.1f", c/(d/1e9); else print "" }')"
  [ -n "$pr" ] && PE_RATE="$PE_RATE $pr"; [ -n "$er" ] && EV_RATE="$EV_RATE $er"; TOKS="$TOKS ${ec:-0}"
  printf '  corrida %2d: %ss  (prompt %s tok @ %s tok/s, salida %s tok @ %s tok/s)\n' \
    "$i" "$t" "${pc:-?}" "${pr:-?}" "${ec:-?}" "${er:-?}"
done

# --- Resumen ------------------------------------------------------------
read -r EMB_MED EMB_P95 EMB_MIN EMB_MAX <<<"$(estadisticas "$T_EMB")"
read -r GEN_MED GEN_P95 GEN_MIN GEN_MAX <<<"$(estadisticas "$T_GEN")"
read -r PE_MED _ _ _ <<<"$(estadisticas "$PE_RATE")"
read -r EV_MED _ _ _ <<<"$(estadisticas "$EV_RATE")"

# Estimación de una sugerencia real (ADR-003 b, docs/06): prompt con k=3 fragmentos
# (~350 tok c/u) + sistema y consulta (~250 tok) => ~1300 tokens; salida ~120 tokens
# (num_predict), en caliente.
P_REAL="${PROMPT_TOKENS_REAL:-1300}"; S_REAL="${SALIDA_TOKENS_REAL:-120}"
EST="$(awk -v p="$P_REAL" -v s="$S_REAL" -v pr="$PE_MED" -v er="$EV_MED" \
  'BEGIN{ if (pr>0 && er>0) printf "%.1f", p/pr + s/er; else print "-" }')"
# Sugerencia: 1.3 x máx(p95 medido, estimación real), redondeado hacia arriba al entero.
SUG="$(awk -v a="$GEN_P95" -v b="$EST" 'BEGIN{ m=a; if (b!="-" && b+0>m) m=b+0; x=m*1.3; r=int(x); if (r<x) r++; print r }')"

echo
echo "== 4. Resumen (segundos, en caliente, N=$N)"
printf '  %-40s %8s %8s %8s %8s\n' "Medición" "mediana" "p95" "mín" "máx"
printf '  %-40s %8s %8s %8s %8s\n' "Embedding ($EMB)" "$EMB_MED" "$EMB_P95" "$EMB_MIN" "$EMB_MAX"
printf '  %-40s %8s %8s %8s %8s\n' "Generación corta ($LLM)" "$GEN_MED" "$GEN_P95" "$GEN_MIN" "$GEN_MAX"
echo "  Primera llamada: embedding ${EMB_FRIO}s | generación ${GEN_FRIO}s"
echo "  Velocidad (mediana): lectura de prompt ${PE_MED:-?} tok/s | generación ${EV_MED:-?} tok/s"
echo "  Estimación sugerencia real (k=3: ~${P_REAL} tok prompt + ~${S_REAL} tok salida): ${EST}s"
echo
echo "== 5. Comparación con IA_TIMEOUT_S=$TIMEOUT"
awk -v g="$GEN_P95" -v e="$EST" -v t="$TIMEOUT" 'BEGIN{
  printf "  p95 generación corta: %s  (%s)\n", (g<=t ? "dentro del timeout" : "SUPERA el timeout"), g "s vs " t "s"
  if (e!="-") printf "  estimación real:      %s  (%s)\n", (e+0<=t ? "dentro del timeout" : "SUPERA el timeout"), e "s vs " t "s"
}'
echo "  Sugerencia para este host (CPU): IA_TIMEOUT_S=$SUG"
echo "  (1.3 x máx(p95, estimación real), redondeado. Con GPU mantener 8.5 - ADR-003.)"
echo "  Si supera 10 s (RNF-06), documentarlo como limitación del VPS sin GPU."
echo "=================================================================="
