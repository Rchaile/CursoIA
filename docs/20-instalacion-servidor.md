# 20 · Guía de instalación en el servidor

Para quien publica AIMA. Son pasos en orden, para un servidor **Linux (Ubuntu o Debian)**. Si algo no coincide con lo esperado, el detalle y los casos especiales están en el [runbook técnico](16-runbook-servidor.md).

**Tiempo estimado:** 1 a 2 horas; lo que más demora es la descarga de los modelos (unos 3 GB, u 8 GB con el modelo más grande).

> **Estado de la guía.** El recorrido se ensayó completo en la PC de desarrollo. No se pudo probar lo propio del servidor: instalación de Docker en Linux, certificado público, firewall y placa de video.

## Antes de empezar
| Hace falta | Mínimo | Recomendado |
|---|---|---|
| Memoria | 8 GB libres | 16 GB o más |
| Procesador | 4 núcleos con `avx2` | 8 o más |
| Disco | 20 GB libres | 40 GB |
| Placa de video | No es obligatoria | NVIDIA: sin ella, una sugerencia tarda entre 10 y 40 segundos |
| Red | Puertos 80 y 443 abiertos y salida a internet | Un dominio que apunte al servidor |
| Acceso | Usuario con `sudo` por SSH | |

**Tres reglas:**
1. Cargar **solo los documentos de ejemplo** del repositorio. Ningún documento real ni dato de afiliados.
2. El archivo `.env` tiene las contraseñas: no subirlo, no copiarlo en un chat ni mostrarlo en una captura.
3. No correr `docker compose down -v`: borra la base, los documentos y los modelos.

## Paso 1 · Instalar Docker
```bash
curl -fsSL https://get.docker.com | sh
sudo usermod -aG docker "$USER"
```
Cerrar la sesión SSH, volver a entrar y comprobar:
```bash
docker run --rm hello-world
docker compose version
```
**Tiene que verse:** el saludo de Docker y una versión de Compose **2.24 o más nueva**.

## Paso 2 · Descargar el proyecto
```bash
git clone https://github.com/Rchaile/CursoIA.git ~/AIMA
cd ~/AIMA
```
Mientras el repositorio sea privado, `git` pide usuario y un token de GitHub. Si se hace público antes, no pide nada. **Todos los comandos que siguen se corren desde `~/AIMA`.**

## Paso 3 · Configurar
Crear el archivo de configuración con contraseñas generadas en el momento:
```bash
cp .env.example .env && chmod 600 .env
DBP=$(openssl rand -hex 24); SK=$(openssl rand -hex 32); LMP=$(openssl rand -hex 12)
sed -i "s|^DB_PASSWORD=.*|DB_PASSWORD=$DBP|; \
        s|^DATABASE_URL=.*|DATABASE_URL=postgresql+psycopg://aima_app:$DBP@db:5432/aima|; \
        s|^SECRET_KEY=.*|SECRET_KEY=$SK|; \
        s|^LOGIN_MOCK_PASSWORD=.*|LOGIN_MOCK_PASSWORD=$LMP|" .env
unset DBP SK LMP
```
Después abrirlo con `nano .env` y revisar:

| Variable | Qué poner |
|---|---|
| `DOMINIO` | El dominio **sin** `https://` (p. ej. `aima.ejemplo.org`). Si no hay dominio, la IP del servidor |
| `IA_MODELO_LLM` | `qwen2.5:7b-instruct` con 16 GB de memoria o más: cita mucho mejor. Con menos, dejar `qwen2.5:3b-instruct` |
| `IA_TIMEOUT_S` | `120` por ahora; se ajusta en el paso 6 |
| `IA_CPUS` | `0` si el servidor es solo para AIMA. Si lo comparte con otros sistemas, la mitad de los núcleos |
| `OLLAMA_NUM_PARALLEL` | `1` con 8 GB de memoria; si no, `2` |

**Sobre el dominio:** con un dominio público que ya apunte al servidor, el certificado se obtiene solo. Con una IP o un dominio interno, el navegador muestra una advertencia que hay que aceptar; el caso del dominio interno necesita un cambio más ([runbook, sección 7](16-runbook-servidor.md)).

## Paso 4 · Preparar la interfaz
```bash
docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD/frontend:/app" -w /app node:22.23.5-alpine \
  sh -c "npm ci --no-audit --no-fund && npm run build"
ls frontend/dist/index.html
```
**Tiene que verse:** `frontend/dist/index.html`.

## Paso 5 · Base de datos y modelos
¿El servidor tiene placa NVIDIA? Ver antes la [sección 4.4, opción B, del runbook](16-runbook-servidor.md): cambia los comandos desde acá.
```bash
docker compose up -d db ollama ollama-init
docker compose logs -f ollama-init
```
Esperar `Modelos disponibles` y salir con Ctrl+C. Después crear las tablas y los usuarios de prueba:
```bash
docker compose run --rm backend alembic upgrade head
docker compose run --rm backend python -m app.scripts.seed
```

## Paso 6 · Medir la IA
```bash
N=10 bash infra/verificar-ollama.sh | tee ~/medicion-ollama.txt
```
Al final sugiere un valor de `IA_TIMEOUT_S`: ponerlo en `.env`. Con el modelo de 7B y sin placa de video no bajar de `120`, que es lo que se usó en las pruebas. Guardar el archivo: sirve como evidencia.

## Paso 7 · Encender la aplicación
```bash
docker compose --profile app up -d --build
docker compose ps
```
**Tiene que verse:** `db`, `ollama` y `backend` en `healthy`; `worker`, `proxy`, `login-mock` e `ia-precarga` en `Up`; `ollama-init` terminado. Solo `proxy` tiene que mostrar puertos publicados (`0.0.0.0:443->`).

Si el servidor usa `ufw`, habilitar SSH **antes** de activarlo para no quedarse afuera:
```bash
sudo ufw allow OpenSSH
sudo ufw allow 80,443/tcp
sudo ufw enable
```

## Paso 8 · Cargar los ejemplos y probar
Reemplazar `DOMINIO` por el valor del paso 3. Con certificado público, agregar `--verificar-tls` a los dos comandos:
```bash
python3 infra/humo.py --url https://DOMINIO --logs
python3 infra/cargar_demo.py --url https://DOMINIO
```
**Tiene que verse:** `HUMO OK`. La prueba recorre ingreso, documentos, consulta, sugerencia y cierre.

Después, a mano:
- [ ] Abrir la dirección desde el celular **con datos móviles**, no con el wifi del lugar.
- [ ] Ver la contraseña de prueba con `grep ^LOGIN_MOCK_PASSWORD= .env`. Es la misma para todos los usuarios.
- [ ] `operador1`: registrar una consulta y pedir una sugerencia.
- [ ] `supervisor1`: ver el tablero.
- [ ] `referente1`: ver los documentos en estado Indexada.
- [ ] `auditor1`: ver los registros de auditoría.

## Paso 9 · Anotar los datos de la publicación
Completar la sección **"Datos de la publicación"** del [documento final](19-documento-final.md):

| Dato | De dónde sale |
|---|---|
| Estado | Abrir `https://DOMINIO/api/v1/salud` |
| Sistema, núcleos y memoria | `grep PRETTY_NAME /etc/os-release; nproc; free -h` |
| Placa de video | `nvidia-smi` (si el comando no existe, no tiene) |
| Modelo y tiempo máximo | `grep -E '^IA_(MODELO_LLM\|TIMEOUT_S)=' .env` |
| Tiempo de una sugerencia | Valor `ms` de `docker compose logs backend \| grep ia.generar`, dividido por 1.000 |
| Versión publicada | `git rev-parse --short HEAD` |
| Captura de Ollama | `docker compose exec ollama ollama ps` |

La contraseña de prueba va **solo** en el Word que recibe la cátedra.

## Actualizar a una versión nueva
Hacer antes un respaldo. Después:
```bash
git pull
docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD/frontend:/app" -w /app node:22.23.5-alpine \
  sh -c "npm ci --no-audit --no-fund && npm run build"
docker compose --profile app build
docker compose run --rm backend alembic upgrade head
docker compose --profile app up -d
```
Si solo se cambió `.env`, alcanza con `docker compose --profile app up -d`. `docker compose restart` **no** toma los cambios.

## Respaldo
Guarda la base y los archivos originales. Copiar los dos archivos **fuera** del servidor:
```bash
mkdir -p ~/respaldos && chmod 700 ~/respaldos
docker compose exec -T db pg_dump -U aima_app -Fc aima > ~/respaldos/base-$(date +%F).dump
docker compose exec -T backend tar -C /data -czf - archivos > ~/respaldos/archivos-$(date +%F).tgz
```
Guardar también una copia de `.env` en un lugar seguro. La restauración no está ensayada: pedir ayuda antes de intentarla sobre el servidor en uso.

## Problemas comunes
| Qué se ve | Qué hacer |
|---|---|
| `ports are not available` o `address already in use` | Otro programa usa el puerto: `sudo ss -ltnp \| grep -E ':(80\|443) '` |
| La página no abre desde afuera | Revisar que 80 y 443 estén abiertos en el firewall del proveedor y que el dominio apunte al servidor |
| El navegador avisa que el sitio no es seguro | Normal con IP. Con dominio: `docker compose logs proxy \| grep -i certificate` |
| Pantalla en blanco | Repetir el paso 4 |
| `backend` se reinicia solo | `docker compose logs backend --tail 20` dice qué falta en `.env` |
| La sugerencia queda "Pendiente" | La IA tardó más que `IA_TIMEOUT_S`: subirlo y correr `docker compose --profile app up -d` |
| Un documento queda "Para revisión" | Leer el motivo en la pantalla. Si se cortó o falló la IA, usar **Continuar indexación** |
| El servidor se pone muy lento al indexar | Bajar `IA_CPUS` y correr `docker compose --profile app up -d` |
| Se reinició el servidor | Los servicios vuelven solos; comprobar con `docker compose ps` |

Más casos en la [sección 9 del runbook](16-runbook-servidor.md).
