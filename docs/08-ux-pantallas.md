# 08 · UX, pantallas y heurísticas

## Pantallas
| N.º | Pantalla | Perfil | Contenido clave | MVP |
|---|---|---|---|---|
| 0 | Ingreso | Todos | Usuario/contraseña institucional; banner EX-04 (login institucional caído) con `aria-live`; tras ingresar vuelve a la ruta pedida (`?volver=`, solo rutas internas validadas, ver docs/05) | ✅ |
| 1 | Bandeja de consultas | Operador, Supervisor | Tabla: nº, fecha registro, fecha problema, canal, solicitante, estado (texto + ícono), marca. Filtros estado/canal/fecha de registro (en la URL; "desde" ≤ "hasta" validado antes de pedir) y paginación de 20 (página fuera de rango: "Esta página ya no tiene consultas (puede que la lista haya cambiado)." + "Ir a la página 1"). **Mesa compartida:** todos ven todas las consultas; el supervisor solo lee (sin "Registrar consulta"). Implementada en T-19 | ✅ |
| 1b | Bandeja vacía | Operador, Supervisor | "No hay consultas abiertas" (mesa compartida: no "No tenés") + botón Registrar consulta (solo si el menú incluye `nueva_consulta`). Con filtros sin resultados: "No hay consultas que coincidan con los filtros." + Limpiar filtros | ✅ |
| 2 | Nueva consulta | Operador | Canal, solicitante (≤ 200, con contador), área, módulo (preseleccionado si hay uno solo), fecha del problema (máx. hoy en hora de Argentina, sin valor por defecto), texto (≤ 10.000, con contador). Listas de `GET /catalogos/{tipo}`. Un solo paso: "Registrar y pedir sugerencia" (principal) y "Registrar". Validación previa con foco en el primer error; los errores del backend (`FECHA_PROBLEMA_FUTURA`, `CANAL_INVALIDO`, `AREA_INVALIDA`, `MODULO_INVALIDO`) se muestran junto al campo; botones deshabilitados mientras se envía. Otro perfil ve "Solo los operadores pueden registrar consultas." | ✅ |
| 3 | Consulta con sugerencia | Operador (Supervisor lee) | Panel izq.: datos de la consulta, resultado de la anonimización (tipos y cantidades), texto anonimizado y texto original plegado ("Ver texto original"). Panel der.: sugerencia como texto plano con citas `[F1]` enlazadas a la fuente, confianza con número y palabra ("Confianza: 81 % · alta") + barra, avisos (EX-07, EX-05, EX-06, RF-11), fuentes (doc · sección · v · vigencia, "Versión actual: vN" si difiere), similares (pendiente). Al reabrir la consulta (GET) se ven igual: citas enlazadas y RF-11 con `ref`, `seccion`, `version_actual` y `vigente_a_la_fecha` de `FuenteCitadaDetalle`. Con estado `REVISION_ANONIMIZACION` nunca se muestra el texto, aunque `anonimizacion.ok` venga en true. Contadores de caracteres en code points, como el backend. "Pedir sugerencia" solo con estado Abierta / Pendiente de sugerencia y perfil Operador. Copiar. **T-19 entrega Pedir sugerencia y Copiar; Usar · Corregir · Resolver a mano · Derivar a Nivel 2 llegan en T-21/T-22** | ✅ |
| 3b | Consulta sin sugerencia | Operador | Banner EX-03 (con Reintentar) / EX-01 / EX-10 / EX-08 (no se muestra el texto; si la consulta sigue Pendiente, "Pedir sugerencia de nuevo") / entrada con anonimización incompleta. 409 `CONFLICTO_CONCURRENTE` y `ESTADO_NO_ADMITE_SUGERENCIA`: aviso y recarga automática de la consulta. Resolver a mano · Derivar: T-21/T-22 | ✅ |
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
| EX-05 (T-19) | "Las fuentes encontradas no dicen lo mismo. Revisá las citas antes de usar la respuesta." |
| EX-08 sin texto (pantalla 3b, T-19) | "La sugerencia quedó en revisión: no pudimos asegurar que no contenga datos de afiliados, por eso no se muestra." (el mensaje EX-08 de arriba queda para la revisión de la pantalla 5) |
| Entrada incompleta (T-19) | "No pudimos ocultar con seguridad todos los datos personales del texto, así que la consulta no se envió al asistente. Quedó en revisión de anonimización." |
| 409 `CONFLICTO_CONCURRENTE` (T-19) | "Otra persona modificó esta consulta mientras tanto. Actualizamos la pantalla con los datos más recientes." |
| 409 `ESTADO_NO_ADMITE_SUGERENCIA` (T-19) | "Esta consulta ya no admite pedir una sugerencia porque cambió de estado. Actualizamos la pantalla con los datos más recientes." |
| Generación cancelada (T-19) | "Cancelaste la búsqueda. La consulta sigue guardada y podés pedir la sugerencia de nuevo." |
| Bandeja vacía / sin resultados (T-19) | "No hay consultas abiertas" · "No hay consultas que coincidan con los filtros." · Página fuera de rango: "Esta página ya no tiene consultas (puede que la lista haya cambiado)." |

## Heurísticas de Nielsen (tabla obligatoria Entrega 2, sección 4)
| Heurística | Evidencia a mostrar | Captura |
|---|---|---|
| 1. Visibilidad del estado | Spinner con texto mientras genera ("Buscando en la documentación vigente al 10/08/2025…", panel con `aria-busy`); estado de la consulta con texto + ícono en bandeja y detalle; "Mostrando 1–20 de 45 consultas"; confianza con número y palabra; estado de cada versión de documento; contador de pendientes en el menú | Pantalla 3 generando |
| 2. Coincidencia con el mundo real | Vocabulario del dominio (fecha del problema, Pendiente de sugerencia, versión vigente, derivar a Nivel 2); fuentes como "documento · sección · v1 · vigencia 01/01/2025 al 31/12/2025"; banners 3b sin códigos (no se muestran `IA_NO_DISPONIBLE` ni `409`) | Pantalla 3b |
| 3. Control y libertad | Cancelar la generación (la consulta queda guardada); Reintentar en EX-03; filtros en la URL (Atrás los conserva) y "Limpiar filtros"; Cancelar en el alta; descartar sugerencia y diálogo al salir con cambios (pendientes) | Pantalla 3 |
| 5. Prevención de errores | Fecha del problema no futura validada en front (`max` + validación) y back, sin valor por defecto; obligatorios y contadores (200 / 10.000) antes de enviar; botones deshabilitados durante el envío y la generación (sin doble envío); "desde" ≤ "hasta" en la bandeja; motivo obligatorio; botón destructivo sin foco inicial; validación de vigencia superpuesta | Pantalla 2 / 7 |
| 9. Reconocer y recuperarse de errores | Mensajes con qué pasó y qué hacer (tabla anterior); errores del backend junto al campo con foco; 409 con recarga automática; consulta nunca se pierde ante caída de IA | Banner EX-03 |
| 6. Reconocer antes que recordar (extra) | Consultas similares mostradas automáticamente | Pantalla 3 |
La rúbrica exige además **prueba con usuario real**: ver protocolo en `10-pruebas.md`.

## Accesibilidad mínima (WCAG 2.2 AA)
Contraste 4.5:1 · estados con texto + ícono · navegación completa por teclado con foco visible · diálogos que atrapan y devuelven el foco · `aria-live` para avisos · labels reales · zonas de clic ≥ 44 px.
Evidencia T-19 (pantallas 1, 2, 3, 3b): errores asociados al campo con `aria-invalid` + `aria-describedby`; foco al primer error y al título del panel al llegar el resultado; carga con `role="status"` y `aria-busy`; avisos de acción en región `aria-live`; citas `[F1]` que llevan el foco a la fuente; tabla con `caption` y `th scope`; tests con axe-core sin violaciones (salvo contraste, verificado a mano).
