"""Limpieza de las descripciones de las noticias.

Quita coletillas, créditos de foto, etiquetas, enlaces internos, la
publicidad inicial de YouTube y el título repetido. Es un módulo puro: no
imprime ni usa red, así que se prueba con textos de ejemplo.
"""

import re
import urllib.parse


# Tienen que ser palabras enteras ("volver más" no contiene "ver más"). Con
# mayúscula es el texto de un enlace ("…su hija Xana Leer", así acaban Marca y
# El Mundo). En minúscula solo cuenta si va suelto, tras un punto o en otra
# línea: en "diez libros para leer" forma parte de la frase.
COLETILLAS = re.compile(
    r"(?:\s*(?<!\w)(?:Leer más|Leer la noticia|Seguir leyendo|Ver más|"
    r"Read more|Continue reading|Leer)"
    r"|(?:^|\n|(?<=[.!?…»:]))\s*(?i:leer más|leer la noticia|seguir leyendo|"
    r"ver más|read more|continue reading|leer))"
    r"\s*[.!…»›→]*\s*$"
)


# Estos patrones son deliberadamente específicos y se anclan al inicio o al
# final del texto. No se usan palabras genéricas que podrían aparecer en
# noticias legítimas.

# Noahpinion: la descripción empieza con "Photo by Nombre on Unsplash".
RE_CREDITO_FOTO = re.compile(
    r"^\s*Photo by [^\n]{1,80}? on Unsplash\b[\s.,;:|\-–—]*"
)

# Simon Willison: la última línea es "Tags: palabra, palabra…". Cada etiqueta
# tiene como mucho tres palabras, para no confundirla con una frase normal.
_ETIQUETA = r"[\w+#/-]+(?: [\w+#/-]+){0,2}"
RE_TAGS_FINAL = re.compile(
    r"(?:^|\n)[ \t]*Tags:[ \t]*" + _ETIQUETA + r"(?:,[ \t]*" + _ETIQUETA
    + r")*[ \t]*(?:…|\.\.\.)?[ \t]*$"
)

# Gigantes del Basket: líneas de enlace interno que empiezan por "Más: ".
RE_LINEA_MAS = re.compile(r"(?m)^[ \t]*Más: .*(?:\n|$)")


def quitar_boilerplate(texto):
    """Quita créditos, etiquetas, enlaces internos y coletillas habituales."""
    texto = RE_CREDITO_FOTO.sub("", texto)
    texto = RE_LINEA_MAS.sub("", texto)
    texto = RE_TAGS_FINAL.sub("", texto)
    # Al quitar líneas sueltas pueden quedar varias líneas en blanco seguidas.
    texto = re.sub(r"\n{3,}", "\n\n", texto).strip()
    return COLETILLAS.sub("", texto).rstrip()


# YouTube: las descripciones suelen empezar con párrafos de publicidad que
# llevan enlaces o hablan de un cupón. Una URL es http://, https:// o www.
RE_URL_EN_TEXTO = re.compile(r"(?i)\b(?:https?://|www\.)\S+")
RE_CUPON = re.compile(r"(?i)\bcup[oó]n(?:es)?\b")
# "━━━━━━━━": en YouTube separa el resumen del vídeo de los enlaces del canal.
# Las rayas valen en cualquier sitio; los signos corrientes, solo si ocupan la
# línea entera (en "el grito de p*****" los asteriscos son parte de la frase).
RE_SEPARADOR = re.compile(
    r"([─━═▬—])\1{4,}|^[ \t]*([_=*~•·-])\2{4,}[ \t]*$", re.MULTILINE
)
# Un resumen que comparte párrafo con un enlace: a partir de este largo, la
# línea se salva aunque el resto del párrafo sea publicidad.
MINIMO_LINEA_UTIL = 40


def _es_enlace_de_youtube(enlace):
    """Indica si el enlace es de youtube.com o de uno de sus subdominios."""
    try:
        host = urllib.parse.urlsplit(enlace or "").hostname or ""
    except ValueError:
        return False
    host = host.lower()
    return host == "youtube.com" or host.endswith(".youtube.com")


def quitar_publicidad_inicial_youtube(descripcion):
    """Quita los párrafos iniciales con una URL o la palabra "cupón".

    Se quita desde el principio hasta el primer párrafo que no los tenga; los
    párrafos posteriores no se tocan, aunque lleven URLs. Si todos coinciden,
    devuelve una descripción vacía.
    """
    parrafos = descripcion.strip().split("\n\n")
    primero_util = 0
    while primero_util < len(parrafos) and (
        RE_URL_EN_TEXTO.search(parrafos[primero_util])
        or RE_CUPON.search(parrafos[primero_util])
    ):
        primero_util += 1
    return "\n\n".join(parrafos[primero_util:]).strip()


def resumen_del_video(descripcion):
    """Primer trozo entre líneas separadoras que no es solo publicidad."""
    # Se cambia cada separador por uno fijo: split() con una expresión que
    # captura metería también el carácter repetido en la lista.
    trozos = RE_SEPARADOR.sub("\0", descripcion).split("\0")
    for trozo in trozos:
        util = quitar_publicidad_inicial_youtube(trozo)
        if not util and len(trozos) > 1:
            util = "\n".join(
                linea.strip() for linea in trozo.splitlines()
                if len(linea.strip()) >= MINIMO_LINEA_UTIL
                and not RE_URL_EN_TEXTO.search(linea) and not RE_CUPON.search(linea)
            )
        if util:
            return util
    return ""


def _empieza_repitiendo(texto, inicio):
    """True si `texto` empieza por `inicio` como palabras completas.

    Así "Sora" no se da por repetido en "Soraya…" ni "GPT-5" en "GPT-5.5…".
    """
    if not inicio or not texto.lower().startswith(inicio.lower()):
        return False
    resto = texto[len(inicio):]
    termina_en_letra = re.search(r"\w$", inicio)
    return not (termina_en_letra and re.match(r"\w|\.\d", resto))


def quitar_titulo_repetido(titulo, descripcion, fuente):
    """Quita el título inicial de la descripción y deja el resto útil."""
    titulo_cmp = " ".join(titulo.split())

    if fuente:
        fuente_cmp = fuente.strip()
        for separador in (" - ", " | "):
            sufijo = separador + fuente_cmp
            if titulo_cmp.lower().endswith(sufijo.lower()):
                titulo_cmp = titulo_cmp[: -len(sufijo)].rstrip()
                break

    # Simon Willison: "Release: " seguido del título. Solo se quita el prefijo
    # cuando lo que sigue es exactamente el título de la noticia.
    prefijo_release = "Release: "
    descripcion = descripcion.lstrip()
    if (
        descripcion.startswith(prefijo_release)
        and _empieza_repitiendo(descripcion[len(prefijo_release):], titulo_cmp)
    ):
        descripcion = descripcion[len(prefijo_release):]

    if not _empieza_repitiendo(descripcion, titulo_cmp):
        return descripcion.strip()

    resto = descripcion[len(titulo_cmp):].lstrip(" \t\r\n-–—:.,;|")
    if fuente:
        fuente_cmp = fuente.strip()
        if _empieza_repitiendo(resto, fuente_cmp):
            resto = resto[len(fuente_cmp):].lstrip(" \t\r\n-–—:.,;|")

    return resto.strip()


def limpiar_descripcion_noticia(titulo, descripcion, fuente, enlace=""):
    """Quita coletillas y título repetido, dejando el texto listo para mostrar.

    Si el `enlace` es de youtube.com, quita además la publicidad inicial.
    """
    descripcion = quitar_boilerplate(descripcion)
    if _es_enlace_de_youtube(enlace):
        descripcion = resumen_del_video(descripcion)
    return quitar_titulo_repetido(titulo, descripcion, fuente)
