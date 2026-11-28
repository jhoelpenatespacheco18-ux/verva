import tempfile
import unittest
from pathlib import Path

from verba import cargar, ejecutar_codigo, preparar
from verba.errores import ErrorVerba


def _sin_entrada(indicacion):
    raise EOFError


def correr(codigo, idioma="es", entrada=_sin_entrada, **opciones):
    salida = []
    ejecutar_codigo(codigo, idioma, salida=salida.append, entrada=entrada, **opciones)
    return salida


def respuestas(*valores):
    """Simula a la persona escribiendo cada valor en orden."""
    pendientes = iter(valores)

    def leer(indicacion):
        try:
            return next(pendientes)
        except StopIteration:
            raise EOFError

    return leer


class Expresiones(unittest.TestCase):
    def test_precedencia_y_parentesis(self):
        self.assertEqual(correr("mostrar((2 + 3) * 4)"), ["20"])

    def test_variables_y_aritmetica(self):
        self.assertEqual(correr("variable x = 2 + 3 * 4\nmostrar(x)"), ["14"])

    def test_division_exacta_da_entero(self):
        self.assertEqual(correr("mostrar(10 / 2)"), ["5"])

    def test_division_real(self):
        self.assertEqual(correr("mostrar(7 / 2)"), ["3.5"])

    def test_division_entre_cero(self):
        with self.assertRaises(ErrorVerba) as ctx:
            correr("mostrar(1 / 0)")
        self.assertEqual(ctx.exception.mensaje, "división entre cero")

    def test_concatenacion_de_texto(self):
        self.assertEqual(correr('variable s = "hola" + " mundo"\nmostrar(s)'), ["hola mundo"])

    def test_logicos(self):
        self.assertEqual(correr("mostrar(verdadero y no falso)"), ["verdadero"])

    def test_booleano_no_es_numero(self):
        self.assertEqual(correr("mostrar(verdadero == 1)"), ["falso"])

    def test_comentarios(self):
        self.assertEqual(correr("# nada\nmostrar(1) # fin"), ["1"])

    def test_operacion_invalida(self):
        with self.assertRaises(ErrorVerba):
            correr('mostrar(1 + "a")')


class Control(unittest.TestCase):
    def test_si_sino(self):
        codigo = 'variable edad = 15\nsi edad >= 18\n  mostrar("adulto")\nsino\n  mostrar("menor")\nfin'
        self.assertEqual(correr(codigo), ["menor"])

    def test_mientras_con_romper_y_continuar(self):
        codigo = """
variable i = 0
mientras verdadero
  i = i + 1
  si i == 2
    continuar
  fin
  si i > 4
    romper
  fin
  mostrar(i)
fin
"""
        self.assertEqual(correr(codigo), ["1", "3", "4"])

    def test_para_cada_con_rango(self):
        codigo = "variable total = 0\npara cada n en rango(1, 5)\n  total = total + n\nfin\nmostrar(total)"
        self.assertEqual(correr(codigo), ["10"])

    def test_romper_fuera_de_ciclo(self):
        with self.assertRaises(ErrorVerba):
            preparar("romper", cargar("es"))

    def test_devolver_fuera_de_funcion(self):
        with self.assertRaises(ErrorVerba) as ctx:
            preparar("devolver 1", cargar("es"))
        self.assertEqual(ctx.exception.linea, 1)


class Funciones(unittest.TestCase):
    def test_recursion(self):
        codigo = (
            "funcion factorial(n)\n"
            "  si n <= 1\n"
            "    devolver 1\n"
            "  fin\n"
            "  devolver n * factorial(n - 1)\n"
            "fin\n"
            "mostrar(factorial(10))"
        )
        self.assertEqual(correr(codigo), ["3628800"])

    def test_clausura(self):
        codigo = (
            "funcion crear(inicio)\n"
            "  funcion sumar(x)\n"
            "    devolver inicio + x\n"
            "  fin\n"
            "  devolver sumar\n"
            "fin\n"
            "variable f = crear(10)\n"
            "mostrar(f(5))"
        )
        self.assertEqual(correr(codigo), ["15"])

    def test_numero_incorrecto_de_argumentos(self):
        with self.assertRaises(ErrorVerba):
            correr("funcion f(a)\n  devolver a\nfin\nf(1, 2)")

    def test_recursion_infinita_se_detiene(self):
        with self.assertRaises(ErrorVerba) as ctx:
            correr("funcion f()\n  devolver f()\nfin\nf()")
        self.assertEqual(ctx.exception.mensaje, "demasiadas llamadas anidadas")


class Datos(unittest.TestCase):
    def test_listas_y_diccionarios(self):
        codigo = (
            "variable l = [1, 2]\n"
            "agregar(l, 3)\n"
            "l[0] = 9\n"
            "mostrar(l)\n"
            'variable d = {"a": 1}\n'
            'd["b"] = 2\n'
            'mostrar(d["b"], longitud(d))'
        )
        self.assertEqual(correr(codigo), ["[9, 2, 3]", "2 2"])

    def test_clave_inexistente(self):
        with self.assertRaises(ErrorVerba):
            correr('variable d = {}\nmostrar(d["x"])')

    def test_indice_fuera_de_rango(self):
        with self.assertRaises(ErrorVerba):
            correr("mostrar([1][5])")

    def test_tipo(self):
        self.assertEqual(correr("mostrar(tipo(1), tipo(verdadero))"), ["número lógico"])


class Errores(unittest.TestCase):
    def test_intentar_capturar(self):
        codigo = 'intentar\n  lanzar "algo salió mal"\ncapturar error\n  mostrar(error)\nfin'
        self.assertEqual(correr(codigo), ["algo salió mal"])

    def test_variable_no_definida_indica_la_linea(self):
        with self.assertRaises(ErrorVerba) as ctx:
            correr("mostrar(1)\nmostrar(x)")
        self.assertEqual(ctx.exception.linea, 2)

    def test_bloque_sin_cerrar_se_marca_como_incompleto(self):
        with self.assertRaises(ErrorVerba) as ctx:
            preparar("si verdadero\n  mostrar(1)", cargar("es"))
        self.assertTrue(ctx.exception.incompleto)

    def test_caracter_inesperado(self):
        with self.assertRaises(ErrorVerba):
            correr("mostrar(1) @")


class Entrada(unittest.TestCase):
    def test_entrada_con_indicacion(self):
        codigo = (
            'variable nombre = entrada("Nombre: ")\n'
            'variable edad = numero(entrada("Edad: "))\n'
            'mostrar("Hola " + nombre, edad + 1)'
        )
        self.assertEqual(correr(codigo, entrada=respuestas("Ana", "21")), ["Hola Ana 22"])

    def test_numero_acepta_coma_decimal(self):
        self.assertEqual(correr('mostrar(numero("3,5") + 1)'), ["4.5"])

    def test_numero_ignora_espacios(self):
        self.assertEqual(correr('mostrar(numero("  42 ") + 1)'), ["43"])

    def test_numero_rechaza_texto_no_numerico(self):
        for valor in ("abc", "1_000", "nan", "inf", "", "1.2.3"):
            with self.subTest(valor=valor):
                with self.assertRaises(ErrorVerba):
                    correr(f'mostrar(numero("{valor}"))')

    def test_error_de_numero_se_puede_capturar(self):
        codigo = 'intentar\n  mostrar(numero("abc"))\ncapturar e\n  mostrar(e)\nfin'
        self.assertEqual(correr(codigo), ["no se puede convertir 'abc' en un número"])

    def test_texto_convierte_a_cadena(self):
        self.assertEqual(correr('mostrar("Edad: " + texto(5), texto([1, "a"]))'), ['Edad: 5 [1, "a"]'])

    def test_fin_de_entrada_devuelve_nada(self):
        self.assertEqual(correr("mostrar(entrada())\nmostrar(tipo(entrada()))"), ["nada", "nada"])

    def test_bucle_hasta_fin_de_entrada(self):
        codigo = (
            "mientras verdadero\n"
            "  variable linea = entrada()\n"
            "  si linea == nada\n"
            "    romper\n"
            "  fin\n"
            "  mostrar(linea)\n"
            "fin"
        )
        self.assertEqual(correr(codigo, entrada=respuestas("uno", "dos")), ["uno", "dos"])

    def test_entrada_rechaza_argumentos_que_no_son_texto(self):
        with self.assertRaises(ErrorVerba):
            correr("entrada(5)")

    def test_entrada_en_ingles(self):
        codigo = 'var edad = number(input("Age: "))\nprint(edad * 2)'
        self.assertEqual(correr(codigo, "en", entrada=respuestas("7")), ["14"])


class Metodos(unittest.TestCase):
    def test_metodos_de_texto(self):
        codigo = (
            'mostrar("hola mundo".mayusculas())\n'
            'mostrar("  hola ".recortar().reemplazar("o", "a"))\n'
            'mostrar("python".empieza_con("py"), "python".contiene("th"))'
        )
        self.assertEqual(correr(codigo), ["HOLA MUNDO", "hala", "verdadero verdadero"])

    def test_dividir_y_unir(self):
        codigo = 'variable partes = "a,b,c".dividir(",")\nmostrar(partes.unir(" | "))'
        self.assertEqual(correr(codigo), ["a | b | c"])

    def test_ordenar_e_invertir_lista(self):
        codigo = "variable l = [3, 1, 2]\nl.ordenar()\nmostrar(l)\nl.invertir()\nmostrar(l)"
        self.assertEqual(correr(codigo), ["[1, 2, 3]", "[3, 2, 1]"])

    def test_quitar_y_copiar_lista(self):
        codigo = "variable l = [1, 2, 3]\nl.quitar(2)\nvariable c = l.copiar()\nc.agregar(9)\nmostrar(l, c)"
        self.assertEqual(correr(codigo), ["[1, 3] [1, 3, 9]"])

    def test_quitar_valor_inexistente(self):
        with self.assertRaises(ErrorVerba):
            correr("variable l = [1]\nl.quitar(5)")

    def test_metodos_de_diccionario(self):
        codigo = 'variable d = {"a": 1, "b": 2}\nmostrar(d.claves(), d.valores(), d.contiene("a"))'
        self.assertEqual(correr(codigo), ['["a", "b"] [1, 2] verdadero'])

    def test_ordenar_listas_mixtas_falla(self):
        with self.assertRaises(ErrorVerba):
            correr('variable l = [1, "a"]\nl.ordenar()')

    def test_metodo_inexistente(self):
        with self.assertRaises(ErrorVerba) as ctx:
            correr("mostrar((5).volar())")
        self.assertEqual(ctx.exception.mensaje, "un valor de tipo número no tiene el método 'volar'")

    def test_metodo_en_ingles(self):
        self.assertEqual(correr('var s = "Hola"\nprint(s.upper())', "en"), ["HOLA"])


class Modulos(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def escribir(self, nombre, texto):
        ruta = self.dir / nombre
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(texto, encoding="utf-8")

    def test_importar_definiciones(self):
        self.escribir("utiles.vb", "funcion doble(x)\n  devolver x * 2\nfin\nvariable base = 10\n")
        salida = correr('importar "utiles.vb"\nmostrar(doble(base))', directorio=self.dir)
        self.assertEqual(salida, ["20"])

    def test_importacion_circular(self):
        self.escribir("a.vb", 'importar "b.vb"\n')
        self.escribir("b.vb", 'importar "a.vb"\n')
        with self.assertRaises(ErrorVerba) as ctx:
            correr('importar "a.vb"', directorio=self.dir)
        self.assertIn("circular", ctx.exception.mensaje)

    def test_archivo_no_encontrado(self):
        with self.assertRaises(ErrorVerba) as ctx:
            correr('importar "no_existe.vb"', directorio=self.dir)
        self.assertEqual(ctx.exception.mensaje, "no se encuentra el archivo 'no_existe.vb'")

    def test_error_en_modulo_indica_su_archivo(self):
        self.escribir("malo.vb", "mostrar(zz)\n")
        with self.assertRaises(ErrorVerba) as ctx:
            correr('importar "malo.vb"', directorio=self.dir)
        self.assertTrue(ctx.exception.archivo.endswith("malo.vb"))
        self.assertEqual(ctx.exception.linea, 1)

    def test_error_en_funcion_importada_indica_su_archivo(self):
        self.escribir("lib/calc.vb", 'funcion calcular(x)\n  devolver x + "a"\nfin\n')
        with self.assertRaises(ErrorVerba) as ctx:
            correr('importar "lib/calc.vb"\ncalcular(2)', directorio=self.dir)
        self.assertTrue(ctx.exception.archivo.endswith("calc.vb"))
        self.assertEqual(ctx.exception.linea, 2)

    def test_rutas_relativas_al_modulo(self):
        self.escribir("sub/a.vb", 'importar "b.vb"\n')
        self.escribir("sub/b.vb", "variable ok = 7\n")
        self.assertEqual(correr('importar "sub/a.vb"\nmostrar(ok)', directorio=self.dir), ["7"])


class Errores_avanzados(unittest.TestCase):
    def test_pila_de_llamadas(self):
        with self.assertRaises(ErrorVerba) as ctx:
            correr("funcion f()\n  mostrar(zz)\nfin\nf()")
        self.assertEqual(ctx.exception.linea, 2)
        self.assertEqual(ctx.exception.pila, [("f", 4)])

    def test_limite_de_pasos(self):
        with self.assertRaises(ErrorVerba) as ctx:
            correr("variable i = 0\nmientras verdadero\n  i = i + 1\nfin", max_pasos=100)
        self.assertEqual(ctx.exception.mensaje, "el programa superó el límite de 100 pasos")


class Robustez(unittest.TestCase):
    def test_bucle_vacio_respeta_el_limite(self):
        with self.assertRaises(ErrorVerba):
            correr("mientras verdadero\nfin", max_pasos=1000)

    def test_rango_demasiado_grande(self):
        with self.assertRaises(ErrorVerba):
            correr("rango(1, 100000000)")

    def test_programas_aleatorios_solo_producen_errores_de_verba(self):
        """Ningún programa, por raro que sea, debe causar un error interno de Python."""
        import random

        fragmentos = [
            "variable", "si", "sino", "fin", "mientras", "para", "cada", "en", "funcion",
            "devolver", "romper", "continuar", "intentar", "capturar", "lanzar", "importar",
            "x", "y", "f", "mostrar", "numero", "entrada", "1", "2.5", '"txt"', "'a'",
            "(", ")", "[", "]", "{", "}", ",", ":", "=", "==", "+", "-", "*", "/", "%",
            "<", ">=", ".", "\n", "no", "verdadero", "nada", "@", '"sin cerrar', "#c",
            "agregar", "dividir", "claves", "[0]", ".x()",
        ]
        generador = random.Random(12345)
        for _ in range(3000):
            codigo = " ".join(generador.choice(fragmentos) for _ in range(generador.randint(1, 25)))
            try:
                ejecutar_codigo(
                    codigo, salida=lambda s: None, entrada=_sin_entrada, max_pasos=500
                )
            except ErrorVerba:
                pass


class Idiomas(unittest.TestCase):
    def test_programa_en_ingles(self):
        codigo = 'var x = 3\nif x > 2\n  print("grande")\nelse\n  print("pequeño")\nend'
        self.assertEqual(correr(codigo, "en"), ["grande"])

    def test_todos_los_idiomas_tienen_las_mismas_claves(self):
        base = cargar("es")
        for codigo in ("en",):
            otro = cargar(codigo)
            self.assertEqual(set(base.palabras), set(otro.palabras))
            self.assertEqual(set(base.funciones), set(otro.funciones))
            self.assertEqual(set(base.tipos), set(otro.tipos))
            self.assertEqual(set(base.mensajes), set(otro.mensajes))
            self.assertEqual(set(base.metodos), set(otro.metodos))


if __name__ == "__main__":
    unittest.main()
