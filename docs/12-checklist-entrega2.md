# 12 · Checklist Entrega 2 (Nivel 2)

Pautas de la cátedra: app **desplegada y funcionando** en el momento de la corrección · repo público con **commits progresivos** (un solo commit = desaprobado) · prohibido subir .zip · con confidencialidad: código sanitizado + **datos sintéticos**.

**Documento final (borrador, T-29):** [`19-documento-final.md`](19-documento-final.md), con la lista de lo que falta al final.

## Primera página: tabla de acceso directo
| Recurso | Estado | Dónde se obtiene |
|---|---|---|
| Repositorio GitHub público | ☐ | <https://github.com/Rchaile/CursoIA>: al 2026-12-12 da 404 sin iniciar sesión; hay que hacerlo público |
| Aplicación en vivo | ☐ | La publica el equipo con `20-instalacion-servidor.md`; los datos van en "Datos de la publicación" de `19-documento-final.md` |
| Swagger / logs / dashboard | ☐ | `/api/docs` (apagado por defecto: `API_DOCS_HABILITADA=true` solo para la captura, docs/11); opcional Grafana o endpoint `/salud` |
| Video demo ≤ 3 min (opcional) | ☐ | Guion en `08-ux-pantallas.md` |

## Avance de implementación (al 2026-12-05, según `TAREAS.md`)
Lo que sigue **no** marca las casillas de entrega (URL viva, capturas y documento final dependen de T-19 a T-30): resume qué respaldo en código ya existe para cada criterio.
| Criterio | Ya implementado (tareas HECHA) | Falta |
|---|---|---|
| App funcionando | Backend: sesión, consultas, sugerencia RAG, documentación, ingesta, auditoría, `/salud` (T-03, T-08, T-09, T-11 a T-13, T-15 a T-18). Front: pantallas 0, 1, 2, 3 (detalle, sugerencia, resolución y edición), 5 a 9 (T-10, T-14, T-19, T-22, T-24, T-27), identidad visual con el logo. Compose con `db`, `ollama`, `backend`, `worker`, `login-mock` y proxy | Despliegue en el servidor con HTTPS (T-20, lo hace el equipo con `20-instalacion-servidor.md`; el ensayo completo en la PC dio `HUMO OK` con `infra/humo.py` y el runbook está en `16-runbook-servidor.md`, T-20a), verificación final (T-30) |
| Arquitectura | Monolito modular, gateway y recuperador detrás de interfaz, cola en PostgreSQL, ADR-001 a ADR-018 | Diagramas finales y UML de secuencia en el documento (T-29) |
| UX/UI | Pantallas 0 a 3, 5, 6 y 7 con accesibilidad verificada por axe, mensajes en lenguaje del dominio, identidad visual con contraste AA medido (docs/08) | Capturas de 6 heurísticas listas (T-28, docs/08); falta la prueba con usuario real |
| Reflexión IA local | Medición en PC de desarrollo (ADR-003: ~33 s estimados) y en T-18 (~5 s en caliente, ~50 s en frío en CPU) | Medición en el servidor con N≥10 (en la PC, T-20a: N=10, frío 40,6 s, p95 en caliente 9,6 s, sugerencias reales de 8 a 14 s con k=3; docs/11); captura de Ollama (T-28, T-29) |
| OWASP | Con código y tests: anonimización doble pasada, validación de citas, `require_perfil` + auditoría de accesos denegados, sesión firmada/revocable, validación de archivos, `?volver=` sin open redirect, gitleaks | Capturas de evidencia (T-28). Rate limit, cabeceras, neutralización de tokens de control y pruebas XSS/SQLi/prompt injection ya hechos (T-25) |

## Ficha técnica
Reutilizar la de la Primera Entrega (nombre, integrantes y roles, dominio, organización, abstract ≤ 250 palabras actualizado con lo efectivamente construido).

## Matriz de evaluación
| Criterio | Peso | Qué presentamos | Archivo fuente | ☐ |
|---|---|---|---|---|
| App funcionando y enlaces verificables | 30 % | URL viva + repo con historial | `09-plan`, `11-despliegue` | ☐ |
| Arquitectura y stack justificado | 20 % | Diagrama de arquitectura completo (frontend, API, motor IA, caché*, BD) + UML de secuencia + tabla de stack | `03-arquitectura`, `06-rag-ia` | ☐ |
| UX/UI (Nielsen + usuarios) | 20 % | 5+ heurísticas con capturas + prueba con usuario real | `08-ux-pantallas`, `10-pruebas` | ☐ |
| Reflexión crítica IA local | 20 % | 4 preguntas respondidas (ver abajo) + captura de Ollama | este archivo | ☐ |
| Ciberseguridad OWASP | 10 % | ≥ 4 riesgos mitigados **en código**, con ruta al archivo | `07-seguridad` | ☐ |
\* Capa de caché: explicar que no se usa caché de respuestas (cada consulta depende de fecha y texto); sí `keep_alive` del modelo en Ollama, `shared_buffers` de PostgreSQL y caché HTTP de estáticos.

## Sección 3 · Evidencia empírica
Índice completo en [`evidencias/README.md`](evidencias/README.md) (T-28, PC de desarrollo, 2026-12-12). Repetir en el servidor la URL, los tiempos y Ollama (T-20).
- [x] Captura 1: Login (`01`, `02`).
- [x] Captura 2: Nueva consulta / flujo central (`04`, `05`, `06`, `06b`).
- [x] Captura 3: Sugerencia con citas, vigencia y anonimización (`07`, `08`).
- [x] Extra: bandeja de aprobación (`13`, `13b`), documento "Para revisión" (`12`), EX-01 (`08b`), EX-03 (`11`), EX-04 (`14`).
- [x] Logs reales: request 200 con ms + `ia.generar` con tokens (`evidencias/logs-sugerencias.jsonl`; sugerencias de 26 a 101 s con el 7B en CPU).

## Sección 6 · Registro de co-work
Completar desde `14-registro-cowork.md` (herramienta, uso, evaluación crítica) + reflexión: qué hubiera tardado el triple sin IA y qué fallo grave tuvo que corregir la programadora.

## Sección 7 · IA local — borrador de respuestas
1. **Sustitución de componentes.** En AIMA no hay llamadas a la nube: generación y embeddings corren en Ollama (la clasificación está en el gateway, pero el flujo no la usa). Analizar qué haría un diseño cloud típico (GPT-4o para generar, `text-embedding-3` para vectores) y el costo evitado (~7,7 M tokens de entrada y 1,3 M de salida al mes según la Primera Entrega).
2. **Aporte al negocio.** Datos de salud bajo Ley 25.326: operar sin internet convierte un proyecto inviable en viable; además costo marginal cero por consulta y repago del hardware estimado en < 45 días hábiles.
3. **Transformación profesional.** Aprendizajes concretos medidos en el VPS: VRAM/RAM por modelo, cuantización Q4, efecto de `num_ctx` y `keep_alive`, latencia de carga en frío vs. en caliente, tokens/s en CPU vs. GPU.
4. **Limitaciones.** Latencia real medida (p50/p90) frente a RNF-06; degradación de razonamiento de un 3B (6/17 respuestas con cita válida contra 16/16 y 17/17 del 7B, que en CPU tarda 4 veces más; `10-pruebas.md`); respuestas con cita real a un dato parecido (EV-19, EV-26), que obligan a que el operador lea la fuente; límite de contexto que obliga a k=3–4 fragmentos; concurrencia limitada (`OLLAMA_NUM_PARALLEL`). Mitigaciones: confianza determinística, validación de citas, timeout + modo manual.
- [ ] Captura opcional: `ollama run qwen2.5:3b-instruct` respondiendo una pregunta sobre el SIA con un fragmento del modelo de datos.

## Guía visual
Portada sin estética caricaturesca; profesionales de 40–60 años. Hay un prompt sugerido en la plantilla de la cátedra.
