"""Paridad entre el intérprete y el compilador a JavaScript.

Cada programa se ejecuta con los dos motores en el mismo directorio (así los
mensajes de error muestran la misma ruta) y se comparan la salida estándar, el
error y el código de salida. Las pruebas se saltan si Node.js no está instalado.
"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")


@unittest.skipIf(NODE is None, "Node.js no está instalado")
class Paridad(unittest.TestCase):
    def comparar(self, codigo, entrada="", archivos=None, idioma="es", compilado=True):
        with tempfile.TemporaryDirectory() as carpeta:
            directorio = Path(carpeta)
            for ruta, contenido in (archivos or {}).items():
                destino = directorio / ruta
                destino.parent.mkdir(parents=True, exist_ok=True)
                destino.write_text(contenido, encoding="utf-8")
            (directorio / "programa.vb").write_text(codigo, encoding="utf-8")
            resultados = {}
            for motor in ("interprete", "js"):
                ejecucion = subprocess.run(
                    [sys.executable, "-m", "verba", str(directorio / "programa.vb"),
                     "--motor", motor, "--idioma", idioma],
                    cwd=str(RAIZ),
                    input=entrada.encode("utf-8"),
                    capture_output=True,
                )
                resultados[motor] = ejecucion
        interprete, js = resultados["interprete"], resultados["js"]
        error_js = js.stderr.decode()
        if compilado:
            self.assertNotIn("aviso:", error_js, "el programa no se compiló y pasó al intérprete")
        self.assertEqual(interprete.stdout.decode(), js.stdout.decode(), "salida estándar distinta")
        self.assertEqual(interprete.stderr.decode(), error_js, "mensaje de error distinto")
        self.assertEqual(interprete.returncode, js.returncode, "código de salida distinto")
        return js

    # --- Expresiones y números ------------------------------------------

    def test_aritmetica(self):
        self.comparar(
            'mostrar(1 + 2 * 3, 7 / 2, 6 / 2, 7 % 3, -7 % 3, 7 % -3, 2.5 * 2, 0.1 + 0.2)\n'
            'mostrar(2.0, 0.00001, 0.0001234, 123.456, -0.75, 10 - 4 - 3)\n'
        )

    def test_numeros_grandes_y_negativos(self):
        self.comparar("mostrar(-5 * -5, 0 - 0, 1000000 * 1000, 2.5 - 2.5)\n")

    def test_division_entre_cero(self):
        self.comparar('mostrar(1)\nmostrar(10 / (5 - 5))\n')

    def test_resto_entre_cero(self):
        self.comparar("mostrar(5 % 0)\n")

    def test_operacion_invalida(self):
        self.comparar('variable x = "a" - 2\n')

    def test_negacion_invalida(self):
        self.comparar('mostrar(-"hola")\n')

    def test_textos_y_comparaciones(self):
        self.comparar(
            'mostrar("ab" + "cd", "b" < "c", "a" == "a", "x" != "y", 2 >= 2, 3 <= 2)\n'
            'mostrar("Hola"+"!", verdadero, falso, nada)\n'
        )

    def test_logica_y_cortocircuito(self):
        self.comparar(
            'funcion marcar(v)\n  mostrar("evaluado", v)\n  devolver v\nfin\n'
            'mostrar(falso y marcar(1), verdadero o marcar(2), verdadero y marcar(3))\n'
            'mostrar(no nada, no 0, no "", no [1])\n'
        )

    def test_igualdad_no_mezcla_logicos_y_numeros(self):
        self.comparar(
            "mostrar(verdadero == 1, falso == 0, 1 == 1.0, [verdadero] == [1], [1, 2] == [1, 2])\n"
            'mostrar({"a": 1} == {"a": 1}, {"a": 1} == {"a": 2}, nada == nada, "1" == 1)\n'
        )

    # --- Listas, diccionarios y textos ------------------------------------

    def test_listas_y_diccionarios(self):
        self.comparar(
            'variable l = [1, "dos", verdadero, nada, [3]]\n'
            'variable d = {"a": 1, 2: [4], "c": {"x": nada}}\n'
            "mostrar(l, d, l[1], d[2], d[\"c\"][\"x\"])\n"
            "l[0] = 10\nd[\"a\"] = 99\nmostrar(l, d, longitud(l), longitud(d))\n"
        )

    def test_indice_fuera_de_rango(self):
        self.comparar("variable l = [1]\nmostrar(l[3])\n")

    def test_indice_negativo_y_no_entero(self):
        self.comparar('variable l = [1, 2]\nmostrar(l[-1])\n')
        self.comparar('variable l = [1, 2]\nmostrar(l[1.5])\n')

    def test_clave_inexistente(self):
        self.comparar('variable d = {"a": 1}\nmostrar(d["b"])\n')

    def test_clave_invalida(self):
        self.comparar("variable d = {verdadero: 1}\n")

    def test_asignacion_indice_invalida(self):
        self.comparar('variable t = "abc"\nt[0] = "x"\n')

    def test_orden_mezcla_de_tipos(self):
        self.comparar('variable l = [1, "a"]\nl.ordenar()\n')

    def test_metodos_de_texto(self):
        self.comparar(
            'variable s = "  Hola Mundo  "\n'
            'mostrar(s.recortar(), s.recortar().mayusculas(), s.minusculas())\n'
            'mostrar("a,b,,c".dividir(","), "aaa".reemplazar("a", "b"))\n'
            'mostrar("hola".empieza_con("ho"), "hola".termina_con("la"), "hola".contiene("ol"))\n'
        )

    def test_metodos_de_lista_y_diccionario(self):
        self.comparar(
            'variable l = [3, 1, 2]\nl.agregar(0)\nl.ordenar()\nl.invertir()\n'
            'mostrar(l, l.contiene(2), l.unir(" - "), l.copiar())\n'
            'l.quitar(3)\nmostrar(l)\n'
            'variable d = {"k": 1, "j": 2}\n'
            'mostrar(d.claves(), d.valores(), d.contiene("k"), d.copiar())\n'
            'd.quitar("k")\nmostrar(d)\n'
        )

    def test_metodo_inexistente(self):
        self.comparar("variable n = 5\nmostrar(n.largo())\n")

    def test_quitar_valor_inexistente(self):
        self.comparar("variable l = [1]\nl.quitar(9)\n")

    def test_dividir_con_separador_vacio(self):
        self.comparar('mostrar("abc".dividir(""))\n')

    # --- Control de flujo ------------------------------------------------

    def test_mientras_romper_continuar(self):
        self.comparar(
            "variable i = 0\n"
            "mientras verdadero\n"
            "  i = i + 1\n"
            "  si i > 10 romper fin\n"
            "  si i % 2 == 0 continuar fin\n"
            "  mostrar(i)\n"
            "fin\n"
        )

    def test_para_sobre_colecciones(self):
        self.comparar(
            'para cada x en [1, "b", falso]\n  mostrar(x)\nfin\n'
            'para cada c en "hé"\n  mostrar(c)\nfin\n'
            'para cada k en {"a": 1, "b": 2}\n  mostrar(k)\nfin\n'
            "para cada n en rango(3)\n  si n == 1 continuar fin\n  mostrar(n)\nfin\n"
        )

    def test_para_no_recorrible(self):
        self.comparar("para cada x en 5\n  mostrar(x)\nfin\n")

    def test_si_sino_anidados(self):
        self.comparar(
            'variable n = 7\n'
            'si n < 0\n  mostrar("negativo")\nsino\n  si n == 0\n    mostrar("cero")\n'
            '  sino\n    mostrar("positivo")\n  fin\nfin\n'
        )

    def test_romper_dentro_de_intentar(self):
        self.comparar(
            "variable i = 0\n"
            "mientras verdadero\n  intentar\n    i = i + 1\n    si i == 3 romper fin\n"
            "  capturar e\n    mostrar(e)\n  fin\nfin\nmostrar(i)\n"
        )

    # --- Funciones y ámbitos ---------------------------------------------

    def test_recursion(self):
        self.comparar(
            "funcion fib(n)\n  si n < 2 devolver n fin\n"
            "  devolver fib(n - 1) + fib(n - 2)\nfin\n"
            "mostrar(fib(15))\n"
        )

    def test_cierres_y_contadores(self):
        self.comparar(
            "funcion crear()\n  variable n = 0\n"
            "  funcion sumar()\n    n = n + 1\n    devolver n\n  fin\n  devolver sumar\nfin\n"
            "variable a = crear()\nvariable b = crear()\n"
            "mostrar(a(), a(), b(), a())\n"
        )

    def test_funcion_usa_global_definido_despues(self):
        self.comparar(
            "funcion saludo()\n  devolver mensaje + \"!\"\nfin\n"
            'variable mensaje = "hola"\n'
            "mostrar(saludo())\n"
        )

    def test_variable_usada_antes_de_declararla(self):
        self.comparar("mostrar(x)\nvariable x = 1\n")

    def test_sombreado_en_bloque(self):
        self.comparar(
            "variable x = 1\n"
            "si verdadero\n"
            "  variable x = x + 10\n"
            "  mostrar(x)\n"
            "fin\n"
            "mostrar(x)\n"
        )

    def test_asignacion_antes_de_declarar_en_bloque(self):
        self.comparar(
            "variable x = 1\n"
            "si verdadero\n"
            "  x = 2\n"
            "  variable x = 3\n"
            "  mostrar(x)\n"
            "fin\n"
            "mostrar(x)\n"
        )

    def test_asignar_variable_inexistente(self):
        self.comparar("y = 3\n")

    def test_argumentos_incorrectos(self):
        self.comparar("funcion f(a, b)\n  devolver a\nfin\nmostrar(f(1))\n")

    def test_funcion_sin_devolver_da_nada(self):
        self.comparar("funcion f()\n  variable x = 1\nfin\nvariable r = f()\nmostrar(r, tipo(r))\n")

    def test_pila_de_llamadas_en_error(self):
        self.comparar(
            "funcion interna(x)\n  devolver x / 0\nfin\n"
            "funcion externa(x)\n  devolver interna(x)\nfin\n"
            "mostrar(externa(4))\n"
        )

    def test_profundidad_maxima(self):
        self.comparar("funcion f(n)\n  devolver f(n + 1)\nfin\nf(0)\n")

    def test_funcion_como_valor(self):
        self.comparar("funcion f()\nfin\nmostrar(f, mostrar)\n")

    # --- Errores y excepciones -----------------------------------------

    def test_lanzar_sin_capturar(self):
        self.comparar('funcion validar(n)\n  si n < 0 lanzar "negativo" fin\nfin\nvalidar(-1)\n')

    def test_intentar_capturar(self):
        self.comparar(
            "intentar\n  variable x = 1 / 0\ncapturar e\n  mostrar(\"error:\", e)\nfin\n"
            "intentar\n  lanzar 42\ncapturar e\n  mostrar(e)\nfin\n"
        )

    def test_error_con_linea_de_sentencia(self):
        self.comparar(
            "variable a = 1\n"
            "variable b = numero(\"x\")\n"
        )

    # --- Integradas --------------------------------------------------------

    def test_integradas(self):
        self.comparar(
            'mostrar(tipo(1), tipo(1.5), tipo("a"), tipo(verdadero), tipo(nada), tipo([]), tipo({}))\n'
            'mostrar(longitud("hola"), longitud([1, 2]), longitud({"a": 1}))\n'
            'mostrar(rango(3), rango(2, 5), rango(5, 2))\n'
            'variable l = []\nagregar(l, 4)\nmostrar(l, texto(2.0), texto([1, "x"]))\n'
            'mostrar(numero("42"), numero(" 3,5 "), numero("-7"), numero("1,000"))\n'
        )

    def test_numero_invalido(self):
        self.comparar('mostrar(numero("doce"))\n')

    def test_tipo_invalido_en_rango(self):
        self.comparar('mostrar(rango("3"))\n')

    def test_longitud_sin_longitud(self):
        self.comparar("mostrar(longitud(5))\n")

    def test_agregar_a_no_lista(self):
        self.comparar('agregar("x", 1)\n')

    def test_numero_de_argumentos_en_integrada(self):
        self.comparar("mostrar(tipo(1, 2))\n")

    def test_limite_de_rango(self):
        self.comparar("variable r = rango(2000000)\n")

    def test_texto_de_numeros_con_decimales(self):
        self.comparar("mostrar(1 / 3, 2 / 3 * 3, 1.0 / 4, 7.25, 0.001 * 0.001)\n")

    # --- Entrada -------------------------------------------------------

    def test_entrada_numeros_hasta_nada(self):
        self.comparar(
            "variable suma = 0\n"
            "mientras verdadero\n"
            "  variable linea = entrada(\"> \")\n"
            "  si linea == nada romper fin\n"
            "  suma = suma + numero(linea)\n"
            "fin\n"
            "mostrar(\"total:\", suma)\n",
            entrada="1\n2,5\n3\n",
        )

    def test_entrada_sin_datos(self):
        self.comparar('mostrar(entrada())\n', entrada="")

    def test_entrada_sin_salto_final(self):
        self.comparar('mostrar(entrada("pregunta: "))\n', entrada="sin salto")

    # --- Módulos -------------------------------------------------------

    def test_importar_relativo(self):
        self.comparar(
            'importar "lib/calc.vb"\nmostrar(doble(4), tope)\n',
            archivos={
                "lib/calc.vb": (
                    "variable tope = 10\n"
                    "funcion doble(n)\n  devolver n * 2\nfin\n"
                    "importar \"base.vb\"\n"
                ),
                "lib/base.vb": "variable base = 1\n",
            },
        )

    def test_importar_archivo_inexistente(self):
        self.comparar('importar "no_existe.vb"\n')

    def test_importar_con_error_de_sintaxis(self):
        self.comparar(
            'importar "malo.vb"\n',
            archivos={"malo.vb": "variable x = \n"},
        )

    def test_error_dentro_de_modulo(self):
        self.comparar(
            'importar "m.vb"\nmostrar(f())\n',
            archivos={"m.vb": "funcion f()\n  devolver 1 / 0\nfin\n"},
        )

    def test_modulo_que_usa_variable_principal(self):
        self.comparar(
            'variable nombre = "principal"\nimportar "m.vb"\n',
            archivos={"m.vb": 'mostrar("desde módulo:", nombre)\n'},
        )

    def test_importar_dos_veces(self):
        self.comparar(
            'importar "m.vb"\nimportar "m.vb"\nmostrar(contador)\n',
            archivos={"m.vb": "variable contador = 1\nmostrar(\"carga\")\n"},
        )

    def test_importacion_circular_usa_el_intérprete(self):
        # El compilador no traduce ciclos de importación: avisa y el intérprete da el error.
        with tempfile.TemporaryDirectory() as carpeta:
            directorio = Path(carpeta)
            (directorio / "a.vb").write_text('importar "b.vb"\n', encoding="utf-8")
            (directorio / "b.vb").write_text('importar "a.vb"\n', encoding="utf-8")
            (directorio / "programa.vb").write_text('importar "a.vb"\n', encoding="utf-8")
            resultado = subprocess.run(
                [sys.executable, "-m", "verba", str(directorio / "programa.vb"), "--motor", "js"],
                cwd=str(RAIZ),
                capture_output=True,
            )
        self.assertEqual(resultado.returncode, 1)
        self.assertIn("aviso: el compilador no soporta importaciones circulares", resultado.stderr.decode())
        self.assertIn("importación circular de 'a.vb'", resultado.stderr.decode())

    def test_sombreado_dentro_de_funcion(self):
        self.comparar(
            "variable x = 1\n"
            "funcion f()\n  mostrar(x)\n  variable x = 5\n  mostrar(x)\nfin\n"
            "f()\nmostrar(x)\n"
        )

    def test_cierres_capturan_cada_iteracion(self):
        self.comparar(
            "variable fs = []\n"
            "para cada i en rango(3)\n"
            "  funcion mostrar_i()\n    devolver i\n  fin\n"
            "  fs.agregar(mostrar_i)\n"
            "fin\n"
            "para cada g en fs\n  mostrar(g())\nfin\n"
        )

    def test_variable_de_bloque_no_sale_del_bloque(self):
        self.comparar("si verdadero\n  variable q = 1\nfin\nmostrar(q)\n")

    def test_asignar_no_declarado_dentro_de_funcion(self):
        self.comparar("funcion f()\n  zeta = 1\nfin\nf()\n")

    def test_importar_dentro_de_funcion(self):
        self.comparar(
            "funcion cargar()\n  importar \"m.vb\"\n  devolver valor\nfin\n"
            "mostrar(cargar())\nmostrar(cargar())\n",
            archivos={"m.vb": "variable valor = 7\n"},
        )

    def test_clave_entera_y_decimal_son_la_misma(self):
        self.comparar('variable d = {1: "a", 1.0: "b"}\nmostrar(d, longitud(d))\n')

    def test_longitud_e_indice_con_emoji(self):
        self.comparar('mostrar(longitud("😀x"), "😀x"[1], "😀x"[0])\n')

    def test_texto_con_acentos_y_escapes(self):
        self.comparar('mostrar("ñandú\\tá\\n", longitud("ñandú"))\n')

    def test_importacion_con_ruta_calculada_usa_el_intérprete(self):
        with tempfile.TemporaryDirectory() as carpeta:
            directorio = Path(carpeta)
            (directorio / "m.vb").write_text("variable v = 3\n", encoding="utf-8")
            (directorio / "programa.vb").write_text('importar "m" + ".vb"\nmostrar(1)\n', encoding="utf-8")
            resultado = subprocess.run(
                [sys.executable, "-m", "verba", str(directorio / "programa.vb"), "--motor", "js"],
                cwd=str(RAIZ),
                capture_output=True,
            )
        # El intérprete ejecuta el programa completo tras el aviso.
        self.assertEqual(resultado.stdout.decode(), "1\n")
        self.assertEqual(resultado.returncode, 0)
        self.assertIn("aviso: el compilador no soporta", resultado.stderr.decode())

    # --- Otro idioma ---------------------------------------------------------

    def test_idioma_ingles(self):
        self.comparar(
            "var x = 3\nfunction doble(n)\n  return n * 2\nend\nprint(doble(x), doble)\n",
            idioma="en",
        )

    # --- Enteros de 64 bits ----------------------------------------------

    def test_enteros_en_los_limites(self):
        self.comparar("mostrar(9223372036854775807, -9223372036854775807 - 1, 4294967296 * 2147483647)\n")

    def test_desbordamiento_al_sumar(self):
        self.comparar("mostrar(9223372036854775807 + 1)\n")

    def test_desbordamiento_al_restar(self):
        self.comparar("mostrar(-9223372036854775807 - 2)\n")

    def test_desbordamiento_al_multiplicar(self):
        self.comparar("mostrar(4294967296 * 4294967296)\n")

    def test_desbordamiento_al_negar(self):
        self.comparar("variable m = -9223372036854775807 - 1\nmostrar(-m)\n")

    def test_desbordamiento_al_dividir_el_minimo(self):
        self.comparar("mostrar((-9223372036854775807 - 1) / -1)\n")

    def test_literal_fuera_de_rango(self):
        self.comparar("mostrar(9223372036854775808)\n")

    def test_entero_grande_con_decimal_no_desborda(self):
        self.comparar("mostrar(9223372036854775807 * 1.0, 9223372036854775806 / 2)\n")

    def test_numero_fuera_de_rango(self):
        self.comparar('mostrar(numero("9223372036854775808"))\n')

    def test_indice_decimal_da_error(self):
        self.comparar("variable l = [1, 2]\nmostrar(l[1.0])\n")

    def test_rango_decimal_da_error(self):
        self.comparar("mostrar(rango(2.0))\n")

    def test_decimal_demasiado_grande_es_infinito(self):
        self.comparar("mostrar(" + "9" * 400 + ".0)\n")

    def test_ordenar_mezcla_enteros_y_decimales(self):
        self.comparar("variable l = [3, 1.5, 2, 2.0]\nl.ordenar()\nmostrar(l)\n")


if __name__ == "__main__":
    unittest.main()
