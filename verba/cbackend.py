"""Compila un subconjunto de Verba a C y lo ejecuta con gcc o clang y Boehm GC (libgc).

Lo que no está en el subconjunto (textos, diccionarios, intentar, importar, métodos
distintos de agregar, funciones integradas usadas como valor, funciones dentro de bloques
o de otras funciones...) lanza NoSoportado y el programa pasa a JS.
"""
import hashlib
import json
import math
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .compilador import NoSoportado
from .errores import ErrorVerba
from .interprete import LIMITE_ELEMENTOS, LIMITE_LLAMADAS
from .parser import analizar

RUNTIME = Path(__file__).parent / "c" / "runtime.c"

# Mensajes que usa el runtime. El orden define las constantes M_<clave>.
CLAVES_MENSAJE = [
    "division_cero", "operacion_invalida", "negacion_invalida", "desbordamiento",
    "indice_invalido", "indice_fuera", "no_indexable", "no_llamable", "argumentos",
    "demasiadas_llamadas", "variable_no_definida", "tipo_invalido", "demasiado_grande",
    "sin_longitud", "no_tiene_metodo", "no_recorrible",
]

# Funciones integradas que sí están en el subconjunto (clave interna -> función C).
INTEGRADAS_SOPORTADAS = ("MOSTRAR", "LONGITUD", "AGREGAR", "RANGO")
INTEGRADAS_TODAS = ("MOSTRAR", "LONGITUD", "AGREGAR", "RANGO", "TIPO", "ENTRADA", "NUMERO", "TEXTO")

OPERADORES_C = {
    "+": "op_suma", "-": "op_resta", "*": "op_mul", "/": "op_div", "%": "op_mod",
    "<": "op_menor", "<=": "op_menor_igual", ">": "op_mayor", ">=": "op_mayor_igual",
}


class CompiladorNoDisponible(Exception):
    """No hay gcc ni clang, o no se pudo compilar con libgc."""


def _cstr(texto):
    return json.dumps(texto, ensure_ascii=False)


class _Ambito:
    """Bloque de Verba: los nombres declarados hasta este punto del programa."""

    def __init__(self, padre=None, funcion=False):
        self.padre = padre
        self.funcion = funcion
        self.locales = {}  # nombre de Verba -> nombre de la variable en C


def _nombres_declarados(sentencias, acum=None):
    """Todos los nombres que el programa declara en algún sitio (para detectar sombreados)."""
    acum = set() if acum is None else acum
    for nodo in sentencias:
        tipo, datos = nodo.tipo, nodo.datos
        if tipo == "declarar":
            acum.add(datos[0])
        elif tipo == "para":
            acum.add(datos[0])
            _nombres_declarados(datos[2], acum)
        elif tipo == "funcion":
            acum.add(datos[0])
            acum.update(datos[1])
            _nombres_declarados(datos[2], acum)
        elif tipo == "si":
            _nombres_declarados(datos[1], acum)
            if datos[2] is not None:
                _nombres_declarados(datos[2], acum)
        elif tipo == "mientras":
            _nombres_declarados(datos[1], acum)
    return acum


class _Generador:
    def __init__(self, idioma, ruta, declarados):
        self.idioma = idioma
        self.ruta = ruta
        self.declarados = declarados
        self.globales = {}          # nombre -> nombre C de la variable global
        self.declaradas_main = set()  # globales ya declaradas en el código principal
        self.contador = 0
        self.en_funcion = False
        self.linea_sentencia = 1
        self.prototipos = []
        self.funciones = []
        self.descriptores = []

    # --- Nombres ---------------------------------------------------------

    def nuevo(self, prefijo):
        self.contador += 1
        return f"{prefijo}{self.contador}"

    def global_c(self, nombre):
        if nombre not in self.globales:
            self.globales[nombre] = f"G_{len(self.globales)}"
        return self.globales[nombre]

    def resolver(self, nombre, ambito):
        """('local', nombre_C) si el nombre está declarado en un bloque; si no, la global."""
        a = ambito
        while a is not None:
            if nombre in a.locales:
                return "local", a.locales[nombre]
            a = a.padre
        return "global", self.global_c(nombre)

    def _integrada(self, nombre, ambito):
        """Clave interna de la función integrada que se llama con este nombre, o None."""
        for clave in INTEGRADAS_TODAS:
            if self.idioma.funciones.get(clave) == nombre:
                break
        else:
            return None
        if self.resolver(nombre, ambito)[0] == "local":
            return None
        if nombre in self.declarados:
            raise NoSoportado(f"el nombre '{nombre}' de una función integrada también se declara")
        if clave not in INTEGRADAS_SOPORTADAS:
            raise NoSoportado(f"la función integrada {nombre}")
        return clave

    def _lectura_global(self, nombre, linea, c):
        # En el código principal, una global ya declarada siempre tiene valor.
        if not self.en_funcion and nombre in self.declaradas_main:
            return c
        return f"leer_global({c}, {_cstr(nombre)}, {linea})"

    # --- Expresiones ------------------------------------------------------

    def _literal(self, valor):
        if valor is None:
            return "nada()"
        if valor is True:
            return "boolv(1)"
        if valor is False:
            return "boolv(0)"
        if isinstance(valor, int):
            return f"entv({valor}LL)"
        if isinstance(valor, float):
            return f"decv({'INFINITY' if math.isinf(valor) else repr(valor)})"
        raise NoSoportado("textos")

    def expr(self, nodo, ambito):
        tipo, datos, linea = nodo.tipo, nodo.datos, nodo.linea

        if tipo == "literal":
            return self._literal(datos[0])

        if tipo == "nombre":
            nombre = datos[0]
            if self._integrada(nombre, ambito) is not None:
                raise NoSoportado("funciones integradas usadas como valor")
            modo, c = self.resolver(nombre, ambito)
            if modo == "local":
                return c
            return self._lectura_global(nombre, linea, c)

        if tipo == "binaria":
            op, izquierda, derecha = datos
            a, b = self.nuevo("t"), self.nuevo("t")
            ea = self.expr(izquierda, ambito)
            eb = self.expr(derecha, ambito)
            if op == "==":
                operacion = f"boolv(igual({a}, {b}))"
            elif op == "!=":
                operacion = f"boolv(!igual({a}, {b}))"
            else:
                operacion = f"{OPERADORES_C[op]}({a}, {b}, {linea})"
            return f"({{ Val {a} = {ea}; Val {b} = {eb}; {operacion}; }})"

        if tipo == "logico":
            op, izquierda, derecha = datos
            a, b = self.nuevo("t"), self.nuevo("t")
            ea = self.expr(izquierda, ambito)
            eb = self.expr(derecha, ambito)
            segunda = f"({{ Val {b} = {eb}; boolv(verdad({b})); }})"
            if op == "y":
                cuerpo = f"verdad({a}) ? {segunda} : boolv(0)"
            else:
                cuerpo = f"verdad({a}) ? boolv(1) : {segunda}"
            return f"({{ Val {a} = {ea}; {cuerpo}; }})"

        if tipo == "no":
            return f"boolv(!verdad({self.expr(datos[0], ambito)}))"

        if tipo == "negativo":
            a = self.nuevo("t")
            return f"({{ Val {a} = {self.expr(datos[0], ambito)}; op_neg({a}, {linea}); }})"

        if tipo == "lista":
            elementos = datos[0]
            if not elementos:
                return "lista_vacia()"
            temps, partes = [], []
            for elemento in elementos:
                t = self.nuevo("t")
                partes.append(f"Val {t} = {self.expr(elemento, ambito)};")
                temps.append(t)
            return f"({{ {' '.join(partes)} lista_de({len(temps)}, (Val[]){{{', '.join(temps)}}}); }})"

        if tipo == "indice":
            o, i = self.nuevo("t"), self.nuevo("t")
            eo = self.expr(datos[0], ambito)
            ei = self.expr(datos[1], ambito)
            return f"({{ Val {o} = {eo}; Val {i} = {ei}; op_indice({o}, {i}, {linea}); }})"

        if tipo == "llamada":
            return self._llamada(datos[0], datos[1], linea, ambito)

        if tipo == "atributo":
            raise NoSoportado("atributos que no son llamadas")

        if tipo == "diccionario":
            raise NoSoportado("diccionarios")

        raise NoSoportado(f"la construcción '{tipo}'")

    def _argumentos(self, argumentos, ambito):
        """Evalúa los argumentos en orden. Devuelve (sentencias C, nombres temporales)."""
        partes, temps = [], []
        for arg in argumentos:
            t = self.nuevo("t")
            partes.append(f"Val {t} = {self.expr(arg, ambito)};")
            temps.append(t)
        return " ".join(partes), temps

    def _arreglo(self, temps):
        return f"(Val[]){{{', '.join(temps) if temps else 'nada()'}}}"

    def _llamada(self, funcion, argumentos, linea, ambito):
        if funcion.tipo == "nombre":
            clave = self._integrada(funcion.datos[0], ambito)
            if clave is not None:
                return self._integrada_llamada(clave, argumentos, linea, ambito)

        if funcion.tipo == "atributo":
            objeto_nodo, nombre_metodo = funcion.datos
            if self.idioma.metodo_canonico(nombre_metodo) != "AGREGAR":
                raise NoSoportado(f"el método '{nombre_metodo}'")
            o = self.nuevo("t")
            eo = self.expr(objeto_nodo, ambito)
            partes, temps = self._argumentos(argumentos, ambito)
            return (
                f"({{ Val {o} = {eo}; m_agregar_buscar({o}, {_cstr(nombre_metodo)}, {funcion.linea}); "
                f"{partes} m_agregar({o}, {self._arreglo(temps)}, {len(temps)}, {linea}); }})"
            )

        f = self.nuevo("t")
        ef = self.expr(funcion, ambito)
        partes, temps = self._argumentos(argumentos, ambito)
        return f"({{ Val {f} = {ef}; {partes} llamar({f}, {linea}, {len(temps)}, {self._arreglo(temps)}); }})"

    def _integrada_llamada(self, clave, argumentos, linea, ambito):
        partes, temps = self._argumentos(argumentos, ambito)
        arreglo = self._arreglo(temps)
        n = len(temps)
        sentencia = self.linea_sentencia
        if clave == "MOSTRAR":
            llamada = f"b_mostrar({arreglo}, {n})"
        elif clave == "LONGITUD":
            llamada = f"b_longitud({arreglo}, {n}, {linea}, {sentencia})"
        elif clave == "AGREGAR":
            llamada = f"b_agregar({arreglo}, {n}, {linea}, {sentencia})"
        else:  # RANGO
            llamada = f"b_rango({arreglo}, {n}, {sentencia})"
        return f"({{ {partes} {llamada}; }})"

    # --- Sentencias -------------------------------------------------------

    def bloque(self, sentencias, ambito):
        return "\n".join(self.sentencia(s, ambito) for s in sentencias)

    def sentencia(self, nodo, ambito):
        tipo, datos, linea = nodo.tipo, nodo.datos, nodo.linea
        self.linea_sentencia = linea

        if tipo == "declarar":
            nombre, expresion = datos
            e = self.expr(expresion, ambito)  # antes de declarar: así 'x = x + 1' lee la x de fuera
            if ambito is None:  # variable del nivel principal: es global
                self.declaradas_main.add(nombre)
                return f"{self.global_c(nombre)} = {e};"
            if nombre in ambito.locales:
                return f"{ambito.locales[nombre]} = {e};"
            c = self.nuevo("L")
            ambito.locales[nombre] = c
            return f"Val {c} = {e};"

        if tipo == "asignar":
            destino, expresion = datos
            if destino.tipo == "nombre":
                nombre = destino.datos[0]
                e = self.expr(expresion, ambito)
                modo, c = self.resolver(nombre, ambito)
                if modo == "local" or (not self.en_funcion and nombre in self.declaradas_main):
                    return f"{c} = {e};"
                t = self.nuevo("t")
                return f"{{ Val {t} = {e}; asignar_global(&{c}, {_cstr(nombre)}, {t}, {destino.linea}); }}"
            objeto_nodo, indice_nodo = destino.datos
            v, o, i = self.nuevo("t"), self.nuevo("t"), self.nuevo("t")
            ev = self.expr(expresion, ambito)
            eo = self.expr(objeto_nodo, ambito)
            ei = self.expr(indice_nodo, ambito)
            return (
                f"{{ Val {v} = {ev}; Val {o} = {eo}; Val {i} = {ei}; "
                f"op_asignar_indice({o}, {i}, {v}, {destino.linea}); }}"
            )

        if tipo == "expresion":
            return f"(void)({self.expr(datos[0], ambito)});"

        if tipo == "si":
            condicion, cuerpo, sino = datos
            c = self.expr(condicion, ambito)
            texto = f"if (verdad({c})) {{ {self.bloque(cuerpo, _Ambito(ambito))} }}"
            if sino is not None:
                texto += f" else {{ {self.bloque(sino, _Ambito(ambito))} }}"
            return texto

        if tipo == "mientras":
            condicion, cuerpo = datos
            cv = self.nuevo("t")
            ec = self.expr(condicion, ambito)
            interior = self.bloque(cuerpo, _Ambito(ambito))
            return (
                f"while (1) {{ Val {cv} = {ec}; if (!verdad({cv})) break; {{ {interior} }} }}"
            )

        if tipo == "para":
            nombre, iterable, cuerpo = datos
            fuente, n, copia, k = self.nuevo("t"), self.nuevo("t"), self.nuevo("t"), self.nuevo("t")
            ei = self.expr(iterable, ambito)
            ambito_bucle = _Ambito(ambito)
            variable = self.nuevo("L")
            ambito_bucle.locales[nombre] = variable
            interior = self.bloque(cuerpo, ambito_bucle)
            return (
                f"{{ Val {fuente} = {ei}; int64_t {n} = 0; "
                f"Val *{copia} = copia_para_recorrer({fuente}, &{n}, {linea}); "
                f"for (int64_t {k} = 0; {k} < {n}; {k}++) {{ "
                f"Val {variable} = {copia}[{k}]; {interior} }} }}"
            )

        if tipo == "funcion":
            return self._funcion(datos, linea, ambito)

        if tipo == "devolver":
            valor = datos[0]
            if valor is None:
                return "return nada();"
            return f"return {self.expr(valor, ambito)};"

        if tipo == "romper":
            return "break;"

        if tipo == "continuar":
            return "continue;"

        raise NoSoportado(f"la sentencia '{tipo}'")

    def _funcion(self, datos, linea, ambito):
        nombre, parametros, cuerpo = datos
        if ambito is not None or self.en_funcion:
            raise NoSoportado("funciones dentro de bloques o de otras funciones")
        indice = len(self.descriptores)
        nombre_c = f"fn{indice}"
        self.prototipos.append(f"static Val {nombre_c}(Val *a);")

        ambito_f = _Ambito(None, funcion=True)
        partes = []
        for posicion, parametro in enumerate(parametros):
            c = self.nuevo("L")
            ambito_f.locales[parametro] = c  # el último con el mismo nombre gana, como en Verba
            partes.append(f"Val {c} = a[{posicion}];")
        self.en_funcion = True
        try:
            interior = self.bloque(cuerpo, ambito_f)
        finally:
            self.en_funcion = False
        self.funciones.append(
            f"static Val {nombre_c}(Val *a) {{ {' '.join(partes)}\n{interior}\nreturn nada(); }}"
        )
        self.descriptores.append(
            f"static const VbFn FD{indice} = {{ {_cstr(nombre)}, {len(parametros)}, {nombre_c} }};"
        )
        g = self.global_c(nombre)
        self.declaradas_main.add(nombre)
        return f"{g} = fnv(&FD{indice});"

    def programa(self, sentencias):
        cuerpo = "\n".join(self.sentencia(s, None) for s in sentencias)
        return cuerpo


def _mensajes(idioma):
    return [idioma.mensajes[clave] for clave in CLAVES_MENSAJE]


def generar_c(codigo, ruta, idioma):
    """Devuelve el código C completo del programa. Lanza NoSoportado si no se puede traducir."""
    sentencias = analizar(codigo, idioma)
    generador = _Generador(idioma, ruta, _nombres_declarados(sentencias))
    cuerpo = generador.programa(sentencias)

    prelude = [
        f"#define RUTA_ARCHIVO {_cstr(str(ruta))}",
        f"#define LIMITE_LLAMADAS {LIMITE_LLAMADAS}",
        f"#define LIMITE_ELEMENTOS {LIMITE_ELEMENTOS}",
        "enum { " + ", ".join(f"M_{c}" for c in CLAVES_MENSAJE) + " };",
        "static const char *MSG[] = { " + ", ".join(_cstr(m) for m in _mensajes(idioma)) + " };",
        # Se indexa por Tag: 0 indefinida, 1 nada, 2 lógico, 3 y 4 número, 5 lista, 6 función.
        "static const char *TIPO_NOMBRE[7] = { "
        + ", ".join(
            _cstr(idioma.tipos[k])
            for k in ("NADA", "NADA", "LOGICO", "NUMERO", "NUMERO", "LISTA", "FUNCION")
        )
        + " };",
    ]
    prelude.append(f"static const char *PAL_NADA = {_cstr(idioma.palabras['NADA'])};")
    prelude.append(f"static const char *PAL_VERDADERO = {_cstr(idioma.palabras['VERDADERO'])};")
    prelude.append(f"static const char *PAL_FALSO = {_cstr(idioma.palabras['FALSO'])};")
    prelude.append(f"static const char *PAL_FUNCION = {_cstr(idioma.tipos['FUNCION'])};")

    globales = [f"static Val {c};" for c in generador.globales.values()]
    partes = [
        "\n".join(prelude),
        RUNTIME.read_text(encoding="utf-8"),
        "\n".join(globales),
        "\n".join(generador.prototipos),
        "\n".join(generador.funciones),
        "\n".join(generador.descriptores),
        "int main(void) {\n  GC_INIT();\n  setvbuf(stdout, NULL, _IOFBF, 65536);\n"
        + cuerpo
        + "\n  fflush(stdout);\n  return 0;\n}\n",
    ]
    return "\n".join(partes)


def _compilador_c():
    for nombre in ("gcc", "clang", "cc"):
        ruta = shutil.which(nombre)
        if ruta:
            return ruta
    raise CompiladorNoDisponible("no se encontró gcc ni clang")


def _carpeta_cache():
    base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    carpeta = Path(base) / "verba" / "c"
    carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta


def compilar_c(fuente):
    """Compila el código C y devuelve la ruta del ejecutable. Usa una caché por contenido."""
    cc = _compilador_c()
    clave = hashlib.sha256(
        (fuente + "\0" + cc + "\0" + RUNTIME.read_text(encoding="utf-8")).encode("utf-8")
    ).hexdigest()
    binario = _carpeta_cache() / f"prog-{clave[:32]}"
    if binario.exists():
        return binario
    with tempfile.TemporaryDirectory(prefix="verba-c-") as carpeta:
        origen = Path(carpeta) / "programa.c"
        origen.write_text(fuente, encoding="utf-8")
        temporal = Path(carpeta) / "programa"
        proceso = subprocess.run(
            [cc, "-O2", "-w", "-std=gnu11", str(origen), "-o", str(temporal), "-lgc", "-lm"],
            capture_output=True,
        )
        if proceso.returncode != 0:
            detalle = proceso.stderr.decode("utf-8", errors="replace").strip().splitlines()
            raise CompiladorNoDisponible("no se pudo compilar con libgc: " + (detalle[-1] if detalle else ""))
        os.replace(temporal, binario)
    return binario


def ejecutar_c(binario):
    """Ejecuta el programa compilado. Devuelve (código de salida, error o None)."""
    proceso = subprocess.run([str(binario)], stderr=subprocess.PIPE)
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
    raise RuntimeError("error interno del backend C:\n" + salida_error)
