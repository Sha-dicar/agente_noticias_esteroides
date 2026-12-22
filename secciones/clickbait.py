"""Radar de clickbait: los titulares del día que más "pescan" clics.

No usa la red. Puntúa cada titular del radar con reglas sencillas y a la
vista (ver REGLAS más abajo) y enseña los 3 con más puntos, con la razón.
Solo salen los que llegan a UMBRAL: si ninguno llega, la sección no sale.
Es un juego, no un juicio: un "¿?" o un "brutal" no hacen mala una noticia.
"""

import re
import unicodedata

from secciones import comun


ID = "clickbait"
TITULO = "🎣 Radar de clickbait"
DESCRIPCION = "Los titulares del día con más pinta de cebo para clics, y por qué"
MOMENTOS = ("noche",)
ORDEN = 68

UMBRAL = 3
MAXIMO_TITULARES = 3
MAXIMO_TITULAR = 110

# Puntos de cada regla (se explican en el pie del mensaje).
PUNTOS_FRASE = 3
PUNTOS_MAYUSCULAS = 2
PUNTOS_LISTA = 2
PUNTOS_INTENSA = 1
MAXIMO_INTENSAS = 2
MAXIMO_EXCLAMACIONES = 2
# "Gritar" es escribir en mayúsculas al menos dos palabras seguidas que sumen
# 10 letras o más ("ÚLTIMA HORA", "NO TE LO VAS A CREER"). Una sola palabra no
# basta: hay muchas siglas y marcas largas (NVIDIA, AEMET, UNESCO, KOTOR), y
# con 10 letras tampoco saltan "EN DIRECTO" ni "NVIDIA RTX".
LETRAS_MAYUSCULAS = 10

# Frases gancho que prometen algo sin contarlo. (texto, puntos): las más
# suaves y frecuentes ("así es…") valen menos.
FRASES_GANCHO = (
    ("no creerás", PUNTOS_FRASE),
    ("no te lo vas a creer", PUNTOS_FRASE),
    ("no vas a creer", PUNTOS_FRASE),
    ("lo que pasó después", PUNTOS_FRASE),
    ("te sorprenderá", PUNTOS_FRASE),
    ("esto es lo que", PUNTOS_FRASE),
    ("la razón por la que", PUNTOS_FRASE),
    ("el motivo por el que", PUNTOS_FRASE),
    ("que nadie te cuenta", PUNTOS_FRASE),
    ("nadie esperaba", PUNTOS_FRASE),
    ("tienes que ver", PUNTOS_FRASE),
    ("deberías saber", 2),
    ("lo que debes saber", 2),
    ("así es", 2),
    ("así son", 2),
    ("you won't believe", PUNTOS_FRASE),
    ("what happened next", PUNTOS_FRASE),
    ("here's why", 2),
    ("this is why", 2),
)

# Palabras exageradas típicas del cebo.
PALABRAS_INTENSAS = (
    "increíble", "brutal", "polémica", "bombazo", "escándalo", "impactante",
    "alucinante", "locura", "épico", "demoledor", "humillación", "zasca",
    "viral", "insólito",
)

# "7 cosas", "10 razones"... los titulares-lista.
PALABRAS_LISTA = (
    "cosas", "razones", "claves", "trucos", "formas", "motivos", "maneras",
    "consejos", "secretos", "errores", "señales", "things", "reasons", "ways",
    "tips",
)


def sin_tildes(texto):
    """Minúsculas, sin tildes y con apóstrofo recto, para comparar sin líos."""
    texto = unicodedata.normalize("NFKD", texto.lower().replace("’", "'"))
    return "".join(c for c in texto if not unicodedata.combining(c))


def patron(frase):
    """Expresión regular que busca la frase como palabras completas."""
    return re.compile(r"(?<!\w)" + re.escape(sin_tildes(frase)) + r"(?!\w)")


# Las expresiones se preparan una sola vez al importar el módulo.
_FRASES = [(patron(frase), frase, puntos) for frase, puntos in FRASES_GANCHO]
_INTENSAS = [(patron(palabra), palabra) for palabra in PALABRAS_INTENSAS]
_LISTA = re.compile(
    r"(?<!\w)\d{1,2}\s+(" + "|".join(sin_tildes(p) for p in PALABRAS_LISTA) + r")(?!\w)"
)


def grita_en_mayusculas(titulo):
    """True si hay dos o más palabras seguidas en mayúsculas con 10+ letras."""
    letras = 0      # letras del tramo actual de palabras en mayúsculas
    seguidas = 0    # cuántas palabras lleva ese tramo
    for palabra in re.findall(r"[^\W\d_]+", titulo):
        if palabra.isupper():
            letras += len(palabra)
            seguidas += 1
            if seguidas >= 2 and letras >= LETRAS_MAYUSCULAS:
                return True
        else:
            # Una palabra normal corta el tramo.
            letras = 0
            seguidas = 0
    return False


def puntuar(titulo):
    """Devuelve (puntos, razones) de un titular según las reglas."""
    if not isinstance(titulo, str) or not titulo.strip():
        return 0, []
    normal = sin_tildes(titulo)
    puntos = 0
    razones = []

    for expresion, frase, valor in _FRASES:
        if expresion.search(normal):
            puntos += valor
            razones.append(f"frase gancho «{frase}»")

    if _LISTA.search(normal):
        puntos += PUNTOS_LISTA
        razones.append("titular-lista")

    if grita_en_mayusculas(titulo):
        puntos += PUNTOS_MAYUSCULAS
        razones.append("MAYÚSCULAS")

    intensas = [palabra for expresion, palabra in _INTENSAS if expresion.search(normal)]
    if intensas:
        puntos += min(len(intensas), MAXIMO_INTENSAS) * PUNTOS_INTENSA
        razones.append("«" + "», «".join(intensas[:MAXIMO_INTENSAS]) + "»")

    exclamaciones = titulo.count("!")
    if exclamaciones:
        puntos += min(exclamaciones, MAXIMO_EXCLAMACIONES)
        razones.append("exclamaciones" if exclamaciones > 1 else "exclamación")
    if "?" in titulo:
        puntos += 1
        razones.append("pregunta")
    return puntos, razones


def noticias_del_radar(radar):
    """Devuelve la lista de noticias (diccionarios) del radar, o []."""
    if not isinstance(radar, dict):
        return []
    noticias = []
    for categoria in radar.get("categorias") or []:
        if isinstance(categoria, dict):
            noticias.extend(n for n in categoria.get("noticias") or [] if isinstance(n, dict))
    return noticias


def generar(ctx):
    """Los 3 titulares más "cebo" que superan el umbral, o None."""
    puntuadas = []
    vistos = set()
    for noticia in noticias_del_radar(ctx.get("radar")):
        titulo = noticia.get("titulo")
        puntos, razones = puntuar(titulo)
        # El mismo titular en dos categorías solo cuenta una vez.
        if puntos >= UMBRAL and titulo not in vistos:
            vistos.add(titulo)
            puntuadas.append((puntos, titulo, razones, noticia))
    if not puntuadas:
        return None
    # Más puntos primero; a igualdad, por titular (resultado determinista).
    puntuadas.sort(key=lambda t: (-t[0], t[1]))

    lineas = []
    for puesto, (puntos, titulo, razones, noticia) in enumerate(
            puntuadas[:MAXIMO_TITULARES], start=1):
        titular = comun.recortar(titulo, MAXIMO_TITULAR)
        linea = f"{puesto}. {comun.enlace(noticia.get('enlace'), titular)}"
        fuente = noticia.get("fuente")
        if isinstance(fuente, str) and fuente.strip():
            linea += f" — <i>{comun.escapar(fuente)}</i>"
        linea += f"\n   🎣 {puntos} pts: {comun.escapar(', '.join(razones))}"
        lineas.append(linea)
    pie = ("<i>Frase gancho 2-3 pts, MAYÚSCULAS y lista 2, palabra exagerada, "
           "«!» y «?» 1. Salen desde 3.</i>")
    return {"texto": "\n".join(lineas) + "\n" + pie, "avisos": []}
