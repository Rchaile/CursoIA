"""Errores tipados del gateway de IA.

Los mensajes están en español y son aptos para mostrar o loguear: nunca incluyen el prompt, la
respuesta del modelo, URLs ni el mensaje de la excepción de origen. El asistente traduce
`IATimeout` / `IACircuitoAbierto` / `IAError` a `PENDIENTE_SUGERENCIA` (EX-03).
"""


class IAError(RuntimeError):
    """Falla genérica al hablar con el servicio de IA."""

    mensaje_por_defecto = "El servicio de IA no está disponible en este momento."

    def __init__(self, mensaje: str | None = None) -> None:
        super().__init__(mensaje or self.mensaje_por_defecto)


class IATimeout(IAError):
    mensaje_por_defecto = "El servicio de IA no respondió dentro del tiempo límite."


class IACircuitoAbierto(IAError):
    mensaje_por_defecto = "El servicio de IA está temporalmente suspendido por fallas repetidas."


class IARespuestaInvalida(IAError):
    mensaje_por_defecto = "El servicio de IA devolvió una respuesta con formato inesperado."
