# 13 · Registro de decisiones (ADR)

Formato: contexto → decisión → consecuencias. Agregar una entrada cada vez que se cambie algo del diseño.

## ADR-001 · Monolito modular en Python/FastAPI
- **Contexto:** un solo módulo piloto, una desarrolladora en la Etapa 1, librerías de IA nativas de Python. El equipo de la autora trabaja en Laravel/PHP.
- **Decisión:** FastAPI con módulos internos y contratos explícitos, como recomienda el relevamiento. Se descarta Laravel para esta etapa para no operar dos runtimes (PHP + Python para OCR/IA). El NER (Presidio/spaCy) quedó fuera del MVP (ADR-014).
- **Consecuencias:** curva de aprendizaje en Python; a cambio, un solo despliegue y Swagger automático. Los contratos internos permiten extraer módulos a servicios más adelante.

## ADR-002 · Despliegue de la entrega en un VPS único con Docker Compose
- **Contexto:** la cátedra exige app en vivo; la infraestructura institucional (Linux + Windows Server) no está disponible para el curso.
- **Decisión:** todo en un VPS Linux: PostgreSQL+pgvector, Ollama, backend, worker y reverse proxy (Caddy por HTTPS automático) en contenedores. Login institucional reemplazado por `login-mock` con el mismo contrato.
- **Consecuencias:** desvío respecto del diseño de producción (PostgreSQL en Windows Server, Apache como proxy). La migración solo cambia variables de entorno y el proxy; el código no cambia.

## ADR-003 · Modelo chico y timeout parametrizable en VPS sin GPU
- **Contexto:** RNF-06 pide ≤ 10 s y la Primera Entrega fija 8,5 s de timeout asumiendo GPU de 24 GB. Un VPS sin GPU es varias veces más lento.
- **Decisión:** `qwen2.5:3b-instruct` cuantizado; `IA_TIMEOUT_S` configurable (medir y fijar en el VPS); k=3–4 fragmentos; prompt compacto.
- **Consecuencias:** menor calidad de redacción; se documenta la latencia medida como hallazgo de la reflexión de IA local. Con GPU se vuelve a 8B–14B y 8,5 s.
- **Actualización 2026-12-03 (aprobada por la desarrolladora): opciones (a) + (b).**
  - *Medición en la PC de desarrollo* (16 CPU, sin GPU, Ollama 0.40.19, `qwen2.5:3b-instruct` + `bge-m3`, salida de `infra/verificar-ollama.sh`): embedding 0,07 s; generación ~8 tok/s; procesamiento de prompt ~600 tok/s; sugerencia real estimada ~33 s; el script sugiere `IA_TIMEOUT_S≈44` para ese host. No es todavía la medición del VPS.
  - *(a) Timeout:* en CPU, `IA_TIMEOUT_S` se fija en el `.env` del host de destino (VPS) al valor que sugiere `infra/verificar-ollama.sh` medido allí; con GPU se mantiene 8,5 s. El incumplimiento de RNF-06 (≤ 10 s) en CPU se documenta como hallazgo para la reflexión sobre IA local (sección 7).
  - *(b) Carga del prompt:* recuperación con **k=3** fragmentos (antes 3–4), salida limitada a **~120 tokens** (`num_predict`) y prompt compacto.
  - *Implicancias:* los timeouts de Caddy y uvicorn deben superar `IA_TIMEOUT_S`; en CPU considerar `OLLAMA_NUM_PARALLEL=1`; el mensaje de sistema debe fijar el idioma español (en la prueba el 3B mezcló portugués); antes de fijar el valor definitivo, medir en el VPS con el prompt real de k=3 y N≥10 corridas (pendiente).
- **Aclaración T-13:** `IA_TIMEOUT_S` también limita cada lote de embeddings de la ingesta (ADR-011).

## ADR-004 · Confianza calculada fuera del modelo
- **Decisión:** la confianza combina similitud de recuperación, cobertura de citas y citas inválidas. No se le pide al LLM que se autoevalúe.
- **Consecuencias:** inmune a "poné confianza alta" (prompt injection, CP-12); requiere calibrar pesos con el set de evaluación.

## ADR-005 · Cola de trabajos en PostgreSQL
- **Decisión:** tabla `trabajos` con `FOR UPDATE SKIP LOCKED`; sin Redis/RabbitMQ.
- **Consecuencias:** encolado transaccional con la acción (aprobación + indexación). Suficiente para el volumen del piloto.

## ADR-006 · Alcance reducido del MVP para el 6/12
- **Decisión:** ver tabla "Alcance del MVP" en `01-vision-alcance.md`. Diferidos: exportaciones, retención, Signed URLs, ClamAV, ABM de catálogos, cifrado en reposo.
- **Consecuencias:** se declaran como pendientes en la entrega; el diseño ya los contempla.

## ADR-007 · Ollama en contenedor Docker (no instalación nativa)
- **Contexto:** Ollama puede instalarse nativo (servicio systemd) o como contenedor.
- **Decisión:** contenedor `ollama/ollama` dentro del mismo Compose, con volumen persistente para los modelos, servicio `ollama-init` que los descarga y override `docker-compose.gpu.yml` para la GPU institucional.
- **Consecuencias:** mismo entorno en desarrollo, VPS y servidor institucional (coherente con la Primera Entrega: "contenedores Docker/Podman aislados"); el backend lo alcanza como `http://ollama:11434` sin exponer el puerto; pasar a vLLM es cambiar la imagen y `OLLAMA_URL`. En una PC con poca RAM se admite Ollama nativo solo para desarrollo (`OLLAMA_URL=http://host.docker.internal:11434`).

## ADR-008 · Creación de la extensión `vector` en dos lugares
- **Fecha:** 2026-12-03 (aprobada por la desarrolladora).
- **Contexto:** `docker-entrypoint-initdb.d` solo corre al inicializar un volumen vacío. Un volumen preexistente o restaurado, la base de tests, el CI o un PostgreSQL institucional no pasan por ese script.
- **Decisión:** (a) `infra/db-init/01-extension-vector.sh` crea la extensión al inicializar un volumen nuevo (es `.sh` porque `.gitignore` excluye `*.sql`); (b) la migración inicial de Alembic (T-06) ejecuta `CREATE EXTENSION IF NOT EXISTS vector` como red de seguridad. Si la extensión no existe y el usuario no tiene permiso para crearla, la migración falla con un mensaje claro (no se sigue sin pgvector).
- **Consecuencias:** las dos vías son idempotentes. Hoy `aima_app` es superusuario (es el `POSTGRES_USER` de la imagen); pasar a un usuario de mínimo privilegio (extensión creada por un DBA, `aima_app` sin `SUPERUSER`) queda **pendiente post-MVP**. Ese pendiente incluye separar un **rol migrador**, dueño de las tablas y usado solo por Alembic, del rol de ejecución `aima_app` (sin `SUPERUSER` ni propiedad de tablas). Mientras sean el mismo rol, el `REVOKE UPDATE, DELETE, TRUNCATE ON auditoria` es cosmético y el dueño podría deshabilitar los triggers de solo inserción (`ALTER TABLE ... DISABLE TRIGGER`); hoy la protección de `auditoria` frente a errores de la aplicación la dan los triggers, no frente a un dueño malintencionado (docs/04, "Desvíos de implementación", punto c).

## ADR-009 · Versiones de documentos: cierre por fecha y baja como `ARCHIVADA`
- **Fecha:** 2026-12-03 (aprobada por la desarrolladora, T-12).
- **Contexto:** docs/04 tenía los estados `VIGENCIA_CERRADA` y `ARCHIVADA` sin regla de uso, y la tabla `documento_versiones` tiene un `EXCLUDE` que impide vigencias solapadas por documento sin mirar el estado. La vigencia ya se resuelve por fechas en SQL (principio 2).
- **Decisión:** (a) al cargar una versión sin `vigencia_hasta`, la versión abierta anterior se cierra en `vigencia_desde - 1 día` en la misma transacción, cambiando **solo la fecha** (sigue `INDEXADA`, no pasa a `VIGENCIA_CERRADA`); la respuesta informa `version_cerrada_id`. (b) La baja (`POST /versiones/{id}/baja`) pasa la versión a `ARCHIVADA` y desactiva sus fragmentos, sin tocar las fechas. (c) Una versión `ARCHIVADA` **sigue ocupando su vigencia**: para cubrir otra vez ese período hay que cargar la nueva versión con otras fechas. (d) `responsable_id` del documento = usuario que lo crea.
- **Consecuencias:** el historial conserva qué rigió y cuándo, y el `EXCLUDE` no cambia. Limitación conocida: no se puede reemplazar el contenido de un período ya cubierto por una versión archivada (ni volver a subir el mismo archivo, por el hash único global). `VIGENCIA_CERRADA` queda en el enum sin uso.

## ADR-010 · Validación de archivos sin `python-magic`
- **Fecha:** 2026-12-03 (aprobada por la desarrolladora, T-12).
- **Contexto:** docs/07 pedía validar el MIME con `python-magic`, que no está entre las dependencias y requiere `libmagic` en la imagen.
- **Decisión:** lista blanca de extensiones (pdf, jpg/jpeg, png, csv, txt) más verificación de la firma del contenido (PDF, PNG, JPEG) y, para CSV/TXT, texto en UTF-8 o cp1252 sin bytes nulos. Tamaño máximo 20 MB. Detalle en docs/07.
- **Consecuencias:** sin dependencias nativas nuevas. Cubre los 5 formatos admitidos; no detecta contenido malicioso dentro de un tipo válido (ClamAV post-MVP).

## ADR-011 · Ingesta sin OCR en el MVP
- **Fecha:** 2026-12-03 (aprobada por la desarrolladora, T-13).
- **Contexto:** docs/06 preveía OCR para imágenes y PDF escaneados. Sumarlo implica Pillow y pypdfium2 (dependencias con binarios) y un procesamiento caro en un VPS sin GPU (ADR-003).
- **Decisión:** el MVP no hace OCR. Las imágenes (PNG/JPG) y los PDF escaneados o sin texto extraíble pasan a `PARA_REVISION` (EX-09). Se retoma si sobra tiempo (T-31). Valores fijados por la implementación de T-13:
  - **Reintentos:** 3 intentos en total, con backoff de 60 s y 120 s.
  - **Trabajos colgados:** un trabajo `EN_PROCESO` se da por colgado a los 15 min y se reencola; mientras procesa, el worker registra un latido entre lotes.
  - **Embeddings:** lote configurable, 8 textos por defecto; cada lote está limitado por `IA_TIMEOUT_S` (ADR-003).
  - **Fragmentación:** ventanas de 350 palabras con solape de 50 (se toma 1 token ≈ 1 palabra).
  - **EX-09 (texto insuficiente):** menos de 200 caracteres o más del 40 % de caracteres no alfabéticos.
  - **Extracción:** corre con timeout y con tope de páginas.
  - **PDF con cifrado AES:** van a `PARA_REVISION`, porque no se suma `cryptography`.
  - **Anonimizador:** el worker lo detecta al arrancar; hasta que T-15 esté lista no toma trabajos de ingesta, y cuando lo esté hay que reiniciar el worker.
- **Consecuencias:** sin dependencias nativas nuevas. Los documentos escaneados o en imagen no son consultables hasta que se carguen con texto o se implemente el OCR. La ingesta queda bloqueada hasta T-15.

## ADR-012 · Búsqueda léxica por palabras con contexto de varias palabras
- **Fecha:** 2026-12-03 (decisión de la desarrolladora, T-17; commit a6a741e).
- **Contexto:** docs/06 preveía `websearch_to_tsquery('spanish', :texto)`, que exige todos los términos (AND): una pregunta en lenguaje natural casi nunca encuentra un fragmento. La IA propuso un OR puro de lexemas, pero así cualquier palabra genérica en común alcanza para entrar al ranking.
- **Decisión:** buscar por palabras teniendo en cuenta el contexto de varias palabras. Candidatos por OR de los lexemas de `to_tsvector('spanish')`; cobertura mínima de `ceil(n/2)` lexemas (mínimo 2 si n ≥ 2); puntaje `ts_rank_cd` + 0.2 por cada par de lexemas consecutivos de la consulta que aparece a 1–3 posiciones. Todo con parámetros enlazados. Detalle en docs/06.
- **Consecuencias:** el ranking léxico aporta candidatos útiles a la RRF sin depender de que estén todas las palabras. El umbral se sigue aplicando sobre el coseno, así que un hallazgo solo léxico no pasa si no se parece semánticamente. El peso 0.2 y la cobertura se calibran con el set de evaluación (T-26).

## ADR-013 · Sesión: revocación persistente, pausa ante la caída del login y sin vida máxima
- **Fecha:** 2026-12-03 (decisiones de la desarrolladora, T-08; commit a6a741e).
- **Contexto:** la IA propuso guardar la revocación de sesiones en memoria del proceso (un reinicio la borraba) y, con el login institucional caído, volver a llamarlo en cada pedido (cada uno esperaba el timeout de 3 s y auditaba).
- **Decisión:**
  - Revocación persistente en una tabla nueva `sesiones` del módulo `seguridad` (`sid` UUIDv4 por login, motivo `LOGOUT`, `INACTIVO_INSTITUCIONAL`, `USUARIO_DESACTIVADO` o `PERFIL_INVALIDO`). Sin columnas de trazabilidad estándar (docs/04, desvío j).
  - Después de una falla del login al revalidar, pausa de 60 s sin volver a llamarlo; la sesión sigue dentro de los 15 min de gracia y, vencida, 503 EX-04 auditado una vez por `sid`.
  - Expiración deslizante de 30 min por inactividad, sin vida máxima de la sesión.
- **Consecuencias:** la revocación sobrevive a reinicios; cada pedido autenticado hace una lectura más (la fila de `sesiones`). El estado de la pausa sigue en memoria (por proceso). La tabla crece: la depuración queda pendiente. Sin vida máxima, una sesión con actividad continua solo termina por logout, revocación o 503 de revalidación.

## ADR-014 · Anonimización sin NER en el MVP: reglas propias (regex y disparadores)
- **Fecha:** 2026-12-03 (T-15; commit 5fec495). Aplica el plan B de docs/09 ("Presidio pesado → solo regex + disparadores").
- **Contexto:** el diseño preveía NER (Presidio/spaCy) como opcional. Un NER suma dependencias pesadas y latencia en un VPS sin GPU (ADR-003), y los datos a proteger tienen formatos propios (CUIL, N.º de afiliado, matrícula) que las reglas cubren mejor.
- **Decisión:** el MVP anonimiza con reglas determinísticas e idempotentes: regex y disparadores de contexto, con normalización Unicode previa y falla cerrada (`completo=False` ante cualquier sospecha). Sin NER ni LLM. Detalle y orden de aplicación en docs/07.
- **Consecuencias:** no se detectan nombres en minúscula o sin disparador, DNI escritos con letras ni matrículas repetidas sin prefijo (limitaciones listadas en docs/07). Quien hoy no tiene disparador queda sin marcar; la red residual de números y contextos lo manda a revisión (EX-08) en lugar de liberarlo. El NER queda como mejora posterior, no como parte del MVP.

## ADR-015 · Mesa compartida: cualquier operador atiende cualquier consulta
- **Fecha:** 2026-12-04 (decisión de la desarrolladora, T-16; commit 34a659c).
- **Contexto:** el diseño inicial asignaba cada consulta a su operador (pertenencia, con 404 ante una consulta ajena). La mesa real trabaja con cola común y el reparto por operador no refleja su funcionamiento.
- **Decisión:** cualquier OPERADOR ve la bandeja completa, abre cualquier detalle (texto original incluido) y actúa sobre cualquier consulta. El SUPERVISOR solo lee. REFERENTE, ADMIN y AUDITOR reciben 403 `SIN_PERMISO` + auditoría `ACCESO_DENEGADO`. No hay 404 por "recurso ajeno". La concurrencia se resuelve con bloqueo optimista por `version` (409 `CONFLICTO_CONCURRENTE`). Se conserva `operador_id` (quien registró) y cada acción se audita con el usuario que la hizo.
- **Consecuencias:** el control pasa de pertenencia a perfil (router con `require_perfil` y servicio que lo repite). El principio 8 (autor ≠ aprobador) no cambia. Se actualizaron docs/05, docs/07 (matriz y OWASP API1) y docs/10 (CP-09).

## ADR-016 · EX-08 desde `PENDIENTE_SUGERENCIA`: sin transición nueva y sin persistir el texto no liberado
- **Fecha:** 2026-12-04 (decisión de la desarrolladora, T-18; commit bdb1672).
- **Contexto:** si una consulta en `PENDIENTE_SUGERENCIA` obtiene una sugerencia y la anonimización de salida es dudosa (EX-08), la máquina de estados de docs/04 no tiene la transición `PENDIENTE_SUGERENCIA` → `REVISION_ANONIMIZACION`. La primera versión guardaba igual el texto y `GET /consultas/{id}` lo devolvía (hallazgo de QA y revisor, docs/14).
- **Decisión:** no se agrega la transición ni se inventan estados: la consulta queda en `PENDIENTE_SUGERENCIA`. La fila de `sugerencias` se guarda **sin texto** (`texto = null`, `anonimizacion_ok = false`), la respuesta del endpoint trae `texto_sugerido: null` y `fuentes: []`, y se audita `SUGERENCIA_GENERADA` con `motivo_codigo` de anonimización. Desde `ABIERTA`, EX-08 sí pasa a `REVISION_ANONIMIZACION` y guarda el texto marcado `⟦…⟧`.
- **Consecuencias:** el texto no liberado no sale por ninguna vía (principio 3). Contrapartida: en ese caso la revisión manual no tiene texto que revisar; el operador reintenta o resuelve a mano. Contrato en docs/05.

## ADR-017 · Rate limit en memoria del proceso (ventana deslizante), sin Redis ni tabla
- **Fecha:** 2026-12-04 (T-25).
- **Contexto:** docs/05 pide 10 sugerencias/min por usuario y la tabla OWASP (API4/LLM10) lo tenía pendiente; además faltaba frenar la fuerza bruta en el login y acotar las escrituras. CLAUDE.md prohíbe sumar Redis y la entrega es el 09/12. Opciones: limitador en memoria, tabla en PostgreSQL o una librería (`slowapi`).
- **Decisión:** ventana deslizante en memoria del proceso (`core/ratelimit.py`, dict de `deque` con lock, sin dependencias nuevas). Límites configurables por `.env`: sugerencias 10/min por usuario, login 5 intentos **fallidos**/min por usuario tipeado (hasheado; decisión de la desarrolladora: un ingreso correcto no cuenta y reinicia la cuenta) y 30 intentos/min por IP, escrituras 60/min por usuario. Cada límite se comprueba sin anotar y se anota recién cuando el pedido pasó todos los controles (perfil, CSRF y límites específicos), así un 403 o un 429 no consumen cupo. Exceder → 429 `DEMASIADAS_SOLICITUDES` (código que ya existía en `core/errors.py`) con `Retry-After`; no se audita, solo log sin datos. La IP real sale de `X-Forwarded-For` solo si el par TCP es un proxy de `PROXIES_CONFIABLES`.
- **Por qué no PostgreSQL:** cada pedido limitado sería una escritura más en la base (justo lo que un abuso quiere provocar) y docs/07 no exige que el límite sobreviva a reinicios. **Por qué no `slowapi`:** suma dependencias para algo de 100 líneas y su clave por usuario necesita la sesión igual.
- **Consecuencias:** exacto con un solo proceso de uvicorn (el despliegue actual). Con N workers el límite efectivo se multiplica por N y un reinicio lo pone en cero (misma limitación que la pausa del login, docs/07). Si se escala horizontalmente, pasar el `LimitadorVentana` a una tabla con `INSERT ... ON CONFLICT` sin tocar a quienes lo usan (`verificar`, `comprobar`, `anotar`, `olvidar`).
- **Limitaciones aceptadas:**
  - *Desalojo de claves:* cada límite guarda como mucho 10.000 claves. Al llenarse se purgan las vencidas y, si no alcanza, las más antiguas: con más de 10.000 usuarios o IP distintos activos dentro de la misma ventana, un atacante que rote claves podría hacer que se olvide la cuenta de otra clave (falla abierta en ese caso extremo, a cambio de memoria acotada). Para la mesa (decenas de usuarios) no ocurre.
  - *Escrituras con 422:* un cuerpo inválido cuenta como escritura (las dependencias se resuelven antes de validar el cuerpo).
  - *Chequeo estático de SQL* (`test_seguridad_t25.py`): recorre el AST de `app/` buscando f-strings, `.format` y concatenaciones con SQL que interpolen algo que no sea una constante del módulo. No es exhaustivo: no sigue variables entre funciones, no ve SQL armado con `join` ni en otros módulos, y depende de palabras clave (`SELECT`, `WHERE`…). Complementa, no reemplaza, la revisión de código y el uso de ORM o `text()` con parámetros.
  - *HSTS de Caddy con `DOMINIO=localhost`:* el `handle` de la SPA manda `Strict-Transport-Security` también en una prueba local; el navegador recuerda HTTPS para `localhost` durante un año y otros proyectos servidos por `http://localhost` dejan de abrir (se borra desde la configuración HSTS del navegador). En el VPS con dominio real es lo deseado.

## ADR-018 · Anonimización de documentos no bloqueante
- **Fecha:** 2026-12-05 (decisión de la desarrolladora al probar la app, confirmada en la ronda de corrección; sin commit, ajustes en revisión).
- **Contexto:** el PDF "Autorizaciones" quedó en `PARA_REVISION` sin fragmentos. La causa era la red residual del anonimizador (ADR-014): "ISO 9001-2015" tiene forma de número largo y da `NUMERO_RESIDUAL`, y la ingesta frenaba el documento entero ante cualquier `completo=False`. Los documentos institucionales traen normas, códigos y números; con esa regla buena parte quedaba sin indexar.
- **Decisión** (palabras de la desarrolladora: *"Los documentos a veces tienen esos datos, y muchas normas y números. La anonimización tiene que estar en la consulta, no en el documento estrictamente."*): en la ingesta de **documentación** se sigue anonimizando cada fragmento y cada título (lo detectado se reemplaza por marcadores y a la IA llega el texto anonimizado), pero **ningún motivo residual bloquea**: ni `NUMERO_RESIDUAL`, ni `CONTEXTO_SIN_MARCAR`, ni `EMAIL_RESIDUAL`, ni `CUIL_DV_INVALIDO` (este ya queda como `<CUIL>`). La versión se indexa y se registran solo códigos y cantidades (log del worker y `motivo_codigo` de `VERSION_PROCESADA`), nunca valores. Siguen yendo a `PARA_REVISION`: EX-09 y archivo dañado, `TEXTO_EXCEDIDO`, un resultado vacío del anonimizador y `completo=False` sin motivos informados (falla cerrada ante un anonimizador que no explica por qué). `REAPARECE_ORIGINAL` no aplica (modo entrada). `motivo_revision` explica el porqué en lenguaje simple y, si se conoce, la página.
- **Alcance:** solo la ingesta de documentación (`workers/ingesta.py`). La anonimización estricta (falla cerrada) sigue en consultas, asunto, motivo de rechazo, salida del LLM (EX-08) y conocimiento.
- **Riesgo aceptado por la desarrolladora:** un dato personal mal formateado en un documento institucional (p. ej. "DNI 30,111,222", que la red solo marca como sospecha) puede quedar sin reemplazar e indexarse, y llegar así a fragmentos, embeddings y prompts. Mitigación: la documentación es institucional, la carga un REFERENTE responsable de no subir datos de afiliados, y el valor nunca va a logs ni a auditoría (test `test_adr018_dni_mal_formateado_en_documento_se_indexa_sin_valor_en_log_ni_auditoria`).
- **Consecuencias:** sin endpoint de reproceso: una versión que ya quedó en `PARA_REVISION` no se re-ingesta sola (ver docs/06).

## ADR-019 · `qwen2.5:7b-instruct` en la PC de desarrollo y la demo
- **Fecha:** 2026-12-12 (aprobada por la desarrolladora). Complementa ADR-003.
- **Contexto:** en la evaluación (T-26) el 3B entregó con cita válida 6 de 17 preguntas con respuesta: no cita de forma confiable, y sin cita la respuesta baja a EX-01. Tres variantes de prompt no lo mejoraron.
- **Decisión:** usar `qwen2.5:7b-instruct` con `IA_TIMEOUT_S=120` en el `.env` de la PC de desarrollo. El valor por defecto del repo (`.env.example`, `config.py`, compose) **sigue siendo el 3B con 8,5 s**. En el servidor se decide al medir su hardware.
- **Evidencia:** con el 7B, 16/16 y 17/17 con cita válida y 0 citas inventadas (`docs/10-pruebas.md`).
- **Consecuencias:** p50 de 36-40 s en CPU, muy por encima de los 10 s de RNF-06; alguna pregunta puede superar los 120 s y quedar en EX-03 (se vuelve a pedir). Ollama usa ~6,2 GB de los 7,7 GB de Docker. El circuit breaker tarda más en abrirse (3 timeouts = 6 minutos).
- **Riesgo que sigue abierto:** respuestas con cita real a un dato parecido pero que no responde la pregunta (EV-19, EV-26), sin avisos. Mitigación: la sugerencia nunca se envía sola; el operador revisa la fuente.

## ADR-020 · El supervisor registra y atiende sus propias consultas
- **Fecha:** 2026-12-14 (pedido de la desarrolladora). Ajusta ADR-015.
- **Decisión:** el SUPERVISOR puede registrar consultas y hacer todo el recorrido (sugerencia, corrección, derivación, respuesta y cierre) **solo en las que registró él**. Las ajenas las sigue viendo en solo lectura. El operador sigue actuando sobre cualquiera, también las del supervisor.
- **Motivo:** atiende casos propios sin necesitar un segundo usuario y sin perder su papel de control sobre el trabajo de los demás.
- **Consecuencias:** nadie aprueba lo propio (principio 8): un caso que propuso el supervisor lo aprueba el referente u otro supervisor. Un intento sobre una consulta ajena da 403 y queda auditado.

## ADR-021 · Tope de procesador para la IA
- **Fecha:** 2026-12-14.
- **Contexto:** la PC de desarrollo se apagó de golpe dos veces segundos después de empezar a indexar un documento, con Ollama usando todos los núcleos. La causa no está confirmada; se sospecha temperatura o fuente de alimentación.
- **Decisión:** variable `IA_CPUS` (servicio `ollama` de Compose). `0` = sin límite, valor por defecto del repo. En la PC de desarrollo, `4` de 16 hilos. La indexación cortada se retoma con "Continuar indexación".
- **Consecuencias:** con tope, sugerencias e indexación tardan más: hay que volver a medir `IA_TIMEOUT_S`. No reemplaza revisar el equipo.
- **Corrección (2026-12-14, tercer corte, con el tope puesto):** `cpus` de Docker limita el **promedio**, no la cantidad de hilos: Ollama puede abrir uno por núcleo, y el equipo alterna carga máxima y reposo varias veces por segundo. Ahora `IA_CPUS` también fija `num_thread` en todas las llamadas (gateway, precarga y `verificar-ollama.sh`). Con `IA_REINICIO=no`, después de un corte la IA no se prende sola. En la PC de desarrollo, además, `OLLAMA_NUM_PARALLEL=1`.
- **Causa:** sin confirmar. Windows registró cortes sin pantalla azul ni error de hardware, también el 21/8 y el 3/12. Un equipo sano soporta carga completa: hay que revisar temperatura, ventilación y fuente.

## ADR-022 · "No se resolvió" vuelve a En análisis, sin estado nuevo
- **Fecha:** 2026-12-14 (pedido de la desarrolladora).
- **Contexto:** desde Respondida solo se podía cerrar. Si la respuesta no servía, no había cómo decirlo ni pedir otra sugerencia, y los dos pasos (responder y cerrar) no tenían sentido.
- **Decisión:** Respondida tiene dos salidas: cerrar, o "No se resolvió" con motivo, que vuelve a `EN_ANALISIS`. La respuesta no se borra: queda en el historial. Sus sugerencias se descartan y el caso de conocimiento que había propuesto se da de baja, aunque ya estuviera aprobado.
- **Motivo:** un caso que no resolvió el problema no puede servir de fuente para otras consultas.
- **Consecuencias:** una consulta puede tener varias respuestas, pero una sola vigente (índice único parcial, migración 0007). Cerrada sigue siendo final. El tablero cuenta las que no se resolvieron a la primera.

## Pendientes de definir con la institución
- Catálogo inicial de tipos y categorías (se usa uno propuesto).
- Contrato real de la API del login.
- Política de retención (validar con legales).
- Formato real del número de afiliado (para el reconocedor).
