#!/usr/bin/env bash
# Verifica que Ollama responde y mide latencias. Sirve como evidencia para la Entrega 2 (sección 7).
# Uso: bash infra/verificar-ollama.sh
set -euo pipefail

LLM="${IA_MODELO_LLM:-qwen2.5:3b-instruct}"
EMB="${IA_MODELO_EMB:-bge-m3}"
run() { docker compose exec -T ollama "$@"; }

echo "== Modelos instalados"
run ollama list

echo
echo "== Embeddings ($EMB): dimensión esperada 1024"
# La imagen de Ollama no trae curl: se usa un contenedor temporal en la misma red de Docker.
docker run --rm --network aima_default curlimages/curl -s http://ollama:11434/api/embed \
  -d "{\"model\":\"$EMB\",\"input\":\"error B-412 en autorizaciones\"}" \
  | python3 -c 'import sys,json; d=json.load(sys.stdin); print("dimensión:", len(d["embeddings"][0]))'

PREGUNTA="Respondé en una oración: ¿qué debe verificar un operador de mesa de ayuda cuando el sistema SIA rechaza una autorización?"

echo
echo "== Generación en frío ($LLM)"
time run ollama run "$LLM" "$PREGUNTA" >/dev/null

echo
echo "== Generación en caliente ($LLM) — este es el tiempo que importa para IA_TIMEOUT_S"
time run ollama run --verbose "$LLM" "$PREGUNTA"
