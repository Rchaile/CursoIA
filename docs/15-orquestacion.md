# 15 · Orquestación multiagente

El desarrollo se trabaja con **un orquestador** que planifica, delega y controla, y **agentes especializados** que ejecutan. La desarrolladora es la autoridad final: aprueba cada entrega antes del commit.

Implementación: **Claude Code**. El orquestador es la sesión principal (comando `/orquestar`); los especialistas son *subagentes* definidos en `.claude/agents/`. En Claude Code un subagente no puede lanzar otros subagentes: **toda delegación pasa por el orquestador**, que es justamente el control que buscamos.

```mermaid
flowchart TB
  H([Desarrolladora]) <-->|aprueba / decide| O
  O[Orquestador<br/>/orquestar] -->|brief| DB[datos-db]
  O -->|brief| BE[backend-api]
  O -->|brief| IA[ia-rag]
  O -->|brief| SEC[seguridad-privacidad]
  O -->|brief| FE[frontend-ux]
  O -->|brief| OPS[devops]
  O -->|verifica| QA[qa-pruebas]
  O -->|verifica| REV[revisor]
  O -->|cierra| DOC[documentador-entrega]
  DB & BE & IA & SEC & FE & OPS -->|reporte| O
  QA & REV -->|veredicto| O
  O <--> T[(TAREAS.md)]
```

## Agentes
| Agente | Especialidad | Escribe en | No toca |
|---|---|---|---|
| `datos-db` | Modelos SQLAlchemy, migraciones Alembic, seed, datos sintéticos | `backend/app/modules/*/models.py`, `backend/alembic/`, `backend/app/scripts/seed.py`, `data/sinteticos/` | routers, frontend |
| `backend-api` | Servicios, routers, máquina de estados, permisos por endpoint, auditoría | `backend/app/modules/*` (salvo `asistente`, `anonimizacion`), `backend/app/core/` | gateway, recuperador, frontend |
| `ia-rag` | Gateway Ollama, recuperador con vigencia, asistente (prompt, citas, confianza), worker de ingesta | `backend/app/gateway_ia/`, `backend/app/recuperador/`, `backend/app/modules/asistente/`, `backend/app/workers/` | permisos, frontend |
| `seguridad-privacidad` | Anonimizador, sesión/login, rate limit, cabeceras, OWASP | `backend/app/modules/anonimizacion/`, `backend/app/modules/seguridad/`, `backend/app/core/ratelimit.py` | resto |
| `frontend-ux` | React + TS, pantallas, mensajes, accesibilidad, Nielsen | `frontend/` | backend |
| `devops` | Docker Compose, VPS, Caddy, logs, backups, CI | `docker-compose*.yml`, `infra/`, `.github/`, Dockerfiles | lógica de negocio |
| `qa-pruebas` | Tests pytest de los CP-xx, set de evaluación RAG, ejecución de la suite | `backend/tests/`, `data/sinteticos/eval.jsonl` | código de producción |
| `revisor` | Revisión independiente contra `CLAUDE.md` y `docs/` (solo lectura) | — | todo (solo lee) |
| `documentador-entrega` | `docs/`, registro de co-work, checklist de la Entrega 2 | `docs/`, `README.md` | código |

## Ciclo del orquestador (por tarea)
1. **Elegir**: primera tarea `PENDIENTE` de `TAREAS.md` cuyas dependencias estén `HECHA`. Respetar el día del plan.
2. **Brief**: delegar al agente indicado con el formato de brief (abajo). Solo el contexto necesario: archivos de `docs/` relevantes, criterios de aceptación, archivos permitidos.
3. **Recibir reporte** del agente (formato de reporte). Si quedó bloqueado → decidir: re-delegar, partir la tarea o preguntar a la desarrolladora.
4. **Verificar**: delegar a `qa-pruebas` (tests del CP) y a `revisor` (principios). Ambos son independientes de quien escribió el código.
5. **Corregir**: si hay hallazgos `BLOQUEANTE`, volver al paso 2 con el mismo agente (máx. 2 vueltas; después escalar a la desarrolladora).
6. **Checkpoint humano**: mostrar resumen, diff y veredictos; esperar aprobación explícita.
7. **Commit** con el mensaje sugerido (`tipo(módulo): …`), actualizar `TAREAS.md` y agregar fila en `docs/14-registro-cowork.md` si un agente propuso algo que hubo que corregir.

Paralelismo: solo entre tareas sin dependencias y **sin archivos en común** (ej. `frontend-ux` en pantalla 7 mientras `ia-rag` hace la ingesta). Ante duda, secuencial.

## Formato de brief (orquestador → agente)
```markdown
## Tarea T-XX: <título>
**Objetivo:** <una oración>
**Contexto a leer:** CLAUDE.md, docs/0X-....md (secciones …)
**Archivos permitidos:** <rutas>
**Interfaces de las que depende:** <firmas ya existentes>
**Criterios de aceptación:**
- [ ] …
- [ ] Tests: CP-xx
**Fuera de alcance:** …
**Commit sugerido:** feat(módulo): …
```

## Formato de reporte (agente → orquestador)
```markdown
## Reporte T-XX — <agente>
**Estado:** COMPLETA | PARCIAL | BLOQUEADA
**Archivos modificados:** …
**Qué se hizo:** 3–5 viñetas
**Cómo verificar:** comandos exactos
**Desvíos respecto de docs/:** ninguno | <cuál y por qué>
**Riesgos / pendientes:** …
```

## Veredicto (revisor / qa → orquestador)
```markdown
## Veredicto T-XX — <revisor|qa-pruebas>
**Resultado:** APROBADO | CON OBSERVACIONES | RECHAZADO
| Severidad | Archivo:línea | Hallazgo | Regla violada |
|---|---|---|---|
| BLOQUEANTE / MENOR | … | … | CLAUDE.md §… / docs/0X |
```

## Reglas de control
- Ningún agente edita fuera de sus **archivos permitidos**; si lo necesita, lo informa como bloqueo.
- Un contrato de `docs/05-api.md` o del esquema solo cambia con aprobación de la desarrolladora y lo actualiza `documentador-entrega`.
- El orquestador **no escribe código de producción**: coordina, verifica y commitea.
- Al final del día: `devops` despliega `main` al VPS y `documentador-entrega` actualiza el checklist.
- Evidencia para la entrega: la bitácora de delegaciones y correcciones alimenta la sección 6 (registro crítico de co-work).
