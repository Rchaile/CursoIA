/**
 * Normaliza lo que muestra el panel derecho de la pantalla 3/3b a partir de:
 * - la respuesta de `POST /sugerencias` (más rica: `ref`, sección, versión actual), o
 * - la consulta de `GET /consultas/{id}` (estado + última sugerencia guardada).
 * La UI no decide vigencias ni estados: solo lee lo que manda el backend.
 */
import type { ConsultaDetalle, FuenteCitadaDetalle, FuenteSugerencia, SugerenciaRespuesta } from "../api/tipos";
import { partirVigencia } from "./formato";
import { MSJ } from "./mensajes";

export interface VistaFuente {
  /** F1, C1… si el contrato lo trae (solo en la respuesta del POST). */
  ref: string | null;
  tipo: "FRAGMENTO" | "CONOCIMIENTO";
  documento: string | null;
  /** Versión citada, para abrir el original; `null` en los casos de conocimiento. */
  versionId: string | null;
  seccion: string | null;
  version: number | null;
  desde: string | null;
  hasta: string | null;
  versionActual: number | null;
  vigenteALaFecha: boolean | null;
  consultaOrigenNumero: number | null;
}

export interface VistaSugerencia {
  texto: string;
  confianza: number | null;
  requiereConfirmacion: boolean;
  avisos: string[];
  fuentes: VistaFuente[];
}

export type Situacion =
  | { tipo: "sin_pedir" }
  /** `anterior`: EX-03 al re-pedir en EN_ANALISIS (la consulta no cambia y se sigue viendo lo que había). */
  | { tipo: "ia_no_disponible"; anterior?: Situacion }
  | { tipo: "sin_documentacion" }
  | { tipo: "fuera_de_alcance" }
  | { tipo: "revision_anonimizacion" }
  | { tipo: "entrada_incompleta" }
  | { tipo: "sin_sugerencia" }
  | { tipo: "descartada" }
  | { tipo: "sugerencia"; sugerencia: VistaSugerencia };

function deFuentePedido(f: FuenteSugerencia): VistaFuente {
  const { desde, hasta } = partirVigencia(f.vigencia);
  return {
    ref: f.ref,
    tipo: f.tipo,
    documento: f.documento ?? null,
    versionId: f.version_id ?? null,
    seccion: f.seccion ?? null,
    version: f.version ?? null,
    desde,
    hasta,
    versionActual: f.version_actual ?? null,
    vigenteALaFecha: f.vigente_a_la_fecha ?? null,
    consultaOrigenNumero: f.consulta_origen_numero ?? null,
  };
}

function deFuenteGuardada(f: FuenteCitadaDetalle, fechaProblema: string): VistaFuente {
  const desde = f.vigencia_desde ?? null;
  const hasta = f.vigencia_hasta ?? null;
  return {
    ref: f.ref ?? null,
    tipo: f.tipo,
    documento: f.documento ?? null,
    versionId: f.version_id ?? null,
    seccion: f.seccion ?? null,
    version: f.version ?? null,
    desde,
    hasta,
    versionActual: f.version_actual ?? null,
    // Lo decide el backend; si una versión vieja del backend no lo manda, se calcula solo para la etiqueta.
    vigenteALaFecha:
      f.vigente_a_la_fecha ?? (desde === null ? null : fechaProblema >= desde && (hasta === null || fechaProblema <= hasta)),
    consultaOrigenNumero: f.consulta_origen_numero ?? null,
  };
}

/**
 * `consulta`: el detalle vigente. Si el EX-03 llega en EN_ANALISIS (re-pedido), la consulta sigue igual
 * (docs/05): se avisa y se mantiene a la vista la situación anterior (p. ej. EX-01).
 */
export function situacionDeRespuesta(r: SugerenciaRespuesta, consulta?: ConsultaDetalle): Situacion {
  if (r.avisos.includes("IA_NO_DISPONIBLE")) {
    if (r.estado_consulta === "EN_ANALISIS" && consulta) return { tipo: "ia_no_disponible", anterior: situacionDeConsulta(consulta) };
    return { tipo: "ia_no_disponible" };
  }
  if (r.avisos.includes("FUERA_DE_ALCANCE")) return { tipo: "fuera_de_alcance" };
  // El estado manda (igual que `situacionDeConsulta`): en revisión nunca se muestra el texto.
  if (!r.anonimizacion.ok || r.estado_consulta === "REVISION_ANONIMIZACION") {
    return { tipo: r.sugerencia_id === null ? "entrada_incompleta" : "revision_anonimizacion" };
  }
  if (r.sin_informacion) return { tipo: "sin_documentacion" };
  if (!r.texto_sugerido) return { tipo: "sin_sugerencia" };
  return {
    tipo: "sugerencia",
    sugerencia: {
      texto: r.texto_sugerido,
      confianza: r.confianza,
      requiereConfirmacion: r.requiere_confirmacion,
      avisos: r.avisos,
      fuentes: r.fuentes.map(deFuentePedido),
    },
  };
}

export function situacionDeConsulta(c: ConsultaDetalle): Situacion {
  const s = c.sugerencias[0];
  if (c.estado === "REVISION_ANONIMIZACION") {
    return { tipo: c.anonimizacion.completa ? "revision_anonimizacion" : "entrada_incompleta" };
  }
  // T-22: descartada (a mano, por resolución manual o al descartar una EX-08, que borra el texto marcado).
  if (s && s.estado === "DESCARTADA" && c.estado !== "PENDIENTE_SUGERENCIA") return { tipo: "descartada" };
  if (s && !s.anonimizacion_ok) return { tipo: "revision_anonimizacion" };
  if (c.estado === "PENDIENTE_SUGERENCIA") return { tipo: "ia_no_disponible" };
  if (!s) return { tipo: c.estado === "ABIERTA" ? "sin_pedir" : "sin_sugerencia" };
  if (s.sin_informacion) return { tipo: "sin_documentacion" };
  if (!s.texto) return { tipo: "sin_sugerencia" };
  return {
    tipo: "sugerencia",
    sugerencia: {
      texto: s.texto,
      confianza: s.confianza,
      requiereConfirmacion: s.requiere_confirmacion,
      avisos: s.avisos,
      fuentes: s.fuentes.filter((f) => f.citada_por_modelo).map((f) => deFuenteGuardada(f, c.fecha_problema)),
    },
  };
}

export type NivelConfianza = "alta" | "media" | "baja";

/** La "baja" la decide el backend (`requiere_confirmacion`, EX-07); el resto es solo una etiqueta visual. */
export function nivelConfianza(confianza: number, requiereConfirmacion: boolean): NivelConfianza {
  if (requiereConfirmacion) return "baja";
  return confianza >= 0.75 ? "alta" : "media";
}

export interface AvisoVista {
  clave: string;
  tipo: "advertencia" | "info";
  texto: string;
}

/** Avisos de la sugerencia en el orden en que conviene leerlos. */
export function avisosDeSugerencia(s: VistaSugerencia): AvisoVista[] {
  const avisos: AvisoVista[] = [];
  if (s.avisos.includes("BAJA_CONFIANZA") || s.requiereConfirmacion) {
    avisos.push({ clave: "EX07", tipo: "advertencia", texto: MSJ.ex07 });
  }
  if (s.avisos.includes("CONFLICTO_FUENTES")) avisos.push({ clave: "EX05", tipo: "advertencia", texto: MSJ.ex05 });
  if (s.avisos.includes("VERSION_NO_VIGENTE_A_LA_FECHA")) {
    const f = s.fuentes.find((x) => x.vigenteALaFecha === false);
    avisos.push({ clave: "EX06", tipo: "advertencia", texto: MSJ.ex06(f?.version ?? null, f?.desde ?? null, f?.hasta ?? null) });
  }
  const vistos = new Set<string>();
  for (const f of s.fuentes) {
    if (f.tipo !== "FRAGMENTO" || f.version === null || f.versionActual === null) continue;
    if (f.versionActual === f.version || f.vigenteALaFecha === false) continue;
    const clave = `RF11-${f.version}-${f.versionActual}`;
    if (vistos.has(clave)) continue;
    vistos.add(clave);
    avisos.push({ clave, tipo: "info", texto: MSJ.rf11(f.version, f.versionActual) });
  }
  return avisos;
}
