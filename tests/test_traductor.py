"""Traductor: traducir un programa entre español e inglés no debe cambiar lo que hace."""
import subprocess
import sys
import unittest
from pathlib import Path

from verba import cargar, ejecutar_codigo
from verba.errores import ErrorVerba
from verba.traductor import traducir

RAIZ = Path(__file__).resolve().parent.parent
ES = cargar("es")
EN = cargar("en")


def salida_de(codigo, idioma):
    lineas = []
    ejecutar_codigo(codigo, idioma, salida=lambda *args: lineas.append(" ".join(str(a) for a in args)))
    return lineas


class Traduccion(unittest.TestCase):
    def test_palabras_y_funciones(self):
        codigo = "variable x = 1\nmostrar(x)\n"
        self.assertEqual(traducir(codigo, ES, EN), "var x = 1\nprint(x)\n")

    def test_cadenas_y_comentarios_no_cambian(self):
        codigo = 'mostrar("si fin") # variable aquí\n'
        self.assertEqual(traducir(codigo, ES, EN), 'print("si fin") # variable aquí\n')

    def test_metodos(self):
        codigo = 'variable t = "hola"\nmostrar(t.mayusculas())\n'
        self.assertEqual(traducir(codigo, ES, EN), 'var t = "hola"\nprint(t.upper())\n')

    def test_acepta_palabras_sin_tilde(self):
        codigo = "funcion f()\n  devolver 1\nfin\n"
        self.assertEqual(traducir(codigo, ES, EN), "function f()\n  return 1\nend\n")

    def test_ida_y_vuelta_da_la_misma_salida(self):
        codigo = (
            "# Factorial\n"
            "funcion factorial(n)\n"
            "  si n < 2\n    devolver 1\n  fin\n"
            "  devolver n * factorial(n - 1)\n"
            "fin\n"
            "para cada i en rango(1, 6)\n"
            '  mostrar("factorial", i, "=", factorial(i))\n'
            "fin\n"
        )
        en = traducir(codigo, ES, EN)
        vuelta = traducir(en, EN, ES)
        self.assertEqual(salida_de(codigo, ES), salida_de(en, EN))
        self.assertEqual(salida_de(codigo, ES), salida_de(vuelta, ES))

    def test_nombre_que_choca_con_el_destino_se_rechaza(self):
        # 'print' es una función integrada en inglés, así que no puede ser un nombre libre.
        codigo = "variable print = 1\n"
        with self.assertRaises(ErrorVerba) as contexto:
            traducir(codigo, ES, EN)
        self.assertEqual(contexto.exception.linea, 1)
        self.assertIn("print", contexto.exception.mensaje)


class LineaDeComandos(unittest.TestCase):
    def test_traducir_por_linea_de_comandos(self):
        resultado = subprocess.run(
            [sys.executable, "-m", "verba", "ejemplos/hola.vb", "--traducir", "en"],
            cwd=RAIZ, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertIn("print(", resultado.stdout)

    def test_mostrar_js(self):
        resultado = subprocess.run(
            [sys.executable, "-m", "verba", "ejemplos/hola.vb", "--mostrar-js"],
            cwd=RAIZ, capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        self.assertIn("__main", resultado.stdout)


if __name__ == "__main__":
    unittest.main()
