"""Ahora mismo en el espacio: dónde está la Estación Espacial y quién hay arriba.

Fuentes (públicas, gratuitas y sin clave):
- Where the ISS at? (https://wheretheiss.at): posición actual de la Estación
  Espacial Internacional (latitud, longitud, altitud en km y velocidad en km/h).
- Open Notify (http://open-notify.org): lista de personas en el espacio. Es un
  servicio antiguo y a veces tarda en actualizar la tripulación; si no
  responde, la línea se omite con un aviso.

Para explicar "sobre qué sitio pasa" no se usa ningún servicio de mapas: hay
una tabla de cajas de coordenadas (rectángulos de latitud y longitud) de
mares, países y continentes. Es una aproximación: suficiente para decir
"sobre el Pacífico" o "sobre Sudamérica", no para afinar fronteras.
"""

import math
from datetime import datetime

from secciones import comun


ID = "espacio_ahora"
TITULO = "🛰️ Ahora mismo en el espacio"
DESCRIPCION = "Dónde está la Estación Espacial Internacional y cuánta gente hay en el espacio"
MOMENTOS = ("noche",)
ORDEN = 91

URL_ISS = "https://api.wheretheiss.at/v1/satellites/25544"
URL_ASTRONAUTAS = "http://api.open-notify.org/astros.json"

RADIO_TIERRA_KM = 6371

# Cajas (lat_min, lat_max, lon_min, lon_max, nombre). Se miran en orden y
# gana la primera que contiene el punto: por eso lo pequeño (islas, países,
# mares) va antes que lo grande (continentes). Varias cajas pueden tener el
# mismo nombre: así se dibujan formas que no son rectangulares (Sudamérica,
# Estados Unidos…) sin tragarse el mar de al lado.
# Revisado con ciudades conocidas (Madrid, Lisboa, Valencia, Túnez, Toronto,
# Monterrey, Kabul, Seúl…): ver test_seccion_espacio_ahora.py.
ZONAS = (
    # Península ibérica e islas: primero, para que Valencia no sea "mar" ni
    # Lisboa sea "España".
    (36.9, 42.0, -9.6, -7.0, "Portugal"),
    (41.85, 43.8, -9.4, -7.0, "España"),          # Galicia
    (36.0, 43.8, -7.0, -0.8, "España"),           # centro, sur y norte
    (37.8, 42.8, -0.8, 0.5, "España"),            # Comunidad Valenciana y Aragón
    (40.5, 42.9, 0.5, 1.2, "España"),             # sur de Cataluña
    (41.0, 42.9, 1.2, 3.35, "España"),            # Cataluña
    (38.6, 40.1, 1.1, 4.4, "las islas Baleares"),
    (27.6, 29.5, -18.2, -13.3, "las islas Canarias"),
    # Mares interiores.
    (37.0, 41.0, -1.0, 8.5, "el mar Mediterráneo"),
    (33.2, 36.6, 11.0, 25.0, "el mar Mediterráneo"),
    (31.7, 36.0, 25.0, 34.2, "el mar Mediterráneo"),
    (41.3, 46.5, 28.0, 41.5, "el mar Negro"),
    (37.0, 47.0, 47.0, 54.0, "el mar Caspio"),
    (19.5, 23.3, -85.0, -74.0, "las Antillas"),   # Cuba
    (17.5, 20.0, -74.5, -65.5, "las Antillas"),   # La Española y Puerto Rico
    (21.5, 29.5, -97.5, -82.0, "el golfo de México"),
    (11.0, 17.5, -84.0, -62.0, "el mar Caribe"),
    # Islas y países pequeños o con forma rara.
    (63.2, 66.6, -24.6, -13.4, "Islandia"),
    (59.5, 65.0, -53.0, -40.0, "Groenlandia"),
    (65.0, 70.0, -55.0, -24.0, "Groenlandia"),
    (70.0, 76.0, -60.0, -18.0, "Groenlandia"),
    (76.0, 84.0, -68.0, -12.0, "Groenlandia"),
    (34.0, 43.0, 124.0, 130.0, "la península de Corea"),
    (42.5, 47.5, 131.0, 139.5, "Rusia"),          # Vladivostok
    (47.5, 50.0, 135.0, 142.5, "Rusia"),          # Jabárovsk
    (30.0, 46.0, 129.0, 146.0, "Japón"),
    (54.0, 72.0, -168.0, -141.0, "Alaska"),
    (-47.0, -34.0, 166.0, 179.0, "Nueva Zelanda"),
    (-26.0, -12.0, 43.0, 51.0, "Madagascar"),
    (5.9, 9.9, 79.6, 82.0, "Sri Lanka"),
    # Turquía antes que África para que Antalya no caiga en "el norte de África".
    (36.2, 41.2, 27.0, 36.5, "Turquía"),
    (36.9, 41.2, 36.5, 43.4, "Turquía"),
    (40.6, 42.1, 26.0, 29.0, "Turquía"),          # Estambul y Tracia
    # África (el este, Argelia y Túnez antes que Oriente Medio y Europa).
    (35.0, 37.1, -2.0, 8.5, "el norte de África"),  # costa de Argelia
    (30.0, 37.5, 7.5, 11.5, "el norte de África"),  # Túnez
    (12.0, 22.0, 34.0, 38.0, "el norte de África"), # Sudán y Eritrea
    (-2.0, 12.0, 34.0, 51.5, "el este de África"),
    (4.5, 15.0, -17.5, 15.0, "el oeste de África"),
    (5.0, 36.0, -17.0, 34.0, "el norte de África"),
    (-35.0, 5.0, 8.5, 41.0, "el centro y el sur de África"),
    # Oriente Medio, Cáucaso y Asia.
    (38.9, 44.0, 40.0, 50.0, "el Cáucaso"),
    (44.0, 50.0, 40.0, 47.0, "Rusia"),            # Volgogrado
    (29.0, 37.5, 34.0, 44.0, "Oriente Medio"),    # Siria, Líbano, Israel, Jordania
    (12.5, 30.0, 34.5, 52.0, "Oriente Medio"),    # península arábiga
    (16.5, 26.5, 52.0, 59.9, "Oriente Medio"),    # Omán y Emiratos
    (25.0, 37.5, 44.0, 61.0, "Oriente Medio"),    # Irak e Irán
    (37.5, 39.5, 44.0, 48.5, "Oriente Medio"),    # noroeste de Irán
    (24.0, 29.0, 61.0, 70.5, "Afganistán y Pakistán"),
    (29.0, 37.0, 60.5, 74.5, "Afganistán y Pakistán"),
    (20.7, 26.6, 88.8, 92.7, "Bangladés"),
    (27.0, 30.4, 80.1, 88.2, "Nepal"),
    (8.0, 15.0, 74.0, 80.3, "la India"),
    (15.0, 19.0, 73.0, 82.0, "la India"),
    (19.0, 21.0, 72.8, 87.0, "la India"),
    (21.0, 28.5, 68.5, 92.5, "la India"),
    (28.5, 35.0, 74.5, 80.0, "la India"),
    (36.0, 71.0, -10.0, 40.0, "Europa"),
    (35.0, 50.0, 46.0, 87.0, "Asia central"),
    (50.0, 54.5, 61.0, 77.0, "Asia central"),     # norte de Kazajistán
    (41.5, 51.0, 87.0, 120.0, "Mongolia"),
    (50.0, 78.0, 40.0, 180.0, "Rusia"),
    (18.0, 23.5, 92.0, 108.0, "el sudeste asiático"),  # Birmania, Laos, Hanói
    (18.0, 50.0, 73.0, 135.0, "China"),
    (-10.0, 5.0, 95.0, 141.0, "el sudeste asiático"),
    (5.0, 18.0, 92.0, 127.0, "el sudeste asiático"),
    (-35.0, -10.5, 113.0, 154.0, "Australia"),
    (-39.2, -35.0, 135.0, 151.0, "Australia"),
    (-43.7, -39.5, 144.5, 148.5, "Australia"),    # Tasmania
    # América.
    (49.0, 72.0, -141.0, -52.0, "Canadá"),
    (45.0, 49.0, -84.0, -71.5, "Canadá"),         # Ottawa y Montreal
    (46.0, 49.0, -71.5, -69.5, "Canadá"),         # Quebec
    (42.0, 45.0, -83.0, -79.0, "Canadá"),         # Toronto
    (43.5, 49.0, -67.0, -52.0, "Canadá"),         # provincias atlánticas
    (31.3, 32.6, -117.2, -114.0, "México"),       # Tijuana y Mexicali
    (41.0, 49.0, -124.7, -67.0, "Estados Unidos"),
    (36.5, 41.0, -124.0, -74.0, "Estados Unidos"),
    (31.0, 36.5, -120.5, -76.0, "Estados Unidos"),
    (29.0, 31.0, -104.5, -87.6, "Estados Unidos"),  # sur de Texas a Alabama
    (26.0, 29.0, -99.5, -96.8, "Estados Unidos"),   # sur de Texas
    (24.5, 31.0, -87.6, -80.0, "Estados Unidos"),   # Florida
    (14.5, 21.0, -105.5, -86.5, "México"),
    (21.0, 32.7, -117.2, -86.5, "México"),
    (7.0, 11.0, -86.0, -77.0, "Centroamérica"),
    (11.0, 18.5, -92.5, -83.0, "Centroamérica"),
    (-20.0, 12.0, -81.0, -35.0, "Sudamérica"),
    (-30.0, -20.0, -71.0, -41.0, "Sudamérica"),
    (-38.0, -30.0, -73.0, -50.0, "Sudamérica"),
    (-56.0, -38.0, -76.0, -63.0, "Sudamérica"),
    (-75.0, -63.0, -70.0, -55.0, "la Antártida"),  # península antártica
    (-90.0, -65.0, -180.0, 180.0, "la Antártida"),
)

# Nombres de naves que da Open Notify → cómo se dicen en español.
NAVES = {"ISS": "la ISS", "Tiangong": "la Tiangong (China)"}

VISIBILIDAD = {
    "daylight": "le da el sol ☀️",
    "eclipsed": "está en la sombra de la Tierra 🌑",
}


def como_dict(valor):
    """El valor si es un diccionario; si no, uno vacío (datos mal formados)."""
    return valor if isinstance(valor, dict) else {}


def como_lista(valor):
    """El valor si es una lista; si no, una vacía (datos mal formados)."""
    return valor if isinstance(valor, list) else []


def numero_o_none(valor):
    """Convierte a float o devuelve None (descarta NaN, infinito y booleanos)."""
    if isinstance(valor, bool):
        return None
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return numero if math.isfinite(numero) else None


def en_caja(lat, lon, caja):
    lat_min, lat_max, lon_min, lon_max, _nombre = caja
    return lat_min <= lat <= lat_max and lon_min <= lon <= lon_max


def oceano(lat, lon):
    """Océano aproximado para un punto que no ha caído en ninguna caja."""
    if lat <= -50:
        return "el océano Austral"
    if lat >= 66:
        return "el océano Ártico"
    # El Índico queda al sur de Asia, entre África y Australia.
    if 20 <= lon <= 120 and lat < 30:
        return "el océano Índico"
    if 120 < lon <= 147 and lat <= -10:
        return "el océano Índico"
    if lat >= 0 and -80 <= lon <= 20:
        return "el Atlántico Norte"
    if lat < 0 and -70 <= lon <= 20:
        return "el Atlántico Sur"
    return "el Pacífico Norte" if lat >= 0 else "el Pacífico Sur"


def lugar_aproximado(lat, lon):
    """'el mar Mediterráneo', 'Sudamérica', 'el Pacífico Sur'… o None.

    Devuelve None si las coordenadas no son válidas.
    """
    lat, lon = numero_o_none(lat), numero_o_none(lon)
    if lat is None or lon is None or not -90 <= lat <= 90 or not -180 <= lon <= 180:
        return None
    for caja in ZONAS:
        if en_caja(lat, lon, caja):
            return caja[4]
    return oceano(lat, lon)


def coordenadas_legibles(lat, lon):
    """'43,3° N, 57,5° E'."""
    norte_sur = "N" if lat >= 0 else "S"
    este_oeste = "E" if lon >= 0 else "O"
    return f"{comun.numero(abs(lat), 1)}° {norte_sur}, {comun.numero(abs(lon), 1)}° {este_oeste}"


def minutos_por_vuelta(altitud, velocidad):
    """Minutos que tarda en dar una vuelta a la Tierra, o None.

    La órbita es (casi) un círculo de radio = radio de la Tierra + altitud;
    su longitud dividida entre la velocidad da el tiempo de una vuelta.
    """
    if altitud is None or velocidad is None or altitud < 0 or velocidad <= 0:
        return None
    longitud = 2 * math.pi * (RADIO_TIERRA_KM + altitud)
    minutos = longitud / velocidad * 60
    return round(minutos) if 1 <= minutos <= 100000 else None


def hora_local(segundos):
    """'23:17' a partir de un timestamp Unix, o None si es absurdo."""
    if segundos is None:
        return None
    try:
        return datetime.fromtimestamp(segundos).astimezone().strftime("%H:%M")
    except (OverflowError, OSError, ValueError):
        return None


def bloque_iss(datos):
    """Texto sobre la posición de la ISS, o None si los datos no valen."""
    datos = como_dict(datos)
    lat = numero_o_none(datos.get("latitude"))
    lon = numero_o_none(datos.get("longitude"))
    lugar = lugar_aproximado(lat, lon)
    if lugar is None:
        return None
    altitud = numero_o_none(datos.get("altitude"))
    velocidad = numero_o_none(datos.get("velocity"))
    hora = hora_local(numero_o_none(datos.get("timestamp")))

    mapa = f"https://www.openstreetmap.org/?mlat={lat:.3f}&mlon={lon:.3f}#map=4/{lat:.3f}/{lon:.3f}"
    primera = f"🌍 La ISS pasa ahora sobre <b>{comun.escapar(lugar)}</b>"
    if hora:
        primera += f" <i>({hora})</i>"
    lineas = [primera, f"📍 {comun.enlace(mapa, coordenadas_legibles(lat, lon))} <i>(aprox.)</i>"]
    if altitud is not None and 0 < altitud < 100000:
        lineas.append(f"⬆️ Vuela a {comun.numero(altitud)} km de altura")
    if velocidad is not None and 0 < velocidad < 1000000:
        linea = f"💨 Va a {comun.numero(velocidad)} km/h"
        vuelta = minutos_por_vuelta(altitud, velocidad)
        if vuelta:
            linea += f": da una vuelta a la Tierra cada {vuelta} minutos"
        lineas.append(linea)
    # Solo se busca en la tabla si es un texto: una lista o un diccionario
    # como clave darían error ("unhashable type").
    estado = datos.get("visibility")
    visibilidad = VISIBILIDAD.get(estado) if isinstance(estado, str) else None
    if visibilidad:
        lineas.append(f"🔆 Ahora mismo {visibilidad}")
    return "\n".join(lineas)


def linea_astronautas(datos):
    """'👩‍🚀 En el espacio hay 12 personas: 9 en la ISS, 3 en Tiangong', o None."""
    personas = [p for p in como_lista(como_dict(datos).get("people")) if isinstance(p, dict)]
    if not personas:
        return None
    naves = {}
    for persona in personas:
        nave = persona.get("craft")
        nave = " ".join(nave.split()) if isinstance(nave, str) and nave.strip() else "otra nave"
        naves[nave] = naves.get(nave, 0) + 1
    total = len(personas)
    reparto = ", ".join(
        f"{cantidad} en {comun.escapar(NAVES.get(nave, comun.recortar(nave, 30)))}"
        for nave, cantidad in sorted(naves.items(), key=lambda par: -par[1])[:4]
    )
    plural = "personas" if total != 1 else "persona"
    return f"👩‍🚀 En el espacio hay <b>{total} {plural}</b>: {reparto} <i>(según Open Notify)</i>"


def generar(ctx):
    """Posición de la ISS y gente en el espacio; avisos si algo falla."""
    avisos = []
    bloques = []

    datos, motivo = ctx["descargar_json"](URL_ISS)
    if motivo:
        avisos.append(f"ISS: {motivo}")
    else:
        bloque = bloque_iss(datos)
        if bloque:
            bloques.append(bloque)
        else:
            avisos.append("ISS: respuesta con formato inesperado")

    datos, motivo = ctx["descargar_json"](URL_ASTRONAUTAS)
    if motivo:
        avisos.append(f"Open Notify: {motivo}; se omite la tripulación")
    else:
        linea = linea_astronautas(datos)
        if linea:
            bloques.append(linea)
        else:
            avisos.append("Open Notify: respuesta con formato inesperado; se omite la tripulación")

    if not bloques:
        return {"texto": None, "avisos": avisos}
    return {"texto": "\n\n".join(bloques), "avisos": avisos}
