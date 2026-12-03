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

**Completo = false** (dispara EX-08) si en modo salida: queda algún patrón numérico de 7+ dígitos fuera de códigos de error conocidos (`[A-Z]-\d{3}`), o NER detecta PERSON con score > 0.6, o el texto original contenía una entidad que reaparece literal en la salida.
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
| Archivos maliciosos | OWASP A08 | Lista blanca de extensión + MIME (`python-magic`), tamaño máx. 20 MB, procesamiento en worker sin privilegios; ClamAV post-MVP | `documentacion/` |

## Cabeceras HTTP (reverse proxy)
`Strict-Transport-Security: max-age=31536000` · `Content-Security-Policy: default-src 'self'; frame-ancestors 'none'` · `X-Content-Type-Options: nosniff` · `Referrer-Policy: no-referrer`.

## Secretos (`.env.example`)
La lista completa de variables, con placeholders y comentarios, está en **`.env.example` en la raíz del repo**, que es la única fuente de verdad (no se copia acá para que no se desincronice). Se copia a `.env` (fuera del repo, `chmod 600` en el servidor) y se completa.

Variables sensibles (en `.env.example` llevan el placeholder `CAMBIAR` y nunca un valor real):
- `DB_PASSWORD` y la contraseña embebida en `DATABASE_URL` (deben coincidir).
- `SECRET_KEY`: valor largo y aleatorio (`openssl rand -hex 32`).
- `LOGIN_MOCK_PASSWORD`: es la única variable que recibe el contenedor `login-mock`.

El resto (`DB_NAME`, `DB_USER`, `DOMINIO`, `ARCHIVOS_DIR`, `RATE_LIMIT_SUGERENCIAS`, `LOGIN_API_URL`, `OLLAMA_*`, `IA_*`) es configuración, no secreto.
