"""Calidad del aire y polen de hoy.

Fuente: Open-Meteo Air Quality (https://open-meteo.com/en/docs/air-quality-api),
gratuita y sin clave. Por defecto Madrid; en config.json → secciones →
calidad_aire → ciudades se pueden poner otras, igual que en la sección del
tiempo: [{"nombre": "Sevilla", "lat": 37.39, "lon": -5.99}].

Se usa el índice europeo de calidad del aire (EAQI): de 0 a 20 es buena y por
encima de 100 extremadamente mala. Se muestra el MÁXIMO de hoy, porque es el
peor momento del día lo que interesa a quien sale a correr o tiene asma.
"""

import math
import urllib.parse

from secciones import comun


ID = "calidad_aire"
TITULO = "🌬️ Calidad del aire"
DESCRIPCION = "Índice europeo de calidad del aire, PM2,5, ozono y polen de hoy (Open-Meteo)"
MOMENTOS = ("manana",)
ORDEN = 12

CIUDADES_POR_DEFECTO = [{"nombre": "Madrid", "lat": 40.4168, "lon": -3.7038}]
MAXIMO_CIUDADES = 4

URL = "https://air-quality-api.open-meteo.com/v1/air-quality?"

# Tramos del índice europeo (límite superior, emoji, etiqueta).
TRAMOS_AQI = [
    (20, "🟢", "buena"),
    (40, "🟡", "razonable"),
    (60, "🟠", "moderada"),
    (80, "🔴", "mala"),
    (100, "🟣", "muy mala"),
]
TRAMO_EXTREMO = ("🟤", "extremadamente mala")

# Pólenes que da Open-Meteo en Europa (variable → nombre en español).
POLENES = {
    "grass_pollen": "gramíneas",
    "olive_pollen": "olivo",
    "birch_pollen": "abedul",
    "alder_pollen": "aliso",
    "mugwort_pollen": "artemisa",
    "ragweed_pollen": "ambrosía",
}

# Umbrales orientativos en granos/m³. Cada planta tiene los suyos, pero para
# un aviso rápido basta con una escala común y sencilla.
POLEN_MINIMO = 1
POLEN_MODERADO = 20
POLEN_ALTO = 50


def construir_url(ciudad):
    """URL de Open-Meteo con los datos horarios de hoy en hora de Madrid."""
    variables = ["european_aqi", "pm2_5", "ozone"] + list(POLENES)
    parametros = {
        "latitude": ciudad["lat"],
        "longitude": ciudad["lon"],
        "hourly": ",".join(variables),
        "timezone": "Europe/Madrid",
        "forecast_days": 1,
    }
    return URL + urllib.parse.urlencode(parametros)


def ciudades_validas(opciones):
    """Lee las ciudades de las opciones; si no hay o están mal, Madrid.

    Es una copia de la de la sección del tiempo: así cada sección es
    independiente y se puede quitar una sin romper la otra.
    """
    ciudades = []
    lista = opciones.get("ciudades") if isinstance(opciones, dict) else None
    # Si alguien escribe algo que no es una lista (un número, un texto...),
    # se ignora y se usa Madrid en lugar de romper la sección.
    if not isinstance(lista, list):
        lista = []
    for ciudad in lista:
        try:
            nombre = comun.recortar(ciudad["nombre"], 40)
            lat, lon = float(ciudad["lat"]), float(ciudad["lon"])
        except (KeyError, TypeError, ValueError):
            continue
        if nombre and -90 <= lat <= 90 and -180 <= lon <= 180:
            ciudades.append({"nombre": nombre, "lat": lat, "lon": lon})
    return ciudades[:MAXIMO_CIUDADES] or CIUDADES_POR_DEFECTO


def maximo_de_hoy(horario, clave, hoy):
    """Máximo de una variable horaria en las horas de hoy (None si no hay).

    Las horas sin dato llegan como null (None) y se ignoran.
    """
    horas = horario.get("time")
    valores = horario.get(clave)
    if not isinstance(horas, list) or not isinstance(valores, list):
        return None
    prefijo = hoy.isoformat()
    numeros = []
    for hora, valor in zip(horas, valores):
        if not str(hora).startswith(prefijo):
            continue
        # Solo números normales: ni True/False ni NaN/infinito (round fallaría).
        if (isinstance(valor, (int, float)) and not isinstance(valor, bool)
                and math.isfinite(valor)):
            numeros.append(valor)
    return max(numeros) if numeros else None


def tramo_aqi(aqi):
    """Emoji y etiqueta del índice europeo."""
    for limite, emoji, etiqueta in TRAMOS_AQI:
        if aqi <= limite:
            return emoji, etiqueta
    return TRAMO_EXTREMO


def nivel_polen(granos):
    """'bajo', 'moderado' o 'alto' según los umbrales orientativos."""
    if granos >= POLEN_ALTO:
        return "alto"
    if granos >= POLEN_MODERADO:
        return "moderado"
    return "bajo"


def linea_polen(horario, hoy):
    """'🌾 Polen: gramíneas alto (60), olivo bajo (3)' o None.

    Si la API no da polen (fuera de Europa o todo nulo) devuelve None; si lo
    da pero no hay apenas, lo dice, que también es útil para un alérgico.
    """
    hay_datos = False
    partes = []
    for clave, nombre in POLENES.items():
        maximo = maximo_de_hoy(horario, clave, hoy)
        if maximo is None:
            continue
        hay_datos = True
        if maximo >= POLEN_MINIMO:
            partes.append((maximo, f"{nombre} {nivel_polen(maximo)} ({round(maximo)})"))
    if not hay_datos:
        return None
    if not partes:
        return "🌾 Polen: apenas hay"
    # Primero los más altos, que son los que importan.
    partes.sort(key=lambda p: p[0], reverse=True)
    return "🌾 Polen: " + ", ".join(texto for _, texto in partes[:3])


def lineas_ciudad(nombre, datos, hoy):
    """Líneas de una ciudad, o None si faltan los datos básicos."""
    horario = datos.get("hourly") if isinstance(datos, dict) else None
    if not isinstance(horario, dict):
        return None
    aqi = maximo_de_hoy(horario, "european_aqi", hoy)
    if aqi is None:
        return None
    emoji, etiqueta = tramo_aqi(aqi)
    linea = f"{emoji} <b>{comun.escapar(nombre)}</b>: {etiqueta} (índice máx. {round(aqi)})"
    detalles = []
    pm25 = maximo_de_hoy(horario, "pm2_5", hoy)
    if pm25 is not None:
        detalles.append(f"PM2,5 {comun.numero(pm25, 1)} µg/m³")
    ozono = maximo_de_hoy(horario, "ozone", hoy)
    if ozono is not None:
        detalles.append(f"ozono {round(ozono)} µg/m³")
    lineas = [linea]
    if detalles:
        lineas.append("   " + " · ".join(detalles))
    polen = linea_polen(horario, hoy)
    if polen:
        lineas.append("   " + polen)
    if aqi > 60:
        lineas.append("   😷 evita el ejercicio intenso al aire libre")
    return lineas


def generar(ctx):
    """Calidad del aire de hoy en cada ciudad configurada."""
    hoy = ctx["hoy"]
    lineas = []
    avisos = []
    for ciudad in ciudades_validas(ctx.get("opciones")):
        datos, motivo = ctx["descargar_json"](construir_url(ciudad))
        if motivo:
            avisos.append(f"{ciudad['nombre']}: {motivo}")
            continue
        de_ciudad = lineas_ciudad(ciudad["nombre"], datos, hoy)
        if de_ciudad:
            lineas.extend(de_ciudad)
        else:
            avisos.append(f"{ciudad['nombre']}: sin datos de calidad del aire")
    if not lineas:
        return {"texto": None, "avisos": avisos}
    cabecera = f"<i>Hoy, {comun.fecha_legible(hoy)} · peor momento del día</i>"
    return {"texto": cabecera + "\n" + "\n".join(lineas), "avisos": avisos}
