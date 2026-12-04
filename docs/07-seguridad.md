# 07 · Seguridad y privacidad

## Anonimización (Ley 25.326)
Doble pasada: **entrada** (consulta y fragmentos antes de embeddings/prompt) y **salida** (sugerencia antes de mostrarla).

Implementación: `backend/app/modules/anonimizacion/service.py` (T-15). Reglas propias (regex + disparadores de contexto), **sin NER ni LLM**: se aplicó el fallback de docs/09 ("Presidio pesado → solo regex + disparadores"). Es determinístico e idempotente. Contrato en docs/05.

| Entidad | Detección (implementada) | Marcador |
|---|---|---|
| Email | Forma `usuario@dominio.tld` | `<EMAIL>` |
| CUIL/CUIT | Prefijo `20\|23\|24\|27\|30\|33\|34` + 8 dígitos + verificador, con o sin separadores (`-`, `.`, `/`, espacio). Se valida el dígito verificador | `<CUIL>` |
| N.º de afiliado | Formato sintético `\d{6,10}/\d{2}`, o número tras "afiliado/a" o "credencial" (con "N°"/"nro."/"número" opcional) | `<AFILIADO>` |
| Matrícula profesional | "matrícula" (profesional/provincial/nacional), "M.P.", "M.N." o "Mat." + 3 a 6 dígitos | `<MATRICULA>` |
| Teléfono | Con disparador ("teléfono", "tel.", "cel./celular", "WhatsApp", "wsp", "móvil") o con estructura de teléfono (prefijo `+54`/`9`, característica, `15`, bloques de 3-4 + 4 dígitos) | `<TELEFONO>` |
| DNI | Con disparador ("DNI", "D.N.I.", "documento", "doc.") o, sin disparador, 7–8 dígitos sueltos o con puntos/espacios (`12.345.678`). Se excluyen montos (`$`, `,dd`) | `<DNI>` |
| Nombre de persona | Disparador + palabras con mayúscula inicial o todo en mayúsculas (ver abajo) | `<NOMBRE>` |
| Domicilio | "calle/av./avda./pasaje/bv./diagonal/barrio" + hasta 4 palabras + número; "domicilio en", "domiciliado/a en", "vive en", "reside en" + dirección con número; "domicilio:"/"dirección:" + cláusula | `<DOMICILIO>` |
| Datos de salud / diagnóstico | **Solo con disparador**: "diagnóstico", "patología", "dx", "afección", "enfermedad" seguidos de `:` (se reemplaza la cláusula) o, junto con "padece", "sufre", "cuadro", seguidos de un término de la lista clínica sintética y configurable (`TERMINOS_SALUD`) | `<DATO_SALUD>` |

**Orden de aplicación** (obligatorio, lo exigen los datos sintéticos de T-05): `EMAIL` → `CUIL` → `AFILIADO` → `MATRICULA` → `TELEFONO` → `DNI` → `NOMBRE` → `DOMICILIO` → `DATO_SALUD`. Los patrones más específicos van primero: si `DNI` corriera antes, se comería los 8 dígitos centrales del CUIL o partes de un teléfono y dejaría restos sin marcar. `entidades` y `cantidades` se informan en este mismo orden.

**Normalización Unicode previa** (idempotente; el texto devuelto ya está normalizado): espacios Unicode (NBSP, espacio fino, ideográfico, etc.) → espacio; guiones Unicode (guion largo, signo menos, guion de ancho completo, etc.) → `-`; caracteres invisibles (guion blando, ancho cero, BOM, etc.) → se eliminan; `@`, `.` y `/` de ancho completo → su versión ASCII (los dígitos de ancho completo `０-９` no se convierten, pero las reglas los detectan igual porque `\d` los incluye). Así un NBSP o un guion largo no evaden las reglas.

**Teléfono más estricto que la regex original.** La regex del diseño inicial (`(\+?54)?\s?(0?\d{2,4})?[\s-]?(15)?\d{6,8}`) aceptaba cualquier número de 6–8 dígitos. Ahora hace falta estructura de teléfono o un disparador; un número suelto de 7 u 8 dígitos se toma como `<DNI>`.

**Nombres.** Disparadores: "afiliado/a(s)", "paciente(s)", y los que se sumaron: "titular", "beneficiario/a(s)", "señor/a", "señorita", "Sr./Sra./Srta.", "Dr./Dra.", "Lic.". Separador `:`, `,` o espacio. Se reconocen nombres compuestos (hasta 5 palabras, con conectores "de", "del", "la", "y"…), con apóstrofo (`D'Angelo`), con guion, todo en mayúsculas ("AFILIADO: GOMEZ MARIA") y en formato "Apellido, Nombre". Se excluyen artículos y siglas frecuentes ("El", "DNI", "CUIL"…) como primera palabra.

**Motivos de `completo=False`** (aplican en los **dos modos**; en salida disparan EX-08, en la ingesta la versión va a `PARA_REVISION`, ver T-13). Se informan en `motivos` como códigos:

| Código | Cuándo |
|---|---|
| `NUMERO_RESIDUAL` | Queda sin marcar un número de 7 o más dígitos, con hasta 2 separadores no alfanuméricos entre dígitos (incluido el salto de línea, la coma o `_`) |
| `CONTEXTO_SIN_MARCAR` | Un disparador ("DNI", "CUIL", "CUIT", "documento", "afiliado/a", "teléfono", "tel", "cel", "matrícula") seguido de cualquier dígito sin marcar. `O`/`o` (y `З` cirílica) cuentan como dígito cuando van seguidas de otro dígito u otra `O` |
| `EMAIL_RESIDUAL` | Queda algo con forma de email (`x@dominio`) |
| `CUIL_DV_INVALIDO` | Un CUIL con dígito verificador inválido. Se marca igual como `<CUIL>` |
| `TEXTO_EXCEDIDO` | El texto supera 100.000 caracteres (`MAX_CARACTERES`): no se procesa y se devuelve texto vacío |
| `REAPARECE_ORIGINAL` | Solo modo salida, con `texto_original`: una entidad del texto original reaparece en la salida. Se compara sin tildes ni mayúsculas y con espacios normalizados; en nombres, también palabra por palabra ("la Sra. Gómez" → "Gómez"), y en domicilios, también sin el prefijo de calle. Tope: 200 entidades buscadas. La reaparición se reemplaza por el marcador y además baja `completo` |

**Lo que no dispara sospecha** (se excluye antes de buscar números largos): fechas (`dd/mm/aaaa`, `aaaa-mm-dd`, con `/`, `.` o `-`), horas (`hh:mm[:ss]`), montos con parte entera `\d{1,3}(.\d{3})*` (con `$` o con `,dd`), UUID, expedientes GDE `EX-AAAA-N-ORG`, `N/AAAA` después de "Expte.", "Res."/"Resolución", "Disp."/"Disposición" o "Decreto", y versiones (`v1.2.3`, "versión 2.0").

**Falla cerrada deliberada.** Ante la duda, el anonimizador marca sospecha en lugar de liberar: por ejemplo, un rango horario compuesto como `10:30-11:45:20` da `NUMERO_RESIDUAL`. Es preferible una revisión manual de más que una fuga.

**Limitaciones conocidas** (consecuencia de no tener NER):
- Nombres en minúscula o sin disparador ("hablé con juan pérez", "Juan Pérez llamó") no se detectan.
- Un DNI escrito con letras ("treinta millones…") no se detecta.
- Una matrícula repetida sin prefijo ("la 4521") no se detecta.

**Logs:** cuando `completo=False`, se registra el evento `anonimizacion.incompleta` con el modo y **solo los códigos de motivo**; nunca el texto ni los valores. El resultado lleva tipos y cantidades, no valores; no hay mapeo reversible.

**Nota para T-18:** llamar `anonimizar(sugerencia, "salida", texto_original=<texto original de la consulta>)` y auditar `cantidades` y `motivos` en la **misma transacción** que la sugerencia. Si `completo=False` → `REVISION_ANONIMIZACION` (EX-08) y `marcar_sospechosos(r.texto)` para la vista de revisión.

**Revisión manual de EX-08 (T-21).** El operador edita el texto marcado `⟦…⟧`; el texto revisado se vuelve a pasar por `anonimizar(..., "salida", texto_original=...)`. Si sigue incompleto → 422 y la sugerencia queda sin liberar. Si queda completo, se guarda el texto re-anonimizado **en reemplazo** del marcado (no hay historial del marcado) y la consulta vuelve a `EN_ANALISIS`. Ni el marcado ni el revisado van a logs o auditoría (solo los códigos de motivo en el log del rechazo). Si el operador **descarta** la sugerencia EX-08 sin revisarla, el texto marcado se borra (`texto = null`) y la consulta vuelve a `EN_ANALISIS` sin liberar nada.

**Revisión de la entrada incompleta (T-21, decisión de la desarrolladora 2026-12-04).** La consulta en `REVISION_ANONIMIZACION` por entrada incompleta se destraba con `PATCH /consultas/{id}/anonimizacion`: el operador corrige el texto anonimizado, se re-anonimiza contra `texto_original` y solo si queda completo se guarda (reemplaza al anterior) y la consulta pasa a `EN_ANALISIS`, donde se resuelve a mano o se deriva, sin IA.

**Respuesta final y conocimiento (T-21).** La respuesta final que escribe el operador puede tener datos del afiliado: se guarda tal cual (como `texto_original`), solo la ven OPERADOR y SUPERVISOR, y nunca va a logs ni auditoría. Lo que pasa a `conocimiento` (que después va a prompts y embeddings) se re-anonimiza en `conocimiento.service.proponer`; si no queda completo, el caso no se crea.

**Asunto de la consulta.** Título corto que se muestra en la bandeja. Regla estricta: si el anonimizador detecta cualquier dato personal en el asunto (`completo=False` o algo reemplazado), `POST /consultas` responde 422 `ASUNTO_CON_DATOS_PERSONALES` y no registra la consulta; así el asunto se guarda siempre sin datos ni marcadores y nunca va a logs, auditoría ni al prompt. Limitación: la red es de regex (ADR-014) y un nombre sin contexto puede no detectarse; por eso la ayuda del formulario le pide al operador que no incluya datos del afiliado.

Nunca: loguear `texto_original`, enviarlo a Ollama, ni incluirlo en exportaciones.

## Autenticación y sesión
Implementación: `backend/app/modules/seguridad/` (T-08). Contrato de los endpoints y códigos de error en docs/05 ("Sesión"); decisiones en ADR-013.

**Login delegado**
- Las credenciales viajan solo al adaptador `LoginInstitucionalClient`; no se guardan ni se loguean. El perfil lo define AIMA con su tabla `usuarios`; el `rol` que devuelve el login institucional se ignora.
- Sin enumeración de usuarios: si el login institucional rechaza las credenciales, el 401 `CREDENCIALES_INVALIDAS` sale **antes** de buscar el usuario en la base de AIMA (solo se inserta el `LOGIN_FALLIDO`, sin el usuario tipeado), así la respuesta no depende de si el usuario existe en AIMA.
- Rate limit del login: **pendiente**, queda para T-25.

**Cookie `aima_session`**
- Firmada con itsdangerous (`URLSafeSerializer`, `SECRET_KEY`, salt propio). El payload lleva solo IDs y marcas de tiempo (usuario, `id_login`, `sid`, ingreso, última actividad, última revalidación); **no** lleva perfil ni nombre: el perfil se lee de la base en cada pedido, así un cambio de perfil rige de inmediato.
- `HttpOnly`, `SameSite=Strict`, `Path=/`, `Secure` configurable con `SESION_COOKIE_SECURE` (default `true`; `false` solo para desarrollo local en `http://localhost`).
- Expiración **deslizante** a los 30 min de inactividad (`SESION_INACTIVIDAD_MIN`): cada pedido autenticado renueva la marca. **Sin vida máxima** (decisión de la desarrolladora): una sesión con actividad continua no vence sola; la acotan la revalidación y la revocación.

**Sesiones y revocación**
- Cada login genera un `sid` UUIDv4 nuevo (no se reutiliza el de una cookie anterior) y una fila en `sesiones` (docs/04).
- Revocación **persistente** en la tabla `sesiones` (decisión de la desarrolladora; sobrevive a reinicios del backend). Motivos: `LOGOUT`, `INACTIVO_INSTITUCIONAL` (baja en el login institucional), `USUARIO_DESACTIVADO` (`activo = false` en AIMA), `PERFIL_INVALIDO` (perfil desconocido en AIMA). Al revocar por baja se revocan todas las sesiones del usuario (`revocar_sesiones_de_usuario`). Sesión revocada, vencida o con firma inválida → 401 y se borra la cookie.
- En cada pedido autenticado se verifica contra la base que el `sid` exista y no esté revocado, y que el usuario siga activo y con un perfil válido.

**Revalidación contra el login institucional**
- `esta_activo` se revalida cada 15 min (`SESION_REVALIDACION_MIN`). Si responde `false` → revocación `INACTIVO_INSTITUCIONAL` y 401.
- Login caído al revalidar (timeout `LOGIN_TIMEOUT_S`, default 3 s):
  - la sesión sigue durante **15 min de gracia** (`SESION_REVALIDACION_GRACIA_MIN`) a partir del vencimiento de la revalidación;
  - después de una falla, **pausa de 60 s** (`PAUSA_TRAS_FALLA_LOGIN_S`, igual que el circuit breaker de la IA) en la que no se vuelve a llamar al login (decisión de la desarrolladora): los pedidos no esperan el timeout uno por uno;
  - vencida la gracia → 503 `LOGIN_NO_DISPONIBLE` (EX-04), auditado como `LOGIN_SERVICIO_NO_DISPONIBLE` **una sola vez por `sid`**.
- EX-04 en el ingreso: login caído → 503 con el mensaje "El sistema de ingreso institucional no responde. Intentá en unos minutos." + auditoría `LOGIN_SERVICIO_NO_DISPONIBLE` (detalle: servicio y `motivo_codigo` técnico, p. ej. `TIMEOUT`).

**CSRF:** `SameSite=Strict` + header `X-Requested-With: XMLHttpRequest` obligatorio en las escrituras (`POST`, `PATCH`, `PUT`, `DELETE`), **también en el login** → si falta, 403 `CSRF_INVALIDO`.

**Límites conocidos**
- Un usuario desactivado y reactivado en AIMA sin ningún pedido de por medio conserva su sesión: la revocación por `USUARIO_DESACTIVADO` ocurre recién en el siguiente pedido. Se resuelve cuando el ABM de usuarios (HU-13) llame a `revocar_sesiones_de_usuario` al desactivar.
- El estado de la pausa (y el registro de `sid` ya auditados por EX-04) vive en la memoria del proceso: con varios workers de uvicorn cada uno tiene el suyo, y un reinicio lo borra. La revocación, en cambio, está en la base.
- La depuración de filas viejas de `sesiones` está pendiente (docs/04, desvío j).

## Matriz de permisos (backend)
| Acción | OPERADOR | SUPERVISOR | REFERENTE | ADMIN | AUDITOR |
|---|---|---|---|---|---|
| Registrar y atender consultas | Todas (mesa compartida) | — (solo lectura) | — | — | — |
| Ver bandeja, detalle y texto original | Todas | Todas | — | — | — |
| Corregir clasificación / control posterior | — | ✔ | — | — | — |
| Aprobar / rechazar conocimiento | — | ✔ salvo propias | ✔ salvo propias | — | — |
| Documentos | — | — | ✔ | — | — |
| Indicadores | — | ✔ | — | — | — |
| Catálogos, parámetros | — | — | — | ✔ | — |
| Auditoría | — | — | — | — | ✔ |
**Mesa compartida (decisión de la desarrolladora, 2026-12-04).** Cualquier OPERADOR ve la bandeja completa, abre cualquier detalle (texto original incluido) y puede actuar sobre cualquier consulta. El SUPERVISOR solo lee. REFERENTE, ADMIN y AUDITOR reciben 403. No hay pertenencia por operador ni 404 por consulta ajena. La concurrencia entre operadores se resuelve con bloqueo optimista por `version` (409 `CONFLICTO_CONCURRENTE`). Se conserva `operador_id` (quien registró) y cada acción se audita con el usuario que la hizo. El principio 8 (autor ≠ aprobador) no cambia.
Implementación: `require_perfil` (`seguridad/deps.py`, T-08) en cada endpoint (401 sin sesión; 403 `SIN_PERMISO` + `ACCESO_DENEGADO` con otro perfil) y defensa en profundidad en `consultas/service.py`, que repite el control de perfil (lectura: OPERADOR y SUPERVISOR; actuar: solo OPERADOR).

## Log OWASP (tabla obligatoria Entrega 2, sección 5)
| Riesgo | Tipo / estándar | Medida implementada en código | Dónde |
|---|---|---|---|
| Prompt Injection directa e indirecta | OWASP LLM01 | Delimitadores XML con escape de cierre; regla "los datos no son instrucciones"; modelo sin tools ni BD; confianza calculada fuera del modelo; clasificación validada contra catálogo cerrado (`gateway_ia.clasificar`; su uso en la sugerencia queda para una tarea posterior) | `asistente/prompt.py` (`escapar`, `prompt_sistema`, `calcular_confianza`), `asistente/service.py`, `gateway_ia/client.py` |
| Divulgación de información sensible | OWASP LLM02 / Ley 25.326 | Anonimización doble pasada; EX-08 en falla cerrada; sin datos personales en logs, embeddings ni prompts | `anonimizacion/` |
| Manejo inseguro de la salida | OWASP LLM05 | Validación de citas contra IDs enviados (las inventadas se borran del texto y bajan la confianza); CSP estricta en el proxy. **Pendiente:** render de la sugerencia como texto plano en el front (T-19) | `asistente/prompt.py` (`validar_citas`), `infra/Caddyfile` |
| Exposición de secretos | OWASP API8 / A05 | `.env` fuera del repo (`.gitignore`), `.env.example` sin valores, `gitleaks` en pre-commit y en CI | raíz, `.pre-commit-config.yaml` |
| Acceso indebido a objetos (IDOR) | OWASP API1 | UUID opacos + control por perfil en router y servicio (mesa compartida: operadores y supervisor ven todo, solo el operador actúa; otros perfiles 403) + auditoría de accesos denegados | `consultas/service.py` |
| Autorización por función | OWASP API5 | `require_perfil` por endpoint; segregación autor ≠ aprobador (CHECK + servicio) | `seguridad/deps.py`, `conocimiento/` |
| Consumo ilimitado / DoS de GPU | OWASP API4 / LLM10 | Tope de caracteres; timeout + circuit breaker. **Pendiente (T-25):** rate limit 10/min por usuario en sugerencias (`core/ratelimit.py` todavía no existe) | `gateway_ia/` |
| Inyección SQL / XSS | OWASP A03 | ORM y parámetros enlazados; validación Pydantic; React sin HTML crudo; escape de fórmulas CSV | todo |
| Archivos maliciosos | OWASP A08 | Lista blanca de extensión (pdf, jpg/jpeg, png, csv, txt) + firma del contenido (sin `python-magic`, ver abajo), tamaño máx. 20 MB (también cortado al leer el cuerpo), escritura atómica fuera del repo, procesamiento en worker sin privilegios; ClamAV post-MVP | `documentacion/service.py` |

### Validación de archivos (desvío de T-12)
`python-magic` no está entre las dependencias (además necesitaría `libmagic` instalada en la imagen). En su lugar, `documentacion/service.py` valida:
1. Extensión en lista blanca: `pdf`, `jpg`/`jpeg` (se guarda como `jpg`), `png`, `csv`, `txt` → si no, 422 `FORMATO_NO_PERMITIDO`.
2. Firma del contenido: PDF empieza con `%PDF-`, PNG con los bytes `89 50 4E 47 0D 0A 1A 0A`, JPEG con `FF D8 FF`. CSV y TXT: sin bytes nulos, sin firma binaria conocida y decodificables en UTF-8 o, si no, en cp1252 (planillas de Excel en Windows) → si no, 422 `CONTENIDO_NO_COINCIDE`.
3. Tamaño ≤ 20 MB → si no, 413 `ARCHIVO_DEMASIADO_GRANDE`.
Limitación: la firma confirma el tipo, no que el archivo sea inofensivo (un PDF con contenido activo pasa). Lo mitigan el procesamiento en el worker y ClamAV post-MVP.

## Acciones de auditoría
Códigos aprobados (`app/modules/auditoria/acciones.py`). El `detalle` solo admite IDs y códigos, nunca texto libre ni datos personales (docs/04, desvío i). Las de T-21 fueron aprobadas por la desarrolladora el 2026-12-04; T-21 suma la clave `conocimiento` a la lista blanca del detalle.
| Acción | Cuándo | Tarea |
|---|---|---|
| `ACCESO_DENEGADO` | Perfil no permitido → 403 (matriz de permisos, CP-09), desde `require_perfil` (T-08) y desde `consultas/service.py` (T-16, con `recurso=consulta`); detalle: `perfil`, `perfil_requerido`, `metodo`, `ruta` (la ruta se omite si tiene caracteres fuera de los admitidos en el detalle) | T-09 (uso en T-08/T-16) |
| `LOGIN_SERVICIO_NO_DISPONIBLE` | Login institucional caído → 503 (EX-04), al ingresar o al vencer la gracia de revalidación (una vez por `sid`) | T-09 (uso en T-08) |
| `LOGIN_OK` | `POST /sesion` exitoso | T-08 |
| `LOGIN_FALLIDO` | `POST /sesion` rechazado. Detalle: **solo** `motivo_codigo` (`CREDENCIALES_INVALIDAS`, `NO_HABILITADO`, `INACTIVO`); nunca el usuario tipeado ni la contraseña | T-08 |
| `LOGOUT` | `DELETE /sesion` con una sesión vigente (sin sesión no se audita) | T-08 |
| `DOCUMENTO_CREADO` | `POST /documentos` | T-12 |
| `VERSION_CARGADA` | `POST /documentos/{id}/versiones` (incluye en el detalle la versión cerrada automáticamente, si hubo) | T-12 |
| `VERSION_DADA_DE_BAJA` | `POST /versiones/{id}/baja` (estado anterior y nuevo, cantidad de fragmentos desactivados) | T-12 |
| `VERSION_PROCESADA` | El worker termina la ingesta de una versión. Acción del sistema, sin usuario (`usuario_id` nulo). Detalle: estado final (`INDEXADA` o `PARA_REVISION`), `motivo_codigo` (nulo si queda `INDEXADA`) y, opcionalmente, `cantidad` de fragmentos. Valores de `motivo_codigo` (con `PARA_REVISION`): `SIN_ARCHIVO`, `ILEGIBLE` (daño, cifrado o formato no soportado), `EXTRACCION_EXCEDIDA` (timeout de extracción), `DEMASIADAS_PAGINAS`, `REQUIERE_OCR`, `TEXTO_INSUFICIENTE` y `TEXTO_ILEGIBLE` (EX-09), `SIN_FRAGMENTOS`, `ANONIMIZACION_INCOMPLETA` y, al agotar los 3 intentos, `AGOTADO_IA`, `AGOTADO_TIMEOUT`, `AGOTADO_ERROR` y `AGOTADO_INTERRUMPIDO`. El texto para la pantalla (`motivo_revision`) sale de `MOTIVOS` en `workers/ingesta.py` | T-13 |
| `CONSULTA_REGISTRADA` | `POST /consultas`. Detalle: `estado`, `codigo` (del módulo), `cantidad` (entidades anonimizadas) y, si la anonimización de entrada fue incompleta, `motivo_codigo=ANONIMIZACION_INCOMPLETA` | T-16 |
| `CONSULTA_ESTADO_CAMBIADO` | Cambio de estado de una consulta (`transicionar`). Detalle: `estado_anterior`, `estado_nuevo` y `motivo_codigo` opcional. Valores de `motivo_codigo` que escribe T-18: `SIN_DOCUMENTACION` (EX-01), `IA_NO_DISPONIBLE` (EX-03), `ANONIMIZACION_SALIDA_INCOMPLETA` (EX-08), `FUERA_DE_ALCANCE` (EX-10), `ANONIMIZACION_INCOMPLETA` (entrada incompleta); la sugerencia OK no lleva motivo. T-21 suma: `ANONIMIZACION_REVISADA` (revisión EX-08), `SUGERENCIA_DESCARTADA` (descarte de la sugerencia en revisión), `RETORNO_NIVEL_2` y, al responder, el `origen` (`ACEPTADA`, `CORREGIDA`, `MANUAL`, `NIVEL_2`); la derivación no lleva motivo | T-16 |
| `SUGERENCIA_GENERADA` | `POST /consultas/{id}/sugerencias` cuando se guardó una fila en `sugerencias`: resultado OK, EX-01 o EX-08. Entidad `sugerencia`. Detalle: `estado` (de la consulta), `codigo` (`OK`, `EX-01`, `EX-08`), `cantidad` (reemplazos de la anonimización de salida) y `motivo_codigo` (lista: en EX-08, los motivos de anonimización; si no, los avisos). **Nunca texto.** Aprobada por la desarrolladora el 2026-12-04 | T-18 |
| `SUGERENCIA_NO_GENERADA` | Mismo endpoint cuando no hay fila de sugerencia: EX-03, EX-10 o entrada con anonimización incompleta (`codigo`: `EX-03`, `EX-10`, `ANONIMIZACION_INCOMPLETA`). Entidad `consulta`. Mismo detalle. Aprobada por la desarrolladora el 2026-12-04 | T-18 |
| `SUGERENCIA_ACEPTADA` | `PATCH /consultas/{id}/sugerencias/{sid}` con `ACEPTAR`. Entidad `sugerencia`. Detalle: `estado` (de la consulta), `estado_anterior`/`estado_nuevo` (de la sugerencia), `motivo_codigo` (`BAJA_CONFIANZA` o nulo) | T-21 |
| `SUGERENCIA_DESCARTADA` | Mismo endpoint con `DESCARTAR`. Mismo detalle. El motivo escrito queda en `sugerencias.motivo_descarte`, nunca en auditoría | T-21 |
| `ANONIMIZACION_REVISADA` | `PATCH .../sugerencias/{sid}/anonimizacion` aceptado (EX-08 liberada; entidad `sugerencia`) o `PATCH /consultas/{id}/anonimizacion` aceptado (entrada incompleta revisada; entidad `consulta`). Detalle: `estado` (`EN_ANALISIS`), `cantidad` (reemplazos de la re-anonimización), `motivo_codigo` (tipos de entidad reemplazados). Nunca el texto marcado ni el revisado. El rechazo (422) no se audita: no cambia nada | T-21 |
| `CONSULTA_DERIVADA` | `POST /consultas/{id}/derivaciones`. Entidad `derivacion`. Detalle: `estado` (`DERIVADA`), `estado_anterior`, `codigo` (área de Nivel 2) | T-21 |
| `RETORNO_NIVEL2_REGISTRADO` | `PATCH /consultas/{id}/derivaciones/{did}`. Entidad `derivacion`. Detalle: `estado` (`EN_ANALISIS`), `codigo` (área) | T-21 |
| `RESPUESTA_REGISTRADA` | `POST /consultas/{id}/respuesta`. Entidad `respuesta`. Detalle: `estado` (`RESPONDIDA`), `codigo` (origen), `motivo_codigo` (marca o nulo), `conocimiento` (`PROPUESTO`, `NO_APLICA` o `ANONIMIZACION_INCOMPLETA`). Nunca el texto ni el motivo | T-21 |
| `CONOCIMIENTO_PROPUESTO` | `conocimiento.service.proponer` (al registrar una respuesta `CORREGIDA`, `MANUAL` o `NIVEL_2`). Entidad `conocimiento`. Detalle: `estado` (`PENDIENTE_APROBACION`), `codigo` (origen), `cantidad` (reemplazos en la respuesta) | T-21 |
| `CONSULTA_CERRADA` | `POST /consultas/{id}/cierre`. Reemplaza a `CONSULTA_ESTADO_CAMBIADO` en esa transición (una sola fila). Detalle: `estado_anterior`, `estado_nuevo` | T-21 |
Las acciones que se sumen en otras tareas se agregan acá antes de usarse.

### Anonimización de entrada incompleta (regla para T-18)
Decisión de la desarrolladora: si la anonimización de entrada es incompleta (`anonimizacion.completa = false`), el texto **no va a la IA** y la consulta pasa a `REVISION_ANONIMIZACION`. T-16 solo deja el dato y el `motivo_codigo` en la auditoría; la transición la implementa T-18 (hecha: `motivo_codigo=ANONIMIZACION_INCOMPLETA`, auditoría `SUGERENCIA_NO_GENERADA`). La salida de ese estado es la revisión manual de la entrada (T-21, `PATCH /consultas/{id}/anonimizacion`). `solicitante` es dato personal: se guarda y se muestra a operador y supervisor, pero nunca va a prompts, embeddings ni logs.

## Cabeceras HTTP (reverse proxy)
`Strict-Transport-Security: max-age=31536000` · `Content-Security-Policy: default-src 'self'; frame-ancestors 'none'` · `X-Content-Type-Options: nosniff` · `Referrer-Policy: no-referrer`.

## Secretos (`.env.example`)
La lista completa de variables, con placeholders y comentarios, está en **`.env.example` en la raíz del repo**, que es la única fuente de verdad (no se copia acá para que no se desincronice). Se copia a `.env` (fuera del repo, `chmod 600` en el servidor) y se completa.

Variables sensibles (en `.env.example` llevan el placeholder `CAMBIAR` y nunca un valor real):
- `DB_PASSWORD` y la contraseña embebida en `DATABASE_URL` (deben coincidir).
- `SECRET_KEY`: valor largo y aleatorio (`openssl rand -hex 32`).
- `LOGIN_MOCK_PASSWORD`: es la única variable que recibe el contenedor `login-mock`.

El resto (`DB_NAME`, `DB_USER`, `DOMINIO`, `ARCHIVOS_DIR`, `RATE_LIMIT_SUGERENCIAS`, `LOGIN_API_URL`, `LOGIN_TIMEOUT_S`, `SESION_*`, `OLLAMA_*`, `IA_*`, `LOG_LEVEL`) es configuración, no secreto.
- `ARCHIVOS_DIR`: ruta absoluta; la configuración rechaza una ruta dentro del repositorio (default `/data/archivos`, volumen `archivos`).
- `LOG_LEVEL`: opcional, `DEBUG`, `INFO`, `WARNING`, `ERROR` o `CRITICAL` (default `INFO`; otro valor impide arrancar). Figura en `.env.example`.
