# 12 · Checklist Entrega 2 (Nivel 2)

Pautas de la cátedra: app **desplegada y funcionando** en el momento de la corrección · repo público con **commits progresivos** (un solo commit = desaprobado) · prohibido subir .zip · con confidencialidad: código sanitizado + **datos sintéticos**.

**Documento final (T-29):** [`19-documento-final.md`](19-documento-final.md), con la lista de lo que falta al final. El Word de la cátedra se genera a partir de él y no se sube al repositorio, porque lleva nombres.

## Primera página: tabla de acceso directo
| Recurso | Estado | Dónde se obtiene |
|---|---|---|
| Repositorio GitHub público | ☐ | <https://github.com/Rchaile/CursoIA>: al 2026-12-12 da 404 sin iniciar sesión; hay que hacerlo público |
| Aplicación en vivo | ☐ | La publica el equipo con `20-instalacion-servidor.md`; los datos van en "Datos de la publicación" de `19-documento-final.md` |
| Swagger / logs / dashboard | ☐ | `/api/docs` (apagado por defecto: `API_DOCS_HABILITADA=true` solo para la captura, docs/11); opcional Grafana o endpoint `/salud` |
| Video demo ≤ 3 min (opcional) | ☐ | "Guion del video", al final de este archivo |

## Avance (al 2026-12-15)
| Criterio | Listo | Falta |
|---|---|---|
| App funcionando | Todas las pantallas y el flujo completo; guía de instalación y prueba de humo | Publicar en el servidor (T-20, el equipo) y hacer público el repositorio |
| Arquitectura | Diagrama, secuencia, tabla de tecnologías y ADR-001 a ADR-022 | — |
| UX/UI | Seis heurísticas con capturas, accesibilidad verificada | Prueba con un usuario real |
| Reflexión IA local | Las cuatro preguntas, con mediciones de la PC | Repetir la medición en el servidor |
| OWASP | Ocho riesgos con su archivo en el código | — |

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

## Sección 7 · IA local
Las cuatro respuestas están en la sección 7 de [`19-documento-final.md`](19-documento-final.md).
- [ ] Captura opcional: `ollama run` respondiendo una pregunta sobre el SIA con un fragmento del modelo de datos.

## Guía visual
Portada sin estética caricaturesca; profesionales de 40–60 años. Hay un prompt sugerido en la plantilla de la cátedra.

## Guion del video (hasta 3 minutos)
Solo datos inventados. Antes de grabar: documentos de ejemplo cargados, una sugerencia de calentamiento y sesión cerrada. La espera de la IA se corta en la edición, avisándolo en pantalla con el tiempo real.

| Tiempo | Qué se ve | Qué se dice |
|---|---|---|
| 0:00–0:20 | Ingreso como `operador1` y bandeja | La mesa responde con normas que cambian; AIMA busca la que regía el día del problema |
| 0:20–0:50 | Nueva consulta con un DNI inventado y fecha 10/08/2025 | Los datos personales se ocultan antes de llegar a la IA |
| 0:50–1:30 | Sugerencia con cita, vigencia y aviso de versión actual | Todo corre en un servidor propio; cada cita se valida. Tiempo real de espera |
| 1:30–1:50 | Corregir y registrar la respuesta | La IA propone y la persona decide |
| 1:50–2:10 | "No se resolvió" desde la bandeja | Si no sirvió, vuelve a análisis y ese caso no alimenta sugerencias |
| 2:10–2:30 | `referente1` aprueba un caso | Nadie aprueba lo que redactó |
| 2:30–2:45 | IA apagada: la consulta queda guardada | La IA puede caerse; la mesa no |
| 2:45–3:00 | Tablero y auditoría | Qué se mide y qué límites tiene |
