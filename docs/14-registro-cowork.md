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
