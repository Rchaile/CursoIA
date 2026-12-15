/**
 * Pantallas 4 (diálogos resolver / derivar / retorno de Nivel 2) y 5 (cierre y revisión EX-08) — T-22.
 * Cada diálogo valida antes de enviar (heurística 5), bloquea el doble envío (`aria-busy` + botón
 * deshabilitado), manda `version_esperada` con la versión del detalle cargado y muestra los 422 junto al
 * campo (heurística 9). Los 409 los resuelve la pantalla: cierra el diálogo, avisa y recarga.
 * Todo texto se muestra como texto plano (nunca HTML).
 */
import { useContext, useEffect, useId, useRef, useState, type ReactNode, type RefObject } from "react";
import { ErrorApi, mensajeDeError } from "../api/client";
import {
  accionSugerencia,
  cerrarConsulta,
  derivarConsulta,
  reabrirConsulta,
  registrarRespuesta,
  registrarRetorno,
  revisarAnonimizacionEntrada,
  revisarAnonimizacionSugerencia,
} from "../api/consultas";
import type { ConsultaDetalle, DerivacionDetalle, SugerenciaDetalle } from "../api/tipos";
import { Dialogo } from "../components/Dialogo";
import { TextoPlano } from "../components/TextoPlano";
import {
  campoDeError,
  cantidadMarcas,
  MARCAS_MANUALES,
  MAX_MOTIVO,
  MAX_RESPUESTA,
  partirMarcas,
  requiereConfirmacion,
  tieneMarcas,
} from "./acciones";
import { CampoSelect, CampoTexto, Casilla } from "./Campos";
import { ConsultaALaVista } from "./contextoDialogo";
import { formatearFechaHora } from "./formato";
import { MSJ } from "./mensajes";
import { nombreEnCatalogo, useCatalogo } from "./useCatalogo";
import { largo } from "./validacion";

export type TipoDialogo =
  | "usar"
  | "corregir"
  | "descartar"
  | "manual"
  | "derivar"
  | "retorno"
  | "nivel2"
  | "cerrar"
  | "reabrir"
  | "revisarSugerencia"
  | "revisarEntrada";

export interface PropsDialogo {
  consulta: ConsultaDetalle;
  onCerrar: () => void;
  /** Éxito: la pantalla reemplaza el detalle por el devuelto, cierra el diálogo y muestra el toast. */
  onExito: (detalle: ConsultaDetalle, mensaje: string) => void;
  /** 409: la pantalla cierra el diálogo, avisa y recarga el detalle. */
  onConflicto: (error: ErrorApi) => void;
}

type Errores = Partial<Record<string, string>>;

/**
 * `campos`: solo los campos que el diálogo **muestra**. Un 422 cuyo campo no está en la lista (o sin campo)
 * se muestra en el aviso general del diálogo: nunca queda un error invisible (heurística 9).
 */
function useFormulario(campos: readonly string[], onConflicto: (e: ErrorApi) => void) {
  const [errores, setErrores] = useState<Errores>({});
  const [general, setGeneral] = useState<string | null>(null);
  const [enviando, setEnviando] = useState(false);
  const bloqueo = useRef(false);
  const formRef = useRef<HTMLFormElement>(null);

  const enfocarError = () =>
    setTimeout(() => formRef.current?.querySelector<HTMLElement>('[aria-invalid="true"], [role="alert"]')?.focus(), 0);

  const enviar = async (validacion: Errores, accion: () => Promise<void>) => {
    if (bloqueo.current) return; // sin doble envío
    setGeneral(null);
    const conError = Object.fromEntries(Object.entries(validacion).filter(([, v]) => v));
    if (Object.keys(conError).length > 0) {
      setErrores(conError);
      enfocarError();
      return;
    }
    setErrores({});
    bloqueo.current = true;
    setEnviando(true);
    try {
      await accion();
    } catch (e) {
      if (e instanceof ErrorApi && e.status === 409) {
        onConflicto(e);
        return;
      }
      if (e instanceof ErrorApi && e.status === 422) {
        const { campo, mensaje } = campoDeError(e);
        if (campo && campos.includes(campo)) setErrores({ [campo]: mensaje });
        else setGeneral(mensaje);
      } else {
        setGeneral(mensajeDeError(e));
      }
      enfocarError();
    } finally {
      bloqueo.current = false;
      setEnviando(false);
    }
  };

  return { errores, setErrores, general, enviando, formRef, enviar };
}

type Formulario = ReturnType<typeof useFormulario>;

interface PropsFormulario {
  titulo: string;
  etiquetaEnviar: string;
  formulario: Formulario;
  onEnviar: () => void;
  onCerrar: () => void;
  children: ReactNode;
  ancho?: boolean;
  focoInicial?: RefObject<HTMLElement>;
  destructivo?: boolean;
}

function FormularioAccion({ titulo, etiquetaEnviar, formulario, onEnviar, onCerrar, children, ancho, focoInicial, destructivo }: PropsFormulario) {
  const idForm = useId();
  const { enviando, general, formRef } = formulario;
  const aLaVista = useContext(ConsultaALaVista);
  return (
    <Dialogo
      abierto
      titulo={titulo}
      onCerrar={onCerrar}
      ocupado={enviando}
      focoInicial={focoInicial}
      ancho={ancho}
      acciones={
        <button
          type="submit"
          form={idForm}
          className={`boton ${destructivo ? "boton--peligro" : "boton--primario"}`}
          disabled={enviando}
          aria-busy={enviando}
        >
          {enviando ? <span className="spinner spinner--chico" aria-hidden="true" /> : null}
          {etiquetaEnviar}
        </button>
      }
    >
      <form
        id={idForm}
        ref={formRef}
        noValidate
        aria-busy={enviando}
        onSubmit={(e) => {
          e.preventDefault();
          onEnviar();
        }}
      >
        {aLaVista ? (
          <div className="consulta-a-la-vista">
            <p>
              <strong>
                Consulta #{aLaVista.numero}
                {aLaVista.asunto ? ` · ${aLaVista.asunto}` : ""}
              </strong>
            </p>
            {aLaVista.texto_anonimizado ? <TextoPlano texto={aLaVista.texto_anonimizado} /> : null}
            {aLaVista.respuesta ? (
              <>
                <p>
                  <strong>Respuesta registrada</strong>
                </p>
                <TextoPlano texto={aLaVista.respuesta.texto} />
              </>
            ) : null}
          </div>
        ) : null}
        {general ? (
          <div className="aviso aviso--error" role="alert" tabIndex={-1}>
            <span aria-hidden="true">⚠ </span>
            {general}
          </div>
        ) : null}
        {children}
        {enviando ? (
          <p className="nota" role="status">
            Guardando…
          </p>
        ) : null}
      </form>
    </Dialogo>
  );
}

/* ---------------------------------------------------------------- Validación */

function obligatorio(valor: string, max: number, vacio: string): string | undefined {
  const t = valor.trim();
  if (!t) return vacio;
  if (largo(t) > max) return MSJ.largo(max, largo(t));
  return undefined;
}

function opcional(valor: string, max: number): string | undefined {
  const t = valor.trim();
  return largo(t) > max ? MSJ.largo(max, largo(t)) : undefined;
}

const siHay = (valor: string) => (valor.trim() ? valor.trim() : undefined);

const conConocimiento = (mensaje: string, d: ConsultaDetalle) =>
  d.respuesta?.conocimiento_estado === "PENDIENTE_APROBACION" ? mensaje + MSJ.exito.conocimiento : mensaje;

/* ---------------------------------------------------------------- Usar / Corregir (EX-07) */

function AvisoBajaConfianza() {
  return (
    <p className="aviso aviso--advertencia">
      <span aria-hidden="true">⚠ </span>
      {MSJ.ex07}
    </p>
  );
}

export function DialogoUsar({ consulta, sugerencia, onCerrar, onExito, onConflicto }: PropsDialogo & { sugerencia: SugerenciaDetalle }) {
  const id = useId();
  const confirmar = requiereConfirmacion(sugerencia);
  const [confirmo, setConfirmo] = useState(false);
  // Usar no tiene campo de texto: un 422 de `texto` (o de la casilla, si no se muestra) va al aviso general.
  const f = useFormulario(confirmar ? ["confirmo_baja_confianza"] : [], onConflicto);
  const texto = (sugerencia.texto ?? "").trim();

  const enviar = () =>
    void f.enviar({ confirmo_baja_confianza: confirmar && !confirmo ? MSJ.confirmacionRequerida : undefined }, async () => {
      const d = await registrarRespuesta(consulta.id, {
        texto,
        origen: "ACEPTADA",
        sugerencia_id: sugerencia.id,
        ...(confirmar ? { confirmo_baja_confianza: confirmo } : {}),
        version_esperada: consulta.version,
      });
      onExito(d, MSJ.exito.usar);
    });

  return (
    <FormularioAccion titulo="Usar la sugerencia" etiquetaEnviar="Registrar respuesta" formulario={f} onEnviar={enviar} onCerrar={onCerrar} ancho>
      {confirmar ? <AvisoBajaConfianza /> : null}
      <p>Se registra esta respuesta tal cual y la consulta queda Respondida.</p>
      <TextoPlano texto={texto} className="caja-texto" />
      {confirmar ? (
        <Casilla
          id={`${id}-confirmo`}
          etiqueta="Confirmo que revisé la respuesta"
          marcado={confirmo}
          onCambio={setConfirmo}
          error={f.errores.confirmo_baja_confianza}
        />
      ) : null}
    </FormularioAccion>
  );
}

export function DialogoCorregir({ consulta, sugerencia, onCerrar, onExito, onConflicto }: PropsDialogo & { sugerencia: SugerenciaDetalle }) {
  const id = useId();
  const original = (sugerencia.texto ?? "").trim();
  const confirmar = requiereConfirmacion(sugerencia);
  const [texto, setTexto] = useState(original);
  const [motivo, setMotivo] = useState("");
  const [confirmo, setConfirmo] = useState(false);
  const foco = useRef<HTMLTextAreaElement>(null);
  const f = useFormulario(confirmar ? ["texto", "motivo", "confirmo_baja_confianza"] : ["texto", "motivo"], onConflicto);

  const enviar = () =>
    void f.enviar(
      {
        texto: obligatorio(texto, MAX_RESPUESTA, MSJ.obligatorio.texto) ?? (texto.trim() === original ? MSJ.igualASugerencia : undefined),
        motivo: opcional(motivo, MAX_MOTIVO),
        confirmo_baja_confianza: confirmar && !confirmo ? MSJ.confirmacionRequerida : undefined,
      },
      async () => {
        const d = await registrarRespuesta(consulta.id, {
          texto: texto.trim(),
          origen: "CORREGIDA",
          sugerencia_id: sugerencia.id,
          motivo: siHay(motivo),
          ...(confirmar ? { confirmo_baja_confianza: confirmo } : {}),
          version_esperada: consulta.version,
        });
        onExito(d, conConocimiento(MSJ.exito.corregir, d));
      },
    );

  return (
    <FormularioAccion
      titulo="Corregir la sugerencia"
      etiquetaEnviar="Registrar respuesta corregida"
      formulario={f}
      onEnviar={enviar}
      onCerrar={onCerrar}
      focoInicial={foco}
      ancho
    >
      {confirmar ? <AvisoBajaConfianza /> : null}
      <CampoTexto
        id={`${id}-texto`}
        etiqueta="Respuesta"
        valor={texto}
        onCambio={setTexto}
        max={MAX_RESPUESTA}
        filas={8}
        obligatorio
        campoRef={foco}
        error={f.errores.texto}
        ayuda="Editá el texto de la sugerencia; es lo que se envía al solicitante"
      />
      <CampoTexto
        id={`${id}-motivo`}
        etiqueta="Motivo de la corrección"
        valor={motivo}
        onCambio={setMotivo}
        max={MAX_MOTIVO}
        filas={2}
        error={f.errores.motivo}
      />
      {confirmar ? (
        <Casilla
          id={`${id}-confirmo`}
          etiqueta="Confirmo que revisé la respuesta"
          marcado={confirmo}
          onCambio={setConfirmo}
          error={f.errores.confirmo_baja_confianza}
        />
      ) : null}
    </FormularioAccion>
  );
}

/* ---------------------------------------------------------------- Descartar */

export function DialogoDescartar({ consulta, sugerencia, onCerrar, onExito, onConflicto }: PropsDialogo & { sugerencia: SugerenciaDetalle }) {
  const id = useId();
  const [motivo, setMotivo] = useState("");
  const f = useFormulario(["motivo"], onConflicto);
  const enRevision = consulta.estado === "REVISION_ANONIMIZACION";

  const enviar = () =>
    void f.enviar({ motivo: opcional(motivo, MAX_MOTIVO) }, async () => {
      const d = await accionSugerencia(consulta.id, sugerencia.id, {
        accion: "DESCARTAR",
        motivo: siHay(motivo),
        version_esperada: consulta.version,
      });
      onExito(d, MSJ.exito.descartar);
    });

  return (
    <FormularioAccion titulo="Descartar la sugerencia" etiquetaEnviar="Descartar sugerencia" formulario={f} onEnviar={enviar} onCerrar={onCerrar} destructivo>
      <p>
        {enRevision
          ? "La sugerencia en revisión se borra sin mostrarse y la consulta pasa a En análisis. Después podés resolver a mano o derivar."
          : "La sugerencia deja de estar disponible. Después podés resolver a mano o derivar a Nivel 2."}
      </p>
      <CampoTexto id={`${id}-motivo`} etiqueta="Motivo" valor={motivo} onCambio={setMotivo} max={MAX_MOTIVO} filas={2} error={f.errores.motivo} />
    </FormularioAccion>
  );
}

/* ---------------------------------------------------------------- Resolver a mano */

export function DialogoManual({ consulta, onCerrar, onExito, onConflicto }: PropsDialogo) {
  const id = useId();
  const marcas = useCatalogo("marca");
  const [texto, setTexto] = useState("");
  const [marca, setMarca] = useState("");
  const [motivo, setMotivo] = useState("");
  const foco = useRef<HTMLTextAreaElement>(null);
  const f = useFormulario(["texto", "marca_codigo", "motivo"], onConflicto);

  const enviar = () => {
    const item = marcas.estado.tipo === "ok" ? marcas.estado.items.find((i) => String(i.id) === marca) : undefined;
    void f.enviar(
      {
        texto: obligatorio(texto, MAX_RESPUESTA, MSJ.obligatorio.texto),
        marca_codigo: item ? undefined : MSJ.obligatorio.marca,
        motivo: obligatorio(motivo, MAX_MOTIVO, MSJ.obligatorio.motivo),
      },
      async () => {
        const d = await registrarRespuesta(consulta.id, {
          texto: texto.trim(),
          origen: "MANUAL",
          marca_codigo: item?.codigo,
          motivo: motivo.trim(),
          version_esperada: consulta.version,
        });
        onExito(d, conConocimiento(MSJ.exito.manual, d));
      },
    );
  };

  return (
    <FormularioAccion titulo="Resolver a mano" etiquetaEnviar="Registrar respuesta" formulario={f} onEnviar={enviar} onCerrar={onCerrar} focoInicial={foco} ancho>
      <CampoTexto
        id={`${id}-texto`}
        etiqueta="Respuesta"
        valor={texto}
        onCambio={setTexto}
        max={MAX_RESPUESTA}
        filas={6}
        obligatorio
        campoRef={foco}
        error={f.errores.texto}
        ayuda="Es lo que se envía al solicitante"
      />
      <CampoSelect
        id={`${id}-marca`}
        etiqueta="Marca de resolución"
        valor={marca}
        onCambio={setMarca}
        catalogo={marcas.estado}
        filtro={(i) => (MARCAS_MANUALES as readonly string[]).includes(i.codigo)}
        onReintentar={marcas.recargar}
        error={f.errores.marca_codigo}
      />
      <CampoTexto
        id={`${id}-motivo`}
        etiqueta="Motivo"
        valor={motivo}
        onCambio={setMotivo}
        max={MAX_MOTIVO}
        filas={2}
        obligatorio
        error={f.errores.motivo}
        ayuda="Por qué se resolvió sin la sugerencia del asistente"
      />
    </FormularioAccion>
  );
}

/* ---------------------------------------------------------------- Derivar / retorno / responder con Nivel 2 */

export function DialogoDerivar({ consulta, onCerrar, onExito, onConflicto }: PropsDialogo) {
  const id = useId();
  const areas = useCatalogo("area_nivel2");
  const [area, setArea] = useState("");
  const [motivo, setMotivo] = useState("");
  const foco = useRef<HTMLSelectElement>(null);
  const f = useFormulario(["area_destino_id", "motivo"], onConflicto);
  // El select está deshabilitado mientras carga el catálogo (focus() no hace nada): Dialogo deja el foco en
  // Cancelar y, cuando las áreas llegan, se pasa al select si el usuario todavía no entró al formulario.
  const listo = areas.estado.tipo === "ok";
  useEffect(() => {
    const select = foco.current;
    if (!listo || !select) return;
    if (!select.form?.contains(document.activeElement)) select.focus();
  }, [listo]);

  const enviar = () =>
    void f.enviar(
      { area_destino_id: area ? undefined : MSJ.obligatorio.area, motivo: obligatorio(motivo, MAX_MOTIVO, MSJ.obligatorio.motivo) },
      async () => {
        const d = await derivarConsulta(consulta.id, {
          area_destino_id: Number(area),
          motivo: motivo.trim(),
          version_esperada: consulta.version,
        });
        onExito(d, MSJ.exito.derivar(nombreEnCatalogo(areas.estado, Number(area), null)));
      },
    );

  return (
    <FormularioAccion titulo="Derivar a Nivel 2" etiquetaEnviar="Derivar" formulario={f} onEnviar={enviar} onCerrar={onCerrar} focoInicial={foco}>
      <CampoSelect
        id={`${id}-area`}
        etiqueta="Área de Nivel 2"
        valor={area}
        onCambio={setArea}
        catalogo={areas.estado}
        onReintentar={areas.recargar}
        error={f.errores.area_destino_id}
        campoRef={foco}
      />
      <CampoTexto
        id={`${id}-motivo`}
        etiqueta="Motivo"
        valor={motivo}
        onCambio={setMotivo}
        max={MAX_MOTIVO}
        filas={3}
        obligatorio
        error={f.errores.motivo}
        ayuda="Qué necesitás que resuelva Nivel 2"
      />
    </FormularioAccion>
  );
}

function ResumenDerivacion({ derivacion, nombreArea }: { derivacion: DerivacionDetalle; nombreArea: string }) {
  return (
    <dl className="datos datos--compactos">
      <div className="datos__fila">
        <dt>Área</dt>
        <dd>{nombreArea}</dd>
      </div>
      <div className="datos__fila">
        <dt>Derivada el</dt>
        <dd>{formatearFechaHora(derivacion.fecha_envio)}</dd>
      </div>
      <div className="datos__fila">
        <dt>Motivo</dt>
        <dd>
          <TextoPlano texto={derivacion.motivo} />
        </dd>
      </div>
    </dl>
  );
}

export function DialogoRetorno({ consulta, derivacion, onCerrar, onExito, onConflicto }: PropsDialogo & { derivacion: DerivacionDetalle }) {
  const id = useId();
  const areas = useCatalogo("area_nivel2");
  const [respuesta, setRespuesta] = useState("");
  const [observacion, setObservacion] = useState("");
  const foco = useRef<HTMLTextAreaElement>(null);
  const f = useFormulario(["respuesta_nivel_2", "observacion"], onConflicto);

  const enviar = () =>
    void f.enviar(
      {
        respuesta_nivel_2: obligatorio(respuesta, MAX_RESPUESTA, MSJ.obligatorio.respuestaNivel2),
        observacion: opcional(observacion, MAX_MOTIVO),
      },
      async () => {
        const d = await registrarRetorno(consulta.id, derivacion.id, {
          respuesta_nivel_2: respuesta.trim(),
          observacion: siHay(observacion),
          version_esperada: consulta.version,
        });
        onExito(d, MSJ.exito.retorno);
      },
    );

  return (
    <FormularioAccion
      titulo="Registrar retorno de Nivel 2"
      etiquetaEnviar="Registrar retorno"
      formulario={f}
      onEnviar={enviar}
      onCerrar={onCerrar}
      focoInicial={foco}
      ancho
    >
      <ResumenDerivacion
        derivacion={derivacion}
        nombreArea={nombreEnCatalogo(areas.estado, derivacion.area_destino_id, derivacion.area_destino_codigo ?? null)}
      />
      <CampoTexto
        id={`${id}-respuesta`}
        etiqueta="Respuesta de Nivel 2"
        valor={respuesta}
        onCambio={setRespuesta}
        max={MAX_RESPUESTA}
        filas={6}
        obligatorio
        campoRef={foco}
        error={f.errores.respuesta_nivel_2}
      />
      <CampoTexto
        id={`${id}-observacion`}
        etiqueta="Observación"
        valor={observacion}
        onCambio={setObservacion}
        max={MAX_MOTIVO}
        filas={2}
        error={f.errores.observacion}
      />
    </FormularioAccion>
  );
}

export function DialogoNivel2({ consulta, derivacion, onCerrar, onExito, onConflicto }: PropsDialogo & { derivacion: DerivacionDetalle }) {
  const id = useId();
  const [texto, setTexto] = useState((derivacion.respuesta_nivel_2 ?? "").trim());
  const [motivo, setMotivo] = useState("");
  const foco = useRef<HTMLTextAreaElement>(null);
  const f = useFormulario(["texto", "motivo"], onConflicto);

  const enviar = () =>
    void f.enviar(
      { texto: obligatorio(texto, MAX_RESPUESTA, MSJ.obligatorio.texto), motivo: opcional(motivo, MAX_MOTIVO) },
      async () => {
        const d = await registrarRespuesta(consulta.id, {
          texto: texto.trim(),
          origen: "NIVEL_2",
          motivo: siHay(motivo),
          version_esperada: consulta.version,
        });
        onExito(d, conConocimiento(MSJ.exito.nivel2, d));
      },
    );

  return (
    <FormularioAccion
      titulo="Responder con lo de Nivel 2"
      etiquetaEnviar="Registrar respuesta"
      formulario={f}
      onEnviar={enviar}
      onCerrar={onCerrar}
      focoInicial={foco}
      ancho
    >
      <p className="nota">La respuesta queda con la marca «Resolución de Nivel 2» automáticamente.</p>
      <CampoTexto
        id={`${id}-texto`}
        etiqueta="Respuesta"
        valor={texto}
        onCambio={setTexto}
        max={MAX_RESPUESTA}
        filas={6}
        obligatorio
        campoRef={foco}
        error={f.errores.texto}
        ayuda="Viene de la respuesta de Nivel 2; podés ajustarla antes de enviarla"
      />
      <CampoTexto id={`${id}-motivo`} etiqueta="Motivo" valor={motivo} onCambio={setMotivo} max={MAX_MOTIVO} filas={2} error={f.errores.motivo} />
    </FormularioAccion>
  );
}

/* ---------------------------------------------------------------- Cierre (pantalla 5) */

export function DialogoCerrar({ consulta, onCerrar, onExito, onConflicto }: PropsDialogo) {
  const f = useFormulario([], onConflicto);
  const enviar = () =>
    void f.enviar({}, async () => {
      const d = await cerrarConsulta(consulta.id, { version_esperada: consulta.version });
      onExito(d, MSJ.exito.cerrar(consulta.numero));
    });
  return (
    <FormularioAccion titulo={`¿Cerrar la consulta #${consulta.numero}?`} etiquetaEnviar="Cerrar consulta" formulario={f} onEnviar={enviar} onCerrar={onCerrar}>
      <p>Cerrala si la respuesta resolvió el problema. La consulta pasa a Cerrada y ya no se puede modificar. La respuesta registrada se sigue pudiendo ver y copiar.</p>
    </FormularioAccion>
  );
}

/** "No se resolvió": la respuesta no sirvió y la consulta vuelve a En análisis. */
export function DialogoReabrir({ consulta, onCerrar, onExito, onConflicto }: PropsDialogo) {
  const id = useId();
  const [motivo, setMotivo] = useState("");
  const foco = useRef<HTMLTextAreaElement>(null);
  const f = useFormulario(["motivo"], onConflicto);
  const enviar = () =>
    void f.enviar({ motivo: obligatorio(motivo, MAX_MOTIVO, MSJ.obligatorio.motivo) }, async () => {
      const d = await reabrirConsulta(consulta.id, { motivo: motivo.trim(), version_esperada: consulta.version });
      onExito(d, MSJ.exito.reabrir(consulta.numero));
    });
  return (
    <FormularioAccion
      titulo={`La consulta #${consulta.numero} no se resolvió`}
      etiquetaEnviar="Volver a En análisis"
      formulario={f}
      onEnviar={enviar}
      onCerrar={onCerrar}
      focoInicial={foco}
    >
      <p>
        Vas a poder pedir otra sugerencia, resolverla a mano o derivarla. La respuesta anterior queda en el historial y no se usa en
        sugerencias futuras.
      </p>
      <CampoTexto
        id={`${id}-motivo`}
        etiqueta="Motivo"
        valor={motivo}
        onCambio={setMotivo}
        max={MAX_MOTIVO}
        filas={3}
        obligatorio
        campoRef={foco}
        error={f.errores.motivo}
        ayuda="Qué pasó al aplicar la respuesta o qué información faltaba"
      />
    </FormularioAccion>
  );
}

/* ---------------------------------------------------------------- Revisión de anonimización (pantalla 5) */

/** Vista previa con los fragmentos ⟦…⟧ resaltados. Solo existe dentro del editor de revisión. */
function VistaMarcada({ texto }: { texto: string }) {
  return (
    <div className="texto-plano caja-texto revision__vista">
      {partirMarcas(texto).map((p, i) =>
        p.marcado ? (
          <mark key={i} className="revision__marca">
            <span className="visualmente-oculto">Dato resaltado: </span>
            {p.texto}
          </mark>
        ) : (
          <span key={i}>{p.texto}</span>
        ),
      )}
    </div>
  );
}

interface PropsRevision extends PropsDialogo {
  /** Sugerencia EX-08 a revisar; sin ella se revisa la entrada incompleta. */
  sugerencia: SugerenciaDetalle | null;
}

export function DialogoRevision({ consulta, sugerencia, onCerrar, onExito, onConflicto }: PropsRevision) {
  const id = useId();
  const [texto, setTexto] = useState(sugerencia ? (sugerencia.texto ?? "") : (consulta.texto_anonimizado ?? ""));
  const foco = useRef<HTMLTextAreaElement>(null);
  const f = useFormulario(["texto_revisado"], onConflicto);
  const quedan = cantidadMarcas(texto);

  const enviar = () =>
    void f.enviar(
      {
        texto_revisado:
          obligatorio(texto, MAX_RESPUESTA, MSJ.obligatorio.textoRevisado) ?? (tieneMarcas(texto) ? MSJ.marcasSinResolver : undefined),
      },
      async () => {
        const cuerpo = { texto_revisado: texto.trim(), version_esperada: consulta.version };
        if (sugerencia) {
          onExito(await revisarAnonimizacionSugerencia(consulta.id, sugerencia.id, cuerpo), MSJ.exito.revisarSugerencia);
        } else {
          onExito(await revisarAnonimizacionEntrada(consulta.id, cuerpo), MSJ.exito.revisarEntrada);
        }
      },
    );

  return (
    <FormularioAccion
      titulo={sugerencia ? "Revisar datos resaltados" : "Revisar texto anonimizado"}
      etiquetaEnviar="Guardar revisión"
      formulario={f}
      onEnviar={enviar}
      onCerrar={onCerrar}
      focoInicial={foco}
      ancho
    >
      <p className="aviso aviso--advertencia">
        <span aria-hidden="true">⚠ </span>
        {sugerencia ? MSJ.ex08 : MSJ.revisionEntrada}
      </p>
      {sugerencia ? (
        <>
          <h3 className="revision__titulo">Vista previa</h3>
          <VistaMarcada texto={texto} />
          <p className="nota" aria-live="polite">
            {quedan === 0
              ? "No quedan fragmentos marcados."
              : quedan === 1
                ? "Queda 1 fragmento marcado ⟦…⟧ para reemplazar o borrar."
                : `Quedan ${quedan} fragmentos marcados ⟦…⟧ para reemplazar o borrar.`}
          </p>
        </>
      ) : null}
      <CampoTexto
        id={`${id}-texto`}
        etiqueta="Texto revisado"
        valor={texto}
        onCambio={setTexto}
        max={MAX_RESPUESTA}
        filas={8}
        obligatorio
        campoRef={foco}
        error={f.errores.texto_revisado}
        ayuda="Al guardar se vuelve a verificar que no queden datos personales"
      />
    </FormularioAccion>
  );
}
