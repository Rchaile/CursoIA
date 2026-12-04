/**
 * MOCK de consultas y sugerencias para `npm run dev` sin backend (docs/05 "Consultas" y "Contrato central").
 * Todo en memoria y con datos sintéticos; al recargar la página vuelve al estado inicial.
 *
 * Escenarios de `POST /consultas/{id}/sugerencias` según la consulta (para la demo y para probar 3b):
 * - módulo FAR o PRE (fuera del piloto)       → EX-10 fuera de alcance.
 * - texto con "MOCK-EX01"                      → EX-01 sin documentación.
 * - texto con "MOCK-EX03"                      → EX-03 IA no disponible (Pendiente de sugerencia).
 * - texto con "MOCK-EX08"                      → EX-08 salida en revisión de anonimización.
 * - texto con "MOCK-INCOMPLETA"                → entrada con anonimización incompleta (al registrar).
 * - texto con "MOCK-BAJA"                      → sugerencia con BAJA_CONFIANZA y CONFLICTO_FUENTES.
 * - texto con "MOCK-EX06"                      → sugerencia con VERSION_NO_VIGENTE_A_LA_FECHA.
 * - texto con "MOCK-409"                       → 409 CONFLICTO_CONCURRENTE.
 * - consulta fuera de ABIERTA/PENDIENTE        → 409 ESTADO_NO_ADMITE_SUGERENCIA.
 * - cualquier otro                             → sugerencia OK que cita la v1 (la actual es la v2, RF-11).
 */
import { ErrorApi } from "../client";
import type {
  ConsultaCrear,
  ConsultaDetalle,
  ConsultaResumen,
  EstadoConsulta,
  FiltrosBandeja,
  FuenteCitadaDetalle,
  FuenteSugerencia,
  Pagina,
  SugerenciaDetalle,
  SugerenciaRespuesta,
} from "../tipos";
import { hoyArgentina } from "../../consultas/formato";
import { CATALOGOS_MOCK } from "./catalogos";

const RETARDO_MS = 300;
const RETARDO_IA_MS = 2000;
const OPERADOR_MOCK = "00000000-0000-4000-8000-000000000001";

export type EscenarioSugerencia = "OK" | "EX01" | "EX03" | "EX08" | "EX10" | "INCOMPLETA" | "BAJA" | "EX06";

function esperar(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolver, rechazar) => {
    const t = setTimeout(resolver, ms);
    signal?.addEventListener("abort", () => {
      clearTimeout(t);
      rechazar(new ErrorApi(0, "CANCELADO", "La operación se canceló."));
    });
  });
}

function uuid(): string {
  return crypto.randomUUID();
}

/** Anonimización simulada: DNI con o sin puntos → `<DNI>`. */
function anonimizar(texto: string): { texto: string; cantidad: number } {
  let cantidad = 0;
  const salida = texto.replace(/\b(\d{1,2}\.\d{3}\.\d{3}|\d{7,8})\b/g, () => {
    cantidad += 1;
    return "<DNI>";
  });
  return { texto: salida, cantidad };
}

function codigo(tipo: "canal" | "area" | "modulo", id: number): string | null {
  return CATALOGOS_MOCK[tipo].find((i) => i.id === id)?.codigo ?? null;
}

/* ---------------------------------------------------------------- Respuestas de sugerencia */

const FUENTE_F1: FuenteSugerencia = {
  ref: "F1",
  tipo: "FRAGMENTO",
  documento: "Manual de Circuitos SIA",
  seccion: "Autorizaciones",
  version: 1,
  vigencia: "2025-01-01/2025-12-31",
  version_actual: 2,
  version_id: "7d0e1d9a-1b6f-4d55-9a51-0c7a4c1f0001",
  vigente_a_la_fecha: true,
};

const FUENTE_F2: FuenteSugerencia = {
  ref: "F2",
  tipo: "FRAGMENTO",
  documento: "Guía de uso SIA",
  seccion: "Errores del sistema",
  version: 3,
  vigencia: "2024-06-01/",
  version_actual: 3,
  version_id: "7d0e1d9a-1b6f-4d55-9a51-0c7a4c1f0002",
  vigente_a_la_fecha: true,
};

const BASE: Omit<SugerenciaRespuesta, "estado_consulta"> = {
  sugerencia_id: null,
  texto_sugerido: null,
  sin_informacion: false,
  confianza: null,
  requiere_confirmacion: false,
  anonimizacion: { ok: true, entidades: [] },
  avisos: [],
  fuentes: [],
  similares: [],
  clasificacion_sugerida: null,
  modelo: null,
  tokens: null,
  tiempo_procesamiento_ms: 40,
};

/** Respuesta de `POST /sugerencias` para un escenario. Exportada para reutilizarla en los tests. */
export function respuestaSugerenciaMock(
  escenario: EscenarioSugerencia,
  estadoPrevio: EstadoConsulta = "ABIERTA",
): SugerenciaRespuesta {
  const conModelo = { modelo: "qwen2.5:3b-instruct", tokens: { entrada: 1680, salida: 240 }, tiempo_procesamiento_ms: 3150 };
  switch (escenario) {
    case "EX03":
      return { ...BASE, estado_consulta: "PENDIENTE_SUGERENCIA", avisos: ["IA_NO_DISPONIBLE"], tiempo_procesamiento_ms: 8500 };
    case "EX10":
      return {
        ...BASE,
        estado_consulta: "EN_ANALISIS",
        sin_informacion: true,
        avisos: ["FUERA_DE_ALCANCE"],
        texto_sugerido: "La consulta corresponde a un módulo que está fuera del alcance del piloto.",
      };
    case "INCOMPLETA":
      return { ...BASE, estado_consulta: "REVISION_ANONIMIZACION", anonimizacion: { ok: false, entidades: [] } };
    case "EX08":
      return {
        ...BASE,
        ...conModelo,
        sugerencia_id: uuid(),
        estado_consulta: estadoPrevio === "PENDIENTE_SUGERENCIA" ? "PENDIENTE_SUGERENCIA" : "REVISION_ANONIMIZACION",
        texto_sugerido: estadoPrevio === "PENDIENTE_SUGERENCIA" ? null : "Comunicate con ⟦Juan Pérez⟧ para completar el trámite [F1].",
        confianza: 0.7,
        anonimizacion: { ok: false, entidades: ["NOMBRE"] },
      };
    case "EX01":
      return {
        ...BASE,
        ...conModelo,
        sugerencia_id: uuid(),
        estado_consulta: "EN_ANALISIS",
        sin_informacion: true,
        texto_sugerido: "No encontré documentación que sustente una respuesta.",
        confianza: 0,
      };
    case "BAJA":
      return {
        ...BASE,
        ...conModelo,
        sugerencia_id: uuid(),
        estado_consulta: "EN_ANALISIS",
        texto_sugerido:
          "Podría tratarse de un problema de permisos del usuario en el módulo de Autorizaciones [F1].\nOtra fuente indica revisar la configuración del prestador [F2].",
        confianza: 0.42,
        requiere_confirmacion: true,
        avisos: ["BAJA_CONFIANZA", "CONFLICTO_FUENTES"],
        fuentes: [FUENTE_F1, FUENTE_F2],
      };
    case "EX06":
      return {
        ...BASE,
        ...conModelo,
        sugerencia_id: uuid(),
        estado_consulta: "EN_ANALISIS",
        texto_sugerido: "Para ese período, el circuito pedía cargar la autorización desde la filial [F1].",
        confianza: 0.66,
        avisos: ["VERSION_NO_VIGENTE_A_LA_FECHA"],
        fuentes: [{ ...FUENTE_F1, vigente_a_la_fecha: false }],
      };
    case "OK":
    default:
      return {
        ...BASE,
        ...conModelo,
        sugerencia_id: uuid(),
        estado_consulta: "EN_ANALISIS",
        texto_sugerido:
          "En agosto de 2025, para subsanar el rechazo B-412 había que adjuntar el Formulario F-60 a la autorización [F1].\n\n" +
          "Si el afiliado <DNI> ya tiene el trámite iniciado, indicá el número de trámite en observaciones y reenviá [F1]. " +
          "Si el error persiste, revisá el código en la guía de errores [F2].",
        confianza: 0.81,
        anonimizacion: { ok: true, entidades: ["DNI"] },
        fuentes: [FUENTE_F1, FUENTE_F2],
      };
  }
}

function aFuenteGuardada(f: FuenteSugerencia): FuenteCitadaDetalle {
  const [desde, hasta] = (f.vigencia ?? "").split("/");
  return {
    tipo: f.tipo,
    fragmento_id: f.tipo === "FRAGMENTO" ? uuid() : null,
    conocimiento_id: f.tipo === "CONOCIMIENTO" ? uuid() : null,
    relevancia: 0.8,
    citada_por_modelo: true,
    documento: f.documento ?? null,
    version: f.version ?? null,
    version_id: f.version_id ?? null,
    vigencia_desde: desde || null,
    vigencia_hasta: hasta || null,
    ref: f.ref,
    seccion: f.seccion ?? null,
    version_actual: f.version_actual ?? null,
    vigente_a_la_fecha: f.vigente_a_la_fecha ?? null,
  };
}

/* ---------------------------------------------------------------- Datos iniciales */

function consultaInicial(
  numero: number,
  dias: number,
  estado: EstadoConsulta,
  texto: string,
  extra: Partial<ConsultaDetalle> = {},
): ConsultaDetalle {
  const registro = new Date(Date.now() - dias * 86_400_000);
  const anon = anonimizar(texto);
  return {
    id: `0c5e2f10-0000-4000-8000-00000000${String(numero).padStart(4, "0")}`,
    numero,
    fecha_registro: registro.toISOString(),
    fecha_problema: registro.toISOString().slice(0, 10),
    canal_id: 1,
    canal_codigo: "TELEFONO",
    area_id: 11,
    area_codigo: "FILIALES",
    modulo_id: 1,
    modulo_codigo: "SIA",
    solicitante: "Filial Sintética Norte",
    texto_original: texto,
    texto_anonimizado: anon.texto,
    anonimizacion: { completa: true, entidades: anon.cantidad ? ["DNI"] : [], cantidades: anon.cantidad ? { DNI: anon.cantidad } : {}, motivos: [] },
    estado,
    operador_id: OPERADOR_MOCK,
    fecha_cierre: null,
    version: 1,
    derivaciones: [],
    respuesta: null,
    sugerencias: [],
    ...extra,
  };
}

function crearDatosIniciales(): ConsultaDetalle[] {
  const ok = respuestaSugerenciaMock("OK");
  const conSugerencia: SugerenciaDetalle = {
    id: ok.sugerencia_id ?? uuid(),
    creado_en: new Date(Date.now() - 86_400_000).toISOString(),
    texto: ok.texto_sugerido,
    sin_informacion: false,
    confianza: ok.confianza,
    requiere_confirmacion: false,
    anonimizacion_ok: true,
    avisos: [],
    estado: "GENERADA",
    version_modelo: ok.modelo,
    fuentes: ok.fuentes.map(aFuenteGuardada),
  };
  return [
    consultaInicial(1025, 0, "ABIERTA", "El afiliado 30123456 no puede cargar la autorización: el SIA rechaza con B-412."),
    consultaInicial(1024, 1, "EN_ANALISIS", "Rechazo B-412 al autorizar una práctica para el afiliado 28.555.111.", {
      canal_id: 2,
      canal_codigo: "CORREO",
      sugerencias: [conSugerencia],
    }),
    consultaInicial(1023, 2, "PENDIENTE_SUGERENCIA", "No se puede dar de alta la internación domiciliaria. MOCK-EX03", {
      canal_id: 3,
      canal_codigo: "TICKET",
    }),
    consultaInicial(1022, 3, "REVISION_ANONIMIZACION", "Pide el alta de su grupo familiar, la madre se llama María. MOCK-INCOMPLETA", {
      anonimizacion: { completa: false, entidades: [], cantidades: {}, motivos: ["NOMBRE_DUDOSO"] },
    }),
    consultaInicial(1021, 5, "CERRADA", "Consulta sobre la facturación de marzo.", {
      fecha_cierre: new Date().toISOString(),
    }),
  ];
}

let consultas: ConsultaDetalle[] = crearDatosIniciales();
const marcas: Record<string, string | null> = { "1021": "RESOLUCION_MANUAL" };

/** Solo para tests de los mocks. */
export function reiniciarConsultasMock(): void {
  consultas = crearDatosIniciales();
}

function aResumen(c: ConsultaDetalle): ConsultaResumen {
  return {
    id: c.id,
    numero: c.numero,
    fecha_registro: c.fecha_registro,
    fecha_problema: c.fecha_problema,
    canal_id: c.canal_id,
    canal_codigo: c.canal_codigo,
    solicitante: c.solicitante,
    estado: c.estado,
    marca_codigo: marcas[String(c.numero)] ?? null,
    operador_id: c.operador_id,
  };
}

/* ---------------------------------------------------------------- Endpoints simulados */

export async function listarConsultasMock(f: FiltrosBandeja): Promise<Pagina<ConsultaResumen>> {
  await esperar(RETARDO_MS);
  const pagina = f.pagina ?? 1;
  const tamano = f.tamano ?? 50;
  const filtradas = consultas
    .filter((c) => !f.estado || c.estado === f.estado)
    .filter((c) => !f.canal || c.canal_id === f.canal)
    .filter((c) => !f.desde || c.fecha_registro.slice(0, 10) >= f.desde)
    .filter((c) => !f.hasta || c.fecha_registro.slice(0, 10) <= f.hasta)
    .sort((a, b) => b.numero - a.numero);
  return {
    items: filtradas.slice((pagina - 1) * tamano, pagina * tamano).map(aResumen),
    total: filtradas.length,
    pagina,
    tamano,
  };
}

function buscar(id: string): ConsultaDetalle {
  const c = consultas.find((x) => x.id === id);
  if (!c) throw new ErrorApi(404, "NO_ENCONTRADO", "La consulta no existe.");
  return c;
}

export async function obtenerConsultaMock(id: string): Promise<ConsultaDetalle> {
  await esperar(RETARDO_MS);
  return structuredClone(buscar(id));
}

export async function registrarConsultaMock(datos: ConsultaCrear): Promise<ConsultaDetalle> {
  await esperar(RETARDO_MS);
  const hoy = hoyArgentina();
  if (datos.fecha_problema > hoy) {
    throw new ErrorApi(422, "FECHA_PROBLEMA_FUTURA", "La fecha del problema no puede ser posterior a hoy.", "fecha_problema");
  }
  if (!codigo("canal", datos.canal_id)) {
    throw new ErrorApi(422, "CANAL_INVALIDO", "El canal indicado no existe o no está activo.", "canal_id");
  }
  const anon = anonimizar(datos.texto);
  const incompleta = datos.texto.includes("MOCK-INCOMPLETA");
  const nueva: ConsultaDetalle = {
    id: uuid(),
    numero: Math.max(0, ...consultas.map((c) => c.numero)) + 1,
    fecha_registro: new Date().toISOString(),
    fecha_problema: datos.fecha_problema,
    canal_id: datos.canal_id,
    canal_codigo: codigo("canal", datos.canal_id),
    area_id: datos.area_id,
    area_codigo: codigo("area", datos.area_id),
    modulo_id: datos.modulo_id,
    modulo_codigo: codigo("modulo", datos.modulo_id),
    solicitante: datos.solicitante.trim(),
    texto_original: datos.texto.trim(),
    texto_anonimizado: anon.texto.trim(),
    anonimizacion: {
      completa: !incompleta,
      entidades: anon.cantidad ? ["DNI"] : [],
      cantidades: anon.cantidad ? { DNI: anon.cantidad } : {},
      motivos: incompleta ? ["NOMBRE_DUDOSO"] : [],
    },
    estado: "ABIERTA",
    operador_id: OPERADOR_MOCK,
    fecha_cierre: null,
    version: 1,
    derivaciones: [],
    respuesta: null,
    sugerencias: [],
  };
  consultas = [nueva, ...consultas];
  return structuredClone(nueva);
}

function escenarioDe(c: ConsultaDetalle): EscenarioSugerencia {
  if (!c.anonimizacion.completa) return "INCOMPLETA";
  if (c.modulo_codigo === "FAR" || c.modulo_codigo === "PRE") return "EX10";
  const t = c.texto_original;
  for (const e of ["EX01", "EX03", "EX08", "BAJA", "EX06"] as const) {
    if (t.includes(`MOCK-${e}`)) return e;
  }
  return "OK";
}

export async function pedirSugerenciaMock(id: string, _reintento: boolean, signal?: AbortSignal): Promise<SugerenciaRespuesta> {
  const c = buscar(id);
  if (c.estado !== "ABIERTA" && c.estado !== "PENDIENTE_SUGERENCIA") {
    await esperar(RETARDO_MS);
    throw new ErrorApi(409, "ESTADO_NO_ADMITE_SUGERENCIA", "La consulta no admite pedir una sugerencia en su estado actual.", "estado");
  }
  await esperar(RETARDO_IA_MS, signal);
  if (c.texto_original.includes("MOCK-409")) {
    throw new ErrorApi(409, "CONFLICTO_CONCURRENTE", "Otro usuario modificó la consulta. Actualizá la pantalla e intentá de nuevo.");
  }
  const r = respuestaSugerenciaMock(escenarioDe(c), c.estado);
  if (r.estado_consulta !== c.estado) {
    c.estado = r.estado_consulta;
    c.version += 1;
  }
  if (r.sugerencia_id) {
    c.sugerencias = [
      {
        id: r.sugerencia_id,
        creado_en: new Date().toISOString(),
        texto: r.texto_sugerido,
        sin_informacion: r.sin_informacion,
        confianza: r.confianza,
        requiere_confirmacion: r.requiere_confirmacion,
        anonimizacion_ok: r.anonimizacion.ok,
        avisos: r.avisos,
        estado: "GENERADA",
        version_modelo: r.modelo,
        fuentes: r.fuentes.map(aFuenteGuardada),
      },
      ...c.sugerencias,
    ];
  }
  return r;
}
