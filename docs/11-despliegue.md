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
| `docker-compose.dev.yml` | Override **solo para desarrollo**: publica `db` (5432) y `ollama` (11434) únicamente en `127.0.0.1`. No usar en el VPS ni en la institución |
| `infra/db-init/` | Scripts de inicialización de PostgreSQL (`01-extension-vector.sh` crea la extensión `vector` en un volumen nuevo; ver ADR-008) |
| `infra/Caddyfile` | HTTPS automático, `/api/*` → backend, SPA estática, cabeceras de seguridad |
| `infra/verificar-ollama.sh` | Lista modelos, prueba embeddings (dim 1024) y mide latencia en frío y en caliente |
| `.env.example` | Variables; copiar a `.env` |

Decisiones: **Ollama en contenedor** (no instalación nativa) para tener el mismo entorno en desarrollo, VPS y servidor institucional; ni PostgreSQL ni Ollama publican puertos al host. En la institución el proxy equivalente es Apache (ADR-002).

## Pasos en el VPS (Ubuntu 24.04)
1. Docker: `curl -fsSL https://get.docker.com | sh` y `sudo usermod -aG docker $USER` (reabrir la sesión SSH).
2. `git clone` del repo, `cp .env.example .env`, completar secretos y `chmod 600 .env`. Con dominio real: `DOMINIO=aima.midominio.com` (registro DNS A apuntando al VPS).
3. `docker compose up -d` → `docker compose logs -f ollama-init` hasta ver "Modelos disponibles".
4. Medir la IA y fijar el timeout (ADR-003):
   - `N=10 bash infra/verificar-ollama.sh` (por defecto corre dentro de la red de Compose; `N` = cantidad de corridas en caliente, usar N≥10). Alternativa desde el host: `OLLAMA_HOST_URL=http://127.0.0.1:11434 N=10 bash infra/verificar-ollama.sh`, que requiere el puerto publicado en localhost (`docker-compose.dev.yml`, solo en desarrollo).
   - Tomar el valor de la línea "Sugerencia para este host (CPU): IA_TIMEOUT_S=…" y fijarlo en el `.env` **del VPS** (con GPU queda 8,5). Recrear `backend` y `worker` para que lo lean.
   - Verificar que los timeouts de Caddy y uvicorn sean mayores que `IA_TIMEOUT_S`. En CPU considerar `OLLAMA_NUM_PARALLEL=1`.
   - Pendiente: repetir la medición con el prompt real de la app (k=3, `num_predict`≈120) cuando el asistente esté implementado.
   - Guardar la salida como evidencia (sección 7). Referencia en PC de desarrollo (16 CPU, sin GPU): sugerencia estimada ~33 s, `IA_TIMEOUT_S` sugerido ≈ 44.
5. Compilar el frontend (`cd frontend && npm ci && npm run build`, genera `frontend/dist`).
6. `docker compose --profile app up -d --build` → `docker compose exec backend alembic upgrade head` → `... python -m app.scripts.seed`.
7. Cargar documentos sintéticos con `referente1` y verificar `https://DOMINIO/api/v1/salud` y el recorrido de demo.
8. Firewall: `ufw allow OpenSSH && ufw allow 80,443/tcp && ufw enable`.

## Variables de configuración relevantes
La lista completa, con placeholders, está en `.env.example` (fuente de verdad; docs/07 "Secretos"). Las que más afectan el despliegue:
| Variable | Default | Para qué |
|---|---|---|
| `IA_TIMEOUT_S` | 8.5 | Timeout del gateway por llamada a Ollama y por lote de embeddings (ADR-003). En CPU, fijarlo con la medición de `infra/verificar-ollama.sh` |
| `IA_LOTE_EMBEDDINGS` | 8 | Textos por lote de embeddings en la ingesta (1 a 64; fuera de rango o inválido → 8). La lee el worker (`workers/run.py`) directo del entorno; **no figura en `.env.example` ni en `Settings`** (provisorio) |
| `IA_CB_FALLOS` / `IA_CB_OPEN_S` | 3 / 60 | Circuit breaker del gateway |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` o `CRITICAL`; otro valor impide arrancar. Nunca se loguean datos personales |
| `SESION_COOKIE_SECURE` | `true` | Cookie `aima_session` con `Secure` (exige HTTPS). Poner `false` solo en desarrollo local en `http://localhost` |
| `SESION_INACTIVIDAD_MIN` | 30 | Expiración deslizante por inactividad |
| `SESION_REVALIDACION_MIN` | 15 | Cada cuánto se revalida `esta_activo` contra el login institucional |
| `SESION_REVALIDACION_GRACIA_MIN` | 15 | Margen si el login institucional no responde al revalidar; vencido → 503 EX-04 |
| `LOGIN_TIMEOUT_S` | 3 | Timeout hacia el login institucional (EX-04) |
| `RATE_LIMIT_SUGERENCIAS` | `10/minute` | Por usuario en `POST /sugerencias` (docs/05). Formato `N/second\|minute\|hour`; inválido impide arrancar |
| `RATE_LIMIT_LOGIN_IP` / `RATE_LIMIT_LOGIN_USUARIO` | `30/minute` / `5/minute` | Login: intentos por IP real y fallos (`CREDENCIALES_INVALIDAS`) por usuario tipeado (fuerza bruta). Detrás de un NAT institucional compartido, subir el de IP |
| `RATE_LIMIT_ESCRITURAS` | `60/minute` | Toda escritura autenticada, por usuario |
| `PROXIES_CONFIABLES` | `127.0.0.1/32,::1/128,172.16.0.0/12` | Redes del proxy cuyo `X-Forwarded-For` se acepta (Caddy en la red de Compose). Si la red de Compose usa otro rango (`docker network inspect`), ajustarlo; si no coincide, todos los usuarios comparten la IP de Caddy en el límite del login |
| `API_DOCS_HABILITADA` | `false` | Swagger en `/api/docs`. Encenderlo solo en desarrollo o para tomar la captura de la entrega, y volver a apagarlo |
Sin vida máxima de sesión (ADR-013).

El rate limit vive en la memoria del proceso (ADR-017): `backend` corre **un solo** proceso de uvicorn; si se suman `--workers N`, cada uno lleva su cuenta. El `--proxy-headers` de uvicorn en `docker-compose.yml` no cambia nada (solo confía en `127.0.0.1` por defecto): la IP real la calcula el backend con `PROXIES_CONFIABLES`.

## Cabeceras de seguridad
- **API:** las pone el backend en todas las respuestas (`core/security_headers.py`; detalle en docs/07 "Cabeceras HTTP"). HSTS solo con `SESION_COOKIE_SECURE=true`.
- **SPA:** las pone Caddy en el `handle` del front (`infra/Caddyfile`): CSP `default-src 'self'` sin `unsafe-inline` ni `unsafe-eval`, `frame-ancestors 'none'`, nosniff, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, HSTS. Caddy no repite las de `/api/*` para no duplicarlas. Si el front empieza a usar estilos o scripts inline, la CSP los va a bloquear: ver la consola del navegador después de `npm run build`.
- Verificación rápida tras desplegar: `curl -sI https://DOMINIO/` y `curl -sI https://DOMINIO/api/v1/salud`.

## Notas de despliegue
- **Precargar el modelo antes de la demo.** La primera sugerencia con el modelo en frío tardó unos 50 s en CPU, más que `IA_TIMEOUT_S`: da EX-03 (`PENDIENTE_SUGERENCIA`). En caliente fue de unos 5 s (medición de T-18 en la PC de desarrollo, no del VPS). Hacer una sugerencia de prueba o un `ollama run` tras levantar los servicios; `OLLAMA_KEEP_ALIVE=30m` lo mantiene cargado.
- **Reiniciar el worker después de desplegar** (`docker compose restart worker`): detecta el anonimizador solo al arrancar y, sin él, no toma trabajos de ingesta (ADR-011). También para que lea cambios de `IA_TIMEOUT_S` e `IA_LOTE_EMBEDDINGS`.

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
