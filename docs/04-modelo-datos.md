# 04 · Modelo de datos

PostgreSQL 16 + extensiones `vector` (pgvector), `pgcrypto` y `btree_gist`. Todas las tablas **salvo `auditoria` y `sesiones`** tienen `creado_en`, `creado_por`, `modificado_en`, `modificado_por` (omitidos abajo); `creado_por`/`modificado_por` son `uuid` sin FK (ver "Desvíos de implementación"). PK `uuid` salvo catálogos (`smallint`).
Dimensión de embeddings: **1024** (bge-m3). Cambiar de modelo exige reindexar (se guarda `modelo_embedding` por fila).

## Diagrama
```mermaid
erDiagram
  MODULO ||--o{ SECCION : tiene
  SECCION ||--o{ DOCUMENTO : agrupa
  DOCUMENTO ||--o{ DOCUMENTO_VERSION : versiona
  DOCUMENTO_VERSION ||--o{ FRAGMENTO : divide
  MODULO ||--o{ CONSULTA : pertenece
  CONSULTA ||--o{ SUGERENCIA : genera
  SUGERENCIA ||--o{ FUENTE_CITADA : cita
  FUENTE_CITADA }o--|| FRAGMENTO : "o"
  FUENTE_CITADA }o--|| CONOCIMIENTO : "o"
  CONSULTA ||--o| RESPUESTA_FINAL : responde
  CONSULTA ||--o{ DERIVACION : deriva
  RESPUESTA_FINAL ||--o| CONTROL_POSTERIOR : controla
  RESPUESTA_FINAL ||--o| CONOCIMIENTO : alimenta
  PERFIL ||--o{ USUARIO : asigna
  USUARIO ||--o{ SESION : inicia
```

## Enumeraciones
| Enum | Valores |
|---|---|
| `estado_consulta` | `ABIERTA`, `PENDIENTE_SUGERENCIA`, `EN_ANALISIS`, `REVISION_ANONIMIZACION`, `DERIVADA`, `RESPONDIDA`, `CERRADA` |
| `estado_sugerencia` | `GENERADA`, `ACEPTADA`, `CORREGIDA`, `DESCARTADA` |
| `estado_conocimiento` | `PROPUESTA`, `PENDIENTE_APROBACION`, `APROBADA`, `RECHAZADA`, `DADA_DE_BAJA` |
| `estado_version` | `CARGADA`, `PROCESANDO`, `INDEXADA`, `PARA_REVISION`, `VIGENCIA_CERRADA`, `ARCHIVADA` |
| `origen_respuesta` | `ACEPTADA`, `CORREGIDA`, `MANUAL`, `NIVEL_2` |
| `estado_trabajo` | `PENDIENTE`, `EN_PROCESO`, `OK`, `ERROR` |

Significado de `estado_version` (T-12): el estado describe el **procesamiento** de la versión, no su vigencia. La vigencia se decide solo por fechas en SQL (principio 2).
- `CARGADA` → `PROCESANDO` → `INDEXADA` o `PARA_REVISION` (EX-09): los escribe la carga (T-12) y el worker (T-13).
- `PARA_REVISION` → `CARGADA` (`POST /versiones/{id}/reintento`, 2026-12-14): el referente continúa una indexación cortada o fallida. Se procesa desde el principio; los fragmentos se guardan al final en una sola transacción, así que no queda nada a medias.
- El cierre automático de la versión anterior (`vigencia_hasta = nueva.vigencia_desde - 1 día`) cambia **solo la fecha**: la versión sigue `INDEXADA` y sigue sirviendo para consultas con `fecha_problema` dentro de su período. **No** pasa a `VIGENCIA_CERRADA`.
- `ARCHIVADA` = baja (`POST /versiones/{id}/baja`): la versión queda en el historial, sus fragmentos pasan a `activo = false` y deja de recuperarse. Se permite desde `CARGADA`, `INDEXADA`, `PARA_REVISION` y `VIGENCIA_CERRADA`; no desde `PROCESANDO` (409 `VERSION_EN_PROCESO`) ni desde `ARCHIVADA` (409 `VERSION_YA_DADA_DE_BAJA`). La baja **no** modifica las fechas: la versión archivada sigue ocupando su vigencia en el `EXCLUDE` (limitación conocida, ADR-009).
- `VIGENCIA_CERRADA`: queda en el enum, pero hoy ningún flujo lo asigna.

Marcas de resolución (catálogo `MARCA_RESOLUCION`, no son estados): `SIN_DOCUMENTACION`, `RESOLUCION_MANUAL`, `RESOLUCION_NIVEL_2`, `FUERA_DE_ALCANCE`, `CONTROL_SUPERVISOR`.

## Máquina de estados de la consulta
```mermaid
stateDiagram-v2
  [*] --> ABIERTA: registrar
  ABIERTA --> EN_ANALISIS: sugerencia OK
  ABIERTA --> PENDIENTE_SUGERENCIA: IA timeout/caída (EX-03)
  ABIERTA --> REVISION_ANONIMIZACION: salida insegura (EX-08)
  PENDIENTE_SUGERENCIA --> EN_ANALISIS: reintento OK
  REVISION_ANONIMIZACION --> EN_ANALISIS: operador revisa
  EN_ANALISIS --> DERIVADA: derivar a Nivel 2
  PENDIENTE_SUGERENCIA --> DERIVADA
  DERIVADA --> EN_ANALISIS: retorno de Nivel 2
  EN_ANALISIS --> RESPONDIDA: registrar respuesta
  PENDIENTE_SUGERENCIA --> RESPONDIDA: resolución manual
  PENDIENTE_SUGERENCIA --> REVISION_ANONIMIZACION: edición con texto incompleto
  EN_ANALISIS --> REVISION_ANONIMIZACION: edición con texto incompleto / EX-08 al volver a pedir
  RESPONDIDA --> CERRADA: cerrar (confirmación)
  RESPONDIDA --> EN_ANALISIS: no se resolvió (con motivo)
  CERRADA --> [*]
```
**EX-08 desde `PENDIENTE_SUGERENCIA` no transiciona** (decisión de la desarrolladora, T-18): el diagrama no tiene esa arista y no se agrega. Si el reintento produce una salida insegura, la consulta queda en `PENDIENTE_SUGERENCIA`, la sugerencia se guarda sin texto y nada se muestra. Solo desde `ABIERTA` el EX-08 lleva a `REVISION_ANONIMIZACION`.

**Ajustes de la desarrolladora (2026-12-05, sin estados nuevos):**
- *Edición de la consulta* (`PATCH /consultas/{id}`, docs/05) en `ABIERTA`, `PENDIENTE_SUGERENCIA` o `EN_ANALISIS`. Si el texto nuevo queda con la anonimización incompleta, la consulta pasa a `REVISION_ANONIMIZACION` (por eso las aristas nuevas `PENDIENTE_SUGERENCIA → REVISION_ANONIMIZACION` y `EN_ANALISIS → REVISION_ANONIMIZACION`) y se destraba con la revisión de la entrada, como en el alta. Si cambian texto, fecha o módulo, las sugerencias `GENERADA`/`ACEPTADA` pasan a `DESCARTADA` y la consulta **no cambia de estado** (aprobado por la desarrolladora el 2026-12-05): no se agregó `EN_ANALISIS → ABIERTA`, porque el punto siguiente ya permite volver a pedir desde `EN_ANALISIS`.
- *Volver a pedir la sugerencia en `EN_ANALISIS`* cuando la anterior no sirvió (no hay, EX-01, EX-10 o `DESCARTADA`): no transiciona (salvo EX-08, que usa `EN_ANALISIS → REVISION_ANONIMIZACION`), pero sube `version`. La arista `PENDIENTE_SUGERENCIA → REVISION_ANONIMIZACION` la usa **solo** la edición: EX-08 desde `PENDIENTE_SUGERENCIA` sigue sin transicionar (ADR-016).

Implementar como diccionario `TRANSICIONES: dict[Estado, set[Estado]]` en `consultas/service.py`; toda transición inválida → HTTP 409.

**Disparadores de las transiciones de resolución (T-21, contrato en docs/05 "Resolución, derivación y cierre").** `REVISION_ANONIMIZACION → EN_ANALISIS`: el operador guarda una revisión segura de la sugerencia EX-08, **o** la descarta (el texto marcado se borra, `texto = NULL`, y no se libera), **o** —si el estado vino de la entrada incompleta— guarda una revisión segura del texto anonimizado de la consulta (`texto_anonimizado` reemplazado, `entidades_detectadas.completo = true` y `revisada_manualmente = true`). `EN_ANALISIS`/`PENDIENTE_SUGERENCIA → DERIVADA`: derivación a un área `AREA_NIVEL2`. `DERIVADA → EN_ANALISIS`: retorno de Nivel 2. `EN_ANALISIS → RESPONDIDA`: respuesta final con cualquier origen; `PENDIENTE_SUGERENCIA → RESPONDIDA`: solo origen `MANUAL`. `RESPONDIDA → CERRADA`: cierre (fija `fecha_cierre`). `RESPONDIDA → EN_ANALISIS` (2026-12-14, ADR-022): "No se resolvió", con motivo obligatorio; la respuesta queda descartada en el historial.

**Estado de la sugerencia (T-21):** `GENERADA → ACEPTADA` (aceptar, o responder con origen `ACEPTADA`); `GENERADA`/`ACEPTADA → CORREGIDA` (responder con origen `CORREGIDA`); `GENERADA`/`ACEPTADA → DESCARTADA` (descartar, o resolución `MANUAL`, que descarta las pendientes de la consulta; desde el 2026-12-05 también la edición de texto, fecha o módulo de la consulta, con `motivo_descarte = "Consulta modificada"`, y el re-pedido en `EN_ANALISIS`, que descarta la `GENERADA` que no sirvió con `motivo_descarte = "Reemplazada por una nueva sugerencia"`). Desde el 2026-12-14, "No se resolvió" descarta todas las sugerencias de la consulta, también la `CORREGIDA` (`motivo_descarte = "No resolvió el problema"`). `DESCARTADA` es final. Cada cambio usa `UPDATE ... WHERE estado IN (esperados)` (0 filas → 409).

**Marcas por origen (T-21):** `MANUAL` → `SIN_DOCUMENTACION`, `RESOLUCION_MANUAL` o `FUERA_DE_ALCANCE` (elegida, con motivo obligatorio); `NIVEL_2` → `RESOLUCION_NIVEL_2` (automática); `ACEPTADA`/`CORREGIDA` → ninguna, salvo `CONTROL_SUPERVISOR` automática si la sugerencia tuvo `BAJA_CONFIANZA` (EX-07). `respuestas_finales` no tiene versión anonimizada del texto: lo anonimizado vive en `conocimiento` (`pregunta_anonimizada`, `respuesta`), que se crea con origen `CORREGIDA`, `MANUAL` o `NIVEL_2` (docs/06).

**Estado del caso de conocimiento (T-23, `TRANSICIONES` en `conocimiento/service.py`):** `PROPUESTA → PENDIENTE_APROBACION`; `PENDIENTE_APROBACION → APROBADA` (aprobar: fija `aprobador_id` y `fecha_aprobacion`, encola `INDEXAR_CONOCIMIENTO`) o `→ RECHAZADA` (rechazar con `motivo_rechazo`, guardado **anonimizado**; si no queda completo → 422); `PENDIENTE_APROBACION`/`APROBADA → DADA_DE_BAJA` (automática, con `indexado = false`, cuando la respuesta que originó el caso no resolvió el problema; sin endpoint propio). `RECHAZADA` y `DADA_DE_BAJA` son finales. Fuera de la tabla → 409 `TRANSICION_INVALIDA`. Hoy los casos nacen directamente en `PENDIENTE_APROBACION` (`PROPUESTA` no se asigna). En un rechazo, `aprobador_id` y `fecha_aprobacion` guardan **quién y cuándo lo rechazó** (la columna identifica al revisor), así el `CHECK` de segregación también cubre el rechazo. `indexado = true` solo lo pone el worker, y solo si el caso sigue `APROBADA`; el recuperador exige `estado = 'APROBADA' AND indexado`.

## Tablas
```sql
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS btree_gist;
-- vector: la crea infra/db-init/01-extension-vector.sh en volúmenes nuevos y la migración
-- inicial de Alembic la repite (IF NOT EXISTS) como red de seguridad (ADR-008).
-- Nota: el orden de creación en Alembic debe respetar FKs
-- (conocimiento antes que fuentes_citadas; los enums antes que las tablas).

-- Catálogos genéricos: TIPO_CONSULTA, CATEGORIA, CANAL, AREA, TIPO_DOCUMENTO, MARCA_RESOLUCION, AREA_NIVEL2
CREATE TABLE catalogos (
  id smallserial PRIMARY KEY,
  tipo text NOT NULL, codigo text NOT NULL, nombre text NOT NULL,
  padre_id smallint REFERENCES catalogos(id), activo boolean NOT NULL DEFAULT true,
  UNIQUE (tipo, codigo)
);

CREATE TABLE parametros (clave text PRIMARY KEY, valor jsonb NOT NULL, descripcion text);
-- umbral_confianza=0.55, umbral_recuperacion=0.45, k_fragmentos=3 (ADR-003), k_conocimiento=2, ia_timeout_s=8.5

CREATE TABLE perfiles (id smallserial PRIMARY KEY, codigo text UNIQUE NOT NULL, nombre text NOT NULL, permisos jsonb NOT NULL DEFAULT '[]');
CREATE TABLE usuarios (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  id_login text UNIQUE NOT NULL, nombre text NOT NULL,
  perfil_id smallint NOT NULL REFERENCES perfiles(id), activo boolean NOT NULL DEFAULT true,
  ultimo_ingreso timestamptz
);

-- T-08 (migración 0004): revocación persistente de la cookie aima_session (docs/07).
CREATE TABLE sesiones (
  sid uuid PRIMARY KEY,                      -- UUIDv4 generado en cada login
  usuario_id uuid NOT NULL REFERENCES usuarios(id),
  creada_en timestamptz NOT NULL,
  revocada_en timestamptz,
  motivo_revocacion text CHECK (motivo_revocacion IS NULL OR motivo_revocacion IN
    ('LOGOUT','INACTIVO_INSTITUCIONAL','USUARIO_DESACTIVADO','PERFIL_INVALIDO')),
  CHECK ((revocada_en IS NULL) = (motivo_revocacion IS NULL))   -- revocación completa
);  -- sin columnas de trazabilidad (ver "Desvíos de implementación", j)
CREATE INDEX ix_sesiones_usuario_id ON sesiones (usuario_id);

CREATE TABLE modulos (id smallserial PRIMARY KEY, codigo text UNIQUE NOT NULL, nombre text NOT NULL, en_piloto boolean NOT NULL DEFAULT false, activo boolean DEFAULT true);
CREATE TABLE secciones (id smallserial PRIMARY KEY, modulo_id smallint NOT NULL REFERENCES modulos(id), nombre text NOT NULL, activo boolean DEFAULT true);

CREATE TABLE documentos (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  seccion_id smallint NOT NULL REFERENCES secciones(id),
  tipo_documento_id smallint NOT NULL REFERENCES catalogos(id),
  titulo text NOT NULL, responsable_id uuid REFERENCES usuarios(id),  -- T-12: toma el valor del creador
  activo boolean DEFAULT true
);

CREATE TABLE documento_versiones (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  documento_id uuid NOT NULL REFERENCES documentos(id),
  numero int NOT NULL,
  vigencia_desde date NOT NULL, vigencia_hasta date,              -- NULL = vigente sin fin
  formato text NOT NULL CHECK (formato IN ('pdf','jpg','png','csv','txt')),
  ruta_archivo text NOT NULL,                -- relativa a ARCHIVOS_DIR: {documento_id}/{version_id}.{ext}
  hash_sha256 char(64) NOT NULL UNIQUE,      -- global (docs/06: duplicado → rechazo)
  estado estado_version NOT NULL DEFAULT 'CARGADA',
  motivo_revision text, metadatos_ocr jsonb,
  UNIQUE (documento_id, numero),
  CHECK (vigencia_hasta IS NULL OR vigencia_hasta >= vigencia_desde),
  -- Sin solapamiento de vigencias del mismo documento:
  EXCLUDE USING gist (documento_id WITH =, daterange(vigencia_desde, vigencia_hasta, '[]') WITH &&)
);  -- requiere CREATE EXTENSION btree_gist;

CREATE TABLE fragmentos (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  version_id uuid NOT NULL REFERENCES documento_versiones(id),
  orden int NOT NULL, pagina int, titulo_seccion text,
  texto text NOT NULL,                       -- ya anonimizado
  texto_tsv tsvector GENERATED ALWAYS AS (to_tsvector('spanish', texto)) STORED,
  embedding vector(1024), modelo_embedding text,
  activo boolean NOT NULL DEFAULT true
);
CREATE INDEX ON fragmentos USING hnsw (embedding vector_cosine_ops);
CREATE INDEX ON fragmentos USING gin (texto_tsv);

CREATE TABLE consultas (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  numero bigint GENERATED BY DEFAULT AS IDENTITY UNIQUE,  -- equivalente a bigserial
  fecha_registro timestamptz NOT NULL DEFAULT now(),
  fecha_problema date NOT NULL CHECK (fecha_problema <= current_date),
  canal_id smallint NOT NULL REFERENCES catalogos(id),
  solicitante text NOT NULL, area_id smallint NOT NULL REFERENCES catalogos(id),
  asunto varchar(120),                       -- título corto, SOLO anonimizado (migración 0006); NULL en filas previas
  modulo_id smallint NOT NULL REFERENCES modulos(id),
  texto_original text NOT NULL,              -- sensible; nunca a la IA ni a logs
  texto_anonimizado text,
  entidades_detectadas jsonb,
  embedding vector(1024),
  tipo_sugerido_id smallint REFERENCES catalogos(id), categoria_sugerida_id smallint REFERENCES catalogos(id),
  tipo_final_id smallint REFERENCES catalogos(id),    categoria_final_id smallint REFERENCES catalogos(id),
  clasificacion_corregida_por uuid REFERENCES usuarios(id),
  estado estado_consulta NOT NULL DEFAULT 'ABIERTA',
  operador_id uuid NOT NULL REFERENCES usuarios(id),
  fecha_cierre timestamptz,
  version int NOT NULL DEFAULT 1             -- bloqueo optimista
);

CREATE TABLE sugerencias (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  consulta_id uuid NOT NULL REFERENCES consultas(id),
  texto text, confianza numeric(4,3),
  sin_informacion boolean NOT NULL DEFAULT false,
  version_modelo text, modelo_embedding text,
  anonimizacion_ok boolean NOT NULL,
  avisos jsonb NOT NULL DEFAULT '[]',        -- ["VERSION_NO_VIGENTE_A_LA_FECHA","CONFLICTO_FUENTES","BAJA_CONFIANZA"]
  tokens_entrada int, tokens_salida int, tiempo_ms int,
  estado estado_sugerencia NOT NULL DEFAULT 'GENERADA',
  motivo_descarte text
);

CREATE TABLE fuentes_citadas (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  sugerencia_id uuid NOT NULL REFERENCES sugerencias(id),
  fragmento_id uuid REFERENCES fragmentos(id),
  conocimiento_id uuid REFERENCES conocimiento(id),
  ref varchar(8),  -- T-19 (migración 0005): F1.. / C1.. del prompt; NULL en filas previas. CHECK ref ~ '^[FC][0-9]+$'
  relevancia numeric(4,3), citada_por_modelo boolean NOT NULL DEFAULT false,
  CHECK ((fragmento_id IS NULL) <> (conocimiento_id IS NULL))
);

CREATE TABLE respuestas_finales (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  consulta_id uuid NOT NULL REFERENCES consultas(id),
  sugerencia_id uuid REFERENCES sugerencias(id),
  texto text NOT NULL, origen origen_respuesta NOT NULL,
  marca_id smallint REFERENCES catalogos(id), motivo text,
  operador_id uuid NOT NULL REFERENCES usuarios(id), fecha_envio timestamptz NOT NULL DEFAULT now(),
  -- "No se resolvió" (migración 0007): la respuesta no se borra, queda en el historial
  descartada_en timestamptz, descartada_por uuid REFERENCES usuarios(id), motivo_descarte text
);
-- Una sola respuesta vigente por consulta
CREATE UNIQUE INDEX uq_respuestas_finales_vigente ON respuestas_finales (consulta_id) WHERE descartada_en IS NULL;

CREATE TABLE derivaciones (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  consulta_id uuid NOT NULL REFERENCES consultas(id),
  area_destino_id smallint NOT NULL REFERENCES catalogos(id),
  motivo text NOT NULL, fecha_envio timestamptz NOT NULL DEFAULT now(),
  fecha_retorno timestamptz, respuesta_nivel_2 text, observacion text
);

CREATE TABLE controles_posteriores (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  respuesta_id uuid UNIQUE NOT NULL REFERENCES respuestas_finales(id),
  supervisor_id uuid REFERENCES usuarios(id),
  resultado text CHECK (resultado IN ('CORRECTA','CORREGIDA')), observacion text, fecha timestamptz
);

CREATE TABLE conocimiento (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  respuesta_id uuid UNIQUE NOT NULL REFERENCES respuestas_finales(id),
  modulo_id smallint NOT NULL REFERENCES modulos(id),
  pregunta_anonimizada text NOT NULL, respuesta text NOT NULL,
  autor_id uuid NOT NULL REFERENCES usuarios(id),
  estado estado_conocimiento NOT NULL DEFAULT 'PENDIENTE_APROBACION',
  aprobador_id uuid REFERENCES usuarios(id), fecha_aprobacion timestamptz, motivo_rechazo text,
  vigencia_desde date, vigencia_hasta date,  -- heredadas del documento fuente, si lo hay
  embedding vector(1024), modelo_embedding text, indexado boolean NOT NULL DEFAULT false,
  CHECK (aprobador_id IS NULL OR aprobador_id <> autor_id)   -- segregación de funciones
);
CREATE INDEX ON conocimiento USING hnsw (embedding vector_cosine_ops);

CREATE TABLE auditoria (
  id bigserial PRIMARY KEY,
  usuario_id uuid, fecha_hora timestamptz NOT NULL DEFAULT now(), ip inet,
  accion text NOT NULL, entidad text, entidad_id text,
  valor_anterior jsonb, valor_nuevo jsonb
);  -- sin columnas de trazabilidad; solo inserción: REVOKE + triggers (ver "Desvíos de implementación")

CREATE TABLE trabajos (
  id bigserial PRIMARY KEY, tipo text NOT NULL CHECK (tipo IN ('INGESTA_DOCUMENTO','INDEXAR_CONOCIMIENTO','DEPURACION')),
  ref_id uuid NOT NULL, estado estado_trabajo NOT NULL DEFAULT 'PENDIENTE',
  intentos int NOT NULL DEFAULT 0, ultimo_error text, disponible_desde timestamptz NOT NULL DEFAULT now()
);
-- Diferidas (post-MVP): retenciones, depuraciones.
```

## Índices
Creados por la migración inicial (`0001`):
- `ix_fragmentos_embedding_hnsw`: `fragmentos USING hnsw (embedding vector_cosine_ops)`.
- `ix_fragmentos_texto_tsv_gin`: `fragmentos USING gin (texto_tsv)`.
- `ix_conocimiento_embedding_hnsw`: `conocimiento USING hnsw (embedding vector_cosine_ops)`.
- Los implícitos de PK y `UNIQUE`.

**Pendientes** (se crean en la migración de la tarea que introduce la consulta que los usa):
| Índice | Tarea |
|---|---|
| `trabajos (disponible_desde) WHERE estado = 'PENDIENTE'` (parcial, para el `SKIP LOCKED` del worker) | T-13: creado por la migración `0002` (`ix_trabajos_disponible_desde_pendientes`) |
| `fragmentos (version_id)` | T-17: creado por la migración `0003` (`ix_fragmentos_version_id`) |
| `sesiones (usuario_id)` | T-08: creado por la migración `0004` (`ix_sesiones_usuario_id`). Lo usa la revocación de todas las sesiones de un usuario |
| `sugerencias (consulta_id)` | T-16 / T-18 |
| `fuentes_citadas (sugerencia_id)` | T-16 / T-18 |
| `derivaciones (consulta_id)` | T-16 / T-18 |
| `consultas (operador_id, estado)` | T-16 / T-18 |

## Desvíos de implementación (T-06, 2026-12-03)
Lo que implementa `backend/alembic/versions/20261203_0001_esquema_inicial.py` y los modelos de `backend/app/modules/*/models.py` respecto del borrador original de este documento. El SQL de arriba ya está ajustado.

| # | Punto | Implementación | Motivo / consecuencia |
|---|---|---|---|
| a | `documento_versiones.hash_sha256` | `UNIQUE (hash_sha256)` **global** (`uq_documento_versiones_hash_sha256`). | docs/06: SHA-256 duplicado → rechazo. Consecuencia: no se puede volver a subir el mismo archivo en ningún documento, ni siquiera si la versión previa está `ARCHIVADA`. **T-12:** el servicio verifica el hash duplicado (`ARCHIVO_DUPLICADO`) y el solapamiento de vigencias (`VIGENCIA_SOLAPADA`) **antes** del `INSERT`, con el documento bloqueado (`FOR UPDATE`). Si igual salta `23505` o `23P01` por una carrera, responde 409 genérico `CONFLICTO_CONCURRENTE` (no deduce el motivo por el SQLSTATE). |
| b | Trazabilidad en `auditoria` | `auditoria` **no** lleva `creado_en/creado_por/modificado_en/modificado_por`. | Ya tiene `usuario_id` y `fecha_hora`, y sus filas son inmutables (no hay "modificado"). |
| c | Solo inserción en `auditoria` | `REVOKE UPDATE, DELETE, TRUNCATE ON auditoria` a `aima_app` (si el rol existe) y a `PUBLIC`, más los triggers `trg_auditoria_sin_update_delete` (`BEFORE UPDATE OR DELETE`, por fila) y `trg_auditoria_sin_truncate` (`BEFORE TRUNCATE`, por sentencia), ambos con la función `auditoria_solo_insercion()`, que lanza SQLSTATE `42501` (`insufficient_privilege`). | El borrador solo pedía `REVOKE UPDATE, DELETE`. Se agrega `TRUNCATE` y los triggers porque hoy `aima_app` es superusuario y dueño de las tablas (ADR-008): el `REVOKE` no lo alcanza, la garantía efectiva la dan los triggers. Limitación: un dueño/superusuario podría deshabilitar los triggers; se resuelve con el rol migrador separado (pendiente post-MVP, ADR-008). |
| d | `consultas.numero` | `bigint GENERATED BY DEFAULT AS IDENTITY` + `UNIQUE`. | Equivalente a `bigserial` (forma estándar SQL recomendada en PostgreSQL ≥ 10). Sigue siendo solo visual; la URL usa el UUID. |
| e | `creado_por` / `modificado_por` | `uuid` **sin FK** a `usuarios`. | También los escriben el worker y el seed (sin usuario humano) y una FK generaría autorreferencia en `usuarios`. Las FK de dominio (`operador_id`, `autor_id`, `aprobador_id`, etc.) sí existen. |
| f | Extensiones | La migración ejecuta `CREATE EXTENSION IF NOT EXISTS` para `vector`, `pgcrypto` y `btree_gist` (ADR-008). El `downgrade` **no** las elimina. | Son compartidas e idempotentes (`vector` también la crea `infra/db-init`). |
| g | Índices | Ver sección "Índices": solo HNSW y GIN en `0001`; el resto, pendiente por tarea. | Se crean junto con la consulta que los necesita. |
| h | Zona horaria de `fecha_problema` | El `CHECK (fecha_problema <= CURRENT_DATE)` depende del `TimeZone` de la sesión. | **Pendiente (devops / T-16):** fijar `America/Argentina/Buenos_Aires` como zona de la base (`ALTER DATABASE ... SET timezone`) y en la validación de la app comparar objetos `date` calculados con `zoneinfo` en esa zona, para que app y base coincidan alrededor de la medianoche. Hoy no está fijado. |
| i | Detalle de auditoría (T-09) | No existe columna `detalle` en `auditoria`. `app/modules/auditoria/service.py` guarda el `detalle` del evento en `valor_nuevo` y, opcionalmente, el estado previo en `valor_anterior`. Ambos pasan por `validar_detalle`: dict plano con claves de lista blanca y solo valores tipo código (IDs, códigos de estado o catálogo), sin datos personales. | Evita sumar una columna y reutiliza el JSONB existente. Si el detalle no cumple la regla, el servicio lanza `AuditoriaInvalida` (error de programación, no se audita texto libre). |
| j | Tabla `sesiones` (T-08, migración `0004`) | Tabla nueva del módulo `seguridad`, no prevista en el borrador. Constraints `ck_sesiones_motivo_revocacion` (motivo en `LOGOUT`, `INACTIVO_INSTITUCIONAL`, `USUARIO_DESACTIVADO`, `PERFIL_INVALIDO`) y `ck_sesiones_revocacion_completa` (`revocada_en` y `motivo_revocacion` van juntos: los dos nulos o los dos con valor). **No** lleva `creado_en/creado_por/modificado_en/modificado_por`. | Decisión de la desarrolladora: la revocación de sesiones tiene que sobrevivir a reinicios (docs/07). `creada_en` y `revocada_en` cumplen la función de trazabilidad, y el único cambio posible de una fila es su revocación. La inactividad no se guarda acá: la controla la marca firmada de la cookie. **Pendiente:** depurar las sesiones viejas (hoy la tabla solo crece; tarea posterior, p. ej. junto con la depuración del worker). |

## Reglas de integridad clave
- **Vigencia sin solapamiento** por documento: constraint `EXCLUDE` (CP-08). Al cargar versión nueva sin `vigencia_hasta` explícita, el servicio cierra la versión abierta anterior (si empieza antes) en `nueva.vigencia_desde - 1 día` dentro de la misma transacción; solo cambia la fecha, no el estado. Una versión `ARCHIVADA` sigue ocupando su vigencia (ADR-009).
- **Autor ≠ aprobador**: `CHECK` en BD + validación en servicio (403 `SEGREGACION_FUNCIONES` + auditoría `ACCESO_DENEGADO` con `motivo_codigo=AUTOR_IGUAL_APROBADOR`, CP-10). Aplica a aprobar **y** rechazar, y también a quien redactó la respuesta de origen (T-23).
- **Fuente citada** apunta a fragmento **o** a conocimiento, nunca a ambos.
- **Aprobación concurrente**: `UPDATE ... WHERE id=:id AND estado='PENDIENTE_APROBACION'`; si 0 filas → 409 `CONFLICTO_CONCURRENTE` (T-23). `conocimiento` no tiene columna `version`: no hay `version_esperada`.
- `texto_original` nunca se serializa en schemas de salida para perfiles distintos de OPERADOR y SUPERVISOR (mesa compartida, docs/07).

## Seed inicial (sintético)
Lo carga `backend/app/scripts/seed.py` (T-07), idempotente y en una sola transacción. El seed establece **valores iniciales** y no revierte cambios administrativos posteriores (`activo`, `en_piloto`, perfil de un usuario): en filas existentes solo actualiza los nombres visibles.

- Módulos: `SIA` (en_piloto), `FAR` (Farmacia), `PRE` (Prestadores) — los dos últimos para probar EX-10.
- Secciones SIA: Autorizaciones, Internación domiciliaria, Afiliaciones, Facturación, Errores del sistema.
- Tipos de consulta (`TIPO_CONSULTA`, seed sintético (T-07); **propuesta, pendiente de validar**):

  | Código | Nombre visible |
  |---|---|
  | `USO_SISTEMA` | Uso del sistema |
  | `CIRCUITO_ADMINISTRATIVO` | Circuito administrativo |
  | `ERROR` | Error |
  | `NORMATIVA` | Normativa |

- Categorías (`CATEGORIA`, seed sintético (T-07)):

  | Código | Nombre visible |
  |---|---|
  | `AUTORIZACIONES` | Autorizaciones |
  | `INTERNACION` | Internación |
  | `AFILIACION` | Afiliación |
  | `FACTURACION` | Facturación |
  | `ACCESO_PERMISOS` | Acceso/permisos |
  | `OTROS` | Otros |

- Canales (`CANAL`, seed sintético (T-07)):

  | Código | Nombre visible |
  |---|---|
  | `TELEFONO` | Teléfono |
  | `CORREO` | Correo |
  | `TICKET` | Ticket |
  | `PRESENCIAL` | Presencial |

- Áreas de Nivel 2 (`AREA_NIVEL2`, destino de una derivación; seed sintético (T-07)):

  | Código | Nombre visible |
  |---|---|
  | `SISTEMAS` | Área de Sistemas |
  | `REFERENTE_FUNCIONAL_SIA` | Referente Funcional SIA |

- Marcas de resolución (`MARCA_RESOLUCION`, códigos fijos, no son estados; seed sintético (T-07)):

  | Código | Nombre visible |
  |---|---|
  | `SIN_DOCUMENTACION` | Sin documentación |
  | `RESOLUCION_MANUAL` | Resolución manual |
  | `RESOLUCION_NIVEL_2` | Resolución de Nivel 2 |
  | `FUERA_DE_ALCANCE` | Fuera de alcance |
  | `CONTROL_SUPERVISOR` | Control de supervisor |

- Perfiles (`perfiles`, seed sintético (T-07)):

  | Código | Nombre visible |
  |---|---|
  | `OPERADOR` | Operador |
  | `SUPERVISOR` | Supervisor |
  | `REFERENTE` | Referente |
  | `ADMIN` | Administrador |
  | `AUDITOR` | Auditor |

  `perfiles.permisos` es una columna reservada, **no usada en el MVP**: el RBAC se resuelve por código de perfil con `require_perfil` (docs/07).

- Tipos de documento (`TIPO_DOCUMENTO`, aprobado 2026-12-03):

  | Código | Nombre visible |
  |---|---|
  | `MANUAL_USUARIO` | Manual de usuario |
  | `RESOLUCION` | Resolución |
  | `NORMATIVA` | Normativa |
  | `GUIA_USO` | Guía de uso |
  | `MEMORANDUM` | Memorándum |
  | `OTROS` | Otros documentos |

- Áreas del solicitante (`AREA`, aprobado 2026-12-03; distinto de `AREA_NIVEL2`, que es el destino de una derivación):

  | Código | Nombre visible |
  |---|---|
  | `FILIALES` | Filiales |
  | `CASA_CENTRAL` | Casa central |
  | `PRESTADORES` | Prestadores |
  | `AFILIADOS` | Afiliados |
  | `GERENCIAS` | Gerencias |

- Usuarios: `operador1`, `operador2`, `supervisor1`, `referente1`, `admin1`, `auditor1`.
