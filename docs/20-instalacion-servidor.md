# 20 · Guía de instalación en el servidor

Para quien publica AIMA. Son pasos en orden, para un servidor **Debian 12 o más nuevo**. Si algo no coincide con lo esperado, el detalle y los casos especiales están en el [runbook técnico](16-runbook-servidor.md).

**Tiempo estimado:** 1 a 2 horas; lo que más demora es la descarga de los modelos (unos 3 GB, u 8 GB con el modelo más grande).

> **Estado de la guía (15/12/2026).** El recorrido se ensayó completo en la PC de desarrollo con la versión del 4/12; los cambios posteriores se probaron por separado. No se pudo probar lo propio del servidor: instalación en Debian, certificado público, firewall y placa de video.

## Antes de empezar
| Hace falta | Mínimo | Recomendado |
|---|---|---|
| Memoria | 8 GB libres (modelo de 3B) | 16 GB o más: hace falta para el modelo de 7B, el que cita bien |
| Procesador | 4 núcleos con `avx2` | 8 o más |
| Disco | 20 GB libres | 40 GB |
| Placa de video | No es obligatoria | NVIDIA: sin ella, una sugerencia tarda entre 10 y 40 segundos |
| Red | Puertos 80 y 443 abiertos y salida a internet | Un dominio que apunte al servidor |
| Acceso | Usuario con `sudo` por SSH | |

**Tres reglas:**
1. Cargar **solo los documentos de ejemplo** del repositorio. Ningún documento real ni dato de afiliados.
2. El archivo `.env` tiene las contraseñas: no subirlo, no copiarlo en un chat ni mostrarlo en una captura.
3. No correr `docker compose down -v`: borra la base, los documentos y los modelos.

## Paso 1 · Preparar Debian e instalar Docker
Ver la versión, instalar los programas básicos y comprobar si ya hay un Docker:
```bash
grep PRETTY_NAME /etc/os-release
sudo apt-get update
sudo apt-get install -y ca-certificates curl git openssl nano python3
docker compose version
```
**Si aparece `sudo: command not found`:** entrar como administrador con `su -`, correr `apt-get install -y sudo` y `usermod -aG sudo USUARIO` (con el usuario propio), y volver a entrar por SSH.

**Si ya hay un Docker instalado**, no reinstalarlo: puede estar en uso por otro sistema. Si muestra Compose 2.24 o más nuevo, pasar al paso 2; si no, consultar con quien administra el servidor.

Si el último comando dio error, no hay Docker. Instalarlo:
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

Comprobar que se descargó la última versión:
```bash
ls backend/alembic/versions | tail -1
```
**Tiene que verse:** un archivo que contiene `_0007_`. Si termina en otro número, falta subir cambios al repositorio: avisar a la desarrolladora antes de seguir.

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
| `IA_REINICIO` | `unless-stopped`: la IA vuelve sola si se reinicia el servidor |
| `OLLAMA_NUM_PARALLEL` | `1` con 8 GB de memoria o sin placa de video; si no, `2` |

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
docker compose run --rm backend alembic current
```
**Tiene que verse:** `0007 (head)` en el último comando.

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

**Firewall.** Debian no trae `ufw` instalado. Si el firewall lo maneja la institución o el proveedor, pedir que abran 80 y 443 y saltear esto. Si se usa `ufw`, habilitar SSH **antes** de activarlo para no quedarse afuera (cambiar `22` si SSH usa otro puerto):
```bash
sudo ufw allow 22/tcp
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

### Prueba general, a mano
Son unos 20 minutos. Usar solo datos inventados. Ver la contraseña de prueba con `grep ^LOGIN_MOCK_PASSWORD= .env`: es la misma para todos los usuarios.

| N.º | Usuario | Qué hacer | Tiene que verse | ☐ |
|---|---|---|---|---|
| 1 | — | Abrir la dirección desde el celular **con datos móviles** | La pantalla de ingreso | ☐ |
| 2 | — | Entrar con una contraseña equivocada | Un mensaje que no dice cuál de los dos datos falló | ☐ |
| 3 | `referente1` | Abrir Documentos | Los ejemplos en estado Indexada | ☐ |
| 4 | `operador1` | Registrar una consulta con un nombre y un DNI **inventados** y pedir la sugerencia | Una respuesta con cita; en "Texto anonimizado", `<DNI>` en lugar del número | ☐ |
| 5 | `operador1` | Abrir la fuente citada con "Ver documento" | El documento original, en otra pestaña | ☐ |
| 6 | `operador1` | Corregir la sugerencia y registrar la respuesta | Estado Respondida | ☐ |
| 7 | `operador1` | En la bandeja, tocar **No se resolvió** y escribir un motivo | Vuelve a En análisis, con la respuesta anterior en el historial | ☐ |
| 8 | `operador1` | Resolver a mano y después Cerrar | Estado Cerrada | ☐ |
| 9 | `operador1` | Registrar otra consulta, pedir la sugerencia y derivarla; después registrar el retorno | Derivada a Nivel 2 y luego En análisis | ☐ |
| 10 | `operador1` | Preguntar algo ajeno a los documentos | "No encontré documentación que respalde una respuesta" | ☐ |
| 11 | `referente1` | En Aprobaciones, aprobar el caso que quedó pendiente en el paso 8 | Estado Aprobada y, al rato, indexado | ☐ |
| 12 | `supervisor1` | Abrir el Tablero y una consulta ajena | Los totales del período; la consulta ajena, en solo lectura | ☐ |
| 13 | `auditor1` | Abrir Auditoría | Las acciones anteriores, sin textos de las consultas | ☐ |
| 14 | — | `docker compose stop ollama`; registrar una consulta y pedir la sugerencia; después `docker compose start ollama` | La consulta queda guardada como Pendiente de sugerencia y se puede resolver a mano | ☐ |

Si algo no coincide, anotar el número de prueba, la hora y una captura.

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
