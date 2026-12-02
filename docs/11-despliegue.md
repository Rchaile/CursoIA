# 11 · Despliegue

## VPS recomendado para la entrega
| Recurso | Mínimo | Comentario |
|---|---|---|
| vCPU | 4 (mejor 8) | La generación en CPU escala con núcleos |
| RAM | 16 GB | qwen2.5:3b (~2.5 GB) + bge-m3 (~1.5 GB) + PostgreSQL + app |
| Disco | 60 GB SSD | Modelos ~5 GB + imágenes Docker |
| SO | Ubuntu 24.04 LTS | Docker + compose plugin |
| GPU | Opcional | Con GPU usar `llama3.1:8b` y el timeout de 8.5 s |
Firewall: solo 22 (con clave SSH) y 443/80. PostgreSQL y Ollama **sin puertos publicados**.

## Archivos de despliegue
| Archivo | Para qué |
|---|---|
| `docker-compose.yml` | `db` (PostgreSQL 16 + pgvector), `ollama`, `ollama-init` (descarga modelos), y con `--profile app`: `login-mock`, `backend`, `worker`, `proxy` (Caddy) |
| `docker-compose.gpu.yml` | Override que reserva la GPU NVIDIA para `ollama` (servidor institucional) |
| `infra/Caddyfile` | HTTPS automático, `/api/*` → backend, SPA estática, cabeceras de seguridad |
| `infra/verificar-ollama.sh` | Lista modelos, prueba embeddings (dim 1024) y mide latencia en frío y en caliente |
| `.env.example` | Variables; copiar a `.env` |

Decisiones: **Ollama en contenedor** (no instalación nativa) para tener el mismo entorno en desarrollo, VPS y servidor institucional; ni PostgreSQL ni Ollama publican puertos al host. En la institución el proxy equivalente es Apache (ADR-002).

## Pasos en el VPS (Ubuntu 24.04)
1. Docker: `curl -fsSL https://get.docker.com | sh` y `sudo usermod -aG docker $USER` (reabrir la sesión SSH).
2. `git clone` del repo, `cp .env.example .env`, completar secretos y `chmod 600 .env`. Con dominio real: `DOMINIO=aima.midominio.com` (registro DNS A apuntando al VPS).
3. `docker compose up -d` → `docker compose logs -f ollama-init` hasta ver "Modelos disponibles".
4. `bash infra/verificar-ollama.sh` → anotar la latencia en caliente y ajustar `IA_TIMEOUT_S` (ADR-003). Guardar la salida como evidencia (sección 7).
5. Compilar el frontend (`cd frontend && npm ci && npm run build`, genera `frontend/dist`).
6. `docker compose --profile app up -d --build` → `docker compose exec backend alembic upgrade head` → `... python -m app.scripts.seed`.
7. Cargar documentos sintéticos con `referente1` y verificar `https://DOMINIO/api/v1/salud` y el recorrido de demo.
8. Firewall: `ufw allow OpenSSH && ufw allow 80,443/tcp && ufw enable`.

## Con GPU (servidor institucional)
Instalar driver NVIDIA + NVIDIA Container Toolkit, en `.env` poner `IA_MODELO_LLM=llama3.1:8b` (o `qwen2.5:14b`) e `IA_TIMEOUT_S=8.5`, y levantar con
`docker compose -f docker-compose.yml -f docker-compose.gpu.yml --profile app up -d`.

## Logs para la evidencia (sección 3.2)
Logging JSON en stdout, una línea por request y una por llamada a IA:
```json
{"ts":"2026-12-05T14:03:11Z","nivel":"INFO","evento":"http","metodo":"POST","ruta":"/api/v1/consultas/{id}/sugerencias","status":200,"ms":3150,"usuario":"operador1"}
{"ts":"2026-12-05T14:03:11Z","nivel":"INFO","evento":"ia.generar","modelo":"qwen2.5:3b-instruct","tokens_in":1680,"tokens_out":240,"ms":2890,"ok":true}
```
La ruta se loguea con el patrón (no el UUID) y **nunca** el cuerpo con texto de la consulta. Para mostrar "payloads JSON recibidos" en la entrega, usar el payload de ejemplo con datos sintéticos desde Swagger.

## Backup mínimo (entrega)
`pg_dump` diario por cron a un volumen + copia del volumen `archivos`. El diseño institucional (WAL, 30 días, segunda ubicación) queda para producción.
