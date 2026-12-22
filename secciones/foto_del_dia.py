"""Foto del día de Wikimedia Commons.

Fuente: el feed "featured" de la Wikipedia en español (API REST pública y sin
clave): https://es.wikipedia.org/api/rest_v1/feed/featured/AAAA/MM/DD
Su campo "image" es la imagen del día de Commons, con descripción en español,
autor y licencia.

La sección devuelve la clave "imagen" para que el boletín la mande como foto
con el texto de pie (caption, máximo 1024 caracteres con el título).
"""

import html
import re
import urllib.parse

from secciones import comun


ID = "foto_del_dia"
TITULO = "📸 Foto del día"
DESCRIPCION = "Imagen del día de Wikimedia Commons con su descripción y autor"
MOMENTOS = ("manana",)
ORDEN = 5

URL = "https://es.wikipedia.org/api/rest_v1/feed/featured/{anio:04d}/{mes:02d}/{dia:02d}"

ANCHO = 1280                 # ancho de la foto que pedimos a Commons
MAXIMO_DESCRIPCION = 350     # caracteres de la descripción
MAXIMO_AUTOR = 80
EXTENSIONES_FOTO = (".jpg", ".jpeg", ".png")
COMMONS = "https://commons.wikimedia.org/wiki/"


def como_dict(valor):
    """El valor si es un diccionario; si no, uno vacío (datos mal formados)."""
    return valor if isinstance(valor, dict) else {}


def quitar_html(texto):
    """Quita etiquetas HTML y espacios sobrantes (por si llega texto con HTML).

    Solo acepta textos: un número o una lista mal colocados no deben acabar
    en el pie de foto. Las entidades ("&amp;") se convierten en su carácter
    para que luego comun.escapar no las escape dos veces.
    """
    if not isinstance(texto, str):
        return ""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", texto)).split())


def sin_parametros(url):
    """Quita la parte '?utm_source=…' que añade la API (no hace falta)."""
    return url.split("?", 1)[0] if isinstance(url, str) else url


def url_imagen(imagen):
    """Elige una URL de la foto de unos 1280 px de ancho. None si no hay.

    Commons genera miniaturas cambiando el número de "960px-" en la ruta.
    1280 es uno de sus anchos estándar. Si el original ya es pequeño y es
    JPG o PNG, usamos el original; si no, la miniatura tal cual venga.
    """
    miniatura = sin_parametros(como_dict(imagen.get("thumbnail")).get("source"))
    original = como_dict(imagen.get("image"))
    url_original = sin_parametros(original.get("source"))
    ancho_original = original.get("width")
    if isinstance(ancho_original, bool) or not isinstance(ancho_original, int):
        ancho_original = 0

    candidatas = []
    if isinstance(miniatura, str) and ancho_original > ANCHO and re.search(r"/\d+px-", miniatura):
        candidatas.append(re.sub(r"/\d+px-", f"/{ANCHO}px-", miniatura, count=1))
    elif isinstance(url_original, str) and 0 < ancho_original <= ANCHO \
            and url_original.lower().endswith(EXTENSIONES_FOTO):
        candidatas.append(url_original)
    candidatas.append(miniatura)
    # La primera que pase comun.url_segura (http/https y sin comillas ni
    # "<>"): si la preferida viene rara, la miniatura tal cual sirve igual.
    for candidata in candidatas:
        segura = comun.url_segura(candidata)
        if segura:
            return segura
    return None


def descripcion_de(imagen):
    """Descripción en español: la del campo "description" o el pie en español."""
    texto = quitar_html(como_dict(imagen.get("description")).get("text"))
    if not texto:
        captions = como_dict(como_dict(imagen.get("structured")).get("captions"))
        texto = quitar_html(captions.get("es"))
    return comun.recortar(texto, MAXIMO_DESCRIPCION)


def pagina_del_archivo(imagen):
    """Página de Commons de la foto, donde están el autor y la licencia.

    Se usa "file_page"; si falta o no es segura, se construye con el título
    del archivo ("File:Nombre.jpg"). None si tampoco hay título.
    """
    pagina = comun.url_segura(imagen.get("file_page"))
    if pagina:
        return pagina
    titulo = imagen.get("title")
    if isinstance(titulo, str) and titulo.strip():
        return comun.url_segura(COMMONS + urllib.parse.quote(titulo.strip().replace(" ", "_"), safe=":"))
    return None


def credito_de(imagen):
    """'📷 Autor · CC BY-SA 4.0 · Wikimedia Commons' (con enlace al archivo).

    Las licencias libres obligan a citar autor y licencia; si el feed no los
    trae, se dice y se enlaza la página del archivo, que siempre los tiene.
    """
    autor = comun.recortar(quitar_html(como_dict(imagen.get("artist")).get("text")), MAXIMO_AUTOR)
    licencia = comun.recortar(quitar_html(como_dict(imagen.get("license")).get("type")), 40)
    partes = [
        comun.escapar(autor or "autor no indicado"),
        comun.escapar(licencia or "licencia en Commons"),
        comun.enlace(pagina_del_archivo(imagen), "Wikimedia Commons"),
    ]
    return "📷 " + " · ".join(partes)


def generar(ctx):
    """Foto del día de hoy; si falla la descarga, solo avisos."""
    hoy = ctx["hoy"]
    url = URL.format(anio=hoy.year, mes=hoy.month, dia=hoy.day)
    datos, motivo = ctx["descargar_json"](url)
    if motivo:
        return {"texto": None, "avisos": [f"Wikipedia: {motivo}"]}
    imagen = datos.get("image") if isinstance(datos, dict) else None
    if not isinstance(imagen, dict):
        return {"texto": None, "avisos": ["Wikipedia: hoy el feed no trae foto del día"]}

    foto = url_imagen(imagen)
    if not foto:
        return {"texto": None, "avisos": ["Wikipedia: la foto del día no tiene una URL válida"]}

    lineas = []
    descripcion = descripcion_de(imagen)
    if descripcion:
        lineas.append(f"<i>{comun.escapar(descripcion)}</i>")
    lineas.append(credito_de(imagen))
    return {"texto": "\n".join(lineas), "imagen": foto, "avisos": []}
