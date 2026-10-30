"""Descarga de feeds RSS y normalización de sus entradas."""

import calendar
import gzip
import html
import urllib.error
import urllib.parse
import urllib.request

import feedparser


CABECERAS = {
    "User-Agent": "agente-noticias-personal/0.1 (uso personal, aprendizaje)"
}


def descargar_feed(url):
    """Descarga y analiza un feed.

    Devuelve (feed, None) si hay entradas utilizables o (None, motivo) si
    falla la red, la descarga o el análisis. bozo=1 con entradas es válido.
    """
    try:
        peticion = urllib.request.Request(url, headers=CABECERAS)
        # Pasamos bytes a feedparser para usar nuestro timeout y cabecera.
        with urllib.request.urlopen(peticion, timeout=15) as respuesta:
            datos = respuesta.read()
    except urllib.error.HTTPError as error:
        return None, f"HTTP {error.code}: {error.reason}"
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            return None, "Timeout de 15 segundos."
        return None, f"Error de conexión: {error.reason}"
    except TimeoutError:
        return None, "Timeout de 15 segundos."
    except OSError as error:
        return None, f"Error de red: {error}"
    except Exception as error:
        return None, f"Error inesperado al descargar: {error}"

    # Algunos servidores envían gzip sin que lo hayamos pedido.
    if datos[:2] == b"\x1f\x8b":
        try:
            datos = gzip.decompress(datos)
        except Exception as error:
            return None, f"No se pudo descomprimir la respuesta gzip: {error}"

    try:
        feed = feedparser.parse(datos)
    except Exception as error:
        return None, f"Error inesperado al analizar: {error}"

    entradas = getattr(feed, "entries", []) or []
    if not entradas:
        if getattr(feed, "bozo", False):
            error = getattr(feed, "bozo_exception", None)
            detalle = " ".join(str(error).split()) if error else "sin detalle"
            return None, f"XML inválido sin entradas ({detalle})."
        return None, "el feed no contiene entradas utilizables."

    return feed, None


def fecha_utc(entrada):
    """Devuelve la fecha de la entrada como timestamp UTC, o None.

    feedparser entrega las fechas como struct_time en UTC, por eso usamos
    calendar.timegm. Si la entrada no trae una fecha válida, no inventamos nada.
    """
    for campo in ("published_parsed", "updated_parsed"):
        fecha = entrada.get(campo)
        if not fecha:
            continue
        try:
            return calendar.timegm(fecha)
        except (TypeError, ValueError, OverflowError):
            continue
    return None


def normalizar_entrada(entrada, fuente, categoria, tipo, idioma, limpiar):
    """Convierte una entrada de feedparser en una noticia normalizada.

    Guardamos también las fechas crudas de feedparser para poder reutilizar
    filtrar_por_antigüedad() de noticias.py sin modificarla.
    """
    return {
        "titulo": " ".join(
            html.unescape(entrada.get("title") or "").split()
        )
        or "(sin título)",
        "enlace": entrada.get("link") or "(sin enlace)",
        "fuente": fuente,
        "categoria": categoria,
        "fecha": fecha_utc(entrada),
        "descripcion": limpiar(
            entrada.get("summary") or entrada.get("description")
        ),
        "tipo": tipo,
        "idioma": idioma,
        "published_parsed": entrada.get("published_parsed"),
        "updated_parsed": entrada.get("updated_parsed"),
    }


def clave_enlace(url):
    """Clave de un enlace: minúsculas en esquema/host, sin fragmento,
    sin barra final ni parámetros de seguimiento."""
    partes = urllib.parse.urlsplit(url)
    parametros = urllib.parse.parse_qsl(partes.query, keep_blank_values=True)

    limpios = []
    for nombre, valor in parametros:
        nombre_min = nombre.lower()
        if nombre_min.startswith("utm_"):
            continue
        if nombre_min in ("at_medium", "at_campaign"):
            continue
        limpios.append((nombre, valor))

    return urllib.parse.urlunsplit(
        (
            partes.scheme.lower(),
            partes.netloc.lower(),
            partes.path.rstrip("/"),
            urllib.parse.urlencode(limpios),
            "",
        )
    )


def clave_titulo(titulo):
    """Clave de un título: minúsculas y espacios colapsados."""
    return " ".join(titulo.lower().split())
