/** Auditoría (docs/05, perfil AUDITOR). Solo lectura: la tabla es de solo inserción. */
import { pedir } from "./client";
import { usarMocks } from "./config";
import { auditoriaMock, usuariosAuditoriaMock } from "./mocks/t27";
import type { Pagina, RegistroAuditoria, UsuarioAuditoria } from "./tipos";

export interface FiltrosAuditoria {
  usuario?: string;
  accion?: string;
  desde?: string;
  hasta?: string;
  pagina: number;
  tamano: number;
}

export async function listarAuditoria(f: FiltrosAuditoria, signal?: AbortSignal): Promise<Pagina<RegistroAuditoria>> {
  if (usarMocks()) return auditoriaMock(f.pagina, f.tamano);
  return pedir<Pagina<RegistroAuditoria>>("/auditoria", { query: { ...f }, signal });
}

export async function listarUsuariosAuditoria(signal?: AbortSignal): Promise<UsuarioAuditoria[]> {
  if (usarMocks()) return usuariosAuditoriaMock();
  return pedir<UsuarioAuditoria[]>("/auditoria/usuarios", { signal });
}
