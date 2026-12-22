"""Acertijo del día, generado por código y con la solución comprobada.

No usa la red. Cada día toca un tipo distinto, en rueda (según el número de
día del calendario): serie numérica, ecuación sencilla, problema de edades,
criptoaritmética con letras y cuadrado mágico 3x3 con huecos. Los números
salen de `comun.aleatorio_del_dia`, así que el acertijo es el mismo durante
todo el día y se puede volver a generar igual para probarlo.

La solución no se escribe a mano: el programa la calcula y además la
comprueba con una regla independiente (por ejemplo, que los números del
cuadrado sumen lo mismo en todas las filas, columnas y diagonales, o que la
criptoaritmética tenga una única solución probando todas las combinaciones).
Si una comprobación fallara, se usa una ecuación sencilla como reserva. La
solución va en <tg-spoiler>, oculta hasta que se toca.
"""

import itertools
from datetime import date
from fractions import Fraction

from secciones import comun


ID = "acertijo"
TITULO = "🤔 Acertijo del día"
DESCRIPCION = "Acertijo generado y verificado por código (series, ecuaciones, edades...)"
MOMENTOS = ("tarde",)
ORDEN = 93

TIPOS = ("serie", "ecuacion", "edades", "cripto", "cuadrado")
TERMINOS_SERIE = 6
INTENTOS = 60

NOMBRES_ADULTOS = ("Lucía", "Carmen", "Marta", "Javier", "Antonio", "Elena",
                   "Pablo", "Rosa", "Andrés", "Teresa", "Manuel", "Isabel")
NOMBRES_PEQUES = ("Hugo", "Sara", "Leo", "Alba", "Mario", "Noa", "Dani",
                  "Vega", "Iker", "Lola", "Bruno", "Irene")

# Cuadrado mágico de Lo Shu: el clásico 3x3 con los números del 1 al 9.
LO_SHU = ((2, 7, 6), (9, 5, 1), (4, 3, 8))


# ---------------------------------------------------------------- series ---

def diferencias(lista):
    """[1, 4, 9] → [3, 5]."""
    return [b - a for a, b in zip(lista, lista[1:])]


def serie_numerica(azar):
    """Una serie de 6 números y el siguiente. Devuelve el acertijo o None."""
    regla = azar.choice(("crecientes", "geometrica", "fibonacci", "alterna", "cuadrados"))
    n_total = TERMINOS_SERIE + 1
    if regla == "crecientes":
        a, d, k = azar.randint(1, 20), azar.randint(1, 6), azar.randint(1, 4)
        lista = [a + d * n + k * n * (n - 1) // 2 for n in range(n_total)]
        explicacion = f"las diferencias crecen de {k} en {k} (+{d}, +{d + k}, +{d + 2 * k}…)"
        correcta = len(set(diferencias(diferencias(lista)))) == 1
    elif regla == "geometrica":
        a, r = azar.randint(1, 5), azar.randint(2, 3)
        lista = [a * r ** n for n in range(n_total)]
        explicacion = f"cada número es el anterior multiplicado por {r}"
        correcta = all(b == a2 * r for a2, b in zip(lista, lista[1:]))
    elif regla == "fibonacci":
        lista = [azar.randint(1, 5), azar.randint(1, 6)]
        while len(lista) < n_total:
            lista.append(lista[-1] + lista[-2])
        explicacion = "cada número es la suma de los dos anteriores"
        correcta = all(lista[i] == lista[i - 1] + lista[i - 2] for i in range(2, n_total))
    elif regla == "alterna":
        p = azar.randint(1, 5)
        lista = [azar.randint(1, 6)]
        for i in range(n_total - 1):
            lista.append(lista[-1] + p if i % 2 == 0 else lista[-1] * 2)
        explicacion = f"se alterna sumar {p} y multiplicar por 2"
        correcta = all(lista[i + 1] == (lista[i] + p if i % 2 == 0 else lista[i] * 2)
                       for i in range(n_total - 1))
    else:  # cuadrados
        # s desde 2: así (s² − 3) nunca es negativo.
        s, c = azar.randint(2, 6), azar.randint(-3, 3)
        lista = [(n + s) ** 2 + c for n in range(n_total)]
        extra = "" if c == 0 else f" {'más' if c > 0 else 'menos'} {abs(c)}"
        explicacion = f"son los cuadrados de {s}, {s + 1}, {s + 2}…{extra}"
        correcta = all((lista[i] - c) == (i + s) ** 2 for i in range(n_total))
    if not correcta:
        return None
    visibles = ", ".join(str(x) for x in lista[:TERMINOS_SERIE])
    return {
        "tipo": "serie numérica",
        "enunciado": f"¿Qué número sigue?\n<code>{visibles}, ?</code>",
        "solucion": f"{lista[-1]}: {explicacion}.",
    }


# ------------------------------------------------------------- ecuación ---

def ecuacion(azar):
    """a·x ± b = c con solución entera, comprobada despejando con fracciones."""
    a, x, b = azar.randint(2, 9), azar.randint(2, 15), azar.randint(1, 30)
    signo = azar.choice((1, -1))
    c = a * x + signo * b
    # Comprobación: despejamos x = (c − (±b)) / a sin decimales y sustituimos.
    despejada = Fraction(c - signo * b, a)
    if despejada.denominator != 1 or a * despejada + signo * b != c or despejada != x:
        return None
    operador = "+" if signo > 0 else "−"
    # Mismo signo menos tipográfico (−) para un resultado negativo.
    resultado = str(c) if c >= 0 else f"−{-c}"
    return {
        "tipo": "ecuación",
        "enunciado": f"¿Cuánto vale x?\n<code>{a}x {operador} {b} = {resultado}</code>",
        "solucion": f"x = {x}, porque {a}·{x} {operador} {b} = {resultado}.",
    }


# --------------------------------------------------------------- edades ---

def edades(azar):
    """'¿Dentro de cuántos años la madre tendrá el doble que su hijo?'."""
    veces, palabra = azar.choice(((2, "el doble"), (3, "el triple")))
    for _ in range(INTENTOS):
        peque, anios = azar.randint(3, 14), azar.randint(2, 15)
        adulto = veces * peque + (veces - 1) * anios
        # Que la diferencia de edad sea creíble (18 a 45 años).
        if 18 <= adulto - peque <= 45:
            break
    else:
        return None
    # Comprobación: resolvemos adulto + n = veces·(peque + n) para n.
    n = Fraction(adulto - veces * peque, veces - 1)
    if n.denominator != 1 or n <= 0 or adulto + n != veces * (peque + n):
        return None
    mayor, menor = azar.choice(NOMBRES_ADULTOS), azar.choice(NOMBRES_PEQUES)
    return {
        "tipo": "problema de edades",
        "enunciado": (f"Hoy {mayor} tiene {adulto} años y {menor}, {peque}. "
                      f"¿Dentro de cuántos años la edad de {mayor} será "
                      f"{palabra} que la de {menor}?"),
        "solucion": (f"dentro de {int(n)} años: {mayor} tendrá {adulto + int(n)} "
                     f"y {menor}, {peque + int(n)}."),
    }


# ------------------------------------------------------ criptoaritmética ---

def resolver_cripto(palabras):
    """Todas las sustituciones de letras que cumplen la suma (para en 2).

    `palabras` = (sumando1, sumando2, resultado), con cifras y letras. Las
    letras son cifras distintas entre sí y distintas de las cifras visibles,
    y ningún número empieza por 0.
    """
    texto = "".join(palabras)
    letras = sorted({c for c in texto if c.isalpha()})
    visibles = {int(c) for c in texto if c.isdigit()}
    libres = [d for d in range(10) if d not in visibles]
    soluciones = []
    for cifras in itertools.permutations(libres, len(letras)):
        valor = dict(zip(letras, cifras))
        if any(p[0].isalpha() and valor[p[0]] == 0 for p in palabras):
            continue
        numeros = [int("".join(str(valor.get(c, c)) for c in p)) for p in palabras]
        if numeros[0] + numeros[1] == numeros[2]:
            soluciones.append(valor)
            if len(soluciones) == 2:
                break  # con dos ya sabemos que no es única
    return soluciones


def criptoaritmetica(azar):
    """Suma de 3 cifras con 3 cifras escondidas tras letras y solución única."""
    for _ in range(INTENTOS):
        x, y = azar.randint(100, 999), azar.randint(100, 999)
        numeros = [str(x), str(y), str(x + y)]
        cifras = sorted(set("".join(numeros)))
        if len(cifras) < 4:
            continue
        ocultas = azar.sample(cifras, 3)
        letra_de = {c: "ABC"[i] for i, c in enumerate(ocultas)}
        palabras = tuple("".join(letra_de.get(c, c) for c in n) for n in numeros)
        soluciones = resolver_cripto(palabras)
        if len(soluciones) != 1:
            continue
        valor = soluciones[0]
        # Comprobación: la solución encontrada es la de los números originales.
        if any(str(valor[letra]) != cifra for cifra, letra in letra_de.items()):
            continue
        ancho = len(palabras[2]) + 2
        cuenta = (f"{palabras[0]:>{ancho}}\n+{palabras[1]:>{ancho - 1}}\n"
                  f"{'-' * ancho}\n{palabras[2]:>{ancho}}")
        letras = ", ".join(f"{l} = {valor[l]}" for l in sorted(valor))
        return {
            "tipo": "criptoaritmética",
            "enunciado": ("Cada letra es una cifra (distintas entre sí y de las que "
                          f"se ven). ¿Cuánto vale cada una?\n<pre>{cuenta}</pre>"),
            "solucion": f"{letras}: {x} + {y} = {x + y}.",
        }
    return None


# ------------------------------------------------------- cuadrado mágico ---

def es_magico(cuadrado):
    """True si filas, columnas y diagonales suman lo mismo y no se repite nada."""
    filas = [list(f) for f in cuadrado]
    columnas = [list(c) for c in zip(*filas)]
    diagonales = [[filas[i][i] for i in range(3)], [filas[i][2 - i] for i in range(3)]]
    sumas = {sum(linea) for linea in filas + columnas + diagonales}
    numeros = [n for fila in filas for n in fila]
    return len(sumas) == 1 and len(set(numeros)) == 9


def transformar(cuadrado, azar):
    """Gira o refleja el cuadrado al azar (sigue siendo mágico)."""
    filas = [list(f) for f in cuadrado]
    for _ in range(azar.randint(0, 3)):
        filas = [list(f) for f in zip(*filas[::-1])]  # giro de 90 grados
    if azar.random() < 0.5:
        filas = [f[::-1] for f in filas]  # espejo
    return filas


def soluciones_cuadrado(con_huecos, numeros):
    """Cuántas formas hay de rellenar los huecos (None) para que sea mágico."""
    huecos = [(i, j) for i in range(3) for j in range(3) if con_huecos[i][j] is None]
    usados = {n for fila in con_huecos for n in fila if n is not None}
    faltan = [n for n in numeros if n not in usados]
    total = 0
    for prueba in itertools.permutations(faltan, len(huecos)):
        relleno = [list(f) for f in con_huecos]
        for (i, j), n in zip(huecos, prueba):
            relleno[i][j] = n
        if es_magico(relleno):
            total += 1
    return total


def cuadrado_magico(azar):
    """Cuadrado mágico con 5 huecos y una sola forma de completarlo."""
    base = azar.randint(0, 10)
    completo = [[n + base for n in fila] for fila in transformar(LO_SHU, azar)]
    if not es_magico(completo):
        return None
    numeros = list(range(1 + base, 10 + base))
    suma = sum(completo[0])
    for _ in range(INTENTOS):
        huecos = set(azar.sample(range(9), 5))
        con_huecos = [[None if i * 3 + j in huecos else completo[i][j]
                       for j in range(3)] for i in range(3)]
        if soluciones_cuadrado(con_huecos, numeros) != 1:
            continue
        ancho = len(str(numeros[-1]))
        filas = [" | ".join(("?" if n is None else str(n)).rjust(ancho) for n in fila)
                 for fila in con_huecos]
        separador = "-+-".join("-" * ancho for _ in range(3))
        dibujo = f"\n{separador}\n".join(filas)
        solucion = " · ".join(f"fila {i + 1}: {' '.join(str(n) for n in fila)}"
                              for i, fila in enumerate(completo))
        return {
            "tipo": "cuadrado mágico",
            "enunciado": (f"Rellena los huecos con los números del {numeros[0]} al "
                          f"{numeros[-1]} (cada uno una vez) para que todas las filas, "
                          f"columnas y diagonales sumen {suma}.\n<pre>{dibujo}</pre>"),
            "solucion": solucion + ".",
        }
    return None


# -------------------------------------------------------------- general ---

GENERADORES = {
    "serie": serie_numerica,
    "ecuacion": ecuacion,
    "edades": edades,
    "cripto": criptoaritmetica,
    "cuadrado": cuadrado_magico,
}


def tipo_del_dia(hoy):
    """Rueda de tipos: cada día el siguiente (toordinal cuenta días)."""
    return TIPOS[hoy.toordinal() % len(TIPOS)]


def crear_acertijo(hoy):
    """Devuelve (acertijo, avisos). Si el del día falla, una ecuación."""
    tipo = tipo_del_dia(hoy)
    acertijo = GENERADORES[tipo](comun.aleatorio_del_dia(hoy, f"{ID}|{tipo}"))
    if acertijo:
        return acertijo, []
    reserva = ecuacion(comun.aleatorio_del_dia(hoy, f"{ID}|reserva"))
    return reserva, [f"no se pudo generar el acertijo de tipo {tipo}; va una ecuación"]


def generar(ctx):
    """El acertijo del día con la solución oculta en un spoiler."""
    hoy = ctx.get("hoy")
    if not isinstance(hoy, date):
        return None
    acertijo, avisos = crear_acertijo(hoy)
    if not acertijo:
        return {"texto": None, "avisos": avisos}
    # Todo el texto lo genera este archivo (números y nombres fijos), así que
    # no hay texto externo que escapar.
    texto = (f"<i>Hoy toca: {acertijo['tipo']}</i>\n{acertijo['enunciado']}\n"
             f"💡 Solución: <tg-spoiler>{acertijo['solucion']}</tg-spoiler>")
    return {"texto": texto, "avisos": avisos}
