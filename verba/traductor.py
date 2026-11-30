"""Traduce un programa de Verba de un idioma a otro.

Cambia las palabras clave, las funciones integradas y los métodos. Las cadenas, los
comentarios, los números y la indentación se copian tal cual. Si un nombre del programa
coincide con una palabra del idioma de destino, la traducción se detiene, porque el
resultado cambiaría de significado.
"""
from .errores import ErrorVerba
from .idiomas import _normalizar

# Las secciones de tipos no se traducen: solo aparecen en mensajes de error.
SECCIONES = ("palabras", "funciones", "metodos")


def _mapa(origen, destino):
    """Palabra normalizada del idioma de origen -> palabra equivalente del destino."""
    mapa = {}
    for seccion in SECCIONES:
        del_origen = getattr(origen, seccion)
        del_destino = getattr(destino, seccion)
        for clave, palabra in del_origen.items():
            if clave not in del_destino:
                continue
            normalizada = _normalizar(palabra)
            nueva = del_destino[clave]
            if mapa.get(normalizada, nueva) != nueva:
                raise ValueError(f"la palabra '{palabra}' tiene dos traducciones distintas")
            mapa[normalizada] = nueva
    return mapa


def _fin_de_cadena(codigo, i):
    """Devuelve la posición justo después de la cadena que empieza en i."""
    comilla = codigo[i]
    j = i + 1
    n = len(codigo)
    while j < n and codigo[j] != "\n" and codigo[j] != comilla:
        if codigo[j] == "\\" and j + 1 < n and codigo[j + 1] != "\n":
            j += 2
        else:
            j += 1
    if j < n and codigo[j] == comilla:
        j += 1
    return j


def traducir(codigo, origen, destino):
    """Devuelve el programa escrito en el idioma destino.

    Lanza ErrorVerba si un nombre del programa coincide con una palabra del destino.
    """
    mapa = _mapa(origen, destino)
    reservadas_destino = set(mapa.values())
    reservadas_destino = {_normalizar(p) for p in reservadas_destino}

    partes = []
    i, n = 0, len(codigo)
    while i < n:
        c = codigo[i]

        if c == "#":
            fin = codigo.find("\n", i)
            fin = n if fin == -1 else fin
            partes.append(codigo[i:fin])
            i = fin

        elif c in "\"'":
            fin = _fin_de_cadena(codigo, i)
            partes.append(codigo[i:fin])
            i = fin

        elif c.isalpha() or c == "_":
            j = i
            while j < n and (codigo[j].isalnum() or codigo[j] == "_"):
                j += 1
            palabra = codigo[i:j]
            clave = _normalizar(palabra)
            if clave in mapa:
                partes.append(mapa[clave])
            else:
                if clave in reservadas_destino:
                    linea = codigo.count("\n", 0, i) + 1
                    raise ErrorVerba(
                        f"el nombre '{palabra}' ya es una palabra de {destino.nombre}; "
                        "renómbralo antes de traducir",
                        linea,
                    )
                partes.append(palabra)
            i = j

        else:
            partes.append(c)
            i += 1

    return "".join(partes)
