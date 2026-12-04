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
};

export async function obtenerCatalogoMock(tipo: TipoCatalogo): Promise<ItemCatalogo[]> {
  await new Promise((r) => setTimeout(r, 200));
  return CATALOGOS_MOCK[tipo];
}
