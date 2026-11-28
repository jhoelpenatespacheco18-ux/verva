"""Convierte el texto del programa en una lista de tokens."""
from dataclasses import dataclass

from .errores import ErrorVerba
from .idiomas import _normalizar

DIGITOS = "0123456789"
# Los enteros son de 64 bits con signo. Un literal no puede ser negativo: el signo es el operador
# unario, así que el mínimo -9223372036854775808 se escribe como -9223372036854775807 - 1.
ENTERO_MAX = 2**63 - 1
ENTERO_MIN = -(2**63)
OPERADORES_DOBLES = ("==", "!=", "<=", ">=")
OPERADORES = "+-*/%=<>()[]{},:."
ESCAPES = {"n": "\n", "t": "\t", "\\": "\\", '"': '"', "'": "'"}


@dataclass
class Token:
    tipo: str   # NUMERO, CADENA, IDENT, PALABRA, OP, NL o EOF
    valor: object
    linea: int


def tokenizar(texto, idioma):
    palabras = {_normalizar(palabra): clave for clave, palabra in idioma.palabras.items()}
    tokens = []
    i, linea, n = 0, 1, len(texto)

    while i < n:
        c = texto[i]

        if c == "\n":
            tokens.append(Token("NL", None, linea))
            linea += 1
            i += 1

        elif c in " \t\r":
            i += 1

        elif c == "#":
            while i < n and texto[i] != "\n":
                i += 1

        elif c in DIGITOS:
            j = i
            while j < n and texto[j] in DIGITOS:
                j += 1
            if j + 1 < n and texto[j] == "." and texto[j + 1] in DIGITOS:
                j += 1
                while j < n and texto[j] in DIGITOS:
                    j += 1
                tokens.append(Token("NUMERO", float(texto[i:j]), linea))
            else:
                valor = int(texto[i:j])
                if valor > ENTERO_MAX:
                    raise ErrorVerba(idioma.mensaje("entero_fuera_de_rango", texto[i:j]), linea)
                tokens.append(Token("NUMERO", valor, linea))
            i = j

        elif c in "\"'":
            j = i + 1
            trozos = []
            while True:
                if j >= n or texto[j] == "\n":
                    raise ErrorVerba(idioma.mensaje("cadena_sin_cerrar"), linea)
                actual = texto[j]
                if actual == c:
                    break
                if actual == "\\" and j + 1 < n:
                    siguiente = texto[j + 1]
                    trozos.append(ESCAPES.get(siguiente, siguiente))
                    j += 2
                else:
                    trozos.append(actual)
                    j += 1
            tokens.append(Token("CADENA", "".join(trozos), linea))
            i = j + 1

        elif c.isalpha() or c == "_":
            j = i
            while j < n and (texto[j].isalnum() or texto[j] == "_"):
                j += 1
            palabra = texto[i:j]
            clave = _normalizar(palabra)
            if clave in palabras:
                tokens.append(Token("PALABRA", palabras[clave], linea))
            else:
                tokens.append(Token("IDENT", palabra, linea))
            i = j

        elif texto[i:i + 2] in OPERADORES_DOBLES:
            tokens.append(Token("OP", texto[i:i + 2], linea))
            i += 2

        elif c in OPERADORES:
            tokens.append(Token("OP", c, linea))
            i += 1

        else:
            raise ErrorVerba(idioma.mensaje("caracter_inesperado", c), linea)

    tokens.append(Token("EOF", None, linea))
    return tokens
