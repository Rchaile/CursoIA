/** Datos ficticios del tablero y la auditoría para `npm run dev` sin backend. */
import type { Faltantes, Indicadores, Pagina, RegistroAuditoria, UsuarioAuditoria } from "../tipos";

const USUARIO = { id: "00000000-0000-4000-8000-000000000001", nombre: "Operador Uno" };

export async function indicadoresMock(): Promise<Indicadores> {
  return {
    total: 48,
    por_estado: { ABIERTA: 3, PENDIENTE_SUGERENCIA: 1, EN_ANALISIS: 6, REVISION_ANONIMIZACION: 1, DERIVADA: 4, RESPONDIDA: 8, CERRADA: 25 },
    respondidas: 33,
    por_origen: { ACEPTADA: 19, CORREGIDA: 7, MANUAL: 4, NIVEL_2: 3 },
    minutos_medios_respuesta: 12.4,
    aceptadas: { cantidad: 19, porcentaje: 57.6 },
    derivadas: { cantidad: 7, porcentaje: 14.6 },
    reabiertas: { cantidad: 3, porcentaje: 6.3 },
  };
}

export async function faltantesMock(): Promise<Faltantes> {
  const id = "0c5e2f10-0000-4000-8000-000000001024";
  return {
    total: 2,
    items: [
      { consulta_id: id, numero: 1024, asunto: "Reintegro de prótesis", estado: "DERIVADA", motivo: "SIN_DOCUMENTACION", fecha: "2026-12-10T14:05:00Z" },
      { consulta_id: id, numero: 1019, asunto: "Rechazo B-412 al autorizar", estado: "RESPONDIDA", motivo: "BAJA_CONFIANZA", fecha: "2026-12-09T12:30:00Z" },
    ],
  };
}

export async function auditoriaMock(pagina: number, tamano: number): Promise<Pagina<RegistroAuditoria>> {
  const base = { ip: "172.18.0.1", valor_anterior: null };
  return {
    pagina,
    tamano,
    total: 3,
    items: [
      { ...base, id: 3, usuario_id: USUARIO.id, usuario_nombre: USUARIO.nombre, fecha_hora: "2026-12-10T14:05:00Z", accion: "SUGERENCIA_GENERADA", entidad: "sugerencia", entidad_id: "0c5e2f10-0000-4000-8000-000000001024", valor_nuevo: { estado: "EN_ANALISIS", codigo: "OK", cantidad: 0 } },
      { ...base, id: 2, ip: null, usuario_id: null, usuario_nombre: null, fecha_hora: "2026-12-10T13:00:00Z", accion: "VERSION_PROCESADA", entidad: "documento_version", entidad_id: "2b000000-0000-4000-8000-000000000031", valor_nuevo: { estado: "INDEXADA", motivo_codigo: null, cantidad: 12 } },
      { ...base, id: 1, usuario_id: USUARIO.id, usuario_nombre: USUARIO.nombre, fecha_hora: "2026-12-10T12:58:00Z", accion: "LOGIN_OK", entidad: "usuario", entidad_id: USUARIO.id, valor_nuevo: { perfil: "OPERADOR" } },
    ],
  };
}

export async function usuariosAuditoriaMock(): Promise<UsuarioAuditoria[]> {
  return [USUARIO];
}
