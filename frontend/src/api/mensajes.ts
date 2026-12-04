/**
 * Mensajes de sesión que el frontend muestra con texto fijo (docs/07, docs/05 "Sesión").
 * Coinciden con los del backend (`app/modules/seguridad/service.py`); se fijan acá para que el texto
 * de EX-04 sea siempre el exacto de docs/07 aunque el backend no mande cuerpo (p. ej. un proxy).
 */

/** EX-04 (docs/07): login institucional caído. */
export const MENSAJE_EX04 = "El sistema de ingreso institucional no responde. Intentá en unos minutos.";

/** 401 durante el uso (sesión vencida, revocada o inválida). */
export const MENSAJE_SESION_TERMINADA = "Tu sesión terminó. Volvé a ingresar.";

export const MENSAJE_CREDENCIALES_INVALIDAS = "Usuario o contraseña incorrectos.";
export const MENSAJE_NO_HABILITADO = "Tu usuario no está habilitado en AIMA. Pedile acceso al administrador.";
export const MENSAJE_INACTIVO = "Tu usuario está inactivo en AIMA. Pedile al administrador que lo reactive.";

/** Códigos de error de sesión de docs/05. */
export const CODIGO = {
  NO_AUTENTICADO: "NO_AUTENTICADO",
  CREDENCIALES_INVALIDAS: "CREDENCIALES_INVALIDAS",
  NO_HABILITADO: "NO_HABILITADO",
  USUARIO_INACTIVO: "USUARIO_INACTIVO",
  LOGIN_NO_DISPONIBLE: "LOGIN_NO_DISPONIBLE",
  CSRF_INVALIDO: "CSRF_INVALIDO",
  SIN_PERMISO: "SIN_PERMISO",
} as const;
