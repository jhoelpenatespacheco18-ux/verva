# Guía de Verba

Verba es un lenguaje de programación con palabras clave en español. Las palabras clave se pueden cambiar por las de otro idioma (en el proyecto viene el inglés como ejemplo).

Esta guía describe la versión 0.1.0.

## 1. Ejecutar programas

```bash
python -m verba programa.vb                     # ejecuta un archivo
python -m verba --idioma en programa.vb         # usa las palabras clave en inglés
python -m verba --max-pasos 100000 programa.vb  # detiene el programa tras 100 000 pasos
python -m verba                                 # consola interactiva
```

En la consola puedes escribir bloques de varias líneas: la consola espera hasta que los cierres con `fin`. Las expresiones sueltas muestran su valor.

Los errores muestran el archivo, la línea y la pila de llamadas:

```
programa.vb, línea 8: la variable 'total' no está definida
  en 'principal', llamada en la línea 11
```

## 2. Sintaxis básica

- Los comentarios empiezan con `#` y llegan hasta el final de la línea.
- Los bloques se cierran con `fin`. No hay sangría significativa.
- Las palabras clave se aceptan con o sin tildes, y en cualquier mayúscula: `función`, `funcion` y `FUNCION` son lo mismo.
- Las sentencias pueden ir en líneas separadas.

```
# Un programa completo
variable saludo = "Hola"
mostrar(saludo, "mundo")
```

## 3. Tipos de datos

| Tipo | Ejemplos | Notas |
|---|---|---|
| número | `42`, `3.14`, `-7` | Enteros de 64 bits (de -9 223 372 036 854 775 808 a 9 223 372 036 854 775 807) y decimales. El mínimo no se escribe como literal, porque el signo es un operador: usa `-9223372036854775807 - 1`. |
| texto | `"hola"`, `'hola'` | Escapes: `\n`, `\t`, `\\`, `\"`, `\'`. |
| lógico | `verdadero`, `falso` | |
| nada | `nada` | Ausencia de valor. |
| lista | `[1, "dos", verdadero]` | Se indexa desde 0. |
| diccionario | `{"nombre": "Ana", "edad": 21}` | Las claves son texto o número. |
| función | `funcion ... fin` | Se pueden guardar en variables y pasar como valores. |

Para saber el tipo de un valor usa `tipo(valor)`, que devuelve el nombre en el idioma actual: `número`, `texto`, `lógico`, `lista`, `diccionario`, `función` o `nada`.

## 4. Variables

```
variable precio = 25
precio = precio * 2       # reasignar: la variable debe existir antes
```

`variable` crea la variable en el ámbito actual. Asignar a una variable que no existe da error.

## 5. Operadores

| Operador | Uso |
|---|---|
| `+ - * / %` | Aritméticos. `/` da un entero si la división es exacta, y un decimal si no. Si un resultado entero sale del rango de 64 bits, el programa se detiene con un error. |
| `== != < <= > >=` | Comparación. `verdadero` nunca es igual a `1`. |
| `y`, `o`, `no` | Lógicos. Siempre dan `verdadero` o `falso`. |
| `-x` | Negativo (solo para números). |
| `a + b` con textos | Concatena. |
| `a + b` con listas | Concatena y devuelve una lista nueva. |
| `x[i]` | Accede a un elemento de una lista, de un texto o de un diccionario. |
| `obj.metodo(...)` | Llama a un método (ver sección 9). |

Un número y un texto no se suman directamente: usa `texto(5)` para convertir el número, o `numero("5")` para convertir al revés.

Valores falsos: `falso`, `nada`, `0`, texto vacío, lista vacía y diccionario vacío. Todo lo demás es verdadero.

## 6. Control de flujo

```
si edad >= 18
  mostrar("adulto")
sino
  mostrar("menor")
fin

variable i = 0
mientras i < 3
  mostrar(i)
  i = i + 1
fin

para cada n en rango(5)     # también recorre listas, textos y claves de diccionarios
  si n == 2
    continuar
  fin
  si n == 4
    romper
  fin
  mostrar(n)
fin
```

`romper` sale del ciclo y `continuar` pasa a la siguiente vuelta. Solo se pueden usar dentro de un ciclo.

Para encadenar condiciones, anida los `si` o usa `y` / `o`. No existe `sino si`.

## 7. Funciones

```
funcion cuadrado(x)
  devolver x * x
fin

mostrar(cuadrado(4))     # 16
```

- Una función sin `devolver` devuelve `nada`.
- `devolver` solo puede usarse dentro de una función.
- Las funciones pueden ser recursivas. Hay un límite de 200 llamadas anidadas.
- Las funciones recuerdan las variables del lugar donde se definieron (son clausuras):

```
funcion crear_contador()
  variable cuenta = 0
  funcion siguiente()
    cuenta = cuenta + 1
    devolver cuenta
  fin
  devolver siguiente
fin

variable contar = crear_contador()
mostrar(contar(), contar())   # 1 2
```

## 8. Errores

```
intentar
  variable n = numero(entrada("Número: "))
  mostrar(100 / n)
capturar error
  mostrar("Algo salió mal:", error)
fin
```

- `lanzar valor` crea un error. Lo que recibe `capturar` es el texto del error.
- Los errores internos (variable no definida, división entre cero, índice fuera de rango, etc.) también se pueden capturar.
- Si un error no se captura, el programa termina con el mensaje, la línea, el archivo y la pila de llamadas.

## 9. Métodos

Los métodos se llaman con punto. Las versiones en inglés están en `verba/palabras/en.json`.

**Texto**

| Método | Hace |
|---|---|
| `mayusculas()` | Pasa a mayúsculas. |
| `minusculas()` | Pasa a minúsculas. |
| `recortar()` | Quita espacios al inicio y al final. |
| `dividir(sep)` | Devuelve una lista con las partes. El separador no puede ser texto vacío. |
| `reemplazar(antes, despues)` | Reemplaza todas las apariciones. |
| `empieza_con(t)` / `termina_con(t)` | Verifica el inicio o el final. |
| `contiene(t)` | Verifica si aparece el texto. |

**Listas**

| Método | Hace |
|---|---|
| `agregar(valor)` | Añade un valor al final. |
| `unir(sep)` | Une los elementos en un texto. |
| `ordenar()` | Ordena. Solo listas de números o solo listas de textos. |
| `invertir()` | Invierte el orden. |
| `quitar(valor)` | Quita la primera aparición. Da error si no existe. |
| `contiene(valor)` | Verifica si el valor está. |
| `copiar()` | Devuelve una copia independiente. |

**Diccionarios**

| Método | Hace |
|---|---|
| `claves()` / `valores()` | Devuelve las claves o los valores como lista. |
| `contiene(clave)` | Verifica si la clave existe. |
| `quitar(clave)` | Elimina la clave. Da error si no existe. |
| `copiar()` | Devuelve una copia independiente. |

Ejemplo:

```
variable frase = "  hola mundo  "
mostrar(frase.recortar().mayusculas())       # HOLA MUNDO
variable partes = "a,b,c".dividir(",")
mostrar(partes.unir(" | "))                  # a | b | c
```

## 10. Funciones integradas

| Función | Hace |
|---|---|
| `mostrar(a, b, ...)` | Muestra los valores separados por espacios. |
| `entrada(indicacion)` | Muestra la indicación y lee una línea. Si ya no hay datos, devuelve `nada`. |
| `numero(texto)` | Convierte texto en número. Acepta coma decimal (`"3,5"`) y espacios alrededor. Rechaza `"1_000"`, `"nan"` y textos vacíos. |
| `texto(valor)` | Convierte cualquier valor en texto. |
| `longitud(valor)` | Cantidad de caracteres, elementos o claves. |
| `tipo(valor)` | Nombre del tipo en el idioma actual. |
| `agregar(lista, valor)` | Igual que el método `lista.agregar(valor)`. |
| `rango(fin)` o `rango(inicio, fin)` | Lista de enteros desde `inicio` (0 por defecto) hasta `fin` sin incluirlo. Máximo 1 000 000 de elementos. |

Ejemplo:

```
variable nombre = entrada("¿Cómo te llamas? ")
variable edad = numero(entrada("¿Cuántos años tienes? "))
mostrar("Hola " + nombre + ", el año que viene tendrás " + texto(edad + 1))
```

Para ver un programa completo, abre `ejemplos/calculadora.vb`.

## 11. Varios archivos

```
importar "utiles.vb"          # ruta relativa al archivo que importa
importar "lib/matematicas.vb"
```

- Las definiciones del archivo importado (variables y funciones) pasan al ámbito donde se importó.
- Un archivo importado varias veces se ejecuta una sola vez.
- Las importaciones circulares dan error.
- Las rutas se resuelven respecto a la carpeta del archivo que contiene la sentencia `importar`.

## 12. Idiomas

Las palabras clave, los nombres de las funciones integradas, los métodos, los tipos y los mensajes de error están en archivos JSON dentro de `verba/palabras/`. Para crear un idioma nuevo:

1. Copia `es.json` con el nombre del código del idioma, por ejemplo `fr.json`.
2. Traduce los valores, pero **no cambies las claves** (como `"SI"` o `"MOSTRAR"`).
3. Cambia el campo `"codigo"` y `"nombre"`.
4. Ejecuta con `python -m verba --idioma fr programa.vb`.

Las pruebas verifican que todos los idiomas tengan las mismas claves.

### Traducir un programa

Con `--traducir` se imprime el mismo programa escrito en otro idioma. El idioma de origen es el de `--idioma` (español por defecto):

```
python -m verba programa.vb --traducir en > programa_en.vb
python -m verba programa_en.vb --idioma en --traducir es
```

La traducción cambia las palabras clave, las funciones integradas y los métodos. Los comentarios, los números, la indentación y **el texto entre comillas no cambian**. Si un texto del programa funciona como orden (por ejemplo, `si linea == "fin"`), sigue siendo el mismo texto en el otro idioma: tendrás que cambiarlo a mano.

Si un nombre del programa coincide con una palabra del idioma de destino, la traducción se detiene con un error. Por ejemplo, `variable print = 1` no se puede traducir a inglés, porque `print` es la función de mostrar en inglés. Renombra la variable antes de traducir.

### Ver el JavaScript generado

Con `--mostrar-js` se imprime el código JavaScript que genera el compilador, sin ejecutarlo:

```
python -m verba programa.vb --mostrar-js
```

## 13. Motores de ejecución

Verba tiene tres motores que dan el mismo resultado (el motor `c` solo cubre un subconjunto del lenguaje, descrito abajo):

| Motor | Cómo funciona |
|---|---|
| `auto` (por defecto) | Compila el programa a JavaScript y lo ejecuta con Node.js. Si Node.js no está instalado, o si el programa usa algo que el compilador no traduce, usa el intérprete. |
| `js` | Igual que `auto`, pero avisa en la salida de errores cuando pasa al intérprete. |
| `interprete` | Recorre el árbol de sintaxis en Python. Es más lento, pero es el motor de referencia. |
| `c` | Compila a C con gcc o clang y la biblioteca Boehm GC (libgc). Cubre solo un subconjunto del lenguaje: si el programa usa algo fuera de él, pasa a JavaScript y avisa. Hay que pedirlo con `--motor c`; `auto` todavía no lo elige. |

```
python -m verba programa.vb                 # auto
python -m verba programa.vb --motor interprete
python -m verba programa.vb --motor c
```

- `--max-pasos` siempre usa el intérprete, porque el compilador no cuenta pasos.
- La consola interactiva usa el intérprete.
- El compilador usa Node.js para ejecutar el código. Node.js debe estar en el `PATH`.
- El motor `c` necesita gcc o clang y la biblioteca libgc. En Ubuntu o Debian se instala con `sudo apt install libgc-dev`. Si falta alguna de las dos cosas, avisa y usa JavaScript.
- Los programas compilados a C se guardan en `~/.cache/verba/c` (o en `$XDG_CACHE_HOME/verba/c`). La clave depende del contenido del programa, así que un archivo que no cambia se compila una sola vez.

**Cómo se compila:** cada variable de Verba se convierte en una variable de JavaScript, y V8 (el motor de Node.js) la compila a código máquina mientras el programa corre. Los nombres se resuelven al compilar, así que V8 puede tratarlos como registros.

**Rendimiento aproximado** (en un equipo de pruebas; el compilador incluye el arranque de Node.js):

| Programa | Intérprete | JavaScript (`js`) | C (`c`) | CPython |
|---|---|---|---|---|
| `fib(30)`: 2,7 millones de llamadas | unos 11 s | unos 0,16 s | unos 0,08 s | unos 0,10 s |
| Bucle de 10 millones de iteraciones con `si` | unos 42 s | unos 0,62 s | unos 0,18 s | unos 1,1 s |

Son tiempos del programa completo, con el arranque de Python incluido (el mejor de tres ejecuciones, salvo el intérprete). Con `--motor c` la primera ejecución de cada programa tarda unos 0,2 s más, porque compila; las siguientes usan la caché. El arranque de Python y Node.js suma unos 60 a 70 ms. Para scripts muy pequeños, el intérprete puede ser igual de rápido.

Desde la versión 0.3.0, el compilador de JavaScript representa los enteros como BigInt, para que den exactamente lo mismo que el intérprete dentro de los 64 bits. Eso lo hace de 2 a 3 veces más lento con enteros que la versión 0.2.0 (el bucle pasó de unos 0,17 s a unos 0,56 s en ejecución interna). Los decimales siguen siendo números normales de JavaScript.

**El motor C** traduce el programa a C y lo compila con `-O2`. Los enteros son de 64 bits nativos con comprobación de desbordamiento, y los decimales son de doble precisión. Cubre:

- números, variables, `si`/`sino`, `mientras`, `para cada` sobre rangos y listas, `romper` y `continuar`;
- funciones definidas en el nivel principal, con recursión;
- listas, `agregar`, `longitud`, `rango`, `mostrar` y la asignación por índice.

Lo que queda fuera pasa a JavaScript con un aviso: textos, diccionarios, `intentar`, `importar`, los métodos distintos de `agregar`, las funciones integradas usadas como valor y las funciones definidas dentro de bloques o de otras funciones.

**Diferencias conocidas entre los motores:**

- **Textos con emojis:** `longitud` e `índice` cuentan caracteres en ambos motores. Pero comparar con `<` textos que tienen caracteres fuera del plano básico puede dar un orden distinto.
- **Importaciones especiales:** las importaciones circulares y las que usan una ruta calculada (por ejemplo `importar "m" + ".vb"`) no se compilan; el programa pasa al intérprete.

## 14. Límites y limitaciones conocidas

- **Sin clases ni objetos.** Solo hay métodos integrados.
- **Sin índices negativos:** `lista[-1]` da error.
- **Sin `sino si`:** usa `si` anidados.
- **Sin manejo de archivos** más allá de `importar`.
- **Sin control de acceso:** un programa puede leer lo que el usuario escriba y ejecutar archivos importados con el mismo nivel de permisos que tú.
- **Sin depurador ni formateador** todavía.
- **Las pruebas** cubren la semántica básica, los errores, las importaciones, la paridad entre los dos motores y un generador aleatorio de programas que verifica que nunca aparezcan errores internos.
