"""Catálogo de errores: cada programa de ejemplos/errores produce el mensaje que documenta docs/errores.md."""
import subprocess
import sys
import unittest
from pathlib import Path

from verba import cargar, ejecutar_codigo

RAIZ = Path(__file__).resolve().parent.parent

# Nombre del ejemplo -> (línea, mensaje exacto).
ESPERADOS = {
    "variable_no_definida": (1, "la variable 'nombre' no está definida"),
    "division_cero": (2, "división entre cero"),
    "operacion_invalida": (1, "no se puede usar '-' entre un valor de tipo texto y otro de tipo número"),
    "indice_fuera": (2, "el índice 5 está fuera de rango"),
    "no_llamable": (2, "no se puede llamar a un valor de tipo número"),
    "argumentos": (4, "se esperaban 2 argumentos y llegaron 3"),
    "cadena_sin_cerrar": (1, "cadena de texto sin cerrar"),
    "fin_inesperado": (3, "el código terminó antes de cerrar un bloque; falta 'fin'"),
    "fuera_de_ciclo": (1, "'romper' solo puede usarse dentro de un ciclo"),
    "no_tiene_metodo": (2, "un valor de tipo número no tiene el método 'mayusculas'"),
}


class CatalogoErrores(unittest.TestCase):
    def test_cada_ejemplo_da_su_mensaje(self):
        for nombre, (linea, mensaje) in ESPERADOS.items():
            with self.subTest(error=nombre):
                resultado = subprocess.run(
                    [sys.executable, "-m", "verba", f"ejemplos/errores/{nombre}.vb", "--motor", "interprete"],
                    cwd=RAIZ, capture_output=True, text=True, timeout=60,
                )
                self.assertEqual(resultado.returncode, 1)
                self.assertIn(f"línea {linea}: {mensaje}", resultado.stderr)

    def test_la_pista_de_texto_y_numero_funciona(self):
        salidas = []
        ejecutar_codigo(
            'mostrar("edad: " + texto(5))\n',
            cargar("es"),
            salida=lambda *args: salidas.append(" ".join(str(a) for a in args)),
        )
        self.assertEqual(salidas, ["edad: 5"])


if __name__ == "__main__":
    unittest.main()
