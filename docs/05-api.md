# 05 · API

REST sobre HTTPS, JSON, prefijo `/api/v1`. Sesión en cookie `aima_session` (HttpOnly, Secure, SameSite=Strict, firmada). Todos los IDs en URL son UUID. Errores con formato único:

```json
{ "error": { "codigo": "FECHA_PROBLEMA_FUTURA", "mensaje": "La fecha del problema no puede ser posterior a hoy.", "campo": "fecha_problema" } }
```

**Rate limit (T-25, docs/07 "Rate limit", ADR-017).** Exceder un límite responde **429 `DEMASIADAS_SOLICITUDES`** con cabecera `Retry-After` (segundos) y un mensaje en español con la espera, p. ej. `{"error": {"codigo": "DEMASIADAS_SOLICITUDES", "mensaje": "Pediste demasiadas sugerencias en poco tiempo. Esperá 42 segundos e intentá de nuevo.", "campo": null}}`. Límites por defecto: `POST /consultas/{id}/sugerencias` 10/min por usuario; `POST /sesion` 5 intentos **fallidos**/min por usuario tipeado y 30 intentos/min por IP; cualquier otra escritura autenticada 60/min por usuario. Las lecturas no tienen límite. Un pedido rechazado (403, 429 o CSRF) no consume cupo.

**Cabeceras.** Toda respuesta de la API es JSON con `X-Content-Type-Options: nosniff`, CSP `default-src 'none'`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` y `Cache-Control: no-store` (docs/07 "Cabeceras HTTP"). Swagger (`/api/docs`) solo existe con `API_DOCS_HABILITADA=true`.

## Endpoints
| Método y ruta | Perfil | Descripción | MVP |
|---|---|---|---|
| `POST /sesion` | Público | `{usuario, password}` → delega en API login → 200 `SesionYo` + cookie. Ver "Sesión" | ✅ |
| `GET /sesion/yo` | Todos | Usuario, perfil, menú permitido (`SesionYo`) | ✅ |
| `DELETE /sesion` | Todos | Logout, idempotente (204) | ✅ |
| `GET /catalogos/{tipo}` | Todos | Catálogos activos. `tipo` ∈ `canal`, `area`, `marca`, `area_nivel2`, `modulo`. Ver "Catálogos" | ✅ |
| `POST /consultas` | Operador | Registrar consulta. Ver "Consultas" | ✅ |
| `GET /consultas?estado=&canal=&desde=&hasta=&pagina=&tamano=` | Operador, Supervisor (todas, mesa compartida) | Bandeja paginada. Ver "Consultas" | ✅ |
| `GET /consultas/{id}` | Operador, Supervisor | Detalle con sugerencias, derivaciones y respuesta | ✅ |
| `PATCH /consultas/{id}` | Operador | Editar la consulta mientras no esté resuelta: `{asunto?, texto?, fecha_problema?, modulo_id?, canal_id?, area_id?, solicitante?, version_esperada?}`. Ver "Consultas" (ajuste 2026-12-05) | ✅ |
| `POST /consultas/{id}/sugerencias` | Operador | Generar sugerencia (RAG). Rate limit 10/min | ✅ |
| `PATCH /consultas/{id}/sugerencias/{sid}` | Operador | `{accion: ACEPTAR\|DESCARTAR, motivo?, version_esperada?}`. Ver "Resolución" | ✅ |
| `PATCH /consultas/{id}/sugerencias/{sid}/anonimizacion` | Operador | Revisión manual EX-08: `{texto_revisado, version_esperada?}` | ✅ |
| `PATCH /consultas/{id}/anonimizacion` | Operador | Revisión manual de la entrada incompleta: `{texto_revisado, version_esperada?}` → `EN_ANALISIS` | ✅ |
| `POST /consultas/{id}/derivaciones` | Operador | `{area_destino_id, motivo, version_esperada?}` → `DERIVADA` | ✅ |
| `PATCH /consultas/{id}/derivaciones/{did}` | Operador | `{respuesta_nivel_2, observacion?, version_esperada?}` → `EN_ANALISIS` | ✅ |
| `POST /consultas/{id}/respuesta` | Operador | `{texto, origen, sugerencia_id?, marca_codigo?, motivo?, confirmo_baja_confianza?, version_esperada?}` → `RESPONDIDA` | ✅ |
| `POST /consultas/{id}/reapertura` | Operador | "No se resolvió": `{motivo, version_esperada?}` → `EN_ANALISIS` | ✅ |
| `POST /consultas/{id}/cierre` | Operador | Cuerpo opcional `{version_esperada?}` → `CERRADA` | ✅ |
| `PATCH /consultas/{id}/clasificacion` | Supervisor | `{tipo_id, categoria_id}` | ◐ |
| `POST /documentos` | Referente | JSON `{seccion_id, tipo_documento_id, titulo}` → 201. Ver "Documentación" | ✅ |
| `POST /documentos/{id}/versiones` | Referente | multipart: `archivo` + `vigencia_desde`, `vigencia_hasta?` → 201 con `version_cerrada_id` | ✅ |
| `GET /documentos?pagina=&tamano=` / `GET /documentos/{id}/versiones` | Referente | Lista paginada con última versión y estado de procesamiento / versiones del documento | ✅ |
| `POST /versiones/{id}/baja` | Referente | Pasa la versión a `ARCHIVADA` y desactiva sus fragmentos | ✅ |
| `POST /versiones/{id}/reintento` | Referente | Vuelve a encolar la indexación de una versión `PARA_REVISION` → `CARGADA`. Otro estado → 409 `VERSION_NO_REINTENTABLE` | ✅ |
| `GET /versiones/{id}/original` | Operador, Supervisor, Referente | Abre el archivo original (autorizado por sesión y perfil; post-MVP: Signed URL 5 min) | ✅ |
| `GET /bandejas/aprobacion?estado=&pagina=&tamano=` | Supervisor, Referente | Casos de conocimiento (default `PENDIENTE_APROBACION`); los propios vienen marcados con `es_propia`. Ver "Conocimiento" | ✅ |
| `GET /conocimiento/{id}` | Supervisor, Referente | Detalle de un caso (T-23) | ✅ |
| `POST /conocimiento/{id}/aprobar` | Supervisor, Referente | Autor ≠ aprobador (403 `SEGREGACION_FUNCIONES`); encola indexación | ✅ |
| `POST /conocimiento/{id}/rechazar` | Supervisor, Referente | `{motivo}` obligatorio | ✅ |
| `GET /bandejas/control` · `POST /controles/{id}` | Supervisor | Control posterior EX-07 | ◐ |
| `GET /indicadores?desde=&hasta=` | Supervisor | Tablero. Ver "Indicadores" | ✅ |
| `GET /indicadores/faltantes?desde=&hasta=` | Supervisor | Sin documentación o con confianza baja. Ver "Indicadores" | ✅ |
| `GET /auditoria?usuario=&accion=&desde=&hasta=&pagina=&tamano=` | Auditor | Logs paginados `{items,total,pagina,tamano}`; cada ítem trae `usuario_nombre` (`null` = acción del sistema). Ver "Auditoría" | ✅ |
| `GET /auditoria/usuarios` | Auditor | `[{id, nombre}]` de quienes figuran en la auditoría, para el filtro | ✅ |
| `GET /salud` | Público | DB, Ollama, circuito (sin datos sensibles). Ver "Salud" | ✅ |

**Supervisor en consultas (2026-12-14):** en todas las operaciones de consulta marcadas "Operador", el SUPERVISOR también está habilitado, pero solo sobre las que registró él (`operador_id`). En las demás: 403 `SIN_PERMISO` + auditoría `ACCESO_DENEGADO`.

## Indicadores (T-27)
Perfil SUPERVISOR. `desde` y `hasta` (`AAAA-MM-DD`, opcionales) son días completos de Argentina, ambos inclusive; `desde > hasta` → 422 `DATOS_INVALIDOS` (campo `hasta`).
- `GET /indicadores`: consultas **registradas** en el período. `{total, por_estado{…}, respondidas, por_origen{ACEPTADA,CORREGIDA,MANUAL,NIVEL_2}, minutos_medios_respuesta, aceptadas{cantidad,porcentaje}, derivadas{cantidad,porcentaje}, reabiertas{cantidad,porcentaje}}`. `reabiertas`: consultas con al menos una respuesta que no resolvió, sobre el total; el resto de los datos usa solo la respuesta vigente. Tiempo medio = de la fecha de registro a la de la respuesta. `aceptadas` (sugerencia usada sin cambios) es sobre las respondidas; `derivadas`, sobre el total, aunque la consulta ya haya vuelto. Sin datos, el porcentaje y los minutos son `null`.
- `GET /indicadores/faltantes`: `{total, items[{consulta_id, numero, asunto, estado, motivo, fecha}]}`, hasta 50, de la más reciente a la más antigua. Cuenta la **última** sugerencia de cada consulta pedida en el período, si fue `SIN_DOCUMENTACION` (EX-01) o `BAJA_CONFIANZA` (EX-07). No incluye el texto de la consulta ni de la respuesta.

## Catálogos (T-19)
`GET /catalogos/{tipo}` · cualquier perfil autenticado (sin sesión → 401) · sin auditoría (lectura). Implementado en `app/modules/administracion/` (`modulo` lo resuelve `documentacion.service.listar_modulos_activos`).

| `tipo` | Origen |
|---|---|
| `canal`, `area`, `marca`, `area_nivel2` | `catalogos` con `tipo` = `CANAL`, `AREA`, `MARCA_RESOLUCION`, `AREA_NIVEL2` |
| `tipo_documento` | `catalogos` con `tipo` = `TIPO_DOCUMENTO` (T-14: `tipo_documento_id` de `POST /documentos`) |
| `modulo` | `modulos` |
| `seccion` | `secciones` (T-14: `seccion_id` de `POST /documentos`), vía `documentacion.service.listar_secciones_activas` |

Respuesta 200: solo activos, ordenados por `nombre`: `[{ "id": 1, "codigo": "TELEFONO", "nombre": "Teléfono" }]`. Son los `canal_id`, `area_id` y `modulo_id` de `POST /consultas` (y `area_destino_id` de derivaciones = `area_nivel2`, docs/04; corregido en T-21). `seccion` agrega el campo opcional `modulo_id` (para agrupar por módulo): `[{ "id": 3, "codigo": "3", "nombre": "Altas", "modulo_id": 1 }]`; en los demás tipos el campo no aparece. `secciones` no tiene columna `codigo` (docs/04): `codigo` es el `id` como texto. Tipo desconocido (el segmento es sensible a mayúsculas) → 404 `NO_ENCONTRADO` con mensaje en español que lista los tipos válidos.

## Sesión (T-08, HU-01)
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
| SUPERVISOR | `["consultas", "nueva_consulta", "aprobaciones", "tablero"]` |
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
| `DEMASIADAS_SOLICITUDES` | 429 | 5 intentos con `CREDENCIALES_INVALIDAS` en el último minuto con el mismo usuario (sin distinguir mayúsculas; un ingreso correcto pone la cuenta en cero; `NO_HABILITADO`, `USUARIO_INACTIVO` y EX-04 no cuentan), o 30 intentos de cualquier resultado desde la misma IP. Con `Retry-After`. Se responde antes de llamar al login institucional, no consume cupo y no se audita |
| `LOGIN_NO_DISPONIBLE` | 503 | EX-04: el login institucional no responde (timeout `LOGIN_TIMEOUT_S`, default 3 s) al ingresar, o al revalidar una vez vencida la gracia (docs/07) |

## Consultas (T-16, HU-02)
Implementado en `app/modules/consultas/` (router, servicio, schemas). **Mesa compartida** (docs/07): cualquier OPERADOR ve la bandeja completa y cualquier detalle; el SUPERVISOR solo lee; el resto de los perfiles recibe 403 `SIN_PERMISO`. Las escrituras exigen `X-Requested-With`. Las sugerencias están implementadas (T-18, ver "Contrato central"); la resolución, la derivación y el cierre, en T-21 (ver "Resolución, derivación y cierre").

**`POST /consultas`** (solo OPERADOR) → 201 `ConsultaDetalle`. Sin campos extra.
| Campo | Regla |
|---|---|
| `fecha_problema` | Fecha; no puede ser posterior a hoy en hora de Argentina |
| `canal_id`, `area_id`, `modulo_id` | Enteros 1–32767, deben existir y estar activos en su catálogo |
| `solicitante` | 1–200 caracteres (se recortan espacios); NUL rechazado |
| `asunto` | Obligatorio. 3–120 caracteres (se recortan espacios); NUL rechazado. Título corto para identificar la consulta en la bandeja |
| `texto` | 1–10000 caracteres (se recortan espacios); NUL rechazado |
El 422 de validación nunca devuelve ni loguea el texto recibido; con un campo desconocido (`extra_forbidden`, en cualquier endpoint) tampoco devuelve el **nombre** enviado: `campo: null` y mensaje "La solicitud tiene campos que no se admiten." (ajuste 2026-12-05; la clave la elige el cliente y podría ser un dato personal). El servicio anonimiza la entrada y guarda `texto_anonimizado` y el resultado (`anonimizacion`: `completa`, `entidades`, `cantidades`, `motivos`; tipos y cantidades, nunca valores; más `revisada_manualmente: bool` —ajuste 2026-12-05—, `true` si la entrada incompleta se revisó a mano con `PATCH /consultas/{id}/anonimizacion`: la consulta sigue sin IA y el front oculta "Pedir sugerencia de nuevo"; vuelve a `false` si se edita el texto). El `asunto` se anonimiza con el mismo servicio (modo entrada) y **solo se guarda la versión anonimizada** (minimización, Ley 25.326): regla estricta: si se detecta **cualquier** dato personal (anonimización incompleta o algo reemplazado: `<DNI>`, `<NOMBRE>`…) → 422 `ASUNTO_CON_DATOS_PERSONALES` (`campo: "asunto"`) y la consulta no se registra, así el asunto se guarda siempre sin marcadores. Limitación: la red es de regex (ADR-014) y un nombre sin contexto ("Juan Pérez no puede entrar") puede no detectarse; por eso la ayuda del formulario le pide al operador que no incluya datos del afiliado. El asunto no va a logs, auditoría ni al prompt de la IA. Las consultas anteriores a la migración 0006 devuelven `asunto: null`. La consulta nace en el estado inicial y queda auditada (`CONSULTA_REGISTRADA`, docs/07).

**`PATCH /consultas/{id}`** (solo OPERADOR, mesa compartida; ajuste pedido por la desarrolladora el 2026-12-05) → 200 `ConsultaDetalle`. Sin campos extra; todos opcionales (los que no vienen no se tocan; `null` explícito → 422 `DATOS_INVALIDOS`). Mismas reglas de formato que el alta (`area_id` es el área de origen).
- **Estados editables:** `ABIERTA`, `PENDIENTE_SUGERENCIA`, `EN_ANALISIS`. Cualquier otro (`REVISION_ANONIMIZACION`, `DERIVADA`, `RESPONDIDA`, `CERRADA`) → 409 `TRANSICION_INVALIDA`.
- **Validaciones del alta** solo sobre los campos que cambian: `FECHA_PROBLEMA_FUTURA`, `CANAL_INVALIDO`, `AREA_INVALIDA`, `MODULO_INVALIDO` (422) y `ASUNTO_CON_DATOS_PERSONALES` (422, el asunto se guarda solo anonimizado).
- **Texto nuevo:** se guarda en `texto_original` (donde ya vive hoy) y se re-anonimiza en modo entrada (`texto_anonimizado` y `anonimizacion` nuevos; se pierde `revisada_manualmente`). Si queda incompleto → la consulta pasa a `REVISION_ANONIMIZACION` (`motivo_codigo=ANONIMIZACION_INCOMPLETA`) y se destraba con `PATCH /consultas/{id}/anonimizacion`.
- **Invalidación:** si cambian `texto`, `fecha_problema` o `modulo_id`, las sugerencias `GENERADA`/`ACEPTADA` pasan a `DESCARTADA` (`motivo_descarte = "Consulta modificada"`). La consulta conserva su estado: en `EN_ANALISIS` se puede volver a pedir la sugerencia (ver "Contrato central"). Cambiar `asunto`, `canal_id`, `area_id` o `solicitante` no toca las sugerencias.
- **Concurrencia:** `version_esperada` distinta, o el `UPDATE ... WHERE estado AND version` sin filas → 409 `CONFLICTO_CONCURRENTE`; cada edición con cambios sube `version`. Sin cambios reales → 200 sin auditoría ni cambio de `version`.
- **Estado:** editar no cambia el estado (aprobado por la desarrolladora el 2026-12-05), salvo el paso a `REVISION_ANONIMIZACION` por texto incompleto.
- **Auditoría** (misma transacción): `CONSULTA_MODIFICADA` (aprobada el 2026-12-05) con `campo` = nombres de los campos cambiados (nunca valores), `estado` final, `cantidad` de sugerencias descartadas y `motivo_codigo`; más `SUGERENCIA_DESCARTADA` (`motivo_codigo=CONSULTA_MODIFICADA`) por cada sugerencia y `CONSULTA_ESTADO_CAMBIADO` si hubo transición. 403 `SIN_PERMISO` para otros perfiles (con `ACCESO_DENEGADO`), 404 si no existe.

**`GET /consultas?estado=&canal=&desde=&hasta=&pagina=&tamano=`** → 200 `{items, total, pagina, tamano}`, más reciente primero (`numero` descendente). `tamano` 1–100 (default 50). Los ítems (`ConsultaResumen`) traen `asunto` y no traen `texto_original` ni `texto_anonimizado`. `desde` y `hasta` (AAAA-MM-DD, inclusive) filtran por **fecha de registro** en hora de Argentina; con `hasta=9999-12-31` no se aplica cota superior. `desde > hasta` → 422 `DATOS_INVALIDOS`.

**`GET /consultas/{id}`** → 200 `ConsultaDetalle` (incluye `asunto`, `texto_original`, `texto_anonimizado`, `anonimizacion`, `version`, derivaciones, respuesta y `sugerencias`, ver "Contrato central"). UUID inexistente → 404; no hay 404 por "recurso ajeno" (mesa compartida).

| Código | HTTP | Cuándo |
|---|---|---|
| `FECHA_PROBLEMA_FUTURA` | 422 | `fecha_problema` posterior a hoy (hora Argentina); también si lo frena el CHECK de la base |
| `ASUNTO_CON_DATOS_PERSONALES` | 422 | Se detectó algún dato personal en el asunto; no se registra la consulta |
| `CANAL_INVALIDO` | 422 | Canal inexistente o inactivo |
| `AREA_INVALIDA` | 422 | Área inexistente o inactiva |
| `MODULO_INVALIDO` | 422 | Módulo inexistente o inactivo |
| `TRANSICION_INVALIDA` | 409 | Cambio de estado no permitido por la máquina de estados; en `PATCH /consultas/{id}`, consulta en un estado no editable |
| `CONFLICTO_CONCURRENTE` | 409 | Otro usuario modificó la consulta (bloqueo optimista por `version`) o conflicto al registrarla |

## Contrato central: `POST /api/v1/consultas/{id}/sugerencias`
Implementado en `app/modules/asistente/` (T-18). Solo OPERADOR, mesa compartida (cualquier operador puede pedirla para cualquier consulta; otro perfil → 403 `SIN_PERMISO`). Exige `X-Requested-With`. Rate limit 10/min por usuario (T-25): el 11.º pedido del minuto → 429 sin llamar a la IA.

**Estados admitidos:** `ABIERTA`, `PENDIENTE_SUGERENCIA` (reintento) y, desde el 2026-12-05 (decisión de la desarrolladora), `EN_ANALISIS` **solo si la anterior no sirvió**: no hay ninguna sugerencia (p. ej. tras EX-10, que no guarda fila), la última fue EX-01 (`sin_informacion`) o está `DESCARTADA`; dicho de otro modo, ninguna está `ACEPTADA` ni `GENERADA` con texto, revisada y sin EX-01. Con una utilizable → 409 `ESTADO_NO_ADMITE_SUGERENCIA` (mismo código, con mensaje "descartala si querés pedir otra"). Una consulta cuya entrada se revisó a mano (`revisada_manualmente`) sigue sin IA → mismo 409. Al guardar la nueva, las anteriores `GENERADA` pasan a `DESCARTADA` en la misma transacción (`motivo_descarte = "Reemplazada por una nueva sugerencia"`, auditoría `SUGERENCIA_DESCARTADA` con `motivo_codigo=SUGERENCIA_REEMPLAZADA`) y la `version` de la consulta sube aunque no cambie de estado (dos re-pedidos simultáneos → uno recibe 409 `CONFLICTO_CONCURRENTE`). En el re-pedido: OK y EX-01 dejan `EN_ANALISIS`; EX-08 pasa a `REVISION_ANONIMIZACION`; EX-03 y EX-10 no guardan fila, no descartan nada y la consulta sigue `EN_ANALISIS`.

Entrada: cuerpo opcional `{ "reintento": true }` (sin campos extra; `reintento` default `false`). Usa la consulta ya registrada: `modulo`, `fecha_problema`, `texto_anonimizado`. El estado de la consulta manda: `reintento` solo se registra en el log, no cambia el flujo.

Salida 200 (la forma es siempre la misma; los campos que no aplican van en `null` o vacíos):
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
      "version": 1, "vigencia": "2025-01-01/2025-12-31", "version_actual": 2, "version_id": "uuid",
      "vigente_a_la_fecha": true },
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
| EX-03 timeout / circuito abierto / respuesta inválida de la IA | `PENDIENTE_SUGERENCIA` (si ya estaba, no cambia ni de estado ni de `version`) | `sugerencia_id: null`, `texto_sugerido: null`, `avisos: ["IA_NO_DISPONIBLE"]`. No se guarda sugerencia |
| EX-01 sin fuentes (recuperación bajo el umbral, `SIN_INFORMACION` del modelo o ninguna cita válida) | `EN_ANALISIS` | `sin_informacion: true`, `fuentes: []`, `texto_sugerido: "No encontré documentación que sustente una respuesta."` Se guarda la sugerencia (hay `sugerencia_id`) |
| EX-08 anonimización dudosa en la salida | Desde `ABIERTA`: `REVISION_ANONIMIZACION` | `texto_sugerido` con fragmentos marcados `⟦…⟧`, `anonimizacion.ok: false`. Se guarda marcado para revisión |
| EX-08 desde `PENDIENTE_SUGERENCIA` | Queda `PENDIENTE_SUGERENCIA` (decisión de la desarrolladora: no hay transición nueva, docs/04) | `sugerencia_id` con la fila guardada pero **sin texto**; `texto_sugerido: null`, `fuentes: []`, `anonimizacion.ok: false`. El texto no se persiste, así que `GET /consultas/{id}` tampoco lo muestra |
| EX-10 fuera de alcance (módulo fuera del piloto) | `EN_ANALISIS` | `sugerencia_id: null`, `sin_informacion: true`, `avisos: ["FUERA_DE_ALCANCE"]`, `texto_sugerido: "La consulta corresponde a un módulo que está fuera del alcance del piloto."` No se llama a la IA |
| Entrada con anonimización incompleta (docs/07) | `REVISION_ANONIMIZACION` | `sugerencia_id: null`, `texto_sugerido: null`, `anonimizacion.ok: false`. El texto no va a la IA |

Notas del contrato:
- `sugerencia_id` es `null` en EX-03, EX-10 y entrada incompleta (no hay fila de sugerencia).
- `fuentes` solo trae las fuentes **citadas** por el modelo y validadas contra las enviadas. `vigente_a_la_fecha` es `false` si la fuente viene del criterio EX-06 (aviso `VERSION_NO_VIGENTE_A_LA_FECHA`). Las fuentes `CONOCIMIENTO` (T-23) llevan `ref`, `tipo` y `consulta_origen_numero` (número visual de la consulta que originó el caso).
- `similares` (T-23, HU-10): un ítem `{numero, resumen}` por cada caso de conocimiento **citado** (número de la consulta de origen y la pregunta anonimizada recortada a 120 caracteres); `[]` si no se citó ninguno. `clasificacion_sugerida: null` hasta una tarea posterior (el ejemplo de arriba muestra la forma final). `modelo` y `tokens` son `null` si no hubo llamada al modelo.
- Avisos posibles: `IA_NO_DISPONIBLE`, `FUERA_DE_ALCANCE`, `BAJA_CONFIANZA` (con `requiere_confirmacion: true`, EX-07), `CONFLICTO_FUENTES` (EX-05), `VERSION_NO_VIGENTE_A_LA_FECHA` (EX-06).
- Todo ocurre en una sola transacción con la auditoría (`SUGERENCIA_GENERADA` / `SUGERENCIA_NO_GENERADA`, docs/07).

| Código | HTTP | Cuándo |
|---|---|---|
| `SIN_PERMISO` | 403 | Perfil distinto de OPERADOR (auditado como `ACCESO_DENEGADO`) |
| `CSRF_INVALIDO` | 403 | Falta `X-Requested-With` |
| (404) | 404 | UUID de consulta inexistente |
| `ESTADO_NO_ADMITE_SUGERENCIA` | 409 | La consulta no está en `ABIERTA` ni en `PENDIENTE_SUGERENCIA`, o está en `EN_ANALISIS` con una sugerencia utilizable (`ACEPTADA` o `GENERADA` con texto) o con la entrada revisada a mano (campo `estado`) |
| `CONFLICTO_CONCURRENTE` | 409 | Otro usuario modificó la consulta mientras se generaba (bloqueo optimista por `version`) |
| `DEMASIADAS_SOLICITUDES` | 429 | Más de 10 pedidos por minuto del mismo usuario (`RATE_LIMIT_SUGERENCIAS`). Con `Retry-After`. Se controla después del perfil: otro perfil recibe 403, no 429 |

**`sugerencias` en `GET /consultas/{id}`** (T-18): lista de `SugerenciaDetalle`, la más reciente primero (vacía si no hay): `id`, `creado_en`, `texto` (`null` si no se persistió), `sin_informacion`, `confianza`, `requiere_confirmacion`, `anonimizacion_ok`, `avisos`, `estado` (`EstadoSugerencia`), `version_modelo` y `fuentes`. Cada `FuenteCitadaDetalle`: `ref` (`F1..` fragmentos / `C1..` casos; igual que en el prompt y en el POST, guardado en `fuentes_citadas.ref`; `null` en sugerencias anteriores a la migración 0005), `tipo`, `fragmento_id`, `conocimiento_id`, `relevancia`, `citada_por_modelo` y, para fragmentos, `documento`, `seccion`, `version`, `version_id`, `vigencia_desde`, `vigencia_hasta`, `version_actual` (número de la versión más nueva indexada del documento, RF-11; el front avisa si difiere de `version`) y `vigente_a_la_fecha` (determinístico: la vigencia de la versión contiene la `fecha_problema` de la consulta). Para casos de conocimiento esos campos van `null` y se agrega `consulta_origen_numero` (T-23). Aquí aparecen todas las fuentes enviadas al modelo, con `citada_por_modelo` indicando cuáles citó.

## Resolución, derivación y cierre (T-21; CP-06, HU-05, HU-15, HU-17..19, EX-07, EX-08)
Implementado en `app/modules/consultas/` (router y servicio). Usa `asistente.service` para la tabla `sugerencias`, `conocimiento.service.proponer` para el caso de conocimiento y `administracion.service` para los catálogos.

**Reglas comunes.** Solo OPERADOR (mesa compartida; SUPERVISOR, REFERENTE, ADMIN y AUDITOR → 403 `SIN_PERMISO` + `ACCESO_DENEGADO`), `X-Requested-With` obligatorio, cuerpo sin campos extra (un 422 nunca devuelve el texto recibido). **`version_esperada`** (entero ≥ 1, opcional, en el cuerpo): la `version` del detalle que tiene la pantalla; si no coincide → 409 `CONFLICTO_CONCURRENTE` y no cambia nada. Se recomienda que el front la mande siempre; sin ella, la transición igual se protege con `UPDATE ... WHERE estado AND version` leídos en el mismo pedido. Todas responden **`ConsultaDetalle`** actualizado (201 en los `POST` que crean fila: derivación y respuesta; 200 en el resto). UUID de consulta, sugerencia o derivación inexistente o que no es de esa consulta → 404. Textos libres (`motivo`, `observacion`, `respuesta_nivel_2`, `texto`): 1–2000 caracteres los motivos y la observación, 1–10000 los textos; se recortan espacios; NUL rechazado.

| Endpoint | Estado de la consulta | Efecto |
|---|---|---|
| `PATCH .../sugerencias/{sid}` `ACEPTAR` | `EN_ANALISIS` | Sugerencia `GENERADA` → `ACEPTADA`. Debe tener texto, no ser EX-01 y estar revisada (EX-08). `motivo` no se admite (422 `DATOS_INVALIDOS`). La consulta no cambia de estado |
| `PATCH .../sugerencias/{sid}` `DESCARTAR` | `EN_ANALISIS`, `PENDIENTE_SUGERENCIA` (sugerencia sin texto, ADR-016) o `REVISION_ANONIMIZACION` | Sugerencia `GENERADA`/`ACEPTADA` → `DESCARTADA`; `motivo` opcional (se guarda en `motivo_descarte`). En `REVISION_ANONIMIZACION` solo se puede descartar la sugerencia EX-08 sin revisar (otra → 409 `SUGERENCIA_NO_DISPONIBLE`): cuenta como "operador revisa" (decisión de la desarrolladora, 2026-12-04), la consulta pasa a `EN_ANALISIS` y el texto marcado se borra (`texto = null`), sin liberarse |
| `PATCH .../sugerencias/{sid}/anonimizacion` | `REVISION_ANONIMIZACION` (por EX-08) | Ver "Revisión EX-08" |
| `PATCH .../anonimizacion` | `REVISION_ANONIMIZACION` por entrada incompleta (`anonimizacion.completa = false`) | Ver "Revisión de la entrada" |
| `POST .../derivaciones` | `EN_ANALISIS`, `PENDIENTE_SUGERENCIA` | → `DERIVADA`. `area_destino_id` = ítem activo de `area_nivel2` |
| `PATCH .../derivaciones/{did}` | `DERIVADA` | Registra `respuesta_nivel_2`, `observacion` y `fecha_retorno` → `EN_ANALISIS` |
| `POST .../respuesta` | `EN_ANALISIS`; desde `PENDIENTE_SUGERENCIA` solo `origen = MANUAL` | → `RESPONDIDA`. Ver "Respuesta final" |
| `POST .../cierre` | `RESPONDIDA` | → `CERRADA` y `fecha_cierre` |
| `POST .../reapertura` | `RESPONDIDA` | → `EN_ANALISIS`. Ver "No se resolvió" |

**No se resolvió (2026-12-14, ADR-022).** `motivo` obligatorio (1 a 2.000). En una sola transacción: la respuesta vigente queda descartada (fecha, usuario y motivo), las sugerencias de la consulta pasan a `DESCARTADA` (se puede pedir otra) y el caso de conocimiento propuesto, pendiente o aprobado, pasa a `DADA_DE_BAJA`. `ConsultaDetalle.respuesta` es siempre la vigente (`null` tras reabrir) y `respuestas_descartadas[]` trae las anteriores, con `motivo_descarte`, `descartada_por` y `descartada_en`. Desde otro estado → 409 `TRANSICION_INVALIDA`. Una consulta `CERRADA` no se reabre. Auditoría: `CONSULTA_REABIERTA` y, si había caso, `CONOCIMIENTO_DADO_DE_BAJA`, sin el motivo escrito.

**Bandeja.** `ConsultaResumen.con_retorno_nivel2` indica que ya volvió una derivación, para ofrecer "Responder con Nivel 2" desde la lista.

**Revisión EX-08.** `texto_revisado` no puede conservar marcas `⟦` `⟧` (422 `MARCAS_SIN_RESOLVER`). Se re-anonimiza (modo salida, contra el texto original de la consulta): si sigue sin ser seguro → 422 `ANONIMIZACION_INSEGURA` y no se guarda ni se libera nada. Si es seguro, se guarda el texto **re-anonimizado** en lugar del marcado (el marcado no se conserva en ningún lado), `anonimizacion_ok = true` y la consulta pasa a `EN_ANALISIS`. La sugerencia debe estar `GENERADA`, sin revisar y con texto (si no, 409 `SUGERENCIA_NO_DISPONIBLE` o `SUGERENCIA_SIN_TEXTO`).

**Revisión de la entrada (decisión de la desarrolladora, 2026-12-04).** Destraba la consulta que quedó en `REVISION_ANONIMIZACION` porque la anonimización de entrada fue incompleta (sin sugerencia, docs/07). El operador corrige el texto anonimizado; mismas reglas que la revisión EX-08 (`MARCAS_SIN_RESOLVER`, re-anonimización en modo salida contra `texto_original`, 422 `ANONIMIZACION_INSEGURA` sin cambios). Si queda seguro: `texto_anonimizado` = texto re-anonimizado (el anterior no se conserva), `anonimizacion.completa = true`, `motivos = []` y la consulta pasa a `EN_ANALISIS` (transición existente). Desde ahí se resuelve a mano (`MANUAL`) o se deriva; no se pide sugerencia (`POST .../sugerencias` → 409 aunque esté en `EN_ANALISIS`; si se edita el texto con `PATCH /consultas/{id}`, la marca de revisión manual se pierde y vuelve a valer la regla general). Si la consulta no está en ese caso (otro estado, o `REVISION_ANONIMIZACION` por EX-08) → 409 `TRANSICION_INVALIDA`. Auditoría `ANONIMIZACION_REVISADA` con entidad `consulta`.

**Respuesta final.** El `texto` es el que el operador envía al solicitante (HU-15: se guarda y se puede copiar); puede tener datos del afiliado, por eso se guarda tal cual en `respuestas_finales.texto` (como `texto_original`), lo ven solo OPERADOR y SUPERVISOR y nunca va a logs, auditoría, prompts ni embeddings.

| `origen` | `sugerencia_id` | Marca | `motivo` | Otros efectos |
|---|---|---|---|---|
| `ACEPTADA` | Obligatoria; utilizable (con texto, no EX-01, revisada, `GENERADA`/`ACEPTADA`). `texto` igual al de la sugerencia (sin espacios de los bordes) | Ninguna; `CONTROL_SUPERVISOR` automática si la sugerencia tuvo `BAJA_CONFIANZA` | Opcional | Sugerencia → `ACEPTADA`. No propone conocimiento (docs/06) |
| `CORREGIDA` | Ídem; `texto` distinto del de la sugerencia | Ídem | Opcional | Sugerencia → `CORREGIDA`. Propone conocimiento |
| `MANUAL` | No se admite | Obligatoria: `SIN_DOCUMENTACION` (HU-17), `RESOLUCION_MANUAL` (HU-18) o `FUERA_DE_ALCANCE` | **Obligatorio** | Las sugerencias `GENERADA`/`ACEPTADA` de la consulta → `DESCARTADA`. Propone conocimiento |
| `NIVEL_2` | No se admite | `RESOLUCION_NIVEL_2`, automática (HU-19) | Opcional (el motivo está en la derivación) | Exige un retorno de Nivel 2 registrado. Propone conocimiento |

- **EX-07 (CP-05):** si la sugerencia usada tiene el aviso `BAJA_CONFIANZA`, hace falta `confirmo_baja_confianza: true` (si no, 422 `CONFIRMACION_REQUERIDA`, campo `confirmo_baja_confianza`) y la respuesta queda con la marca `CONTROL_SUPERVISOR`.
- `marca_codigo` se puede omitir cuando es automática; si se manda, debe coincidir con la que corresponde (si no, 422 `MARCA_INVALIDA`). Se valida contra el catálogo `marca` activo.
- **Conocimiento (CP-06, docs/06 "Aprendizaje"):** con `CORREGIDA`, `MANUAL` y `NIVEL_2` se crea un caso en `PENDIENTE_APROBACION` (autor = el operador que registra la respuesta) con `consultas.texto_anonimizado` y el texto de la respuesta, **ambos re-anonimizados** por `conocimiento.service.proponer`. Si alguno no queda seguro, el caso **no se crea** (falla cerrada), la respuesta se registra igual y la auditoría lo indica (`conocimiento: ANONIMIZACION_INCOMPLETA`). La aprobación y la indexación están en "Conocimiento" (T-23).

**En `ConsultaDetalle` (T-21):** cada derivación suma `area_destino_codigo`; `respuesta` suma `conocimiento_estado` (estado del caso propuesto, `null` si no se propuso). `sugerencias[].estado` refleja la acción del operador.

| Código | HTTP | Cuándo |
|---|---|---|
| `TRANSICION_INVALIDA` | 409 | El estado de la consulta no admite la acción (incluye responder desde `PENDIENTE_SUGERENCIA` con un origen distinto de `MANUAL`, o una segunda respuesta) |
| `CONFLICTO_CONCURRENTE` | 409 | `version_esperada` distinta o la consulta/sugerencia/derivación cambió en el medio |
| `SUGERENCIA_EN_REVISION` | 409 | Usar o aceptar una sugerencia EX-08 sin revisar |
| `SUGERENCIA_SIN_TEXTO` | 409 | Sugerencia sin texto (ADR-016) o EX-01 |
| `SUGERENCIA_NO_DISPONIBLE` | 409 | La sugerencia ya fue aceptada/descartada/corregida o ya revisada |
| `DERIVACION_YA_RESPONDIDA` | 409 | La derivación ya tiene retorno |
| `AREA_DESTINO_INVALIDA` | 422 | `area_destino_id` no es un ítem activo de `area_nivel2` |
| `ORIGEN_INCONSISTENTE` | 422 | Falta o sobra `sugerencia_id`, el texto no corresponde al origen, o `NIVEL_2` sin retorno |
| `MARCA_INVALIDA` | 422 | Marca faltante (manual), que no corresponde al origen, o inexistente/inactiva |
| `MOTIVO_OBLIGATORIO` | 422 | Resolución manual sin motivo |
| `CONFIRMACION_REQUERIDA` | 422 | EX-07 sin `confirmo_baja_confianza: true` |
| `MARCAS_SIN_RESOLVER` | 422 | El texto revisado (EX-08 o entrada) conserva `⟦…⟧` |
| `ANONIMIZACION_INSEGURA` | 422 | El texto revisado sigue sin ser seguro tras re-anonimizar |

Auditoría (misma transacción, solo códigos; docs/07): `SUGERENCIA_ACEPTADA`, `SUGERENCIA_DESCARTADA`, `ANONIMIZACION_REVISADA`, `CONSULTA_DERIVADA`, `RETORNO_NIVEL2_REGISTRADO`, `RESPUESTA_REGISTRADA`, `CONOCIMIENTO_PROPUESTO`, `CONSULTA_CERRADA`, más `CONSULTA_ESTADO_CAMBIADO` en cada transición (salvo el cierre, que usa una sola fila `CONSULTA_CERRADA`).

## Conocimiento (T-23; HU-06, RF-13/14, CU-04, CP-07, CP-10)
Implementado en `app/modules/conocimiento/` (router, servicio, schemas) y en el worker (`app/workers/conocimiento.py`). Perfil SUPERVISOR o REFERENTE (otro perfil → 403 `SIN_PERMISO` + `ACCESO_DENEGADO`; el servicio repite el control). Escrituras con `X-Requested-With`. Los textos que se muestran son siempre los **anonimizados** del caso: estos perfiles no ven el texto original.

| Endpoint | Entrada | Salida |
|---|---|---|
| `GET /bandejas/aprobacion` | Query `estado` (`estado_conocimiento`, default `PENDIENTE_APROBACION`; otro valor → 422), `pagina` (≥ 1), `tamano` (1–100, default 20) | 200 `{items: CasoConocimiento[], total, pagina, tamano}`. Pendientes: el más viejo primero; otros estados: el más reciente primero. **Incluye los casos propios** con `es_propia: true` (docs/08: se muestran deshabilitados). Sin auditoría (lectura) |
| `GET /conocimiento/{id}` | — | 200 `CasoConocimiento` · inexistente → 404 |
| `POST /conocimiento/{id}/aprobar` | Sin cuerpo | 200 `CasoConocimiento` (`APROBADA`, `indexado: false` hasta que el worker termine). Encola `INDEXAR_CONOCIMIENTO` en la misma transacción · auditoría `CONOCIMIENTO_APROBADO` |
| `POST /conocimiento/{id}/rechazar` | `{motivo}` 1–2000 caracteres (se recortan espacios; NUL rechazado; al menos un carácter visible: solo invisibles o de formato Unicode Cf → 422; sin campos extra; un 422 no devuelve el texto). El motivo se **anonimiza** (`anonimizar(..., "entrada")`) y se guarda con marcadores | 200 `CasoConocimiento` (`RECHAZADA`, `motivo_rechazo` anonimizado) · auditoría `CONOCIMIENTO_RECHAZADO` (sin el motivo) |

`CasoConocimiento`: `id`, `estado`, `modulo_id`, `pregunta_anonimizada`, `respuesta` (re-anonimizada al proponer), `consulta_numero`, `origen` (`CORREGIDA`, `MANUAL`, `NIVEL_2`), `marca_codigo`, `autor {id, nombre}`, `es_propia` (quien pide es el autor del caso o quien redactó la respuesta de origen), `revisor {id, nombre} | null` (quien aprobó **o rechazó**), `fecha_revision`, `motivo_rechazo`, `indexado` (`true` solo si está `APROBADA` y el worker ya guardó el embedding: recién ahí se usa como `[C#]`) y `creado_en`.

| Código | HTTP | Cuándo |
|---|---|---|
| `SEGREGACION_FUNCIONES` | 403 | Principio 8 / CP-10: quien propuso el caso o redactó la respuesta de origen intenta aprobarlo **o rechazarlo** ("salvo propias", docs/07). No cambia nada; se audita `ACCESO_DENEGADO` con `recurso=conocimiento` y `motivo_codigo=AUTOR_IGUAL_APROBADOR`. Respaldo en la base: `CHECK (aprobador_id <> autor_id)` |
| `MOTIVO_CON_DATOS_PERSONALES` | 422 | La anonimización del motivo de rechazo no quedó completa (falla cerrada, decisión 2026-12-05): no se rechaza nada, no se audita, el mensaje no repite el texto. Campo `motivo` |
| `TRANSICION_INVALIDA` | 409 | El caso ya no está `PENDIENTE_APROBACION` (ya aprobado, rechazado o dado de baja). Campo `estado` |
| `CONFLICTO_CONCURRENTE` | 409 | Otra persona lo revisó entre la lectura y la escritura (`UPDATE ... WHERE estado = 'PENDIENTE_APROBACION'` sin filas). No cambia nada ni se audita |
| `NO_ENCONTRADO` | 404 | UUID inexistente |

**Sin `version_esperada`:** `conocimiento` no tiene columna `version` (docs/04); la guarda de concurrencia es el estado (el único cambio posible de un caso pendiente es aprobarlo o rechazarlo). **Sin edición antes de aprobar:** no está prevista en el MVP; si la respuesta no sirve, se rechaza con motivo.

**Indexación (worker, `INDEXAR_CONOCIMIENTO`):** solo si el caso sigue `APROBADA` y no está indexado; re-anonimiza (modo entrada, falla cerrada) y embebe **solo `pregunta_anonimizada`** (decisión de la desarrolladora, 2026-12-05); guarda `embedding`, `modelo_embedding`, `indexado = true` y audita `CONOCIMIENTO_INDEXADO`. IA caída → reintento con backoff (60 s, 120 s; 3 intentos en total), circuito abierto → se devuelve sin consumir intento; agotado → trabajo `ERROR` y el caso queda `APROBADA` sin indexar (no se recupera).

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
Perfil REFERENTE en todos los endpoints salvo `GET /versiones/{id}/original`, con `require_perfil("REFERENTE")` (T-08): sin sesión → 401; otro perfil → 403 `SIN_PERMISO` + `ACCESO_DENEGADO`.

| Endpoint | Entrada | Salida |
|---|---|---|
| `POST /documentos` | JSON `{seccion_id, tipo_documento_id, titulo}` | 201 `{id, seccion_id, tipo_documento_id, titulo, activo}` · auditoría `DOCUMENTO_CREADO` |
| `POST /documentos/{id}/versiones` | multipart: `archivo`, `vigencia_desde`, `vigencia_hasta?` | 201 `{id, documento_id, numero, vigencia_desde, vigencia_hasta, formato, hash_sha256, estado, version_cerrada_id}` · auditoría `VERSION_CARGADA` |
| `GET /documentos?pagina=&tamano=` | — | `{items,total,pagina,tamano}`; cada ítem con `cantidad_versiones`, `ultima_version` y, desde T-14, `seccion_nombre` y `modulo_id` (de la sección; el nombre del tipo sale de `GET /catalogos/tipo_documento`). El front agrupa por sección y deriva Procesando (`CARGADA`/`PROCESANDO`) / Indexada / Para revisión de `ultima_version.estado` |
| `GET /documentos/{id}/versiones` | — | Lista de versiones (`estado`, vigencias, `motivo_revision`: texto en español, en lenguaje simple y sin ningún valor del documento, que escribe el worker cuando el estado es `PARA_REVISION` (con "Página N: …" al inicio si se conoce la página del problema), `null` si no; el código del motivo (`motivo_codigo`) vive solo en la auditoría y no se expone) |
| `POST /versiones/{id}/baja` | — | La versión pasa a `ARCHIVADA` y sus fragmentos a `activo = false` · auditoría `VERSION_DADA_DE_BAJA` |
| `GET /versiones/{id}/original` | — | El archivo tal como se subió, de cualquier versión y estado (2026-12-12). OPERADOR, SUPERVISOR y REFERENTE; router propio (`router_lectura`). PDF, TXT y PNG/JPG `inline`; CSV `attachment`. El `Content-Type` sale del formato validado en la carga (en texto, con `charset` UTF-8 o windows-1252) y el nombre es `{título} v{n}.{ext}`. `no-store`. Versión inexistente → 404; archivo faltante → 404 `ARCHIVO_NO_DISPONIBLE`, sin exponer la ruta. No se audita, igual que las demás lecturas |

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

Otros códigos presentes en el código de T-12: `ARCHIVO_VACIO` 422, `VIGENCIA_INVERTIDA` 422 (`vigencia_hasta < vigencia_desde`), `SECCION_INVALIDA` 422, `TIPO_DOCUMENTO_INVALIDO` 422, `DOCUMENTO_INACTIVO` 409. Documento o versión inexistente → 404.

**Limitación conocida (decisión de la desarrolladora, ADR-009):** una versión dada de baja (`ARCHIVADA`) sigue ocupando su período de vigencia, porque el `EXCLUDE` de docs/04 no distingue estados. Para volver a cubrir ese período hay que cargar la nueva versión con otras fechas. Además, como el hash es único global, tampoco se puede volver a subir el mismo archivo.

## Contratos internos
| Contrato | Firma (Python) |
|---|---|
| Login (`app/modules/seguridad/login_client.py`, T-08) | `LoginInstitucionalClient.autenticar(usuario, password) -> IdentidadExterna(id_login, nombre, rol?) \| None`: `None` = credenciales inválidas (401/403 del login). El `rol` externo se ignora: el perfil lo define AIMA con su tabla `usuarios` · `esta_activo(id_login) -> bool` (404 del login → `False`). Timeout, error de conexión, 5xx o respuesta mal formada → `LoginNoDisponible(motivo)` (EX-04). Implementación `HttpLoginInstitucionalClient`; se inyecta con `get_login_client` |
| Anonimizador (`app/modules/anonimizacion/service.py`, T-15) | `anonimizar(texto: str, modo: Literal["entrada","salida"], *, texto_original: str \| None = None) -> ResultadoAnonimizacion(texto, entidades: list[str], completo: bool, cantidades: dict[str, int], motivos: tuple[str, ...])`. `ResultadoAnon` es un alias. `entidades`: tipos detectados, sin repetir, en el orden de docs/07. `cantidades`: tipo → cantidad de reemplazos (nunca valores). `motivos`: códigos de por qué `completo=False` (vacío si es `True`; lista en docs/07). `texto_original` solo se usa en modo salida · `marcar_sospechosos(texto) -> str`: envuelve en `⟦…⟧` los tramos sospechosos que quedaron sin marcar, para la revisión manual de EX-08. Recibe `r.texto` del resultado, que ya viene normalizado (los tramos se calculan sobre ese texto) |
| Recuperador (`app/recuperador/`, T-17) | **Entrada:** `ConsultaRecuperacion(texto, fecha_problema: date, modulo_id, embedding=None, k_fragmentos=3, k_conocimiento=0, umbral=0.45, permitir_no_vigente=True)`. `texto` llega ya anonimizado. Si `fecha_problema` es un `datetime` → `TypeError` (con zona horaria, la fecha en SQL dependería del TimeZone del servidor; el llamador la calcula en la zona de la obra social). Texto vacío o con un byte NUL, `k` negativo o `umbral` fuera de [-1, 1] → `ValueError` · **Uso:** `PgvectorRecuperador(session, embeddings=None, candidatos=20, k_rrf=60, iterative_scan=True).buscar(q) -> list[Hallazgo]` (async). Si `embedding` es `None`, lo pide al gateway; `IATimeout`, `IACircuitoAbierto` e `IARespuestaInvalida` se propagan tal cual (el asistente los traduce a EX-03), y un embedding mal formado del gateway también da `IARespuestaInvalida`. **Lista vacía = EX-01** · **Salida:** primero los fragmentos (hasta `k_fragmentos`, por relevancia) y después los casos de conocimiento (hasta `k_conocimiento`). `Hallazgo(tipo: "fragmento"\|"conocimiento", id, texto, score, metadatos, avisos)`; `score` = similitud coseno con la consulta (la que se compara con el umbral). `metadatos` de un fragmento: `documento_id`, `titulo`, `seccion`, `version_id`, `version`, `titulo_seccion`, `pagina`, `vigencia_desde`, `vigencia_hasta`, `vigente_a_la_fecha`, `version_actual`, `version_actual_id`, `es_version_actual`, `rrf`, `rango_vectorial`, `rango_lexico`. De un caso de conocimiento: `pregunta`, `vigencia_desde`, `vigencia_hasta`. **Nunca incluyen `ruta_archivo`.** `avisos`: `VERSION_NO_VIGENTE_A_LA_FECHA` (EX-06). Algoritmo en docs/06 |
| Gateway generar | `generar(mensajes: Sequence[Mensaje], temperatura=0.1, max_tokens=400, *, seed: int \| None = None) -> Generacion(texto, modelo, tokens_in, tokens_out, ms)` |
| Gateway embeddings | `embeddings(textos: list[str]) -> list[list[float]]` (dim 1024) |
| Gateway estado | `ping(verificar_modelos=True) -> bool` (sin circuit breaker, tope 2 s) · `estado_circuito() -> "cerrado"\|"abierto"\|"semiabierto"` · `cerrar_gateway()` en el lifespan |
| Gateway clasificar | `clasificar(texto, catalogo: CatalogoClasificacion(tipos: tuple[str, ...], categorias: tuple[str, ...])) -> Clasificacion(tipo_codigo, categoria_codigo)`; valores fuera de catálogo → `None`. Usa `temperature=0` y `seed=0` |
| Cola (`app/workers/cola.py`) | `encolar(session, tipo, ref_id, *, creado_por=None) -> int`: no hace commit (lo confirma el llamador, en la misma transacción que la acción); si ya hay un trabajo `PENDIENTE` para la misma referencia, devuelve ese id · `tomar_siguiente(session, tipos=None) -> Trabajo \| None` (`FOR UPDATE SKIP LOCKED`, lo deja `EN_PROCESO`) · `marcar_ok(...)` · `marcar_error(..., reintentable)`: reintenta si es reintentable y quedan intentos · `devolver(...)`: vuelve a `PENDIENTE` **sin consumir intento** (circuito de IA abierto) · `recuperar_colgados(...)`: reencola los `EN_PROCESO` vencidos · `es_duenio(session, trabajo_id, intentos) -> bool`: `True` si el trabajo sigue `EN_PROCESO` con esos `intentos` y bloquea la fila hasta el fin de la transacción (así nadie lo recupera mientras el llamador escribe el resultado) · `latido(session, trabajo_id, intentos) -> bool`: renueva el lease (`modificado_en = now()`), `False` si el trabajo ya no es de este worker (el worker lo llama entre lotes de embeddings). El dueño es el par (`id`, `intentos` al tomarlo). `marcar_*` y `devolver` solo actúan sobre el trabajo que tomó este worker (`EN_PROCESO` y con los mismos `intentos`); si otro worker lo recuperó, no hacen nada. Valores en ADR-011 |

## Frontend: ingreso y sesión (T-10)
Implementado en `frontend/src/` (`pages/Ingreso.tsx`, `sesion/`, `components/Layout.tsx`). No es un endpoint, pero fija el comportamiento ante los códigos de "Sesión":
- **`/ingreso?volver=<ruta>`:** una ruta protegida sin sesión redirige a `/ingreso` con la ruta pedida en `volver`. Tras el login se navega a esa ruta solo si es **interna y segura** (`sesion/redireccion.ts`): se rechazan URLs absolutas, `//otro.sitio`, barras invertidas, esquemas (`javascript:`), caracteres de control y la propia pantalla de ingreso; la validación se aplica a la entrada, al resultado normalizado por `new URL()` y a hasta 3 decodificaciones (gana la más restrictiva). Si no pasa, se va a `/`. Corrige un open redirect detectado en la revisión (docs/14).
- **Banner EX-04:** `503 LOGIN_NO_DISPONIBLE` en el ingreso se muestra como banner en la pantalla 0; durante el uso (revalidación vencida) aparece en una región `aria-live="assertive"` del layout. Texto fijo "El sistema de ingreso institucional no responde. Intentá en unos minutos.", igual al del backend.
- **401 durante el uso:** la sesión pasa a "terminada" y se vuelve a `/ingreso` con el mensaje "Tu sesión terminó. Volvé a ingresar."
- El front dibuja `sesion.menu` y no decide permisos; el backend controla cada endpoint.

## API del login institucional (mock)
`POST /auth/login {usuario, password}` → `200 {id_login, nombre, rol}` | `401` | `503`. `GET /auth/usuarios/{id_login}/estado` → `{activo}`.
El contrato real está "a definir con la institución"; el adaptador aísla el cambio.
