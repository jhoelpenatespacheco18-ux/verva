"""Enteros de 64 bits: límites, desbordamiento, división y conversión."""
import unittest

from verba import ejecutar_codigo
from verba.errores import ErrorVerba

MAXIMO = "9223372036854775807"  # 2^63 - 1
MINIMO = "-9223372036854775807 - 1"  # -2^63, no se puede escribir como literal


def correr(codigo, idioma="es"):
    salida = []
    ejecutar_codigo(codigo, idioma, salida=salida.append)
    return salida


class Limites(unittest.TestCase):
    def test_maximo_y_minimo_son_validos(self):
        self.assertEqual(correr(f"mostrar({MAXIMO})"), [MAXIMO])
        self.assertEqual(correr(f"mostrar({MINIMO})"), ["-9223372036854775808"])

    def test_literal_fuera_de_rango_es_error(self):
        with self.assertRaises(ErrorVerba) as cm:
            correr("mostrar(9223372036854775808)")
        self.assertIn("64 bits", cm.exception.mensaje)

    def test_suma_que_desborda(self):
        with self.assertRaises(ErrorVerba) as cm:
            correr(f"mostrar({MAXIMO} + 1)")
        self.assertEqual(cm.exception.linea, 1)
        self.assertIn("64 bits", cm.exception.mensaje)

    def test_resta_que_desborda(self):
        with self.assertRaises(ErrorVerba):
            correr("mostrar(-9223372036854775807 - 2)")

    def test_multiplicacion_que_desborda(self):
        with self.assertRaises(ErrorVerba):
            correr("mostrar(4294967296 * 4294967296)")

    def test_multiplicacion_justo_dentro_del_rango(self):
        # 2^32 * (2^31 - 1) = 2^63 - 2^32
        self.assertEqual(correr("mostrar(4294967296 * 2147483647)"), ["9223372032559808512"])

    def test_negacion_que_desborda(self):
        with self.assertRaises(ErrorVerba):
            correr(f"variable m = {MINIMO}\nmostrar(-m)")

    def test_division_del_minimo_entre_menos_uno(self):
        with self.assertRaises(ErrorVerba):
            correr(f"mostrar(({MINIMO}) / -1)")

    def test_division_exacta_sigue_dando_entero(self):
        self.assertEqual(correr("mostrar(9223372036854775806 / 2)"), ["4611686018427387903"])

    def test_numero_fuera_de_rango_es_error(self):
        with self.assertRaises(ErrorVerba):
            correr('mostrar(numero("9223372036854775808"))')

    def test_numero_dentro_de_rango(self):
        self.assertEqual(correr(f'mostrar(numero("{MAXIMO}"))'), [MAXIMO])

    def test_mensaje_en_ingles(self):
        with self.assertRaises(ErrorVerba) as cm:
            correr(f"print({MAXIMO} + 1)", "en")
        self.assertIn("64-bit", cm.exception.mensaje)

    def test_decimales_no_se_afectan(self):
        # Un decimal conserva el comportamiento de coma flotante, aunque sea grande.
        self.assertEqual(correr("mostrar(1.5 * 2)"), ["3"])


if __name__ == "__main__":
    unittest.main()
