"""Utilidades compartidas por las secciones.

Todo aquí es pequeño y sin estado, para que cada sección lo pueda usar sin
dependencias raras y los tests puedan sustituir la red con funciones falsas.
"""

import hashlib
import html
import json
import math
import os
import random
import urllib.parse

import fuentes


# Tope de descarga de las secciones: suficiente para cualquier API pequeña y
# evita que una respuesta enorme llene la memoria del runner de GitHub.
LIMITE_BYTES = 4 * 1024 * 1024

CARPETA_ESTATICOS = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "datos_estaticos",
)

DIAS_SEMANA = (
    "lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo",
)
MESES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
    "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)


def descargar_texto(url, limite_bytes=LIMITE_BYTES):
    """Descarga una URL como texto UTF-8. Devuelve (texto, motivo).

    Reutiliza `fuentes.descargar_datos` para compartir timeout, User-Agent y
    descompresión gzip acotada con el resto del proyecto.
    """
    datos, _codigo, motivo = fuentes.descargar_datos(url, limite_bytes=limite_bytes)
    if motivo:
        return None, motivo
    # "utf-8-sig" quita el BOM que anteponen algunas APIs (rompería el JSON).
    return datos.decode("utf-8-sig", errors="replace"), None


def descargar_json(url, limite_bytes=LIMITE_BYTES):
    """Descarga y analiza un JSON. Devuelve (datos, motivo)."""
    texto, motivo = descargar_texto(url, limite_bytes)
    if motivo:
        return None, motivo
    try:
        return json.loads(texto), None
    except (ValueError, RecursionError) as error:
        return None, f"JSON inválido: {error}"


def escapar(texto):
    """Escapa texto externo para meterlo en HTML de Telegram."""
    return html.escape(str(texto if texto is not None else ""), quote=False)


def url_segura(url):
    """Devuelve la URL si es http(s) y no tiene caracteres peligrosos, o None."""
    if not isinstance(url, str):
        return None
    url = url.strip()
    if not url or any(c in url for c in ' "<>\\\n\r\t'):
        return None
    try:
        partes = urllib.parse.urlsplit(url)
    except ValueError:  # por ejemplo "https://[roto"
        return None
    if partes.scheme not in ("http", "https") or not partes.netloc:
        return None
    return url


def enlace(url, texto):
    """Crea un enlace HTML seguro; si la URL no vale, devuelve solo el texto."""
    segura = url_segura(url)
    if not segura:
        return escapar(texto)
    return f'<a href="{html.escape(segura, quote=True)}">{escapar(texto)}</a>'


def recortar(texto, maximo):
    """Recorta texto plano a `maximo` caracteres cortando por palabra."""
    texto = " ".join(str(texto or "").split())
    if len(texto) <= maximo:
        return texto
    corte = texto[: maximo - 1].rsplit(" ", 1)[0]
    return (corte or texto[: maximo - 1]).rstrip(" ,.;:") + "…"


def aleatorio_del_dia(hoy, sal=""):
    """Generador aleatorio fijo por fecha (y sal): misma elección todo el día.

    Así, si el workflow se repite o se simula antes, sale lo mismo y es fácil
    de probar. La sal distingue secciones para que no elijan "a la par".
    """
    semilla = hashlib.sha256(f"{hoy.isoformat()}|{sal}".encode()).hexdigest()
    return random.Random(int(semilla[:16], 16))


def elegir_del_dia(lista, hoy, sal=""):
    """Elige un elemento de la lista, fijo para cada fecha. None si está vacía."""
    if not lista:
        return None
    return aleatorio_del_dia(hoy, sal).choice(list(lista))


def fecha_legible(dia):
    """'lunes 21 de diciembre'."""
    return f"{DIAS_SEMANA[dia.weekday()]} {dia.day} de {MESES[dia.month - 1]}"


def cargar_estatico(nombre):
    """Lee un JSON de la carpeta datos_estaticos/. Devuelve (datos, motivo)."""
    ruta = os.path.join(CARPETA_ESTATICOS, nombre)
    try:
        with open(ruta, encoding="utf-8") as archivo:
            return json.load(archivo), None
    except (OSError, ValueError) as error:
        return None, f"no se pudo leer {nombre}: {error}"


def numero_finito(valor):
    """Convierte a float, o None si no es un número utilizable (texto, NaN...)."""
    if isinstance(valor, bool):
        return None
    try:
        valor = float(valor)
    except (TypeError, ValueError, OverflowError):
        return None
    return valor if math.isfinite(valor) else None


def cantidad_con_nombre(cantidad, singular, plural):
    """'1 año' o '3 años'."""
    return f"{cantidad} {singular if cantidad == 1 else plural}"


def numero(valor, decimales=0):
    """Formatea un número al estilo español: 1.234,5."""
    try:
        valor = float(valor)
    except (TypeError, ValueError):
        return "?"
    if not math.isfinite(valor):  # NaN o infinito
        return "?"
    # "+ 0.0" convierte el "-0" que deja el redondeo en un "0" normal.
    texto = f"{round(valor, decimales) + 0.0:,.{decimales}f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")
