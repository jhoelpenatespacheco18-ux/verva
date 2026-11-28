"""Compilador de Verba a JavaScript.

Traduce el árbol de sintaxis a JavaScript. Node.js ejecuta ese código con el
motor V8, que lo compila a código máquina mientras corre. El resultado coincide
con el del intérprete; las diferencias conocidas están en la guía. Lo que aún
no se traduce lanza NoSoportado y el programa pasa al intérprete.

Ámbitos: cada variable de Verba es una variable de JavaScript. Como casi todos
los nombres se pueden resolver al compilar, V8 las trata como registros. Solo
se comprueba en tiempo de ejecución (valor !== undefined) cuando el nombre viene
de una función que se llama después de que el ámbito haya cambiado.
"""
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .errores import ErrorVerba
from .interprete import _INTEGRADAS, LIMITE_ELEMENTOS, LIMITE_LLAMADAS
from .parser import analizar

RUNTIME = Path(__file__).parent / "js" / "runtime.js"

BINARIAS = {
    "+": "suma",
    "-": "resta",
    "*": "mul",
    "/": "div",
    "%": "mod",
    "<": "menor",
    "<=": "menorIgual",
    ">": "mayor",
    ">=": "mayorIgual",
}


class NoSoportado(Exception):
    """El programa usa una construcción que el compilador todavía no traduce."""


class NodeNoDisponible(Exception):
    """No se encontró Node.js, que hace falta para ejecutar el código compilado."""


def _js(valor):
    return json.dumps(valor, ensure_ascii=False)


def _valor(valor):
    """Código JavaScript de un literal de Verba."""
    if valor is None:
        return "null"
    if valor is True:
        return "true"
    if valor is False:
        return "false"
    if isinstance(valor, str):
        return _js(valor)
    if isinstance(valor, int):
        return f"{valor}n"  # los enteros son BigInt en JavaScript
    if isinstance(valor, float) and math.isinf(valor):
        return "Infinity"  # un decimal literal demasiado grande: repr daría 'inf', que no es JS
    return repr(valor)  # float -> "2.5"


def _numero(valor):
    return "null" if valor is None else str(valor)


class _Ambito:
    def __init__(self, padre, raiz=False):
        self.padre = padre
        self.raiz = raiz            # primer ámbito de una función, módulo o programa
        self.ids = {}              # nombre -> identificador de JavaScript
        self.declarados = set()    # nombres ya declarados en el punto que se compila


class _Modulo:
    def __init__(self, ruta, numero):
        self.ruta = ruta
        self.ambito = None
        self.error = None          # ErrorVerba si el archivo no se puede analizar
        self.init = f"modInit{numero}"
        self.cargar = f"modCargar{numero}"
        self.estado = f"modEstado{numero}"


class _Compilador:
    def __init__(self, idioma, principal):
        self.idioma = idioma
        self.principal = principal      # ruta absoluta del archivo principal
        self.contador = 0
        self.declaraciones = []         # identificadores de los ámbitos de nivel superior
        self.definiciones = []          # código de los módulos
        self.modulos = {}
        self.analizados = {}
        self.g = None                   # ámbito del programa principal
        self.archivo = None             # nombre del archivo, como lo muestra el intérprete
        self.directorio = principal.parent
        self.pila = [principal]         # archivos que se están analizando

    def nuevo(self, prefijo="v"):
        self.contador += 1
        return f"{prefijo}{self.contador}"

    def _ids(self, ambito, nombres):
        for nombre in nombres:
            if nombre not in ambito.ids:
                ambito.ids[nombre] = self.nuevo()

    def _declarar(self, ambito):
        return f"let {', '.join(ambito.ids.values())}; " if ambito.ids else ""

    # --- Análisis previo: qué nombres declara cada bloque ------------------

    def _analizado(self, ruta):
        if ruta not in self.analizados:
            try:
                codigo = ruta.read_text(encoding="utf-8")
            except OSError as error:
                raise NoSoportado(f"leer el archivo {ruta.name}") from error
            try:
                self.analizados[ruta] = analizar(codigo, self.idioma)
            except ErrorVerba as error:
                self.analizados[ruta] = error
        return self.analizados[ruta]

    def _ubicacion(self, nodo, directorio):
        if nodo.tipo == "literal" and isinstance(nodo.datos[0], str):
            return (directorio / nodo.datos[0]).resolve()
        raise NoSoportado("importar con una ruta que no está escrita directamente")

    def _nombres(self, sentencias, pila, directorio):
        """Nombres que declaran directamente estas sentencias, incluidas las importaciones."""
        nombres = []
        for sentencia in sentencias:
            if sentencia.tipo in ("declarar", "funcion"):
                candidatos = [sentencia.datos[0]]
            elif sentencia.tipo == "importar":
                ubicacion = self._ubicacion(sentencia.datos[0], directorio)
                candidatos = self._exportes(ubicacion, pila)
            else:
                continue
            for nombre in candidatos:
                if nombre not in nombres:
                    nombres.append(nombre)
        return nombres

    def _exportes(self, ubicacion, pila):
        if ubicacion == self.principal or not ubicacion.is_file():
            return []
        if ubicacion in pila:
            raise NoSoportado("importaciones circulares")
        analizado = self._analizado(ubicacion)
        if isinstance(analizado, ErrorVerba):
            return []
        return self._nombres(analizado, pila + [ubicacion], ubicacion.parent)

    # --- Módulos -------------------------------------------------------------

    def _modulo(self, ubicacion):
        if ubicacion in self.modulos:
            return self.modulos[ubicacion]
        modulo = _Modulo(ubicacion, len(self.modulos) + 1)
        self.modulos[ubicacion] = modulo
        modulo.ambito = _Ambito(self.g, raiz=True)
        analizado = self._analizado(ubicacion)
        if isinstance(analizado, ErrorVerba):
            modulo.error = analizado
            sentencias = []
        else:
            sentencias = analizado
            self._ids(modulo.ambito, self._nombres(sentencias, [ubicacion], ubicacion.parent))
        self.declaraciones.extend(modulo.ambito.ids.values())
        guardado = (self.archivo, self.directorio, self.pila)
        self.archivo, self.directorio, self.pila = str(ubicacion), ubicacion.parent, [ubicacion]
        try:
            cuerpo = self._sentencias(sentencias, modulo.ambito)
        finally:
            self.archivo, self.directorio, self.pila = guardado
        self.definiciones.append(self._codigo_modulo(modulo, cuerpo))
        return modulo

    def _codigo_modulo(self, modulo, cuerpo):
        if modulo.error is not None:
            cuerpo = (
                f"throw new VerbaError({_js(modulo.error.mensaje)}, {_numero(modulo.error.linea)});"
            )
        archivo = _js(str(modulo.ruta))
        init = (
            f"const {modulo.init} = function () {{ let ln = 1; try {{ {cuerpo} }} catch (e) {{"
            f" if (e instanceof VerbaError) {{ if (e.linea === null) e.linea = ln;"
            f" if (e.archivo === null) e.archivo = {archivo}; }} throw e; }} }};"
        )
        cargar = (
            f"let {modulo.estado} = 0; const {modulo.cargar} = function (ruta, linea) {{"
            f" if ({modulo.estado} === 2) return;"
            f" if ({modulo.estado} === 1) throw fallo(\"importacion_circular\", linea, ruta);"
            f" {modulo.estado} = 1;"
            f" try {{ {modulo.init}(); }} catch (e) {{ {modulo.estado} = 0; throw e; }}"
            f" {modulo.estado} = 2; }};"
        )
        return init + " " + cargar

    def _importar(self, nodo, ambito, linea):
        ruta = nodo.datos[0]
        ubicacion = self._ubicacion(nodo, self.directorio)
        if ubicacion == self.principal:
            return f"throw fallo(\"importacion_circular\", {linea}, {_js(ruta)});"
        if not ubicacion.is_file():
            return f"throw fallo(\"archivo_no_encontrado\", {linea}, {_js(ruta)});"
        modulo = self._modulo(ubicacion)
        copias = []
        for nombre, identificador in modulo.ambito.ids.items():
            copias.append(f"{ambito.ids[nombre]} = {identificador};")
            ambito.declarados.add(nombre)
        return f"{modulo.cargar}({_js(ruta)}, {linea}); " + " ".join(copias)

    # --- Resolución de nombres -------------------------------------------------

    def _resolver(self, nombre, ambito):
        """Devuelve ('directo', id) si el nombre ya existe en este punto, o
        ('cadena', ids) con los ámbitos externos que hay que comprobar en tiempo de ejecución."""
        cruces = []
        mismo = True
        actual = ambito
        while actual is not None:
            if nombre in actual.ids:
                if mismo:
                    if nombre in actual.declarados:
                        return "directo", actual.ids[nombre]
                else:
                    cruces.append(actual.ids[nombre])
            if actual.raiz:
                mismo = False
            actual = actual.padre
        return "cadena", cruces

    def _leer(self, nombre, linea, ambito):
        tipo, datos = self._resolver(nombre, ambito)
        if tipo == "directo":
            return datos
        expresion = f"noDef({_js(nombre)}, {linea})"
        for candidato in reversed(datos):
            expresion = f"({candidato} !== undefined ? {candidato} : {expresion})"
        return expresion

    def _escribir(self, nombre, valor, ambito, linea):
        tipo, datos = self._resolver(nombre, ambito)
        if tipo == "directo":
            return f"{datos} = {valor};"
        codigo = f"noDef({_js(nombre)}, {linea});"
        for candidato in reversed(datos):
            codigo = f"if ({candidato} !== undefined) {candidato} = {valor}; else {codigo}"
        return codigo

    # --- Sentencias ----------------------------------------------------------

    def _sentencias(self, sentencias, ambito):
        return " ".join(self._sentencia(s, ambito) for s in sentencias)

    def _bloque(self, sentencias, padre, iniciales=(), antes=None):
        ambito = _Ambito(padre)
        self._ids(ambito, list(iniciales) + self._nombres(sentencias, self.pila, self.directorio))
        ambito.declarados.update(iniciales)
        inicio = antes(ambito) if antes else ""
        cuerpo = self._sentencias(sentencias, ambito)
        return "{ " + self._declarar(ambito) + inicio + " " + cuerpo + " }"

    def _sentencia(self, sentencia, ambito):
        tipo, datos, linea = sentencia.tipo, sentencia.datos, sentencia.linea
        if tipo == "declarar":
            nombre, expresion = datos
            codigo = f"{ambito.ids[nombre]} = {self._expr(expresion, ambito)};"
            ambito.declarados.add(nombre)
        elif tipo == "asignar":
            codigo = self._asignar(datos[0], datos[1], ambito)
        elif tipo == "expresion":
            codigo = self._expr(datos[0], ambito) + ";"
        elif tipo == "si":
            condicion, cuerpo, sino = datos
            codigo = f"if (verdad({self._expr(condicion, ambito)})) {self._bloque(cuerpo, ambito)}"
            if sino is not None:
                codigo += f" else {self._bloque(sino, ambito)}"
        elif tipo == "mientras":
            condicion, cuerpo = datos
            condicion_js = self._expr(condicion, ambito)
            # Se vuelve a fijar la línea: la condición se evalúa de nuevo en cada vuelta.
            codigo = f"while ((ln = {linea}, verdad({condicion_js}))) {self._bloque(cuerpo, ambito)}"
        elif tipo == "para":
            codigo = self._para(datos, ambito)
        elif tipo == "funcion":
            nombre, parametros, cuerpo = datos
            funcion = self._funcion(nombre, parametros, cuerpo, ambito, linea)
            codigo = f"{ambito.ids[nombre]} = {funcion};"
            ambito.declarados.add(nombre)
        elif tipo == "devolver":
            valor = datos[0]
            codigo = "return " + ("null" if valor is None else self._expr(valor, ambito)) + ";"
        elif tipo == "romper":
            codigo = "break;"
        elif tipo == "continuar":
            codigo = "continue;"
        elif tipo == "intentar":
            codigo = self._intentar(datos, ambito)
        elif tipo == "lanzar":
            codigo = f"throw lanzar({self._expr(datos[0], ambito)});"
        elif tipo == "importar":
            codigo = self._importar(datos[0], ambito, linea)
        else:
            raise NoSoportado(f"la sentencia '{tipo}'")
        return f"ln = {linea}; {codigo}"

    def _asignar(self, destino, expresion, ambito):
        # Igual que el intérprete: primero se calcula el valor y después el destino.
        valor = self._expr(expresion, ambito)
        if destino.tipo == "nombre":
            escritura = self._escribir(destino.datos[0], "_t", ambito, destino.linea)
            return f"{{ const _t = {valor}; {escritura} }}"
        objeto, indice = destino.datos
        objeto_js = self._expr(objeto, ambito)
        indice_js = self._expr(indice, ambito)
        return (
            f"{{ const _t = {valor}; const _o = {objeto_js}; const _i = {indice_js};"
            f" asignarIndice(_o, _i, _t, {destino.linea}); }}"
        )

    def _para(self, datos, ambito):
        nombre, iterable, cuerpo = datos
        coleccion = self._expr(iterable, ambito)
        elemento = self.nuevo("it")
        bloque = self._bloque(
            cuerpo,
            ambito,
            iniciales=(nombre,),
            antes=lambda amb: f"{amb.ids[nombre]} = {elemento};",
        )
        return f"for (const {elemento} of recorrer({coleccion})) {bloque}"

    def _intentar(self, datos, ambito):
        cuerpo, nombre, manejador = datos
        error = self.nuevo("ex")
        bloque_cuerpo = self._bloque(cuerpo, ambito)
        bloque_manejador = self._bloque(
            manejador,
            ambito,
            iniciales=(nombre,),
            antes=lambda amb: f"{amb.ids[nombre]} = {error}.mensaje;",
        )
        return (
            f"try {bloque_cuerpo} catch ({error}) {{"
            f" if (!({error} instanceof VerbaError)) throw {error}; {bloque_manejador} }}"
        )

    def _funcion(self, nombre, parametros, cuerpo, padre, linea):
        ambito = _Ambito(padre, raiz=True)
        self._ids(ambito, list(parametros) + self._nombres(cuerpo, self.pila, self.directorio))
        ambito.declarados.update(parametros)
        argumentos = [self.nuevo("p") for _ in parametros]
        asignaciones = " ".join(f"{ambito.ids[p]} = {a};" for p, a in zip(parametros, argumentos))
        codigo = self._sentencias(cuerpo, ambito)
        return (
            f"new VbFn({_js(nombre)}, {len(parametros)}, function ({', '.join(argumentos)}) {{"
            f" let ln = {linea}; {self._declarar(ambito)}{asignaciones}"
            f" try {{ {codigo} }} catch (e) {{ if (e instanceof VerbaError && e.linea === null) e.linea = ln; throw e; }}"
            f" return null; }}, {_js(self.archivo)}, true)"
        )

    # --- Expresiones ---------------------------------------------------------

    def _metodo(self, objeto, nombre, linea, ambito):
        canonico = self.idioma.metodo_canonico(nombre)
        return f"metodo({self._expr(objeto, ambito)}, {_js(canonico)}, {_js(nombre)}, {linea})"

    def _expr(self, nodo, ambito):
        tipo, datos, linea = nodo.tipo, nodo.datos, nodo.linea
        if tipo == "literal":
            return _valor(datos[0])
        if tipo == "nombre":
            return self._leer(datos[0], linea, ambito)
        if tipo == "binaria":
            op, izquierda, derecha = datos
            a = self._expr(izquierda, ambito)
            b = self._expr(derecha, ambito)
            if op == "==":
                return f"igual({a}, {b})"
            if op == "!=":
                return f"noIgual({a}, {b})"
            return f"{BINARIAS[op]}({a}, {b}, {linea})"
        if tipo == "logico":
            op, izquierda, derecha = datos
            conector = "&&" if op == "y" else "||"
            a = self._expr(izquierda, ambito)
            b = self._expr(derecha, ambito)
            return f"(verdad({a}) {conector} verdad({b}))"
        if tipo == "no":
            return f"(!verdad({self._expr(datos[0], ambito)}))"
        if tipo == "negativo":
            return f"neg({self._expr(datos[0], ambito)}, {linea})"
        if tipo == "llamada":
            funcion, argumentos = datos
            if funcion.tipo == "atributo" and funcion.datos[0].tipo == "nombre" and len(argumentos) <= 2:
                # Receptor con nombre: leerlo dos veces no tiene efectos, y así el método se
                # busca antes de evaluar los argumentos, como en el intérprete.
                objeto, nombre = funcion.datos
                receptor = self._expr(objeto, ambito)
                canonico = self.idioma.metodo_canonico(nombre)
                entrada = f"metodoOk({receptor}, {_js(canonico)}, {_js(nombre)}, {funcion.linea})"
                args = [self._expr(a, ambito) for a in argumentos]
                return f"llamarM{len(args)}({', '.join([entrada, receptor, str(linea)] + args)})"
            if funcion.tipo == "atributo":
                llamable = self._metodo(funcion.datos[0], funcion.datos[1], funcion.linea, ambito)
            else:
                llamable = self._expr(funcion, ambito)
            args = [self._expr(a, ambito) for a in argumentos]
            if len(args) <= 3:
                return f"llamar{len(args)}({', '.join([llamable, str(linea)] + args)})"
            return f"llamarN({llamable}, {linea}, [{', '.join(args)}])"
        if tipo == "atributo":
            return self._metodo(datos[0], datos[1], linea, ambito)
        if tipo == "indice":
            objeto = self._expr(datos[0], ambito)
            indice = self._expr(datos[1], ambito)
            return f"indice({objeto}, {indice}, {linea})"
        if tipo == "lista":
            return "[" + ", ".join(self._expr(e, ambito) for e in datos[0]) + "]"
        if tipo == "diccionario":
            resultado = "dicNuevo()"
            for clave, valor in datos[0]:
                clave_js = self._expr(clave, ambito)
                valor_js = self._expr(valor, ambito)
                resultado = f"dicSet({resultado}, clave({clave_js}, {linea}), {valor_js})"
            return resultado
        raise NoSoportado(f"la expresión '{tipo}'")

    # --- Programa principal -------------------------------------------------------

    def programa(self, sentencias, ruta):
        self.archivo = ruta
        g = _Ambito(None, raiz=True)
        self.g = g
        builtins = [(clave, self.idioma.funciones[clave]) for clave in _INTEGRADAS]
        self._ids(g, [nombre for _, nombre in builtins])
        g.declarados.update(nombre for _, nombre in builtins)
        self._ids(g, self._nombres(sentencias, self.pila, self.directorio))
        self.declaraciones.extend(g.ids.values())
        iniciales = " ".join(
            f"{g.ids[nombre]} = integrada({_js(clave)}, {_js(nombre)});" for clave, nombre in builtins
        )
        cuerpo = self._sentencias(sentencias, g)

        partes = ["function __main() {", "let ln = 1;"]
        if self.declaraciones:
            partes.append(f"let {', '.join(self.declaraciones)};")
        partes.extend(self.definiciones)
        partes.append("try {")
        partes.append(iniciales)
        partes.append(cuerpo)
        partes.append("} catch (e) {")
        partes.append(
            f"if (e instanceof VerbaError) {{ if (e.linea === null) e.linea = ln;"
            f" if (e.archivo === null) e.archivo = {_js(ruta)}; }}"
        )
        partes.append("throw e; }")
        partes.append("}")

        configuracion = {
            "palabras": {k: self.idioma.palabras[k] for k in ("VERDADERO", "FALSO", "NADA")},
            "tipos": self.idioma.tipos,
            "mensajes": self.idioma.mensajes,
            "limites": {"llamadas": LIMITE_LLAMADAS, "elementos": LIMITE_ELEMENTOS},
        }
        return (
            f"configurar({_js(configuracion)});\n"
            + "\n".join(partes)
            + "\nejecutarPrincipal(__main);\n"
        )


def compilar_programa(codigo, ruta, idioma):
    """Devuelve el código JavaScript del programa.

    Lanza ErrorVerba si el programa principal tiene errores de sintaxis, y
    NoSoportado si usa algo que todavía no se traduce.
    """
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 10000))
    principal = Path(ruta).resolve()
    sentencias = analizar(codigo, idioma)
    return _Compilador(idioma, principal).programa(sentencias, ruta)


def ejecutar_js(codigo_js):
    """Ejecuta el código compilado con Node.js. Devuelve (código de salida, error o None)."""
    node = shutil.which("node")
    if node is None:
        raise NodeNoDisponible()
    fuente = RUNTIME.read_text(encoding="utf-8") + "\n" + codigo_js
    with tempfile.TemporaryDirectory(prefix="verba-") as carpeta:
        archivo = Path(carpeta) / "programa.js"
        archivo.write_text(fuente, encoding="utf-8")
        proceso = subprocess.run([node, str(archivo)], stderr=subprocess.PIPE)
    if proceso.returncode == 0:
        return 0, None

    salida_error = proceso.stderr.decode("utf-8", errors="replace").strip()
    ultima = salida_error.splitlines()[-1] if salida_error else ""
    if ultima.startswith("{"):
        datos = json.loads(ultima)
        error = ErrorVerba(datos["mensaje"], datos["linea"])
        error.archivo = datos["archivo"]
        error.pila = [(nombre, linea) for nombre, linea in datos["pila"]]
        return 1, error
    raise RuntimeError("error interno del compilador:\n" + salida_error)
