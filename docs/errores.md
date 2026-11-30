# Catálogo de errores

Cada error de esta lista tiene un programa de ejemplo en `ejemplos/errores/`. Las pruebas en `tests/test_catalogo_errores.py` comprueban que el mensaje y la línea sean los que aquí aparecen.

Para ver un error, ejecuta el ejemplo:

```
python -m verba ejemplos/errores/division_cero.vb
```

## variable_no_definida

**Mensaje:** `la variable 'nombre' no está definida`

**Pista:** declárala con `variable nombre = ...` antes de usarla, y revisa que el nombre esté escrito igual en todos lados.

**Ejemplo:** `ejemplos/errores/variable_no_definida.vb`

## division_cero

**Mensaje:** `división entre cero`

**Pista:** antes de dividir, comprueba que el divisor no sea cero, por ejemplo con `si divisor == 0`.

**Ejemplo:** `ejemplos/errores/division_cero.vb`

## operacion_invalida

**Mensaje:** `no se puede usar '+' entre un valor de tipo texto y otro de tipo número`

**Pista:** revisa el tipo de cada lado del operador. Para unir un texto con un número, convierte el número con `texto(...)`, por ejemplo `"edad: " + texto(5)`.

**Ejemplo:** `ejemplos/errores/operacion_invalida.vb`

## indice_fuera

**Mensaje:** `el índice 5 está fuera de rango`

**Pista:** los índices empiezan en 0 y el último es `longitud(lista) - 1`. Los índices negativos no existen.

**Ejemplo:** `ejemplos/errores/indice_fuera.vb`

## no_llamable

**Mensaje:** `no se puede llamar a un valor de tipo número`

**Pista:** solo las funciones se llaman con paréntesis. Revisa si el nombre es una función o si pusiste paréntesis de más.

**Ejemplo:** `ejemplos/errores/no_llamable.vb`

## argumentos

**Mensaje:** `se esperaban 2 argumentos y llegaron 3`

**Pista:** compara cuántos valores pasas a la función con cuántos aparecen en su definición `funcion nombre(...)`.

**Ejemplo:** `ejemplos/errores/argumentos.vb`

## cadena_sin_cerrar

**Mensaje:** `cadena de texto sin cerrar`

**Pista:** cierra el texto con la misma comilla con que lo abriste. Un texto no puede cruzar a otra línea.

**Ejemplo:** `ejemplos/errores/cadena_sin_cerrar.vb`

## fin_inesperado

**Mensaje:** `el código terminó antes de cerrar un bloque; falta 'fin'`

**Pista:** cada `si`, `mientras`, `para` y `funcion` necesita su `fin`. Revisa que cada bloque tenga uno.

**Ejemplo:** `ejemplos/errores/fin_inesperado.vb`

## fuera_de_ciclo

**Mensaje:** `'romper' solo puede usarse dentro de un ciclo`

**Pista:** `romper` y `continuar` solo sirven dentro de `mientras` o `para`.

**Ejemplo:** `ejemplos/errores/fuera_de_ciclo.vb`

## no_tiene_metodo

**Mensaje:** `un valor de tipo número no tiene el método 'mayusculas'`

**Pista:** los métodos como `mayusculas()` funcionan con textos, no con números. Revisa el tipo del valor antes de llamar al método.

**Ejemplo:** `ejemplos/errores/no_tiene_metodo.vb`
