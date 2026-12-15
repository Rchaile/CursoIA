# 16 · Runbook de despliegue en el servidor

> Para instalar, empezar por [20-instalacion-servidor.md](20-instalacion-servidor.md): es la versión corta y en orden. Este runbook tiene el detalle técnico y los casos especiales.

Pasos exactos para dejar AIMA en el servidor, que es **Debian** (confirmado el 2026-12-15); la versión y el hardware todavía no los sabemos. Todo lo que sigue **se ensayó el 2026-12-04 en la PC de desarrollo** (Windows 11 + Docker Desktop, T-20a), con los mismos archivos del repo. Lo único que no se pudo probar ahí es lo propio de Linux: la instalación de Docker, la GPU, `ufw` y el certificado público. Esas partes están marcadas **(sin ensayar)**.

Convenciones: los comandos se corren **desde la raíz del repo** (`~/AIMA`) con un usuario del grupo `docker`. Nunca pegar en un chat, issue o captura el contenido de `.env`.

## 0. Diagnóstico inicial (5 min)
Copiar y pegar el bloque entero; anotar la salida.
```bash
echo "== SO";      cat /etc/os-release | grep -E '^(PRETTY_NAME|VERSION_ID)='; uname -r
echo "== CPU";     nproc; lscpu | grep -E 'Model name|Flags' | cut -c1-120 | grep -oE 'Model name.*|avx2|avx512f' | sort -u
echo "== RAM";     free -h
echo "== Disco";   df -h / /var/lib/docker 2>/dev/null
echo "== GPU";     (nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv 2>/dev/null) || echo "sin nvidia-smi (sin GPU NVIDIA o sin driver)"
echo "== Docker";  docker --version 2>/dev/null || echo "Docker NO instalado"; docker compose version 2>/dev/null || echo "compose plugin NO instalado"
echo "== Toolkit"; (nvidia-ctk --version 2>/dev/null) || echo "sin NVIDIA Container Toolkit"
echo "== Puertos"; sudo ss -ltnp | grep -E ':(80|443)\s' || echo "80 y 443 libres"
echo "== Firewall"; sudo ufw status 2>/dev/null | head -5
echo "== Red";     hostname -I; curl -s -m 5 https://ifconfig.me || echo "(sin salida a internet o bloqueada)"; echo
echo "== Hora";    timedatectl | grep -E 'Local time|synchronized'
```
Cómo leerlo:
| Dato | Mínimo | Si no se cumple |
|---|---|---|
| RAM | 8 GB libres para Docker (16 GB recomendado) | qwen2.5:3b (~2,4 GB cargado) + bge-m3 (~1,2 GB) + PostgreSQL + app. Con menos, `OLLAMA_NUM_PARALLEL=1` |
| CPU | 4 núcleos con `avx2` | Sin `avx2` Ollama corre, pero mucho más lento: medir y subir `IA_TIMEOUT_S` |
| Disco | 20 GB libres | Modelos ~3,1 GB + imágenes ~2 GB + datos |
| GPU | Opcional | Si `nvidia-smi` muestra una GPU: sección 4, opción B |
| Docker Compose | **v2.24 o más nuevo** | `env_file` con `required:` falla en versiones viejas: actualizar Docker (sección 1) |
| Puertos 80/443 | Libres | Si los ocupa Apache o nginx: decidir con la institución si se para el servicio o se usan otros puertos (`PROXY_HTTP_PUERTO`/`PROXY_HTTPS_PUERTO`, sección 3) |
| Hora | Sincronizada | Con la hora mal, las fechas de las consultas y los certificados fallan |

## 1. Docker (si falta) (sin ensayar)
Debian (antes, los programas básicos del paso 1 de [docs/20](20-instalacion-servidor.md)):
```bash
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker "$USER"      # cerrar y volver a abrir la sesión SSH
docker run --rm hello-world && docker compose version
```
Si no hay salida a internet, pedirle a la institución Docker Engine 24 o más nuevo con el plugin compose v2.24 o más nuevo, y un mirror de Docker Hub (necesitamos `pgvector/pgvector:0.8.7-pg16`, `ollama/ollama:0.40.19`, `caddy:2.11.9`, `curlimages/curl:8.11.1`, `python:3.12-slim` y, si se compila ahí el front, `node:22.23.5-alpine`), además de acceso a `registry.ollama.ai` para los modelos.

## 2. Código y `.env`
```bash
git clone https://github.com/Rchaile/CursoIA.git ~/AIMA && cd ~/AIMA
cp .env.example .env && chmod 600 .env
# Secretos generados en el servidor (hex: sin caracteres que rompan la URL de la base)
DBP=$(openssl rand -hex 24); SK=$(openssl rand -hex 32); LMP=$(openssl rand -hex 12)
sed -i "s|^DB_PASSWORD=.*|DB_PASSWORD=$DBP|; \
        s|^DATABASE_URL=.*|DATABASE_URL=postgresql+psycopg://aima_app:$DBP@db:5432/aima|; \
        s|^SECRET_KEY=.*|SECRET_KEY=$SK|; \
        s|^LOGIN_MOCK_PASSWORD=.*|LOGIN_MOCK_PASSWORD=$LMP|" .env
unset DBP SK LMP
grep -c CAMBIAR .env    # debe dar 1 (solo el comentario del encabezado)
```
Después editar `.env` (`nano .env`) y completar:
| Variable | Valor |
|---|---|
| `DOMINIO` | El nombre DNS del servidor (`aima.institucion.org`) o su IP (sección 7) |
| `IA_TIMEOUT_S` | Lo fija la medición del paso 4.3; mientras tanto, `30` |
| `OLLAMA_NUM_PARALLEL` | `1` si hay 8 GB o menos de RAM; si no, `2` |
| `IA_CPUS` | `0` (sin límite) en un servidor dedicado; si comparte equipo, la mitad de los núcleos. También fija los hilos de cada llamada. Fijarlo **antes** de medir |
| `IA_REINICIO` | `unless-stopped`: la IA vuelve sola al reiniciar el servidor |
| `SESION_COOKIE_SECURE` | `true` (solo `false` si no queda más remedio que usar HTTP, sección 7) |
| `API_DOCS_HABILITADA` | `false` (encender solo para la captura de Swagger) |

`LOGIN_MOCK_PASSWORD` es la contraseña de demo de **todos** los usuarios sintéticos (`operador1`, `operador2`, `supervisor1`, `referente1`, `admin1`, `auditor1`). Para dársela al profesor, leerla con `grep ^LOGIN_MOCK_PASSWORD= .env` y pasarla **solo** en el documento de entrega, nunca en el repo.

## 3. Frontend
La SPA se sirve desde `frontend/dist` (montado en Caddy). `package.json` pide Node 20 o más nuevo y Debian 12 trae Node 18, así que conviene compilar dentro de un contenedor. No instala nada en el servidor; se probó en T-20a y genera los mismos archivos (en Windows, sin `-u`, que en Linux evita que `dist` quede a nombre de root):
```bash
docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD/frontend:/app" -w /app node:22.23.5-alpine \
  sh -c "npm ci --no-audit --no-fund && npm run build"
ls frontend/dist/index.html
```
Alternativa sin salida a npm desde el servidor: compilar en la PC (`npm --prefix frontend ci && npm --prefix frontend run build`) y copiar la carpeta: `scp -r frontend/dist usuario@servidor:~/AIMA/frontend/`.

## 4. Levantar el stack (en este orden)
Si hay GPU, leer primero la opción B del paso 4.4: desde el paso 4.1, **todos** los `docker compose` llevan `-f docker-compose.yml -f docker-compose.gpu.yml`.

**4.1 Base e IA** (descarga los modelos una sola vez, ~3 GB):
```bash
docker compose up -d db ollama ollama-init
docker compose logs -f ollama-init      # esperar "Modelos disponibles" (Ctrl+C para salir)
```

**4.2 Migraciones y seed, antes de levantar la app**, en contenedores descartables (construye la imagen del backend si no está; solo necesita `db`):
```bash
docker compose run --rm backend alembic upgrade head          # última: 0007
docker compose run --rm backend python -m app.scripts.seed    # idempotente
```
Así el worker arranca con el esquema completo y no hace falta reiniciarlo después (ADR-011).

**4.3 Medición de la IA y timeout (ADR-003)**, antes de levantar `ia-precarga` (que viene con la app), para que la primera llamada mida el frío real:
```bash
N=10 bash infra/verificar-ollama.sh | tee ~/medicion-ollama-$(date +%F).txt
```
El valor que decide es el de la línea `Sugerencia para este host (CPU): IA_TIMEOUT_S=<n>`: 1,3 × la sugerencia **en caliente** (el mayor entre el p95 medido y la estimación con el prompt real de k=3), redondeado. La "primera llamada" en frío **no** se usa para el timeout: con `ia-precarga` el modelo no llega en frío a una consulta, y un timeout de 40-50 s dejaría a la mesa esperando demasiado si Ollama se cuelga. Poner `<n>` en `IA_TIMEOUT_S` de `.env`; con GPU, si da ≤ 8,5, dejar `8.5`. Guardar el `.txt` como evidencia (T-28). Si se cambia `IA_TIMEOUT_S` con la app ya levantada: `docker compose up -d backend worker`.

**4.4 Aplicación.** Opción A, sin GPU (lo ensayado):
```bash
docker compose --profile app up -d --build
```
Opción B, con GPU NVIDIA (sin ensayar). Requiere el driver NVIDIA (`nvidia-smi` responde) y el NVIDIA Container Toolkit, que **no** está en los repositorios de Debian. El driver está en el paquete `nvidia-driver`, en las secciones `contrib non-free non-free-firmware`, que hay que habilitar. Para el Toolkit, primero hay que agregar el repositorio de NVIDIA, según la guía oficial (<https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html>, sección "Installing with Apt"):
```bash
curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \
  | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
  | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
  | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list
sudo apt-get update && sudo apt-get install -y nvidia-container-toolkit
sudo nvidia-ctk runtime configure --runtime=docker && sudo systemctl restart docker
```
(Si los comandos de la guía oficial difieren de estos, seguir la guía.) Después:
```bash
docker compose -f docker-compose.yml -f docker-compose.gpu.yml --profile app up -d --build
docker compose -f docker-compose.yml -f docker-compose.gpu.yml exec ollama ollama ps   # PROCESSOR = "100% GPU"
```
**Modelo recomendado (ADR-019):** `qwen2.5:7b-instruct` si la medición del servidor lo permite (pide ~5,5 GB para el LLM más ~1,2 GB de `bge-m3`): cita la fuente de forma confiable y el 3B no. Cambiar el modelo obliga a medir de nuevo `IA_TIMEOUT_S`.

Con GPU, empezar con `IA_MODELO_LLM=qwen2.5:7b-instruct` (es el que probamos con la app; sin medir en GPU). Pasar a `llama3.1:8b` solo si, después de cambiarlo en `.env` y de `docker compose up -d ollama-init backend worker ia-precarga`, el humo (sección 6) sigue pasando.

`backend` y `worker` dependen solo de `db`: si Ollama no está, la app arranca igual (principio 6). `/api/v1/salud` informa `degradado` con `ia: error`, las sugerencias quedan en `PENDIENTE_SUGERENCIA` (EX-03) y la ingesta se reintenta con backoff hasta que vuelva la IA (probado en T-20a). `ia-precarga` sí espera a que `ollama-init` termine bien.

Puertos ocupados: si el 80 o el 443 ya están tomados, en `.env` poner `PROXY_HTTP_PUERTO=8080` y/o `PROXY_HTTPS_PUERTO=8443` y volver a correr `up -d`. En la PC de desarrollo el 80 lo tiene IIS/HTTP.sys y se usa 8080 (el 80 solo redirige a HTTPS). Si el 443 cambia, la URL lleva el puerto (`https://DOMINIO:8443`) y Let's Encrypt necesita igual el 80 o el 443 públicos: con otros puertos, usar `tls internal` (sección 7).

**4.5 Verificar:**
```bash
docker compose ps        # backend "healthy"; db y ollama "healthy"; ollama-init "Exited (0)"; el resto "Up"
docker compose run --rm backend alembic current               # 0007 (head)
docker network inspect aima_default --format '{{range .IPAM.Config}}{{.Subnet}}{{end}}'
```
La subred tiene que quedar dentro de `PROXIES_CONFIABLES` (por defecto `172.16.0.0/12`). Si Docker la asignó en otro rango (p. ej. `192.168.x.0/20` cuando el servidor ya tiene muchas redes), agregarla a `PROXIES_CONFIABLES` en `.env` y correr `docker compose up -d backend`. Si no se ajusta, todos los usuarios comparten la IP de Caddy en el límite de intentos del login.

## 5. Precarga de la IA y documentos
**Precarga (warm-up):** el servicio `ia-precarga` (perfil `app`) arranca solo cuando termina `ollama-init`. Carga bge-m3 y hace una generación de 1 token con el LLM, y repite eso cada `IA_PRECARGA_CADA_S` (600 s), así el modelo nunca llega en frío a una consulta. Verificar:
```bash
docker compose logs ia-precarga | tail -2      # "precarga qwen2.5:3b-instruct: 200 ..."
docker compose exec ollama ollama ps           # los dos modelos cargados, "UNTIL ... minutes from now"
```
Por qué hace falta (medido en T-20a): con el modelo en frío la primera generación tardó 40,6 s (31,5 s solo de carga), más que el timeout, así que daba EX-03. Además, cargar los pesos sin generar no alcanza: la primera inferencia real tarda unos 10 s más que las siguientes. Por eso la precarga genera un token.

**Carga de documentos:** el humo (sección 6) carga el *Manual de Circuitos SIA* v1 y v2. Los demás documentos de la demo se cargan desde la pantalla de Documentos con `referente1`, con los datos de `data/sinteticos/README.md`: normativa de internación v1 y v2, guía de errores y planilla de prestaciones. Cada uno tiene que quedar en **Indexada** (los PNG y el PDF vacío quedan en *Para revisión* por diseño, EX-09).

## 6. Prueba de humo
```bash
python3 infra/humo.py --url https://DOMINIO --logs                 # cert interno (IP o sin DNS público)
python3 infra/humo.py --url https://DOMINIO --verificar-tls --logs  # con certificado público
```
Después del humo, cargar los demás documentos sintéticos de la demo (idempotente; `--verificar-tls` con certificado público):
```bash
python3 infra/cargar_demo.py --url https://DOMINIO
```
Recorre salud → login `referente1` → alta de documento y versiones hasta INDEXADA → login `operador1` → consulta sintética C17 (con asunto) → sugerencia con `[F1]` y confianza → respuesta ACEPTADA → cierre → detalle. Con `--logs`, revisa que los logs de backend y worker no tengan datos personales sintéticos y lista las líneas `ia.*` (tokens, ms) y `http` (status, ms) que sirven de evidencia para T-28. Tiene que terminar en `HUMO OK` (código de salida 0). Cada corrida registra una consulta sintética nueva y reutiliza los documentos que ya estén cargados.

Cabeceras (a mano):
```bash
curl -skI https://DOMINIO/ | grep -iE 'content-security|strict-transport|x-frame|x-content|referrer|permissions'
curl -sk -D- -o /dev/null https://DOMINIO/api/v1/salud | grep -iE 'content-security|cache-control|x-frame|x-content'
```
Y abrir `https://DOMINIO` en un navegador con la consola (F12) abierta: no tiene que haber errores de *Content Security Policy*.

## 7. Dominio o solo IP: qué cambia en Caddy
`infra/Caddyfile` usa `{$DOMINIO}` como dirección del sitio; Caddy decide el certificado según ese valor:
| Caso | `DOMINIO=` | Certificado | Qué ve el profesor |
|---|---|---|---|
| Dominio con DNS público apuntando al servidor y puertos 80/443 abiertos desde internet | `aima.institucion.org` | Let's Encrypt/ZeroSSL automático (sin ensayar) | Candado normal |
| Dominio solo interno, o puertos no accesibles desde internet | `aima.institucion.local` + agregar `tls internal` dentro del bloque del sitio en `infra/Caddyfile` | CA interna de Caddy | Advertencia del navegador ("Avanzado → continuar") |
| Solo IP | `203.0.113.10` | CA interna de Caddy, automático (probado en T-20a: `issuer: local`) | Advertencia del navegador |
| Solo HTTP (último recurso) | `http://203.0.113.10` + `SESION_COOKIE_SECURE=false` | Ninguno; escucha solo en :80 (config probada con `caddy adapt`) | Sin cifrado: **no** es aceptable con datos reales; solo para la demo sintética |

Para evitar la advertencia con IP o dominio interno, se puede instalar en el navegador la CA raíz de Caddy: `docker compose cp proxy:/data/caddy/pki/authorities/local/root.crt ./caddy-root.crt` (es un certificado público, no un secreto). Con un dominio con DNS público y Let's Encrypt, revisar `docker compose logs proxy | grep -i certificate`: tiene que aparecer `certificate obtained successfully` con un issuer `acme`. Si falla (puertos cerrados desde internet), pasar al caso `tls internal`.

HSTS: la SPA manda `Strict-Transport-Security` de un año. Con un dominio propio es lo correcto, pero no conviene probar con `DOMINIO` apuntando a un nombre que después se quiera servir por HTTP (ADR-017, limitaciones). Los navegadores ignoran HSTS en las IP.

## 8. Firewall (sin ensayar; **no ejecutar sin revisar**)
Cuidado: un `ufw enable` mal hecho corta el SSH. Antes de habilitarlo, confirmar el puerto de SSH (`sudo ss -ltnp | grep sshd`).
```bash
sudo ufw allow 22/tcp           # o el puerto que use SSH
sudo ufw allow 80,443/tcp
sudo ufw allow 443/udp          # HTTP/3 (Caddy publica 443/udp); opcional
sudo ufw status verbose         # revisar que la regla de SSH esté ANTES de habilitar
sudo ufw --force enable         # sin --force pregunta "may disrupt existing ssh connections (y|n)"
sudo ufw status verbose
```
Docker publica sus puertos con reglas propias de iptables que **saltean ufw**: lo que protege a PostgreSQL y a Ollama es que no publican puertos (en `docker compose ps`, `db` y `ollama` muestran solo `5432/tcp` y `11434/tcp`, sin `0.0.0.0:...->`). Nunca usar `docker-compose.dev.yml` en el servidor. Comprobación desde otra máquina: `nc -zv SERVIDOR 5432` y `nc -zv SERVIDOR 11434` tienen que fallar.

## 9. Si algo falla
| Síntoma | Causa probable | Qué hacer |
|---|---|---|
| `ports are not available ... :80` | Otro servicio (Apache, nginx, IIS) tiene el puerto | `sudo ss -ltnp \| grep :80`; usar `PROXY_HTTP_PUERTO=8080` o parar ese servicio si la institución lo autoriza |
| `backend` reinicia en bucle | `.env` incompleto o con placeholder | `docker compose logs backend \| tail -20`: el mensaje dice qué variable falta (sin mostrar valores) |
| `/api/v1/salud` → 502 | Backend caído o todavía arrancando | `docker compose ps`, `docker compose logs backend` |
| Salud con `db: error` (503) | Base caída o `DATABASE_URL` sin la misma contraseña que `DB_PASSWORD` | Corregir `.env` y `docker compose up -d backend worker` |
| Salud con `ia: error` | Ollama caído o modelos sin bajar | `docker compose logs ollama ollama-init`; `docker compose up -d ollama-init` |
| Versiones que quedan en `CARGADA` | Worker caído, arrancado antes de la migración o IA caída (reintenta con backoff de 60 y 120 s) | `docker compose logs worker`; si la IA está ok, `docker compose restart worker` |
| Sugerencia en `PENDIENTE_SUGERENCIA` (EX-03) | Modelo en frío o timeout corto | Revisar `ia-precarga` y `ollama ps`; volver a medir (paso 4.3) y subir `IA_TIMEOUT_S`. Con el circuito abierto, esperar 60 s y usar "Reintentar" |
| 429 en el login para todos | Subred de Compose fuera de `PROXIES_CONFIABLES` | Sección 4, verificación de la subred |
| Pantalla en blanco | `frontend/dist` vacío o CSP | `ls frontend/dist`; consola del navegador |
| Certificado público no se obtiene | DNS o puertos cerrados desde internet | `docker compose logs proxy`; pasar a `tls internal` |
| La app no lee un cambio de `.env` | Los contenedores leen `.env` solo al crearse | `docker compose up -d backend worker` (no alcanza con `restart`) |

Comandos destructivos (`docker compose down -v`, borrar volúmenes, reinstalar el servidor) **no** forman parte del runbook: borran la base, los documentos cargados y los modelos. Si alguno parece necesario, consultarlo antes con la desarrolladora.

## 10. Checklist final
- [ ] `docker compose ps`: todo `Up`, backend `healthy`; solo `proxy` publica puertos (`db` y `ollama` sin `->`).
- [ ] `docker compose run --rm backend alembic current` = `0007 (head)`; seed corrido (antes de levantar la app).
- [ ] `IA_TIMEOUT_S` fijado con la sugerencia en caliente de `verificar-ollama.sh` N=10 (medido antes de levantar `ia-precarga`) y la salida guardada. Con todos los documentos de la demo cargados, el humo no debe tardar más del 70 % de `IA_TIMEOUT_S` por sugerencia; si no, subirlo (en la PC pasó de 23 a 35 s al crecer el corpus).
- [ ] `ia-precarga` con `200` en sus logs; `ollama ps` con los dos modelos cargados.
- [ ] `python3 infra/humo.py --url https://DOMINIO --logs` → `HUMO OK`.
- [ ] Documentos de la demo en Indexada (sección 5).
- [ ] Cabeceras verificadas y consola del navegador sin errores de CSP.
- [ ] `API_DOCS_HABILITADA=false` (si se encendió para la captura, apagarlo y correr `up -d backend`).
- [ ] Firewall: solo SSH, 80 y 443.
- [ ] Probado desde **otra** red (el celular con datos móviles) que la URL abre.
- [ ] Para el profesor, en el documento de entrega:
  **URL:** `https://DOMINIO` · **Usuarios:** `operador1` (operador), `supervisor1` (supervisor), `referente1` (documentación), `auditor1` (auditoría) · **Contraseña:** la de `LOGIN_MOCK_PASSWORD` · si la URL es una IP o un dominio interno: aclarar que hay que aceptar la advertencia del certificado.
