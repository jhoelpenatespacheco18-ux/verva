"""Ejecuta el árbol de sintaxis producido por el analizador."""
import operator
import re
import sys
from pathlib import Path

from .errores import ErrorVerba
from .lexer import ENTERO_MAX, ENTERO_MIN
from .parser import analizar

LIMITE_LLAMADAS = 200
LIMITE_ELEMENTOS = 1_000_000  # tamaño máximo que puede generar rango()
# Número válido: signo opcional, dígitos y, si hay, parte decimal con punto o coma.
_PATRON_NUMERO = re.compile(r"[+-]?[0-9]+(?:[.,][0-9]+)?")
ORDEN = {"<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge}


class Entorno:
    """Ámbito de variables. Cada ámbito apunta al que lo contiene."""

    def __init__(self, padre=None):
        self.vars = {}
        self.padre = padre


class Funcion:
    def __init__(self, nombre, parametros, cuerpo, entorno, archivo=None):
        self.nombre = nombre
        self.parametros = parametros
        self.cuerpo = cuerpo
        self.entorno = entorno
        self.archivo = archivo  # archivo donde se definió, para los mensajes de error


class FuncionIntegrada:
    def __init__(self, nombre, fn, aridad):
        self.nombre = nombre
        self.fn = fn
        self.aridad = aridad  # None: acepta cualquier cantidad de argumentos


class _Retorno(Exception):
    def __init__(self, valor):
        super().__init__()
        self.valor = valor


class _Romper(Exception):
    pass


class _Continuar(Exception):
    pass


def es_numero(valor):
    # type() en lugar de isinstance: así 'verdadero' (un bool) no cuenta como número.
    tipo = type(valor)
    return tipo is int or tipo is float


# Operaciones que se resuelven directamente cuando ambos operandos son números.
_OPS_RAPIDAS = {
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
    "==": operator.eq,
    "!=": operator.ne,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}


def verdad(valor):
    if valor is None:
        return False
    if isinstance(valor, bool):
        return valor
    if isinstance(valor, (str, list, dict)):
        return len(valor) > 0
    if es_numero(valor):
        return valor != 0
    return True


def _igual(a, b):
    # Evita que 1 sea igual a verdadero, también dentro de listas y diccionarios.
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_igual(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_igual(v, b[k]) for k, v in a.items())
    return a == b


class Interprete:
    def __init__(
        self, idioma, salida=print, entrada=input, directorio=None, max_pasos=None, archivo=None
    ):
        self.idioma = idioma
        self.salida = salida
        self.entrada = entrada
        self.global_ = Entorno()
        self.profundidad = 0
        self.archivo_actual = archivo
        self.directorio_actual = Path(directorio) if directorio else Path.cwd()
        self.cargados = {}   # ruta resuelta -> entorno del módulo ya ejecutado
        self.en_carga = set()  # módulos que se están ejecutando, para detectar ciclos
        self.max_pasos = max_pasos
        self.pasos = 0
        # Cada llamada de Verba usa varios marcos de Python.
        sys.setrecursionlimit(max(sys.getrecursionlimit(), 10000))
        for clave, (fn, aridad) in _INTEGRADAS.items():
            nombre = idioma.funciones[clave]
            self.global_.vars[nombre] = FuncionIntegrada(nombre, fn, aridad)

    # --- Ejecución de sentencias -------------------------------------

    def ejecutar(self, sentencias):
        for sentencia in sentencias:
            self.ejecutar_sentencia(sentencia, self.global_)

    def bloque(self, sentencias, entorno):
        for sentencia in sentencias:
            self.ejecutar_sentencia(sentencia, entorno)

    def _contar_paso(self, linea):
        self.pasos += 1
        if self.max_pasos is not None and self.pasos > self.max_pasos:
            raise ErrorVerba(self.idioma.mensaje("limite_pasos", self.max_pasos), linea)

    def ejecutar_sentencia(self, nodo, entorno):
        self._contar_paso(nodo.linea)
        try:
            self._ejecutar(nodo, entorno)
        except ErrorVerba as error:
            if error.linea is None:
                error.linea = nodo.linea
            raise

    def _ejecutar(self, nodo, entorno):
        tipo, datos = nodo.tipo, nodo.datos

        if tipo == "declarar":
            nombre, expresion = datos
            entorno.vars[nombre] = self.evaluar(expresion, entorno)

        elif tipo == "asignar":
            destino, expresion = datos
            self._asignar(destino, self.evaluar(expresion, entorno), entorno)

        elif tipo == "expresion":
            self.evaluar(datos[0], entorno)

        elif tipo == "si":
            condicion, cuerpo, sino = datos
            if verdad(self.evaluar(condicion, entorno)):
                self.bloque(cuerpo, Entorno(entorno))
            elif sino is not None:
                self.bloque(sino, Entorno(entorno))

        elif tipo == "mientras":
            condicion, cuerpo = datos
            while verdad(self.evaluar(condicion, entorno)):
                self._contar_paso(nodo.linea)
                try:
                    self.bloque(cuerpo, Entorno(entorno))
                except _Romper:
                    break
                except _Continuar:
                    continue

        elif tipo == "para":
            nombre, iterable, cuerpo = datos
            for elemento in self._recorrer(self.evaluar(iterable, entorno)):
                self._contar_paso(nodo.linea)
                ambito = Entorno(entorno)
                ambito.vars[nombre] = elemento
                try:
                    self.bloque(cuerpo, ambito)
                except _Romper:
                    break
                except _Continuar:
                    continue

        elif tipo == "funcion":
            nombre, parametros, cuerpo = datos
            entorno.vars[nombre] = Funcion(nombre, parametros, cuerpo, entorno, self.archivo_actual)

        elif tipo == "devolver":
            valor = None if datos[0] is None else self.evaluar(datos[0], entorno)
            raise _Retorno(valor)

        elif tipo == "romper":
            raise _Romper()

        elif tipo == "continuar":
            raise _Continuar()

        elif tipo == "intentar":
            cuerpo, nombre, manejador = datos
            try:
                self.bloque(cuerpo, Entorno(entorno))
            except ErrorVerba as error:
                ambito = Entorno(entorno)
                ambito.vars[nombre] = error.mensaje
                self.bloque(manejador, ambito)

        elif tipo == "importar":
            ruta = self.evaluar(datos[0], entorno)
            self._importar(ruta, entorno, nodo.linea)

        elif tipo == "lanzar":
            raise ErrorVerba(self.texto(self.evaluar(datos[0], entorno)))

        else:
            raise RuntimeError(f"nodo desconocido: {tipo}")

    def _asignar(self, destino, valor, entorno):
        if destino.tipo == "nombre":
            nombre = destino.datos[0]
            ambito = self._buscar_ambito(nombre, entorno)
            if ambito is None:
                mensaje = self.idioma.mensaje("variable_no_definida", nombre)
                raise ErrorVerba(mensaje, destino.linea)
            ambito.vars[nombre] = valor
            return

        objeto_nodo, indice_nodo = destino.datos
        objeto = self.evaluar(objeto_nodo, entorno)
        indice = self.evaluar(indice_nodo, entorno)
        if isinstance(objeto, list):
            objeto[self._posicion(indice, objeto, destino.linea)] = valor
        elif isinstance(objeto, dict):
            objeto[self._clave(indice, destino.linea)] = valor
        else:
            mensaje = self.idioma.mensaje("no_indexable", self.nombre_tipo(objeto))
            raise ErrorVerba(mensaje, destino.linea)

    def _buscar_ambito(self, nombre, entorno):
        while entorno is not None:
            if nombre in entorno.vars:
                return entorno
            entorno = entorno.padre
        return None

    def _recorrer(self, valor):
        if isinstance(valor, (list, str)):
            return list(valor)
        if isinstance(valor, dict):
            return list(valor.keys())
        raise ErrorVerba(self.idioma.mensaje("no_recorrible", self.nombre_tipo(valor)))

    # --- Evaluación de expresiones -----------------------------------

    def evaluar(self, nodo, entorno):
        tipo, datos, linea = nodo.tipo, nodo.datos, nodo.linea

        # Las operaciones binarias y los nombres son lo más frecuente: se revisan primero.
        if tipo == "binaria":
            op, izquierda, derecha = datos
            return self._operar(op, self.evaluar(izquierda, entorno), self.evaluar(derecha, entorno), linea)

        if tipo == "nombre":
            ambito = self._buscar_ambito(datos[0], entorno)
            if ambito is None:
                mensaje = self.idioma.mensaje("variable_no_definida", datos[0])
                raise ErrorVerba(mensaje, linea)
            return ambito.vars[datos[0]]

        if tipo == "literal":
            return datos[0]

        if tipo == "nombre":
            nombre = datos[0]
            ambito = self._buscar_ambito(nombre, entorno)
            if ambito is None:
                mensaje = self.idioma.mensaje("variable_no_definida", nombre)
                raise ErrorVerba(mensaje, linea)
            return ambito.vars[nombre]

        if tipo == "lista":
            return [self.evaluar(elemento, entorno) for elemento in datos[0]]

        if tipo == "diccionario":
            resultado = {}
            for clave, valor in datos[0]:
                k = self._clave(self.evaluar(clave, entorno), linea)
                resultado[k] = self.evaluar(valor, entorno)
            return resultado

        if tipo == "no":
            return not verdad(self.evaluar(datos[0], entorno))

        if tipo == "logico":
            op, izquierda, derecha = datos
            if op == "y":
                return verdad(self.evaluar(izquierda, entorno)) and verdad(
                    self.evaluar(derecha, entorno)
                )
            return verdad(self.evaluar(izquierda, entorno)) or verdad(
                self.evaluar(derecha, entorno)
            )

        if tipo == "negativo":
            valor = self.evaluar(datos[0], entorno)
            if not es_numero(valor):
                mensaje = self.idioma.mensaje("negacion_invalida", self.nombre_tipo(valor))
                raise ErrorVerba(mensaje, linea)
            return self._verificar_entero(-valor, linea)

        if tipo == "atributo":
            objeto = self.evaluar(datos[0], entorno)
            return self._buscar_metodo(objeto, datos[1], linea)

        if tipo == "llamada":
            funcion_nodo, argumentos_nodos = datos
            f = self.evaluar(funcion_nodo, entorno)
            argumentos = [self.evaluar(a, entorno) for a in argumentos_nodos]
            return self._llamar(f, argumentos, linea)

        if tipo == "indice":
            objeto = self.evaluar(datos[0], entorno)
            indice = self.evaluar(datos[1], entorno)
            if isinstance(objeto, (list, str)):
                return objeto[self._posicion(indice, objeto, linea)]
            if isinstance(objeto, dict):
                clave = self._clave(indice, linea)
                if clave not in objeto:
                    mensaje = self.idioma.mensaje("clave_no_existe", self.texto(clave, citar=True))
                    raise ErrorVerba(mensaje, linea)
                return objeto[clave]
            mensaje = self.idioma.mensaje("no_indexable", self.nombre_tipo(objeto))
            raise ErrorVerba(mensaje, linea)

        raise RuntimeError(f"expresión desconocida: {tipo}")

    def _verificar_entero(self, valor, linea):
        """Los enteros son de 64 bits: un resultado fuera de ese rango es un error."""
        if type(valor) is int and not ENTERO_MIN <= valor <= ENTERO_MAX:
            raise ErrorVerba(self.idioma.mensaje("desbordamiento"), linea)
        return valor

    def _operar(self, op, a, b, linea):
        if op in _OPS_RAPIDAS and es_numero(a) and es_numero(b):
            return self._verificar_entero(_OPS_RAPIDAS[op](a, b), linea)
        if op == "==":
            return _igual(a, b)
        if op == "!=":
            return not _igual(a, b)

        if es_numero(a) and es_numero(b):
            if op == "+":
                return a + b
            if op == "-":
                return a - b
            if op == "*":
                return a * b
            if op in ("/", "%") and b == 0:
                raise ErrorVerba(self.idioma.mensaje("division_cero"), linea)
            if op == "/":
                # Si la división es exacta, el resultado sigue siendo entero.
                if isinstance(a, int) and isinstance(b, int) and a % b == 0:
                    return self._verificar_entero(a // b, linea)
                return a / b
            if op == "%":
                return a % b
            if op in ORDEN:
                return ORDEN[op](a, b)

        elif isinstance(a, str) and isinstance(b, str):
            if op == "+":
                return a + b
            if op in ORDEN:
                return ORDEN[op](a, b)

        elif isinstance(a, list) and isinstance(b, list) and op == "+":
            return a + b

        mensaje = self.idioma.mensaje(
            "operacion_invalida", self.nombre_tipo(a), self.nombre_tipo(b), op
        )
        raise ErrorVerba(mensaje, linea)

    def _llamar(self, f, argumentos, linea):
        if isinstance(f, FuncionIntegrada):
            if f.aridad is not None and len(argumentos) != f.aridad:
                mensaje = self.idioma.mensaje("argumentos", f.aridad, len(argumentos))
                raise ErrorVerba(mensaje, linea)
            return f.fn(self, argumentos)

        if isinstance(f, Funcion):
            if len(argumentos) != len(f.parametros):
                mensaje = self.idioma.mensaje("argumentos", len(f.parametros), len(argumentos))
                raise ErrorVerba(mensaje, linea)
            if self.profundidad >= LIMITE_LLAMADAS:
                raise ErrorVerba(self.idioma.mensaje("demasiadas_llamadas"), linea)
            ambito = Entorno(f.entorno)
            ambito.vars.update(zip(f.parametros, argumentos))
            self.profundidad += 1
            try:
                self.bloque(f.cuerpo, ambito)
            except _Retorno as retorno:
                return retorno.valor
            except ErrorVerba as error:
                if error.archivo is None:
                    error.archivo = f.archivo
                error.pila.append((f.nombre, linea))
                raise
            finally:
                self.profundidad -= 1
            return None

        mensaje = self.idioma.mensaje("no_llamable", self.nombre_tipo(f))
        raise ErrorVerba(mensaje, linea)

    def _importar(self, ruta, entorno, linea):
        ruta = _exigir_texto(self, ruta)
        ubicacion = (self.directorio_actual / ruta).resolve()
        if ubicacion not in self.cargados:
            if ubicacion in self.en_carga:
                raise ErrorVerba(self.idioma.mensaje("importacion_circular", ruta), linea)
            if not ubicacion.is_file():
                raise ErrorVerba(self.idioma.mensaje("archivo_no_encontrado", ruta), linea)
            self.cargados[ubicacion] = self._ejecutar_modulo(ubicacion)
        # Las definiciones del módulo pasan al ámbito donde se importó.
        entorno.vars.update(self.cargados[ubicacion].vars)

    def _ejecutar_modulo(self, ubicacion):
        modulo = Entorno(self.global_)
        anterior = (self.directorio_actual, self.archivo_actual)
        self.en_carga.add(ubicacion)
        self.directorio_actual = ubicacion.parent
        self.archivo_actual = str(ubicacion)
        try:
            codigo = ubicacion.read_text(encoding="utf-8")
            self.bloque(analizar(codigo, self.idioma), modulo)
        except ErrorVerba as error:
            if error.archivo is None:
                error.archivo = str(ubicacion)
            raise
        finally:
            self.directorio_actual, self.archivo_actual = anterior
            self.en_carga.discard(ubicacion)
        return modulo

    def _buscar_metodo(self, objeto, nombre, linea):
        if isinstance(objeto, str):
            tabla = METODOS_TEXTO
        elif isinstance(objeto, list):
            tabla = METODOS_LISTA
        elif isinstance(objeto, dict):
            tabla = METODOS_DICCIONARIO
        else:
            tabla = {}
        canonico = self.idioma.metodo_canonico(nombre)
        if canonico not in tabla:
            mensaje = self.idioma.mensaje("no_tiene_metodo", self.nombre_tipo(objeto), nombre)
            raise ErrorVerba(mensaje, linea)
        fn, aridad = tabla[canonico]
        return FuncionIntegrada(nombre, lambda interp, args: fn(interp, objeto, args), aridad)

    def _posicion(self, indice, secuencia, linea):
        if isinstance(indice, bool) or not isinstance(indice, int):
            raise ErrorVerba(self.idioma.mensaje("indice_invalido"), linea)
        if not 0 <= indice < len(secuencia):
            raise ErrorVerba(self.idioma.mensaje("indice_fuera", indice), linea)
        return indice

    def _clave(self, valor, linea):
        if isinstance(valor, bool) or not isinstance(valor, (str, int, float)):
            raise ErrorVerba(self.idioma.mensaje("clave_invalida"), linea)
        return valor

    # --- Presentación ------------------------------------------------

    def nombre_tipo(self, valor):
        if valor is None:
            clave = "NADA"
        elif isinstance(valor, bool):
            clave = "LOGICO"
        elif es_numero(valor):
            clave = "NUMERO"
        elif isinstance(valor, str):
            clave = "TEXTO"
        elif isinstance(valor, list):
            clave = "LISTA"
        elif isinstance(valor, dict):
            clave = "DICCIONARIO"
        else:
            clave = "FUNCION"
        return self.idioma.tipos[clave]

    def texto(self, valor, citar=False):
        """Representación de un valor para mostrarlo al usuario."""
        palabras = self.idioma.palabras
        if valor is None:
            return palabras["NADA"]
        if valor is True:
            return palabras["VERDADERO"]
        if valor is False:
            return palabras["FALSO"]
        if isinstance(valor, str):
            return f'"{valor}"' if citar else valor
        if isinstance(valor, list):
            return "[" + ", ".join(self.texto(x, citar=True) for x in valor) + "]"
        if isinstance(valor, dict):
            pares = (f"{self.texto(k, citar=True)}: {self.texto(v, citar=True)}" for k, v in valor.items())
            return "{" + ", ".join(pares) + "}"
        if isinstance(valor, (Funcion, FuncionIntegrada)):
            return f"<{self.idioma.tipos['FUNCION']} {valor.nombre}>"
        if isinstance(valor, float) and valor.is_integer():
            # 2.0 se muestra como 2, igual que en el compilador de JavaScript.
            return str(int(valor))
        return str(valor)


# --- Funciones integradas --------------------------------------------

def _mostrar(interp, args):
    interp.salida(" ".join(interp.texto(a) for a in args))
    return None


def _longitud(interp, args):
    valor = args[0]
    if isinstance(valor, (str, list, dict)):
        return len(valor)
    raise ErrorVerba(interp.idioma.mensaje("sin_longitud", interp.nombre_tipo(valor)))


def _tipo(interp, args):
    return interp.nombre_tipo(args[0])


def _agregar(interp, args):
    lista, valor = args
    if not isinstance(lista, list):
        mensaje = interp.idioma.mensaje(
            "tipo_invalido", interp.idioma.tipos["LISTA"], interp.nombre_tipo(lista)
        )
        raise ErrorVerba(mensaje)
    lista.append(valor)
    return None


def _rango(interp, args):
    if len(args) not in (1, 2):
        raise ErrorVerba(interp.idioma.mensaje("argumentos", "1 o 2", len(args)))
    for valor in args:
        if isinstance(valor, bool) or not isinstance(valor, int):
            mensaje = interp.idioma.mensaje(
                "tipo_invalido", interp.idioma.tipos["NUMERO"], interp.nombre_tipo(valor)
            )
            raise ErrorVerba(mensaje)
    inicio, fin = (0, args[0]) if len(args) == 1 else args
    if fin - inicio > LIMITE_ELEMENTOS:
        raise ErrorVerba(interp.idioma.mensaje("demasiado_grande", LIMITE_ELEMENTOS))
    return list(range(inicio, fin))


def _texto(interp, args):
    return interp.texto(args[0])


def _entrada(interp, args):
    if len(args) > 1:
        raise ErrorVerba(interp.idioma.mensaje("argumentos", "0 o 1", len(args)))
    indicacion = ""
    if args:
        if not isinstance(args[0], str):
            mensaje = interp.idioma.mensaje(
                "tipo_invalido", interp.idioma.tipos["TEXTO"], interp.nombre_tipo(args[0])
            )
            raise ErrorVerba(mensaje)
        indicacion = args[0]
    try:
        return interp.entrada(indicacion)
    except EOFError:
        # Sin más datos, devuelve nada para que el programa pueda detectar el final.
        return None


def _numero(interp, args):
    valor = args[0]
    if es_numero(valor):
        return valor
    if not isinstance(valor, str):
        mensaje = interp.idioma.mensaje(
            "tipo_invalido", interp.idioma.tipos["TEXTO"], interp.nombre_tipo(valor)
        )
        raise ErrorVerba(mensaje)
    limpio = valor.strip()
    if not _PATRON_NUMERO.fullmatch(limpio):
        raise ErrorVerba(interp.idioma.mensaje("texto_no_numero", valor))
    normalizado = limpio.replace(",", ".")
    if "." in normalizado:
        return float(normalizado)
    entero = int(normalizado)
    if not ENTERO_MIN <= entero <= ENTERO_MAX:
        raise ErrorVerba(interp.idioma.mensaje("entero_fuera_de_rango", limpio))
    return entero


# --- Métodos de texto, listas y diccionarios ------------------------

def _exigir_texto(interp, valor):
    if not isinstance(valor, str):
        mensaje = interp.idioma.mensaje(
            "tipo_invalido", interp.idioma.tipos["TEXTO"], interp.nombre_tipo(valor)
        )
        raise ErrorVerba(mensaje)
    return valor


def _t_mayusculas(interp, s, args):
    return s.upper()


def _t_minusculas(interp, s, args):
    return s.lower()


def _t_recortar(interp, s, args):
    return s.strip()


def _t_dividir(interp, s, args):
    separador = _exigir_texto(interp, args[0])
    if separador == "":
        raise ErrorVerba(interp.idioma.mensaje("separador_vacio"))
    return s.split(separador)


def _t_reemplazar(interp, s, args):
    antiguo = _exigir_texto(interp, args[0])
    nuevo = _exigir_texto(interp, args[1])
    return s.replace(antiguo, nuevo)


def _t_empieza_con(interp, s, args):
    return s.startswith(_exigir_texto(interp, args[0]))


def _t_termina_con(interp, s, args):
    return s.endswith(_exigir_texto(interp, args[0]))


def _t_contiene(interp, s, args):
    return _exigir_texto(interp, args[0]) in s


def _l_agregar(interp, lista, args):
    lista.append(args[0])
    return None


def _l_unir(interp, lista, args):
    separador = _exigir_texto(interp, args[0])
    return separador.join(interp.texto(x) for x in lista)


def _l_ordenar(interp, lista, args):
    solo_numeros = all(es_numero(x) for x in lista)
    solo_textos = all(isinstance(x, str) for x in lista)
    if not (solo_numeros or solo_textos):
        raise ErrorVerba(interp.idioma.mensaje("orden_invalido"))
    lista.sort()
    return None


def _l_invertir(interp, lista, args):
    lista.reverse()
    return None


def _l_quitar(interp, lista, args):
    valor = args[0]
    for i, actual in enumerate(lista):
        if _igual(actual, valor):
            del lista[i]
            return None
    mensaje = interp.idioma.mensaje("valor_no_encontrado", interp.texto(valor, citar=True))
    raise ErrorVerba(mensaje)


def _l_contiene(interp, lista, args):
    return any(_igual(x, args[0]) for x in lista)


def _l_copiar(interp, lista, args):
    return list(lista)


def _d_claves(interp, dic, args):
    return list(dic.keys())


def _d_valores(interp, dic, args):
    return list(dic.values())


def _d_contiene(interp, dic, args):
    return interp._clave(args[0], None) in dic


def _d_quitar(interp, dic, args):
    clave = interp._clave(args[0], None)
    if clave not in dic:
        mensaje = interp.idioma.mensaje("clave_no_existe", interp.texto(clave, citar=True))
        raise ErrorVerba(mensaje)
    del dic[clave]
    return None


def _d_copiar(interp, dic, args):
    return dict(dic)


# Nombre interno del método -> (función, cantidad de argumentos)
METODOS_TEXTO = {
    "MAYUSCULAS": (_t_mayusculas, 0),
    "MINUSCULAS": (_t_minusculas, 0),
    "RECORTAR": (_t_recortar, 0),
    "DIVIDIR": (_t_dividir, 1),
    "REEMPLAZAR": (_t_reemplazar, 2),
    "EMPIEZA_CON": (_t_empieza_con, 1),
    "TERMINA_CON": (_t_termina_con, 1),
    "CONTIENE": (_t_contiene, 1),
}
METODOS_LISTA = {
    "AGREGAR": (_l_agregar, 1),
    "UNIR": (_l_unir, 1),
    "ORDENAR": (_l_ordenar, 0),
    "INVERTIR": (_l_invertir, 0),
    "QUITAR": (_l_quitar, 1),
    "CONTIENE": (_l_contiene, 1),
    "COPIAR": (_l_copiar, 0),
}
METODOS_DICCIONARIO = {
    "CLAVES": (_d_claves, 0),
    "VALORES": (_d_valores, 0),
    "CONTIENE": (_d_contiene, 1),
    "QUITAR": (_d_quitar, 1),
    "COPIAR": (_d_copiar, 0),
}


# Clave interna -> (función, cantidad de argumentos o None si es variable)
_INTEGRADAS = {
    "MOSTRAR": (_mostrar, None),
    "LONGITUD": (_longitud, 1),
    "TIPO": (_tipo, 1),
    "AGREGAR": (_agregar, 2),
    "RANGO": (_rango, None),
    "ENTRADA": (_entrada, None),
    "NUMERO": (_numero, 1),
    "TEXTO": (_texto, 1),
}
