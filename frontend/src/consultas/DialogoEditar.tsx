/**
 * Diálogo "Editar consulta" (pantalla 3, ajuste 2026-12-05; `PATCH /consultas/{id}`, docs/05). Reutiliza los
 * campos y la validación previa del alta (heurística 5), manda solo los campos cambiados con
 * `version_esperada`, avisa antes de guardar si el cambio descarta la sugerencia vigente y muestra los 422
 * junto al campo. Ante un 409 el diálogo queda abierto (no se pierde lo escrito sin avisar) y ofrece
 * "Actualizar y recargar".
 */
import { useEffect, useId, useRef, useState } from "react";
import { ErrorApi, mensajeDeError } from "../api/client";
import { CODIGO_CONSULTA, modificarConsulta } from "../api/consultas";
import type { ConsultaDetalle } from "../api/tipos";
import { Dialogo } from "../components/Dialogo";
import { EstadoCargando } from "../components/Estado";
import { CamposConsulta } from "./CamposConsulta";
import { cambiosDe, conActual, valoresDe } from "./edicion";
import { sugerenciasVigentes } from "./estados";
import { hoyArgentina } from "./formato";
import { MSJ } from "./mensajes";
import type { EstadoCatalogo } from "./useCatalogo";
import { campoDeError, CODIGOS_DE_CAMPO, ORDEN_CAMPOS, validarConsulta, type Campo, type Errores, type Valores } from "./validacion";

interface Props {
  consulta: ConsultaDetalle;
  canales: EstadoCatalogo;
  areas: EstadoCatalogo;
  modulos: EstadoCatalogo;
  onReintentarCatalogos: () => void;
  onCerrar: () => void;
  /** Éxito: la pantalla reemplaza el detalle, cierra el diálogo y muestra el toast. */
  onExito: (detalle: ConsultaDetalle, mensaje: string) => void;
  /** "Actualizar y recargar" tras un 409: la pantalla cierra el diálogo y recarga el detalle. */
  onRecargar: () => void;
}

type Conflicto = { mensaje: string } | null;

export function DialogoEditar({ consulta: c, canales, areas, modulos, onReintentarCatalogos, onCerrar, onExito, onRecargar }: Props) {
  const idBase = useId();
  const hoy = hoyArgentina();
  const [valores, setValores] = useState<Valores>(() => valoresDe(c));
  const [errores, setErrores] = useState<Errores>({});
  const [general, setGeneral] = useState<string | null>(null);
  const [conflicto, setConflicto] = useState<Conflicto>(null);
  const [enviando, setEnviando] = useState(false);
  const [focoEn, setFocoEn] = useState<Campo | "general" | "conflicto" | null>(null);
  const bloqueo = useRef(false);
  const refs = useRef<Partial<Record<Campo, HTMLElement | null>>>({});
  const refGeneral = useRef<HTMLDivElement>(null);
  const refConflicto = useRef<HTMLDivElement>(null);
  const focoInicial = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!focoEn) return;
    if (focoEn === "general") refGeneral.current?.focus();
    else if (focoEn === "conflicto") refConflicto.current?.focus();
    else refs.current[focoEn]?.focus();
    setFocoEn(null);
  }, [focoEn]);

  const listos = canales.tipo === "ok" && areas.tipo === "ok" && modulos.tipo === "ok";
  const errorCatalogo = [canales, areas, modulos].find((x) => x.tipo === "error");

  const vigentes = sugerenciasVigentes(c.sugerencias);
  const cambios = cambiosDe(c, valores);
  const descarta = vigentes.length > 0 && (cambios.texto !== undefined || cambios.fecha_problema !== undefined || cambios.modulo_id !== undefined);

  const cambiar = (campo: Campo, valor: string) => {
    setValores((v) => ({ ...v, [campo]: valor }));
    if (errores[campo]) setErrores((er) => ({ ...er, [campo]: undefined }));
  };

  const ref = (campo: Campo) => (el: HTMLElement | null) => {
    refs.current[campo] = el;
    if (campo === "asunto") focoInicial.current = el;
  };

  const enviar = async () => {
    if (bloqueo.current || conflicto) return; // sin doble envío
    setGeneral(null);
    const nuevos = validarConsulta(valores, hoy);
    // Consultas anteriores a la migración 0006 no tienen asunto: si se deja vacío, no se toca.
    if (c.asunto === null && !valores.asunto.trim()) delete nuevos.asunto;
    setErrores(nuevos);
    const primero = ORDEN_CAMPOS.find((x) => nuevos[x]);
    if (primero) {
      setFocoEn(primero);
      return;
    }
    if (Object.keys(cambios).length === 0) {
      setGeneral(MSJ.edicion.sinCambios);
      setFocoEn("general");
      return;
    }
    bloqueo.current = true;
    setEnviando(true);
    try {
      const d = await modificarConsulta(c.id, { ...cambios, version_esperada: c.version });
      const mensaje =
        d.estado === "REVISION_ANONIMIZACION"
          ? MSJ.edicion.exitoRevision
          : sugerenciasVigentes(d.sugerencias).length < vigentes.length
            ? MSJ.edicion.exitoDescarte
            : MSJ.edicion.exito;
      onExito(d, mensaje);
    } catch (e) {
      if (e instanceof ErrorApi && e.status === 409) {
        setConflicto({ mensaje: e.codigo === CODIGO_CONSULTA.TRANSICION_INVALIDA ? MSJ.edicion.noEditable : MSJ.edicion.conflicto });
        setFocoEn("conflicto");
        return;
      }
      const campo = e instanceof ErrorApi && e.status === 422 ? campoDeError(e.campo) : null;
      if (e instanceof ErrorApi && campo) {
        setErrores({ [campo]: CODIGOS_DE_CAMPO.includes(e.codigo) ? e.message : "Revisá este dato." });
        setFocoEn(campo);
      } else {
        setGeneral(mensajeDeError(e));
        setFocoEn("general");
      }
    } finally {
      bloqueo.current = false;
      setEnviando(false);
    }
  };

  const etiquetaGuardar = descarta ? "Guardar y descartar la sugerencia" : "Guardar cambios";

  return (
    <Dialogo
      abierto
      titulo={`Editar consulta #${c.numero}`}
      onCerrar={onCerrar}
      ocupado={enviando}
      focoInicial={listos ? focoInicial : undefined}
      ancho
      acciones={
        conflicto ? (
          <button type="button" className="boton boton--primario" onClick={onRecargar}>
            Actualizar y recargar
          </button>
        ) : listos ? (
          <button
            type="submit"
            form={`${idBase}-form`}
            className={`boton ${descarta ? "boton--peligro" : "boton--primario"}`}
            disabled={enviando}
            aria-busy={enviando}
          >
            {enviando ? <span className="spinner spinner--chico" aria-hidden="true" /> : null}
            {etiquetaGuardar}
          </button>
        ) : null
      }
    >
      {errorCatalogo && errorCatalogo.tipo === "error" ? (
        <div className="aviso aviso--error" role="alert">
          <span aria-hidden="true">⚠ </span>
          No pudimos cargar las listas del formulario. {errorCatalogo.mensaje}{" "}
          <button type="button" className="boton" onClick={onReintentarCatalogos}>
            Reintentar
          </button>
        </div>
      ) : !listos || canales.tipo !== "ok" || areas.tipo !== "ok" || modulos.tipo !== "ok" ? (
        <EstadoCargando mensaje="Cargando las listas del formulario…" />
      ) : (
        <form
          id={`${idBase}-form`}
          className="formulario"
          noValidate
          aria-busy={enviando}
          onSubmit={(e) => {
            e.preventDefault();
            void enviar();
          }}
        >
          {conflicto ? (
            <div ref={refConflicto} className="aviso aviso--error" role="alert" tabIndex={-1}>
              <span aria-hidden="true">⚠ </span>
              {conflicto.mensaje}
            </div>
          ) : null}
          {general ? (
            <div ref={refGeneral} className="aviso aviso--error" role="alert" tabIndex={-1}>
              <span aria-hidden="true">⚠ </span>
              {general}
            </div>
          ) : null}
          {vigentes.length > 0 ? (
            <p className="nota">
              <span aria-hidden="true">ℹ </span>
              {MSJ.edicion.notaDescarte}
            </p>
          ) : null}
          <fieldset className="formulario__grupo" disabled={conflicto !== null}>
            <legend className="visualmente-oculto">Datos de la consulta</legend>
            <CamposConsulta
              idBase={idBase}
              valores={valores}
              errores={errores}
              onCambio={cambiar}
              canales={conActual(canales.items, c.canal_id, c.canal_codigo)}
              areas={conActual(areas.items, c.area_id, c.area_codigo)}
              modulos={conActual(modulos.items, c.modulo_id, c.modulo_codigo)}
              hoy={hoy}
              refCampo={ref}
              ayudaTexto={MSJ.edicion.notaTexto}
            />
          </fieldset>
          <div aria-live="polite" aria-atomic="true">
            {descarta && !conflicto ? (
              <p className="aviso aviso--advertencia">
                <span aria-hidden="true">⚠ </span>
                {MSJ.edicion.avisoDescarte}
              </p>
            ) : null}
          </div>
          {enviando ? (
            <p className="nota" role="status">
              Guardando…
            </p>
          ) : null}
        </form>
      )}
    </Dialogo>
  );
}
