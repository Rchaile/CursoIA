/**
 * Catálogos activos: `GET /catalogos/{tipo}` (docs/05).
 *
 * Contrato (confirmado en T-19): `GET /api/v1/catalogos/{tipo}` con `tipo` en minúsculas (`canal`, `area`,
 * `marca`, `area_nivel2`, `modulo`) → `[{id, codigo, nombre}]`, solo activos y ordenados por nombre. Sin sesión
 * 401; tipo desconocido 404 `NO_ENCONTRADO`. Si cambia, se ajusta **solo** acá (`RUTA_POR_TIPO` y `aLista`).
 *
 * T-14 (pantalla 7): `tipo_documento` → `[{id, codigo, nombre}]` y `seccion` → `[{id, codigo, nombre, modulo_id}]`.
 */
import { pedir } from "./client";
import { usarMocks } from "./config";
import { obtenerCatalogoMock } from "./mocks/catalogos";
import type { ItemCatalogo, TipoCatalogo } from "./tipos";

const RUTA_POR_TIPO: Record<TipoCatalogo, string> = {
  canal: "/catalogos/canal",
  area: "/catalogos/area",
  modulo: "/catalogos/modulo",
  marca: "/catalogos/marca",
  area_nivel2: "/catalogos/area_nivel2",
  tipo_documento: "/catalogos/tipo_documento",
  seccion: "/catalogos/seccion",
};

/** Acepta la lista directa o un envoltorio `{items}` por si el contrato final pagina. */
function aLista(cuerpo: unknown): ItemCatalogo[] {
  const lista = Array.isArray(cuerpo)
    ? cuerpo
    : typeof cuerpo === "object" && cuerpo !== null && Array.isArray((cuerpo as { items?: unknown }).items)
      ? (cuerpo as { items: unknown[] }).items
      : [];
  return lista
    .filter(
      (i): i is ItemCatalogo =>
        typeof i === "object" &&
        i !== null &&
        typeof (i as ItemCatalogo).id === "number" &&
        typeof (i as ItemCatalogo).codigo === "string" &&
        typeof (i as ItemCatalogo).nombre === "string",
    )
    .map(({ id, codigo, nombre, modulo_id }) =>
      typeof modulo_id === "number" ? { id, codigo, nombre, modulo_id } : { id, codigo, nombre },
    );
}

/** Cache en memoria por tipo (los catálogos cambian poco). Un error no queda cacheado. */
const cache = new Map<TipoCatalogo, Promise<ItemCatalogo[]>>();

export function obtenerCatalogo(tipo: TipoCatalogo): Promise<ItemCatalogo[]> {
  const enCache = cache.get(tipo);
  if (enCache) return enCache;
  const pedido = (usarMocks() ? obtenerCatalogoMock(tipo) : pedir<unknown>(RUTA_POR_TIPO[tipo]).then(aLista)).catch(
    (e: unknown) => {
      cache.delete(tipo);
      throw e;
    },
  );
  cache.set(tipo, pedido);
  return pedido;
}

/** Solo para tests. */
export function limpiarCacheCatalogos(): void {
  cache.clear();
}
