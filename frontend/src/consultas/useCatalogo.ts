import { useCallback, useEffect, useState } from "react";
import { obtenerCatalogo } from "../api/catalogos";
import { mensajeDeError } from "../api/client";
import type { ItemCatalogo, TipoCatalogo } from "../api/tipos";

export type EstadoCatalogo =
  | { tipo: "cargando" }
  | { tipo: "error"; mensaje: string }
  | { tipo: "ok"; items: ItemCatalogo[] };

/** Carga un catálogo (con cache en `api/catalogos.ts`). `recargar` reintenta tras un error. */
export function useCatalogo(tipo: TipoCatalogo): { estado: EstadoCatalogo; recargar: () => void } {
  const [estado, setEstado] = useState<EstadoCatalogo>({ tipo: "cargando" });
  const [intento, setIntento] = useState(0);

  useEffect(() => {
    let vigente = true;
    setEstado({ tipo: "cargando" });
    obtenerCatalogo(tipo).then(
      (items) => vigente && setEstado({ tipo: "ok", items }),
      (e: unknown) => vigente && setEstado({ tipo: "error", mensaje: mensajeDeError(e) }),
    );
    return () => {
      vigente = false;
    };
  }, [tipo, intento]);

  const recargar = useCallback(() => setIntento((n) => n + 1), []);
  return { estado, recargar };
}

/** Nombre legible de un ítem por id o código; si el catálogo no cargó, el código. */
export function nombreEnCatalogo(estado: EstadoCatalogo, id: number | null, codigo: string | null): string {
  if (estado.tipo === "ok") {
    const item = estado.items.find((i) => i.id === id) ?? estado.items.find((i) => i.codigo === codigo);
    if (item) return item.nombre;
  }
  return codigo ?? "—";
}
