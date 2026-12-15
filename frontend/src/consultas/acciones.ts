/**
 * Qué acciones de resolución se ofrecen según el estado de la consulta y su última sugerencia
 * (docs/05 "Resolución, derivación y cierre", docs/04 máquina de estados). Ocultar una acción no
 * reemplaza el control del backend: si igual se intenta, responde 409 y la pantalla se recarga.
 */
import type { ErrorApi } from "../api/client";
import { CODIGO_CONSULTA } from "../api/consultas";
import type { ConsultaDetalle, DerivacionDetalle, SesionYo, SugerenciaDetalle } from "../api/tipos";
import { MSJ } from "./mensajes";

/** Topes de `backend/app/modules/consultas/schemas.py` (en code points). */
export const MAX_MOTIVO = 2_000;
export const MAX_RESPUESTA = 10_000;

/** Marcas que puede elegir el operador al resolver a mano (docs/05, HU-17/18). */
export const MARCAS_MANUALES = ["SIN_DOCUMENTACION", "RESOLUCION_MANUAL", "FUERA_DE_ALCANCE"] as const;

export interface AccionesDisponibles {
  /** Sugerencia sobre la que actúan Usar/Corregir/Descartar/Revisar (la más reciente). */
  sugerencia: SugerenciaDetalle | null;
  usar: boolean;
  corregir: boolean;
  descartar: boolean;
  revisarSugerencia: boolean;
  revisarEntrada: boolean;
  manual: boolean;
  derivar: boolean;
  /** Derivación pendiente de retorno (estado DERIVADA). */
  retorno: DerivacionDetalle | null;
  /** Último retorno de Nivel 2, para "Responder con lo de Nivel 2". */
  nivel2: DerivacionDetalle | null;
  cerrar: boolean;
  /** "No se resolvió": vuelve a En análisis. */
  reabrir: boolean;
}

const NINGUNA: AccionesDisponibles = {
  sugerencia: null,
  usar: false,
  corregir: false,
  descartar: false,
  revisarSugerencia: false,
  revisarEntrada: false,
  manual: false,
  derivar: false,
  retorno: null,
  nivel2: null,
  cerrar: false,
  reabrir: false,
};

/** Con texto, no EX-01, revisada (EX-08) y todavía GENERADA/ACEPTADA. */
export function esUtilizable(s: SugerenciaDetalle | null): s is SugerenciaDetalle {
  return !!s && !!s.texto && !s.sin_informacion && s.anonimizacion_ok && (s.estado === "GENERADA" || s.estado === "ACEPTADA");
}

/** EX-07: la sugerencia tuvo BAJA_CONFIANZA → hay que confirmar la revisión (CP-05). */
export function requiereConfirmacion(s: SugerenciaDetalle | null): boolean {
  return !!s && (s.avisos.includes("BAJA_CONFIANZA") || s.requiere_confirmacion);
}

const masReciente = (lista: DerivacionDetalle[], fecha: (d: DerivacionDetalle) => string | null) =>
  lista.reduce<DerivacionDetalle | null>((mejor, d) => {
    const f = fecha(d);
    if (f === null) return mejor;
    const fm = mejor ? fecha(mejor) : null;
    return fm === null || f > fm ? d : mejor;
  }, null);

/** Mesa compartida: el operador actúa sobre cualquiera; el supervisor, solo sobre las que registró (docs/07). */
export function puedeActuarSobre(sesion: SesionYo, c: { operador_id: string }): boolean {
  const perfil = sesion.perfil.codigo;
  return perfil === "OPERADOR" || (perfil === "SUPERVISOR" && c.operador_id === sesion.usuario.id);
}

export function accionesDisponibles(c: ConsultaDetalle, esOperador: boolean): AccionesDisponibles {
  if (!esOperador) return NINGUNA;
  const s = c.sugerencias[0] ?? null;
  switch (c.estado) {
    case "EN_ANALISIS": {
      if (c.respuesta) return NINGUNA;
      const util = esUtilizable(s);
      return {
        ...NINGUNA,
        sugerencia: s,
        usar: util,
        corregir: util,
        descartar: util,
        manual: true,
        derivar: true,
        nivel2: masReciente(
          c.derivaciones.filter((d) => d.respuesta_nivel_2),
          (d) => d.fecha_retorno,
        ),
      };
    }
    case "PENDIENTE_SUGERENCIA":
      return { ...NINGUNA, manual: true, derivar: true };
    case "REVISION_ANONIMIZACION": {
      if (!c.anonimizacion.completa) return { ...NINGUNA, revisarEntrada: true };
      const enRevision = !!s && s.estado === "GENERADA" && !s.anonimizacion_ok && !!s.texto;
      return { ...NINGUNA, sugerencia: s, revisarSugerencia: enRevision, descartar: enRevision };
    }
    case "DERIVADA":
      return {
        ...NINGUNA,
        retorno: masReciente(
          c.derivaciones.filter((d) => d.fecha_retorno === null),
          (d) => d.fecha_envio,
        ),
      };
    case "RESPONDIDA":
      return { ...NINGUNA, cerrar: true, reabrir: true };
    default:
      return NINGUNA;
  }
}

/** Fragmentos ⟦…⟧ que marcó la anonimización de salida (EX-08). */
export function partirMarcas(texto: string): { texto: string; marcado: boolean }[] {
  return texto
    .split(/(⟦[^⟦⟧]*⟧)/g)
    .filter((p) => p !== "")
    .map((p) => ({ texto: p, marcado: p.startsWith("⟦") && p.endsWith("⟧") }));
}

export function cantidadMarcas(texto: string): number {
  return partirMarcas(texto).filter((p) => p.marcado).length;
}

export function tieneMarcas(texto: string): boolean {
  return texto.includes("⟦") || texto.includes("⟧");
}

/** Etiquetas de `origen` de la respuesta final (docs/04). */
export const ORIGENES: Record<string, string> = {
  ACEPTADA: "Sugerencia usada sin cambios",
  CORREGIDA: "Sugerencia corregida",
  MANUAL: "Resolución manual",
  NIVEL_2: "Respuesta de Nivel 2",
};

/** Estado del caso de conocimiento propuesto (docs/06). Si llega otro código, se muestra tal cual. */
export const ESTADOS_CONOCIMIENTO: Record<string, string> = {
  PROPUESTA: "propuesta para la base de conocimiento",
  PENDIENTE_APROBACION: "propuesta para la base de conocimiento, pendiente de aprobación",
  APROBADA: "aprobada para la base de conocimiento",
  RECHAZADA: "rechazada para la base de conocimiento",
  DADA_DE_BAJA: "dada de baja de la base de conocimiento",
};

/* ---------------------------------------------------------------- Errores del backend */

/** Campo y mensaje de un 422 del backend; los de anonimización y EX-07 con texto propio de docs/08. */
export function campoDeError(e: ErrorApi): { campo: string | null; mensaje: string } {
  switch (e.codigo) {
    case CODIGO_CONSULTA.MARCAS_SIN_RESOLVER:
      return { campo: "texto_revisado", mensaje: MSJ.marcasSinResolver };
    case CODIGO_CONSULTA.ANONIMIZACION_INSEGURA:
      return { campo: "texto_revisado", mensaje: MSJ.anonimizacionInsegura };
    case CODIGO_CONSULTA.CONFIRMACION_REQUERIDA:
      return { campo: "confirmo_baja_confianza", mensaje: MSJ.confirmacionRequerida };
    case CODIGO_CONSULTA.MOTIVO_OBLIGATORIO:
      return { campo: "motivo", mensaje: e.message };
    case CODIGO_CONSULTA.MARCA_INVALIDA:
      return { campo: "marca_codigo", mensaje: e.message };
    case CODIGO_CONSULTA.AREA_DESTINO_INVALIDA:
      return { campo: "area_destino_id", mensaje: e.message };
    default: {
      // Pydantic puede mandar "body.texto": nos quedamos con el último segmento.
      const campo = e.campo ? (e.campo.split(".").pop() ?? null) : null;
      return { campo, mensaje: e.message };
    }
  }
}
