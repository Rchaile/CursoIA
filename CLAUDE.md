# CLAUDE.md — Reglas de trabajo para asistentes de IA en AIMA

Este archivo lo leen Claude Code, Cursor u otro asistente antes de tocar el código. Resume lo innegociable del diseño.
La especificación completa está en `docs/`. Ante una duda, **la documentación manda sobre la sugerencia del asistente**.

**Si retomás el proyecto en una sesión nueva (otra cuenta u otro asistente), leé primero `docs/17-traspaso.md`:** estado, fechas, reglas de trabajo de la desarrolladora, decisiones recientes y próximas tareas.

## Modo de trabajo: orquestador + agentes
El proyecto se desarrolla con un **orquestador** (sesión principal, comando `/orquestar`) que toma tareas de `TAREAS.md`, las delega a los agentes de `.claude/agents/` (`datos-db`, `backend-api`, `ia-rag`, `seguridad-privacidad`, `frontend-ux`, `devops`, `qa-pruebas`, `revisor`, `documentador-entrega`), las hace verificar por `qa-pruebas` y `revisor`, y commitea **solo con el ok de la desarrolladora**. Protocolo completo en `docs/15-orquestacion.md`. `/estado` muestra el tablero.
Si sos un subagente: trabajá solo dentro de tus archivos permitidos y devolvé el reporte con el formato indicado.

## Contexto en una línea
Asistente RAG para la Mesa de Ayuda de una obra social: sugiere respuestas citando documentación **vigente a la fecha del problema**, con datos de afiliados **anonimizados**, todo con modelos **locales** (Ollama).

## Principios no negociables

1. **Cero confianza en el LLM.** El modelo solo redacta texto. No decide permisos, vigencias, estados ni clasificación fuera de catálogo. No tiene tools ni acceso a la base.
2. **Vigencia determinística en SQL.** Filtro obligatorio antes de ordenar por similitud:
   `fecha_problema >= vigencia_desde AND (vigencia_hasta IS NULL OR fecha_problema <= vigencia_hasta)`.
3. **Nada sin anonimizar sale del backend hacia la IA.** Prompts, embeddings y logs usan solo `texto_anonimizado`. Doble pasada: entrada y salida. Si la salida no es segura → estado `REVISION_ANONIMIZACION` (EX-08), nunca se libera automáticamente.
4. **Toda cita debe existir.** Las fuentes citadas por el modelo se validan contra los IDs enviados en el prompt; las inventadas se descartan y bajan la confianza.
5. **Sin fuente, no hay respuesta.** Si la recuperación no supera el umbral → "No encontré documentación que sustente una respuesta" (EX-01). Nunca inventar.
6. **La IA puede caerse; la mesa no.** Timeout del gateway (`IA_TIMEOUT_S`, default 8.5 s en GPU / configurable en CPU) y circuit breaker (3 fallos → abierto 60 s) → estado `PENDIENTE_SUGERENCIA` (EX-03). El registro de consultas nunca depende de la IA.
7. **Auditoría en la misma transacción** que la acción. Tabla de solo inserción.
8. **Segregación de funciones:** nadie aprueba una respuesta que redactó él mismo (validar en backend).
9. **Solo datos sintéticos** en el repo. Nunca commitear `.env`, documentos reales, DNIs reales ni dumps.

## Arquitectura: monolito modular
- Cada módulo (`seguridad`, `consultas`, `asistente`, `anonimizacion`, `documentacion`, `conocimiento`, `administracion`, `reportes`, `auditoria`) es dueño de sus tablas y expone un `service.py`. **Un módulo no consulta tablas de otro**: llama a su servicio.
- El acceso a modelos pasa **siempre** por `app/gateway_ia/` (API compatible OpenAI/Ollama).
- La búsqueda pasa **siempre** por `RecuperadorInterface` (`app/recuperador/`). Hoy: `PgvectorRecuperador`. Mañana: Qdrant/Weaviate sin tocar el resto.
- Tareas largas (ingesta, indexación de conocimiento, depuración) van a la cola `trabajos` (PostgreSQL + `FOR UPDATE SKIP LOCKED`), procesada por `worker`.

## Convenciones de código
- Python 3.12, FastAPI, SQLAlchemy 2 (estilo `Mapped[]`), Pydantic v2, Alembic. Tipado en todo. `ruff` + `pytest`.
- Nombres de dominio en español (`consulta`, `fecha_problema`, `vigencia_desde`); código técnico en inglés está permitido (`service`, `router`, `repository`).
- IDs expuestos en URLs: **UUIDv4**. El número correlativo de consulta es solo visual.
- Errores al usuario: mensajes en español, sin trazas ni códigos crudos.
- Frontend: React + TS, sin `dangerouslySetInnerHTML`. Respuestas del modelo se renderizan como texto plano / Markdown sanitizado.
- Enums de estado: ver `docs/04-modelo-datos.md`. No inventar estados nuevos.

## Antes de dar algo por terminado
- [ ] Tests del caso agregado/modificado (`pytest -q`), incluido el caso de error.
- [ ] Endpoint con chequeo de perfil y de pertenencia.
- [ ] Acción relevante auditada.
- [ ] Ningún dato personal en logs (`grep` de DNI sintéticos en la salida de tests).
- [ ] Actualizar `docs/` si cambió un contrato, y `docs/14-registro-cowork.md` si la IA propuso algo que hubo que corregir.

## Commits
Pequeños y frecuentes, en español, formato `tipo(módulo): descripción` — p. ej. `feat(consultas): registrar consulta con validación de fecha`. Tipos: `feat`, `fix`, `test`, `docs`, `refactor`, `chore`, `infra`.
El historial progresivo es **evidencia evaluada** del co-work: no squashear.

## Lo que NO hacer (errores ya detectados en el diseño)
- Enviar datos a APIs en la nube (Ley 25.326).
- Pedirle al LLM que determine qué norma estaba vigente.
- Usar FAISS/ChromaDB, Pinecone o MinIO.
- Agregar LangChain/LlamaIndex "por las dudas": la orquestación es código propio liviano.
- Sumar Redis/RabbitMQ: la cola es una tabla en PostgreSQL.
