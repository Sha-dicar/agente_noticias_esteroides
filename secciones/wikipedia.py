"""Lo más leído ayer en la Wikipedia en español.

Fuente: el feed "featured" de la Wikipedia en español (API REST pública y sin
clave): https://es.wikipedia.org/api/rest_v1/feed/featured/AAAA/MM/DD
El feed de hoy trae en "mostread" los artículos más vistos de AYER, y en "tfa"
el artículo destacado (no todos los días lo trae). Si el feed de hoy aún no
trae "mostread" (pasa justo después de medianoche), se usa el de ayer.

La sección `foto_del_dia` descarga el mismo feed: las secciones no comparten
descargas entre sí, así que cada una hace la suya (unos 200 KB).
"""

import html
import math
import re
import unicodedata
from datetime import date, timedelta

from secciones import comun


ID = "wikipedia"
TITULO = "📚 Lo más leído en la Wikipedia"
DESCRIPCION = "Los 5 artículos más vistos ayer en la Wikipedia en español"
MOMENTOS = ("noche",)
ORDEN = 60

URL = "https://es.wikipedia.org/api/rest_v1/feed/featured/{anio:04d}/{mes:02d}/{dia:02d}"

MAXIMO = 5
MAXIMO_DESCRIPCION = 70
MAXIMO_EXTRACTO = 160

# Páginas que no son "noticia": portada, páginas especiales y las que suben
# por tráfico automático o de contenido adulto, que no aportan nada.
PREFIJOS_EXCLUIDOS = (
    "Especial:", "Wikipedia:", "Archivo:", "Ayuda:", "Usuario:", "Portal:",
    "Categoría:", "Plantilla:",
)
# Se comparan en minúsculas y sin tildes (ver `normalizar`).
TITULOS_EXCLUIDOS = {
    "portada", "wikipedia", "xxx", "pornografia", "sexo", "pornhub",
    "xvideos", "xhamster", "onlyfans", "sexo anal", "sexo oral", "pene",
    "vagina", "vulva", "clitoris", "masturbacion", "felacion", "coito",
    "orgasmo", "posturas sexuales", "posiciones sexuales", "kamasutra",
    "cunnilingus", "anilingus", "eyaculacion", "fetichismo sexual",
}
# Trozos que, si aparecen en el título o en la descripción corta (la de
# Wikidata, p. ej. "actriz pornográfica estadounidense"), delatan contenido
# adulto. Son trozos de palabra: "pornogr" vale para pornografía/pornográfico.
TROZOS_ADULTOS = (
    "porn", "xxx", "hentai", "onlyfans", "xvideos", "xhamster", "erotic",
    "contenido para adultos", "contenido adulto", "cine para adultos",
    "peliculas para adultos", "modelo de webcam", "camgirl", "prostitu",
)


def como_dict(valor):
    """El valor si es un diccionario; si no, uno vacío (datos mal formados)."""
    return valor if isinstance(valor, dict) else {}


def como_texto(valor):
    """El valor si es un texto; si no, "" (un número o lista no es un título)."""
    return valor if isinstance(valor, str) else ""


def quitar_html(texto):
    """Quita etiquetas HTML, entidades y espacios sobrantes."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", como_texto(texto))).split())


def normalizar(texto):
    """Minúsculas y sin tildes, para comparar 'Pornografía' con 'pornografia'."""
    descompuesto = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in descompuesto if not unicodedata.combining(c))


def titulo_de(articulo):
    """Título legible: 'Avengers: Doomsday' (sin guiones bajos)."""
    titulo = (
        como_texto(articulo.get("normalizedtitle"))
        or como_texto(como_dict(articulo.get("titles")).get("normalized"))
        or como_texto(articulo.get("title")).replace("_", " ")
    )
    return " ".join(titulo.split())


def enlace_de(articulo):
    """URL de la página en la web de escritorio (o None)."""
    return como_dict(como_dict(articulo.get("content_urls")).get("desktop")).get("page")


def es_adulto(articulo):
    """True si el título o la descripción apuntan a contenido adulto.

    El top de la Wikipedia lo infla a veces el tráfico hacia páginas de
    sexo o de actrices porno; no queremos eso en un boletín diario.
    """
    titulo = normalizar(titulo_de(articulo))
    descripcion = normalizar(quitar_html(articulo.get("description")))
    if titulo in TITULOS_EXCLUIDOS:
        return True
    return any(trozo in titulo or trozo in descripcion for trozo in TROZOS_ADULTOS)


def es_valido(articulo):
    """True si el artículo es un artículo normal y no una página genérica."""
    if not isinstance(articulo, dict):
        return False
    titulo = titulo_de(articulo)
    if not titulo or titulo.startswith(PREFIJOS_EXCLUIDOS):
        return False
    if es_adulto(articulo):
        return False
    espacio = articulo.get("namespace")
    if isinstance(espacio, dict) and espacio.get("id") not in (0, None):
        return False
    # Las páginas de desambiguación ("XXX puede referirse a…") no interesan.
    if articulo.get("type") == "disambiguation":
        return False
    visitas = articulo.get("views")
    return (isinstance(visitas, (int, float)) and not isinstance(visitas, bool)
            and math.isfinite(visitas) and visitas > 0)


def mas_leidos(datos):
    """Los MAXIMO artículos más vistos y válidos, ordenados por visitas."""
    articulos = como_dict(como_dict(datos).get("mostread")).get("articles")
    if not isinstance(articulos, list):
        return []
    validos = [a for a in articulos if es_valido(a)]
    validos.sort(key=lambda a: a["views"], reverse=True)
    return validos[:MAXIMO]


def fecha_de_los_datos(datos, hoy):
    """Día al que se refieren las visitas (campo "date", p. ej. '2026-12-19Z')."""
    texto = como_texto(como_dict(como_dict(datos).get("mostread")).get("date"))
    try:
        return date.fromisoformat(texto.rstrip("Z")[:10])
    except ValueError:
        return hoy - timedelta(days=1)


def linea_articulo(posicion, articulo):
    """'1. Título — 39.581 visitas' y debajo la descripción corta en cursiva."""
    linea = (
        f"{posicion}. {comun.enlace(enlace_de(articulo), titulo_de(articulo))} — "
        f"{comun.numero(articulo['views'])} visitas"
    )
    descripcion = comun.recortar(quitar_html(articulo.get("description")), MAXIMO_DESCRIPCION)
    if descripcion:
        linea += f"\n   <i>{comun.escapar(descripcion)}</i>"
    return linea


def linea_destacado(tfa):
    """'⭐ Artículo destacado: Título — extracto' o '' si no hay."""
    if not isinstance(tfa, dict):
        return ""
    titulo = titulo_de(tfa)
    if not titulo:
        return ""
    linea = f"⭐ <b>Artículo destacado:</b> {comun.enlace(enlace_de(tfa), titulo)}"
    extracto = comun.recortar(quitar_html(tfa.get("extract")), MAXIMO_EXTRACTO)
    if extracto:
        linea += f" — {comun.escapar(extracto)}"
    return linea


def generar(ctx):
    """Top 5 de ayer y el artículo destacado; solo avisos si falla."""
    hoy = ctx["hoy"]
    datos, motivo = ctx["descargar_json"](URL.format(anio=hoy.year, mes=hoy.month, dia=hoy.day))
    if motivo:
        return {"texto": None, "avisos": [f"Wikipedia: {motivo}"]}
    if not isinstance(datos, dict):
        return {"texto": None, "avisos": ["Wikipedia: respuesta con formato inesperado"]}

    top = mas_leidos(datos)
    if not top:
        # Justo después de medianoche (o si Wikipedia va con retraso) el feed
        # de hoy aún no trae lo más leído: probamos con el de ayer, que trae
        # el de anteayer. Es una segunda descarga solo en ese caso.
        ayer = hoy - timedelta(days=1)
        anterior, motivo = ctx["descargar_json"](URL.format(anio=ayer.year, mes=ayer.month, dia=ayer.day))
        if not motivo and isinstance(anterior, dict) and mas_leidos(anterior):
            datos = dict(datos, mostread=anterior.get("mostread"))
            top = mas_leidos(datos)
    destacado = linea_destacado(datos.get("tfa"))
    if not top and not destacado:
        return {"texto": None, "avisos": ["Wikipedia: el feed no trae lo más leído"]}

    lineas = []
    if top:
        dia = fecha_de_los_datos(datos, hoy)
        cuando = "Ayer," if dia == hoy - timedelta(days=1) else "El"
        lineas.append(f"<i>{cuando} {comun.fecha_legible(dia)}</i>")
        lineas.extend(linea_articulo(i, a) for i, a in enumerate(top, start=1))
    if destacado:
        if lineas:
            lineas.append("")
        lineas.append(destacado)
    return {"texto": "\n".join(lineas), "avisos": []}
