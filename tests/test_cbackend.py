"""Backend C: lo que compila a C debe dar la misma salida que el intérprete.

Las pruebas se saltan si no hay gcc o clang con libgc. Las que pasan a JavaScript
necesitan además Node.js. La caché de binarios va a una carpeta temporal.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from verba.cbackend import CompiladorNoDisponible, compilar_c

RAIZ = Path(__file__).resolve().parent.parent


class BackendC(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cache = tempfile.mkdtemp(prefix="verba-cache-")
        anterior = os.environ.get("XDG_CACHE_HOME")
        os.environ["XDG_CACHE_HOME"] = cls.cache
        try:
            compilar_c("#include <gc.h>\nint main(void) { GC_INIT(); return 0; }\n")
            disponible = True
        except CompiladorNoDisponible:
            disponible = False
        finally:
            if anterior is None:
                os.environ.pop("XDG_CACHE_HOME", None)
            else:
                os.environ["XDG_CACHE_HOME"] = anterior
        if not disponible:
            shutil.rmtree(cls.cache, ignore_errors=True)
            raise unittest.SkipTest("hace falta gcc o clang, y libgc")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.cache, ignore_errors=True)

    def ejecutar(self, ruta, motor, idioma="es"):
        entorno = dict(os.environ, XDG_CACHE_HOME=self.cache)
        proceso = subprocess.run(
            [sys.executable, "-m", "verba", str(ruta), "--motor", motor, "--idioma", idioma],
            cwd=str(RAIZ), capture_output=True, timeout=120, env=entorno,
        )
        return proceso.stdout.decode("utf-8"), proceso.stderr.decode("utf-8"), proceso.returncode

    def correr_ambos(self, codigo, idioma, motor_b):
        """Ejecuta el mismo archivo con el intérprete y con motor_b (la ruta debe ser igual)."""
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = Path(carpeta) / "programa.vb"
            ruta.write_text(codigo, encoding="utf-8")
            return self.ejecutar(ruta, "interprete", idioma), self.ejecutar(ruta, motor_b, idioma)

    def comparar(self, codigo, idioma="es"):
        """El programa debe compilarse a C (sin aviso) y dar lo mismo que el intérprete."""
        interprete, en_c = self.correr_ambos(codigo, idioma, "c")
        self.assertNotIn("aviso:", en_c[1], "el programa no se compiló a C")
        self.assertEqual(interprete[0], en_c[0], "salida estándar distinta")
        self.assertEqual(interprete[1], en_c[1], "mensaje de error distinto")
        self.assertEqual(interprete[2], en_c[2], "código de salida distinto")
        return en_c

    def comparar_con_respaldo(self, codigo, motivo):
        """El programa no entra en el subconjunto: debe avisar, pasar a JavaScript y dar lo mismo."""
        if not shutil.which("node"):
            self.skipTest("hace falta Node.js para el respaldo a JavaScript")
        interprete, en_c = self.correr_ambos(codigo, "es", "c")
        avisos = [l for l in en_c[1].splitlines() if l.startswith("aviso:")]
        self.assertEqual(len(avisos), 1, en_c[1])
        self.assertIn(motivo, avisos[0])
        resto_error = "\n".join(l for l in en_c[1].splitlines() if not l.startswith("aviso:"))
        if resto_error:
            resto_error += "\n"
        self.assertEqual(interprete[0], en_c[0])
        self.assertEqual(interprete[1], resto_error)
        self.assertEqual(interprete[2], en_c[2])

    # --- Números -------------------------------------------------------

    def test_aritmetica(self):
        self.comparar("mostrar(1 + 2 * 3, 7 / 2, 6 / 2, 7 % 3, -7 % 3, 7 % -3, 2.5 * 2, 0.1 + 0.2)\n")

    def test_formato_de_decimales(self):
        self.comparar("mostrar(10000000000000000.0, 0.0001, 0.00001234, 123.456, -0.75, 2.0, 0.0)\n")

    def test_limites_de_enteros(self):
        self.comparar("mostrar(9223372036854775807, -9223372036854775807 - 1)\n")

    def test_desbordamiento_al_sumar(self):
        self.comparar("mostrar(1)\nmostrar(9223372036854775807 + 1)\n")

    def test_division_de_enteros_grandes(self):
        self.comparar("mostrar(9223372036854775807 / 3, -9223372036854775807 / 7, 9007199254740993 / 2)\n")

    def test_division_del_minimo(self):
        self.comparar("mostrar((-9223372036854775807 - 1) / -1)\n")

    def test_comparaciones_mezcladas(self):
        self.comparar(
            "mostrar(1 == 1.0, 2 < 2.5, 9223372036854775807 < 9223372036854775807.0, "
            "9007199254740993 == 9007199254740992.0, verdadero == 1)\n"
        )

    def test_division_entre_cero_tras_una_salida(self):
        self.comparar("mostrar(1)\nmostrar(10 / (5 - 5))\n")

    def test_negacion_invalida(self):
        self.comparar("variable b = verdadero\nmostrar(-b)\n")

    # --- Listas --------------------------------------------------------

    def test_listas_y_metodos(self):
        self.comparar(
            "variable l = [3, 1.5, 2]\n"
            "l.agregar(4)\n"
            "agregar(l, 5)\n"
            "l[0] = l[1] + l[2]\n"
            "mostrar(l, longitud(l), l[longitud(l) - 1], [1, 2] == [1, 2.0])\n"
        )

    def test_rango_y_para_cada(self):
        en_c = self.comparar(
            "variable total = 0\n"
            "para cada i en rango(5, 10)\n"
            "  total = total + i\n"
            "fin\n"
            "mostrar(total, rango(3), rango(2, 2), rango(-2))\n"
        )
        self.assertEqual(en_c[0], "35 [0, 1, 2] [] []\n")

    def test_indice_fuera_de_rango(self):
        self.comparar("variable l = [1]\nmostrar(l[3])\n")

    def test_indice_decimal(self):
        self.comparar("variable l = [1, 2]\nmostrar(l[1.0])\n")

    def test_asignar_indice_de_numero(self):
        self.comparar("variable n = 3\nn[0] = 1\n")

    def test_metodo_inexistente_en_numero(self):
        self.comparar("variable n = 3\nn.agregar(1)\n")

    def test_agregar_con_dos_argumentos(self):
        self.comparar("variable l = []\nl.agregar(1, 2)\n")

    def test_rango_con_decimal(self):
        self.comparar("mostrar(rango(2.0))\n")

    def test_rango_demasiado_grande(self):
        self.comparar("mostrar(rango(1, 100000000))\n")

    # --- Control de flujo -----------------------------------------------

    def test_mientras_con_romper_y_continuar(self):
        self.comparar(
            "variable i = 0\nvariable suma = 0\n"
            "mientras verdadero\n"
            "  i = i + 1\n"
            "  si i % 2 == 0\n    continuar\n  fin\n"
            "  si i > 9\n    romper\n  fin\n"
            "  suma = suma + i\n"
            "fin\n"
            "mostrar(i, suma)\n"
        )

    def test_para_con_romper_y_continuar(self):
        self.comparar(
            "variable n = 0\n"
            "para cada x en rango(20)\n"
            "  si x == 3\n    continuar\n  fin\n"
            "  si x == 6\n    romper\n  fin\n"
            "  n = n + x\n"
            "fin\n"
            "mostrar(n)\n"
        )

    def test_y_o_con_cortocircuito(self):
        self.comparar(
            "funcion f()\n  mostrar(1)\n  devolver verdadero\nfin\n"
            "mostrar(falso y f(), verdadero o f(), nada o 0, 0 y 1)\n"
        )

    def test_sombreado_en_bloques(self):
        self.comparar(
            "variable x = 1\n"
            "si verdadero\n"
            "  mostrar(x)\n"
            "  variable x = 2\n"
            "  mostrar(x)\n"
            "fin\n"
            "mostrar(x)\n"
        )

    def test_variable_de_bloque_no_sale(self):
        self.comparar("si verdadero\n  variable z = 1\nfin\nmostrar(z)\n")

    def test_variable_usada_antes_de_declararla(self):
        self.comparar("mostrar(q)\nvariable q = 1\n")

    # --- Funciones -------------------------------------------------------

    def test_fibonacci(self):
        en_c = self.comparar(
            "funcion fib(n)\n  si n < 2\n    devolver n\n  fin\n"
            "  devolver fib(n - 1) + fib(n - 2)\nfin\n"
            "mostrar(fib(20))\n"
        )
        self.assertEqual(en_c[0], "6765\n")

    def test_funcion_sin_devolver_da_nada(self):
        self.comparar("funcion f()\n  variable x = 1\nfin\nmostrar(f(), f() == nada)\n")

    def test_llamada_antes_de_definir(self):
        self.comparar("mostrar(g(1))\nfuncion g(x)\n  devolver x\nfin\n")

    def test_error_dentro_de_funciones_anidadas(self):
        self.comparar(
            "funcion dentro(x)\n  devolver x / 0\nfin\n"
            "funcion fuera(y)\n  devolver dentro(y) + 1\nfin\n"
            "mostrar(fuera(3))\n"
        )

    def test_recursion_infinita(self):
        self.comparar("funcion f(n)\n  devolver f(n + 1)\nfin\nmostrar(f(0))\n")

    def test_argumentos_incorrectos(self):
        self.comparar("funcion f(a, b)\n  devolver a\nfin\nmostrar(f(1))\n")

    def test_llamar_algo_que_no_es_funcion(self):
        self.comparar("variable n = 3\nmostrar(n(1))\n")

    def test_parametros_con_el_mismo_nombre(self):
        self.comparar("funcion f(a, a)\n  devolver a\nfin\nmostrar(f(1, 2))\n")

    def test_global_leida_desde_funcion(self):
        self.comparar(
            "funcion lee()\n  devolver valor\nfin\n"
            "variable valor = 7\n"
            "mostrar(lee())\n"
        )

    def test_funcion_como_valor(self):
        self.comparar("funcion f()\n  devolver 1\nfin\nvariable g = f\nmostrar(g(), g)\n")

    # --- Lo que pasa a JavaScript ------------------------------------------

    def test_texto_pasa_a_javascript(self):
        self.comparar_con_respaldo('mostrar("hola", 1 + 1)\n', "textos")

    def test_diccionario_pasa_a_javascript(self):
        self.comparar_con_respaldo('variable d = {"a": 1}\nmostrar(d)\n', "diccionarios")

    def test_funcion_dentro_de_bloque_pasa_a_javascript(self):
        self.comparar_con_respaldo(
            "si verdadero\n  funcion f()\n    devolver 1\n  fin\n  mostrar(f())\nfin\n",
            "funciones dentro de bloques",
        )

    def test_integrada_como_valor_pasa_a_javascript(self):
        self.comparar_con_respaldo("variable f = mostrar\nf(1)\n", "funciones integradas usadas como valor")

    def test_idioma_ingles(self):
        self.comparar("var x = 1 + 2\nprint(x, 7 / 2)\n", idioma="en")


if __name__ == "__main__":
    unittest.main()
