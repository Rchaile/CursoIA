# 05 · API

REST sobre HTTPS, JSON, prefijo `/api/v1`. Sesión en cookie `aima_session` (HttpOnly, Secure, SameSite=Strict, firmada). Todos los IDs en URL son UUID. Errores con formato único:

```json
{ "error": { "codigo": "FECHA_PROBLEMA_FUTURA", "mensaje": "La fecha del problema no puede ser posterior a hoy.", "campo": "fecha_problema" } }
```

## Endpoints
| Método y ruta | Perfil | Descripción | MVP |
|---|---|---|---|
| `POST /sesion` | Público | `{usuario, password}` → delega en API login → 200 `SesionYo` + cookie. Ver "Sesión" | ✅ |
| `GET /sesion/yo` | Todos | Usuario, perfil, menú permitido (`SesionYo`) | ✅ |
| `DELETE /sesion` | Todos | Logout, idempotente (204) | ✅ |
| `GET /catalogos/{tipo}` | Todos | Catálogos activos (canal, área, marca, área Nivel 2…) | ✅ |
| `POST /consultas` | Operador | Registrar consulta. Ver "Consultas" | ✅ |
| `GET /consultas?estado=&canal=&desde=&hasta=&pagina=&tamano=` | Operador, Supervisor (todas, mesa compartida) | Bandeja paginada. Ver "Consultas" | ✅ |
| `GET /consultas/{id}` | Operador, Supervisor | Detalle con sugerencias, derivaciones y respuesta | ✅ |
| `POST /consultas/{id}/sugerencias` | Operador | Generar sugerencia (RAG). Rate limit 10/min | ✅ |
| `PATCH /consultas/{id}/sugerencias/{sid}` | Operador | `{accion: ACEPTAR\|DESCARTAR, motivo?}` | ✅ |
| `PATCH /consultas/{id}/sugerencias/{sid}/anonimizacion` | Operador | Revisión manual EX-08: `{texto_revisado}` | ✅ |
| `POST /consultas/{id}/derivaciones` | Operador | `{area_destino_id, motivo}` → `DERIVADA` | ✅ |
| `PATCH /consultas/{id}/derivaciones/{did}` | Operador | `{respuesta_nivel_2, observacion?}` → `EN_ANALISIS` | ✅ |
| `POST /consultas/{id}/respuesta` | Operador | `{texto, origen, sugerencia_id?, marca_codigo?, motivo?, confirmo_baja_confianza?}` → `RESPONDIDA` | ✅ |
| `POST /consultas/{id}/cierre` | Operador | → `CERRADA` | ✅ |
| `PATCH /consultas/{id}/clasificacion` | Supervisor | `{tipo_id, categoria_id}` | ◐ |
| `POST /documentos` | Referente | JSON `{seccion_id, tipo_documento_id, titulo}` → 201. Ver "Documentación" | ✅ |
| `POST /documentos/{id}/versiones` | Referente | multipart: `archivo` + `vigencia_desde`, `vigencia_hasta?` → 201 con `version_cerrada_id` | ✅ |
| `GET /documentos?pagina=&tamano=` / `GET /documentos/{id}/versiones` | Referente | Lista paginada con última versión y estado de procesamiento / versiones del documento | ✅ |
| `POST /versiones/{id}/baja` | Referente | Pasa la versión a `ARCHIVADA` y desactiva sus fragmentos | ✅ |
| `GET /versiones/{id}/original` | Operador, Supervisor, Referente | Descarga (MVP: autorizado por sesión; post-MVP: Signed URL 5 min) | ◐ |
| `GET /bandejas/aprobacion` | Supervisor, Referente | Pendientes (excluye propias marcadas) | ✅ |
| `POST /conocimiento/{id}/aprobar` | Supervisor, Referente | Autor ≠ aprobador; encola indexación | ✅ |
| `POST /conocimiento/{id}/rechazar` | Supervisor, Referente | `{motivo}` obligatorio | ✅ |
| `GET /bandejas/control` · `POST /controles/{id}` | Supervisor | Control posterior EX-07 | ◐ |
| `GET /indicadores?desde=&hasta=` | Supervisor | Tablero | ◐ |
| `GET /indicadores/faltantes` | Supervisor | Sin respuesta / baja confianza | ◐ |
| `GET /auditoria?usuario=&accion=&desde=&hasta=&pagina=&tamano=` | Auditor | Logs paginados `{items,total,pagina,tamano}`. Ver "Auditoría" | ✅ |
| `GET /salud` | Público | DB, Ollama, circuito (sin datos sensibles). Ver "Salud" | ✅ |

## Sesión (T-08, HU-01, en revisión)
Implementado en `app/modules/seguridad/` (router, servicio, `deps.py` con `require_sesion` y `require_perfil`). Cookie y reglas de sesión en docs/07.

| Endpoint | Entrada | Salida |
|---|---|---|
| `POST /sesion` | JSON `{usuario, password}` (1–100 y 1–256 caracteres, sin campos extra). Exige `X-Requested-With: XMLHttpRequest` | 200 `SesionYo` + `Set-Cookie: aima_session` · auditoría `LOGIN_OK` |
| `GET /sesion/yo` | Cookie | 200 `SesionYo` |
| `DELETE /sesion` | Cookie (si la hay) + `X-Requested-With` | 204 siempre, aunque no haya sesión o ya esté revocada; borra la cookie · auditoría `LOGOUT` si había sesión |

`SesionYo`:
```json
{ "usuario": { "id": "uuid", "nombre": "…", "login": "…" },
  "perfil": { "codigo": "OPERADOR", "nombre": "…" },
  "menu": ["consultas", "nueva_consulta"],
  "pendientes": {} }
```
`pendientes` (contadores por entrada de menú) queda vacío hasta T-16. Menú por perfil (lo decide el backend):
| Perfil | `menu` |
|---|---|
| OPERADOR | `["consultas", "nueva_consulta"]` |
| SUPERVISOR | `["consultas", "aprobaciones", "tablero"]` |
| REFERENTE | `["aprobaciones", "documentos"]` |
| ADMIN | `[]` |
| AUDITOR | `["auditoria"]` |

| Código | HTTP | Cuándo |
|---|---|---|
| `NO_AUTENTICADO` | 401 | Endpoint protegido sin cookie, o con cookie inválida, vencida o revocada (se borra la cookie) |
| `CREDENCIALES_INVALIDAS` | 401 | El login institucional rechaza usuario/contraseña. Se responde antes de buscar el usuario en la base de AIMA (sin enumeración) |
| `NO_HABILITADO` | 403 | Usuario válido en el login institucional pero sin alta en AIMA (o con un perfil desconocido). No se crea el usuario |
| `USUARIO_INACTIVO` | 403 | Usuario dado de baja en AIMA (`activo = false`) |
| `SIN_PERMISO` | 403 | Sesión válida pero perfil fuera de los permitidos por `require_perfil` · auditoría `ACCESO_DENEGADO` |
| `CSRF_INVALIDO` | 403 | Escritura (`POST`, `PATCH`, `PUT`, `DELETE`), incluido el login, sin `X-Requested-With: XMLHttpRequest` |
| `LOGIN_NO_DISPONIBLE` | 503 | EX-04: el login institucional no responde (timeout `LOGIN_TIMEOUT_S`, default 3 s) al ingresar, o al revalidar una vez vencida la gracia (docs/07) |

## Consultas (T-16, HU-02, en revisión)
Implementado en `app/modules/consultas/` (router, servicio, schemas). **Mesa compartida** (docs/07): cualquier OPERADOR ve la bandeja completa y cualquier detalle; el SUPERVISOR solo lee; el resto de los perfiles recibe 403 `SIN_PERMISO`. Las escrituras exigen `X-Requested-With`. Los endpoints de atención (sugerencias, derivaciones, respuesta, cierre) siguen pendientes.

**`POST /consultas`** (solo OPERADOR) → 201 `ConsultaDetalle`. Sin campos extra.
| Campo | Regla |
|---|---|
| `fecha_problema` | Fecha; no puede ser posterior a hoy en hora de Argentina |
| `canal_id`, `area_id`, `modulo_id` | Enteros 1–32767, deben existir y estar activos en su catálogo |
| `solicitante` | 1–200 caracteres (se recortan espacios); NUL rechazado |
| `texto` | 1–10000 caracteres (se recortan espacios); NUL rechazado |
El 422 de validación nunca devuelve ni loguea el texto recibido. El servicio anonimiza la entrada y guarda `texto_anonimizado` y el resultado (`anonimizacion`: `completa`, `entidades`, `cantidades`, `motivos`; tipos y cantidades, nunca valores). La consulta nace en el estado inicial y queda auditada (`CONSULTA_REGISTRADA`, docs/07).

**`GET /consultas?estado=&canal=&desde=&hasta=&pagina=&tamano=`** → 200 `{items, total, pagina, tamano}`, más reciente primero (`numero` descendente). `tamano` 1–100 (default 50). Los ítems (`ConsultaResumen`) no traen `texto_original` ni `texto_anonimizado`. `desde` y `hasta` (AAAA-MM-DD, inclusive) filtran por **fecha de registro** en hora de Argentina; con `hasta=9999-12-31` no se aplica cota superior. `desde > hasta` → 422 `DATOS_INVALIDOS`.

**`GET /consultas/{id}`** → 200 `ConsultaDetalle` (incluye `texto_original`, `texto_anonimizado`, `anonimizacion`, `version`, derivaciones y respuesta). UUID inexistente → 404.

| Código | HTTP | Cuándo |
|---|---|---|
| `FECHA_PROBLEMA_FUTURA` | 422 | `fecha_problema` posterior a hoy (hora Argentina); también si lo frena el CHECK de la base |
| `CANAL_INVALIDO` | 422 | Canal inexistente o inactivo |
| `AREA_INVALIDA` | 422 | Área inexistente o inactiva |
| `MODULO_INVALIDO` | 422 | Módulo inexistente o inactivo |
| `TRANSICION_INVALIDA` | 409 | Cambio de estado no permitido por la máquina de estados |
| `CONFLICTO_CONCURRENTE` | 409 | Otro usuario modificó la consulta (bloqueo optimista por `version`) o conflicto al registrarla |

## Contrato central: `POST /api/v1/consultas/{id}/sugerencias`
Entrada: sin cuerpo (usa la consulta ya registrada: `modulo`, `fecha_problema`, `texto_anonimizado`). Opcional `{ "reintento": true }`.

Salida 200:
```json
{
  "sugerencia_id": "e47ba10a-42cc-4971-a123-1e01b2a3d999",
  "estado_consulta": "EN_ANALISIS",
  "texto_sugerido": "En agosto de 2025, para subsanar el error B-412 había que adjuntar el Formulario F-60 [F1]...",
  "sin_informacion": false,
  "confianza": 0.81,
  "requiere_confirmacion": false,
  "anonimizacion": { "ok": true, "entidades": ["DNI"] },
  "avisos": [],
  "fuentes": [
    { "ref": "F1", "tipo": "FRAGMENTO", "documento": "Manual Circuitos SIA", "seccion": "Autorizaciones",
      "version": 1, "vigencia": "2025-01-01/2025-12-31", "version_actual": 2, "version_id": "uuid" },
    { "ref": "C1", "tipo": "CONOCIMIENTO", "consulta_origen_numero": 4521 }
  ],
  "similares": [ { "numero": 4521, "resumen": "Rechazo B-412 ..." } ],
  "clasificacion_sugerida": { "tipo": "ERROR", "categoria": "AUTORIZACIONES" },
  "modelo": "qwen2.5:3b-instruct", "tokens": { "entrada": 1680, "salida": 240 },
  "tiempo_procesamiento_ms": 3150
}
```
Respuestas alternativas (siempre 200, la consulta no se pierde):
| Situación | `estado_consulta` | Campos |
|---|---|---|
| EX-03 timeout / circuito abierto | `PENDIENTE_SUGERENCIA` | `texto_sugerido: null`, `avisos: ["IA_NO_DISPONIBLE"]` |
| EX-01 sin fuentes | `EN_ANALISIS` | `sin_informacion: true`, `fuentes: []` |
| EX-08 anonimización dudosa | `REVISION_ANONIMIZACION` | `texto_sugerido` con fragmentos marcados `⟦…⟧`, `anonimizacion.ok: false` |
| EX-10 fuera de alcance | `EN_ANALISIS` | `avisos: ["FUERA_DE_ALCANCE"]` |
Errores: 403 (no es dueño), 404, 409 (estado no admite sugerencia), 429 (rate limit).

## Paginación
Los listados paginados reciben `pagina` (≥ 1, default 1) y `tamano` (1–100, default 50) y devuelven `{ "items": [...], "total": n, "pagina": p, "tamano": t }`. Un `tamano` fuera de rango → 422 (no se recorta en silencio ni da 500). Implementado en `GET /auditoria` (T-09) y `GET /documentos` (T-12).

## Salud: `GET /api/v1/salud`
Respuesta `{estado: "ok"|"degradado", db, ia, circuito}`, sin versiones, URLs, modelos ni mensajes de error. Cada chequeo tiene un tope de 2 s.
| Situación | HTTP | `estado` |
|---|---|---|
| DB e IA ok, circuito `cerrado` | 200 | `ok` |
| Ollama no responde o faltan los modelos configurados | 200 | `degradado` (la mesa sigue sin IA, EX-03) |
| Circuito del gateway `abierto` (aunque Ollama responda) | 200 | `degradado` |
| DB caída | 503 | `degradado`, `db: "error"` |
`circuito` vale `cerrado`, `abierto`, `semiabierto` o `desconocido` (si no se pudo leer); `semiabierto` y `desconocido` no degradan por sí solos.

## Auditoría: `GET /api/v1/auditoria` (T-09)
Filtros opcionales `usuario` (UUID), `accion` (código de docs/07), `desde`, `hasta`, más `pagina`/`tamano`. Devuelve `{items,total,pagina,tamano}`; cada ítem: `id, usuario_id, fecha_hora, ip, accion, entidad, entidad_id, valor_anterior, valor_nuevo`.
- `desde`/`hasta` aceptan fecha (`AAAA-MM-DD`) o fecha y hora. Con fecha sola, en hora de Argentina: `desde` arranca a las 00:00 de ese día y `hasta` incluye el día completo. Fecha y hora sin zona se interpreta en hora de Argentina.
- `desde` posterior a `hasta` → 422 `DATOS_INVALIDOS` (campo `hasta`).
- Perfil AUDITOR, con `require_perfil("AUDITOR")` a nivel de router (T-08): sin sesión → 401; otro perfil → 403 `SIN_PERMISO` + `ACCESO_DENEGADO`. Como la dependencia corre antes que la validación de la query, quien no tiene permiso nunca ve un 422.

## Documentación (T-12, HU-07)
Perfil REFERENTE en todos los endpoints, con `require_perfil("REFERENTE")` (T-08): sin sesión → 401; otro perfil → 403 `SIN_PERMISO` + `ACCESO_DENEGADO`.

| Endpoint | Entrada | Salida |
|---|---|---|
| `POST /documentos` | JSON `{seccion_id, tipo_documento_id, titulo}` | 201 `{id, seccion_id, tipo_documento_id, titulo, activo}` · auditoría `DOCUMENTO_CREADO` |
| `POST /documentos/{id}/versiones` | multipart: `archivo`, `vigencia_desde`, `vigencia_hasta?` | 201 `{id, documento_id, numero, vigencia_desde, vigencia_hasta, formato, hash_sha256, estado, version_cerrada_id}` · auditoría `VERSION_CARGADA` |
| `GET /documentos?pagina=&tamano=` | — | `{items,total,pagina,tamano}`; cada ítem con `cantidad_versiones` y `ultima_version` |
| `GET /documentos/{id}/versiones` | — | Lista de versiones (`estado`, vigencias, `motivo_revision` que escribe el worker) |
| `POST /versiones/{id}/baja` | — | La versión pasa a `ARCHIVADA` y sus fragmentos a `activo = false` · auditoría `VERSION_DADA_DE_BAJA` |

**Cierre automático:** si la versión nueva no trae `vigencia_hasta` y el documento tiene una versión abierta (`vigencia_hasta IS NULL`) que empieza antes, esa versión se cierra en `vigencia_desde - 1 día` en la misma transacción; su id vuelve en `version_cerrada_id` (si no se cerró ninguna, `null`). El cierre cambia la fecha, **no** el estado (docs/04).

**Archivos:** PDF, JPG/JPEG, PNG, CSV o TXT, hasta 20 MB. Se valida la extensión y la firma del contenido (docs/07). El original se guarda en `ARCHIVOS_DIR/{documento_id}/{version_id}.{ext}`; la versión nace `CARGADA` y se encola la ingesta (T-13).

| Código | HTTP | Cuándo |
|---|---|---|
| `ARCHIVO_DUPLICADO` | 409 | Ya existe una versión con el mismo SHA-256 (en cualquier documento) |
| `VIGENCIA_SOLAPADA` | 409 | La vigencia pedida se superpone con otra versión del documento |
| `CONFLICTO_CONCURRENTE` | 409 | Otra operación cambió los datos al mismo tiempo (violación `23505`/`23P01` o `UPDATE` sin filas) |
| `VERSION_YA_DADA_DE_BAJA` | 409 | Baja de una versión que ya está `ARCHIVADA` |
| `VERSION_EN_PROCESO` | 409 | Baja de una versión en `PROCESANDO` |
| `ARCHIVO_DEMASIADO_GRANDE` | 413 | Más de 20 MB |
| `FORMATO_NO_PERMITIDO` | 422 | Extensión fuera de la lista blanca |
| `CONTENIDO_NO_COINCIDE` | 422 | La firma o la codificación no corresponde a la extensión |
| `ERROR_ALMACENAMIENTO` | 500 | No se pudo escribir el archivo (no queda la versión en la base) |

Otros códigos presentes en el código de T-12 (en revisión): `ARCHIVO_VACIO` 422, `VIGENCIA_INVERTIDA` 422 (`vigencia_hasta < vigencia_desde`), `SECCION_INVALIDA` 422, `TIPO_DOCUMENTO_INVALIDO` 422, `DOCUMENTO_INACTIVO` 409. Documento o versión inexistente → 404.

**Limitación conocida (decisión de la desarrolladora, ADR-009):** una versión dada de baja (`ARCHIVADA`) sigue ocupando su período de vigencia, porque el `EXCLUDE` de docs/04 no distingue estados. Para volver a cubrir ese período hay que cargar la nueva versión con otras fechas. Además, como el hash es único global, tampoco se puede volver a subir el mismo archivo.

## Contratos internos
| Contrato | Firma (Python) |
|---|---|
| Login (`app/modules/seguridad/login_client.py`, T-08 en revisión) | `LoginInstitucionalClient.autenticar(usuario, password) -> IdentidadExterna(id_login, nombre, rol?) \| None`: `None` = credenciales inválidas (401/403 del login). El `rol` externo se ignora: el perfil lo define AIMA con su tabla `usuarios` · `esta_activo(id_login) -> bool` (404 del login → `False`). Timeout, error de conexión, 5xx o respuesta mal formada → `LoginNoDisponible(motivo)` (EX-04). Implementación `HttpLoginInstitucionalClient`; se inyecta con `get_login_client` |
| Anonimizador (`app/modules/anonimizacion/service.py`, T-15 en revisión) | `anonimizar(texto: str, modo: Literal["entrada","salida"], *, texto_original: str \| None = None) -> ResultadoAnonimizacion(texto, entidades: list[str], completo: bool, cantidades: dict[str, int], motivos: tuple[str, ...])`. `ResultadoAnon` es un alias. `entidades`: tipos detectados, sin repetir, en el orden de docs/07. `cantidades`: tipo → cantidad de reemplazos (nunca valores). `motivos`: códigos de por qué `completo=False` (vacío si es `True`; lista en docs/07). `texto_original` solo se usa en modo salida · `marcar_sospechosos(texto) -> str`: envuelve en `⟦…⟧` los tramos sospechosos que quedaron sin marcar, para la revisión manual de EX-08. Recibe `r.texto` del resultado, que ya viene normalizado (los tramos se calculan sobre ese texto) |
| Recuperador (`app/recuperador/`, T-17 en revisión) | **Entrada:** `ConsultaRecuperacion(texto, fecha_problema: date, modulo_id, embedding=None, k_fragmentos=3, k_conocimiento=0, umbral=0.45, permitir_no_vigente=True)`. `texto` llega ya anonimizado. Si `fecha_problema` es un `datetime` → `TypeError` (con zona horaria, la fecha en SQL dependería del TimeZone del servidor; el llamador la calcula en la zona de la obra social). Texto vacío o con un byte NUL, `k` negativo o `umbral` fuera de [-1, 1] → `ValueError` · **Uso:** `PgvectorRecuperador(session, embeddings=None, candidatos=20, k_rrf=60, iterative_scan=True).buscar(q) -> list[Hallazgo]` (async). Si `embedding` es `None`, lo pide al gateway; `IATimeout`, `IACircuitoAbierto` e `IARespuestaInvalida` se propagan tal cual (el asistente los traduce a EX-03), y un embedding mal formado del gateway también da `IARespuestaInvalida`. **Lista vacía = EX-01** · **Salida:** primero los fragmentos (hasta `k_fragmentos`, por relevancia) y después los casos de conocimiento (hasta `k_conocimiento`). `Hallazgo(tipo: "fragmento"\|"conocimiento", id, texto, score, metadatos, avisos)`; `score` = similitud coseno con la consulta (la que se compara con el umbral). `metadatos` de un fragmento: `documento_id`, `titulo`, `seccion`, `version_id`, `version`, `titulo_seccion`, `pagina`, `vigencia_desde`, `vigencia_hasta`, `vigente_a_la_fecha`, `version_actual`, `version_actual_id`, `es_version_actual`, `rrf`, `rango_vectorial`, `rango_lexico`. De un caso de conocimiento: `pregunta`, `vigencia_desde`, `vigencia_hasta`. **Nunca incluyen `ruta_archivo`.** `avisos`: `VERSION_NO_VIGENTE_A_LA_FECHA` (EX-06). Algoritmo en docs/06 |
| Gateway generar | `generar(mensajes: Sequence[Mensaje], temperatura=0.1, max_tokens=400, *, seed: int \| None = None) -> Generacion(texto, modelo, tokens_in, tokens_out, ms)` |
| Gateway embeddings | `embeddings(textos: list[str]) -> list[list[float]]` (dim 1024) |
| Gateway estado | `ping(verificar_modelos=True) -> bool` (sin circuit breaker, tope 2 s) · `estado_circuito() -> "cerrado"\|"abierto"\|"semiabierto"` · `cerrar_gateway()` en el lifespan |
| Gateway clasificar | `clasificar(texto, catalogo: CatalogoClasificacion(tipos: tuple[str, ...], categorias: tuple[str, ...])) -> Clasificacion(tipo_codigo, categoria_codigo)`; valores fuera de catálogo → `None`. Usa `temperature=0` y `seed=0` |
| Cola (`app/workers/cola.py`) | `encolar(session, tipo, ref_id, *, creado_por=None) -> int`: no hace commit (lo confirma el llamador, en la misma transacción que la acción); si ya hay un trabajo `PENDIENTE` para la misma referencia, devuelve ese id · `tomar_siguiente(session, tipos=None) -> Trabajo \| None` (`FOR UPDATE SKIP LOCKED`, lo deja `EN_PROCESO`) · `marcar_ok(...)` · `marcar_error(..., reintentable)`: reintenta si es reintentable y quedan intentos · `devolver(...)`: vuelve a `PENDIENTE` **sin consumir intento** (circuito de IA abierto) · `recuperar_colgados(...)`: reencola los `EN_PROCESO` vencidos. `marcar_*` y `devolver` solo actúan sobre el trabajo que tomó este worker (`EN_PROCESO` y con los mismos `intentos`); si otro worker lo recuperó, no hacen nada. Valores en ADR-011 |

## API del login institucional (mock)
`POST /auth/login {usuario, password}` → `200 {id_login, nombre, rol}` | `401` | `503`. `GET /auth/usuarios/{id_login}/estado` → `{activo}`.
El contrato real está "a definir con la institución"; el adaptador aísla el cambio.
