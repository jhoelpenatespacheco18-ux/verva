"""Convierte los tokens en un árbol de sintaxis.

Cada nodo es un `Nodo`: su tipo, la línea donde empieza y sus datos.
"""
from dataclasses import dataclass

from .errores import ErrorVerba
from .lexer import tokenizar

COMPARACIONES = ("==", "!=", "<", "<=", ">", ">=")
LITERALES = {"VERDADERO": True, "FALSO": False, "NADA": None}


@dataclass
class Nodo:
    tipo: str
    linea: int
    datos: tuple


class Parser:
    def __init__(self, tokens, idioma):
        self.tokens = tokens
        self.pos = 0
        self.idioma = idioma
        self.en_funcion = False
        self.en_ciclo = False

    # --- Utilidades --------------------------------------------------

    def actual(self):
        return self.tokens[self.pos]

    def avanzar(self):
        tok = self.tokens[self.pos]
        if tok.tipo != "EOF":
            self.pos += 1
        return tok

    def es(self, tipo, valor=None):
        tok = self.actual()
        return tok.tipo == tipo and (valor is None or tok.valor == valor)

    def es_palabra(self, clave):
        return self.es("PALABRA", clave)

    def es_op(self, op):
        return self.es("OP", op)

    def saltar_saltos(self):
        while self.es("NL"):
            self.avanzar()

    def describir(self, tok):
        if tok.tipo == "EOF":
            return self.idioma.mensaje("fin_archivo")
        if tok.tipo == "NL":
            return self.idioma.mensaje("salto_linea")
        if tok.tipo == "PALABRA":
            return f"'{self.idioma.palabras[tok.valor]}'"
        if tok.tipo == "CADENA":
            return f'"{tok.valor}"'
        return f"'{tok.valor}'"

    def esperar(self, tipo, valor=None):
        if self.es(tipo, valor):
            return self.avanzar()
        tok = self.actual()
        if tipo == "PALABRA":
            esperado = f"'{self.idioma.palabras[valor]}'"
        elif tipo == "OP":
            esperado = f"'{valor}'"
        else:
            esperado = self.idioma.mensaje("nombre")
        mensaje = self.idioma.mensaje("token_inesperado", self.describir(tok), esperado)
        raise ErrorVerba(mensaje, tok.linea)

    def inicia_expresion(self):
        tok = self.actual()
        if tok.tipo in ("NUMERO", "CADENA", "IDENT"):
            return True
        if tok.tipo == "PALABRA":
            return tok.valor in ("VERDADERO", "FALSO", "NADA", "NO")
        if tok.tipo == "OP":
            return tok.valor in ("(", "[", "{", "-")
        return False

    # --- Programa y bloques ------------------------------------------

    def programa(self):
        sentencias = []
        self.saltar_saltos()
        while not self.es("EOF"):
            sentencias.append(self.sentencia())
            self.saltar_saltos()
        return sentencias

    def bloque(self, terminadores):
        sentencias = []
        while True:
            self.saltar_saltos()
            tok = self.actual()
            if tok.tipo == "EOF":
                mensaje = self.idioma.mensaje("fin_inesperado")
                raise ErrorVerba(mensaje, tok.linea, incompleto=True)
            if tok.tipo == "PALABRA" and tok.valor in terminadores:
                return sentencias
            sentencias.append(self.sentencia())

    def ciclo(self):
        guardado = self.en_ciclo
        self.en_ciclo = True
        cuerpo = self.bloque({"FIN"})
        self.en_ciclo = guardado
        return cuerpo

    # --- Sentencias --------------------------------------------------

    def sentencia(self):
        tok = self.actual()
        if tok.tipo == "PALABRA":
            clave = tok.valor
            if clave == "VARIABLE":
                return self.declaracion()
            if clave == "SI":
                return self.si()
            if clave == "MIENTRAS":
                return self.mientras()
            if clave == "PARA":
                return self.para()
            if clave == "FUNCION":
                return self.funcion()
            if clave == "DEVOLVER":
                return self.devolver()
            if clave in ("ROMPER", "CONTINUAR"):
                return self.control(clave)
            if clave == "INTENTAR":
                return self.intentar()
            if clave == "LANZAR":
                return self.lanzar()
            if clave == "IMPORTAR":
                return self.importar()
        return self.expresion_o_asignacion()

    def declaracion(self):
        linea = self.avanzar().linea
        nombre = self.esperar("IDENT").valor
        self.esperar("OP", "=")
        return Nodo("declarar", linea, (nombre, self.expresion()))

    def si(self):
        linea = self.avanzar().linea
        condicion = self.expresion()
        cuerpo = self.bloque({"SINO", "FIN"})
        sino = None
        if self.es_palabra("SINO"):
            self.avanzar()
            sino = self.bloque({"FIN"})
        self.esperar("PALABRA", "FIN")
        return Nodo("si", linea, (condicion, cuerpo, sino))

    def mientras(self):
        linea = self.avanzar().linea
        condicion = self.expresion()
        cuerpo = self.ciclo()
        self.esperar("PALABRA", "FIN")
        return Nodo("mientras", linea, (condicion, cuerpo))

    def para(self):
        linea = self.avanzar().linea
        self.esperar("PALABRA", "CADA")
        nombre = self.esperar("IDENT").valor
        self.esperar("PALABRA", "EN")
        iterable = self.expresion()
        cuerpo = self.ciclo()
        self.esperar("PALABRA", "FIN")
        return Nodo("para", linea, (nombre, iterable, cuerpo))

    def funcion(self):
        linea = self.avanzar().linea
        nombre = self.esperar("IDENT").valor
        self.esperar("OP", "(")
        parametros = []
        if not self.es_op(")"):
            parametros.append(self.esperar("IDENT").valor)
            while self.es_op(","):
                self.avanzar()
                parametros.append(self.esperar("IDENT").valor)
        self.esperar("OP", ")")

        guardado = (self.en_funcion, self.en_ciclo)
        self.en_funcion, self.en_ciclo = True, False
        cuerpo = self.bloque({"FIN"})
        self.en_funcion, self.en_ciclo = guardado

        self.esperar("PALABRA", "FIN")
        return Nodo("funcion", linea, (nombre, parametros, cuerpo))

    def devolver(self):
        tok = self.avanzar()
        if not self.en_funcion:
            mensaje = self.idioma.mensaje("fuera_de_funcion", self.idioma.palabras["DEVOLVER"])
            raise ErrorVerba(mensaje, tok.linea)
        valor = self.expresion() if self.inicia_expresion() else None
        return Nodo("devolver", tok.linea, (valor,))

    def control(self, clave):
        tok = self.avanzar()
        if not self.en_ciclo:
            mensaje = self.idioma.mensaje("fuera_de_ciclo", self.idioma.palabras[clave])
            raise ErrorVerba(mensaje, tok.linea)
        tipo = "romper" if clave == "ROMPER" else "continuar"
        return Nodo(tipo, tok.linea, ())

    def intentar(self):
        linea = self.avanzar().linea
        cuerpo = self.bloque({"CAPTURAR"})
        self.esperar("PALABRA", "CAPTURAR")
        nombre = self.esperar("IDENT").valor
        manejador = self.bloque({"FIN"})
        self.esperar("PALABRA", "FIN")
        return Nodo("intentar", linea, (cuerpo, nombre, manejador))

    def importar(self):
        linea = self.avanzar().linea
        return Nodo("importar", linea, (self.expresion(),))

    def lanzar(self):
        linea = self.avanzar().linea
        return Nodo("lanzar", linea, (self.expresion(),))

    def expresion_o_asignacion(self):
        linea = self.actual().linea
        izquierda = self.expresion()
        if self.es_op("="):
            self.avanzar()
            if izquierda.tipo not in ("nombre", "indice"):
                raise ErrorVerba(self.idioma.mensaje("no_asignable"), linea)
            return Nodo("asignar", linea, (izquierda, self.expresion()))
        return Nodo("expresion", linea, (izquierda,))

    # --- Expresiones -------------------------------------------------

    def expresion(self):
        return self.o()

    def o(self):
        izquierda = self.y()
        while self.es_palabra("O"):
            linea = self.avanzar().linea
            izquierda = Nodo("logico", linea, ("o", izquierda, self.y()))
        return izquierda

    def y(self):
        izquierda = self.no()
        while self.es_palabra("Y"):
            linea = self.avanzar().linea
            izquierda = Nodo("logico", linea, ("y", izquierda, self.no()))
        return izquierda

    def no(self):
        if self.es_palabra("NO"):
            linea = self.avanzar().linea
            return Nodo("no", linea, (self.no(),))
        return self.comparacion()

    def _binaria(self, operadores, siguiente):
        izquierda = siguiente()
        while self.actual().tipo == "OP" and self.actual().valor in operadores:
            tok = self.avanzar()
            izquierda = Nodo("binaria", tok.linea, (tok.valor, izquierda, siguiente()))
        return izquierda

    def comparacion(self):
        return self._binaria(COMPARACIONES, self.suma)

    def suma(self):
        return self._binaria(("+", "-"), self.producto)

    def producto(self):
        return self._binaria(("*", "/", "%"), self.unario)

    def unario(self):
        if self.es_op("-"):
            linea = self.avanzar().linea
            return Nodo("negativo", linea, (self.unario(),))
        return self.postfijo()

    def postfijo(self):
        expr = self.primario()
        while True:
            if self.es_op("("):
                linea = self.avanzar().linea
                argumentos = self.lista_de_expresiones(")")
                expr = Nodo("llamada", linea, (expr, argumentos))
            elif self.es_op("."):
                linea = self.avanzar().linea
                nombre = self.esperar("IDENT").valor
                expr = Nodo("atributo", linea, (expr, nombre))
            elif self.es_op("["):
                linea = self.avanzar().linea
                self.saltar_saltos()
                indice = self.expresion()
                self.saltar_saltos()
                self.esperar("OP", "]")
                expr = Nodo("indice", linea, (expr, indice))
            else:
                return expr

    def primario(self):
        tok = self.actual()
        if tok.tipo in ("NUMERO", "CADENA"):
            self.avanzar()
            return Nodo("literal", tok.linea, (tok.valor,))
        if tok.tipo == "IDENT":
            self.avanzar()
            return Nodo("nombre", tok.linea, (tok.valor,))
        if tok.tipo == "PALABRA" and tok.valor in LITERALES:
            self.avanzar()
            return Nodo("literal", tok.linea, (LITERALES[tok.valor],))
        if self.es_op("("):
            self.avanzar()
            self.saltar_saltos()
            expr = self.expresion()
            self.saltar_saltos()
            self.esperar("OP", ")")
            return expr
        if self.es_op("["):
            self.avanzar()
            return Nodo("lista", tok.linea, (self.lista_de_expresiones("]"),))
        if self.es_op("{"):
            return self.diccionario()
        mensaje = self.idioma.mensaje(
            "token_inesperado", self.describir(tok), self.idioma.mensaje("expresion")
        )
        raise ErrorVerba(mensaje, tok.linea)

    def lista_de_expresiones(self, cierre):
        """Lee expresiones separadas por comas hasta el delimitador de cierre."""
        items = []
        self.saltar_saltos()
        if self.es_op(cierre):
            self.avanzar()
            return items
        while True:
            self.saltar_saltos()
            items.append(self.expresion())
            self.saltar_saltos()
            if self.es_op(","):
                self.avanzar()
                continue
            self.esperar("OP", cierre)
            return items

    def diccionario(self):
        linea = self.avanzar().linea
        pares = []
        self.saltar_saltos()
        while not self.es_op("}"):
            clave = self.expresion()
            self.saltar_saltos()
            self.esperar("OP", ":")
            self.saltar_saltos()
            pares.append((clave, self.expresion()))
            self.saltar_saltos()
            if self.es_op(","):
                self.avanzar()
                self.saltar_saltos()
            elif not self.es_op("}"):
                self.esperar("OP", "}")
        self.avanzar()
        return Nodo("diccionario", linea, (pares,))


def analizar(codigo, idioma):
    """Convierte código fuente en sentencias. Siempre lanza ErrorVerba ante un problema."""
    try:
        return Parser(tokenizar(codigo, idioma), idioma).programa()
    except RecursionError:
        raise ErrorVerba(idioma.mensaje("demasiadas_llamadas"))
