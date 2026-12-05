/**
 * MOCK de `GET /catalogos/{tipo}` para `npm run dev` sin backend. Valores de `app/scripts/seed_datos.py`
 * (datos sintéticos). FAR y PRE están fuera del piloto: sirven para mostrar EX-10.
 */
import type { ItemCatalogo, TipoCatalogo } from "../tipos";

export const CATALOGOS_MOCK: Record<TipoCatalogo, ItemCatalogo[]> = {
  canal: [
    { id: 1, codigo: "TELEFONO", nombre: "Teléfono" },
    { id: 2, codigo: "CORREO", nombre: "Correo" },
    { id: 3, codigo: "TICKET", nombre: "Ticket" },
    { id: 4, codigo: "PRESENCIAL", nombre: "Presencial" },
  ],
  area: [
    { id: 11, codigo: "FILIALES", nombre: "Filiales" },
    { id: 12, codigo: "CASA_CENTRAL", nombre: "Casa central" },
    { id: 13, codigo: "PRESTADORES", nombre: "Prestadores" },
    { id: 14, codigo: "AFILIADOS", nombre: "Afiliados" },
    { id: 15, codigo: "GERENCIAS", nombre: "Gerencias" },
  ],
  modulo: [
    { id: 1, codigo: "SIA", nombre: "SIA" },
    { id: 2, codigo: "FAR", nombre: "Farmacia" },
    { id: 3, codigo: "PRE", nombre: "Prestadores" },
  ],
  marca: [
    { id: 23, codigo: "CONTROL_SUPERVISOR", nombre: "Control de supervisor" },
    { id: 24, codigo: "FUERA_DE_ALCANCE", nombre: "Fuera de alcance" },
    { id: 22, codigo: "RESOLUCION_MANUAL", nombre: "Resolución manual" },
    { id: 25, codigo: "RESOLUCION_NIVEL_2", nombre: "Resolución de Nivel 2" },
    { id: 21, codigo: "SIN_DOCUMENTACION", nombre: "Sin documentación" },
  ],
  area_nivel2: [
    { id: 31, codigo: "SISTEMAS", nombre: "Área de Sistemas" },
    { id: 32, codigo: "REFERENTE_FUNCIONAL_SIA", nombre: "Referente Funcional SIA" },
  ],
  // T-14 (pantalla 7). Ordenados por nombre, como el backend.
  tipo_documento: [
    { id: 41, codigo: "GUIA_USO", nombre: "Guía de uso" },
    { id: 40, codigo: "MANUAL_USUARIO", nombre: "Manual de usuario" },
    { id: 44, codigo: "MEMORANDUM", nombre: "Memorándum" },
    { id: 43, codigo: "NORMATIVA", nombre: "Normativa" },
    { id: 45, codigo: "OTROS", nombre: "Otros documentos" },
    { id: 42, codigo: "RESOLUCION", nombre: "Resolución" },
  ],
  // `secciones` no tiene código: el backend manda el id como texto (se muestra `nombre`).
  seccion: [
    { id: 3, codigo: "3", nombre: "Afiliaciones", modulo_id: 1 },
    { id: 1, codigo: "1", nombre: "Autorizaciones", modulo_id: 1 },
    { id: 5, codigo: "5", nombre: "Errores del sistema", modulo_id: 1 },
    { id: 4, codigo: "4", nombre: "Facturación", modulo_id: 1 },
    { id: 2, codigo: "2", nombre: "Internación domiciliaria", modulo_id: 1 },
  ],
};

export async function obtenerCatalogoMock(tipo: TipoCatalogo): Promise<ItemCatalogo[]> {
  await new Promise((r) => setTimeout(r, 200));
  return CATALOGOS_MOCK[tipo];
}
