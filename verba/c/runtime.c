/* Runtime de Verba para programas compilados a C.
 *
 * verba/cbackend.py escribe antes de este texto las definiciones de RUTA_ARCHIVO,
 * LIMITE_LLAMADAS, LIMITE_ELEMENTOS, los mensajes (M_<clave>), los nombres de tipo y
 * las palabras, y después añade el código del programa. Cada función reproduce lo que
 * hace el intérprete (verba/interprete.py) en el mismo caso, incluidos los mensajes.
 *
 * Números: los enteros son int64 con desbordamiento detectado; los decimales son double.
 * Los errores terminan el programa con el mismo JSON que usa el compilador JS.
 */
#include <gc.h>
#include <inttypes.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef enum { T_INDEF = 0, T_NADA, T_BOOL, T_ENTERO, T_DECIMAL, T_LISTA, T_FUNCION } Tag;

typedef struct Lista Lista;
typedef struct VbFn VbFn;

typedef struct Val {
    Tag t;
    union {
        int64_t i;
        double d;
        int b;
        Lista *l;
        const VbFn *f;
    } as;
} Val;

struct Lista {
    int64_t n, cap;
    Val *v;
};

struct VbFn {
    const char *nombre;
    int aridad;
    Val (*fn)(Val *args);
};

/* Pila de llamadas de Verba: marco i guarda el nombre y la línea donde se llamó. */
static int prof = 0;
static const char *marco_nombre[LIMITE_LLAMADAS];
static int marco_linea[LIMITE_LLAMADAS];

__attribute__((noreturn)) static void fallo_json(const char *mensaje, int linea);

/* --- Valores ----------------------------------------------------------- */

static inline Val nada(void) { Val v; v.t = T_NADA; v.as.i = 0; return v; }
static inline Val boolv(int b) { Val v; v.t = T_BOOL; v.as.b = b ? 1 : 0; return v; }
static inline Val entv(int64_t i) { Val v; v.t = T_ENTERO; v.as.i = i; return v; }
static inline Val decv(double d) { Val v; v.t = T_DECIMAL; v.as.d = d; return v; }
static inline Val listav(Lista *l) { Val v; v.t = T_LISTA; v.as.l = l; return v; }
static inline Val fnv(const VbFn *f) { Val v; v.t = T_FUNCION; v.as.f = f; return v; }

static inline int es_numero(Val v) { return v.t == T_ENTERO || v.t == T_DECIMAL; }
static inline double como_decimal(Val v) { return v.t == T_ENTERO ? (double)v.as.i : v.as.d; }

/* Cadenas de números para los mensajes; hay cuatro buffers rotativos. */
static const char *fmt_i64(int64_t v) {
    static char bufs[4][32];
    static int k = 0;
    char *b = bufs[k++ & 3];
    snprintf(b, 32, "%" PRId64, v);
    return b;
}

/* --- Errores ----------------------------------------------------------- */

/* Formatea el mensaje de la clave con sus argumentos {0}, {1} y {2}. */
static void formatear(const char *plantilla, const char *a0, const char *a1, const char *a2,
                      char *salida, size_t tam) {
    const char *args[3] = {a0, a1, a2};
    size_t j = 0;
    for (const char *p = plantilla; *p && j + 1 < tam; p++) {
        if (p[0] == '{' && p[1] >= '0' && p[1] <= '2' && p[2] == '}') {
            const char *s = args[p[1] - '0'];
            for (; *s && j + 1 < tam; s++) salida[j++] = *s;
            p += 2;
        } else {
            salida[j++] = *p;
        }
    }
    salida[j] = '\0';
}

static void json_texto(FILE *f, const char *s) {
    fputc('"', f);
    for (; *s; s++) {
        unsigned char c = (unsigned char)*s;
        if (c == '"') fputs("\\\"", f);
        else if (c == '\\') fputs("\\\\", f);
        else if (c == '\n') fputs("\\n", f);
        else if (c == '\t') fputs("\\t", f);
        else if (c < 0x20) fprintf(f, "\\u%04x", c);
        else fputc(c, f);
    }
    fputc('"', f);
}

/* Escribe el error como JSON en stderr, igual que el compilador JS, y termina. */
__attribute__((noreturn)) static void fallo_json(const char *mensaje, int linea) {
    fflush(stdout);
    fputs("{\"mensaje\": ", stderr);
    json_texto(stderr, mensaje);
    fprintf(stderr, ", \"linea\": %d, \"archivo\": ", linea);
    json_texto(stderr, RUTA_ARCHIVO);
    fputs(", \"pila\": [", stderr);
    for (int i = prof - 1; i >= 0; i--) {
        if (i != prof - 1) fputs(", ", stderr);
        fputc('[', stderr);
        json_texto(stderr, marco_nombre[i]);
        fprintf(stderr, ", %d]", marco_linea[i]);
    }
    fputs("]}\n", stderr);
    exit(1);
}

__attribute__((noreturn)) static void fallo(int clave, int linea, const char *a0, const char *a1,
                                            const char *a2) {
    char mensaje[2048];
    formatear(MSG[clave], a0, a1, a2, mensaje, sizeof mensaje);
    fallo_json(mensaje, linea);
}

/* --- Salida ----------------------------------------------------------- */

/* Números decimales como los muestra el intérprete (str() de Python). */
static void fmt_decimal(double x, char *out) {
    if (!isfinite(x)) {
        strcpy(out, isnan(x) ? "nan" : x > 0 ? "inf" : "-inf");
        return;
    }
    if (x == 0) {
        strcpy(out, "0");
        return;
    }
    if (x == floor(x)) {
        sprintf(out, "%.0f", x); /* dígitos exactos del entero, como BigInt en JS */
        return;
    }
    /* El menor número de dígitos significativos que vuelve a leer el mismo double. */
    char buf[64];
    int p;
    for (p = 1; p <= 17; p++) {
        snprintf(buf, sizeof buf, "%.*e", p - 1, x);
        if (strtod(buf, NULL) == x) break;
    }
    const char *q = buf;
    int negativo = *q == '-';
    if (negativo) q++;
    char digitos[32];
    int nd = 0;
    for (; *q && *q != 'e'; q++) {
        if (*q != '.') digitos[nd++] = *q;
    }
    while (nd > 1 && digitos[nd - 1] == '0') nd--;
    digitos[nd] = '\0';
    int exponente = *q == 'e' ? atoi(q + 1) : 0;
    char *s = out;
    if (negativo) *s++ = '-';
    if (exponente < -4 || exponente >= 16) {
        *s++ = digitos[0];
        if (nd > 1) {
            *s++ = '.';
            memcpy(s, digitos + 1, nd - 1);
            s += nd - 1;
        }
        s += sprintf(s, "e%c%02d", exponente < 0 ? '-' : '+', exponente < 0 ? -exponente : exponente);
    } else if (exponente < 0) {
        *s++ = '0';
        *s++ = '.';
        for (int i = 0; i < -exponente - 1; i++) *s++ = '0';
        memcpy(s, digitos, nd);
        s += nd;
    } else {
        memcpy(s, digitos, exponente + 1);
        s += exponente + 1;
        *s++ = '.';
        memcpy(s, digitos + exponente + 1, nd - exponente - 1);
        s += nd - exponente - 1;
    }
    *s = '\0';
}

static void imprimir_valor(Val v) {
    switch (v.t) {
    case T_NADA: fputs(PAL_NADA, stdout); break;
    case T_BOOL: fputs(v.as.b ? PAL_VERDADERO : PAL_FALSO, stdout); break;
    case T_ENTERO: printf("%" PRId64, v.as.i); break;
    case T_DECIMAL: {
        char buf[400];
        fmt_decimal(v.as.d, buf);
        fputs(buf, stdout);
        break;
    }
    case T_LISTA:
        putchar('[');
        for (int64_t i = 0; i < v.as.l->n; i++) {
            if (i) fputs(", ", stdout);
            imprimir_valor(v.as.l->v[i]);
        }
        putchar(']');
        break;
    case T_FUNCION:
        fputs("<", stdout);
        fputs(PAL_FUNCION, stdout);
        putchar(' ');
        fputs(v.as.f->nombre, stdout);
        putchar('>');
        break;
    default: break;
    }
}

/* --- Comparaciones ---------------------------------------------------- */

/* Compara un entero con un decimal sin redondear el entero: -1, 0 o 1 (2 si es NaN). */
static int cmp_int_dec(int64_t i, double d) {
    if (isnan(d)) return 2;
    if (d >= 9223372036854775808.0) return -1;
    if (d < -9223372036854775808.0) return 1;
    double t = floor(d);
    int64_t ti = (int64_t)t;
    if (i < ti) return -1;
    if (i > ti) return 1;
    return d > t ? -1 : 0;
}

/* -1, 0 o 1 según a < b, a == b o a > b; 2 si no se pueden comparar (NaN). */
static int comparar_num(Val a, Val b) {
    if (a.t == T_ENTERO && b.t == T_ENTERO) return (a.as.i < b.as.i) ? -1 : (a.as.i > b.as.i);
    if (a.t == T_DECIMAL && b.t == T_DECIMAL) {
        if (isnan(a.as.d) || isnan(b.as.d)) return 2;
        return (a.as.d < b.as.d) ? -1 : (a.as.d > b.as.d);
    }
    if (a.t == T_ENTERO) return cmp_int_dec(a.as.i, b.as.d);
    int c = cmp_int_dec(b.as.i, a.as.d);
    return c == 2 ? 2 : -c;
}

static int igual_lento(Val a, Val b);

/* Dos enteros se comparan en línea; el resto usa la comparación completa. */
static inline __attribute__((always_inline)) int igual(Val a, Val b) {
    if (a.t == T_ENTERO && b.t == T_ENTERO) return a.as.i == b.as.i;
    return igual_lento(a, b);
}

static int igual_lento(Val a, Val b) {
    if ((a.t == T_BOOL) != (b.t == T_BOOL)) return 0;
    if (es_numero(a) && es_numero(b)) return comparar_num(a, b) == 0;
    if (a.t != b.t) return 0;
    switch (a.t) {
    case T_NADA: return 1;
    case T_BOOL: return a.as.b == b.as.b;
    case T_LISTA:
        if (a.as.l->n != b.as.l->n) return 0;
        for (int64_t i = 0; i < a.as.l->n; i++) {
            if (!igual(a.as.l->v[i], b.as.l->v[i])) return 0;
        }
        return 1;
    case T_FUNCION: return a.as.f == b.as.f;
    default: return 0;
    }
}

static int verdad(Val v) {
    switch (v.t) {
    case T_BOOL: return v.as.b;
    case T_ENTERO: return v.as.i != 0;
    case T_DECIMAL: return v.as.d != 0.0;
    case T_LISTA: return v.as.l->n > 0;
    case T_FUNCION: return 1;
    default: return 0;
    }
}

/* --- Operadores -------------------------------------------------------- */

__attribute__((noreturn)) static void op_invalida(Val a, Val b, const char *op, int linea) {
    fallo(M_operacion_invalida, linea, TIPO_NOMBRE[a.t], TIPO_NOMBRE[b.t], op);
}

static Lista *lista_nueva(int64_t cap) {
    Lista *l = GC_MALLOC(sizeof(Lista));
    l->n = 0;
    l->cap = cap < 4 ? 4 : cap;
    l->v = GC_MALLOC((size_t)l->cap * sizeof(Val));
    return l;
}

static void lista_push(Lista *l, Val x) {
    if (l->n == l->cap) {
        int64_t nuevo = l->cap * 2;
        Val *v = GC_MALLOC((size_t)nuevo * sizeof(Val));
        memcpy(v, l->v, (size_t)l->n * sizeof(Val));
        l->v = v;
        l->cap = nuevo;
    }
    l->v[l->n++] = x;
}

static Val op_suma_lento(Val a, Val b, int linea) {
    if (a.t == T_ENTERO && b.t == T_ENTERO) {
        int64_t r;
        if (__builtin_add_overflow(a.as.i, b.as.i, &r)) fallo(M_desbordamiento, linea, "", "", "");
        return entv(r);
    }
    if (es_numero(a) && es_numero(b)) return decv(como_decimal(a) + como_decimal(b));
    if (a.t == T_LISTA && b.t == T_LISTA) {
        Lista *l = lista_nueva(a.as.l->n + b.as.l->n);
        for (int64_t i = 0; i < a.as.l->n; i++) lista_push(l, a.as.l->v[i]);
        for (int64_t i = 0; i < b.as.l->n; i++) lista_push(l, b.as.l->v[i]);
        return listav(l);
    }
    op_invalida(a, b, "+", linea);
}

static Val op_resta_lento(Val a, Val b, int linea) {
    if (a.t == T_ENTERO && b.t == T_ENTERO) {
        int64_t r;
        if (__builtin_sub_overflow(a.as.i, b.as.i, &r)) fallo(M_desbordamiento, linea, "", "", "");
        return entv(r);
    }
    if (es_numero(a) && es_numero(b)) return decv(como_decimal(a) - como_decimal(b));
    op_invalida(a, b, "-", linea);
}

static Val op_mul_lento(Val a, Val b, int linea) {
    if (a.t == T_ENTERO && b.t == T_ENTERO) {
        int64_t r;
        if (__builtin_mul_overflow(a.as.i, b.as.i, &r)) fallo(M_desbordamiento, linea, "", "", "");
        return entv(r);
    }
    if (es_numero(a) && es_numero(b)) return decv(como_decimal(a) * como_decimal(b));
    op_invalida(a, b, "*", linea);
}

static Val op_neg_lento(Val a, int linea) {
    if (a.t == T_ENTERO) {
        int64_t r;
        if (__builtin_sub_overflow((int64_t)0, a.as.i, &r)) fallo(M_desbordamiento, linea, "", "", "");
        return entv(r);
    }
    if (a.t == T_DECIMAL) return decv(-a.as.d);
    fallo(M_negacion_invalida, linea, TIPO_NOMBRE[a.t], "", "");
}

static int es_cero(Val b) { return b.t == T_ENTERO ? b.as.i == 0 : b.as.d == 0.0; }

/* Cociente de dos enteros que no dividen de forma exacta, redondeado una sola vez
 * (como Python). Con 128 bits no se pierde ningún bit antes de redondear. */
static double cociente_decimal(int64_t a, int64_t b) {
    const int64_t LIM = 9007199254740992LL; /* 2^53 */
    if (a <= LIM && a >= -LIM && b <= LIM && b >= -LIM) return (double)a / (double)b;
    int negativo = (a < 0) != (b < 0);
    uint64_t n = a < 0 ? (uint64_t)0 - (uint64_t)a : (uint64_t)a;
    uint64_t d = b < 0 ? (uint64_t)0 - (uint64_t)b : (uint64_t)b;
    int bn = 64 - __builtin_clzll(n);
    int bd = 64 - __builtin_clzll(d);
    int s = 56 + bd - bn;
    if (s < 0) s = 0;
    unsigned __int128 numerador = (unsigned __int128)n << s;
    unsigned __int128 cociente = numerador / d;
    unsigned __int128 resto = numerador % d;
    /* El bit de resto evita que un cociente casi exacto redondee mal. */
    unsigned __int128 con_resto = (cociente << 1) | (resto != 0 ? 1 : 0);
    double r = ldexp((double)con_resto, -(s + 1));
    return negativo ? -r : r;
}

static Val op_div_lento(Val a, Val b, int linea) {
    if (!es_numero(a) || !es_numero(b)) op_invalida(a, b, "/", linea);
    if (es_cero(b)) fallo(M_division_cero, linea, "", "", "");
    if (a.t == T_ENTERO && b.t == T_ENTERO) {
        if (b.as.i == -1) {
            if (a.as.i == INT64_MIN) fallo(M_desbordamiento, linea, "", "", "");
            return entv(-a.as.i);
        }
        if (a.as.i % b.as.i == 0) return entv(a.as.i / b.as.i);
        return decv(cociente_decimal(a.as.i, b.as.i));
    }
    return decv(como_decimal(a) / como_decimal(b));
}

/* El resultado tiene el signo del divisor, igual que en Python. */
static Val op_mod_lento(Val a, Val b, int linea) {
    if (!es_numero(a) || !es_numero(b)) op_invalida(a, b, "%", linea);
    if (es_cero(b)) fallo(M_division_cero, linea, "", "", "");
    if (a.t == T_ENTERO && b.t == T_ENTERO) {
        int64_t r = b.as.i == -1 ? 0 : a.as.i % b.as.i;
        if (r != 0 && ((r < 0) != (b.as.i < 0))) r += b.as.i;
        return entv(r);
    }
    double x = como_decimal(a), y = como_decimal(b);
    double r = fmod(x, y);
    if (r != 0 && ((r < 0) != (y < 0))) r += y;
    return decv(r);
}

static Val op_menor_lento(Val a, Val b, int linea) {
    if (!es_numero(a) || !es_numero(b)) op_invalida(a, b, "<", linea);
    return boolv(comparar_num(a, b) == -1);
}

static Val op_menor_igual_lento(Val a, Val b, int linea) {
    if (!es_numero(a) || !es_numero(b)) op_invalida(a, b, "<=", linea);
    int c = comparar_num(a, b);
    return boolv(c == -1 || c == 0);
}

static Val op_mayor_lento(Val a, Val b, int linea) {
    if (!es_numero(a) || !es_numero(b)) op_invalida(a, b, ">", linea);
    return boolv(comparar_num(a, b) == 1);
}

static Val op_mayor_igual_lento(Val a, Val b, int linea) {
    if (!es_numero(a) || !es_numero(b)) op_invalida(a, b, ">=", linea);
    int c = comparar_num(a, b);
    return boolv(c == 1 || c == 0);
}

/* Caminos rápidos en línea: los casos de dos enteros sin desbordamiento no llaman a nada.
 * Todo lo demás (decimales, listas, errores) pasa a la versión completa de arriba. */
#define RAPIDO_ENTEROS(a, b) ((a).t == T_ENTERO && (b).t == T_ENTERO)

static inline __attribute__((always_inline)) Val op_suma(Val a, Val b, int linea) {
    int64_t r;
    if (RAPIDO_ENTEROS(a, b) && !__builtin_add_overflow(a.as.i, b.as.i, &r)) return entv(r);
    return op_suma_lento(a, b, linea);
}

static inline __attribute__((always_inline)) Val op_resta(Val a, Val b, int linea) {
    int64_t r;
    if (RAPIDO_ENTEROS(a, b) && !__builtin_sub_overflow(a.as.i, b.as.i, &r)) return entv(r);
    return op_resta_lento(a, b, linea);
}

static inline __attribute__((always_inline)) Val op_mul(Val a, Val b, int linea) {
    int64_t r;
    if (RAPIDO_ENTEROS(a, b) && !__builtin_mul_overflow(a.as.i, b.as.i, &r)) return entv(r);
    return op_mul_lento(a, b, linea);
}

static inline __attribute__((always_inline)) Val op_neg(Val a, int linea) {
    if (a.t == T_ENTERO && a.as.i != INT64_MIN) return entv(-a.as.i);
    return op_neg_lento(a, linea);
}

static inline __attribute__((always_inline)) Val op_div(Val a, Val b, int linea) {
    /* Solo el caso exacto y con divisor positivo; el resto (signos, decimales) va al camino lento. */
    if (RAPIDO_ENTEROS(a, b) && b.as.i > 0 && a.as.i % b.as.i == 0) return entv(a.as.i / b.as.i);
    return op_div_lento(a, b, linea);
}

static inline __attribute__((always_inline)) Val op_mod(Val a, Val b, int linea) {
    if (RAPIDO_ENTEROS(a, b) && b.as.i > 0) {
        int64_t r = a.as.i % b.as.i;
        if (r < 0) r += b.as.i;
        return entv(r);
    }
    return op_mod_lento(a, b, linea);
}

static inline __attribute__((always_inline)) Val op_menor(Val a, Val b, int linea) {
    if (RAPIDO_ENTEROS(a, b)) return boolv(a.as.i < b.as.i);
    return op_menor_lento(a, b, linea);
}

static inline __attribute__((always_inline)) Val op_menor_igual(Val a, Val b, int linea) {
    if (RAPIDO_ENTEROS(a, b)) return boolv(a.as.i <= b.as.i);
    return op_menor_igual_lento(a, b, linea);
}

static inline __attribute__((always_inline)) Val op_mayor(Val a, Val b, int linea) {
    if (RAPIDO_ENTEROS(a, b)) return boolv(a.as.i > b.as.i);
    return op_mayor_lento(a, b, linea);
}

static inline __attribute__((always_inline)) Val op_mayor_igual(Val a, Val b, int linea) {
    if (RAPIDO_ENTEROS(a, b)) return boolv(a.as.i >= b.as.i);
    return op_mayor_igual_lento(a, b, linea);
}

/* --- Listas e índices ------------------------------------------------------ */

static Val lista_vacia(void) { return listav(lista_nueva(4)); }

static Val lista_de(int64_t n, Val *items) {
    Lista *l = lista_nueva(n);
    for (int64_t i = 0; i < n; i++) lista_push(l, items[i]);
    return listav(l);
}

static int64_t posicion(Val indice, int64_t largo, int linea) {
    if (indice.t != T_ENTERO) fallo(M_indice_invalido, linea, "", "", "");
    if (indice.as.i < 0 || indice.as.i >= largo) {
        fallo(M_indice_fuera, linea, fmt_i64(indice.as.i), "", "");
    }
    return indice.as.i;
}

static Val op_indice_lento(Val objeto, Val indice, int linea) {
    if (objeto.t != T_LISTA) fallo(M_no_indexable, linea, TIPO_NOMBRE[objeto.t], "", "");
    return objeto.as.l->v[posicion(indice, objeto.as.l->n, linea)];
}

static void op_asignar_indice_lento(Val objeto, Val indice, Val valor, int linea);

/* Índice de lista dentro de rango: se resuelve en línea. El resto (errores incluidos) va al camino lento. */
static inline __attribute__((always_inline)) Val op_indice(Val objeto, Val indice, int linea) {
    if (objeto.t == T_LISTA && indice.t == T_ENTERO && (uint64_t)indice.as.i < (uint64_t)objeto.as.l->n) {
        return objeto.as.l->v[indice.as.i];
    }
    return op_indice_lento(objeto, indice, linea);
}

static inline __attribute__((always_inline)) void op_asignar_indice(Val objeto, Val indice, Val valor, int linea) {
    if (objeto.t == T_LISTA && indice.t == T_ENTERO && (uint64_t)indice.as.i < (uint64_t)objeto.as.l->n) {
        objeto.as.l->v[indice.as.i] = valor;
        return;
    }
    op_asignar_indice_lento(objeto, indice, valor, linea);
}

static void op_asignar_indice_lento(Val objeto, Val indice, Val valor, int linea) {
    if (objeto.t != T_LISTA) fallo(M_no_indexable, linea, TIPO_NOMBRE[objeto.t], "", "");
    objeto.as.l->v[posicion(indice, objeto.as.l->n, linea)] = valor;
}

/* Para "para cada": copia de la lista, como hace el intérprete. */
static Val *copia_para_recorrer(Val iterable, int64_t *n, int linea) {
    if (iterable.t != T_LISTA) fallo(M_no_recorrible, linea, TIPO_NOMBRE[iterable.t], "", "");
    *n = iterable.as.l->n;
    Val *copia = GC_MALLOC((size_t)(*n > 0 ? *n : 1) * sizeof(Val));
    if (*n > 0) memcpy(copia, iterable.as.l->v, (size_t)*n * sizeof(Val));
    return copia;
}

/* --- Variables globales ----------------------------------------------------- */

static Val leer_global(Val g, const char *nombre, int linea) {
    if (g.t == T_INDEF) fallo(M_variable_no_definida, linea, nombre, "", "");
    return g;
}

static void asignar_global(Val *g, const char *nombre, Val valor, int linea) {
    if (g->t == T_INDEF) fallo(M_variable_no_definida, linea, nombre, "", "");
    *g = valor;
}

/* --- Llamadas ------------------------------------------------------------------ */

static Val llamar(Val f, int linea, int n, Val *args) {
    if (f.t != T_FUNCION) fallo(M_no_llamable, linea, TIPO_NOMBRE[f.t], "", "");
    const VbFn *fn = f.as.f;
    if (fn->aridad != n) fallo(M_argumentos, linea, fmt_i64(fn->aridad), fmt_i64(n), "");
    if (prof >= LIMITE_LLAMADAS) fallo(M_demasiadas_llamadas, linea, "", "", "");
    marco_nombre[prof] = fn->nombre;
    marco_linea[prof] = linea;
    prof++;
    Val r = fn->fn(args);
    prof--;
    return r;
}

/* Métodos de lista: primero se busca el método (como en el intérprete) y luego se evalúan los argumentos. */
static void m_agregar_buscar(Val objeto, const char *nombre, int linea) {
    if (objeto.t != T_LISTA) fallo(M_no_tiene_metodo, linea, TIPO_NOMBRE[objeto.t], nombre, "");
}

static Val m_agregar(Val objeto, Val *args, int n, int linea) {
    if (n != 1) fallo(M_argumentos, linea, "1", fmt_i64(n), "");
    lista_push(objeto.as.l, args[0]);
    return nada();
}

/* --- Funciones integradas -------------------------------------------------- */

static Val b_mostrar(Val *args, int n) {
    for (int i = 0; i < n; i++) {
        if (i) putchar(' ');
        imprimir_valor(args[i]);
    }
    putchar('\n');
    return nada();
}

static Val b_longitud(Val *args, int n, int linea_llamada, int linea_sentencia) {
    if (n != 1) fallo(M_argumentos, linea_llamada, "1", fmt_i64(n), "");
    if (args[0].t == T_LISTA) return entv(args[0].as.l->n);
    fallo(M_sin_longitud, linea_sentencia, TIPO_NOMBRE[args[0].t], "", "");
}

static Val b_agregar(Val *args, int n, int linea_llamada, int linea_sentencia) {
    if (n != 2) fallo(M_argumentos, linea_llamada, "2", fmt_i64(n), "");
    if (args[0].t != T_LISTA) {
        fallo(M_tipo_invalido, linea_sentencia, TIPO_NOMBRE[T_LISTA], TIPO_NOMBRE[args[0].t], "");
    }
    lista_push(args[0].as.l, args[1]);
    return nada();
}

static Val b_rango(Val *args, int n, int linea_sentencia) {
    if (n != 1 && n != 2) fallo(M_argumentos, linea_sentencia, "1 o 2", fmt_i64(n), "");
    for (int i = 0; i < n; i++) {
        if (args[i].t != T_ENTERO) {
            fallo(M_tipo_invalido, linea_sentencia, TIPO_NOMBRE[T_ENTERO], TIPO_NOMBRE[args[i].t], "");
        }
    }
    int64_t inicio = n == 1 ? 0 : args[0].as.i;
    int64_t fin = args[n - 1].as.i;
    __int128 cantidad = (__int128)fin - (__int128)inicio;
    if (cantidad > LIMITE_ELEMENTOS) fallo(M_demasiado_grande, linea_sentencia, fmt_i64(LIMITE_ELEMENTOS), "", "");
    int64_t cuantos = cantidad > 0 ? (int64_t)cantidad : 0;
    Lista *l = lista_nueva(cuantos);
    for (int64_t i = 0; i < cuantos; i++) lista_push(l, entv(inicio + i));
    return listav(l);
}
