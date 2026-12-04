# 14 · Registro de co-work con IA (desarrollo)

Bitácora para la **sección 6** de la Entrega 2. Anotar al momento: lo que se olvida no se puede reconstruir el domingo.
Regla: cada vez que la IA proponga algo que haya que corregir, agregar una fila y, si aplica, hacer un commit `fix:` que lo refleje.

## Tabla resumen (para el documento de entrega)
| Herramienta | Para qué se usó | Evaluación crítica (aporte vs. fallos corregidos) |
|---|---|---|
| Claude | Consolidación de la especificación en Markdown, CLAUDE.md, … | … |
| Claude Code / Cursor / Copilot | … | … |
| ChatGPT | … | … |
| Gemini | … | … |

## Bitácora
| Fecha | Herramienta | Tarea | Qué propuso la IA | Qué se aceptó / corrigió y por qué | Commit |
|---|---|---|---|---|---|
| 2026-12-02 | Claude | Pasar relevamiento + Primera Entrega a docs de implementación | Set de `docs/` y plan de 4 días | Revisado por la desarrolladora; ajustes: … | `docs: especificación inicial` |
| 2026-12-02 | Claude Code (orquestador + agentes) | T-01 · Estructura inicial del repo | Código inicial de `login-mock/main.py`, `backend/app/gateway_ia/client.py` y `backend/app/workers/run.py`; `login-mock` con comparación de contraseña `==`, que en compose recibía todo el `.env`; `.gitignore` base; `secret_key` con default en `backend/app/core/config.py` | **Corregido:** (1) Los 3 archivos no pasaban `ruff-format` (faltaba línea en blanco tras el docstring). El CI habría quedado en rojo. Lo detectó `qa-pruebas` al correr pre-commit sobre el árbol; se corrigió en 1 vuelta. (2) El `revisor` detectó: comparación de contraseña no constante (riesgo de timing) → `hmac.compare_digest`; `login-mock` recibía todo el `.env` → solo `LOGIN_MOCK_PASSWORD`; `.gitignore` sin reglas para documentos sueltos ni para el `settings.local` de Claude → agregadas. **Pendiente:** `secret_key` con default inseguro en `config.py` → se corrige en T-03. **Lección:** correr pre-commit antes de pedir revisión. | 09d0331 |
| 2026-12-03 | Claude Code (agente datos-db) | T-05 · Datos sintéticos | En `consultas.jsonl`, C01 esperaba el aviso `VERSION_NO_VIGENTE_A_LA_FECHA` aunque la v1 estaba vigente el 2025-08-10, y C15 (EX-10, fuera de alcance) esperaba un estado y avisos distintos de los de docs/05 | **Corregido** (lo detectó el `revisor`, que rechazó la tarea): ese aviso es solo de EX-06 (no hay versión vigente); C01 quedó con `version_actual=2` (RF-11). C15 pasó a `estado: EN_ANALISIS` y `avisos: ["FUERA_DE_ALCANCE"]`, como dice docs/05. Si no se corregía, los tests de T-18 se habrían escrito contra un comportamiento que contradice el contrato. Se agregó C17 como caso de demo. | 4b2535d |
| 2026-12-03 | Claude Code (agente datos-db) | T-06 · Modelos y migración inicial | `naming_convention` de SQLAlchemy para nombrar PK/FK/CHECK; el primer intento generaba nombres duplicados en los CHECK | **Corregido:** `alembic check` no detectó el problema; lo atrapó un test. Se ajustó la convención y se sumaron tests de error por INSERT y de reversibilidad de la migración. **Lección:** que una herramienta no se queje no prueba que esté bien; hace falta un test que ejercite el caso. | f8e105a |
| 2026-12-03 | Claude Code (agente ia-rag) | T-11 · Gateway de IA | Cliente HTTP a Ollama que tipaba timeout y errores de conexión, pero dejaba escapar `httpx.DecodingError` (respuesta mal codificada) como excepción sin tipo | **Corregido** (QA, bloqueante): una excepción sin tipo no cuenta como falla para el circuit breaker ni se traduce a EX-03, así que un Ollama roto podía dar 500 en lugar de `PENDIENTE_SUGERENCIA`. Ahora se captura junto con los demás `httpx.HTTPError`, cuenta como falla del circuito y se relanza como `IAError` sin el mensaje crudo; además se rechazan NaN/Inf y `bool` en embeddings (pgvector los rechaza), se escapa el delimitador del prompt y se usa un cliente por event loop. | 378371e |
| 2026-12-03 | Claude Code (agente backend-api) | T-09 · Auditoría | `validar_detalle` para impedir datos personales en el `detalle` de auditoría | **Corregido** (QA, bloqueante): dejaba pasar un DNI escrito como float (`30111222.0`), con separadores `/`, `:` o `_`, o seguido de un salto de línea (usaba `re.match`, que no exige llegar al final del texto). Faltaban además casos borde de fechas y UUID. Se endureció la validación y se sumaron tests. En la misma vuelta: el filtro `hasta` con fecha sola incluye el día completo (hora de Argentina) y `/salud` informa `degradado` con el circuito abierto. | aed62a4, e0dd6a9 |
| 2026-12-03 | Claude Code (agente backend-api) | T-12 · Documentación (versiones) | (1) Listado paginado con `pagina` sin tope; (2) validación del tipo de archivo con `python-magic`, como decía docs/07 | **Corregido:** (1) una `pagina` enorme desbordaba el offset (bigint) y terminaba en 500; se acotó con `le=` (422 si se excede). (2) `python-magic` no está entre las dependencias y necesita `libmagic` en la imagen: se reemplazó por lista blanca de extensiones + firma del contenido (UTF-8 o cp1252 para CSV/TXT), aprobado como ADR-010. | 4f56cca |
| 2026-12-03 | Claude Code (agente ia-rag) | T-13 · Cola e ingesta | (1) Pipeline de ingesta que anonimizaba el texto de cada fragmento pero guardaba `titulo_seccion` sin anonimizar; (2) cola sin dueño del trabajo: `marcar_ok`/`marcar_error` actuaban por id aunque el trabajo ya hubiera sido recuperado por otro worker | **Corregido** (lo detectó QA): (1) el título va al prompt y a la base, así que un nombre o DNI en un encabezado salía en claro hacia la IA (principio 3); ahora el título también pasa por el anonimizador. (2) Si el lease de 15 min vencía y otro worker reencolaba el trabajo, el primero podía pisar el estado y dejar la versión huérfana en `PROCESANDO`; ahora `marcar_*` y `devolver` solo actúan si el trabajo sigue `EN_PROCESO` con los mismos `intentos`, y el worker registra un latido entre lotes. | e2117f2 |
| 2026-12-03 | Claude Code (agente seguridad-privacidad) | T-15 · Anonimizador | Anonimizador de regex + disparadores que, en varios casos, devolvía `completo=True` con el dato personal todavía visible (fuga silenciosa): DNI con comas o saltos de línea entre dígitos, o con la letra O en lugar de 0; nombres en mayúsculas tras disparador ("AFILIADO: GOMEZ MARIA"); nombres compuestos y en formato "Apellido, Nombre" | **Corregido** (lo detectaron QA y el `revisor`): una fuga silenciosa es el peor caso, porque `completo=True` libera el texto sin revisión y el dato llega al prompt, al embedding o a la pantalla (principio 3). Se sumó normalización Unicode previa; la búsqueda de números residuales acepta hasta 2 separadores cualesquiera entre dígitos (incluido `\n` y `,`); un disparador seguido de dígito u `O` sin marcar da `CONTEXTO_SIN_MARCAR`; se reconocen nombres en mayúsculas, compuestos y "Apellido, Nombre", y se sumaron disparadores (titular, beneficiario/a, Sr./Sra., Dr./Dra., Lic.). Se sumaron tests de regresión (`tests/test_anonimizacion_qa.py`). Detalle en docs/07. | 5fec495 |
| | | | | | |

## Fallos típicos a vigilar (y registrar si aparecen)
- Sugerir librerías innecesarias (LangChain, Redis) → contradice ADR-005 / CLAUDE.md.
- Filtrar vigencia **después** del top-k vectorial (devuelve 0 resultados vigentes o mezcla versiones).
- Loguear el cuerpo de la request con datos personales.
- Condiciones de carrera en aprobación concurrente (falta `WHERE estado=...`).
- Circuit breaker que no se resetea tras un éxito.
- Comparar fechas con `datetime` y zona horaria en lugar de `date`.
- Tipos deprecados de Pydantic v1 / SQLAlchemy 1.x.

## Reflexión (borrador, 1 párrafo)
¿Qué hubiera demorado el triple sin IA? ¿En qué fallo grave de código tuvo que intervenir la programadora para no romper producción?
…
