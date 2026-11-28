"""Verba: un lenguaje de programación con palabras clave en el idioma que elijas."""
from .idiomas import cargar, disponibles
from .interprete import Interprete
from .parser import analizar

__version__ = "0.3.0"


def preparar(codigo, idioma):
    """Convierte el código fuente en sentencias listas para ejecutar."""
    return analizar(codigo, idioma)


def ejecutar_codigo(codigo, idioma="es", salida=print, entrada=input, directorio=None, max_pasos=None):
    """Ejecuta un programa completo y devuelve el intérprete usado."""
    if isinstance(idioma, str):
        idioma = cargar(idioma)
    interprete = Interprete(
        idioma, salida=salida, entrada=entrada, directorio=directorio, max_pasos=max_pasos
    )
    interprete.ejecutar(preparar(codigo, idioma))
    return interprete


__all__ = ["ejecutar_codigo", "preparar", "cargar", "disponibles", "Interprete", "__version__"]
