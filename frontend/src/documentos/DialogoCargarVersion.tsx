/**
 * Pantalla 7 · Diálogo "Cargar versión": archivo + vigencia desde / hasta (opcional) → multipart
 * `POST /documentos/{id}/versiones`. Valida antes de enviar extensión, tamaño (ADR-010), fechas y solapamiento con
 * las versiones existentes (misma regla que el backend, heurística 5); muestra los 409/413/422 junto al campo.
 */
import { useEffect, useRef, useState } from "react";
import { ErrorApi, mensajeDeError } from "../api/client";
import { cargarVersion, CODIGO_DOCUMENTO, listarVersiones } from "../api/documentos";
import type { VersionCargada, VersionResumen } from "../api/tipos";
import { ErrorCampo } from "../consultas/Campos";
import { esFechaValida } from "../consultas/formato";
import { ACEPTA, esImagen, formatearTamano, MSJ_ARCHIVO, validarArchivo } from "./archivo";
import { traductorBase, useEnvio, type Errores, type Traductor } from "./envio";
import { FormularioDialogo } from "./FormularioDialogo";
import { MSJ_DOC } from "./mensajes";
import { numeroVersionSolapada, planificarVigencia } from "./vigencia";

const CAMPOS = ["archivo", "vigencia_desde", "vigencia_hasta"] as const;

export interface DocumentoDestino {
  id: string;
  titulo: string;
}

interface Props {
  abierto: boolean;
  documento: DocumentoDestino | null;
  /** El documento se acaba de crear: se muestra el aviso "Cargá ahora su primera versión". */
  recienCreado?: boolean;
  onCerrar: () => void;
  /** `previas`: versiones conocidas antes de cargar (para nombrar la que se cerró sola). */
  onExito: (version: VersionCargada, previas: VersionResumen[]) => void;
}

function solapadaLocal(versiones: VersionResumen[], desde: string, hasta: string | null): string | undefined {
  const { solapada } = planificarVigencia(versiones, desde, hasta);
  if (!solapada) return undefined;
  const v = solapada.version;
  return MSJ_DOC.solapada(v.numero, v.estado === "ARCHIVADA", v.vigencia_desde, solapada.hasta);
}

export function DialogoCargarVersion({ abierto, documento, recienCreado = false, onCerrar, onExito }: Props) {
  const [archivo, setArchivo] = useState<File | null>(null);
  const [desde, setDesde] = useState("");
  const [hasta, setHasta] = useState("");
  const [versiones, setVersiones] = useState<VersionResumen[] | null>(null);
  const envio = useEnvio(CAMPOS);
  const { errores, setErrores } = envio;
  const inputArchivo = useRef<HTMLInputElement>(null);
  const docId = documento?.id;

  // Versiones existentes, para avisar el cierre automático y el solapamiento antes de enviar.
  // Si fallan, se sigue igual: el backend valida las fechas al guardar.
  useEffect(() => {
    if (!abierto || !docId) return;
    const control = new AbortController();
    listarVersiones(docId, control.signal).then(
      (v) => !control.signal.aborted && setVersiones(v),
      () => undefined,
    );
    return () => control.abort();
  }, [abierto, docId]);

  if (!documento) return null;

  const traducir: Traductor = (e) => {
    if (!(e instanceof ErrorApi)) return { campo: null, mensaje: mensajeDeError(e) };
    switch (e.codigo) {
      case CODIGO_DOCUMENTO.VIGENCIA_SOLAPADA: {
        // El mensaje del backend nombra la versión con fechas ISO: si la conocemos, la describimos con fechas legibles.
        const numero = numeroVersionSolapada(e.message);
        const v = numero === null ? undefined : versiones?.find((x) => x.numero === numero);
        const mensaje = v ? MSJ_DOC.solapada(v.numero, v.estado === "ARCHIVADA", v.vigencia_desde, v.vigencia_hasta) : MSJ_DOC.solapadaGenerica;
        return { campo: "vigencia_desde", mensaje };
      }
      case CODIGO_DOCUMENTO.ARCHIVO_DUPLICADO:
        return { campo: "archivo", mensaje: MSJ_DOC.duplicado };
      case CODIGO_DOCUMENTO.ARCHIVO_DEMASIADO_GRANDE:
        return { campo: "archivo", mensaje: MSJ_DOC.demasiadoGrande };
      case CODIGO_DOCUMENTO.FORMATO_NO_PERMITIDO:
        return { campo: "archivo", mensaje: MSJ_ARCHIVO.formato };
      case CODIGO_DOCUMENTO.CONTENIDO_NO_COINCIDE:
        return { campo: "archivo", mensaje: MSJ_DOC.contenidoNoCoincide };
      case CODIGO_DOCUMENTO.ARCHIVO_VACIO:
        return { campo: "archivo", mensaje: MSJ_ARCHIVO.vacio };
      case CODIGO_DOCUMENTO.VIGENCIA_INVERTIDA:
        return { campo: "vigencia_hasta", mensaje: MSJ_DOC.hastaInvertida };
    }
    if (e.status === 413) return { campo: "archivo", mensaje: MSJ_DOC.demasiadoGrande };
    if (e.status === 404) return { campo: null, mensaje: MSJ_DOC.documentoNoExiste };
    if (e.status === 422) return traductorBase(e);
    return { campo: null, mensaje: e.message };
  };

  const validar = (): Errores => {
    const e: Errores = { archivo: validarArchivo(archivo) };
    if (!desde) e.vigencia_desde = MSJ_DOC.desdeFalta;
    else if (!esFechaValida(desde)) e.vigencia_desde = MSJ_DOC.fechaInvalida;
    if (hasta && !esFechaValida(hasta)) e.vigencia_hasta = MSJ_DOC.fechaInvalida;
    else if (hasta && desde && hasta < desde) e.vigencia_hasta = MSJ_DOC.hastaInvertida;
    if (!e.vigencia_desde && !e.vigencia_hasta && versiones) e.vigencia_desde = solapadaLocal(versiones, desde, hasta || null);
    return e;
  };

  const enviar = () => {
    void envio.enviar(
      validar(),
      async () => {
        if (!archivo) return;
        const v = await cargarVersion(documento.id, { archivo, vigencia_desde: desde, vigencia_hasta: hasta || undefined });
        onExito(v, versiones ?? []);
      },
      traducir,
    );
  };

  const elegirArchivo = (f: File | null) => {
    setArchivo(f);
    // Aviso inmediato (heurística 5): no hace falta esperar al envío para saber que el archivo no sirve.
    setErrores((prev) => ({ ...prev, archivo: f ? validarArchivo(f) : undefined }));
  };

  const plan = versiones && desde && esFechaValida(desde) && !hasta ? planificarVigencia(versiones, desde, null) : null;
  const cierre = plan && !plan.solapada && plan.aCerrar && plan.nuevoHasta ? MSJ_DOC.cierreAutomatico(plan.aCerrar.numero, plan.aCerrar.vigencia_desde, plan.nuevoHasta) : null;

  const describir = (id: string, ...extras: (string | false | null | undefined)[]) =>
    [...extras, errores[id] ? `${id}-error` : null].filter(Boolean).join(" ") || undefined;

  return (
    <FormularioDialogo
      abierto={abierto}
      titulo={`Cargar versión de «${documento.titulo}»`}
      etiquetaEnviar="Cargar versión"
      envio={envio}
      onEnviar={enviar}
      onCerrar={onCerrar}
      focoInicial={inputArchivo}
      textoEnviando={
        archivo ? (
          <div className="carga">
            <p className="nota">{MSJ_DOC.subiendo(archivo.name, formatearTamano(archivo.size))}</p>
            <progress className="carga__barra" aria-label="Subiendo el archivo" />
          </div>
        ) : null
      }
    >
      {recienCreado ? (
        <p className="aviso aviso--info">
          <span aria-hidden="true">✓ </span>
          {MSJ_DOC.documentoCreado(documento.titulo)}
        </p>
      ) : null}
      <div className="campo">
        <label htmlFor="ver-archivo">Archivo</label>
        <input
          ref={inputArchivo}
          id="ver-archivo"
          type="file"
          accept={ACEPTA}
          required
          onChange={(e) => elegirArchivo(e.target.files?.[0] ?? null)}
          aria-invalid={errores.archivo ? true : undefined}
          aria-describedby={describir("archivo", "ver-archivo-ayuda", archivo && "ver-archivo-elegido")}
        />
        <span id="ver-archivo-ayuda" className="nota">
          {MSJ_DOC.ayudaArchivo}
        </span>
        {archivo ? (
          <span id="ver-archivo-elegido" className="nota">
            Elegiste «{archivo.name}» ({formatearTamano(archivo.size)}).
          </span>
        ) : null}
        <ErrorCampo id="archivo-error" texto={errores.archivo} />
      </div>
      {archivo && esImagen(archivo.name) && !errores.archivo ? (
        <p className="aviso aviso--advertencia">
          <span aria-hidden="true">⚠ </span>
          {MSJ_DOC.avisoImagen}
        </p>
      ) : null}
      <div className="formulario__grilla">
        <div className="campo">
          <label htmlFor="ver-desde">Vigente desde</label>
          <input
            id="ver-desde"
            type="date"
            value={desde}
            onChange={(e) => setDesde(e.target.value)}
            required
            aria-invalid={errores.vigencia_desde ? true : undefined}
            aria-describedby={describir("vigencia_desde")}
          />
          <ErrorCampo id="vigencia_desde-error" texto={errores.vigencia_desde} />
        </div>
        <div className="campo">
          <label htmlFor="ver-hasta">
            Vigente hasta<span className="nota"> (opcional)</span>
          </label>
          <input
            id="ver-hasta"
            type="date"
            value={hasta}
            min={desde || undefined}
            onChange={(e) => setHasta(e.target.value)}
            aria-invalid={errores.vigencia_hasta ? true : undefined}
            aria-describedby={describir("vigencia_hasta", "ver-hasta-ayuda")}
          />
          <span id="ver-hasta-ayuda" className="nota">
            {MSJ_DOC.ayudaHasta}
          </span>
          <ErrorCampo id="vigencia_hasta-error" texto={errores.vigencia_hasta} />
        </div>
      </div>
      {cierre ? (
        <p className="aviso aviso--info" aria-live="polite">
          <span aria-hidden="true">ℹ </span>
          {cierre}
        </p>
      ) : null}
    </FormularioDialogo>
  );
}
