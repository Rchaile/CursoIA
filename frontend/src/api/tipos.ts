/** Tipos compartidos del contrato de la API (docs/05-api.md, docs/04-modelo-datos.md). */

/** Formato único de error del backend (docs/05). */
export interface CuerpoErrorApi {
  error: {
    codigo: string;
    mensaje: string;
    campo?: string | null;
  };
}

/** Códigos de perfil (tabla `perfiles`, usuarios semilla de docs/04). */
export type CodigoPerfil = "OPERADOR" | "SUPERVISOR" | "REFERENTE" | "ADMINISTRADOR" | "AUDITOR";

/** Enum `estado_consulta` (docs/04). No inventar estados nuevos. */
export type EstadoConsulta =
  | "ABIERTA"
  | "PENDIENTE_SUGERENCIA"
  | "EN_ANALISIS"
  | "REVISION_ANONIMIZACION"
  | "DERIVADA"
  | "RESPONDIDA"
  | "CERRADA";

/** Clave de cada entrada del menú lateral. */
export type ClaveMenu = "consultas" | "nueva_consulta" | "aprobaciones" | "documentos" | "tablero" | "auditoria";

/** Respuesta de `GET /sesion/yo` (forma provisoria hasta T-10). */
export interface SesionYo {
  usuario: {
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
  /** Contadores de pendientes por entrada de menú (heurística 1 de Nielsen). */
  pendientes?: Partial<Record<ClaveMenu, number>>;
}
