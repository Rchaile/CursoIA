# 09 · Plan de implementación (una desarrolladora)

**Hoy:** miércoles 2/12/2026 · **Entrega:** domingo 6/12/2026.
Cuatro días y medio: la prioridad es tener el **flujo central desplegado temprano** (día 2) y después sumar. Lo que no entre se documenta como pendiente.

> **Estado al 2026-12-04:** las casillas marcadas coinciden con las tareas `HECHA` de `TAREAS.md` (T-01 a T-13 salvo T-14, y T-15 a T-18). Los ítems con "(parcial)" tienen el backend hecho y la pantalla pendiente. El resto sigue pendiente.

> Regla de corte: al final de cada día la rama `main` debe estar desplegable y desplegada. Commits pequeños durante todo el día (la cátedra desaprueba un repo con un solo commit).

## Día 0 · Mié 2/12 (tarde) — Esqueleto y entorno
- [x] Crear repo público, subir `README.md`, `CLAUDE.md`, `docs/`, `.gitignore`, `.env.example`, pre-commit con `gitleaks` y `ruff`. → `docs: especificación inicial`
- [x] `docker-compose.yml`: `db` (pgvector/pgvector:pg16), `ollama`, `backend`, `worker`, `login-mock` y `proxy` (Caddy sirve el frontend compilado; no hay servicio `frontend`). → `infra: compose base`
- [x] Backend FastAPI mínimo con `/api/v1/salud` + config + logging JSON. → `feat(core): app base y salud`
- [x] Frontend Vite + React + TS con layout y router. → `feat(front): layout base`
- [ ] Contratar/preparar VPS (≥ 4 vCPU, 16 GB RAM, 60 GB disco), Docker, dominio o subdominio, HTTPS. Bajar modelos en el VPS (tarda).
- [x] Preparar **datos sintéticos** (ver `10-pruebas.md`): 3 documentos SIA con 2 versiones cada uno y 10 consultas.

## Día 1 · Jue 3/12 — Datos, login, documentos e ingesta
- [x] Alembic: migración inicial con todas las tablas MVP + seed. → `feat(db): esquema inicial y seed`
- [x] `login-mock` + `seguridad` (adaptador, sesión, `require_perfil`, `/sesion/yo`). Pantalla 0. → `feat(seguridad): login delegado`
- [x] `auditoria.registrar()` y su uso en login. → `feat(auditoria): registro de acciones`
- [ ] (parcial: backend hecho, T-12; Pantalla 7 pendiente, T-14) `documentacion`: alta de documento y versión con validación de solapamiento y hash; encolado. Pantalla 7. → `feat(documentacion): versiones con vigencia`
- [x] `workers`: cola `SKIP LOCKED` + ingesta (pypdf, TXT, CSV; Tesseract si hay tiempo) + fragmentación + embeddings vía gateway. → `feat(worker): ingesta e indexación`
- [x] `gateway_ia`: embeddings y generar con timeout y circuit breaker + logs de tokens/ms. → `feat(ia): gateway ollama`
- [x] Tests: solapamiento de vigencia (CP-08), EX-09 con PDF vacío.

## Día 2 · Vie 4/12 — Flujo central (lo más importante)
- [x] `anonimizacion` con regex (DNI, CUIL, afiliado, matrícula, teléfono, email, nombre por disparadores). Tests CP-11. → `feat(anonimizacion): reglas de entrada y salida`
- [ ] (parcial: backend hecho, T-16; Pantallas 1, 1b y 2 pendientes, T-19) `consultas`: registrar, bandeja, detalle, máquina de estados. Pantallas 1, 1b, 2. → `feat(consultas): registro y bandeja`
- [x] `recuperador` pgvector con filtro de vigencia + RRF; EX-06 y RF-11. Test CP-02. → `feat(recuperador): búsqueda híbrida con vigencia`
- [ ] (parcial: backend hecho, T-18; Pantallas 3 y 3b pendientes, T-19) `asistente`: prompt, validación de citas, confianza, avisos, EX-01/03/08/10. Pantallas 3 y 3b. → `feat(asistente): sugerencia RAG con citas`
- [ ] **Desplegar en el VPS** y probar el recorrido con datos sintéticos. → `infra: despliegue en VPS`

## Día 3 · Sáb 5/12 — Resolución, aprendizaje y pulido
- [ ] Respuesta final (aceptar/corregir/manual con marca), copiar, cierre; derivación a Nivel 2 y retorno. Pantallas 4 y 5 (incl. revisión EX-08). → `feat(consultas): resolución, derivación y cierre`
- [ ] `conocimiento`: creación en pendiente, bandeja, aprobar/rechazar con autor ≠ aprobador, indexación en worker; recuperación de casos aprobados `[C1]`. Pantalla 6. Tests CP-07, CP-10. → `feat(conocimiento): aprobación e indexación`
- [ ] Rate limit + cabeceras de seguridad + test XSS/inyección (CP-12). → `feat(seguridad): rate limit y cabeceras`
- [ ] Si queda tiempo: tablero (pantalla 8) y visor de auditoría (pantalla 9); clasificación automática con catálogo cerrado.
- [ ] Prueba con un usuario real (compañero/a o alguien de la mesa) — 15 minutos, anotar hallazgos.

## Día 4 · Dom 6/12 — Evidencias y documento de entrega
- [ ] Capturas: login, nueva consulta, sugerencia con citas, aprobación, Swagger. (mínimo 3)
- [ ] Logs del servidor con payload JSON, HTTP 200, ms y tokens (`docker compose logs backend | grep ia.generar`).
- [ ] Captura de Ollama en terminal respondiendo una consulta del modelo de datos (suma puntos).
- [ ] Completar `12-checklist-entrega2.md`, `14-registro-cowork.md`, reflexión de IA local, diagramas finales.
- [ ] Armar el documento de entrega (plantilla Entrega_2_N2) con la tabla de enlaces en la primera página.
- [ ] Verificar que la app sigue arriba **en el momento de la corrección** (healthcheck + `restart: unless-stopped`).

## Plan B si algo se traba
| Riesgo | Plan B |
|---|---|
| VPS lento sin GPU (> 10 s) | Modelo 1.5B–3B, `num_ctx` 4096, k=3 fragmentos; documentar latencia real en la reflexión de IA local; mostrar timeout EX-03 como comportamiento correcto |
| Tesseract/OCR da problemas | Documentos sintéticos en PDF con texto y TXT; OCR como pendiente |
| Presidio pesado | Solo regex + disparadores (ya cumple CP-11 con datos sintéticos). **Aplicado en T-15, ADR-014** |
| Sin tiempo para el frontend de alguna pantalla | Usar Swagger para la demo de esa funcionalidad (aprobación, auditoría) |
| Caída del VPS el día de corrección | Video demo ≤ 3 min (admitido por la cátedra) |

## Después de la entrega (Etapa 1 completa)
Signed URLs, ClamAV, exportación Excel/PDF, ABM de catálogos, retención y depuración, control posterior completo, hash encadenado en auditoría, integración con la API real del login, despliegue institucional (Linux + GPU, PostgreSQL en Windows Server), vLLM.
