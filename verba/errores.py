"""Errores que puede producir Verba."""


class ErrorVerba(Exception):
    """Error de Verba, con la línea donde ocurrió.

    `incompleto` indica que el código terminó antes de cerrar un bloque.
    La consola lo usa para pedir más líneas en lugar de mostrar un error.
    """

    def __init__(self, mensaje, linea=None, incompleto=False):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.linea = linea
        self.incompleto = incompleto
        self.archivo = None
        # (nombre de la función, línea de la llamada), del más interno al más externo
        self.pila = []
