# 04 · Modelo de datos

PostgreSQL 16 + extensiones `vector` (pgvector) y `pgcrypto`. Todas las tablas tienen `creado_en`, `creado_por`, `modificado_en`, `modificado_por` (omitidos abajo). PK `uuid` salvo catálogos (`smallint`).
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
  RESPONDIDA --> CERRADA: cerrar (confirmación)
  CERRADA --> [*]
```
Implementar como diccionario `TRANSICIONES: dict[Estado, set[Estado]]` en `consultas/service.py`; toda transición inválida → HTTP 409.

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
-- umbral_confianza=0.55, umbral_recuperacion=0.45, k_fragmentos=4, k_conocimiento=2, ia_timeout_s=8.5

CREATE TABLE perfiles (id smallserial PRIMARY KEY, codigo text UNIQUE NOT NULL, nombre text NOT NULL, permisos jsonb NOT NULL DEFAULT '[]');
CREATE TABLE usuarios (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  id_login text UNIQUE NOT NULL, nombre text NOT NULL,
  perfil_id smallint NOT NULL REFERENCES perfiles(id), activo boolean NOT NULL DEFAULT true,
  ultimo_ingreso timestamptz
);

CREATE TABLE modulos (id smallserial PRIMARY KEY, codigo text UNIQUE NOT NULL, nombre text NOT NULL, en_piloto boolean NOT NULL DEFAULT false, activo boolean DEFAULT true);
CREATE TABLE secciones (id smallserial PRIMARY KEY, modulo_id smallint NOT NULL REFERENCES modulos(id), nombre text NOT NULL, activo boolean DEFAULT true);

CREATE TABLE documentos (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  seccion_id smallint NOT NULL REFERENCES secciones(id),
  tipo_documento_id smallint NOT NULL REFERENCES catalogos(id),
  titulo text NOT NULL, responsable_id uuid REFERENCES usuarios(id), activo boolean DEFAULT true
);

CREATE TABLE documento_versiones (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  documento_id uuid NOT NULL REFERENCES documentos(id),
  numero int NOT NULL,
  vigencia_desde date NOT NULL, vigencia_hasta date,              -- NULL = vigente sin fin
  formato text NOT NULL CHECK (formato IN ('pdf','jpg','png','csv','txt')),
  ruta_archivo text NOT NULL, hash_sha256 char(64) NOT NULL,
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
  numero bigserial UNIQUE,
  fecha_registro timestamptz NOT NULL DEFAULT now(),
  fecha_problema date NOT NULL CHECK (fecha_problema <= current_date),
  canal_id smallint NOT NULL REFERENCES catalogos(id),
  solicitante text NOT NULL, area_id smallint NOT NULL REFERENCES catalogos(id),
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
  relevancia numeric(4,3), citada_por_modelo boolean NOT NULL DEFAULT false,
  CHECK ((fragmento_id IS NULL) <> (conocimiento_id IS NULL))
);

CREATE TABLE respuestas_finales (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  consulta_id uuid UNIQUE NOT NULL REFERENCES consultas(id),
  sugerencia_id uuid REFERENCES sugerencias(id),
  texto text NOT NULL, origen origen_respuesta NOT NULL,
  marca_id smallint REFERENCES catalogos(id), motivo text,
  operador_id uuid NOT NULL REFERENCES usuarios(id), fecha_envio timestamptz NOT NULL DEFAULT now()
);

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
);  -- REVOKE UPDATE, DELETE ON auditoria FROM aima_app;

CREATE TABLE trabajos (
  id bigserial PRIMARY KEY, tipo text NOT NULL CHECK (tipo IN ('INGESTA_DOCUMENTO','INDEXAR_CONOCIMIENTO','DEPURACION')),
  ref_id uuid NOT NULL, estado estado_trabajo NOT NULL DEFAULT 'PENDIENTE',
  intentos int NOT NULL DEFAULT 0, ultimo_error text, disponible_desde timestamptz NOT NULL DEFAULT now()
);
-- Diferidas (post-MVP): retenciones, depuraciones.
```

## Reglas de integridad clave
- **Vigencia sin solapamiento** por documento: constraint `EXCLUDE` (CP-08). Al cargar versión nueva sin `vigencia_hasta` explícita, el servicio cierra la anterior en `nueva.vigencia_desde - 1 día` dentro de la misma transacción.
- **Autor ≠ aprobador**: `CHECK` en BD + validación en servicio (403 + auditoría, CP-10).
- **Fuente citada** apunta a fragmento **o** a conocimiento, nunca a ambos.
- **Aprobación concurrente**: `UPDATE ... WHERE id=:id AND estado='PENDIENTE_APROBACION'`; si 0 filas → 409.
- `texto_original` nunca se serializa en schemas de salida para perfiles distintos de OPERADOR dueño y SUPERVISOR.

## Seed inicial (sintético)
- Módulos: `SIA` (en_piloto), `FAR` (Farmacia), `PRE` (Prestadores) — los dos últimos para probar EX-10.
- Secciones SIA: Autorizaciones, Internación domiciliaria, Afiliaciones, Facturación, Errores del sistema.
- Tipos de consulta (propuesta, pendiente de validar): Uso del sistema, Circuito administrativo, Error, Normativa.
- Categorías: Autorizaciones, Internación, Afiliación, Facturación, Acceso/permisos, Otros.
- Canales: Teléfono, Correo, Ticket, Presencial. Áreas Nivel 2: Área de Sistemas, Referente Funcional SIA.
- Usuarios: `operador1`, `operador2`, `supervisor1`, `referente1`, `admin1`, `auditor1`.
