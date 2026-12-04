# TAREAS — Tablero del orquestador

Fuente: `docs/09-plan-implementacion.md`. El orquestador lee y actualiza este archivo; la desarrolladora puede reordenar.
Estados: `PENDIENTE` · `EN_CURSO` · `EN_REVISION` · `HECHA` · `BLOQUEADA` · `DIFERIDA`.

| ID | Día | Tarea | Agente | Depende de | Verifica (CP/HU) | Estado |
|---|---|---|---|---|---|---|
| T-01 | 0 | Repo con docs, .gitignore, .env.example, pre-commit (gitleaks, ruff) | devops | — | — | HECHA |
| T-02 | 0 | Compose db + ollama + ollama-init; verificar modelos y latencia | devops | T-01 | script verificar-ollama | HECHA |
| T-03 | 0 | Backend base: config, logging JSON, /salud | backend-api | T-02 | /api/v1/salud ok | HECHA |
| T-04 | 0 | Frontend base Vite + React + TS, layout y router | frontend-ux | T-01 | build ok | HECHA |
| T-05 | 0 | Datos sintéticos: 3 documentos × 2 versiones, CSV, PNG, PDF vacío, consultas.jsonl | datos-db | T-01 | docs/10 tabla | HECHA |
| T-06 | 1 | Modelos SQLAlchemy + migración inicial Alembic (enums, constraints, HNSW) | datos-db | T-03 | CP-08 (constraint) | HECHA |
| T-07 | 1 | Seed: catálogos, módulos, secciones, perfiles, usuarios | datos-db | T-06 | — | HECHA |
| T-08 | 1 | Login delegado + sesión + require_perfil + /sesion/yo; EX-04 | seguridad-privacidad | T-06 | HU-01, CP-10 | PENDIENTE |
| T-09 | 1 | Módulo auditoría (registrar en misma transacción) | backend-api | T-06 | RF-23 | HECHA |
| T-10 | 1 | Pantalla 0 (login) + manejo de sesión en front | frontend-ux | T-08, T-04 | HU-01 | PENDIENTE |
| T-11 | 1 | Gateway IA: embeddings, generar, timeout, circuit breaker, logs de tokens | ia-rag | T-03 | CP-04 | HECHA |
| T-12 | 1 | Documentación: alta documento/versión, hash, solapamiento, encolado | backend-api | T-06, T-09 | CP-08, HU-07 | HECHA |
| T-13 | 1 | Cola SKIP LOCKED + worker de ingesta (extracción, EX-09, fragmentación, embeddings) | ia-rag | T-11, T-12 | CP-08, EX-09 | HECHA |
| T-14 | 1 | Pantalla 7 (documentos y estados) | frontend-ux | T-12, T-10 | HU-07 | PENDIENTE |
| T-15 | 2 | Anonimizador entrada/salida (regex + disparadores) | seguridad-privacidad | T-03 | CP-11, HU-16 | HECHA |
| T-16 | 2 | Consultas: registro, bandeja, detalle, máquina de estados, pertenencia | backend-api | T-08, T-09, T-15 | CP-01, CP-09 | PENDIENTE |
| T-17 | 2 | Recuperador pgvector: vigencia + RRF + EX-06 + RF-11 | ia-rag | T-13 | CP-02 | HECHA |
| T-18 | 2 | Asistente: prompt, validación de citas, confianza, EX-01/03/07/08/10 | ia-rag | T-15, T-16, T-17 | CP-03, CP-04, CP-05, CP-11, CP-12 | PENDIENTE |
| T-19 | 2 | Pantallas 1, 1b, 2, 3, 3b | frontend-ux | T-16, T-18 | HU-02..04, Nielsen 1/2/5 | PENDIENTE |
| T-20 | 2 | Despliegue en VPS con HTTPS + recorrido sintético | devops | T-19 | /salud público, demo | PENDIENTE |
| T-21 | 3 | Respuesta final, marcas, copiar, cierre, derivación y retorno Nivel 2, revisión EX-08 | backend-api | T-18 | CP-06, HU-15, HU-17..19 | PENDIENTE |
| T-22 | 3 | Pantallas 4 y 5 | frontend-ux | T-21 | Nielsen 3/9 | PENDIENTE |
| T-23 | 3 | Conocimiento: bandeja, aprobar/rechazar (autor ≠ aprobador), indexación, uso como [C#] | backend-api + ia-rag | T-21, T-13 | CP-07, CP-10 | PENDIENTE |
| T-24 | 3 | Pantalla 6 (bandeja de aprobación) | frontend-ux | T-23 | HU-06 | PENDIENTE |
| T-25 | 3 | Rate limit, cabeceras, pruebas XSS/SQLi/prompt injection | seguridad-privacidad | T-18 | CP-12 | PENDIENTE |
| T-26 | 3 | Set de evaluación RAG + script evaluar; calibrar umbrales | qa-pruebas | T-18 | eval.jsonl | PENDIENTE |
| T-27 | 3 | (Si hay tiempo) Tablero, visor de auditoría, clasificación por catálogo | backend-api + frontend-ux | T-21 | HU-09, HU-11, HU-14 | PENDIENTE |
| T-28 | 4 | Capturas, logs con tokens/ms, captura de Ollama | devops + documentador-entrega | T-20 | sección 3 | PENDIENTE |
| T-29 | 4 | Checklist entrega, reflexión IA local, registro co-work, documento final | documentador-entrega | T-28 | docs/12 | PENDIENTE |
| T-30 | 4 | Verificación final: app viva, healthcheck, restart, video plan B | devops | T-29 | docs/12 | PENDIENTE |
| T-31 | — | (Si hay tiempo) OCR de imágenes y PDF escaneados (ADR-011) | ia-rag | T-13 | — | DIFERIDA |

## Bitácora de delegaciones
| Fecha | Tarea | Agente | Resultado | Vueltas de corrección | Commit |
|---|---|---|---|---|---|
| 2026-12-02 | T-01 | devops (+ ia-rag formato) | QA RECHAZADO (ruff-format en 3 archivos) → corregido; revisor CON OBSERVACIONES. Pendientes: tag ollama y env_file opcional (T-02), secret_key (T-03), job pytest en CI, docs/07 .env | 1 | chore(repo): estructura inicial |
| 2026-12-03 | T-02 | devops | QA y revisor CON OBSERVACIONES (sin bloqueantes). Latencia CPU: emb 0,07 s, gen ~8 tok/s, sugerencia ~33 s vs IA_TIMEOUT_S=8,5 (decisión pendiente antes de T-11). Pendientes: shellcheck SC2337/SC2086 y error claro si Ollama no responde en verificar-ollama.sh; pg_isready -h; caddy:2 sin tag fijo; digest de modelos; backend/worker reciben todo el .env; CREATE EXTENSION IF NOT EXISTS en migración T-06 (decisión pendiente) | 0 | infra(compose): db pgvector y ollama |
| 2026-12-03 | Decisiones | documentador-entrega + devops | ADR-003 (a+b: timeout medido en CPU, k=3, ~120 tok) y ADR-008 (vector en initdb + migración IF NOT EXISTS) aprobados; healthcheck db por TCP; menores QA de verificar-ollama.sh corregidos | 0 | docs(decisiones) / infra(compose) |
| 2026-12-03 | T-03 | backend-api | QA APROBADO (45 tests, prueba real /salud 200/degradado/503); revisor CON OBSERVACIONES. Pendientes: campo 422, rutas de test aisladas, cache get_engine, connect_timeout 2 s, traceback de arranque en log, LOG_LEVEL en docs, /api/docs en prod, ping IA → gateway (T-11) | 0 | feat(core) |
| 2026-12-03 | T-04 | frontend-ux | QA y revisor CON OBSERVACIONES (axe 0 violaciones salvo h1 en Inicio admin). Pendientes: Node 20 en engines/.nvmrc, foco inicial (skip-link, Cancelar en diálogo), useId en diálogo, h1 Inicio, 502/504 mensaje, job frontend en CI, forma SesionYo a aprobar (T-08), ESLint 9 | 0 | feat(frontend) |
| 2026-12-03 | T-05 | datos-db | Revisor RECHAZADO (avisos esperados de C01 y C15 contra contrato) → corregido; QA CON OBSERVACIONES. Agregada C17 demo, manifiesto estructurado. Pendientes docs: CUIL -0 en docs/10, demo v1/v2 en docs/08 y docs/05, orden regex en docs/07, catálogos TIPO_DOCUMENTO/AREA en docs/04 | 1 | feat(datos) |
| 2026-12-03 | T-06 | datos-db | Revisor RECHAZADO (docs/04 no reflejaba hash UNIQUE global, triggers de auditoría, IDENTITY, trazabilidad sin FK) → docs/04 actualizado por documentador; QA CON OBSERVACIONES (+30 tests). Menores corregidos: naming_convention PK/FK (primer intento duplicó nombres de CHECK y alembic check no lo vio; lo atrapó un test), tests de error por INSERT, test de reversibilidad. Pendientes: Postgres en CI y TZ Argentina (devops), índices por tarea, iterative_scan (T-17), servicio no deduce motivo por SQLSTATE (T-12) | 1 | feat(datos): modelos y migración |
| 2026-12-03 | T-11 | ia-rag | QA BLOQUEANTE (httpx.DecodingError escapaba sin tipar) → corregido + NaN/bool en embeddings, escape de delimitador, cliente por loop; revisor CON OBSERVACIONES. Pendientes: /salud con gateway.ping/estado_circuito y cerrar_gateway en lifespan (backend-api), CAMPOS_PERMITIDOS del log, timeout propio de embeddings, docs/05 firmas | 1 | feat(gateway_ia) |
| 2026-12-03 | T-07 | datos-db | Catálogos TIPO_DOCUMENTO y AREA definidos por la desarrolladora; datos sintéticos alineados. QA y revisor CON OBSERVACIONES → corregido: seed no revierte perfil/en_piloto/activo, URL mal formada sin traza, códigos en seed_datos.py, generador valida antes de escribir. Pendientes: auditar SEED_CARGADO cuando cierre T-09; UNIQUE(modulo_id,nombre) en secciones; tabla parametros sin cargar | 1 | feat(datos): seed |
| 2026-12-03 | T-09 | backend-api | QA BLOQUEANTE (float 30111222.0, separadores / : _, salto de línea por re.match, fechas/UUID sin bordes) → corregido + motivo→motivo_codigo, hasta incluye el día (hora AR), /salud degradado con circuito abierto, sin `operacion` en log, try en cerrar_gateway; revisor CON OBSERVACIONES. Pendientes: docs/05 (/salud y filtro hasta), tests QA con motivo→motivo_codigo, router montado con require_perfil(AUDITOR) en T-08, nombres de acciones de auditoría a aprobar | 1 | feat(auditoria) / refactor(core) |
| 2026-12-03 | T-12 | backend-api (+ documentador) | Alcance ampliado por la desarrolladora (listados, baja, python-multipart). QA CON OBSERVACIONES (pagina enorme → 500; C1 en UTF-8 aceptado) y revisor CON OBSERVACIONES (413 con dos códigos, ruta absoluta, claves de auditoría reusadas) → corregido. Decisiones: acciones DOCUMENTO_CREADO/VERSION_CARGADA/VERSION_DADA_DE_BAJA aprobadas, responsable = creador, CSV/TXT cp1252, baja ARCHIVADA sigue ocupando vigencia (ADR-009), sin python-magic (ADR-010). Pendientes: T-13 debe saltear versiones ARCHIVADA y exponer encolar(); catálogos vía service de administración; router montado con require_perfil(REFERENTE) en T-08; VIGENCIA_CERRADA sin uso (T-17) | 2 | feat(documentacion) / docs(documentacion) |
| 2026-12-03 | T-13 | ia-rag (+ documentador) | QA RECHAZADO (titulo_seccion sin anonimizar; trabajo sin dueño dejaba versión huérfana) y revisor CON OBSERVACIONES (docs de cola, OCR, PDF sin tope, timeout de lote) → corregido: dueño (id, intentos) + latido, título anonimizado, extracción PDF en proceso aparte con 60 s/500 págs, lote 8 configurable, escape 	/
 en CSV. Decisiones: sin OCR (ADR-011, T-31 DIFERIDA), auditoría VERSION_PROCESADA. Pendientes: worker no ingesta hasta T-15 (reiniciar al desplegarlo; T-15 debe informar completo en modo entrada); docs/07 lista de motivo_codigo y docs/05 es_duenio/latido; IA_LOTE_EMBEDDINGS en .env.example y Settings; _tx_* a documentacion.service antes de T-17; índice fragmentos(version_id) en T-17 | 1 | feat(worker) / docs(worker) |
| 2026-12-03 | T-15 | seguridad-privacidad (+ documentador) | QA y revisor RECHAZADO (fugas silenciosas con completo=True: DNI con comas/saltos de línea/O por 0, AFILIADO: GOMEZ MARIA, nombres compuestos y Apellido, Nombre) → corregido: red residual amplia, nombres con conectores/apóstrofo/coma, domicilio en, reaparición sin acentos, UUID y expedientes sin falsos positivos, ids de tests sin DNI. Sin NER (fallback docs/09). Pendientes: ADR que cierre NER fuera del MVP (docs/01, 03 y ADR-001 lo mencionan opcional); ids con DNI en test_auditoria*.py; reiniciar worker al desplegar; T-18 debe llamar anonimizar(salida, texto_original) y auditar cantidades/motivos | 1 | feat(anonimizacion) / docs(anonimizacion) |
| 2026-12-03 | T-17 | ia-rag (+ documentador) | QA y revisor CON OBSERVACIONES (datetime con zona cambiaba la versión citada; NUL con error crudo; embedding inválido sin tipar; EX-06 con fragmentos sin embedding; test HNSW con tuplas muertas) → corregido. Decisiones: búsqueda léxica OR + cobertura mínima ceil(n/2) + ts_rank_cd + proximidad (ADR-012), k=3. Pendientes T-18: anonimizar conocimiento.respuesta antes del prompt, leer k/umbral de parametros (seed de parametros no existe en código), Session sincrónica, SET LOCAL hasta fin de transacción; calibrar umbral 0.45 en T-26 (A-101 entra con 0.489) | 1 | feat(recuperador) / docs(recuperador) |
