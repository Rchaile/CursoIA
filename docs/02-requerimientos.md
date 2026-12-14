# 02 · Requerimientos

Fuente: *Relevamiento de Requerimientos* (5/11/2026) y *Primera Entrega*. Columna **MVP**: ✅ entra en la Entrega 2 · ◐ simplificado · ⏳ diferido.

## Actores y perfiles
| Perfil (código) | Rol |
|---|---|
| `OPERADOR` | Registra consultas, recibe sugerencias, acepta/corrige/resuelve/deriva, responde. No edita clasificación. Ve solo sus consultas. |
| `SUPERVISOR` | Aprueba/rechaza respuestas (salvo propias), corrige clasificación, control posterior, indicadores. Ve todas las consultas. |
| `REFERENTE` | Carga y versiona documentación del SIA; aprueba/rechaza respuestas (salvo propias). |
| `ADMIN` | Perfiles, catálogos, umbrales, retención. **No ve contenido de consultas.** |
| `AUDITOR` | Consulta logs de auditoría. |
| Externos | Solicitante (no usa el sistema), Nivel 2 (Sistemas / Referente SIA), Login institucional (API), Motor IA local. |

## Casos de uso
| ID | Caso de uso | Actor | MVP |
|---|---|---|---|
| CU-01 | Autenticar usuario | Todos | ✅ (mock) |
| CU-02 | Registrar consulta y obtener sugerencia (incluye clasificar + anonimizar; extiende EX-08) | Operador | ✅ |
| CU-03 | Resolver y cerrar consulta (manual, baja confianza, derivar a Nivel 2) | Operador | ✅ |
| CU-04 | Aprobar o rechazar respuestas propuestas → indexar | Supervisor, Referente | ✅ |
| CU-05 | Controlar respuestas y corregir clasificación | Supervisor | ◐ |
| CU-06 | Gestionar documentación y vigencias | Referente | ✅ |
| CU-07 | Indicadores y faltantes de documentación | Supervisor | ◐ |
| CU-08 | Administrar perfiles, catálogos y retención | Administrador | ⏳ (seed) |
| CU-09 | Consultar auditoría | Auditor | ◐ |

## Historias de usuario (Must = mínimo viable)
| ID | Historia (resumen) | Criterios de aceptación clave | Prio | MVP |
|---|---|---|---|---|
| HU-01 | Ingresar con usuario institucional | Auth vía API login; sin sesión no hay pantallas; expira por inactividad | Must | ✅ |
| HU-02 | Registrar consulta | Canal, solicitante, área, fecha del problema (no futura), texto obligatorios; número y fecha-hora automáticos | Must | ✅ |
| HU-03 | Recibir sugerencia en lenguaje natural | ≤ 10 s; sin información suficiente lo dice y no inventa | Must | ✅ |
| HU-04 | Ver de dónde sale la respuesta | Documento, módulo, sección, versión, vigencia o nº de consulta histórica | Must | ✅ |
| HU-05 | Marcar sugerencia correcta / corregir / descartar | Registro con usuario y fecha; corregida → pendiente de aprobación | Must | ✅ |
| HU-06 | Aprobar o rechazar respuestas | Bandeja para supervisor y referente; registra aprobador; solo lo aprobado se usa | Must | ✅ |
| HU-07 | Cargar documentos | PDF, JPG, PNG, CSV, TXT; OCR; módulo, sección, tipo y vigencia | Must | ◐ (sin OCR: JPG/PNG y PDF escaneados → EX-09; ADR-011) |
| HU-08 | Usar documentación vigente a la fecha del problema | Versión vigente a esa fecha; advierte si difiere de la actual; historial sin pérdida | Must | ✅ |
| HU-09 | Clasificación automática corregible por supervisor | Operador solo ve; guarda sugerida, final y quién cambió | Should | ◐ |
| HU-10 | Usar historial de consultas al sugerir | Similares aprobadas usadas como fuente y mostradas | Must | ✅ |
| HU-11 | Tablero de indicadores | Por período, operador, canal, categoría; Excel | Should | ◐ (por período; sin operador, canal, categoría ni export) |
| HU-12 | Preguntas sin respuesta | Sin respuesta o baja confianza, agrupadas por tema | Should | ◐ (listado sin agrupar) |
| HU-13 | ABM perfiles y catálogos | Cambios auditados | Should | ⏳ |
| HU-14 | Consultar log de auditoría | Usuario, fecha-hora, IP, acción; no editable | Should | ✅ |
| HU-15 | Copiar respuesta final | Botón de copia; queda guardada | Must | ✅ |
| HU-16 | Respuestas anonimizadas | Nombre, DNI, afiliado, domicilio, teléfono, salud → marcadores | Must | ✅ |
| HU-17 | Registrar solución propia sin documentación | Marca "Sin documentación" → aprobación y faltantes | Must | ✅ |
| HU-18 | Resolución manual descartando sugerencias | Motivo obligatorio; marca "Resolución manual" | Must | ✅ |
| HU-19 | Derivar a Nivel 2 y registrar solución devuelta | Área destino y motivo; estado Derivada; retorno → aprobación con marca "Resolución Nivel 2" | Must | ✅ |

## Requisitos funcionales
| ID | Módulo | Requisito | MVP |
|---|---|---|---|
| RF-01 | Seguridad | Autenticar contra API del login institucional; sin credenciales propias | ✅ |
| RF-02 | Seguridad | Perfiles y restricción por perfil | ✅ |
| RF-03 | Consultas | Registro con número, fechas, canal, solicitante, área, módulo, texto, operador y estado | ✅ |
| RF-04 | Consultas | Tipificar y clasificar por categoría/subcategoría de catálogo | ✅ |
| RF-05 | Consultas | Clasificación automática; supervisor corrige; guarda sugerido, final y usuario | ◐ |
| RF-06 | Consultas | Derivar a Nivel 2 con motivo; fechas de envío/retorno; solución → aprobación | ✅ |
| RF-07 | Asistente | Sugerencia solo con documentación vigente a la fecha y consultas aprobadas (RAG) | ✅ |
| RF-08 | Asistente | Mostrar fuentes con acceso al original | ✅ "Ver documento" (2026-12-12, sin Signed URL) |
| RF-09 | Asistente | Nivel de confianza y declaración de información insuficiente | ✅ |
| RF-10 | Asistente | Recuperar y mostrar consultas similares aprobadas automáticamente | ✅ |
| RF-11 | Asistente | Advertir si versión vigente a la fecha ≠ versión actual | ✅ |
| RF-12 | Aprendizaje | Registrar acción del operador: aceptada, corregida, descartada | ✅ |
| RF-13 | Aprendizaje | Bandeja de aprobación (supervisor y referente) | ✅ |
| RF-14 | Aprendizaje | Solo pares aprobados con autor, aprobador y fecha entran al conocimiento | ✅ |
| RF-15 | Documentación | Carga con metadatos: módulo, sección, tipo, versión, vigencia, responsable | ✅ |
| RF-16 | Documentación | Extraer texto (OCR), fragmentar e indexar conservando módulo y sección | ◐ (OCR diferido, ADR-011 / T-31) |
| RF-17 | Documentación | Versionar por vigencia, dar de baja sin perder historial | ✅ |
| RF-18 | Privacidad | Anonimizar datos de afiliados en sugerencias y respuestas | ✅ |
| RF-19 | Reportes | Tablero por período, canal, categoría, operador, estado; tiempo medio; tasa de aceptación | ◐ (solo por período) |
| RF-20 | Reportes | Listado de sin respuesta / baja confianza por tema | ◐ |
| RF-21 | Reportes | Exportar a Excel y PDF | ⏳ |
| RF-22 | Admin | ABM de catálogos | ⏳ (seed) |
| RF-23 | Auditoría | Registrar accesos y acciones relevantes | ✅ |
| RF-24 | Consultas | Copiar respuesta final y guardarla | ✅ |
| RF-25 | Consultas | Marcas de resolución con motivo obligatorio → aprobación y faltantes | ✅ |
| RF-26 | Asistente | Gestionar EX-03 a EX-10 | ◐ (ver tabla EX) |
| RF-27 | Admin | Retención parametrizable con mínimo legal | ⏳ |

## Requisitos no funcionales
| ID | Requisito | Cómo se verifica en el MVP |
|---|---|---|
| RNF-01 | Solo usuarios autenticados; sanitización contra XSS, SQLi, Prompt Injection | CP-09, CP-10, CP-12 |
| RNF-02 | HTTPS + HSTS, UUID opacos, Signed URLs, cifrado en reposo | HTTPS y UUID ✅; resto ⏳ |
| RNF-03 | Modelo local: nada sale a terceros | Ollama en el mismo host, sin API keys externas |
| RNF-04 | Datos de afiliados siempre anonimizados en respuestas (Ley 25.326) | CP-11 |
| RNF-05 | Solo fuentes internas vigentes; sin fuente no responde | CP-02, CP-03 |
| RNF-06 | Sugerencia ≤ 10 s (90 %); búsquedas ≤ 3 s | Medir `tiempo_procesamiento_ms`; en VPS sin GPU se documenta el desvío. **Nota (2026-12-03, ADR-003):** en CPU no se cumple (PC de desarrollo: ~33 s estimados); `IA_TIMEOUT_S` se fija al valor medido en el VPS y el desvío se reporta como hallazgo de IA local. Con GPU se mantiene 8,5 s |
| RNF-07 | Si falla la IA, el registro sigue funcionando | CP-04 |
| RNF-08 | Escalable a más módulos sin rediseño | `RecuperadorInterface`, módulo como FK |
| RNF-09 | Español, sin capacitación, registrar en ≤ 3 pasos | Prueba con usuario |
| RNF-11 | Trazabilidad: versión de documentos, consultas y modelo usados | `sugerencias.version_modelo` + `fuentes_citadas` |
| RNF-12 | Umbrales y catálogos configurables sin código | Tabla `parametros` |
| RNF-13 | Chrome, Edge, Firefox | Manual |

## Excepciones
| ID | Situación | Comportamiento | Estado/marca | MVP |
|---|---|---|---|---|
| EX-01 | Sin documentación que sustente | Informa sin fuente; operador registra solución | marca `SIN_DOCUMENTACION` | ✅ |
| EX-02 | Ninguna sugerencia sirve | Descarta con motivo; resolución manual | marca `RESOLUCION_MANUAL` | ✅ |
| EX-03 | IA no responde / timeout | Aviso; consulta queda igual registrada | estado `PENDIENTE_SUGERENCIA` | ✅ |
| EX-04 | Login no disponible | No hay ingreso; mensaje claro; se registra | — | ✅ |
| EX-05 | Fuentes vigentes contradictorias | Muestra ambas con aviso, no elige | aviso `CONFLICTO_FUENTES` | ◐ |
| EX-06 | Sin versión vigente a la fecha | Ofrece la más cercana marcada como no vigente | aviso `VERSION_NO_VIGENTE_A_LA_FECHA` | ✅ |
| EX-07 | Confianza bajo umbral | Advertencia, confirmación obligatoria, bandeja de control | marca `CONTROL_SUPERVISOR` | ◐ |
| EX-08 | Anonimización no asegurada | No se libera; operador revisa y edita; queda registrado | estado `REVISION_ANONIMIZACION` | ✅ |
| EX-09 | Documento ilegible/vacío/no soportado | No se indexa | estado versión `PARA_REVISION` | ✅ |
| EX-10 | Consulta de módulo fuera del piloto | Informa fuera de alcance | marca `FUERA_DE_ALCANCE` | ✅ |
