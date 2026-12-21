"""Efeméride del día: "Tal día como hoy" de deporte o tecnología.

Los datos salen del servicio de efemérides de la Wikipedia en español (la
misma información de su portada "Tal día como hoy"). Un fallo se convierte en
un aviso y nunca detiene el radar.

Cada acontecimiento trae los artículos relacionados con una descripción corta
("videoconsola producida por Nintendo", "club de fútbol chileno"). Se
clasifica por esas descripciones y no por el texto del acontecimiento porque
el texto menciona lugares ("en el estadio…") que darían falsos positivos.

Las funciones de análisis y de formato son puras (no usan red).
"""

import datetime
import html
import json
import random
import re

import fuentes
from seguidos import normalizar


URL_EFEMERIDES = (
    "https://es.wikipedia.org/api/rest_v1/feed/onthisday/events/{mes:02d}/{dia:02d}"
)

# Palabras/frases completas (se buscan con límites de palabra \b para que
# "nasa" no coincida con "quinasa" ni "apple" con "pineapple") y raíces
# (prefijo \b, para cubrir derivados como "baloncestista" u "informática").
PALABRAS_DEPORTE = (
    "futbol",
    "club deportivo",
    "fifa",
    "uefa",
    "copa mundial",
    "nba",
    "tenis",
    "formula 1",
    "atletismo",
    "deportista",
    "multideportivo",
    "campeonato",
    "real madrid",
)
RAICES_DEPORTE = (
    "baloncest",
    "olimpic",
    "ciclis",
)
PALABRAS_TECNOLOGIA = (
    "videoconsola",
    "videojuego",
    "ordenador",
    "computadora",
    "internet",
    "software",
    "sistema operativo",
    "telefono movil",
    "inteligencia artificial",
    "microsoft",
    "apple",
    "nintendo",
    "nasa",
    "agencia espacial",
    "sonda espacial",
    "dispositivo que se envia al espacio",
    "satelite artificial",
    "nave espacial",
    "transbordador espacial",
    "telescopio",
    "estacion espacial",
    "astronauta",
    "cosmonauta",
    # No "planeta" a secas: coincidiría con la editorial Planeta.
    "planeta del sistema solar",
)
RAICES_TECNOLOGIA = (
    "informatic",
)


def _compilar_patron(palabras, raices):
    partes = [rf"\b{re.escape(p)}\b" for p in palabras]
    partes.extend(rf"\b{re.escape(r)}" for r in raices)
    return re.compile("|".join(partes))


_RE_DEPORTE = _compilar_patron(PALABRAS_DEPORTE, RAICES_DEPORTE)
_RE_TECNOLOGIA = _compilar_patron(PALABRAS_TECNOLOGIA, RAICES_TECNOLOGIA)

MESES = (
    "ene", "feb", "mar", "abr", "may", "jun",
    "jul", "ago", "sep", "oct", "nov", "dic",
)


def tema_de(descripcion):
    """Devuelve "deporte", "tecnologia" o None según la descripción."""
    texto = normalizar(descripcion)
    if _RE_DEPORTE.search(texto):
        return "deporte"
    if _RE_TECNOLOGIA.search(texto):
        return "tecnologia"
    return None


def _enlace_de(pagina):
    """URL del artículo en Wikipedia, o None si no viene una http(s)."""
    try:
        enlace = pagina["content_urls"]["desktop"]["page"]
    except (KeyError, TypeError):
        return None
    if isinstance(enlace, str) and enlace.startswith(("https://", "http://")):
        return enlace
    return None


def extraer_efemerides(datos):
    """Acontecimientos de deporte o tecnología de la respuesta de Wikipedia.

    Cada uno es un diccionario con año, texto, tema, articulo (título del
    artículo que lo clasificó) y enlace. Se descartan los que traen restos de
    formato de Wikipedia ("[[", "]]" o "{{"), que se leerían mal.
    """
    eventos = datos.get("events") if isinstance(datos, dict) else None
    if not isinstance(eventos, list):
        return []

    elegibles = []
    for evento in eventos:
        if not isinstance(evento, dict):
            continue
        anio = evento.get("year")
        texto = " ".join(str(evento.get("text") or "").split())
        if not isinstance(anio, int) or not texto:
            continue
        if any(marca in texto for marca in ("[[", "]]", "{{", "}}")):
            continue
        paginas = evento.get("pages")
        if not isinstance(paginas, list):
            continue
        candidatas_evento = []
        for pagina in paginas:
            if not isinstance(pagina, dict):
                continue
            tema = tema_de(pagina.get("description"))
            enlace = _enlace_de(pagina)
            if tema and enlace:
                candidatas_evento.append(
                    {
                        "anio": anio,
                        "texto": texto,
                        "tema": tema,
                        "articulo": str(pagina.get("title") or "").replace("_", " "),
                        "enlace": enlace,
                    }
                )
        if candidatas_evento:
            preferida = next(
                (
                    c
                    for c in candidatas_evento
                    if "real madrid" in normalizar(c["articulo"])
                ),
                candidatas_evento[0],
            )
            elegibles.append(preferida)
    return elegibles


def es_del_madrid(efemeride):
    """True si la efeméride habla del Real Madrid (texto o artículo)."""
    texto = normalizar(f"{efemeride['texto']} {efemeride['articulo']}")
    return "real madrid" in texto


def elegir_efemeride(efemerides, dia):
    """Una al azar, pero siempre la misma para el mismo día.

    Si alguna habla del Real Madrid, se elige entre esas: es el equipo que
    sigue el usuario. La semilla es la fecha: dos simulaciones del mismo día
    muestran la misma efeméride (y las pruebas pueden saber cuál sale).
    """
    if not efemerides:
        return None
    del_madrid = [e for e in efemerides if es_del_madrid(e)]
    return random.Random(dia.toordinal()).choice(del_madrid or efemerides)


def formatear_efemeride(efemeride, dia):
    """Devuelve el texto HTML del mensaje, o None si no hay efeméride."""
    if not efemeride:
        return None

    anio = efemeride["anio"]
    if anio <= 0:
        etiqueta_anio = f"{abs(anio)} a. C."
        anos = dia.year - anio - 1
    else:
        etiqueta_anio = str(anio)
        anos = dia.year - anio
    hace = f" (hace {anos} años)" if anos > 1 else ""
    icono = "⚽" if efemeride["tema"] == "deporte" else "💻"
    lineas = [
        f"<b>📅 Tal día como hoy</b> · {dia.day} {MESES[dia.month - 1]}",
        "",
        f"{icono} <b>{etiqueta_anio}</b>{hace}: "
        f"{html.escape(efemeride['texto'], quote=False)}",
    ]
    if efemeride["articulo"]:
        enlace = html.escape(efemeride["enlace"], quote=True)
        articulo = html.escape(efemeride["articulo"], quote=False)
        lineas.append(f'<a href="{enlace}">{articulo} en Wikipedia</a>')
    return "\n".join(lineas)


def efemeride_de_hoy(hoy=None, descargar=fuentes.descargar_datos):
    """Devuelve (texto, aviso): el mensaje HTML o None, y un aviso o None.

    Que un día no tenga ninguna efeméride de deporte o tecnología no es un
    fallo: devuelve (None, None) y simplemente no hay mensaje.
    """
    if hoy is None:
        hoy = datetime.date.today()
    url = URL_EFEMERIDES.format(mes=hoy.month, dia=hoy.day)
    datos, _codigo, motivo = descargar(url)
    if motivo:
        return None, f"Efemérides de Wikipedia: {motivo}"
    try:
        respuesta = json.loads(datos)
    except ValueError as error:
        return None, f"Efemérides de Wikipedia: JSON inválido ({error})"
    efemeride = elegir_efemeride(extraer_efemerides(respuesta), hoy)
    return formatear_efemeride(efemeride, hoy), None
