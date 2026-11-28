# Verba

Lenguaje de programación con palabras clave en español (y en inglés, como ejemplo de cómo agregar otro idioma). Está escrito en Python. Los programas se compilan a JavaScript y se ejecutan con Node.js (si está instalado), o con un intérprete propio. Con `--motor c` pueden compilarse a C, para un subconjunto del lenguaje.

Documentación completa del lenguaje, incluidos los motores de ejecución y sus diferencias: [docs/guia.md](docs/guia.md).

## Uso

```bash
python -m verba ejemplos/hola.vb                # ejecuta un archivo (compilado si hay Node.js)
python -m verba ejemplos/hola.vb --motor interprete  # fuerza el intérprete
python -m verba ejemplos/hola.vb --motor c      # compila a C (requiere gcc o clang, y libgc)
python -m verba ejemplos/fibonacci.vb
python -m verba --idioma en archivo.vb          # usa las palabras clave en inglés
python -m verba                                 # consola interactiva
python -m unittest discover -s tests            # pruebas
```

## Sintaxis básica

```
variable nombre = "Ana"
si edad >= 18
  mostrar("adulto")
sino
  mostrar("menor")
fin

mientras verdadero
  romper
fin

para cada n en rango(3)
  mostrar(n)
fin

funcion saludar(persona)
  devolver "Hola, " + persona
fin

variable datos = {"clave": [1, 2, 3]}
intentar
  lanzar "algo salió mal"
capturar error
  mostrar(error)
fin
```

Los bloques se cierran con `fin`. Los comentarios empiezan con `#`.

## Entrada del usuario

```
variable nombre = entrada("¿Cómo te llamas? ")
variable edad = numero(entrada("¿Cuántos años tienes? "))
mostrar("Hola", nombre, "- el año que viene tendrás", edad + 1)
```

- `entrada(indicacion)` lee una línea. Si ya no hay más datos (Ctrl+D o fin de un archivo redirigido), devuelve `nada`.
- `numero(texto)` convierte el texto en número. Acepta coma decimal (`"3,5"`), así que `"1,000"` se lee como `1.0`. Si el texto no es un número, lanza un error que puedes capturar con `intentar`.

## Agregar un idioma

Copia `verba/palabras/es.json`, traduce los valores y cambia el campo `"codigo"`. Las claves internas no se modifican. Luego ejecuta `python -m verba --idioma tu_codigo`.
