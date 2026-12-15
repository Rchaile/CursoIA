import { createContext } from "react";
import type { ConsultaDetalle } from "../api/tipos";

/**
 * Consulta que el diálogo tiene que mostrar arriba del formulario. La usa la bandeja, donde el texto de la
 * consulta no está a la vista; en el detalle queda en `null`.
 */
export const ConsultaALaVista = createContext<ConsultaDetalle | null>(null);
