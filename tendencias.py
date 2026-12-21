"""Tendencias de búsqueda en España: "De qué habla España hoy".

Los datos salen del RSS de tendencias de Google Trends. No es una API
oficial: puede cambiar o fallar, y por eso un fallo se convierte en un aviso y
nunca detiene el radar.

El XML se lee con xml.etree (librería estándar) y no con feedparser porque cada
tendencia trae varias noticias y feedparser solo conserva la última; aquí
queremos la primera, que es la que Google pone arriba.

Las funciones de análisis y de formato son puras (no usan red) para poder
probarlas con datos de ejemplo.
"""

import html
import re
import urllib.parse
import xml.etree.ElementTree as ET

import fuentes
from seguidos import normalizar


URL_TENDENCIAS = "https://trends.google.com/trending/rss?geo=ES"

# Espacio de nombres de las etiquetas propias de Google ("ht:approx_traffic",
# "ht:news_item"...). ElementTree las nombra con la URL entre llaves.
HT = "{https://trends.google.com/trending/rss}"

# Cuántas tendencias van en el mensaje.
MAXIMO_TENDENCIAS = 5

# Tope para el título de cada noticia: así el mensaje nunca se acerca al límite
# de 4.096 caracteres de Telegram aunque un medio use titulares enormes.
MAXIMO_TITULO = 200


def _texto(elemento, etiqueta, desescapar=True):
    """Texto de una etiqueta hija sin espacios sobrantes ("" si no existe)."""
    hijo = elemento.find(etiqueta)
    if hijo is None:
        return ""
    bruto = "".join(hijo.itertext())
    if not bruto:
        return ""
    limpio = " ".join(bruto.split())
    return html.unescape(limpio) if desescapar else limpio


def trafico_numerico(texto):
    """Convierte el tráfico aproximado ("20000+", "1,000+") en un número.

    Devuelve None si no hay ninguna cifra: así una tendencia con el tráfico
    ilegible no se cae, solo se ordena al final.
    """
    cifras = re.sub(r"\D", "", texto or "")
    return int(cifras) if cifras else None


def _enlace_valido(url):
    """True si la URL es absoluta http/https válida para Telegram."""
    if not isinstance(url, str):
        return False
    url = url.strip()
    if not url or "\\" in url:
        return False
    if any(
        c.isspace() or ord(c) < 32 or ord(c) == 127
        for c in url
    ):
        return False
    try:
        partes = urllib.parse.urlsplit(url)
        _ = partes.port
    except ValueError:
        return False
    return partes.scheme.lower() in ("http", "https") and bool(partes.hostname)


def _primera_noticia(item):
    """Primera noticia de la tendencia con título y enlace válido, o None."""
    for noticia in item.findall(f"{HT}news_item"):
        titulo = _texto(noticia, f"{HT}news_item_title")
        hijo_url = noticia.find(f"{HT}news_item_url")
        enlace = "".join(hijo_url.itertext()).strip() if hijo_url is not None else ""
        if titulo and _enlace_valido(enlace):
            return {
                "titulo": titulo,
                "enlace": enlace,
                "medio": _texto(noticia, f"{HT}news_item_source"),
            }
    return None


def extraer_tendencias(datos):
    """Convierte el XML del RSS en una lista de tendencias.

    Cada tendencia es un diccionario con `busqueda`, `trafico` (número o None)
    y `noticia` (diccionario con titulo, enlace y medio, o None). Las
    entradas sin búsqueda se ignoran. Si el XML está roto, ElementTree lanza
    ET.ParseError y quien llama decide qué hacer.
    """
    raiz = ET.fromstring(datos)
    tendencias = []
    for item in raiz.iter("item"):
        busqueda = _texto(item, "title")
        if not busqueda:
            continue
        tendencias.append(
            {
                "busqueda": busqueda,
                "trafico": trafico_numerico(_texto(item, f"{HT}approx_traffic")),
                "noticia": _primera_noticia(item),
            }
        )
    return tendencias


def _clave_busqueda(texto):
    """Clave sin tildes ni puntuación separadora ('garcía-page' == 'garcia page')."""
    sin_tildes = normalizar(texto)
    return " ".join(re.sub(r"[-_./]+", " ", sin_tildes).split())


def elegir_tendencias(tendencias, maximo=MAXIMO_TENDENCIAS):
    """Las `maximo` tendencias con más tráfico, sin repetir búsqueda.

    El orden es estable: con el mismo tráfico se respeta el del feed.
    """
    ordenadas = sorted(
        tendencias, key=lambda t: t["trafico"] or 0, reverse=True
    )
    elegidas = []
    vistas = set()
    for tendencia in ordenadas:
        clave = _clave_busqueda(tendencia["busqueda"])
        if not clave or clave in vistas:
            continue
        vistas.add(clave)
        elegidas.append(tendencia)
        if len(elegidas) == maximo:
            break
    return elegidas


def _trafico_legible(numero):
    """20000 -> "20.000+" (separador de miles español)."""
    return f"{numero:,}".replace(",", ".") + "+"


def _recortar(texto, limite=MAXIMO_TITULO):
    if len(texto) <= limite:
        return texto
    return texto[: limite - 1].rstrip() + "…"


def formatear_tendencias(tendencias):
    """Devuelve el texto HTML del mensaje, o None si no hay tendencias."""
    if not tendencias:
        return None

    lineas = ["<b>🔎 De qué habla España hoy</b>"]
    for numero, tendencia in enumerate(tendencias, start=1):
        lineas.append("")
        cabecera = (
            f"{numero}. <b>{html.escape(tendencia['busqueda'], quote=False)}</b>"
        )
        if tendencia["trafico"]:
            cabecera += f" ({_trafico_legible(tendencia['trafico'])} búsquedas)"
        lineas.append(cabecera)

        noticia = tendencia["noticia"]
        if noticia:
            titulo = html.escape(_recortar(noticia["titulo"]), quote=False)
            enlace = html.escape(noticia["enlace"], quote=True)
            linea = f'<a href="{enlace}">{titulo}</a>'
            if noticia["medio"]:
                linea += f" · {html.escape(noticia['medio'], quote=False)}"
            lineas.append(linea)
    return "\n".join(lineas)


def tendencias_de_hoy(descargar=fuentes.descargar_datos):
    """Devuelve (texto, aviso): el mensaje HTML o None, y un aviso o None.

    Descarga con la misma función que el radar (timeout, User-Agent, gzip y
    tope de tamaño). Cualquier fallo se devuelve como aviso.
    """
    datos, _codigo, motivo = descargar(URL_TENDENCIAS)
    if motivo:
        return None, f"Tendencias de Google: {motivo}"
    try:
        tendencias = extraer_tendencias(datos)
    except ET.ParseError as error:
        return None, f"Tendencias de Google: XML inválido ({error})"
    if not tendencias:
        return None, "Tendencias de Google: el feed no trae tendencias"
    return formatear_tendencias(elegir_tendencias(tendencias)), None
