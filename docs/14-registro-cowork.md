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
