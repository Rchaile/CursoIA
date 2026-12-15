/**
 * Acciones de una fila de la bandeja (pedido del 2026-12-14): abren el diálogo ahí mismo, sin entrar a la
 * consulta. Lo que necesita leer la sugerencia y sus fuentes lleva al detalle: nadie usa una respuesta sin verla.
 */
import { Link } from "react-router";
import type { ConsultaResumen } from "../api/tipos";
import type { TipoDialogo } from "./DialogosResolucion";

/** `revisar`: el detalle decide si lo que hay que revisar es la sugerencia o el texto de entrada. */
export type AccionFila = Extract<TipoDialogo, "manual" | "derivar" | "retorno" | "nivel2" | "cerrar" | "reabrir"> | "revisar";

const PEDIR = { enlace: true, pedir: true, etiqueta: "Pedir sugerencia" } as const;
const VER_SUGERENCIA = { enlace: true, pedir: false, etiqueta: "Ver sugerencia" } as const;
const VER = { enlace: true, pedir: false, etiqueta: "Ver" } as const;
const boton = (accion: AccionFila, etiqueta: string) => ({ enlace: false, accion, etiqueta }) as const;
const MANUAL = boton("manual", "Resolver a mano");
const DERIVAR = boton("derivar", "Derivar");

type Opcion = typeof PEDIR | typeof VER_SUGERENCIA | typeof VER | ReturnType<typeof boton>;

/** La primera es la principal. Si la consulta cambió mientras tanto, el detalle fresco y el backend deciden. */
function opciones(c: ConsultaResumen, puedeActuar: boolean): Opcion[] {
  if (!puedeActuar) return [VER];
  switch (c.estado) {
    case "ABIERTA":
      return [PEDIR];
    case "PENDIENTE_SUGERENCIA":
      return [PEDIR, MANUAL, DERIVAR];
    case "EN_ANALISIS":
      return [VER_SUGERENCIA, ...(c.con_retorno_nivel2 ? [boton("nivel2", "Responder con Nivel 2")] : []), MANUAL, DERIVAR];
    case "REVISION_ANONIMIZACION":
      return [boton("revisar", "Revisar datos")];
    case "DERIVADA":
      return [boton("retorno", "Registrar retorno")];
    case "RESPONDIDA":
      return [boton("cerrar", "Cerrar"), boton("reabrir", "No se resolvió")];
    default:
      return [VER];
  }
}

interface Props {
  consulta: ConsultaResumen;
  puedeActuar: boolean;
  onAccion: (c: ConsultaResumen, accion: AccionFila) => void;
}

export function AccionesFila({ consulta: c, puedeActuar, onAccion }: Props) {
  return (
    <div className="acciones-fila">
      {opciones(c, puedeActuar).map((o, i) => {
        const clase = `boton boton--chico${i === 0 && o !== VER ? " boton--claro" : ""}`;
        const contexto = <span className="visualmente-oculto">consulta #{c.numero}</span>;
        return o.enlace ? (
          <Link key={o.etiqueta} to={`/consultas/${c.id}`} state={o.pedir ? { pedirSugerencia: true } : null} className={clase}>
            {o.etiqueta} {contexto}
          </Link>
        ) : (
          <button key={o.etiqueta} type="button" className={clase} onClick={() => onAccion(c, o.accion)}>
            {o.etiqueta} {contexto}
          </button>
        );
      })}
    </div>
  );
}
