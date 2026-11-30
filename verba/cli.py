"""Línea de comandos: ejecuta archivos .vb o abre una consola interactiva."""
import argparse
import sys
from pathlib import Path

from . import Interprete, cargar, disponibles, preparar
from .cbackend import CompiladorNoDisponible, compilar_c, ejecutar_c, generar_c
from .compilador import NodeNoDisponible, NoSoportado, compilar_programa, ejecutar_js
from .errores import ErrorVerba
from .traductor import traducir


def _formatear_error(error, idioma):
    ubicacion = []
    if error.archivo:
        ubicacion.append(error.archivo)
    if error.linea is not None:
        ubicacion.append(idioma.mensaje("linea", error.linea))
    encabezado = ", ".join(ubicacion) + ": " + error.mensaje if ubicacion else error.mensaje
    lineas = [encabezado]
    for nombre, linea in error.pila:
        lineas.append("  " + idioma.mensaje("traza", nombre, linea))
    return "\n".join(lineas)


def _aviso(motor, motivo, destino="el intérprete"):
    """Solo avisa cuando el motor se pidió explícitamente; en 'auto' el cambio es silencioso."""
    if motor in ("js", "c"):
        print(f"aviso: {motivo}; se usa {destino}", file=sys.stderr)
    return None


def _ejecutar_con_c(codigo, ruta, idioma):
    """Ejecuta con el backend C. Devuelve None si hay que pasar a JavaScript."""
    try:
        fuente = generar_c(codigo, str(ruta), idioma)
    except ErrorVerba as error:
        if error.archivo is None:
            error.archivo = str(ruta)
        print(_formatear_error(error, idioma), file=sys.stderr)
        return 1
    except NoSoportado as motivo:
        return _aviso("c", f"el backend C no soporta {motivo}", "JavaScript")
    try:
        binario = compilar_c(fuente)
    except CompiladorNoDisponible as motivo:
        return _aviso("c", str(motivo), "JavaScript")
    codigo_salida, error = ejecutar_c(binario)
    if error is not None:
        print(_formatear_error(error, idioma), file=sys.stderr)
    return codigo_salida


def _ejecutar_compilado(codigo, ruta, idioma, motor):
    """Ejecuta con el compilador. Devuelve None si hay que usar el intérprete."""
    if motor == "c":
        codigo_salida = _ejecutar_con_c(codigo, ruta, idioma)
        if codigo_salida is not None:
            return codigo_salida
        motor = "js"
    try:
        codigo_js = compilar_programa(codigo, str(ruta), idioma)
    except ErrorVerba as error:
        if error.archivo is None:
            error.archivo = str(ruta)
        print(_formatear_error(error, idioma), file=sys.stderr)
        return 1
    except NoSoportado as motivo:
        return _aviso(motor, f"el compilador no soporta {motivo}")

    try:
        codigo_salida, error = ejecutar_js(codigo_js)
    except NodeNoDisponible:
        return _aviso(motor, "no se encontró Node.js")
    if error is not None:
        print(_formatear_error(error, idioma), file=sys.stderr)
    return codigo_salida


def _ejecutar_interprete(codigo, ruta, idioma, max_pasos):
    ruta_abs = Path(ruta).resolve()
    interprete = Interprete(
        idioma, directorio=ruta_abs.parent, max_pasos=max_pasos, archivo=str(ruta)
    )
    interprete.en_carga.add(ruta_abs)
    try:
        interprete.ejecutar(preparar(codigo, idioma))
    except ErrorVerba as error:
        if error.archivo is None:
            error.archivo = str(ruta)
        print(_formatear_error(error, idioma), file=sys.stderr)
        return 1
    except RecursionError:
        print(idioma.mensaje("demasiadas_llamadas"), file=sys.stderr)
        return 1
    return 0


def ejecutar_archivo(ruta, idioma, max_pasos=None, motor="auto"):
    ruta_abs = Path(ruta).resolve()
    try:
        codigo = ruta_abs.read_text(encoding="utf-8")
    except OSError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    try:
        if motor != "interprete":
            if max_pasos is not None:
                _aviso(motor, "--max-pasos solo funciona con el intérprete")
            else:
                codigo_salida = _ejecutar_compilado(codigo, ruta, idioma, motor)
                if codigo_salida is not None:
                    return codigo_salida
        return _ejecutar_interprete(codigo, ruta, idioma, max_pasos)
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return 130


def traducir_archivo(ruta, origen, destino):
    """Imprime el programa traducido al idioma destino."""
    try:
        codigo = Path(ruta).read_text(encoding="utf-8")
    except OSError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    try:
        sys.stdout.write(traducir(codigo, origen, destino))
    except ErrorVerba as error:
        error.archivo = str(ruta)
        print(_formatear_error(error, origen), file=sys.stderr)
        return 1
    return 0


def mostrar_js(ruta, idioma):
    """Imprime el JavaScript que genera el compilador, sin ejecutarlo."""
    try:
        codigo = Path(ruta).read_text(encoding="utf-8")
    except OSError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    try:
        print(compilar_programa(codigo, str(ruta), idioma))
    except ErrorVerba as error:
        error.archivo = str(ruta)
        print(_formatear_error(error, idioma), file=sys.stderr)
        return 1
    except NoSoportado as motivo:
        print(f"error: el compilador no soporta {motivo}", file=sys.stderr)
        return 1
    return 0


def consola(idioma):
    interprete = Interprete(idioma)
    print(f"Verba · {idioma.nombre}  (Ctrl+D para salir)")
    pendiente = []

    while True:
        try:
            linea = input("... " if pendiente else ">>> ")
        except EOFError:
            print()
            return 0
        except KeyboardInterrupt:
            print()
            pendiente = []
            continue

        pendiente.append(linea)
        try:
            sentencias = preparar("\n".join(pendiente), idioma)
        except ErrorVerba as error:
            if error.incompleto:
                continue  # Falta cerrar un bloque: seguimos leyendo.
            print(_formatear_error(error, idioma), file=sys.stderr)
            pendiente = []
            continue

        pendiente = []
        try:
            for sentencia in sentencias:
                if sentencia.tipo == "expresion":
                    valor = interprete.evaluar(sentencia.datos[0], interprete.global_)
                    if valor is not None:
                        print(interprete.texto(valor, citar=True))
                else:
                    interprete.ejecutar_sentencia(sentencia, interprete.global_)
        except ErrorVerba as error:
            print(_formatear_error(error, idioma), file=sys.stderr)
        except RecursionError:
            print(idioma.mensaje("demasiadas_llamadas"), file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="verba", description="Ejecuta programas de Verba.")
    parser.add_argument(
        "archivo",
        nargs="?",
        help="archivo .vb a ejecutar; sin archivo se abre la consola interactiva",
    )
    parser.add_argument(
        "--max-pasos",
        type=int,
        default=None,
        help="detiene el programa después de N sentencias o iteraciones (usa el intérprete)",
    )
    parser.add_argument(
        "--idioma",
        default="es",
        help="idioma de las palabras clave (opciones: " + ", ".join(disponibles()) + ")",
    )
    parser.add_argument(
        "--motor",
        choices=["auto", "js", "c", "interprete"],
        default="auto",
        help="auto: compila a JavaScript si Node.js está instalado; c: compila a C con gcc o clang "
        "(usa JavaScript si no es posible); interprete: usa el intérprete",
    )
    parser.add_argument(
        "--traducir",
        metavar="IDIOMA",
        help="imprime el programa traducido al idioma indicado (usa --idioma como origen)",
    )
    parser.add_argument(
        "--mostrar-js",
        action="store_true",
        help="imprime el JavaScript que genera el compilador, sin ejecutarlo",
    )
    args = parser.parse_args(argv)

    try:
        idioma = cargar(args.idioma)
    except ValueError as error:
        parser.error(str(error))

    if args.traducir or args.mostrar_js:
        if not args.archivo:
            parser.error("--traducir y --mostrar-js necesitan un archivo .vb")
    if args.traducir:
        try:
            destino = cargar(args.traducir)
        except ValueError as error:
            parser.error(str(error))
        return traducir_archivo(args.archivo, idioma, destino)
    if args.mostrar_js:
        return mostrar_js(args.archivo, idioma)

    if args.archivo:
        return ejecutar_archivo(args.archivo, idioma, args.max_pasos, args.motor)
    return consola(idioma)
