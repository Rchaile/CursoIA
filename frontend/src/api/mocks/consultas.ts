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
 * - consulta fuera de ABIERTA/PENDIENTE        → 409 ESTADO_NO_ADMITE_SUGERENCIA, salvo EN_ANALISIS sin ninguna
 *                                                sugerencia utilizable (re-pedido, ajuste 2026-12-05): la nueva
 *                                                reemplaza (descarta) a las GENERADA anteriores. Una entrada
 *                                                revisada a mano sigue sin IA (409).
 * - cualquier otro                             → sugerencia OK que cita la v1 (la actual es la v2, RF-11).
 *
 * Resolución (T-22, docs/05 "Resolución, derivación y cierre"): usar, corregir, descartar, manual, derivar,
 * retorno de Nivel 2, responder con Nivel 2, cerrar y revisiones de anonimización, respetando la máquina de
 * estados de docs/04 (transición inválida → 409 TRANSICION_INVALIDA; `version_esperada` distinta → 409
 * CONFLICTO_CONCURRENTE). Para la demo:
 * - texto con "MOCK-409"                       → la primera acción de resolución da 409 CONFLICTO_CONCURRENTE
 *                                                (simula a otro operador: sube la versión); la siguiente funciona.
 * - revisión con "Juan", "Pérez" o "María"     → 422 ANONIMIZACION_INSEGURA (sigue habiendo un nombre).
 * - revisión que conserva ⟦ o ⟧                → 422 MARCAS_SIN_RESOLVER.
 *
 * Edición (`PATCH /consultas/{id}`, ajuste 2026-12-05): en ABIERTA, PENDIENTE_SUGERENCIA o EN_ANALISIS; mismas
 * validaciones que el alta sobre los campos enviados; cambiar texto, fecha o módulo descarta las sugerencias
 * GENERADA/ACEPTADA; un texto nuevo con "MOCK-INCOMPLETA" deja la consulta en REVISION_ANONIMIZACION.
 */
import { ErrorApi } from "../client";
import type {
  AccionSugerenciaCuerpo,
  CierreConsulta,
  Reapertura,
  ConsultaCrear,
  DerivacionCrear,
  RespuestaCrear,
  RetornoNivel2,
  RevisionAnonimizacionCuerpo,
  ConsultaDetalle,
  ConsultaModificar,
  ConsultaResumen,
  EstadoConsulta,
  FiltrosBandeja,
  FuenteCitadaDetalle,
  FuenteSugerencia,
  Pagina,
  SugerenciaDetalle,
  SugerenciaRespuesta,
} from "../tipos";
import { sugerenciaUtilizable } from "../../consultas/estados";
import { hoyArgentina } from "../../consultas/formato";
import { CATALOGOS_MOCK } from "./catalogos";

const RETARDO_MS = import.meta.env.MODE === "test" ? 0 : 300;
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
    consulta_origen_numero: f.consulta_origen_numero ?? null,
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

/** Sugerencia tal como la guarda el backend y la devuelve `GET /consultas/{id}`. */
export function sugerenciaGuardada(r: SugerenciaRespuesta): SugerenciaDetalle {
  return {
    id: r.sugerencia_id ?? uuid(),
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
  };
}

/* ---------------------------------------------------------------- Datos iniciales */

function consultaInicial(
  numero: number,
  asunto: string | null,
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
    asunto,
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
    anonimizacion: { completa: true, entidades: anon.cantidad ? ["DNI"] : [], cantidades: anon.cantidad ? { DNI: anon.cantidad } : {}, motivos: [], revisada_manualmente: false },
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
    consultaInicial(1025, "Error al cargar orden de práctica", 0, "ABIERTA", "El afiliado 30123456 no puede cargar la autorización: el SIA rechaza con B-412."),
    consultaInicial(1024, "Rechazo B-412 en autorización", 1, "EN_ANALISIS", "Rechazo B-412 al autorizar una práctica para el afiliado 28.555.111.", {
      canal_id: 2,
      canal_codigo: "CORREO",
      sugerencias: [conSugerencia],
    }),
    consultaInicial(1023, "Alta de internación domiciliaria", 2, "PENDIENTE_SUGERENCIA", "No se puede dar de alta la internación domiciliaria. MOCK-EX03", {
      canal_id: 3,
      canal_codigo: "TICKET",
    }),
    consultaInicial(1022, "Afiliado sin padrón", 3, "REVISION_ANONIMIZACION", "Pide el alta de su grupo familiar, la madre se llama María. MOCK-INCOMPLETA", {
      anonimizacion: { completa: false, entidades: [], cantidades: {}, motivos: ["NOMBRE_DUDOSO"], revisada_manualmente: false },
    }),
    consultaInicial(1021, "Consulta sobre facturación de marzo", 5, "CERRADA", "Consulta sobre la facturación de marzo.", {
      fecha_cierre: new Date().toISOString(),
      version: 4,
      respuesta: {
        id: uuid(),
        sugerencia_id: null,
        texto: "Se reprocesó la facturación de marzo desde el módulo de liquidaciones.",
        origen: "MANUAL",
        marca_codigo: "RESOLUCION_MANUAL",
        motivo: "El manual no cubre el reproceso de facturación.",
        operador_id: OPERADOR_MOCK,
        fecha_envio: new Date(Date.now() - 4 * 86_400_000).toISOString(),
        conocimiento_estado: "PENDIENTE_APROBACION",
      },
    }),
    consultaInicial(1020, "Prestador no valida la orden", 6, "REVISION_ANONIMIZACION", "El prestador no puede validar la orden del afiliado. MOCK-EX08", {
      version: 2,
      sugerencias: [
        {
          id: uuid(),
          creado_en: new Date(Date.now() - 6 * 86_400_000).toISOString(),
          texto: "Comunicate con ⟦Juan Pérez⟧ de la filial para completar el trámite [F1].",
          sin_informacion: false,
          confianza: 0.7,
          requiere_confirmacion: false,
          anonimizacion_ok: false,
          avisos: [],
          estado: "GENERADA",
          version_modelo: "qwen2.5:3b-instruct",
          fuentes: [aFuenteGuardada(FUENTE_F1)],
        },
      ],
    }),
    consultaInicial(1019, "Error de permisos al autorizar", 7, "EN_ANALISIS", "Error de permisos al autorizar. MOCK-BAJA", {
      version: 2,
      sugerencias: [sugerenciaGuardada(respuestaSugerenciaMock("BAJA"))],
    }),
    consultaInicial(1018, null, 8, "DERIVADA", "El SIA muestra un error desconocido E-999 al guardar.", {
      version: 3,
      derivaciones: [
        {
          id: uuid(),
          area_destino_id: 31,
          area_destino_codigo: "SISTEMAS",
          motivo: "Error del sistema no documentado.",
          fecha_envio: new Date(Date.now() - 7 * 86_400_000).toISOString(),
          fecha_retorno: null,
          respuesta_nivel_2: null,
          observacion: null,
        },
      ],
    }),
    consultaInicial(1017, "Cobertura de prótesis", 9, "EN_ANALISIS", "Rechazo al cargar una práctica. MOCK-409", {
      version: 2,
      sugerencias: [sugerenciaGuardada(respuestaSugerenciaMock("OK"))],
    }),
  ];
}

let consultas: ConsultaDetalle[] = crearDatosIniciales();
const conflictoSimulado = new Set<string>();

/** Solo para tests de los mocks. */
export function reiniciarConsultasMock(): void {
  consultas = crearDatosIniciales();
  conflictoSimulado.clear();
}

function aResumen(c: ConsultaDetalle): ConsultaResumen {
  return {
    id: c.id,
    numero: c.numero,
    asunto: c.asunto,
    fecha_registro: c.fecha_registro,
    fecha_problema: c.fecha_problema,
    canal_id: c.canal_id,
    canal_codigo: c.canal_codigo,
    solicitante: c.solicitante,
    estado: c.estado,
    marca_codigo: c.respuesta?.marca_codigo ?? null,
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
  const asunto = (datos.asunto ?? "").trim();
  const largoAsunto = [...asunto].length;
  if (largoAsunto < 3 || largoAsunto > 120) {
    throw new ErrorApi(422, "DATOS_INVALIDOS", "El asunto debe tener entre 3 y 120 caracteres.", "asunto");
  }
  if (/\b(Juan|Pérez|María)\b/i.test(asunto) || /\b\d{7,8}\b/.test(asunto.replace(/\./g, ""))) {
    throw new ErrorApi(
      422,
      "ASUNTO_CON_DATOS_PERSONALES",
      "El asunto no debe incluir datos personales del afiliado (nombre, DNI, teléfono…). Describí el problema.",
      "asunto",
    );
  }
  if (!codigo("canal", datos.canal_id)) {
    throw new ErrorApi(422, "CANAL_INVALIDO", "El canal indicado no existe o no está activo.", "canal_id");
  }
  const anon = anonimizar(datos.texto);
  const incompleta = datos.texto.includes("MOCK-INCOMPLETA");
  const nueva: ConsultaDetalle = {
    id: uuid(),
    numero: Math.max(0, ...consultas.map((c) => c.numero)) + 1,
    asunto,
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
      revisada_manualmente: false,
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

function noAdmite(mensaje: string): ErrorApi {
  return new ErrorApi(409, "ESTADO_NO_ADMITE_SUGERENCIA", mensaje, "estado");
}

export async function pedirSugerenciaMock(id: string, _reintento: boolean, signal?: AbortSignal): Promise<SugerenciaRespuesta> {
  const c = buscar(id);
  const repedir = c.estado === "EN_ANALISIS";
  if (repedir) {
    if (c.anonimizacion.revisada_manualmente) {
      await esperar(RETARDO_MS);
      throw noAdmite("La consulta tiene el texto revisado a mano: se resuelve sin sugerencia o se deriva.");
    }
    if (c.sugerencias.some(sugerenciaUtilizable)) {
      await esperar(RETARDO_MS);
      throw noAdmite("La consulta ya tiene una sugerencia utilizable: descartala si querés pedir otra.");
    }
  } else if (c.estado !== "ABIERTA" && c.estado !== "PENDIENTE_SUGERENCIA") {
    await esperar(RETARDO_MS);
    throw noAdmite("La consulta no admite pedir una sugerencia en su estado actual.");
  }
  await esperar(RETARDO_IA_MS, signal);
  if (c.texto_original.includes("MOCK-409")) {
    throw new ErrorApi(409, "CONFLICTO_CONCURRENTE", "Otro usuario modificó la consulta. Actualizá la pantalla e intentá de nuevo.");
  }
  const r = respuestaSugerenciaMock(escenarioDe(c), c.estado);
  if (repedir && r.estado_consulta === "PENDIENTE_SUGERENCIA") {
    // EX-03 en el re-pedido: no hay arista EN_ANALISIS → PENDIENTE_SUGERENCIA; la consulta sigue igual.
    return { ...r, estado_consulta: "EN_ANALISIS" };
  }
  if (r.estado_consulta !== c.estado) {
    c.estado = r.estado_consulta;
    c.version += 1;
  } else if (repedir && r.sugerencia_id) {
    c.version += 1; // el backend sube la versión aunque no cambie de estado
  }
  if (repedir && r.sugerencia_id) {
    for (const s of c.sugerencias) if (s.estado === "GENERADA") s.estado = "DESCARTADA";
  }
  if (r.sugerencia_id) c.sugerencias = [sugerenciaGuardada(r), ...c.sugerencias];
  return r;
}

/* ---------------------------------------------------------------- Edición (ajuste 2026-12-05) */

const ESTADOS_EDITABLES: EstadoConsulta[] = ["ABIERTA", "PENDIENTE_SUGERENCIA", "EN_ANALISIS"];

export async function modificarConsultaMock(id: string, cuerpo: ConsultaModificar): Promise<ConsultaDetalle> {
  const c = await preparar(id, ESTADOS_EDITABLES, cuerpo.version_esperada);
  const campos = ["asunto", "texto", "fecha_problema", "modulo_id", "canal_id", "area_id", "solicitante"] as const;
  for (const campo of campos) {
    if ((cuerpo as unknown as Record<string, unknown>)[campo] === null) {
      throw invalido("DATOS_INVALIDOS", "El campo no puede quedar vacío.", campo);
    }
  }
  const cambios: string[] = [];
  if (cuerpo.asunto !== undefined) {
    const asunto = cuerpo.asunto.trim();
    if (largoCp(asunto) < 3 || largoCp(asunto) > 120) throw invalido("DATOS_INVALIDOS", "El asunto debe tener entre 3 y 120 caracteres.", "asunto");
    if (NOMBRES_MOCK.test(asunto) || /\b\d{7,8}\b/.test(asunto.replace(/\./g, ""))) {
      throw invalido(
        "ASUNTO_CON_DATOS_PERSONALES",
        "El asunto no debe incluir datos personales del afiliado (nombre, DNI, teléfono…). Describí el problema.",
        "asunto",
      );
    }
    if (asunto !== c.asunto) cambios.push("asunto");
  }
  if (cuerpo.fecha_problema !== undefined) {
    if (cuerpo.fecha_problema > hoyArgentina()) {
      throw invalido("FECHA_PROBLEMA_FUTURA", "La fecha del problema no puede ser posterior a hoy.", "fecha_problema");
    }
    if (cuerpo.fecha_problema !== c.fecha_problema) cambios.push("fecha_problema");
  }
  if (cuerpo.canal_id !== undefined) {
    if (!codigo("canal", cuerpo.canal_id)) throw invalido("CANAL_INVALIDO", "El canal indicado no existe o no está activo.", "canal_id");
    if (cuerpo.canal_id !== c.canal_id) cambios.push("canal_id");
  }
  if (cuerpo.area_id !== undefined) {
    if (!codigo("area", cuerpo.area_id)) throw invalido("AREA_INVALIDA", "El área indicada no existe o no está activa.", "area_id");
    if (cuerpo.area_id !== c.area_id) cambios.push("area_id");
  }
  if (cuerpo.modulo_id !== undefined) {
    if (!codigo("modulo", cuerpo.modulo_id)) throw invalido("MODULO_INVALIDO", "El módulo indicado no existe o no está activo.", "modulo_id");
    if (cuerpo.modulo_id !== c.modulo_id) cambios.push("modulo_id");
  }
  const solicitante = cuerpo.solicitante !== undefined ? texto(cuerpo.solicitante, "solicitante", 200) : null;
  if (solicitante !== null && solicitante !== c.solicitante) cambios.push("solicitante");
  const textoNuevo = cuerpo.texto !== undefined ? texto(cuerpo.texto, "texto", LARGO_TEXTO) : null;
  if (textoNuevo !== null && textoNuevo !== c.texto_original) cambios.push("texto");
  if (cambios.length === 0) return structuredClone(c);

  if (cambios.includes("asunto")) c.asunto = (cuerpo.asunto ?? "").trim();
  if (cambios.includes("fecha_problema") && cuerpo.fecha_problema) c.fecha_problema = cuerpo.fecha_problema;
  if (cambios.includes("canal_id") && cuerpo.canal_id) {
    c.canal_id = cuerpo.canal_id;
    c.canal_codigo = codigo("canal", cuerpo.canal_id);
  }
  if (cambios.includes("area_id") && cuerpo.area_id) {
    c.area_id = cuerpo.area_id;
    c.area_codigo = codigo("area", cuerpo.area_id);
  }
  if (cambios.includes("modulo_id") && cuerpo.modulo_id) {
    c.modulo_id = cuerpo.modulo_id;
    c.modulo_codigo = codigo("modulo", cuerpo.modulo_id);
  }
  if (solicitante !== null) c.solicitante = solicitante;
  let estado: EstadoConsulta | null = null;
  if (cambios.includes("texto") && textoNuevo !== null) {
    const anon = anonimizar(textoNuevo);
    const incompleta = textoNuevo.includes("MOCK-INCOMPLETA");
    c.texto_original = textoNuevo;
    c.texto_anonimizado = anon.texto;
    c.anonimizacion = {
      completa: !incompleta,
      entidades: anon.cantidad ? ["DNI"] : [],
      cantidades: anon.cantidad ? { DNI: anon.cantidad } : {},
      motivos: incompleta ? ["NOMBRE_DUDOSO"] : [],
      revisada_manualmente: false, // se pierde la marca de revisión manual
    };
    if (incompleta) estado = "REVISION_ANONIMIZACION";
  }
  if (cambios.some((x) => x === "texto" || x === "fecha_problema" || x === "modulo_id")) {
    for (const s of c.sugerencias) if (s.estado === "GENERADA" || s.estado === "ACEPTADA") s.estado = "DESCARTADA";
  }
  return transicionar(c, estado);
}

/* ---------------------------------------------------------------- Resolución (T-21/T-22) */

const LARGO_MOTIVO = 2_000;
const LARGO_TEXTO = 10_000;
const MARCAS_MANUALES = ["SIN_DOCUMENTACION", "RESOLUCION_MANUAL", "FUERA_DE_ALCANCE"];
const NOMBRES_MOCK = /Juan|Pérez|María/;

const largoCp = (t: string) => [...t].length;

function invalido(codigo: string, mensaje: string, campo: string | null = null): ErrorApi {
  return new ErrorApi(422, codigo, mensaje, campo);
}

function texto(valor: string | undefined, campo: string, max: number, obligatorio = true): string | null {
  const t = (valor ?? "").trim();
  if (!t) {
    if (obligatorio) throw invalido("DATOS_INVALIDOS", "Completá este campo.", campo);
    return null;
  }
  if (largoCp(t) > max) throw invalido("DATOS_INVALIDOS", `Puede tener hasta ${max} caracteres.`, campo);
  return t;
}

/** Verificaciones comunes: existe, simulación de otro operador, estado admitido y `version_esperada`. */
async function preparar(id: string, estados: EstadoConsulta[], version?: number): Promise<ConsultaDetalle> {
  await esperar(RETARDO_MS);
  const c = buscar(id);
  if (c.texto_original.includes("MOCK-409") && !conflictoSimulado.has(id)) {
    conflictoSimulado.add(id);
    c.version += 1; // otro operador tocó la consulta
    throw new ErrorApi(409, "CONFLICTO_CONCURRENTE", "Otro usuario modificó la consulta. Actualizá la pantalla e intentá de nuevo.");
  }
  if (version !== undefined && version !== c.version) {
    throw new ErrorApi(409, "CONFLICTO_CONCURRENTE", "Otro usuario modificó la consulta. Actualizá la pantalla e intentá de nuevo.");
  }
  if (!estados.includes(c.estado)) {
    throw new ErrorApi(409, "TRANSICION_INVALIDA", "La consulta no admite esta acción en su estado actual.", "estado");
  }
  return c;
}

function transicionar(c: ConsultaDetalle, estado: EstadoConsulta | null): ConsultaDetalle {
  if (estado) c.estado = estado;
  c.version += 1;
  return structuredClone(c);
}

function sugerenciaDe(c: ConsultaDetalle, sid: string | undefined): SugerenciaDetalle {
  const s = c.sugerencias.find((x) => x.id === sid);
  if (!s) throw new ErrorApi(404, "NO_ENCONTRADO", "La sugerencia no existe.");
  return s;
}

/** Utilizable para Usar/Corregir: con texto, no EX-01, revisada (EX-08) y GENERADA/ACEPTADA. */
function exigirUtilizable(s: SugerenciaDetalle): void {
  if (!s.anonimizacion_ok) throw new ErrorApi(409, "SUGERENCIA_EN_REVISION", "La sugerencia todavía está en revisión de anonimización.");
  if (!s.texto || s.sin_informacion) throw new ErrorApi(409, "SUGERENCIA_SIN_TEXTO", "La sugerencia no tiene texto para usar.");
  if (s.estado !== "GENERADA" && s.estado !== "ACEPTADA") {
    throw new ErrorApi(409, "SUGERENCIA_NO_DISPONIBLE", "La sugerencia ya no está disponible.");
  }
}

function revisar(textoRevisado: string): string {
  const t = texto(textoRevisado, "texto_revisado", LARGO_TEXTO) ?? "";
  if (t.includes("⟦") || t.includes("⟧")) {
    throw invalido("MARCAS_SIN_RESOLVER", "El texto revisado todavía tiene fragmentos marcados.", "texto_revisado");
  }
  const anon = anonimizar(t).texto;
  if (NOMBRES_MOCK.test(anon)) {
    throw invalido("ANONIMIZACION_INSEGURA", "El texto revisado sigue sin ser seguro.", "texto_revisado");
  }
  return anon;
}

export async function accionSugerenciaMock(id: string, sid: string, cuerpo: AccionSugerenciaCuerpo): Promise<ConsultaDetalle> {
  if (cuerpo.accion === "ACEPTAR") {
    const c = await preparar(id, ["EN_ANALISIS"], cuerpo.version_esperada);
    const s = sugerenciaDe(c, sid);
    exigirUtilizable(s);
    s.estado = "ACEPTADA";
    return transicionar(c, null);
  }
  const c = await preparar(id, ["EN_ANALISIS", "PENDIENTE_SUGERENCIA", "REVISION_ANONIMIZACION"], cuerpo.version_esperada);
  const s = sugerenciaDe(c, sid);
  texto(cuerpo.motivo, "motivo", LARGO_MOTIVO, false); // se valida; el mock no guarda motivo_descarte
  if (s.estado !== "GENERADA" && s.estado !== "ACEPTADA") {
    throw new ErrorApi(409, "SUGERENCIA_NO_DISPONIBLE", "La sugerencia ya no está disponible.");
  }
  if (c.estado === "REVISION_ANONIMIZACION") {
    if (s.anonimizacion_ok) throw new ErrorApi(409, "SUGERENCIA_NO_DISPONIBLE", "La sugerencia ya no está disponible.");
    s.texto = null; // el texto marcado se borra, no se libera
  }
  s.estado = "DESCARTADA";
  return transicionar(c, c.estado === "REVISION_ANONIMIZACION" ? "EN_ANALISIS" : null);
}

export async function revisarSugerenciaMock(id: string, sid: string, cuerpo: RevisionAnonimizacionCuerpo): Promise<ConsultaDetalle> {
  const c = await preparar(id, ["REVISION_ANONIMIZACION"], cuerpo.version_esperada);
  const s = sugerenciaDe(c, sid);
  if (s.estado !== "GENERADA" || s.anonimizacion_ok) {
    throw new ErrorApi(409, "SUGERENCIA_NO_DISPONIBLE", "La sugerencia ya no está disponible.");
  }
  if (!s.texto) throw new ErrorApi(409, "SUGERENCIA_SIN_TEXTO", "La sugerencia no tiene texto.");
  s.texto = revisar(cuerpo.texto_revisado);
  s.anonimizacion_ok = true;
  return transicionar(c, "EN_ANALISIS");
}

export async function revisarEntradaMock(id: string, cuerpo: RevisionAnonimizacionCuerpo): Promise<ConsultaDetalle> {
  const c = await preparar(id, ["REVISION_ANONIMIZACION"], cuerpo.version_esperada);
  if (c.anonimizacion.completa) {
    throw new ErrorApi(409, "TRANSICION_INVALIDA", "La consulta no admite esta acción en su estado actual.", "estado");
  }
  c.texto_anonimizado = revisar(cuerpo.texto_revisado);
  c.anonimizacion = { ...c.anonimizacion, completa: true, motivos: [], revisada_manualmente: true };
  return transicionar(c, "EN_ANALISIS");
}

export async function derivarConsultaMock(id: string, cuerpo: DerivacionCrear): Promise<ConsultaDetalle> {
  const c = await preparar(id, ["EN_ANALISIS", "PENDIENTE_SUGERENCIA"], cuerpo.version_esperada);
  const area = CATALOGOS_MOCK.area_nivel2.find((a) => a.id === cuerpo.area_destino_id);
  if (!area) throw invalido("AREA_DESTINO_INVALIDA", "El área de destino no existe o no está activa.", "area_destino_id");
  const motivo = texto(cuerpo.motivo, "motivo", LARGO_MOTIVO) ?? "";
  c.derivaciones = [
    ...c.derivaciones,
    {
      id: uuid(),
      area_destino_id: area.id,
      area_destino_codigo: area.codigo,
      motivo,
      fecha_envio: new Date().toISOString(),
      fecha_retorno: null,
      respuesta_nivel_2: null,
      observacion: null,
    },
  ];
  return transicionar(c, "DERIVADA");
}

export async function registrarRetornoMock(id: string, did: string, cuerpo: RetornoNivel2): Promise<ConsultaDetalle> {
  const c = await preparar(id, ["DERIVADA"], cuerpo.version_esperada);
  const d = c.derivaciones.find((x) => x.id === did);
  if (!d) throw new ErrorApi(404, "NO_ENCONTRADO", "La derivación no existe.");
  if (d.fecha_retorno) throw new ErrorApi(409, "DERIVACION_YA_RESPONDIDA", "La derivación ya tiene una respuesta de Nivel 2.");
  d.respuesta_nivel_2 = texto(cuerpo.respuesta_nivel_2, "respuesta_nivel_2", LARGO_TEXTO);
  d.observacion = texto(cuerpo.observacion, "observacion", LARGO_MOTIVO, false);
  d.fecha_retorno = new Date().toISOString();
  return transicionar(c, "EN_ANALISIS");
}

export async function registrarRespuestaMock(id: string, cuerpo: RespuestaCrear): Promise<ConsultaDetalle> {
  const estados: EstadoConsulta[] = cuerpo.origen === "MANUAL" ? ["EN_ANALISIS", "PENDIENTE_SUGERENCIA"] : ["EN_ANALISIS"];
  const c = await preparar(id, estados, cuerpo.version_esperada);
  if (c.respuesta) throw new ErrorApi(409, "TRANSICION_INVALIDA", "La consulta ya tiene una respuesta.", "estado");
  const t = texto(cuerpo.texto, "texto", LARGO_TEXTO) ?? "";
  const motivo = texto(cuerpo.motivo, "motivo", LARGO_MOTIVO, false);
  let marca: string | null = null;
  let sugerenciaId: string | null = null;
  if ((cuerpo.origen === "MANUAL" || cuerpo.origen === "NIVEL_2") && cuerpo.sugerencia_id) {
    throw invalido("ORIGEN_INCONSISTENTE", "Este origen no admite una sugerencia.", "sugerencia_id");
  }
  if (cuerpo.origen === "ACEPTADA" || cuerpo.origen === "CORREGIDA") {
    if (!cuerpo.sugerencia_id) throw invalido("ORIGEN_INCONSISTENTE", "Falta la sugerencia.", "sugerencia_id");
    const s = sugerenciaDe(c, cuerpo.sugerencia_id);
    exigirUtilizable(s);
    const igual = t === (s.texto ?? "").trim();
    if (cuerpo.origen === "ACEPTADA" && !igual) throw invalido("ORIGEN_INCONSISTENTE", "El texto no es el de la sugerencia.", "texto");
    if (cuerpo.origen === "CORREGIDA" && igual) throw invalido("ORIGEN_INCONSISTENTE", "El texto es igual al de la sugerencia.", "texto");
    if (s.avisos.includes("BAJA_CONFIANZA")) {
      if (!cuerpo.confirmo_baja_confianza) {
        throw invalido("CONFIRMACION_REQUERIDA", "Confirmá que revisaste la respuesta.", "confirmo_baja_confianza");
      }
      marca = "CONTROL_SUPERVISOR";
    }
    // La marca es automática: si se manda, tiene que coincidir con la que corresponde (docs/05).
    if (cuerpo.marca_codigo !== undefined && cuerpo.marca_codigo !== marca) {
      throw invalido("MARCA_INVALIDA", "La marca no corresponde al origen de la respuesta.", "marca_codigo");
    }
    s.estado = cuerpo.origen === "ACEPTADA" ? "ACEPTADA" : "CORREGIDA";
    sugerenciaId = s.id;
  } else if (cuerpo.origen === "MANUAL") {
    if (!cuerpo.marca_codigo || !MARCAS_MANUALES.includes(cuerpo.marca_codigo)) {
      throw invalido("MARCA_INVALIDA", "Elegí una marca de resolución válida.", "marca_codigo");
    }
    if (!motivo) throw invalido("MOTIVO_OBLIGATORIO", "La resolución manual necesita un motivo.", "motivo");
    marca = cuerpo.marca_codigo;
    for (const s of c.sugerencias) if (s.estado === "GENERADA" || s.estado === "ACEPTADA") s.estado = "DESCARTADA";
  } else {
    if (!c.derivaciones.some((d) => d.fecha_retorno)) {
      throw invalido("ORIGEN_INCONSISTENTE", "No hay un retorno de Nivel 2 registrado.");
    }
    marca = "RESOLUCION_NIVEL_2";
    if (cuerpo.marca_codigo !== undefined && cuerpo.marca_codigo !== marca) {
      throw invalido("MARCA_INVALIDA", "La marca no corresponde al origen de la respuesta.", "marca_codigo");
    }
  }
  c.respuesta = {
    id: uuid(),
    sugerencia_id: sugerenciaId,
    texto: t,
    origen: cuerpo.origen,
    marca_codigo: marca,
    motivo,
    operador_id: OPERADOR_MOCK,
    fecha_envio: new Date().toISOString(),
    conocimiento_estado: cuerpo.origen === "ACEPTADA" ? null : "PENDIENTE_APROBACION",
  };
  return transicionar(c, "RESPONDIDA");
}

export async function cerrarConsultaMock(id: string, cuerpo: CierreConsulta): Promise<ConsultaDetalle> {
  const c = await preparar(id, ["RESPONDIDA"], cuerpo.version_esperada);
  c.fecha_cierre = new Date().toISOString();
  return transicionar(c, "CERRADA");
}

export async function reabrirConsultaMock(id: string, cuerpo: Reapertura): Promise<ConsultaDetalle> {
  const c = await preparar(id, ["RESPONDIDA"], cuerpo.version_esperada);
  const motivo = texto(cuerpo.motivo, "motivo", LARGO_MOTIVO) ?? "";
  if (c.respuesta) {
    const vieja = { ...c.respuesta, motivo_descarte: motivo, descartada_por: OPERADOR_MOCK, descartada_en: new Date().toISOString() };
    if (vieja.conocimiento_estado) vieja.conocimiento_estado = "DADA_DE_BAJA";
    c.respuestas_descartadas = [vieja, ...(c.respuestas_descartadas ?? [])];
  }
  c.respuesta = null;
  for (const s of c.sugerencias) s.estado = "DESCARTADA";
  return transicionar(c, "EN_ANALISIS");
}
