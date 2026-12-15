# Evidencias de la Entrega 2 (T-28)

Tomadas el **2026-12-12 en la PC de desarrollo** (Windows 11, Docker Desktop, sin GPU) con la aplicación y la IA reales: FastAPI, PostgreSQL + pgvector y Ollama (`qwen2.5:7b-instruct`, `bge-m3`). **No son del servidor**: allí hay que repetir la URL, los tiempos y Ollama (T-20).

Se usó un entorno aparte, con base vacía, los documentos de `data/sinteticos/` y consultas de `consultas.jsonl`. **Todas las personas, DNI, CUIL y teléfonos son ficticios.** Las capturas son de página completa, sin retoques.

## Capturas
| Archivo | Perfil | Qué muestra | Heurística / caso |
|---|---|---|---|
| [01](capturas/01-ingreso.png) | — | Ingreso | Captura 1 de la pauta |
| [02](capturas/02-ingreso-error.png) | — | Usuario o contraseña incorrectos: no dice cuál falló, foco en el campo | 9 |
| [03](capturas/03-bandeja.png) | Operador | Bandeja compartida, filtros, estados con texto e ícono | 1 |
| [04](capturas/04-nueva-consulta.png) | Operador | Alta con un nombre y un DNI ficticios en el texto | Captura 2 de la pauta |
| [05](capturas/05-nueva-consulta-validacion.png) | Operador | Campos obligatorios, error junto a cada uno | 5 |
| [06](capturas/06-generando-sugerencia.png) | Operador | "Buscando en la documentación vigente al 05/05/2026…" con Cancelar | 1 y 3 |
| [06b](capturas/06b-sugerencia-generada.png) | Operador | La misma consulta con su sugerencia; nombre y DNI reemplazados por marcadores | Anonimización |
| [07](capturas/07-sugerencia-citas-vigencia.png) | Operador | Problema del 10/08/2025: cita la **versión 1** (F-60) y avisa que la actual es la 2 | Captura 3 de la pauta, CP-02, heurística 2 |
| [08](capturas/08-anonimizacion.png) | Operador | Siete tipos de dato ocultados, incluido el diagnóstico | Ley 25.326, CP-11 |
| [08b](capturas/08b-sin-documentacion-ex01.png) | Operador | Pregunta ajena a la documentación: no inventa | EX-01, CP-03 |
| [09](capturas/09-dialogo-usar.png) | Operador | Confirmación antes de registrar la respuesta | 3 |
| [10](capturas/10-consulta-cerrada.png) | Operador | Consulta cerrada, con respuesta y fuente | Flujo completo |
| [11](capturas/11-ia-caida-ex03.png) | Operador | IA desconectada a propósito: la consulta queda guardada y se puede resolver a mano | EX-03, heurística 9 |
| [12](capturas/12-documentos.png) | Referente | Documentos por sección; uno Para revisión con el motivo | EX-09, heurística 1 |
| [13](capturas/13-aprobaciones.png) | Referente | Bandeja de aprobación de conocimiento | — |
| [13b](capturas/13b-caso-a-aprobar.png) | Referente | Caso a aprobar o rechazar, con textos anonimizados | Segregación de funciones |
| [14](capturas/14-login-caido-ex04.png) | — | Servicio de login apagado a propósito | EX-04, heurística 9 |
| [15](capturas/15-swagger.png) | — | Swagger (`API_DOCS_HABILITADA=true` solo para la captura) | Tabla de acceso directo |

**Salvedad de la 03:** es anterior al 14/12/2026; la bandeja actual, con acciones por fila, es la 16.

### Interfaz con datos simulados (2026-12-15)
Pantallas agregadas o cambiadas el 14/12. Son de la interfaz real en modo de desarrollo, **con datos simulados en el navegador: sin backend, base ni IA**. Sirven para ver la pantalla, no como evidencia de funcionamiento. Repetir en el servidor.

| Archivo | Perfil | Qué muestra |
|---|---|---|
| [16](capturas/16-bandeja-acciones.png) | Operador | Bandeja con las acciones de cada estado |
| [17](capturas/17-no-se-resolvio.png) | Operador | "No se resolvió", con el texto de la consulta y la respuesta |
| [17b](capturas/17b-respuesta-que-no-resolvio.png) | Operador | La respuesta anterior en el historial |
| [18](capturas/18-tablero.png) | Supervisor | Tablero |
| [19](capturas/19-auditoria.png) | Auditor | Auditoría |

**Salvedad de la 08:** el asistente respondió que no encontró documentación, pero la normativa sí tiene el dato (tope de 45 días desde el 01/04/2026). Es un "sin información" falso del modelo: la captura vale como evidencia de la anonimización, no de la respuesta.

## Logs y modelo
- [`logs-sugerencias.jsonl`](logs-sugerencias.jsonl): registro de las sugerencias de esas capturas. Cada pedido se sigue por `request_id`: `ia.embeddings`, `ia.generar` (modelo, tokens de entrada y salida, ms) y la respuesta HTTP 200. Se buscaron 11 datos personales ficticios en el log completo del backend y no apareció ninguno.
- [`ollama.txt`](ollama.txt): `ollama ps` y `ollama list` con los modelos cargados en la PC.
- [`verificar-ollama.txt`](verificar-ollama.txt): salida de `infra/verificar-ollama.sh` con 10 corridas: ~3,6 tokens por segundo y 39 s estimados por sugerencia. Las sugerencias reales de las capturas tardaron entre 26 y 101 s: no se cumple RNF-06 (≤ 10 s) sin GPU (ADR-003 y ADR-019).
