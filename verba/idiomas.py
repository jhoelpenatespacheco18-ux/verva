"""Carga de los idiomas de palabras clave.

Cada idioma es un archivo JSON en verba/palabras/. Para crear uno nuevo,
copia es.json, traduce los valores y cambia el campo "codigo".
Las claves internas (como "SI" o "MOSTRAR") no cambian.
"""
import json
import unicodedata
from pathlib import Path

CARPETA = Path(__file__).parent / "palabras"


def _normalizar(palabra):
    """Quita tildes y pasa a minúsculas, para aceptar 'funcion' y 'función'."""
    descompuesta = unicodedata.normalize("NFD", palabra)
    sin_tildes = "".join(c for c in descompuesta if not unicodedata.combining(c))
    return sin_tildes.lower()


class Idioma:
    def __init__(self, datos):
        self.codigo = datos["codigo"]
        self.nombre = datos["nombre"]
        self.palabras = datos["palabras"]
        self.funciones = datos["funciones"]
        self.tipos = datos["tipos"]
        self.mensajes = datos["mensajes"]
        self.metodos = datos["metodos"]
        self._indice_metodos = {_normalizar(p): c for c, p in self.metodos.items()}

    def mensaje(self, clave, *args):
        return self.mensajes[clave].format(*args)

    def metodo_canonico(self, nombre):
        return self._indice_metodos.get(_normalizar(nombre))


def disponibles():
    return sorted(ruta.stem for ruta in CARPETA.glob("*.json"))


def cargar(codigo):
    if codigo not in disponibles():
        opciones = ", ".join(disponibles())
        raise ValueError(f"idioma '{codigo}' no disponible; opciones: {opciones}")
    with (CARPETA / f"{codigo}.json").open(encoding="utf-8") as archivo:
        return Idioma(json.load(archivo))
