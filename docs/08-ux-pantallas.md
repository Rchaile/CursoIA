# 08 · UX, pantallas y heurísticas

## Pantallas
| N.º | Pantalla | Perfil | Contenido clave | MVP |
|---|---|---|---|---|
| 0 | Ingreso | Todos | Usuario/contraseña institucional; banner EX-04 (login institucional caído) con `aria-live`; tras ingresar vuelve a la ruta pedida (`?volver=`, solo rutas internas validadas, ver docs/05) | ✅ |
| 1 | Bandeja de consultas | Operador, Supervisor | Tabla: nº, fecha registro, fecha problema, canal, solicitante, estado (texto + ícono), marca. Filtros estado/canal/fecha | ✅ |
| 1b | Bandeja vacía | Operador | "No tenés consultas abiertas" + botón Registrar | ✅ |
| 2 | Nueva consulta | Operador | Canal, solicitante, área, fecha del problema (máx. hoy), texto (contador de caracteres). Un solo paso + "Registrar y pedir sugerencia" | ✅ |
| 3 | Consulta con sugerencia | Operador | Panel izq.: datos de la consulta (texto anonimizado). Panel der.: sugerencia, barra de confianza, avisos, fuentes (doc · sección · v · vigencia), similares. Acciones: Usar · Corregir · Resolver a mano · Derivar a Nivel 2 · Copiar | ✅ |
| 3b | Consulta sin sugerencia | Operador | Banner EX-03 / EX-01 / EX-10 con Reintentar · Resolver a mano · Derivar | ✅ |
| 4 | Diálogo resolver / derivar | Operador | Marca (catálogo), motivo obligatorio, texto; derivación: área destino + motivo; retorno: respuesta Nivel 2 | ✅ |
| 5 | Confirmaciones | Operador | Toast de éxito; diálogo de cierre; revisión EX-08 con fragmentos resaltados ⟦…⟧ editables | ✅ |
| 6 | Bandeja de aprobación | Supervisor, Referente | Pregunta anonimizada, respuesta propuesta, marca, autor; Aprobar / Rechazar (motivo). Propias deshabilitadas con tooltip | ✅ |
| 7 | Documentos | Referente | Lista por sección con versiones, vigencias y estado (Procesando / Indexada / Para revisión + motivo). Carga de versión | ✅ |
| 8 | Tablero | Supervisor | 4 tarjetas: consultas por estado, tiempo medio de respuesta, % sugerencias aceptadas, % derivadas a Nivel 2 + listado de faltantes | ◐ |
| 9 | Auditoría | Auditor | Tabla filtrable | ◐ |

Navegación: barra superior (AIMA · módulo SIA · usuario/perfil · Salir) + menú lateral según perfil con contador de pendientes. Rutas con UUID: `/consultas/{uuid}`; migas visuales "Consultas › Consulta #1024".

## Recorrido central (demo de 3 minutos)
1. Login `operador1` → Bandeja.
2. Nueva consulta con fecha del problema 10/08/2025 y texto que incluye un DNI ficticio (consulta sintética C17) → la sugerencia cita la **versión 1** del Manual de Circuitos SIA (vigente en agosto de 2025, pide el Formulario F-60) y avisa que la versión actual es la v2 (RF-11); el DNI aparece como `<DNI>`.
3. Operador corrige y responde → Copiar → Cerrar.
4. Login `supervisor1` → Bandeja de aprobación → Aprobar.
5. Login `operador2` → consulta parecida → la sugerencia ahora cita el caso aprobado `[C1]`.
6. Apagar Ollama (`docker compose stop ollama`) → nueva consulta → queda `Pendiente de sugerencia` y se resuelve a mano.

## Mensajes (sin jerga técnica)
| Situación | Mensaje |
|---|---|
| Generando | "Buscando en la documentación vigente al {fecha}…" (spinner + botón Cancelar) |
| EX-01 | "No encontré documentación que respalde una respuesta. Podés registrar tu solución o derivar a Nivel 2." |
| EX-04 | "El sistema de ingreso institucional no responde. Intentá en unos minutos." (banner en el ingreso y, durante el uso, en el layout) |
| 401 en uso | "Tu sesión terminó. Volvé a ingresar." |
| EX-03 | "El asistente no respondió a tiempo. La consulta quedó guardada como Pendiente de sugerencia. Podés reintentar o resolver a mano." |
| EX-06 | "No hay una versión vigente para la fecha del problema. Te muestro la más cercana (v{n}, vigente {desde}–{hasta})." |
| RF-11 | "Esta respuesta usa la versión {n}, vigente a la fecha del problema. La versión actual es la {m}." |
| EX-07 | "Confianza baja: revisá la respuesta antes de usarla. Quedará marcada para control del supervisor." |
| EX-08 | "Revisá los datos resaltados antes de usar la respuesta: no pudimos asegurar que no contenga datos de afiliados." |
| EX-10 | "La consulta corresponde al módulo {x}, que todavía no está en el asistente." |
| 429 | "Hiciste muchas solicitudes seguidas. Esperá un minuto." |

## Heurísticas de Nielsen (tabla obligatoria Entrega 2, sección 4)
| Heurística | Evidencia a mostrar | Captura |
|---|---|---|
| 1. Visibilidad del estado | Spinner con texto mientras genera; estado de la consulta y de cada versión de documento siempre visibles; contador de pendientes en el menú | Pantalla 3 generando |
| 2. Coincidencia con el mundo real | Vocabulario del dominio (fecha del problema, derivar a Nivel 2, vigencia); sin errores técnicos crudos | Pantalla 3b |
| 3. Control y libertad | Cancelar generación; descartar sugerencia; reintentar; diálogo al salir con cambios | Pantalla 3 |
| 5. Prevención de errores | Fecha del problema no futura validada en front y back; motivo obligatorio; botón destructivo sin foco inicial; validación de vigencia superpuesta | Pantalla 2 / 7 |
| 9. Reconocer y recuperarse de errores | Mensajes con qué pasó y qué hacer (tabla anterior); consulta nunca se pierde ante caída de IA | Banner EX-03 |
| 6. Reconocer antes que recordar (extra) | Consultas similares mostradas automáticamente | Pantalla 3 |
La rúbrica exige además **prueba con usuario real**: ver protocolo en `10-pruebas.md`.

## Accesibilidad mínima (WCAG 2.2 AA)
Contraste 4.5:1 · estados con texto + ícono · navegación completa por teclado con foco visible · diálogos que atrapan y devuelven el foco · `aria-live` para avisos · labels reales · zonas de clic ≥ 44 px.
