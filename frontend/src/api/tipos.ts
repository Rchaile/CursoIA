/** Tipos compartidos del contrato de la API (docs/05-api.md, docs/04-modelo-datos.md). */

/** Formato único de error del backend (docs/05). */
export interface CuerpoErrorApi {
  error: {
    codigo: string;
    mensaje: string;
    campo?: string | null;
  };
}

/** Códigos de perfil (tabla `perfiles`, docs/04 y `service.PERFILES_VALIDOS` del backend). */
export type CodigoPerfil = "OPERADOR" | "SUPERVISOR" | "REFERENTE" | "ADMIN" | "AUDITOR";

/** Enum `estado_consulta` (docs/04). No inventar estados nuevos. */
export type EstadoConsulta =
  | "ABIERTA"
  | "PENDIENTE_SUGERENCIA"
  | "EN_ANALISIS"
  | "REVISION_ANONIMIZACION"
  | "DERIVADA"
  | "RESPONDIDA"
  | "CERRADA";

/** Clave de cada entrada del menú lateral (`ClaveMenu` de `app/modules/seguridad/schemas.py`). */
export type ClaveMenu = "consultas" | "nueva_consulta" | "aprobaciones" | "documentos" | "tablero" | "auditoria";

/** Cuerpo de `POST /sesion` (docs/05: 1–100 y 1–256 caracteres, sin campos extra). */
export interface Credenciales {
  usuario: string;
  password: string;
}

/** Respuesta de `POST /sesion` y `GET /sesion/yo` (`SesionYo` de `app/modules/seguridad/schemas.py`). */
export interface SesionYo {
  usuario: {
    /** UUIDv4. */
    id: string;
    nombre: string;
    login: string;
  };
  perfil: {
    codigo: CodigoPerfil;
    nombre: string;
  };
  /** Menú permitido por el backend. El frontend solo lo dibuja: ocultar no reemplaza el control del backend. */
  menu: ClaveMenu[];
  /** Contadores de pendientes por entrada de menú (heurística 1 de Nielsen). Vacío hasta T-16. */
  pendientes: Partial<Record<ClaveMenu, number>>;
}

/* ---------------------------------------------------------------- Catálogos (T-19) */

/**
 * Tipos de catálogo (`GET /catalogos/{tipo}` → `[{id, codigo, nombre}]`). Pantallas 1 a 4 y, desde T-14,
 * `tipo_documento` y `seccion` (pantalla 7; `seccion` suma `modulo_id`).
 */
export type TipoCatalogo = "canal" | "area" | "modulo" | "marca" | "area_nivel2" | "tipo_documento" | "seccion";

export interface ItemCatalogo {
  id: number;
  codigo: string;
  nombre: string;
  /** Solo en `seccion`: módulo al que pertenece. */
  modulo_id?: number | null;
}

/* ---------------------------------------------------------------- Tablero y auditoría (T-27, docs/05) */

export interface CantidadIndicador {
  cantidad: number;
  /** `null` si no hay sobre qué calcularlo. */
  porcentaje: number | null;
}

export interface Indicadores {
  total: number;
  por_estado: Partial<Record<EstadoConsulta, number>>;
  respondidas: number;
  por_origen: Partial<Record<"ACEPTADA" | "CORREGIDA" | "MANUAL" | "NIVEL_2", number>>;
  minutos_medios_respuesta: number | null;
  aceptadas: CantidadIndicador;
  derivadas: CantidadIndicador;
  /** Con al menos una respuesta que no resolvió el problema. */
  reabiertas: CantidadIndicador;
}

export interface Faltante {
  consulta_id: string;
  numero: number;
  asunto: string | null;
  estado: EstadoConsulta;
  motivo: "SIN_DOCUMENTACION" | "BAJA_CONFIANZA";
  fecha: string;
}

export interface Faltantes {
  total: number;
  items: Faltante[];
}

export interface RegistroAuditoria {
  id: number;
  usuario_id: string | null;
  /** `null`: acción del sistema (o usuario sin nombre). */
  usuario_nombre: string | null;
  fecha_hora: string;
  ip: string | null;
  accion: string;
  entidad: string | null;
  entidad_id: string | null;
  valor_anterior: Record<string, unknown> | null;
  valor_nuevo: Record<string, unknown> | null;
}

export interface UsuarioAuditoria {
  id: string;
  nombre: string;
}

/* ---------------------------------------------------------------- Consultas (T-16, docs/05) */

/** Cuerpo de `POST /consultas` (`ConsultaCrear`). */
export interface ConsultaCrear {
  /** 3–120 caracteres (code points) después de trim; sin datos personales. */
  asunto: string;
  /** AAAA-MM-DD, no posterior a hoy (hora de Argentina). */
  fecha_problema: string;
  canal_id: number;
  area_id: number;
  modulo_id: number;
  /** 1–200 caracteres. */
  solicitante: string;
  /** 1–10000 caracteres. */
  texto: string;
}

/** Fila de la bandeja (`ConsultaResumen`): sin textos de la consulta. */
export interface ConsultaResumen {
  id: string;
  numero: number;
  /** Anonimizado; `null` en consultas anteriores al campo. */
  asunto: string | null;
  /** ISO 8601 con zona. */
  fecha_registro: string;
  /** AAAA-MM-DD. */
  fecha_problema: string;
  canal_id: number;
  canal_codigo: string | null;
  solicitante: string;
  estado: EstadoConsulta;
  marca_codigo: string | null;
  operador_id: string;
  /** Ya volvió una derivación: hay una respuesta de Nivel 2 para usar. */
  con_retorno_nivel2?: boolean;
}

export interface Pagina<T> {
  items: T[];
  total: number;
  pagina: number;
  tamano: number;
}

/** Filtros de `GET /consultas` (`desde`/`hasta` filtran por fecha de registro). */
export interface FiltrosBandeja {
  estado?: EstadoConsulta;
  canal?: number;
  desde?: string;
  hasta?: string;
  pagina?: number;
  tamano?: number;
}

export interface AnonimizacionEntrada {
  completa: boolean;
  entidades: string[];
  cantidades: Record<string, number>;
  motivos: string[];
  /**
   * La entrada se revisó a mano (`PATCH /consultas/{id}/anonimizacion`): la consulta sigue sin IA (docs/05).
   * Se pierde al editar el texto. Opcional solo por compatibilidad con un backend anterior al ajuste 2026-12-05.
   */
  revisada_manualmente?: boolean;
}

export type OrigenRespuesta = "ACEPTADA" | "CORREGIDA" | "MANUAL" | "NIVEL_2";

export interface RespuestaDetalle {
  id: string;
  sugerencia_id: string | null;
  texto: string;
  origen: OrigenRespuesta;
  marca_codigo: string | null;
  motivo: string | null;
  operador_id: string;
  fecha_envio: string;
  /** T-21: estado del caso de conocimiento propuesto (`PENDIENTE_APROBACION`…); `null` si no se propuso. */
  conocimiento_estado?: string | null;
}

/** Respuesta que no resolvió el problema ("No se resolvió"). */
export interface RespuestaDescartada extends RespuestaDetalle {
  motivo_descarte: string;
  descartada_por: string;
  descartada_en: string;
}

export interface DerivacionDetalle {
  id: string;
  area_destino_id: number;
  /** T-21: código del ítem de `area_nivel2`. */
  area_destino_codigo?: string | null;
  motivo: string;
  fecha_envio: string;
  fecha_retorno: string | null;
  respuesta_nivel_2: string | null;
  observacion: string | null;
}

/** Enum `estado_sugerencia` (docs/04). */
export type EstadoSugerencia = "GENERADA" | "ACEPTADA" | "CORREGIDA" | "DESCARTADA";

/** Fuente guardada de una sugerencia, tal como la devuelve `GET /consultas/{id}`. */
export interface FuenteCitadaDetalle {
  /** F1, C1… como se envió en el prompt. */
  ref?: string | null;
  tipo: "FRAGMENTO" | "CONOCIMIENTO";
  /** Número visual de la consulta que originó el caso (solo fuentes CONOCIMIENTO). */
  consulta_origen_numero?: number | null;
  fragmento_id: string | null;
  conocimiento_id: string | null;
  relevancia: number | null;
  citada_por_modelo: boolean;
  documento?: string | null;
  version?: number | null;
  version_id?: string | null;
  vigencia_desde?: string | null;
  vigencia_hasta?: string | null;
  seccion?: string | null;
  version_actual?: number | null;
  vigente_a_la_fecha?: boolean | null;
}

export interface SugerenciaDetalle {
  id: string;
  creado_en: string;
  texto: string | null;
  sin_informacion: boolean;
  confianza: number | null;
  requiere_confirmacion: boolean;
  anonimizacion_ok: boolean;
  avisos: string[];
  estado: EstadoSugerencia;
  version_modelo: string | null;
  fuentes: FuenteCitadaDetalle[];
}

/** `GET /consultas/{id}` y 201 de `POST /consultas` (`ConsultaDetalle`). */
export interface ConsultaDetalle {
  id: string;
  numero: number;
  /** Anonimizado; puede traer marcadores como `<DNI>`. `null` en consultas viejas. */
  asunto: string | null;
  fecha_registro: string;
  fecha_problema: string;
  canal_id: number;
  canal_codigo: string | null;
  area_id: number;
  area_codigo: string | null;
  modulo_id: number;
  modulo_codigo: string | null;
  solicitante: string;
  texto_original: string;
  texto_anonimizado: string | null;
  anonimizacion: AnonimizacionEntrada;
  estado: EstadoConsulta;
  operador_id: string;
  fecha_cierre: string | null;
  version: number;
  derivaciones: DerivacionDetalle[];
  respuesta: RespuestaDetalle | null;
  /** Las que no resolvieron, de la más reciente a la más antigua. */
  respuestas_descartadas?: RespuestaDescartada[];
  /** Más reciente primero. */
  sugerencias: SugerenciaDetalle[];
}

/**
 * Cuerpo de `PATCH /consultas/{id}` (ajuste 2026-12-05, docs/05): solo los campos que cambian (un `null`
 * explícito da 422) y siempre `version_esperada`. Mismas reglas de formato que `ConsultaCrear`.
 */
export interface ConsultaModificar {
  asunto?: string;
  texto?: string;
  fecha_problema?: string;
  modulo_id?: number;
  canal_id?: number;
  area_id?: number;
  solicitante?: string;
  version_esperada: number;
}

/* ---------------------------------------------------------------- Sugerencias (T-18, contrato central) */

/** Avisos posibles de `SugerenciaRespuesta.avisos` (docs/05). */
export type AvisoSugerencia =
  | "IA_NO_DISPONIBLE"
  | "FUERA_DE_ALCANCE"
  | "BAJA_CONFIANZA"
  | "CONFLICTO_FUENTES"
  | "VERSION_NO_VIGENTE_A_LA_FECHA";

export interface FuenteSugerencia {
  /** F1, F2… (fragmentos) o C1, C2… (casos aprobados). */
  ref: string;
  tipo: "FRAGMENTO" | "CONOCIMIENTO";
  documento?: string | null;
  seccion?: string | null;
  version?: number | null;
  /** "AAAA-MM-DD/AAAA-MM-DD"; el hasta puede faltar si la versión sigue abierta. */
  vigencia?: string | null;
  version_actual?: number | null;
  version_id?: string | null;
  vigente_a_la_fecha?: boolean | null;
  consulta_origen_numero?: number | null;
}

/** Salida 200 de `POST /consultas/{id}/sugerencias` (`SugerenciaRespuesta`). */
export interface SugerenciaRespuesta {
  sugerencia_id: string | null;
  estado_consulta: EstadoConsulta;
  texto_sugerido: string | null;
  sin_informacion: boolean;
  confianza: number | null;
  requiere_confirmacion: boolean;
  anonimizacion: { ok: boolean; entidades: string[] };
  avisos: string[];
  fuentes: FuenteSugerencia[];
  similares: Record<string, unknown>[];
  clasificacion_sugerida: Record<string, string> | null;
  modelo: string | null;
  tokens: { entrada: number; salida: number } | null;
  tiempo_procesamiento_ms: number;
}

/* ---------------------------------------------------------------- Resolución (T-21, docs/05) */
/* Cuerpos de los endpoints de resolución (`backend/app/modules/consultas/schemas.py`). Todos responden
   `ConsultaDetalle`. `version_esperada` = `version` del detalle que tiene la pantalla (bloqueo optimista). */

export interface AccionSugerenciaCuerpo {
  accion: "ACEPTAR" | "DESCARTAR";
  /** 1–2000; solo con DESCARTAR. */
  motivo?: string;
  version_esperada?: number;
}

export interface RevisionAnonimizacionCuerpo {
  /** 1–10000, sin marcas ⟦ ⟧. */
  texto_revisado: string;
  version_esperada?: number;
}

export interface DerivacionCrear {
  area_destino_id: number;
  /** 1–2000. */
  motivo: string;
  version_esperada?: number;
}

export interface RetornoNivel2 {
  /** 1–10000. */
  respuesta_nivel_2: string;
  /** 1–2000. */
  observacion?: string;
  version_esperada?: number;
}

export interface RespuestaCrear {
  /** 1–10000. */
  texto: string;
  origen: OrigenRespuesta;
  sugerencia_id?: string;
  marca_codigo?: string;
  /** 1–2000; obligatorio con MANUAL. */
  motivo?: string;
  confirmo_baja_confianza?: boolean;
  version_esperada?: number;
}

/** `POST /consultas/{id}/reapertura`. */
export interface Reapertura {
  motivo: string;
  version_esperada?: number;
}

export interface CierreConsulta {
  version_esperada?: number;
}

/* ---------------------------------------------------------------- Documentación (T-12 / T-14, docs/05) */
/* `backend/app/modules/documentacion/schemas.py`. Fechas AAAA-MM-DD; `creado_en` ISO con zona. */

/** Enum `estado_version` (docs/04). `VIGENCIA_CERRADA` existe pero no se usa (ADR-009). */
export type EstadoVersion = "CARGADA" | "PROCESANDO" | "INDEXADA" | "PARA_REVISION" | "VIGENCIA_CERRADA" | "ARCHIVADA";

/** Cuerpo de `POST /documentos` (`DocumentoCrear`). */
export interface DocumentoCrear {
  seccion_id: number;
  tipo_documento_id: number;
  /** 1–200 caracteres (code points) después de trim. */
  titulo: string;
}

/** 201 de `POST /documentos` (`DocumentoCreado`). */
export interface DocumentoCreado {
  id: string;
  seccion_id: number;
  tipo_documento_id: number;
  titulo: string;
  activo: boolean | null;
}

/** Versión en los listados (`VersionResumen`). Nunca trae la ruta del archivo. */
export interface VersionResumen {
  id: string;
  documento_id: string;
  numero: number;
  vigencia_desde: string;
  /** `null` = sigue vigente (sin fecha de fin). */
  vigencia_hasta: string | null;
  formato: string;
  hash_sha256: string;
  estado: EstadoVersion;
  /** Texto para la pantalla que escribe el worker (EX-09); `null` salvo en `PARA_REVISION`. */
  motivo_revision: string | null;
  creado_en: string;
}

/** 201 de `POST /documentos/{id}/versiones` (`VersionCargada`). */
export interface VersionCargada {
  id: string;
  documento_id: string;
  numero: number;
  vigencia_desde: string;
  vigencia_hasta: string | null;
  formato: string;
  hash_sha256: string;
  estado: EstadoVersion;
  /** Versión anterior cuya vigencia se cerró en `vigencia_desde - 1 día` (ADR-009), o `null`. */
  version_cerrada_id: string | null;
}

/** Ítem de `GET /documentos` (`DocumentoResumen`). */
export interface DocumentoResumen {
  id: string;
  seccion_id: number;
  /** Agregado en paralelo a T-14 (opcional: si falta, el nombre sale del catálogo `seccion`). */
  seccion_nombre?: string | null;
  modulo_id?: number | null;
  tipo_documento_id: number;
  titulo: string;
  activo: boolean | null;
  creado_en: string;
  cantidad_versiones: number;
  /** Versión de mayor número, con su estado de procesamiento. */
  ultima_version: VersionResumen | null;
}

/** Datos del multipart de `POST /documentos/{id}/versiones`. */
export interface VersionNueva {
  archivo: File;
  vigencia_desde: string;
  vigencia_hasta?: string;
}

/* ---------------------------------------------------------------- Conocimiento (T-23 / T-24, docs/05) */

/** Enum `estado_conocimiento` (docs/04). */
export type EstadoConocimiento = "PROPUESTA" | "PENDIENTE_APROBACION" | "APROBADA" | "RECHAZADA" | "DADA_DE_BAJA";

export interface PersonaRef {
  id: string;
  nombre: string | null;
}

/** Caso de la bandeja de aprobación. Solo trae texto anonimizado: estos perfiles no ven el original. */
export interface CasoConocimiento {
  id: string;
  estado: EstadoConocimiento;
  modulo_id: number;
  pregunta_anonimizada: string;
  respuesta: string;
  /** Puede faltar si la consulta de origen ya no está. */
  consulta_numero: number | null;
  origen: string | null;
  marca_codigo: string | null;
  autor: PersonaRef;
  /** Quien pide es el autor del caso o quien redactó la respuesta de origen (segregación de funciones). */
  es_propia: boolean;
  revisor: PersonaRef | null;
  fecha_revision: string | null;
  /** Anonimizado por el backend: puede traer marcadores como <DNI>. */
  motivo_rechazo: string | null;
  /** `false` hasta que el worker guarda el embedding; recién ahí se usa como [C#]. */
  indexado: boolean;
  creado_en: string;
}
