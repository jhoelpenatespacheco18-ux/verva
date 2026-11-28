// Runtime de Verba para programas compilados a JavaScript.
//
// verba/compilador.py copia este archivo al inicio de cada programa compilado y
// añade después el código del programa. Cada función reproduce lo que hace el
// intérprete (verba/interprete.py) en el mismo caso, incluidos los mensajes.
"use strict";

const fs = require("fs");

const HAY_SUSTITUTOS = /[\uD800-\uDFFF]/;
const PATRON_NUMERO = /^[+-]?[0-9]+(?:[.,][0-9]+)?$/;
const ESPERA = new Int32Array(new SharedArrayBuffer(4));

// Enteros de 64 bits con signo: se representan como BigInt. Los decimales son Number.
const ENTERO_MAX = 9223372036854775807n;
const ENTERO_MIN = -9223372036854775808n;
const COTA_ENTERO = 2 ** 63; // un decimal entero por debajo de esta cota cabe en un entero

let CFG = { palabras: {}, tipos: {}, mensajes: {} };
let LIMITE_LLAMADAS = 200;
let LIMITE_ELEMENTOS = 1000000;
let PROFUNDIDAD = 0;

function configurar(cfg) {
  CFG = cfg;
  LIMITE_LLAMADAS = cfg.limites.llamadas;
  LIMITE_ELEMENTOS = cfg.limites.elementos;
}

// --- Errores -----------------------------------------------------------

class VerbaError {
  constructor(mensaje, linea = null) {
    this.mensaje = mensaje;
    this.linea = linea;
    this.archivo = null;
    this.pila = [];
  }
}

class VbFn {
  constructor(nombre, aridad, fn, archivo, usuario) {
    this.nombre = nombre;
    this.aridad = aridad; // -1 significa que acepta cualquier cantidad de argumentos
    this.fn = fn;
    this.archivo = archivo;
    this.usuario = usuario;
  }
}

function mensaje(clave, ...args) {
  return CFG.mensajes[clave].replace(/\{(\d+)\}/g, (_, i) => String(args[Number(i)]));
}

function fallo(clave, linea, ...args) {
  return new VerbaError(mensaje(clave, ...args), linea);
}

// --- Entrada y salida --------------------------------------------------

let salida = [];
let pendientes = 0;

function esperar(ms) {
  Atomics.wait(ESPERA, 0, 0, ms);
}

function escribirFd(fd, texto) {
  const datos = Buffer.from(texto, "utf8");
  let desde = 0;
  while (desde < datos.length) {
    try {
      desde += fs.writeSync(fd, datos, desde, datos.length - desde);
    } catch (error) {
      if (error.code === "EAGAIN") esperar(2);
      else if (error.code === "EPIPE") return;
      else throw error;
    }
  }
}

function vaciar() {
  if (salida.length > 0) {
    const texto = salida.join("");
    salida = [];
    pendientes = 0;
    escribirFd(1, texto);
  }
}

function escribir(texto) {
  salida.push(texto);
  pendientes += texto.length;
  if (pendientes > 65536) vaciar();
}

let bufferEntrada = Buffer.alloc(0);
let finEntrada = false;

// Lee una línea sin el salto final. Devuelve null cuando ya no hay datos.
function leerLinea() {
  for (;;) {
    const posicion = bufferEntrada.indexOf(10);
    if (posicion >= 0) {
      const linea = bufferEntrada.toString("utf8", 0, posicion);
      bufferEntrada = bufferEntrada.subarray(posicion + 1);
      return linea;
    }
    if (finEntrada) {
      if (bufferEntrada.length === 0) return null;
      const resto = bufferEntrada.toString("utf8");
      bufferEntrada = Buffer.alloc(0);
      return resto;
    }
    const trozo = Buffer.alloc(65536);
    let leidos = 0;
    try {
      leidos = fs.readSync(0, trozo, 0, trozo.length, null);
    } catch (error) {
      if (error.code === "EAGAIN") {
        esperar(5);
        continue;
      }
      if (error.code !== "EOF" && error.code !== "EBADF") throw error;
    }
    if (leidos === 0) finEntrada = true;
    else bufferEntrada = Buffer.concat([bufferEntrada, trozo.subarray(0, leidos)]);
  }
}

// --- Valores -----------------------------------------------------------

// Igual que str() de Python: los enteros sin punto, los decimales con su forma corta.
function fmtNumero(x) {
  if (!Number.isFinite(x)) return Number.isNaN(x) ? "nan" : x > 0 ? "inf" : "-inf";
  if (Number.isInteger(x)) return BigInt(x).toString();
  const [mantisa, expTxt] = x.toExponential().split("e");
  const exponente = Number(expTxt);
  const negativo = mantisa.startsWith("-");
  const digitos = mantisa.replace("-", "").replace(".", "");
  let s;
  if (exponente < -4 || exponente >= 16) {
    const cabeza = digitos.length > 1 ? digitos[0] + "." + digitos.slice(1) : digitos;
    const signo = exponente < 0 ? "-" : "+";
    s = cabeza + "e" + signo + String(Math.abs(exponente)).padStart(2, "0");
  } else if (exponente < 0) {
    s = "0." + "0".repeat(-exponente - 1) + digitos;
  } else {
    s = digitos.slice(0, exponente + 1) + "." + digitos.slice(exponente + 1);
  }
  return (negativo ? "-" : "") + s;
}

function texto(valor, citar = false) {
  if (valor === null || valor === undefined) return CFG.palabras.NADA;
  if (valor === true) return CFG.palabras.VERDADERO;
  if (valor === false) return CFG.palabras.FALSO;
  if (typeof valor === "string") return citar ? '"' + valor + '"' : valor;
  if (typeof valor === "bigint") return valor.toString();
  if (typeof valor === "number") return fmtNumero(valor);
  if (Array.isArray(valor)) return "[" + valor.map((x) => texto(x, true)).join(", ") + "]";
  if (valor instanceof Map) {
    const pares = [];
    for (const [k, v] of valor) pares.push(texto(k, true) + ": " + texto(v, true));
    return "{" + pares.join(", ") + "}";
  }
  return "<" + CFG.tipos.FUNCION + " " + valor.nombre + ">";
}

function tipoNombre(valor) {
  let clave;
  if (valor === null || valor === undefined) clave = "NADA";
  else if (typeof valor === "boolean") clave = "LOGICO";
  else if (typeof valor === "number" || typeof valor === "bigint") clave = "NUMERO";
  else if (typeof valor === "string") clave = "TEXTO";
  else if (Array.isArray(valor)) clave = "LISTA";
  else if (valor instanceof Map) clave = "DICCIONARIO";
  else clave = "FUNCION";
  return CFG.tipos[clave];
}

function verdad(valor) {
  if (valor === null || valor === undefined) return false;
  if (typeof valor === "boolean") return valor;
  if (typeof valor === "string") return valor.length > 0;
  if (typeof valor === "number") return valor !== 0;
  if (typeof valor === "bigint") return valor !== 0n;
  if (Array.isArray(valor)) return valor.length > 0;
  if (valor instanceof Map) return valor.size > 0;
  return true;
}

// Igualdad profunda. Un verdadero nunca es igual a un número, ni siquiera dentro de una lista.
function igual(a, b) {
  if ((typeof a === "boolean") !== (typeof b === "boolean")) return false;
  if (Array.isArray(a)) {
    if (!Array.isArray(b) || a.length !== b.length) return false;
    for (let i = 0; i < a.length; i++) {
      if (!igual(a[i], b[i])) return false;
    }
    return true;
  }
  if (a instanceof Map) {
    if (!(b instanceof Map) || a.size !== b.size) return false;
    for (const [k, v] of a) {
      if (!b.has(k) || !igual(v, b.get(k))) return false;
    }
    return true;
  }
  // 1 y 1.0 son iguales, igual que en Python. Por eso se compara con == entre números.
  if (esNumero(a) && esNumero(b)) return a == b;
  return a === b;
}

function noIgual(a, b) {
  return !igual(a, b);
}

// Las claves de diccionario: 1 y 1.0 deben ser la misma clave. Un decimal entero se
// convierte a BigInt; así Map las trata como iguales.
function clave(valor, linea) {
  if (typeof valor === "string" || typeof valor === "bigint") return valor;
  if (typeof valor === "number") {
    return Number.isInteger(valor) && Math.abs(valor) < COTA_ENTERO ? BigInt(valor) : valor;
  }
  throw fallo("clave_invalida", linea);
}

function longitudTexto(s) {
  return HAY_SUSTITUTOS.test(s) ? Array.from(s).length : s.length;
}

// --- Operadores --------------------------------------------------------

function opInvalida(a, b, op, linea) {
  return fallo("operacion_invalida", linea, tipoNombre(a), tipoNombre(b), op);
}

// Un número de Verba es un entero (BigInt) o un decimal (Number).
function esNumero(x) {
  return typeof x === "bigint" || typeof x === "number";
}

// Pasa un número a decimal. Se usa cuando un entero se combina con un decimal.
function aFlotante(x) {
  return typeof x === "bigint" ? Number(x) : x;
}

// Un resultado entero fuera de 64 bits es un error, no un valor incorrecto en silencio.
function enteroOk(valor, linea) {
  if (valor > ENTERO_MAX || valor < ENTERO_MIN) throw fallo("desbordamiento", linea);
  return valor;
}

function suma(a, b, linea) {
  if (typeof a === "bigint" && typeof b === "bigint") return enteroOk(a + b, linea);
  if (esNumero(a) && esNumero(b)) return aFlotante(a) + aFlotante(b);
  if (typeof a === "string" && typeof b === "string") return a + b;
  if (Array.isArray(a) && Array.isArray(b)) return a.concat(b);
  throw opInvalida(a, b, "+", linea);
}

function resta(a, b, linea) {
  if (typeof a === "bigint" && typeof b === "bigint") return enteroOk(a - b, linea);
  if (esNumero(a) && esNumero(b)) return aFlotante(a) - aFlotante(b);
  throw opInvalida(a, b, "-", linea);
}

function mul(a, b, linea) {
  if (typeof a === "bigint" && typeof b === "bigint") return enteroOk(a * b, linea);
  if (esNumero(a) && esNumero(b)) return aFlotante(a) * aFlotante(b);
  throw opInvalida(a, b, "*", linea);
}

const LIMITE_EXACTO = 9007199254740992n; // 2^53: hasta aquí todo entero cabe en un Number

// Cociente de dos enteros no exacto, redondeado una sola vez, como hace Python.
// Number(a) / Number(b) redondearía dos veces cuando los enteros pasan de 2^53.
function cocienteDecimal(a, b) {
  if (a <= LIMITE_EXACTO && a >= -LIMITE_EXACTO && b <= LIMITE_EXACTO && b >= -LIMITE_EXACTO) {
    return Number(a) / Number(b);
  }
  const negativo = (a < 0n) !== (b < 0n);
  const n = a < 0n ? -a : a;
  const d = b < 0n ? -b : b;
  // Se escala el dividendo hasta que el cociente tenga al menos 55 bits.
  const s = BigInt(Math.max(0, 56 + d.toString(2).length - n.toString(2).length));
  const numerador = n << s;
  const cociente = numerador / d;
  // El bit de resto (sticky) evita que un cociente casi exacto redondee mal.
  const conRestoActivo = (cociente << 1n) | (numerador % d !== 0n ? 1n : 0n);
  const resultado = Number(conRestoActivo) * 2 ** -(Number(s) + 1);
  return negativo ? -resultado : resultado;
}

// Igual que el intérprete: si dos enteros dividen de forma exacta, el resultado es entero;
// si no, es decimal.
function div(a, b, linea) {
  if (!esNumero(a) || !esNumero(b)) throw opInvalida(a, b, "/", linea);
  if (b == 0) throw fallo("division_cero", linea);
  if (typeof a === "bigint" && typeof b === "bigint") {
    if (a % b === 0n) return enteroOk(a / b, linea);
    return cocienteDecimal(a, b);
  }
  return aFlotante(a) / aFlotante(b);
}

// El resultado tiene el signo del divisor, igual que en Python.
function mod(a, b, linea) {
  if (!esNumero(a) || !esNumero(b)) throw opInvalida(a, b, "%", linea);
  if (b == 0) throw fallo("division_cero", linea);
  if (typeof a === "bigint" && typeof b === "bigint") {
    const r = a % b;
    return r !== 0n && (r < 0n) !== (b < 0n) ? r + b : r;
  }
  const x = aFlotante(a);
  const y = aFlotante(b);
  const r = x % y;
  return r !== 0 && (r < 0) !== (y < 0) ? r + y : r;
}

function comparable(a, b) {
  return (esNumero(a) && esNumero(b)) || (typeof a === "string" && typeof b === "string");
}

function menor(a, b, linea) {
  if (comparable(a, b)) return a < b;
  throw opInvalida(a, b, "<", linea);
}

function menorIgual(a, b, linea) {
  if (comparable(a, b)) return a <= b;
  throw opInvalida(a, b, "<=", linea);
}

function mayor(a, b, linea) {
  if (comparable(a, b)) return a > b;
  throw opInvalida(a, b, ">", linea);
}

function mayorIgual(a, b, linea) {
  if (comparable(a, b)) return a >= b;
  throw opInvalida(a, b, ">=", linea);
}

function neg(a, linea) {
  if (typeof a === "bigint") return enteroOk(-a, linea);
  if (typeof a === "number") return -a;
  throw fallo("negacion_invalida", linea, tipoNombre(a));
}

// --- Índices, diccionarios y listas ----------------------------------------

// Solo los enteros sirven de índice, igual que en el intérprete: 1.0 da error.
function posicion(indice, largo, linea) {
  if (typeof indice !== "bigint") throw fallo("indice_invalido", linea);
  if (indice < 0n || indice >= BigInt(largo)) throw fallo("indice_fuera", linea, indice);
  return Number(indice);
}

function indice(objeto, i, linea) {
  if (Array.isArray(objeto)) return objeto[posicion(i, objeto.length, linea)];
  if (typeof objeto === "string") {
    const caracteres = HAY_SUSTITUTOS.test(objeto) ? Array.from(objeto) : objeto;
    return caracteres[posicion(i, longitudTexto(objeto), linea)];
  }
  if (objeto instanceof Map) {
    const k = clave(i, linea);
    if (!objeto.has(k)) throw fallo("clave_no_existe", linea, texto(k, true));
    return objeto.get(k);
  }
  throw fallo("no_indexable", linea, tipoNombre(objeto));
}

function asignarIndice(objeto, i, valor, linea) {
  if (Array.isArray(objeto)) {
    objeto[posicion(i, objeto.length, linea)] = valor;
    return;
  }
  if (objeto instanceof Map) {
    objeto.set(clave(i, linea), valor);
    return;
  }
  throw fallo("no_indexable", linea, tipoNombre(objeto));
}

function dicNuevo() {
  return new Map();
}

// Devuelve el mismo diccionario: así las expresiones {a: 1, b: 2} se evalúan en orden.
function dicSet(dic, k, v) {
  dic.set(k, v);
  return dic;
}

function recorrer(valor) {
  if (Array.isArray(valor)) return valor.slice();
  if (typeof valor === "string") return Array.from(valor);
  if (valor instanceof Map) return Array.from(valor.keys());
  throw new VerbaError(mensaje("no_recorrible", tipoNombre(valor)), null);
}

function exigirTexto(valor) {
  if (typeof valor !== "string") {
    throw new VerbaError(mensaje("tipo_invalido", CFG.tipos.TEXTO, tipoNombre(valor)), null);
  }
  return valor;
}

function compararTextos(x, y) {
  return x < y ? -1 : x > y ? 1 : 0;
}

// Compara sin restar: restar un BigInt con un Number lanza error en JavaScript.
function compararNumeros(x, y) {
  return x < y ? -1 : x > y ? 1 : 0;
}

// --- Variables y funciones -----------------------------------------------------

function noDef(nombre, linea) {
  throw fallo("variable_no_definida", linea, nombre);
}

function lanzar(valor) {
  return new VerbaError(texto(valor), null);
}

// Anota la pila de llamadas cuando un error sale de una función de Verba.
function anotar(error, funcion, linea) {
  if (error instanceof VerbaError) {
    if (error.archivo === null) error.archivo = funcion.archivo;
    error.pila.push([funcion.nombre, linea]);
  }
}

// Camino general: comprueba la función, la cantidad de argumentos y la profundidad.
function llamarGeneral(funcion, linea, args) {
  if (!(funcion instanceof VbFn)) throw fallo("no_llamable", linea, tipoNombre(funcion));
  if (funcion.aridad >= 0 && args.length !== funcion.aridad) {
    throw fallo("argumentos", linea, funcion.aridad, args.length);
  }
  if (!funcion.usuario) return funcion.fn(...args);
  if (PROFUNDIDAD >= LIMITE_LLAMADAS) throw fallo("demasiadas_llamadas", linea);
  PROFUNDIDAD++;
  try {
    return funcion.fn(...args);
  } catch (error) {
    anotar(error, funcion, linea);
    throw error;
  } finally {
    PROFUNDIDAD--;
  }
}

// Llamadas con 0 a 3 argumentos: el camino rápido evita arrays y parámetros rest.
function llamar0(f, linea) {
  if (f instanceof VbFn && f.aridad === 0 && f.usuario && PROFUNDIDAD < LIMITE_LLAMADAS) {
    PROFUNDIDAD++;
    try {
      return f.fn();
    } catch (error) {
      anotar(error, f, linea);
      throw error;
    } finally {
      PROFUNDIDAD--;
    }
  }
  return llamarGeneral(f, linea, []);
}

function llamar1(f, linea, a) {
  if (f instanceof VbFn && f.aridad === 1) {
    if (!f.usuario) return f.fn(a);
    if (PROFUNDIDAD < LIMITE_LLAMADAS) {
      PROFUNDIDAD++;
      try {
        return f.fn(a);
      } catch (error) {
        anotar(error, f, linea);
        throw error;
      } finally {
        PROFUNDIDAD--;
      }
    }
  }
  return llamarGeneral(f, linea, [a]);
}

function llamar2(f, linea, a, b) {
  if (f instanceof VbFn && f.aridad === 2 && f.usuario && PROFUNDIDAD < LIMITE_LLAMADAS) {
    PROFUNDIDAD++;
    try {
      return f.fn(a, b);
    } catch (error) {
      anotar(error, f, linea);
      throw error;
    } finally {
      PROFUNDIDAD--;
    }
  }
  return llamarGeneral(f, linea, [a, b]);
}

function llamar3(f, linea, a, b, c) {
  if (f instanceof VbFn && f.aridad === 3 && f.usuario && PROFUNDIDAD < LIMITE_LLAMADAS) {
    PROFUNDIDAD++;
    try {
      return f.fn(a, b, c);
    } catch (error) {
      anotar(error, f, linea);
      throw error;
    } finally {
      PROFUNDIDAD--;
    }
  }
  return llamarGeneral(f, linea, [a, b, c]);
}

function llamarN(f, linea, args) {
  return llamarGeneral(f, linea, args);
}

function integrada(clave, nombre) {
  const [fn, aridad] = BUILTINS[clave];
  return new VbFn(nombre, aridad, fn, null, false);
}

// --- Métodos de texto, listas y diccionarios -----------------------------------

const METODOS_TEXTO = {
  MAYUSCULAS: [(s) => s.toUpperCase(), 0],
  MINUSCULAS: [(s) => s.toLowerCase(), 0],
  RECORTAR: [(s) => s.trim(), 0],
  DIVIDIR: [
    (s, separador) => {
      exigirTexto(separador);
      if (separador === "") throw fallo("separador_vacio", null);
      return s.split(separador);
    },
    1,
  ],
  REEMPLAZAR: [
    (s, antiguo, nuevo) => {
      exigirTexto(antiguo);
      exigirTexto(nuevo);
      return s.replaceAll(antiguo, nuevo);
    },
    2,
  ],
  EMPIEZA_CON: [(s, b) => s.startsWith(exigirTexto(b)), 1],
  TERMINA_CON: [(s, b) => s.endsWith(exigirTexto(b)), 1],
  CONTIENE: [(s, b) => s.includes(exigirTexto(b)), 1],
};

const METODOS_LISTA = {
  AGREGAR: [
    (l, valor) => {
      l.push(valor);
      return null;
    },
    1,
  ],
  UNIR: [
    (l, separador) => {
      exigirTexto(separador);
      return l.map((x) => texto(x)).join(separador);
    },
    1,
  ],
  ORDENAR: [
    (l) => {
      const soloNumeros = l.every(esNumero);
      const soloTextos = l.every((x) => typeof x === "string");
      if (!soloNumeros && !soloTextos) throw fallo("orden_invalido", null);
      if (soloNumeros) l.sort(compararNumeros);
      else l.sort(compararTextos);
      return null;
    },
    0,
  ],
  INVERTIR: [
    (l) => {
      l.reverse();
      return null;
    },
    0,
  ],
  QUITAR: [
    (l, valor) => {
      const i = l.findIndex((x) => igual(x, valor));
      if (i < 0) throw fallo("valor_no_encontrado", null, texto(valor, true));
      l.splice(i, 1);
      return null;
    },
    1,
  ],
  CONTIENE: [(l, valor) => l.some((x) => igual(x, valor)), 1],
  COPIAR: [(l) => l.slice(), 0],
};

const METODOS_DICCIONARIO = {
  CLAVES: [(d) => Array.from(d.keys()), 0],
  VALORES: [(d) => Array.from(d.values()), 0],
  CONTIENE: [(d, k) => d.has(clave(k, null)), 1],
  QUITAR: [
    (d, k) => {
      const c = clave(k, null);
      if (!d.has(c)) throw fallo("clave_no_existe", null, texto(c, true));
      d.delete(c);
      return null;
    },
    1,
  ],
  COPIAR: [(d) => new Map(d), 0],
};

function tablaDe(objeto) {
  if (typeof objeto === "string") return METODOS_TEXTO;
  if (Array.isArray(objeto)) return METODOS_LISTA;
  if (objeto instanceof Map) return METODOS_DICCIONARIO;
  return {};
}

// Busca un método. Devuelve la entrada [implementación, aridad] de la tabla, sin crear nada.
function metodoOk(objeto, canonico, nombre, linea) {
  const tabla = tablaDe(objeto);
  if (canonico === null || !Object.prototype.hasOwnProperty.call(tabla, canonico)) {
    throw fallo("no_tiene_metodo", linea, tipoNombre(objeto), nombre);
  }
  return tabla[canonico];
}

// Devuelve el método de un valor, ya enlazado a él, como una función de Verba.
function metodo(objeto, canonico, nombre, linea) {
  const [impl, aridad] = metodoOk(objeto, canonico, nombre, linea);
  let fn;
  if (aridad === 0) fn = () => impl(objeto);
  else if (aridad === 1) fn = (a) => impl(objeto, a);
  else fn = (a, b) => impl(objeto, a, b);
  return new VbFn(nombre, aridad, fn, null, false);
}

// Llamadas directas a métodos con 0, 1 o 2 argumentos. La entrada viene de metodoOk,
// evaluada antes que los argumentos, así que el error de método inexistente sale primero.
function llamarM0(entrada, objeto, linea) {
  if (entrada[1] !== 0) throw fallo("argumentos", linea, entrada[1], 0);
  return entrada[0](objeto);
}

function llamarM1(entrada, objeto, linea, a) {
  if (entrada[1] !== 1) throw fallo("argumentos", linea, entrada[1], 1);
  return entrada[0](objeto, a);
}

function llamarM2(entrada, objeto, linea, a, b) {
  if (entrada[1] !== 2) throw fallo("argumentos", linea, entrada[1], 2);
  return entrada[0](objeto, a, b);
}

// --- Funciones integradas ----------------------------------------------

function mostrar(...args) {
  escribir(args.map((a) => texto(a)).join(" ") + "\n");
  return null;
}

function longitud(valor) {
  if (typeof valor === "string") return BigInt(longitudTexto(valor));
  if (Array.isArray(valor)) return BigInt(valor.length);
  if (valor instanceof Map) return BigInt(valor.size);
  throw new VerbaError(mensaje("sin_longitud", tipoNombre(valor)), null);
}

function tipo(valor) {
  return tipoNombre(valor);
}

function agregar(lista, valor) {
  if (!Array.isArray(lista)) {
    throw new VerbaError(mensaje("tipo_invalido", CFG.tipos.LISTA, tipoNombre(lista)), null);
  }
  lista.push(valor);
  return null;
}

function rango(...args) {
  if (args.length !== 1 && args.length !== 2) {
    throw new VerbaError(mensaje("argumentos", "1 o 2", args.length), null);
  }
  for (const valor of args) {
    if (typeof valor !== "bigint") {
      throw new VerbaError(mensaje("tipo_invalido", CFG.tipos.NUMERO, tipoNombre(valor)), null);
    }
  }
  const [inicio, fin] = args.length === 1 ? [0n, args[0]] : args;
  const cantidad = fin - inicio;
  if (cantidad > BigInt(LIMITE_ELEMENTOS)) {
    throw new VerbaError(mensaje("demasiado_grande", LIMITE_ELEMENTOS), null);
  }
  const n = cantidad > 0n ? Number(cantidad) : 0;
  const resultado = new Array(n);
  for (let i = 0; i < n; i++) resultado[i] = inicio + BigInt(i);
  return resultado;
}

function entrada(...args) {
  if (args.length > 1) throw new VerbaError(mensaje("argumentos", "0 o 1", args.length), null);
  let indicacion = "";
  if (args.length === 1) {
    if (typeof args[0] !== "string") {
      throw new VerbaError(mensaje("tipo_invalido", CFG.tipos.TEXTO, tipoNombre(args[0])), null);
    }
    indicacion = args[0];
  }
  if (indicacion !== "") escribir(indicacion);
  vaciar();
  return leerLinea();
}

function numero(valor) {
  if (typeof valor === "bigint" || typeof valor === "number") return valor;
  if (typeof valor !== "string") {
    throw new VerbaError(mensaje("tipo_invalido", CFG.tipos.TEXTO, tipoNombre(valor)), null);
  }
  const limpio = valor.trim();
  if (!PATRON_NUMERO.test(limpio)) {
    throw new VerbaError(mensaje("texto_no_numero", valor), null);
  }
  const normal = limpio.replace(",", ".");
  if (normal.includes(".")) return Number(normal);
  const entero = BigInt(normal);
  if (entero > ENTERO_MAX || entero < ENTERO_MIN) {
    throw new VerbaError(mensaje("entero_fuera_de_rango", limpio), null);
  }
  return entero;
}

function textoFn(valor) {
  return texto(valor);
}

const BUILTINS = {
  MOSTRAR: [mostrar, -1],
  LONGITUD: [longitud, 1],
  TIPO: [tipo, 1],
  AGREGAR: [agregar, 2],
  RANGO: [rango, -1],
  ENTRADA: [entrada, -1],
  NUMERO: [numero, 1],
  TEXTO: [textoFn, 1],
};

// --- Ejecución del programa ----------------------------------------------

// Ejecuta el programa y reporta un error de Verba en stderr como JSON. Así Python
// lo muestra igual que el intérprete.
function ejecutarPrincipal(principal) {
  try {
    principal();
    vaciar();
  } catch (error) {
    vaciar();
    let datos;
    if (error instanceof VerbaError) {
      datos = { mensaje: error.mensaje, linea: error.linea, archivo: error.archivo, pila: error.pila };
    } else if (error instanceof RangeError && /call stack/.test(error.message)) {
      datos = { mensaje: mensaje("demasiadas_llamadas"), linea: null, archivo: null, pila: [] };
    } else {
      escribirFd(2, "error interno de Verba: " + (error && error.stack ? error.stack : String(error)) + "\n");
      process.exitCode = 2;
      return;
    }
    escribirFd(2, JSON.stringify(datos) + "\n");
    process.exitCode = 1;
  }
}
