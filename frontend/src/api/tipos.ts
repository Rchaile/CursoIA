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
