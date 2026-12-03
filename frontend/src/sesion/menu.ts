import type { ClaveMenu } from "../api/tipos";

export interface EntradaMenu {
  clave: ClaveMenu;
  etiqueta: string;
  ruta: string;
  /** Pantalla de docs/08-ux-pantallas.md. */
  pantalla: string;
}

/** Catálogo de entradas posibles; cuáles se muestran lo decide `menu` de `/sesion/yo`. */
export const ENTRADAS_MENU: readonly EntradaMenu[] = [
  { clave: "consultas", etiqueta: "Bandeja de consultas", ruta: "/consultas", pantalla: "1" },
  { clave: "nueva_consulta", etiqueta: "Nueva consulta", ruta: "/consultas/nueva", pantalla: "2" },
  { clave: "aprobaciones", etiqueta: "Bandeja de aprobación", ruta: "/aprobaciones", pantalla: "6" },
  { clave: "documentos", etiqueta: "Documentos", ruta: "/documentos", pantalla: "7" },
  { clave: "tablero", etiqueta: "Tablero", ruta: "/tablero", pantalla: "8" },
  { clave: "auditoria", etiqueta: "Auditoría", ruta: "/auditoria", pantalla: "9" },
];
