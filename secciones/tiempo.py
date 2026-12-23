"""El tiempo de hoy (o de mañana, en la ejecución de la noche).

Fuente: Open-Meteo (https://open-meteo.com), gratuita y sin clave. Por defecto
Madrid; en config.json → secciones → tiempo → ciudades se pueden poner otras:
[{"nombre": "Sevilla", "lat": 37.39, "lon": -5.99}].

Esta sección es también la plantilla de referencia para escribir otras.
"""

import urllib.parse
from datetime import timedelta

from secciones import comun


ID = "tiempo"
TITULO = "🌦️ El tiempo"
DESCRIPCION = "Previsión de hoy (mañana) o de mañana (noche) con Open-Meteo"
MOMENTOS = ("manana", "noche")
ORDEN = 10

CIUDADES_POR_DEFECTO = [{"nombre": "Madrid", "lat": 40.4168, "lon": -3.7038}]
MAXIMO_CIUDADES = 4

URL = "https://api.open-meteo.com/v1/forecast?"

# Códigos meteorológicos WMO que usa Open-Meteo → emoji y texto corto.
CODIGOS = {
    0: ("☀️", "despejado"),
    1: ("🌤️", "casi despejado"),
    2: ("⛅", "nubes y claros"),
    3: ("☁️", "nublado"),
    45: ("🌫️", "niebla"),
    48: ("🌫️", "niebla con escarcha"),
    51: ("🌦️", "llovizna débil"),
    53: ("🌦️", "llovizna"),
    55: ("🌧️", "llovizna intensa"),
    56: ("🌧️", "llovizna helada"),
    57: ("🌧️", "llovizna helada intensa"),
    61: ("🌧️", "lluvia débil"),
    63: ("🌧️", "lluvia"),
    65: ("🌧️", "lluvia fuerte"),
    66: ("🌧️", "lluvia helada"),
    67: ("🌧️", "lluvia helada fuerte"),
    71: ("🌨️", "nieve débil"),
    73: ("🌨️", "nieve"),
    75: ("❄️", "nevada fuerte"),
    77: ("🌨️", "granos de nieve"),
    80: ("🌦️", "chubascos débiles"),
    81: ("🌧️", "chubascos"),
    82: ("⛈️", "chubascos fuertes"),
    85: ("🌨️", "chubascos de nieve"),
    86: ("❄️", "chubascos de nieve fuertes"),
    95: ("⛈️", "tormenta"),
    96: ("⛈️", "tormenta con granizo"),
    99: ("⛈️", "tormenta con granizo fuerte"),
}


def construir_url(ciudad):
    """URL de Open-Meteo con la previsión diaria de 2 días en hora de Madrid."""
    parametros = {
        "latitude": ciudad["lat"],
        "longitude": ciudad["lon"],
        "daily": ",".join([
            "weather_code", "temperature_2m_max", "temperature_2m_min",
            "precipitation_probability_max", "uv_index_max", "wind_speed_10m_max",
        ]),
        "timezone": "Europe/Madrid",
        "forecast_days": 2,
    }
    return URL + urllib.parse.urlencode(parametros)


def ciudades_validas(opciones):
    """Lee las ciudades de las opciones; si no hay o están mal, Madrid."""
    ciudades = []
    pedidas = opciones.get("ciudades")
    for ciudad in pedidas if isinstance(pedidas, list) else []:
        try:
            nombre = str(ciudad["nombre"]).strip()
            lat, lon = float(ciudad["lat"]), float(ciudad["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        if nombre and -90 <= lat <= 90 and -180 <= lon <= 180:
            ciudades.append({"nombre": nombre, "lat": lat, "lon": lon})
    return ciudades[:MAXIMO_CIUDADES] or CIUDADES_POR_DEFECTO


def consejo(prob_lluvia, uv, maxima, minima, viento):
    """Un consejo práctico corto según la previsión (o "" si no hace falta)."""
    consejos = []
    if prob_lluvia is not None and prob_lluvia >= 50:
        consejos.append("☂️ coge paraguas")
    if minima is not None and minima <= 2:
        consejos.append("🧣 abrígate, helará o casi")
    if maxima is not None and maxima >= 35:
        consejos.append("🥵 calor fuerte, hidrátate")
    if uv is not None and uv >= 7:
        consejos.append("🧴 UV alto, protección solar")
    if viento is not None and viento >= 50:
        consejos.append("💨 rachas fuertes de viento")
    return ", ".join(consejos)


def linea_ciudad(nombre, datos, indice, dia=None):
    """Una línea con la previsión del día `indice` (0 hoy, 1 mañana).

    Con `dia` se busca esa fecha en la respuesta. Hace falta cuando el boletín
    de la noche llega pasadas las 00:00: para Open-Meteo "hoy" ya es el día
    siguiente, y la posición 1 sería pasado mañana.
    """
    diario = datos.get("daily") if isinstance(datos, dict) else None
    if not isinstance(diario, dict):
        return None
    fechas = diario.get("time")
    if dia is not None and isinstance(fechas, list):
        if dia.isoformat() not in fechas:
            return None
        indice = fechas.index(dia.isoformat())

    def valor(clave):
        lista = diario.get(clave)
        if not isinstance(lista, list) or len(lista) <= indice:
            return None
        return comun.numero_finito(lista[indice])

    codigo = valor("weather_code")
    maxima, minima = valor("temperature_2m_max"), valor("temperature_2m_min")
    if maxima is None or minima is None:
        return None
    emoji, texto = CODIGOS.get(codigo, ("🌡️", "sin descripción"))
    lluvia = valor("precipitation_probability_max")
    uv = valor("uv_index_max")
    viento = valor("wind_speed_10m_max")
    linea = (
        f"{emoji} <b>{comun.escapar(nombre)}</b>: {texto}, "
        f"{round(minima)}° / {round(maxima)}°"
    )
    if lluvia is not None:
        linea += f" · lluvia {round(lluvia)} %"
    extra = consejo(lluvia, uv, maxima, minima, viento)
    if extra:
        linea += f"\n   {extra}"
    return linea


def generar(ctx):
    """Previsión de hoy por la mañana y de mañana por la noche."""
    indice = 1 if ctx["momento"] == "noche" else 0
    dia = ctx["hoy"] + timedelta(days=indice)
    lineas = []
    avisos = []
    for ciudad in ciudades_validas(ctx["opciones"]):
        datos, motivo = ctx["descargar_json"](construir_url(ciudad))
        if motivo:
            avisos.append(f"{ciudad['nombre']}: {motivo}")
            continue
        linea = linea_ciudad(ciudad["nombre"], datos, indice, dia)
        if linea:
            lineas.append(linea)
        else:
            avisos.append(f"{ciudad['nombre']}: Open-Meteo no trae la previsión")
    if not lineas:
        return {"texto": None, "avisos": avisos}
    cabecera = f"<i>{'Mañana' if indice else 'Hoy'}, {comun.fecha_legible(dia)}</i>"
    return {"texto": cabecera + "\n" + "\n".join(lineas), "avisos": avisos}
