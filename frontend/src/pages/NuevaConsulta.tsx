import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { ErrorApi, mensajeDeError } from "../api/client";
import { CODIGO_CONSULTA, registrarConsulta } from "../api/consultas";
import type { ItemCatalogo } from "../api/tipos";
import { EstadoCargando, EstadoError } from "../components/Estado";
import { Pagina } from "../components/Pagina";
import { hoyArgentina } from "../consultas/formato";
import { MAX_ASUNTO, MAX_SOLICITANTE, MAX_TEXTO, largo, miles, ORDEN_CAMPOS as ORDEN, validarConsulta, type Campo, type Errores, type Valores } from "../consultas/validacion";
import { useCatalogo } from "../consultas/useCatalogo";
import { useSesion } from "../sesion/contexto";
import type { EstadoNavegacionDetalle } from "./DetalleConsulta";

/** Campo del backend (`campo` del error) → campo del formulario. */
function campoDeError(campo: string | null): Campo | null {
  return campo && (ORDEN as string[]).includes(campo) ? (campo as Campo) : null;
}

const CODIGOS_DE_CAMPO: string[] = [
  CODIGO_CONSULTA.ASUNTO_CON_DATOS_PERSONALES,
  CODIGO_CONSULTA.FECHA_PROBLEMA_FUTURA,
  CODIGO_CONSULTA.CANAL_INVALIDO,
  CODIGO_CONSULTA.AREA_INVALIDA,
  CODIGO_CONSULTA.MODULO_INVALIDO,
];

/** Pantalla 2 · Nueva consulta (Operador). Un solo paso, con "Registrar y pedir sugerencia". */
export function NuevaConsulta() {
  const sesion = useSesion();
  const migas = (
    <>
      <Link to="/consultas">Consultas</Link> › Nueva consulta
    </>
  );
  if (!sesion.menu.includes("nueva_consulta")) {
    return (
      <Pagina titulo="Nueva consulta" migas={migas}>
        <p className="aviso">
          <span aria-hidden="true">ℹ </span>Solo los operadores pueden registrar consultas.
        </p>
        <p>
          <Link to="/consultas">Volver a la bandeja</Link>
        </p>
      </Pagina>
    );
  }
  return (
    <Pagina titulo="Nueva consulta" migas={migas}>
      <Formulario />
    </Pagina>
  );
}

function Formulario() {
  const canales = useCatalogo("canal");
  const areas = useCatalogo("area");
  const modulos = useCatalogo("modulo");
  const estados = [canales, areas, modulos];

  if (estados.some((c) => c.estado.tipo === "error")) {
    const primero = estados.find((c) => c.estado.tipo === "error")?.estado;
    return (
      <EstadoError
        titulo="No pudimos cargar las listas del formulario"
        mensaje={primero?.tipo === "error" ? primero.mensaje : ""}
        onReintentar={() => estados.forEach((c) => c.estado.tipo === "error" && c.recargar())}
      />
    );
  }
  if (canales.estado.tipo !== "ok" || areas.estado.tipo !== "ok" || modulos.estado.tipo !== "ok") {
    return <EstadoCargando mensaje="Cargando las listas del formulario…" />;
  }
  return <FormularioConsulta canales={canales.estado.items} areas={areas.estado.items} modulos={modulos.estado.items} />;
}

interface PropsFormulario {
  canales: ItemCatalogo[];
  areas: ItemCatalogo[];
  modulos: ItemCatalogo[];
}

function FormularioConsulta({ canales, areas, modulos }: PropsFormulario) {
  const navigate = useNavigate();
  const id = useId();
  const hoy = hoyArgentina();
  const [valores, setValores] = useState<Valores>({
    asunto: "",
    canal_id: "",
    solicitante: "",
    area_id: "",
    // Con un solo módulo activo, se preselecciona (reconocer antes que recordar).
    modulo_id: modulos.length === 1 && modulos[0] ? String(modulos[0].id) : "",
    fecha_problema: "",
    texto: "",
  });
  const [errores, setErrores] = useState<Errores>({});
  const [errorGeneral, setErrorGeneral] = useState<string | null>(null);
  const [enviando, setEnviando] = useState<null | "registrar" | "sugerir">(null);
  const [focoEn, setFocoEn] = useState<Campo | null>(null);
  const accion = useRef<"registrar" | "sugerir">("sugerir");
  const enCurso = useRef(false);
  const refs = useRef<Partial<Record<Campo, HTMLElement | null>>>({});

  useEffect(() => {
    if (focoEn) {
      refs.current[focoEn]?.focus();
      setFocoEn(null);
    }
  }, [focoEn]);

  const cambiar = (campo: Campo) => (e: { target: { value: string } }) => {
    const valor = e.target.value;
    setValores((v) => ({ ...v, [campo]: valor }));
    if (errores[campo]) setErrores((er) => ({ ...er, [campo]: undefined }));
  };

  const enviar = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (enCurso.current) return; // sin doble envío
    const nuevos = validarConsulta(valores, hoy);
    setErrores(nuevos);
    setErrorGeneral(null);
    const primero = ORDEN.find((c) => nuevos[c]);
    if (primero) {
      setFocoEn(primero);
      return;
    }
    enCurso.current = true;
    const pedirSugerencia = accion.current === "sugerir";
    setEnviando(accion.current);
    try {
      const consulta = await registrarConsulta({
        asunto: valores.asunto.trim(),
        fecha_problema: valores.fecha_problema,
        canal_id: Number(valores.canal_id),
        area_id: Number(valores.area_id),
        modulo_id: Number(valores.modulo_id),
        solicitante: valores.solicitante.trim(),
        texto: valores.texto.trim(),
      });
      const estado: EstadoNavegacionDetalle = { registrada: consulta.numero, pedirSugerencia };
      navigate(`/consultas/${consulta.id}`, { state: estado });
    } catch (err) {
      enCurso.current = false;
      setEnviando(null);
      const campo = err instanceof ErrorApi ? campoDeError(err.campo) : null;
      if (err instanceof ErrorApi && campo) {
        const mensaje = CODIGOS_DE_CAMPO.includes(err.codigo) ? err.message : "Revisá este dato.";
        setErrores({ [campo]: mensaje });
        setFocoEn(campo);
      } else {
        setErrorGeneral(mensajeDeError(err));
      }
    }
  };

  const ids = (campo: Campo) => ({ campo: `${id}-${campo}`, error: `${id}-${campo}-error`, ayuda: `${id}-${campo}-ayuda` });
  const describe = (campo: Campo, ...extra: string[]) =>
    [...extra, errores[campo] ? ids(campo).error : null].filter(Boolean).join(" ") || undefined;
  const mensajeError = (campo: Campo) =>
    errores[campo] ? (
      <span id={ids(campo).error} className="campo__error">
        <span aria-hidden="true">⚠ </span>
        {errores[campo]}
      </span>
    ) : null;
  const ref = (campo: Campo) => (el: HTMLElement | null) => {
    refs.current[campo] = el;
  };

  const selector = (campo: Campo, etiqueta: string, vacio: string, items: ItemCatalogo[]) => (
    <div className="campo">
      <label htmlFor={ids(campo).campo}>{etiqueta}</label>
      <select
        id={ids(campo).campo}
        ref={ref(campo)}
        value={valores[campo]}
        onChange={cambiar(campo)}
        required
        aria-invalid={errores[campo] ? true : undefined}
        aria-describedby={describe(campo)}
      >
        <option value="">{vacio}</option>
        {items.map((i) => (
          <option key={i.id} value={i.id}>
            {i.nombre}
          </option>
        ))}
      </select>
      {mensajeError(campo)}
    </div>
  );

  const largoAsunto = largo(valores.asunto.trim());
  const largoSolicitante = largo(valores.solicitante.trim());
  const largoTexto = largo(valores.texto.trim());

  return (
    <form className="formulario" onSubmit={(e) => void enviar(e)} noValidate aria-busy={enviando !== null}>
      <p className="nota">Todos los campos son obligatorios.</p>
      <div aria-live="assertive" aria-atomic="true">
        {errorGeneral ? (
          <div className="aviso aviso--error banner">
            <span aria-hidden="true">⚠ </span>
            <span>{errorGeneral}</span>
          </div>
        ) : null}
      </div>

      <div className="campo">
        <label htmlFor={ids("asunto").campo}>Asunto</label>
        <input
          id={ids("asunto").campo}
          ref={ref("asunto")}
          type="text"
          value={valores.asunto}
          onChange={cambiar("asunto")}
          autoComplete="off"
          required
          aria-invalid={errores.asunto ? true : undefined}
          aria-describedby={describe("asunto", ids("asunto").ayuda)}
        />
        <span id={ids("asunto").ayuda} className={`nota${largoAsunto > MAX_ASUNTO ? " campo__error" : ""}`}>
          Describí el problema en pocas palabras, sin datos del afiliado. {largoAsunto} / {MAX_ASUNTO} caracteres
        </span>
        {mensajeError("asunto")}
      </div>

      <div className="formulario__grilla">
        {selector("canal_id", "Canal", "Elegí un canal", canales)}
        <div className="campo">
          <label htmlFor={ids("solicitante").campo}>Solicitante</label>
          <input
            id={ids("solicitante").campo}
            ref={ref("solicitante")}
            type="text"
            value={valores.solicitante}
            onChange={cambiar("solicitante")}
            autoComplete="off"
            required
            aria-invalid={errores.solicitante ? true : undefined}
            aria-describedby={describe("solicitante", ids("solicitante").ayuda)}
          />
          <span id={ids("solicitante").ayuda} className={`nota${largoSolicitante > MAX_SOLICITANTE ? " campo__error" : ""}`}>
            {largoSolicitante} / {MAX_SOLICITANTE} caracteres
          </span>
          {mensajeError("solicitante")}
        </div>
        {selector("area_id", "Área del solicitante", "Elegí un área", areas)}
        {selector("modulo_id", "Módulo", "Elegí un módulo", modulos)}
        <div className="campo">
          <label htmlFor={ids("fecha_problema").campo}>Fecha del problema</label>
          <input
            id={ids("fecha_problema").campo}
            ref={ref("fecha_problema")}
            type="date"
            max={hoy}
            value={valores.fecha_problema}
            onChange={cambiar("fecha_problema")}
            required
            aria-invalid={errores.fecha_problema ? true : undefined}
            aria-describedby={describe("fecha_problema", ids("fecha_problema").ayuda)}
          />
          <span id={ids("fecha_problema").ayuda} className="nota">
            Día en que ocurrió el problema (no puede ser posterior a hoy). Define qué versión de la documentación se usa.
          </span>
          {mensajeError("fecha_problema")}
        </div>
      </div>

      <div className="campo">
        <label htmlFor={ids("texto").campo}>Texto de la consulta</label>
        <textarea
          id={ids("texto").campo}
          ref={ref("texto")}
          rows={8}
          value={valores.texto}
          onChange={cambiar("texto")}
          required
          aria-invalid={errores.texto ? true : undefined}
          aria-describedby={describe("texto", ids("texto").ayuda)}
        />
        <span id={ids("texto").ayuda} className={`nota${largoTexto > MAX_TEXTO ? " campo__error" : ""}`}>
          {miles(largoTexto)} / {miles(MAX_TEXTO)} caracteres. Los datos personales se ocultan antes de
          enviarse al asistente.
        </span>
        {mensajeError("texto")}
      </div>

      <div className="acciones">
        <button
          type="submit"
          className="boton boton--primario"
          disabled={enviando !== null}
          onClick={() => {
            accion.current = "sugerir";
          }}
        >
          {enviando === "sugerir" ? "Registrando…" : "Registrar y pedir sugerencia"}
        </button>
        <button
          type="submit"
          className="boton"
          disabled={enviando !== null}
          onClick={() => {
            accion.current = "registrar";
          }}
        >
          {enviando === "registrar" ? "Registrando…" : "Registrar"}
        </button>
        <Link to="/consultas" className="boton">
          Cancelar
        </Link>
      </div>
    </form>
  );
}
