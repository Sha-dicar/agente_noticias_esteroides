"""Terremotos de las últimas 24 horas: los grandes del mundo y los de España.

Fuentes (públicas, gratuitas y sin clave):
- USGS (Servicio Geológico de EE. UU.): GeoJSON con los seísmos de magnitud
  4,5 o más del último día. Nos quedamos con los de magnitud >= 5,5.
- IGN (Instituto Geográfico Nacional): RSS con los terremotos de los últimos
  diez días en España y alrededores. Nos quedamos con los de magnitud >= 2,5
  de las últimas 24 h en España, Portugal y Marruecos.

Las horas de las dos fuentes vienen en UTC; se pasan a la hora local del
equipo con `astimezone()` (el runner de GitHub usa TZ=Europe/Madrid).

Opciones en config.json → secciones → terremotos (todas opcionales):
    {"magnitud_mundo": 5.5, "magnitud_espana": 2.5}
"""

import math
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

from secciones import comun


ID = "terremotos"
TITULO = "🌋 Terremotos"
DESCRIPCION = "Seísmos fuertes del mundo (USGS) y los de España y entorno (IGN), últimas 24 h"
MOMENTOS = ("manana", "noche")
ORDEN = 30

URL_USGS = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.geojson"
URL_IGN = "https://www.ign.es/ign/RssTools/sismologia.xml"

MAGNITUD_MUNDO = 5.5
MAGNITUD_ESPANA = 2.5
MAXIMO_MUNDO = 4
MAXIMO_ESPANA = 5
HORAS = 24

# Espacio de nombres del RSS del IGN para la latitud y la longitud.
GEO = "{http://www.w3.org/2003/01/geo/wgs84_pos#}"

# El IGN marca los lugares de fuera de España con un sufijo (".FRA", ".MAC"…).
# Los de Francia y Argelia no nos interesan; los demás se traducen.
SUFIJOS_FUERA = (".FRA", ".ARG")
PALABRAS_FUERA = ("ARGELIA", "FRANCIA")
SUFIJOS = {
    ".MAC": "Marruecos",
    ".POR": "Portugal",
    ".AND": "Andorra",
    ".IHI": "El Hierro",
    ".ITF": "Tenerife",
    ".IGC": "Gran Canaria",
    ".ILP": "La Palma",
    ".ILZ": "Lanzarote",
    ".IFV": "Fuerteventura",
    ".IGO": "La Gomera",
}

# Caja amplia que cubre la Península, Baleares, Canarias, Azores, Madeira y
# Marruecos: lo que caiga fuera no es "entorno de España".
LAT_MIN, LAT_MAX = 26.0, 45.0
LON_MIN, LON_MAX = -32.0, 6.0

# Puntos cardinales en inglés (USGS) o abreviados (IGN) → español.
# Solo cambia la W (west) por la O (oeste).
CARDINALES = {"N", "S", "E", "W", "NE", "NW", "SE", "SW",
              "NNE", "NNW", "SSE", "SSW", "ENE", "ESE", "WNW", "WSW"}
PALABRAS_MINUSCULA = {"de", "del", "la", "las", "el", "los", "y"}

# Colores de la alerta PAGER del USGS (estimación de daños) que merecen aviso.
ALERTAS = {"yellow": "🟡 alerta amarilla", "orange": "🟠 alerta naranja",
           "red": "🔴 alerta roja"}


def cardinal_es(texto):
    """'SW' → 'SO', 'WNW' → 'ONO': solo cambia la W de west por O de oeste."""
    return texto.replace("W", "O")


def lugar_usgs(lugar):
    """Traduce el formato del USGS '54 km W of Atka, Alaska' al español."""
    lugar = " ".join(str(lugar or "").split())
    coincide = re.match(r"^(\d+) km ([NSEW]{1,3}) of (.+)$", lugar)
    if coincide:
        distancia, rumbo, sitio = coincide.groups()
        return f"a {distancia} km al {cardinal_es(rumbo)} de {sitio}"
    return lugar or "lugar desconocido"


def lugar_ign(nombre):
    """'SW CABO DE SAN VICENTE' → 'SO Cabo de San Vicente'.

    El IGN escribe los lugares en mayúsculas; los pasamos a un formato más
    legible y cambiamos los sufijos de país o isla por su nombre.
    """
    nombre = " ".join(str(nombre or "").split())
    extra = ""
    for sufijo, traduccion in SUFIJOS.items():
        if nombre.upper().endswith(sufijo):
            nombre = nombre[: -len(sufijo)]
            extra = f" ({traduccion})"
            break
    palabras = []
    for palabra in nombre.split(" "):
        if palabra.upper() in CARDINALES:
            palabras.append(cardinal_es(palabra.upper()))
        elif palabra.lower() in PALABRAS_MINUSCULA and palabras:
            palabras.append(palabra.lower())
        else:
            # capitalize() también respeta los guiones de "AZORES-CABO".
            palabras.append("-".join(p.capitalize() for p in palabra.split("-")))
    return (" ".join(palabras) or "lugar desconocido") + extra


def hora_local(momento_utc, hoy=None):
    """Hora local 'HH:MM' de un datetime en UTC; 'ayer HH:MM' si fue ayer.

    Con la ventana de 24 horas, en el boletín de la noche (o al probar justo
    después de medianoche) un seísmo puede ser del día anterior.
    """
    local = momento_utc.astimezone()
    hora = local.strftime("%H:%M")
    if hoy is not None and local.date() < hoy:
        return f"ayer {hora}"
    return hora


def ahora_utc(ctx):
    """Momento actual con zona horaria (sirve tanto si ctx['ahora'] la trae
    como si es una hora local "naive", que astimezone() interpreta como local)."""
    return ctx["ahora"].astimezone(timezone.utc)


def numero_o_none(valor):
    """Convierte a float o devuelve None si no se puede.

    También descarta NaN e infinito: con ellos las comparaciones de magnitud
    no funcionan y saldría "M nan" en el mensaje.
    """
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return numero if math.isfinite(numero) else None


def como_dict(valor):
    """El valor si es un diccionario; si no, uno vacío (datos mal formados)."""
    return valor if isinstance(valor, dict) else {}


def como_lista(valor):
    """El valor si es una lista; si no, una vacía (datos mal formados)."""
    return valor if isinstance(valor, list) else []


def terremotos_mundo(datos, desde, minimo):
    """Lista de seísmos del GeoJSON del USGS con magnitud >= minimo.

    Cada uno es un diccionario con magnitud, lugar, momento (UTC),
    profundidad, enlace y alerta. Ignora los elementos mal formados.
    """
    lista = []
    for elemento in como_lista(como_dict(datos).get("features")):
        if not isinstance(elemento, dict):
            continue
        propiedades = como_dict(elemento.get("properties"))
        magnitud = numero_o_none(propiedades.get("mag"))
        milisegundos = numero_o_none(propiedades.get("time"))
        if magnitud is None or milisegundos is None or magnitud < minimo:
            continue
        try:
            momento = datetime.fromtimestamp(milisegundos / 1000, timezone.utc)
        except (OverflowError, OSError, ValueError):
            # Fecha absurda (o anterior a 1970, que Windows no admite).
            continue
        if momento < desde:
            continue
        coordenadas = como_lista(como_dict(elemento.get("geometry")).get("coordinates"))
        profundidad = numero_o_none(coordenadas[2]) if len(coordenadas) > 2 else None
        lista.append({
            "magnitud": magnitud,
            "lugar": lugar_usgs(propiedades.get("place")),
            "momento": momento,
            "profundidad": profundidad,
            "url": propiedades.get("url"),
            "alerta": ALERTAS.get(str(propiedades.get("alert"))),
        })
    # Los más fuertes primero.
    lista.sort(key=lambda t: t["magnitud"], reverse=True)
    return lista


def leer_rss_ign(texto):
    """Analiza el RSS del IGN. Devuelve (lista de entradas, motivo).

    Cada entrada es {"magnitud", "nombre", "momento", "lat", "lon", "url"}.
    El RSS trae los datos dentro de la descripción, en una frase fija:
    "terremoto de magnitud 2.8 en GOLFO DE CÁDIZ en la fecha 20/12/2026 12:00:42".
    """
    if not isinstance(texto, str):
        return [], "IGN: respuesta con formato inesperado"
    try:
        raiz = ET.fromstring(texto)
    except ET.ParseError as error:
        return [], f"IGN: XML inválido ({error})"
    entradas = []
    for item in raiz.iter("item"):
        descripcion = " ".join((item.findtext("description") or "").split())
        coincide = re.search(
            r"magnitud ([\d.,]+) en (.+?) en la fecha (\d{1,2}/\d{1,2}/\d{4} \d{1,2}:\d{2}:\d{2})",
            descripcion,
        )
        if not coincide:
            continue
        magnitud = numero_o_none(coincide.group(1).replace(",", "."))
        try:
            # El IGN publica las horas en UTC (comprobado con el catálogo del EMSC).
            momento = datetime.strptime(coincide.group(3), "%d/%m/%Y %H:%M:%S")
        except ValueError:
            continue
        if magnitud is None:
            continue
        entradas.append({
            "magnitud": magnitud,
            "nombre": coincide.group(2).strip(),
            "momento": momento.replace(tzinfo=timezone.utc),
            "lat": numero_o_none(item.findtext(f"{GEO}lat")),
            "lon": numero_o_none(item.findtext(f"{GEO}long")),
            "url": (item.findtext("link") or "").strip(),
        })
    return entradas, None


def en_zona(entrada):
    """True si el seísmo es de España, Portugal o Marruecos (o su mar)."""
    nombre = entrada["nombre"].upper()
    if nombre.endswith(SUFIJOS_FUERA) or any(p in nombre for p in PALABRAS_FUERA):
        return False
    lat, lon = entrada["lat"], entrada["lon"]
    if lat is None or lon is None:
        # Sin coordenadas nos fiamos del nombre, que ya ha pasado el filtro.
        return True
    return LAT_MIN <= lat <= LAT_MAX and LON_MIN <= lon <= LON_MAX


def terremotos_espana(entradas, desde, minimo):
    """Filtra las entradas del IGN: recientes, de la zona y con magnitud >= minimo."""
    elegidas = [
        e for e in entradas
        if e["magnitud"] >= minimo and e["momento"] >= desde and en_zona(e)
    ]
    # Nos quedamos con los más fuertes, pero los mostramos del más reciente al
    # más antiguo, que es como se lee una lista de sucesos.
    elegidas.sort(key=lambda e: e["magnitud"], reverse=True)
    elegidas = elegidas[:MAXIMO_ESPANA]
    elegidas.sort(key=lambda e: e["momento"], reverse=True)
    return elegidas


def linea_mundo(terremoto, hoy=None):
    """'• M 6,1 · a 54 km al O de Atka, Alaska — 14:07 (prof. 35 km)'."""
    linea = (
        f"• <b>M {comun.numero(terremoto['magnitud'], 1)}</b> · "
        f"{comun.enlace(terremoto['url'], terremoto['lugar'])} — "
        f"{hora_local(terremoto['momento'], hoy)}"
    )
    if terremoto["profundidad"] is not None:
        linea += f" <i>(prof. {comun.numero(terremoto['profundidad'])} km)</i>"
    if terremoto["alerta"]:
        linea += f" {terremoto['alerta']}"
    return linea


def linea_espana(entrada, hoy=None):
    """'• M 3,2 · Golfo de Cádiz — 19:35'."""
    return (
        f"• <b>M {comun.numero(entrada['magnitud'], 1)}</b> · "
        f"{comun.enlace(entrada['url'], lugar_ign(entrada['nombre']))} — "
        f"{hora_local(entrada['momento'], hoy)}"
    )


def generar(ctx):
    """Seísmos de las últimas 24 h; None si no hay ninguno que contar."""
    opciones = como_dict(ctx.get("opciones"))
    minimo_mundo = numero_o_none(opciones.get("magnitud_mundo")) or MAGNITUD_MUNDO
    minimo_espana = numero_o_none(opciones.get("magnitud_espana")) or MAGNITUD_ESPANA
    desde = ahora_utc(ctx) - timedelta(hours=HORAS)
    avisos = []

    datos, motivo = ctx["descargar_json"](URL_USGS)
    mundo = []
    if motivo:
        avisos.append(f"USGS: {motivo}")
    elif not isinstance(datos, dict):
        avisos.append("USGS: respuesta con formato inesperado")
    else:
        mundo = terremotos_mundo(datos, desde, minimo_mundo)[:MAXIMO_MUNDO]

    texto, motivo = ctx["descargar_texto"](URL_IGN)
    espana = []
    if motivo:
        avisos.append(f"IGN: {motivo}")
    else:
        entradas, motivo = leer_rss_ign("" if texto is None else texto)
        if motivo:
            avisos.append(motivo)
        espana = terremotos_espana(entradas, desde, minimo_espana)

    if not mundo and not espana:
        # Sin seísmos no hay sección; si hubo fallos, al menos los avisos.
        return {"texto": None, "avisos": avisos} if avisos else None

    bloques = []
    if mundo:
        bloques.append(
            f"🌍 <b>Mundo</b> <i>(M ≥ {comun.numero(minimo_mundo, 1)})</i>\n"
            + "\n".join(linea_mundo(t, ctx["hoy"]) for t in mundo)
        )
    if espana:
        bloques.append(
            f"🇪🇸 <b>España y entorno</b> <i>(IGN, M ≥ {comun.numero(minimo_espana, 1)})</i>\n"
            + "\n".join(linea_espana(e, ctx["hoy"]) for e in espana)
        )
    cabecera = "<i>Últimas 24 horas (hora local)</i>"
    return {"texto": cabecera + "\n" + "\n\n".join(bloques), "avisos": avisos}
