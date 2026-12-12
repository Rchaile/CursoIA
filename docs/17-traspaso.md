# 17 · Traspaso: cómo retomar AIMA desde otra cuenta o asistente de IA

> **Leer primero.** Este documento resume el estado al **2026-12-05** para que otra sesión de IA (otra cuenta de Claude Code, Cursor u otro asistente) pueda terminar el proyecto sin el historial de conversación. Complementa a `CLAUDE.md` (reglas no negociables), `TAREAS.md` (tablero) y `docs/15-orquestacion.md` (protocolo). Ante una duda, **la documentación manda**.

## 1. Fechas y prioridades

| Fecha | Qué |
|---|---|
| hasta 2026-12-08 | Todo se prepara y ensaya **en la PC** de la desarrolladora (Windows 11 + Docker Desktop). Evidencias y video también salen de la PC |
| **2026-12-09** | Recién ese día está disponible el **servidor Linux** (características desconocidas). Instalación con `docs/16-runbook-servidor.md` |
| **2026-12-10** | **Entrega.** La URL viva vale 30 % de la nota |

**Ruta crítica restante:** T-26 (evaluación RAG, puede ser reducida) → T-28 (evidencias) → T-29 (documento final) → T-20 (servidor, 9/12) → T-30 (verificación final). T-27 (tablero, visor de auditoría) y T-31 (OCR) son **opcionales** y pueden quedar como trabajo futuro.

La desarrolladora tiene **tokens semanales limitados**: priorizar la ruta crítica, delegar con modelos económicos (Sonnet) cuando alcance, una sola pasada de verificación por tarea, y hacer uno mismo los cambios chicos de docs.

## 2. Estado (qué está hecho)

`TAREAS.md` es la fuente de verdad. Al 2026-12-05 están **HECHAS**: T-01 a T-19, T-21 a T-25, más:
- **T-20a** (ensayo de despliegue local, commit `501e346`): stack completo con Ollama real, `infra/humo.py`, runbook `docs/16`.
- **Ajustes de prueba** (commit `7e1a348`): editar consulta (`PATCH /consultas/{id}`), re-pedir sugerencia en `EN_ANALISIS`, ingesta de documentos no bloqueante (ADR-018).
- **Identidad visual** (commit `c962b29`): logo en `frontend/src/assets/`, paleta en variables CSS, favicon; insignias de estado con el esquema original.

Pantallas implementadas: 0 (ingreso), 1 (bandeja), 2 (nueva consulta), 3 (detalle + sugerencia + resolución + edición), 5 (confirmaciones), 6 (bandeja de aprobación de conocimiento), 7 (documentos). Pendiente opcional: tablero/indicadores y visor de auditoría (T-27). Como referencia visual para un tablero, la desarrolladora aportó un prototipo con datos ficticios (paleta `#092d59 / #087bd5 / #35b9e8`); un tablero real necesita un endpoint de reportes con datos reales.

Tests al 2026-12-05: backend **2196 passed** (con Postgres temporal), frontend **616 passed** (Vitest + axe).

## 3. Reglas de trabajo de la desarrolladora (no están en el código)

1. **Una tarea de `TAREAS.md` a la vez.** No paralelizar tareas distintas.
2. **Commit solo con su "Ok, commiteá" explícito.** Formato `tipo(módulo): descripción` en español; nunca squashear (el historial es evidencia evaluada). Marcar la tarea `HECHA` en `TAREAS.md` y agregar fila en la **Bitácora de delegaciones** (`TAREAS.md` usa CRLF: editarlo preservando los finales de línea).
3. **Antes de cada commit:** `SKIP=gitleaks python -m pre_commit run --all-files` (el CI de GitHub corre esos hooks; ya falló una vez por `end-of-file-fixer`). Además `pytest`, `ruff` y `npm --prefix frontend test -- --run`.
4. **Docs siempre al día:** cada tarea actualiza **todos** los `docs/` afectados (contratos en 04/05, seguridad en 07, pantallas en 08, pruebas en 10, ADR en 13) y registra en `docs/14-registro-cowork.md` cuando hubo que corregir algo propuesto por la IA (fila con "sin commit (T-xx en revisión)" que se reemplaza por el commit).
5. **Push:** remoto `origin` = `https://github.com/Rchaile/CursoIA.git`. Por defecto ella hace `git push`; avisarle en cada hito. Si lo pide explícitamente, se puede pushear desde la sesión (las credenciales están guardadas en su PC). Después, revisar que el CI (Actions) quede en verde.
6. **Decisiones de producto son de ella:** acciones de auditoría nuevas, estados, mensajes, reglas de anonimización. Proponer con una recomendación y esperar su respuesta. Respuestas breves y en español.
7. **Nunca** pedir ni manejar sus contraseñas/tokens; ella carga secretos y autentica. Nunca commitear `.env`, documentos reales, DNIs reales ni dumps.

## 4. Decisiones recientes que hay que respetar

| Tema | Decisión (fecha) | Dónde |
|---|---|---|
| Mesa compartida | Cualquier OPERADOR actúa sobre cualquier consulta; SUPERVISOR solo lectura en consultas | ADR-015 |
| EX-08 desde PENDIENTE_SUGERENCIA | Sin transición, el texto no se persiste | ADR-016 |
| Rate limit | En memoria, ventana deslizante; login cuenta solo fallidos; 429 no se audita | ADR-017 |
| Asunto de la consulta | Obligatorio (3-120), anonimizado; con dato personal → 422 `ASUNTO_CON_DATOS_PERSONALES` | docs/05 |
| Conocimiento | Autor/redactor no aprueba ni rechaza (403 `SEGREGACION_FUNCIONES`); motivo de rechazo **anonimizado** (422 `MOTIVO_CON_DATOS_PERSONALES` si incompleto); embedding solo de la pregunta | docs/05, 07 |
| Documentos (2026-12-05) | "La anonimización tiene que estar en la consulta, no en el documento estrictamente": los residuales no bloquean la ingesta; solo EX-09 y `TEXTO_EXCEDIDO` | ADR-018 |
| Editar consulta (2026-12-05) | `ABIERTA`/`PENDIENTE_SUGERENCIA`/`EN_ANALISIS`; no cambia el estado; descarta la sugerencia si cambian texto/fecha/módulo; auditoría `CONSULTA_MODIFICADA` | docs/05, 07 |
| Re-pedir sugerencia | En `EN_ANALISIS` solo si ninguna sugerencia es utilizable | docs/05 |
| Insignias de estado | Esquema original (neutro/ámbar/verde/rojo); el "todo azul" se descartó | docs/08 |
| Tipografía | Fuente del sistema (sin fuentes externas por CSP) | docs/08 |

## 5. Entorno local de la desarrolladora

- **Stack:** proyecto compose `aima` (`aima-db-1`, `aima-ollama-1` con `bge-m3`, `qwen2.5:7b-instruct` (en uso) y `qwen2.5:3b-instruct`, más el perfil `app`: login-mock, backend, worker, proxy Caddy, `ia-precarga`). Hay que tener **Docker Desktop abierto**.
- **URL local:** `https://localhost` (certificado interno de Caddy; aceptarlo en el navegador). El puerto 80 lo ocupa IIS de Windows, por eso en su `.env` `PROXY_HTTP_PUERTO=8080`.
- **`IA_MODELO_LLM=qwen2.5:7b-instruct` e `IA_TIMEOUT_S=120`** en su `.env` local (ADR-019; en CPU las sugerencias tardan ~40 s y algunas más de un minuto). Para volver al 3B: `qwen2.5:3b-instruct` y `35`, y recrear `backend`, `worker` e `ia-precarga`. En el servidor se mide de nuevo (runbook 4.3).
- **Usuarios de prueba:** `operador1`, `supervisor1`, `referente1`, `auditor1`, `admin1`; la contraseña es `LOGIN_MOCK_PASSWORD` del `.env` (no copiarla en docs ni en el chat).
- **Datos cargados en `aima-db-1`:** Manual SIA v1/v2, Normativa Internación v1 y "Autorizaciones" indexados, y consultas sintéticas de prueba. **Los tests nunca usan `aima-db-1`**: usan un contenedor temporal.
- Node local 18.15 (el proyecto pide ≥ 20; funciona, pero conviene actualizar).
- `.claude/launch.json` (sin trackear) define el preview `frontend-mocks` en el puerto 5174 (`npm --prefix frontend run dev -- --port 5174`), con datos de prueba sin backend.

## 6. Comandos para retomar

```bash
# Stack completo (PC o servidor)
npm --prefix frontend ci && npm --prefix frontend run build    # Caddy sirve frontend/dist (montado de solo lectura)
docker compose --profile app up -d --build
docker compose run --rm backend alembic upgrade head            # última migración: 0006
docker compose run --rm backend python -m app.scripts.seed      # idempotente
python infra/humo.py --url https://localhost --logs             # debe terminar en HUMO OK

# Tests de backend con Postgres temporal (nunca contra aima-db-1)
docker run -d --rm --name aima-test -e POSTGRES_USER=aima_test -e POSTGRES_PASSWORD=clave_de_test \
  -e POSTGRES_DB=aima_test -p 127.0.0.1:55439:5432 pgvector/pgvector:0.8.7-pg16
cd backend && AIMA_TEST_DATABASE_URL=postgresql+psycopg://aima_test:clave_de_test@127.0.0.1:55439/aima_test python -m pytest -q
docker rm -f aima-test

# Frontend y hooks
npm --prefix frontend test -- --run && npm --prefix frontend run build && npm --prefix frontend run lint
SKIP=gitleaks python -m pre_commit run --all-files
```

Para cambios de backend en el stack local: `docker compose --profile app up -d --build backend worker`. Para cambios de `.env`: `docker compose up -d backend worker`. Para el front alcanza con `npm --prefix frontend run build` y recargar (Ctrl+F5).

**Reprocesar una versión de documento trabada en `PARA_REVISION`** (no hay endpoint; solo en entorno local, con el código nuevo ya levantado): ver docs/06, sección de ingesta (UPDATE a `CARGADA` + INSERT en `trabajos`).

## 7. Próximas tareas (qué hacer y cómo)

1. **T-26 · Evaluación RAG** (`qa-pruebas`). Set `eval.jsonl` con ~10-20 preguntas sintéticas sobre los documentos de `data/sinteticos/` (respuesta esperada + fuente esperada + fecha del problema), script que mida acierto de recuperación (la fuente esperada está en el top-k con vigencia correcta) y tasa de EX-01. Usarlo para revisar `umbral_recuperacion` / `k` en `parametros` (docs/06). Si no alcanza el tiempo: documentar resultados parciales en docs/10 y la calibración como trabajo futuro.
2. **Cargar los documentos de la demo** desde la pantalla 7 con `referente1` (normativa v2, guía de errores, planilla; ver `data/sinteticos/README.md`) y volver a medir el tiempo de sugerencia.
3. **T-28 · Evidencias** (desde la PC): capturas de cada pantalla por perfil, logs `ia.generar` con tokens y ms (`docker compose logs backend`), captura de `ollama ps`, salida de `infra/verificar-ollama.sh` y del humo. Lista en docs/12, sección 3.
4. **T-29 · Documento final** (`documentador-entrega`): completar docs/12 (checklist de la rúbrica), reflexión sobre IA local (latencias medidas en docs/11, hallazgo RNF-06 en CPU), cierre de docs/14 y documento final de entrega. Actualizar README (tabla de URLs) con la URL real el 9/12.
5. **T-20 · Servidor (9/12):** seguir `docs/16-runbook-servidor.md` paso a paso (empieza con diagnóstico de hardware). Correr el humo y anotar la URL para el profesor.
6. **T-30 · Verificación final:** app viva, `/api/v1/salud`, reinicio (`docker compose restart`) y video de plan B grabado desde la PC.

## 8. Deudas conocidas (no bloquean)

- `gateway_ia/client.py` fija `keep_alive="30m"` y no lee `OLLAMA_KEEP_ALIVE` (lo compensa `ia-precarga`).
- Contador `pendientes.aprobaciones` en `SesionYo` sin implementar.
- `CasoConocimiento` no trae `consulta_id`: el número de consulta en la pantalla 6 no es link.
- Lecturas provisorias marcadas con TODO en `consultas` (`_codigo_modulo`) y `asistente` (modulos/parámetros/fragmentos).
- No hay seed de `parametros` (se usan valores por defecto del código).
- Índice `consultas(operador_id, estado)`, purga de sesiones viejas, job de frontend en CI, Node 20.
- El log `http` incluye el UUID en la ruta y no lleva usuario.
- `PATCH /consultas/{id}/clasificacion` (supervisor) sigue parcial (◐).

## 9. Cómo trabajar con el orquestador

Con Claude Code: `/estado` muestra el tablero y `/orquestar` toma la próxima tarea, la delega al agente de `.claude/agents/`, la hace verificar (`qa-pruebas` / `revisor`) y propone el commit (protocolo completo en `docs/15-orquestacion.md`). Con otro asistente: seguir el mismo ciclo a mano (brief → implementación → verificación → checkpoint con la desarrolladora → commit → `TAREAS.md` + bitácora + docs/14).
