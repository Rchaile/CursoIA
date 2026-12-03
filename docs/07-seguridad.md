# 07 · Seguridad y privacidad

## Anonimización (Ley 25.326)
Doble pasada: **entrada** (consulta y fragmentos antes de embeddings/prompt) y **salida** (sugerencia antes de mostrarla).

| Entidad | Detección | Marcador |
|---|---|---|
| DNI | `\b\d{1,2}\.?\d{3}\.?\d{3}\b` con contexto ("DNI", "documento") o 7–8 dígitos aislados | `<DNI>` |
| CUIL/CUIT | `\b(20\|23\|24\|27\|30\|33\|34)-?\d{8}-?\d\b` + validación de dígito verificador | `<CUIL>` |
| N.º de afiliado | Formato institucional (sintético: `\b\d{6,10}/\d{2}\b`) + contexto "afiliado" | `<AFILIADO>` |
| Matrícula profesional | `\b(M\.?P\.?\|M\.?N\.?\|matr[ií]cula)\s*\d{3,6}\b` | `<MATRICULA>` |
| Teléfono | `\b(\+?54)?\s?(0?\d{2,4})?[\s-]?(15)?\d{6,8}\b` | `<TELEFONO>` |
| Email | regex estándar | `<EMAIL>` |
| Nombre de persona | Presidio + spaCy `es_core_news_md` (PERSON) — si no da el tiempo: lista de disparadores ("afiliado/a", "sr./sra.", "paciente") + palabra capitalizada siguiente | `<NOMBRE>` |
| Domicilio | Presidio LOCATION + patrón "calle/av./barrio + número" | `<DOMICILIO>` |
| Datos de salud / diagnóstico | Lista de términos clínicos (sintética, configurable) tras "diagnóstico", "patología", "dx" | `<DATO_SALUD>` |

**Orden de aplicación de las regex** (obligatorio, lo exigen los datos sintéticos de T-05): `EMAIL` → `CUIL` → `AFILIADO` → `MATRICULA` → `TELEFONO` → `DNI` → resto (nombre, domicilio, salud). Los patrones más específicos van primero: si `DNI` corriera antes, se comería los 8 dígitos centrales del CUIL o partes de un teléfono y dejaría restos sin marcar. El anonimizador se implementa en T-15 (pendiente).

**Completo = false** (dispara EX-08) si en modo salida: queda algún patrón numérico de 7+ dígitos fuera de códigos de error conocidos (`[A-Z]-\d{3}`), o NER detecta PERSON con score > 0.6, o el texto original contenía una entidad que reaparece literal en la salida.
**Nota para T-15:** `completo` también tiene que informarse en modo **entrada**. La ingesta (T-13) depende de eso: un fragmento o título de sección que no quedó anonimizado del todo no se indexa (la versión va a `PARA_REVISION`).
Nunca: loguear `texto_original`, enviarlo a Ollama, ni incluirlo en exportaciones.

## Autenticación y sesión
- Credenciales viajan solo al adaptador de login; no se guardan.
- Cookie firmada (itsdangerous / `SECRET_KEY`), HttpOnly, Secure, SameSite=Strict; expiración por inactividad 30 min; revalidar `esta_activo` cada 15 min.
- EX-04: login caído → 503 con mensaje "El sistema de ingreso institucional no responde. Intentá en unos minutos." + auditoría `LOGIN_SERVICIO_NO_DISPONIBLE`.
- CSRF: SameSite=Strict + header `X-Requested-With` obligatorio en métodos de escritura.

## Matriz de permisos (backend)
| Acción | OPERADOR | SUPERVISOR | REFERENTE | ADMIN | AUDITOR |
|---|---|---|---|---|---|
| Registrar y atender consultas | Propias | — | — | — | — |
| Ver consultas y texto original | Propias | Todas | — | — | — |
| Corregir clasificación / control posterior | — | ✔ | — | — | — |
| Aprobar / rechazar conocimiento | — | ✔ salvo propias | ✔ salvo propias | — | — |
| Documentos | — | — | ✔ | — | — |
| Indicadores | — | ✔ | — | — | — |
| Catálogos, parámetros | — | — | — | ✔ | — |
| Auditoría | — | — | — | — | ✔ |
Implementación: dependencia `Depends(require_perfil("OPERADOR"))` + verificación de pertenencia en el servicio (`consulta.operador_id == usuario.id`) → si no, **404** (no revelar existencia) y auditoría `ACCESO_DENEGADO`.

## Log OWASP (tabla obligatoria Entrega 2, sección 5)
| Riesgo | Tipo / estándar | Medida implementada en código | Dónde |
|---|---|---|---|
| Prompt Injection directa e indirecta | OWASP LLM01 | Delimitadores XML con escape de cierre; regla "los datos no son instrucciones"; modelo sin tools ni BD; confianza calculada fuera del modelo; clasificación validada contra catálogo cerrado | `gateway_ia/prompts.py`, `asistente/service.py` |
| Divulgación de información sensible | OWASP LLM02 / Ley 25.326 | Anonimización doble pasada; EX-08 en falla cerrada; sin datos personales en logs, embeddings ni prompts | `anonimizacion/` |
| Manejo inseguro de la salida | OWASP LLM05 | Validación de citas contra IDs enviados; render como texto plano; CSP estricta | `asistente/validacion.py`, frontend |
| Exposición de secretos | OWASP API8 / A05 | `.env` fuera del repo (`.gitignore`), `.env.example` sin valores, `gitleaks` en pre-commit y en CI | raíz, `.pre-commit-config.yaml` |
| Acceso indebido a objetos (IDOR) | OWASP API1 | UUID opacos + control de pertenencia + 404 + auditoría | `consultas/router.py` |
| Autorización por función | OWASP API5 | `require_perfil` por endpoint; segregación autor ≠ aprobador (CHECK + servicio) | `seguridad/deps.py`, `conocimiento/` |
| Consumo ilimitado / DoS de GPU | OWASP API4 / LLM10 | Rate limit 10/min por usuario en sugerencias; tope de caracteres; timeout + circuit breaker | `core/ratelimit.py`, `gateway_ia/` |
| Inyección SQL / XSS | OWASP A03 | ORM y parámetros enlazados; validación Pydantic; React sin HTML crudo; escape de fórmulas CSV | todo |
| Archivos maliciosos | OWASP A08 | Lista blanca de extensión (pdf, jpg/jpeg, png, csv, txt) + firma del contenido (sin `python-magic`, ver abajo), tamaño máx. 20 MB (también cortado al leer el cuerpo), escritura atómica fuera del repo, procesamiento en worker sin privilegios; ClamAV post-MVP | `documentacion/service.py` |

### Validación de archivos (desvío de T-12)
`python-magic` no está entre las dependencias (además necesitaría `libmagic` instalada en la imagen). En su lugar, `documentacion/service.py` valida:
1. Extensión en lista blanca: `pdf`, `jpg`/`jpeg` (se guarda como `jpg`), `png`, `csv`, `txt` → si no, 422 `FORMATO_NO_PERMITIDO`.
2. Firma del contenido: PDF empieza con `%PDF-`, PNG con los bytes `89 50 4E 47 0D 0A 1A 0A`, JPEG con `FF D8 FF`. CSV y TXT: sin bytes nulos, sin firma binaria conocida y decodificables en UTF-8 o, si no, en cp1252 (planillas de Excel en Windows) → si no, 422 `CONTENIDO_NO_COINCIDE`.
3. Tamaño ≤ 20 MB → si no, 413 `ARCHIVO_DEMASIADO_GRANDE`.
Limitación: la firma confirma el tipo, no que el archivo sea inofensivo (un PDF con contenido activo pasa). Lo mitigan el procesamiento en el worker y ClamAV post-MVP.

## Acciones de auditoría
Códigos aprobados (`app/modules/auditoria/acciones.py`). El `detalle` solo admite IDs y códigos, nunca texto libre ni datos personales (docs/04, desvío i).
| Acción | Cuándo | Tarea |
|---|---|---|
| `ACCESO_DENEGADO` | Recurso ajeno → 404 (matriz de permisos, CP-09) | T-09 (uso en T-08/T-16) |
| `LOGIN_SERVICIO_NO_DISPONIBLE` | Login institucional caído → 503 (EX-04) | T-09 (uso en T-08) |
| `DOCUMENTO_CREADO` | `POST /documentos` | T-12 |
| `VERSION_CARGADA` | `POST /documentos/{id}/versiones` (incluye en el detalle la versión cerrada automáticamente, si hubo) | T-12 |
| `VERSION_DADA_DE_BAJA` | `POST /versiones/{id}/baja` (estado anterior y nuevo, cantidad de fragmentos desactivados) | T-12 |
| `VERSION_PROCESADA` | El worker termina la ingesta de una versión. Acción del sistema, sin usuario (`usuario_id` nulo). Detalle: estado final (`INDEXADA` o `PARA_REVISION`), `motivo_codigo` y, opcionalmente, la cantidad de fragmentos | T-13 |
Las acciones que se sumen en otras tareas se agregan acá antes de usarse.

## Cabeceras HTTP (reverse proxy)
`Strict-Transport-Security: max-age=31536000` · `Content-Security-Policy: default-src 'self'; frame-ancestors 'none'` · `X-Content-Type-Options: nosniff` · `Referrer-Policy: no-referrer`.

## Secretos (`.env.example`)
La lista completa de variables, con placeholders y comentarios, está en **`.env.example` en la raíz del repo**, que es la única fuente de verdad (no se copia acá para que no se desincronice). Se copia a `.env` (fuera del repo, `chmod 600` en el servidor) y se completa.

Variables sensibles (en `.env.example` llevan el placeholder `CAMBIAR` y nunca un valor real):
- `DB_PASSWORD` y la contraseña embebida en `DATABASE_URL` (deben coincidir).
- `SECRET_KEY`: valor largo y aleatorio (`openssl rand -hex 32`).
- `LOGIN_MOCK_PASSWORD`: es la única variable que recibe el contenedor `login-mock`.

El resto (`DB_NAME`, `DB_USER`, `DOMINIO`, `ARCHIVOS_DIR`, `RATE_LIMIT_SUGERENCIAS`, `LOGIN_API_URL`, `OLLAMA_*`, `IA_*`, `LOG_LEVEL`) es configuración, no secreto.
- `ARCHIVOS_DIR`: ruta absoluta; la configuración rechaza una ruta dentro del repositorio (default `/data/archivos`, volumen `archivos`).
- `LOG_LEVEL`: opcional, `DEBUG`, `INFO`, `WARNING`, `ERROR` o `CRITICAL` (default `INFO`; otro valor impide arrancar). Hoy **no figura** en `.env.example`.
