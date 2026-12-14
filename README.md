# AIMA — Asistente Inteligente Mesa de Ayuda

Sistema RAG on-premise con control histórico de vigencia normativa para la Mesa de Ayuda de una Obra Social Provincial.
Etapa 1 (piloto): módulo **SIA – Sistema Asistencial**.

> Trabajo de Fin de Ciclo — Curso de IA para Programadores (UTN FRBA). Entrega 2: aplicación real desplegada.
> El repositorio funciona **exclusivamente con datos sintéticos** (mocks): no contiene documentación ni datos reales de la institución.

## Enlaces de la entrega (completar)

| Recurso | URL |
|---|---|
| Repositorio | https://github.com/Rchaile/CursoIA |
| Aplicación en vivo | https://... |
| Swagger / OpenAPI | https://.../api/docs (solo con `API_DOCS_HABILITADA=true`) |
| Video demo (opcional, ≤ 3 min) | https://... |

## Qué hace

1. El operador registra una consulta (canal, solicitante, área, **fecha del problema**, texto).
2. El sistema anonimiza el texto, recupera fragmentos de documentación **vigente a la fecha del problema** y casos históricos aprobados, y un LLM local redacta una sugerencia **citando fuentes**.
3. El operador acepta, corrige, resuelve a mano o deriva a Nivel 2.
4. Supervisores / referentes aprueban respuestas → entran a la base de conocimiento y mejoran futuras sugerencias.

## Stack

| Capa | Tecnología |
|---|---|
| Frontend | React + TypeScript (Vite) |
| Backend + workers | Python 3.12 + FastAPI + SQLAlchemy 2 + Alembic |
| Base de datos | PostgreSQL 16 + pgvector (vectores) + tsvector (texto completo) |
| IA local | Ollama: LLM 3B–8B cuantizado + embeddings `bge-m3` |
| Anonimización | Reglas regex propias (DNI, CUIL, afiliado, matrícula, teléfono); sin NER en esta etapa (ADR-014) |
| Extracción | pypdf (PDF con texto), CSV/TXT nativo. OCR (Tesseract) diferido (ADR-011, T-31): imágenes y PDF escaneados van a revisión manual (EX-09) |
| Despliegue | Docker Compose en VPS Linux + reverse proxy HTTPS |

## Documentación

| Archivo | Contenido |
|---|---|
| [CLAUDE.md](CLAUDE.md) | Reglas para asistentes de IA que trabajen en el repo (co-work) |
| [docs/01-vision-alcance.md](docs/01-vision-alcance.md) | Problema, objetivos, alcance de la Etapa 1 y del MVP de entrega |
| [docs/02-requerimientos.md](docs/02-requerimientos.md) | Actores, CU, HU, RF, RNF y excepciones, priorizados para el MVP |
| [docs/03-arquitectura.md](docs/03-arquitectura.md) | Componentes, límites IA vs. lógica determinística, stack justificado |
| [docs/04-modelo-datos.md](docs/04-modelo-datos.md) | Esquema PostgreSQL + pgvector, estados y reglas de integridad |
| [docs/05-api.md](docs/05-api.md) | Endpoints REST y contratos internos |
| [docs/06-rag-ia.md](docs/06-rag-ia.md) | Pipeline de ingesta, recuperación con vigencia, prompt, confianza, gateway |
| [docs/07-seguridad.md](docs/07-seguridad.md) | Anonimización, permisos, OWASP, secretos |
| [docs/08-ux-pantallas.md](docs/08-ux-pantallas.md) | Pantallas, navegación, mensajes y heurísticas de Nielsen |
| [docs/09-plan-implementacion.md](docs/09-plan-implementacion.md) | Plan día por día y estrategia de commits |
| [docs/10-pruebas.md](docs/10-pruebas.md) | Casos de prueba y datos sintéticos |
| [docs/11-despliegue.md](docs/11-despliegue.md) | Docker Compose, VPS, variables de entorno, logs |
| [docs/12-checklist-entrega2.md](docs/12-checklist-entrega2.md) | Mapeo contra la rúbrica de la Entrega 2 |
| [docs/13-decisiones.md](docs/13-decisiones.md) | Registro de decisiones (ADR) y desvíos respecto del diseño |
| [docs/14-registro-cowork.md](docs/14-registro-cowork.md) | Bitácora de uso de IA durante el desarrollo |
| [docs/15-orquestacion.md](docs/15-orquestacion.md) | Orquestador + agentes especializados: roles, ciclo, formatos de brief y reporte |
| [docs/16-runbook-servidor.md](docs/16-runbook-servidor.md) | Instalación en el servidor Linux paso a paso, probada en el ensayo local |
| [docs/17-traspaso.md](docs/17-traspaso.md) | Traspaso: estado, reglas de trabajo y próximas tareas para retomar desde otra sesión de IA |
| [docs/19-documento-final.md](docs/19-documento-final.md) | Documento de la Entrega 2 (borrador, T-29) |
| [docs/20-instalacion-servidor.md](docs/20-instalacion-servidor.md) | Guía de instalación en el servidor para el equipo |
| [TAREAS.md](TAREAS.md) | Tablero de tareas que gestiona el orquestador |

## Desarrollo con agentes (Claude Code)
```text
/estado            # tablero y ruta crítica
/orquestar plan    # estado sin delegar
/orquestar dia 0   # qué se hace hoy y en qué orden
/orquestar         # tomar la próxima tarea, delegar, verificar y proponer commit
/orquestar T-06    # trabajar una tarea concreta
```
Agentes en `.claude/agents/`: datos-db, backend-api, ia-rag, seguridad-privacidad, frontend-ux, devops, qa-pruebas, revisor, documentador-entrega.

## Arranque rápido (local)

```bash
cp .env.example .env                  # completar secretos (DB_PASSWORD, SECRET_KEY, LOGIN_MOCK_PASSWORD)

# 1. Base de datos + Ollama + descarga de modelos (la primera vez tarda varios minutos)
docker compose up -d
docker compose logs -f ollama-init    # esperar "Modelos disponibles"

# 2. Verificar la IA y medir latencias
bash infra/verificar-ollama.sh

# 3. Frontend (build estático que sirve Caddy)
npm --prefix frontend ci && npm --prefix frontend run build

# 4. Aplicación completa (incluye la precarga del modelo, ia-precarga)
docker compose --profile app up -d --build
docker compose exec backend alembic upgrade head
docker compose exec backend python -m app.scripts.seed

# 5. Prueba de humo (salud, ingesta, consulta con sugerencia real, cierre)
python infra/humo.py --url https://localhost --logs
```
Con GPU NVIDIA: `docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d`.
Si el puerto 80 está ocupado (Windows/IIS), definir `PROXY_HTTP_PUERTO=8080` en `.env`.
Instalación en el servidor paso a paso: [docs/16-runbook-servidor.md](docs/16-runbook-servidor.md).

- App: https://localhost
- Swagger: apagado por defecto; con `API_DOCS_HABILITADA=true` queda en https://localhost/api/docs.
- Usuarios de prueba (login mock): ver `docs/10-pruebas.md`.

## Equipo

Ver ficha técnica en la Primera Entrega. Desarrollo de la Etapa 1: una desarrolladora con asistencia de IA (ver `docs/14-registro-cowork.md`).
