/** T-22 · El mock de resolución respeta la máquina de estados de docs/04 (la demo corre sin backend). */
import { beforeEach, describe, expect, it } from "vitest";
import { ErrorApi } from "../client";
import type { ConsultaDetalle } from "../tipos";
import {
  accionSugerenciaMock,
  cerrarConsultaMock,
  derivarConsultaMock,
  modificarConsultaMock,
  obtenerConsultaMock,
  pedirSugerenciaMock,
  registrarRespuestaMock,
  registrarRetornoMock,
  registrarConsultaMock,
  reiniciarConsultasMock,
  revisarEntradaMock,
  revisarSugerenciaMock,
} from "./consultas";

const id = (numero: number) => `0c5e2f10-0000-4000-8000-00000000${String(numero).padStart(4, "0")}`;

async function codigoDe(promesa: Promise<unknown>): Promise<string> {
  try {
    await promesa;
    return "OK";
  } catch (e) {
    return e instanceof ErrorApi ? `${e.status} ${e.codigo}` : "otro";
  }
}

const textoDe = (c: ConsultaDetalle) => c.sugerencias[0]?.texto ?? "";

beforeEach(() => reiniciarConsultasMock());

describe("mock de resolución", () => {
  it("usar → RESPONDIDA → cerrar → CERRADA; versión que avanza y 409 con versión vieja", async () => {
    const c = await obtenerConsultaMock(id(1024));
    const s = c.sugerencias[0]!;
    const r = await registrarRespuestaMock(c.id, { texto: textoDe(c), origen: "ACEPTADA", sugerencia_id: s.id, version_esperada: c.version });
    expect(r.estado).toBe("RESPONDIDA");
    expect(r.sugerencias[0]?.estado).toBe("ACEPTADA");
    expect(r.version).toBe(c.version + 1);
    expect(await codigoDe(cerrarConsultaMock(c.id, { version_esperada: c.version }))).toBe("409 CONFLICTO_CONCURRENTE");
    const cerrada = await cerrarConsultaMock(c.id, { version_esperada: r.version });
    expect(cerrada.estado).toBe("CERRADA");
    expect(cerrada.fecha_cierre).not.toBeNull();
    expect(await codigoDe(cerrarConsultaMock(c.id, {}))).toBe("409 TRANSICION_INVALIDA");
  });

  it("corregir: texto igual → ORIGEN_INCONSISTENTE; distinto → CORREGIDA y propone conocimiento", async () => {
    const c = await obtenerConsultaMock(id(1024));
    const sid = c.sugerencias[0]!.id;
    expect(await codigoDe(registrarRespuestaMock(c.id, { texto: textoDe(c), origen: "CORREGIDA", sugerencia_id: sid }))).toBe(
      "422 ORIGEN_INCONSISTENTE",
    );
    const r = await registrarRespuestaMock(c.id, { texto: "Otro texto", origen: "CORREGIDA", sugerencia_id: sid });
    expect(r.respuesta?.origen).toBe("CORREGIDA");
    expect(r.respuesta?.conocimiento_estado).toBe("PENDIENTE_APROBACION");
    expect(r.sugerencias[0]?.estado).toBe("CORREGIDA");
  });

  it("EX-07: baja confianza exige confirmación y deja CONTROL_SUPERVISOR", async () => {
    const c = await obtenerConsultaMock(id(1019));
    const sid = c.sugerencias[0]!.id;
    expect(await codigoDe(registrarRespuestaMock(c.id, { texto: textoDe(c), origen: "ACEPTADA", sugerencia_id: sid }))).toBe(
      "422 CONFIRMACION_REQUERIDA",
    );
    const r = await registrarRespuestaMock(c.id, { texto: textoDe(c), origen: "ACEPTADA", sugerencia_id: sid, confirmo_baja_confianza: true });
    expect(r.respuesta?.marca_codigo).toBe("CONTROL_SUPERVISOR");
  });

  it("manual desde PENDIENTE_SUGERENCIA: marca y motivo obligatorios; otro origen → 409", async () => {
    const c = await obtenerConsultaMock(id(1023));
    expect(await codigoDe(registrarRespuestaMock(c.id, { texto: "x", origen: "NIVEL_2" }))).toBe("409 TRANSICION_INVALIDA");
    expect(await codigoDe(registrarRespuestaMock(c.id, { texto: "x", origen: "MANUAL", motivo: "m" }))).toBe("422 MARCA_INVALIDA");
    expect(await codigoDe(registrarRespuestaMock(c.id, { texto: "x", origen: "MANUAL", marca_codigo: "SIN_DOCUMENTACION" }))).toBe(
      "422 MOTIVO_OBLIGATORIO",
    );
    const r = await registrarRespuestaMock(c.id, { texto: "x", origen: "MANUAL", marca_codigo: "SIN_DOCUMENTACION", motivo: "m" });
    expect(r.estado).toBe("RESPONDIDA");
  });

  it("derivar → DERIVADA → retorno → EN_ANALISIS → responder NIVEL_2 con marca automática", async () => {
    const c = await obtenerConsultaMock(id(1024));
    expect(await codigoDe(derivarConsultaMock(c.id, { area_destino_id: 11, motivo: "m" }))).toBe("422 AREA_DESTINO_INVALIDA");
    expect(await codigoDe(registrarRespuestaMock(c.id, { texto: "x", origen: "NIVEL_2" }))).toBe("422 ORIGEN_INCONSISTENTE");
    const d = await derivarConsultaMock(c.id, { area_destino_id: 31, motivo: "m" });
    expect(d.estado).toBe("DERIVADA");
    const did = d.derivaciones[0]!.id;
    expect(await codigoDe(registrarRespuestaMock(c.id, { texto: "x", origen: "MANUAL" }))).toBe("409 TRANSICION_INVALIDA");
    const r = await registrarRetornoMock(c.id, did, { respuesta_nivel_2: "Lo resolvió Sistemas." });
    expect(r.estado).toBe("EN_ANALISIS");
    expect(await codigoDe(registrarRetornoMock(c.id, did, { respuesta_nivel_2: "otra" }))).toBe("409 TRANSICION_INVALIDA");
    const n2 = await registrarRespuestaMock(c.id, { texto: "Lo resolvió Sistemas.", origen: "NIVEL_2" });
    expect(n2.respuesta?.marca_codigo).toBe("RESOLUCION_NIVEL_2");
  });

  it("EX-08: no se puede usar sin revisar; revisión con marcas o insegura → 422; segura → EN_ANALISIS", async () => {
    const c = await obtenerConsultaMock(id(1020));
    const sid = c.sugerencias[0]!.id;
    expect(await codigoDe(registrarRespuestaMock(c.id, { texto: textoDe(c), origen: "ACEPTADA", sugerencia_id: sid }))).toBe(
      "409 TRANSICION_INVALIDA",
    );
    expect(await codigoDe(revisarSugerenciaMock(c.id, sid, { texto_revisado: textoDe(c) }))).toBe("422 MARCAS_SIN_RESOLVER");
    expect(await codigoDe(revisarSugerenciaMock(c.id, sid, { texto_revisado: "Llamá a Juan Pérez." }))).toBe("422 ANONIMIZACION_INSEGURA");
    const r = await revisarSugerenciaMock(c.id, sid, { texto_revisado: "Comunicate con la filial [F1]." });
    expect(r.estado).toBe("EN_ANALISIS");
    expect(r.sugerencias[0]?.anonimizacion_ok).toBe(true);
  });

  it("EX-08 descartada: borra el texto marcado y pasa a EN_ANALISIS", async () => {
    const c = await obtenerConsultaMock(id(1020));
    const r = await accionSugerenciaMock(c.id, c.sugerencias[0]!.id, { accion: "DESCARTAR" });
    expect(r.estado).toBe("EN_ANALISIS");
    expect(r.sugerencias[0]?.texto).toBeNull();
    expect(r.sugerencias[0]?.estado).toBe("DESCARTADA");
  });

  it("entrada incompleta: revisión insegura → 422; segura → completa y EN_ANALISIS", async () => {
    const c = await obtenerConsultaMock(id(1022));
    expect(await codigoDe(revisarEntradaMock(c.id, { texto_revisado: "La madre se llama María." }))).toBe("422 ANONIMIZACION_INSEGURA");
    const r = await revisarEntradaMock(c.id, { texto_revisado: "Pide el alta de su grupo familiar." });
    expect(r.estado).toBe("EN_ANALISIS");
    expect(r.anonimizacion.completa).toBe(true);
  });

  it("MOCK-409: la primera acción simula a otro operador; tras recargar, funciona", async () => {
    const c = await obtenerConsultaMock(id(1017));
    const sid = c.sugerencias[0]!.id;
    const cuerpo = { texto: textoDe(c), origen: "ACEPTADA" as const, sugerencia_id: sid, version_esperada: c.version };
    expect(await codigoDe(registrarRespuestaMock(c.id, cuerpo))).toBe("409 CONFLICTO_CONCURRENTE");
    const recargada = await obtenerConsultaMock(c.id);
    const r = await registrarRespuestaMock(c.id, { ...cuerpo, version_esperada: recargada.version });
    expect(r.estado).toBe("RESPONDIDA");
  });
});

describe("Mock · asunto de la consulta", () => {
  const base = { fecha_problema: "2025-08-10", canal_id: 1, area_id: 11, modulo_id: 1, solicitante: "Filial", texto: "Texto." };

  it("rechaza nombres y números de 7-8 dígitos con 422 ASUNTO_CON_DATOS_PERSONALES", async () => {
    for (const asunto of ["Problema de Juan", "Consulta de Pérez", "Madre María", "Afiliado 30123456", "DNI 28.555.111"]) {
      expect(await codigoDe(registrarConsultaMock({ ...base, asunto }))).toBe("422 ASUNTO_CON_DATOS_PERSONALES");
    }
  });

  it("valida el largo (3 a 120) y guarda el asunto recortado", async () => {
    expect(await codigoDe(registrarConsultaMock({ ...base, asunto: "ab" }))).toBe("422 DATOS_INVALIDOS");
    expect(await codigoDe(registrarConsultaMock({ ...base, asunto: "a".repeat(121) }))).toBe("422 DATOS_INVALIDOS");
    const c = await registrarConsultaMock({ ...base, asunto: "  Cobertura de prótesis " });
    expect(c.asunto).toBe("Cobertura de prótesis");
  });

  it("las consultas sembradas tienen asunto y alguna no", async () => {
    expect((await obtenerConsultaMock(id(1025))).asunto).toBe("Error al cargar orden de práctica");
    expect((await obtenerConsultaMock(id(1018))).asunto).toBeNull();
  });
});

describe("mock de edición y re-pedido (ajuste 2026-12-05)", () => {
  const alta = (texto: string) =>
    registrarConsultaMock({
      asunto: "Rechazo B-412",
      fecha_problema: "2025-08-10",
      canal_id: 1,
      area_id: 11,
      modulo_id: 1,
      solicitante: "Filial Sintética",
      texto,
    });

  it("editar: valida como el alta, sube la versión, 409 con versión vieja y en estado no editable", async () => {
    const c = await alta("Rechazo B-412 sin datos.");
    expect(await codigoDe(modificarConsultaMock(c.id, { fecha_problema: "2999-01-01", version_esperada: c.version }))).toBe(
      "422 FECHA_PROBLEMA_FUTURA",
    );
    expect(await codigoDe(modificarConsultaMock(c.id, { asunto: "Problema de Juan", version_esperada: c.version }))).toBe(
      "422 ASUNTO_CON_DATOS_PERSONALES",
    );
    expect(await codigoDe(modificarConsultaMock(c.id, { modulo_id: 999, version_esperada: c.version }))).toBe("422 MODULO_INVALIDO");
    const e = await modificarConsultaMock(c.id, { solicitante: "Filial Sur", version_esperada: c.version });
    expect(e.solicitante).toBe("Filial Sur");
    expect(e.version).toBe(c.version + 1);
    expect(await codigoDe(modificarConsultaMock(c.id, { solicitante: "Otra", version_esperada: c.version }))).toBe("409 CONFLICTO_CONCURRENTE");
    const cerrada = await obtenerConsultaMock(id(1021));
    expect(cerrada.estado).toBe("CERRADA");
    expect(await codigoDe(modificarConsultaMock(cerrada.id, { solicitante: "X", version_esperada: cerrada.version }))).toBe(
      "409 TRANSICION_INVALIDA",
    );
  });

  it("cambiar el texto descarta la sugerencia vigente; texto incompleto → REVISION_ANONIMIZACION", async () => {
    const c = await obtenerConsultaMock(id(1024));
    expect(c.sugerencias[0]?.estado).toBe("GENERADA");
    const e = await modificarConsultaMock(c.id, { texto: "Texto nuevo del problema.", version_esperada: c.version });
    expect(e.sugerencias[0]?.estado).toBe("DESCARTADA");
    expect(e.estado).toBe("EN_ANALISIS");
    const r = await modificarConsultaMock(c.id, { texto: "MOCK-INCOMPLETA otra vez", version_esperada: e.version });
    expect(r.estado).toBe("REVISION_ANONIMIZACION");
    expect(r.anonimizacion.completa).toBe(false);
  });

  it("re-pedido en EN_ANALISIS: tras EX-01 se admite y reemplaza; con una utilizable → 409", async () => {
    const c = await alta("Consulta MOCK-EX01 sintética.");
    const r1 = await pedirSugerenciaMock(c.id, false);
    expect(r1.estado_consulta).toBe("EN_ANALISIS");
    expect(r1.sin_informacion).toBe(true);
    const antes = await obtenerConsultaMock(c.id);
    // Se corrige el texto (descarta lo vigente) y se vuelve a pedir: ahora sale una sugerencia OK.
    const e = await modificarConsultaMock(c.id, { texto: "Consulta sintética corregida.", version_esperada: antes.version });
    await pedirSugerenciaMock(c.id, true);
    const despues = await obtenerConsultaMock(c.id);
    expect(despues.sugerencias).toHaveLength(2);
    expect(despues.sugerencias[0]?.estado).toBe("GENERADA");
    expect(despues.sugerencias[1]?.estado).toBe("DESCARTADA");
    expect(despues.version).toBe(e.version + 1);
    expect(await codigoDe(pedirSugerenciaMock(c.id, true))).toBe("409 ESTADO_NO_ADMITE_SUGERENCIA");
  }, 10_000);

  it("revisar la entrada a mano marca `revisada_manualmente` (sin IA) y editar el texto la quita", async () => {
    const c = await obtenerConsultaMock(id(1022));
    expect(c.anonimizacion.revisada_manualmente).toBe(false);
    const r = await revisarEntradaMock(c.id, { texto_revisado: "Pide el alta de su grupo familiar.", version_esperada: c.version });
    expect(r.estado).toBe("EN_ANALISIS");
    expect(r.anonimizacion.revisada_manualmente).toBe(true);
    expect(await codigoDe(pedirSugerenciaMock(c.id, true))).toBe("409 ESTADO_NO_ADMITE_SUGERENCIA");
    const e = await modificarConsultaMock(c.id, { texto: "Pide el alta del grupo familiar.", version_esperada: r.version });
    expect(e.anonimizacion.revisada_manualmente).toBe(false);
  });
});
