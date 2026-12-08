"""Filtros de contenido del radar: qué noticias se descartan y por qué.

Incluye `excluir` por fuente, `temas_excluir` y los filtros editoriales
(comerciales, pasatiempos, quizzes, guías y ofertas de videojuegos). Es un
módulo puro: solo mira el título, el enlace, la fuente y la categoría.
"""

import re
import urllib.parse


def esta_excluida(noticia, excluir):
    """Devuelve True si algún texto aparece en el título o en el enlace.

    La comparación no distingue mayúsculas. Una lista vacía o ausente no
    excluye nada. Es una función pura: solo lee sus argumentos.
    """
    if not excluir:
        return False

    titulo = (noticia.get("titulo") or "").lower()
    enlace = (noticia.get("enlace") or "").lower()
    for texto in excluir:
        patron = texto.lower()
        if patron in titulo or patron in enlace:
            return True
    return False


def coincide_titulo_o_medio(noticia, textos):
    """Devuelve True si algún texto aparece en el título o en el medio.

    El medio es el nombre de la fuente (en las noticias de Google News, el
    medio real). La comparación no distingue mayúsculas, pero sí tildes. Una
    lista vacía o ausente no excluye nada.
    """
    if not textos:
        return False

    titulo = (noticia.get("titulo") or "").lower()
    medio = (noticia.get("fuente") or "").lower()
    for texto in textos:
        patron = texto.lower()
        if patron in titulo or patron in medio:
            return True
    return False


# Estos filtros son deliberadamente específicos. No se aplican palabras
# genéricas como "precio", "comprar", "oferta" o "gratis": esas palabras
# aparecen en noticias tecnológicas, económicas y deportivas que sí queremos.
RE_QUIZ_DEPORTES = re.compile(
    r"(?i)\b(quiz|quizzes|trivia|cuestionario|cuestionarios|"
    r"concurso de preguntas|concursos de preguntas|brainteaser)\b"
)

# Pasatiempos diarios (Wordle y sus soluciones) en cualquier categoría. Se usan
# expresiones concretas: "Connections" o "Strands" no se incluyen porque
# aparecen en noticias reales de IA ("human connections", "Strands Agents").
RE_PASATIEMPOS = re.compile(
    r"(?i)\bwordle\b|\bpalabra del d[ií]a\b"
    r"|\bsoluci[oó]n(?:es)? (?:para |de )?hoy\b"
)

# Directos / minuto a minuto: ruido en crónicas deportivas y portadas de bolsa
# que pierden valor a los minutos de publicarse.
RE_DIRECTO = re.compile(
    r"(?i)\ben directo\b|\bminuto a minuto\b|\blive blog\b|^\s*directo\s*[:|]"
)

# Videojuegos: guías que se publican con forma de noticia. Se miran solo al
# principio del título. "Cómo" y "Dónde" solo cuentan si les sigue una palabra
# en minúscula (un verbo: "Cómo conseguir…", "Dónde está…"); con un nombre
# propio es un reportaje ("Cómo Nintendo forjó…"). "Todos los…" solo cuenta con
# logros, trofeos, coleccionables o secretos: "Todos los anuncios del Indie
# World" es una noticia. Esta expresión distingue mayúsculas a propósito.
RE_GUIA_VIDEOJUEGOS = re.compile(
    r"^\s*(?:[Cc][oó]mo|[Dd][oó]nde)\s+[a-záéíóúüñ]"
    r"|(?i:^\s*gu[ií]as?\b|^\s*trucos?\b"
    r"|^\s*tod[oa]s l[oa]s (?:logros|trofeos|coleccionables|secretos)\b)"
)

# Excepciones de industria en videojuegos: una oferta de compra, adquisición o
# empleo no es un chollo de tienda.
RE_OFERTA_INDUSTRIA_VIDEOJUEGOS = re.compile(
    r"(?i)\bofertas?\s+(?:de\s+)?(?:compra|adquisici[oó]n|empleo|trabajo)\b"
    r"|\boferta\s+p[uú]blica\b"
)

# Tiendas: "rebaja" o "descuento" junto a una tienda es un chollo; junto al
# fabricante ("Sony rebaja el precio de PS5") es una noticia de la industria.
# GAME (la cadena de tiendas) solo en mayúsculas, para no confundirla con
# "Game Pass".
_TIENDAS = (
    r"(?:(?i:amazon|mediamarkt|ps store|playstation store|nintendo eshop|eshop"
    r"|steam|microsoft store|xbox store|el corte ingl[eé]s|carrefour|fnac"
    r"|aliexpress|instant gaming)|\bGAME\b)"
)

# Videojuegos: ofertas. Solo expresiones propias de chollos; "rebaja" o
# "descuento" a secas no bastan.
RE_OFERTA_VIDEOJUEGOS = re.compile(
    r"(?i:\ben oferta\b|\bofertas?\b|\bchollo|\bprecios? m[ií]nimos?\b"
    r"|\brebajad[oa]s\b|\blas rebajas\b|\brebajas de\b"
    r"|\b(?:black friday|prime day|cyber monday|days of play)\b"
    r"|\bmenos de \d[\d.,]* ?euros?\b|\bpor menos de\b.*\beuros?\b"
    r"|\d+ ?% de descuento|\bhasta (?:un |el )?\d+ ?%|\bll[eé]vate\b"
    r"|\bprecio reducido\b)"
    rf"|{_TIENDAS}.*(?i:\brebaj|\bdescuent)"
    rf"|(?i:\brebaj|\bdescuent)\w*.*{_TIENDAS}"
)

# En Gigantes el patrón de URL es la señal principal. Este título solo se usa
# como respaldo para promociones muy concretas de libros, regalos o sorteos.
# No incluye "suscripción" a propósito para no descartar noticias legítimas.
RE_PROMO_GIGANTES = re.compile(
    r"(?i)\b(gratis|gratuito|gratuita)\b.*\b(libro|promoci[oó]n|regalo|sorteo)\b"
)


def _host_y_ruta(url):
    """Devuelve (host, ruta) en minúsculas o ("", "") si la URL no es válida."""
    try:
        partes = urllib.parse.urlsplit(url)
    except ValueError:
        return "", ""

    host = (partes.hostname or "").lower().rstrip(".")
    return host, partes.path.lower()


def _es_dominio(host, dominio):
    """Indica si el host es el dominio indicado o un subdominio suyo."""
    return host == dominio or host.endswith("." + dominio)


def motivo_descarte_contenido(noticia):
    """Devuelve el motivo para descartar una noticia, o None si se mantiene.

    Se usan solo el título, el enlace y la categoría. No se analizan las
    descripciones porque contienen textos de patrocinio, avisos de producto y
    ofertas que no deben afectar a la selección.
    """
    host, ruta = _host_y_ruta(noticia.get("enlace") or "")
    titulo = noticia.get("titulo") or ""
    categoria = noticia.get("categoria") or ""

    # Comentarios personales de Hacker News publicados por Simon Willison.
    if _es_dominio(host, "simonwillison.net") and re.search(
        r"/hn-\d+/?$", ruta
    ):
        return "hacker_news"

    # Secciones comerciales identificadas por su URL estable.
    if _es_dominio(host, "xataka.com") and ruta.startswith("/seleccion/"):
        return "comercial"
    if _es_dominio(host, "marca.com") and ruta.startswith(
        "/regalos-promociones/"
    ):
        return "comercial"
    if _es_dominio(host, "gigantes.com"):
        if "gratis-suscripcion" in ruta or RE_PROMO_GIGANTES.search(titulo):
            return "comercial"

    # El Wordle y similares no son noticias, vengan de la fuente que vengan.
    if RE_PASATIEMPOS.search(titulo):
        return "pasatiempo"

    # Los quizzes deportivos se detectan solo por el título y la categoría.
    if categoria in ("futbol", "baloncesto", "nba") and RE_QUIZ_DEPORTES.search(
        titulo
    ):
        return "quiz"

    # Los directos / minuto a minuto pierden valor en un digest programado.
    if (
        categoria in ("futbol", "baloncesto", "nba", "actualidad_finanzas")
        and RE_DIRECTO.search(titulo)
    ):
        return "directo"

    # En videojuegos se busca la noticia de la industria: fuera guías y ofertas.
    if categoria == "videojuegos":
        if RE_GUIA_VIDEOJUEGOS.search(titulo):
            return "guia"
        if RE_OFERTA_VIDEOJUEGOS.search(
            titulo
        ) and not RE_OFERTA_INDUSTRIA_VIDEOJUEGOS.search(titulo):
            return "oferta"

    return None
