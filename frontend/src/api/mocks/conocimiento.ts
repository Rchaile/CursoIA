/**
 * MOCK de la bandeja de aprobación (docs/05 "Conocimiento") para `npm run dev` sin backend. Datos sintéticos en
 * memoria. El usuario del mock es `supervisor1` / `referente1`; los casos con `es_propia` simulan los suyos.
 *
 * Cómo provocar cada caso en la demo:
 * - Propia (consulta 1018): los botones quedan deshabilitados; el backend igual respondería 403 SEGREGACION_FUNCIONES.
 * - Aprobar el caso de la consulta 1009: queda "Pendiente de indexar" ~5 s y luego indexado.
 * - Rechazar con un número de 7 u 8 dígitos: se guarda con el marcador <DNI>. Con el texto "MOCK-422": 422
 *   MOTIVO_CON_DATOS_PERSONALES.
 * - Casos de la consulta 1004: 409 TRANSICION_INVALIDA (otra persona lo revisó antes).
 */
import { ErrorApi } from "../client";
import type { CasoConocimiento, EstadoConocimiento, Pagina } from "../tipos";

const RETARDO_MS = 300;
const INDEXACION_MS = 5000;
const REVISOR = { id: "00000000-0000-4000-8000-000000000002", nombre: "Supervisor Uno" };

function caso(parcial: Partial<CasoConocimiento> & Pick<CasoConocimiento, "id" | "consulta_numero">): CasoConocimiento {
  return {
    estado: "PENDIENTE_APROBACION",
    modulo_id: 1,
    pregunta_anonimizada: "El afiliado <DNI> no puede autorizar una práctica: el sistema muestra un error de validación.",
    respuesta: "Verificá que el afiliado figure activo en padrón y reenviá la autorización desde Autorizaciones > Nueva.\nSi el error persiste, derivá a Nivel 2.",
    origen: "CORREGIDA",
    marca_codigo: null,
    autor: { id: "00000000-0000-4000-8000-000000000001", nombre: "Operador Uno" },
    es_propia: false,
    revisor: null,
    fecha_revision: null,
    motivo_rechazo: null,
    indexado: false,
    creado_en: "2026-12-03T14:20:00-03:00",
    ...parcial,
  };
}

const INICIAL: CasoConocimiento[] = [
  caso({ id: "5a000000-0000-4000-8000-000000001009", consulta_numero: 1009 }),
  caso({
    id: "5a000000-0000-4000-8000-000000001012",
    consulta_numero: 1012,
    origen: "MANUAL",
    marca_codigo: "RESOLUCION_MANUAL",
    modulo_id: 2,
    pregunta_anonimizada: "Consulta sobre el reintegro de una factura de <NOMBRE>.",
    respuesta: "El reintegro se gestiona con la factura original y el formulario R-2.",
    creado_en: "2026-12-02T10:05:00-03:00",
  }),
  caso({
    id: "5a000000-0000-4000-8000-000000001018",
    consulta_numero: 1018,
    es_propia: true,
    origen: "NIVEL_2",
    marca_codigo: "RESOLUCION_NIVEL_2",
    autor: { id: REVISOR.id, nombre: REVISOR.nombre },
    creado_en: "2026-12-04T09:00:00-03:00",
  }),
  caso({
    id: "5a000000-0000-4000-8000-000000001004",
    consulta_numero: 1004,
    pregunta_anonimizada: "Error al cargar un trámite. MOCK-409",
    creado_en: "2026-12-01T16:40:00-03:00",
  }),
  caso({
    id: "5a000000-0000-4000-8000-000000001001",
    consulta_numero: 1001,
    estado: "APROBADA",
    revisor: { id: "00000000-0000-4000-8000-000000000003", nombre: "Referente Uno" },
    fecha_revision: "2026-12-02T11:00:00-03:00",
    indexado: true,
    creado_en: "2026-11-30T09:10:00-03:00",
  }),
  caso({
    id: "5a000000-0000-4000-8000-000000001002",
    consulta_numero: 1002,
    estado: "RECHAZADA",
    revisor: REVISOR,
    fecha_revision: "2026-12-02T12:30:00-03:00",
    motivo_rechazo: "La respuesta menciona al afiliado <DNI> y no aclara el circuito. Reformular.",
    creado_en: "2026-11-30T15:00:00-03:00",
  }),
];

let casos: CasoConocimiento[] = INICIAL.map((c) => ({ ...c }));

function esperar(): Promise<void> {
  return new Promise((resolver) => setTimeout(resolver, RETARDO_MS));
}

function buscar(id: string): CasoConocimiento {
  const c = casos.find((x) => x.id === id);
  if (!c) throw new ErrorApi(404, "NO_ENCONTRADO", "No encontramos lo que buscabas.");
  return c;
}

function reemplazar(nuevo: CasoConocimiento): CasoConocimiento {
  casos = casos.map((c) => (c.id === nuevo.id ? nuevo : c));
  return { ...nuevo };
}

/** Controles que repite el backend antes de cambiar nada. */
function exigirRevisable(c: CasoConocimiento, accion: "aprobar" | "rechazar"): void {
  if (c.es_propia) {
    throw new ErrorApi(403, "SEGREGACION_FUNCIONES", `No podés ${accion} un caso que redactaste vos.`);
  }
  if (c.estado !== "PENDIENTE_APROBACION" || c.pregunta_anonimizada.includes("MOCK-409")) {
    if (c.estado === "PENDIENTE_APROBACION") casos = casos.map((x) => (x.id === c.id ? { ...x, estado: "APROBADA", revisor: REVISOR } : x));
    throw new ErrorApi(409, "TRANSICION_INVALIDA", "El caso ya fue revisado.", "estado");
  }
}

export async function listarCasosMock(estado: EstadoConocimiento | undefined, pagina: number, tamano: number): Promise<Pagina<CasoConocimiento>> {
  await esperar();
  const filtrados = casos.filter((c) => c.estado === (estado ?? "PENDIENTE_APROBACION"));
  const desde = (pagina - 1) * tamano;
  return { items: filtrados.slice(desde, desde + tamano).map((c) => ({ ...c })), total: filtrados.length, pagina, tamano };
}

export async function obtenerCasoMock(id: string): Promise<CasoConocimiento> {
  await esperar();
  return { ...buscar(id) };
}

export async function aprobarCasoMock(id: string): Promise<CasoConocimiento> {
  await esperar();
  const c = buscar(id);
  exigirRevisable(c, "aprobar");
  const aprobado = reemplazar({ ...c, estado: "APROBADA", revisor: REVISOR, fecha_revision: new Date().toISOString(), indexado: false });
  setTimeout(() => {
    casos = casos.map((x) => (x.id === id ? { ...x, indexado: true } : x));
  }, INDEXACION_MS);
  return aprobado;
}

export async function rechazarCasoMock(id: string, motivo: string): Promise<CasoConocimiento> {
  await esperar();
  const c = buscar(id);
  exigirRevisable(c, "rechazar");
  if (motivo.includes("MOCK-422")) {
    throw new ErrorApi(
      422,
      "MOTIVO_CON_DATOS_PERSONALES",
      "No pudimos quitar del todo los datos personales del motivo. Reescribilo sin nombres ni números de documento.",
      "motivo",
    );
  }
  const anonimo = motivo.trim().replace(/\b\d{7,8}\b/g, "<DNI>");
  return reemplazar({ ...c, estado: "RECHAZADA", revisor: REVISOR, fecha_revision: new Date().toISOString(), motivo_rechazo: anonimo });
}
