# 11 · Despliegue

## VPS recomendado para la entrega
| Recurso | Mínimo | Comentario |
|---|---|---|
| vCPU | 4 (mejor 8) | La generación en CPU escala con núcleos |
| RAM | 16 GB | qwen2.5:3b (~2.5 GB) + bge-m3 (~1.5 GB) + PostgreSQL + app |
| Disco | 60 GB SSD | Modelos ~5 GB + imágenes Docker |
| SO | Debian 12 o más nuevo | Docker + compose plugin |
| GPU | Opcional | Con GPU usar `llama3.1:8b` y el timeout de 8.5 s |
Firewall: solo 22 (con clave SSH) y 443/80. PostgreSQL y Ollama **sin puertos publicados**.

## Archivos de despliegue
| Archivo | Para qué |
|---|---|
| `docker-compose.yml` | `db` (PostgreSQL 16 + pgvector), `ollama`, `ollama-init` (descarga modelos), y con `--profile app`: `ia-precarga` (mantiene los modelos cargados), `login-mock`, `backend` (con healthcheck sobre `/api/v1/salud`), `worker`, `proxy` (Caddy 2.11.9, puertos del host configurables) |
| `docker-compose.gpu.yml` | Override que reserva la GPU NVIDIA para `ollama` (servidor institucional) |
| `docker-compose.dev.yml` | Override **solo para desarrollo**: publica `db` (5432) y `ollama` (11434) únicamente en `127.0.0.1`. No usar en el VPS ni en la institución |
| `infra/db-init/` | Scripts de inicialización de PostgreSQL (`01-extension-vector.sh` crea la extensión `vector` en un volumen nuevo; ver ADR-008) |
| `infra/Caddyfile` | HTTPS automático, `/api/*` → backend, SPA estática, cabeceras de seguridad |
| `infra/verificar-ollama.sh` | Lista modelos, prueba embeddings (dim 1024) y mide latencia en frío y en caliente |
| `infra/humo.py` | Prueba de humo contra la app desplegada (solo biblioteca estándar): salud, documentos hasta INDEXADA, consulta, sugerencia con `[F1]`, respuesta, cierre y revisión de logs (`--logs`) |
| `docs/20-instalacion-servidor.md` | **Guía de instalación para el equipo**: pasos en orden, actualización, respaldo y qué datos anotar |
| `docs/16-runbook-servidor.md` | **Runbook paso a paso para el servidor del 09/12** (diagnóstico, Docker, `.env`, GPU, dominio o IP, humo, firewall, fallas) |
| `.env.example` | Variables; copiar a `.env` |

Decisiones: **Ollama en contenedor** (no instalación nativa) para tener el mismo entorno en desarrollo, VPS y servidor institucional; ni PostgreSQL ni Ollama publican puertos al host. En la institución el proxy equivalente es Apache (ADR-002).

## Pasos en el servidor (Debian)
Versión resumida; la versión probada y completa, con diagnóstico del servidor, GPU, dominio o IP y tabla de fallas, es `docs/16-runbook-servidor.md` (ensayada en T-20a).
1. Docker: `curl -fsSL https://get.docker.com | sh` y `sudo usermod -aG docker $USER` (reabrir la sesión SSH).
2. `git clone` del repo, `cp .env.example .env`, completar secretos y `chmod 600 .env`. Con dominio real: `DOMINIO=aima.midominio.com` (registro DNS A apuntando al VPS).
3. `docker compose up -d` → `docker compose logs -f ollama-init` hasta ver "Modelos disponibles".
4. Medir la IA y fijar el timeout (ADR-003):
   - `N=10 bash infra/verificar-ollama.sh` (por defecto corre dentro de la red de Compose; `N` = cantidad de corridas en caliente, usar N≥10). Alternativa desde el host: `OLLAMA_HOST_URL=http://127.0.0.1:11434 N=10 bash infra/verificar-ollama.sh`, que requiere el puerto publicado en localhost (`docker-compose.dev.yml`, solo en desarrollo).
   - Tomar el valor de la línea "Sugerencia para este host (CPU): IA_TIMEOUT_S=…" y fijarlo en el `.env` **del VPS** (con GPU queda 8,5). Recrear `backend` y `worker` para que lo lean.
   - Verificar que los timeouts de Caddy y uvicorn sean mayores que `IA_TIMEOUT_S`. En CPU considerar `OLLAMA_NUM_PARALLEL=1`.
   - Pendiente: repetir la medición con el prompt real de la app (k=3, `num_predict`≈120) cuando el asistente esté implementado.
   - Guardar la salida como evidencia (sección 7). Referencia en la PC de desarrollo: ver "Mediciones del ensayo en la PC de desarrollo (T-20a)".
5. Compilar el frontend (`cd frontend && npm ci && npm run build`, genera `frontend/dist`). Requiere Node 20 o más nuevo; sin Node en el servidor, compilar en un contenedor `node:22.23.5-alpine` (docs/16, sección 3).
6. Migraciones y seed **antes** de levantar la app, en contenedores descartables: `docker compose run --rm backend alembic upgrade head` → `docker compose run --rm backend python -m app.scripts.seed` → `docker compose --profile app up -d --build`. (Medir la IA, paso 4, antes de este `up`: así se mide sin `ia-precarga`.)
7. `python3 infra/humo.py --url https://DOMINIO --logs` (carga el Manual SIA v1/v2 y recorre la demo); el resto de los documentos sintéticos, con `referente1` desde la pantalla de Documentos.
8. Firewall: `ufw allow 22/tcp && ufw allow 80,443/tcp && ufw enable`.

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
| `PROXIES_CONFIABLES` | `127.0.0.1/32,::1/128,172.16.0.0/12` | Redes del proxy cuyo `X-Forwarded-For` se acepta (Caddy en la red de Compose). Si la red de Compose usa otro rango (`docker network inspect aima_default`), ajustarlo; si no coincide, todos los usuarios comparten la IP de Caddy en el límite del login. Verificado en T-20a: la red quedó en `172.18.0.0/16`, dentro del default |
| `API_DOCS_HABILITADA` | `false` | Swagger en `https://DOMINIO/api/docs` (pasa por Caddy; el backend no publica puertos). Encenderlo solo en desarrollo o para tomar la captura de la entrega (`docker compose up -d backend`), y volver a apagarlo |
| `PROXY_HTTP_PUERTO` / `PROXY_HTTPS_PUERTO` | `80` / `443` | Puertos del host de Caddy. En la PC de desarrollo el 80 lo tiene IIS/HTTP.sys (Windows) y se usa `8080` (solo redirige a HTTPS) |
| `IA_CPUS` | `0` | Núcleos para la IA: tope del contenedor e hilos por llamada (`num_thread`). `0` = sin límite (ADR-021) |
| `IA_REINICIO` | `unless-stopped` | Con `no`, `ollama`, `ia-precarga` y `worker` no arrancan solos con Docker (ADR-021) |
| `IA_PRECARGA_CADA_S` | `600` | Cada cuánto `ia-precarga` vuelve a cargar los modelos (menos que el `keep_alive` de 30 min que pide el gateway) |
Sin vida máxima de sesión (ADR-013).

El rate limit vive en la memoria del proceso (ADR-017): `backend` corre **un solo** proceso de uvicorn; si se suman `--workers N`, cada uno lleva su cuenta. El `--proxy-headers` de uvicorn en `docker-compose.yml` no cambia nada (solo confía en `127.0.0.1` por defecto): la IP real la calcula el backend con `PROXIES_CONFIABLES`.

## Cabeceras de seguridad
- **API:** las pone el backend en todas las respuestas (`core/security_headers.py`; detalle en docs/07 "Cabeceras HTTP"). HSTS solo con `SESION_COOKIE_SECURE=true`.
- **SPA:** las pone Caddy en el `handle` del front (`infra/Caddyfile`): CSP `default-src 'self'` sin `unsafe-inline` ni `unsafe-eval`, `frame-ancestors 'none'`, nosniff, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, HSTS. Caddy no repite las de `/api/*` para no duplicarlas. Si el front empieza a usar estilos o scripts inline, la CSP los va a bloquear: ver la consola del navegador después de `npm run build`.
- Verificación rápida tras desplegar: `curl -sI https://DOMINIO/` y `curl -sI https://DOMINIO/api/v1/salud`.

## Notas de despliegue
- **Precarga automática del modelo (T-20a).** Con el modelo en frío la primera generación tarda 40-50 s en CPU, más que `IA_TIMEOUT_S`: daba EX-03 (`PENDIENTE_SUGERENCIA`). El servicio `ia-precarga` (perfil `app`, imagen `curlimages/curl`) espera a `ollama-init`, carga bge-m3 con un embed de una palabra y el LLM con una generación de 1 token (`keep_alive` 30m), y lo repite cada `IA_PRECARGA_CADA_S`. Cargar los pesos sin generar no alcanza: la primera inferencia real tarda unos 10 s más que las siguientes. No envía datos de usuarios. El gateway pide `keep_alive=30m` fijo en cada llamada (`gateway_ia/client.py`, no lee `OLLAMA_KEEP_ALIVE`), así que sin la precarga el modelo se descarga a los 30 min de la última consulta.
- **Worker y migraciones:** el worker detecta el anonimizador solo al arrancar (ADR-011). Con las migraciones corridas antes del `up` de la app, arranca con el esquema completo; si se migra con la app levantada, reiniciarlo (`docker compose restart worker`). Para que lea cambios de `IA_TIMEOUT_S` o `IA_LOTE_EMBEDDINGS`: `docker compose up -d worker`.
- **La app no depende de Ollama para arrancar (principio 6):** `backend` y `worker` tienen `depends_on` solo sobre `db`. Probado en T-20a con Ollama detenido: el backend quedó `healthy` y `/salud` en `degradado` (`ia: error`); la consulta se registró y la sugerencia dio `PENDIENTE_SUGERENCIA` en 2,1 s; la ingesta pasó a `reintento` y, al volver Ollama, el reintento la dejó en INDEXADA sin intervención.

## Mediciones del ensayo en la PC de desarrollo (T-20a, 2026-12-04)
Windows 11 + Docker Desktop (WSL2: 16 CPU, 8 GB para Docker, sin GPU), Ollama 0.40.19, `qwen2.5:3b-instruct` + `bge-m3`. **No es el servidor**: en el servidor hay que repetir `N=10 bash infra/verificar-ollama.sh`.
| Medición | Valor |
|---|---|
| Embedding en frío / en caliente (mediana, N=10) | 5,9 s / 0,08 s |
| Generación corta en frío (incluye 31,5 s de carga del modelo) | 40,6 s |
| Generación corta en caliente, 73 tokens de salida (mediana / p95, N=10) | 9,39 s / 9,62 s |
| Velocidad | lectura de prompt ~576 tok/s, generación ~7,9 tok/s |
| Sugerencia real estimada por el script (k=3, ~1300 tok + 120) | 17,4 s → **`IA_TIMEOUT_S=23`** (fijado en el `.env` local) |
| Sugerencias reales de la app (`infra/humo.py`, 630 tokens de entrada y 18-35 de salida) | 8,4 s, 10,8 s y 14,1 s (la de 14,1 s, justo después de descargar el modelo y dejar que lo recargue `ia-precarga`); 2,6 s si el prompt es idéntico al anterior (caché de prompt de Ollama) |
| Ingesta del Manual SIA v1 + v2 (PDF de 2 páginas cada uno) hasta INDEXADA | 12 s |
La medición del 2026-12-03 en la misma PC había sugerido `IA_TIMEOUT_S≈44` (estimación de ~33 s); la diferencia viene de la velocidad de lectura de prompt medida en cada corrida. Las sugerencias reales quedaron en la mitad del timeout elegido. **Actualización 2026-12-05:** con más documentos indexados (Manual SIA v1/v2, Normativa v1 y Autorizaciones, 13 fragmentos) el prompt crece y las sugerencias del humo tardaron ~23 s, al límite del timeout: en el `.env` local se subió a **`IA_TIMEOUT_S=35`**. En el servidor medir con el corpus completo de la demo ya cargado, no con un solo documento. En CPU, RNF-06 (≤ 10 s) se cumple solo a veces: queda como hallazgo de la reflexión sobre IA local (ADR-003).

**Actualización 2026-12-12 (ADR-019):** la PC pasó a `qwen2.5:7b-instruct` con `IA_TIMEOUT_S=120`. Precarga en frío: 96,5 s. `infra/humo.py`: HUMO OK dos veces, sugerencias de 70,2 s (la primera tras el cambio) y 17,1 s (mismo prompt, con caché); 753 tokens de entrada y 52 de salida. Ollama: ~6,2 GB en uso. `verificar-ollama.sh` con N=10 (salida en `evidencias/verificar-ollama.txt`): generación corta en caliente 23,5 s de mediana y 27,8 s de p95, primera llamada 63,1 s, ~3,6 tok/s de salida, sugerencia estimada 39,3 s. El script sugiere `IA_TIMEOUT_S=52`, pero se mantiene 120: hubo sugerencias reales de 70 y 101 s.

Problemas encontrados en el ensayo y cómo se resolvieron:
- El puerto 80 del host lo usa IIS/HTTP.sys en Windows (y está en el rango excluido): se parametrizaron los puertos de Caddy (`PROXY_HTTP_PUERTO`/`PROXY_HTTPS_PUERTO`).
- Primera sugerencia en frío → EX-03: servicio `ia-precarga` (ver "Notas de despliegue").
- La imagen del backend instalaba `tesseract-ocr` aunque el MVP no hace OCR (ADR-011): se quitó (458 MB → 308 MB, build más rápido en el servidor).
- `caddy:2` sin versión fija (compose pide tags fijos): `caddy:2.11.9`, y se agregó el volumen `caddy_config`.
- El backend no tenía healthcheck: se agregó sobre `/api/v1/salud` (503 solo si cae la base).
- Migraciones 0005 y 0006 aplicadas sobre la base existente sin borrar datos; el seed fue idempotente (0 inserciones).
- Cabeceras: SPA con CSP, HSTS, `X-Frame-Options`, nosniff, `Referrer-Policy`, `Permissions-Policy` y COOP desde Caddy; la API con su CSP estricta, `Cache-Control: no-store`, CORP y HSTS desde el backend. El HTML de la SPA no tiene scripts ni estilos inline (no hay conflictos con la CSP). Falta mirar la consola del navegador a mano.

## Con GPU (servidor institucional)
Instalar driver NVIDIA + NVIDIA Container Toolkit, en `.env` poner `IA_MODELO_LLM=llama3.1:8b` (o `qwen2.5:14b`) e `IA_TIMEOUT_S=8.5`, y levantar con
`docker compose -f docker-compose.yml -f docker-compose.gpu.yml --profile app up -d`.

## Logs para la evidencia (sección 3.2)
Logging JSON en stdout, una línea por request (`logger: aima.http`) y una por llamada a IA (`evento: ia.*`). Líneas reales del ensayo T-20a (abreviadas, sin el campo `mensaje` duplicado):
```json
{"timestamp": "2026-12-05T02:00:12.862+00:00", "nivel": "INFO", "logger": "aima.gateway_ia", "request_id": "9470c5a8-…", "duracion_ms": 7238, "evento": "ia.generar", "componente": "gateway_ia", "modelo": "qwen2.5:3b-instruct", "tokens_in": 630, "tokens_out": 18, "resultado": "ok", "circuito": "cerrado"}
{"timestamp": "2026-12-05T02:00:12.881+00:00", "nivel": "INFO", "logger": "aima.http", "mensaje": "request", "request_id": "9470c5a8-…", "ruta": "/api/v1/consultas/2fbddca6-…/sugerencias", "metodo": "POST", "status": 200, "duracion_ms": 8297.0}
```
La ruta se loguea con el UUID de la consulta (un identificador opaco, no un dato personal) y sin query string; **nunca** se loguea el cuerpo con el texto de la consulta ni el usuario. Para extraerlas: `python3 infra/humo.py --logs` o `docker compose logs --no-log-prefix backend | grep -E 'ia.generar|aima.http'`. Para mostrar "payloads JSON recibidos" en la entrega, usar el payload de ejemplo con datos sintéticos desde Swagger.

## Backup mínimo (entrega)
`pg_dump` diario por cron a un volumen + copia del volumen `archivos`. El diseño institucional (WAL, 30 días, segunda ubicación) queda para producción.
