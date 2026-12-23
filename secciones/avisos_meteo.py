"""Avisos meteorológicos oficiales activos (amarillo, naranja o rojo).

Fuente: MeteoAlarm (https://meteoalarm.org), que publica los avisos de AEMET
para España en un feed Atom público y sin clave. Cada entrada del feed es un
aviso de una zona con su nivel (`cap:severity`), su fenómeno (`cap:event`) y
cuándo empieza (`cap:onset`) y termina (`cap:expires`).

Por defecto se miran las tres zonas de aviso de la Comunidad de Madrid; en
config.json → secciones → avisos_meteo → zonas se pueden poner otras (se busca
el texto dentro del nombre de la zona, sin mayúsculas ni tildes), por ejemplo
["Campiña sevillana", "Litoral de Cádiz"].

Si no hay avisos vigentes hoy o mañana en esas zonas, la sección no sale.
"""

import unicodedata
import xml.etree.ElementTree as ET
from datetime import date, datetime, time, timedelta

from secciones import comun


ID = "avisos_meteo"
TITULO = "⚠️ Avisos meteorológicos"
DESCRIPCION = "Avisos oficiales activos hoy/mañana en tus zonas (MeteoAlarm/AEMET)"
MOMENTOS = ("manana", "noche")
ORDEN = 11

URL = "https://feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-spain"
ENLACE_AEMET = "https://www.aemet.es/es/eltiempo/prediccion/avisos"

# Zonas de aviso de AEMET en la Comunidad de Madrid. "Madrid" cubre "Sierra de
# Madrid"; las otras dos zonas no llevan la palabra Madrid en su nombre.
ZONAS_POR_DEFECTO = ["Madrid", "Metropolitana y Henares", "Sur, Vegas y Oeste"]
MAXIMO_ZONAS = 10
MAXIMO_AVISOS = 8

# Espacios de nombres XML del feed (Atom y CAP, el formato de alertas).
NS = {
    "atom": "http://www.w3.org/2005/Atom",
    "cap": "urn:oasis:names:tc:emergency:cap:1.2",
}

# Nivel CAP → (emoji, color, gravedad). "Minor" (verde) no es un aviso.
NIVELES = {
    "moderate": ("🟡", "amarillo", 1),
    "severe": ("🟠", "naranja", 2),
    "extreme": ("🔴", "rojo", 3),
}

# Fenómeno (en inglés en el feed, sin espacios ni guiones) → texto en español.
FENOMENOS = {
    "wind": "viento",
    "snow": "nieve",
    "snowice": "nieve y hielo",
    "rain": "lluvia",
    "coastalevent": "fenómenos costeros",
    "thunderstorm": "tormentas",
    "thunderstorms": "tormentas",
    "fog": "niebla",
    "hightemperature": "calor",
    "lowtemperature": "frío",
    "forestfire": "riesgo de incendio",
    "avalanches": "aludes",
    "avalanche": "aludes",
    "flooding": "inundaciones",
    "rainflood": "lluvia e inundaciones",
    "dust": "polvo en suspensión",
    # Avisos propios de AEMET que MeteoAlarm deja en español.
    "galerna": "galerna",
    "rissagas": "rissagas",
}


def normalizar(texto):
    """Minúsculas y sin tildes, para comparar nombres de zonas."""
    texto = unicodedata.normalize("NFKD", str(texto or "").lower())
    return "".join(c for c in texto if not unicodedata.combining(c)).strip()


def zonas_pedidas(opciones):
    """Lee opciones["zonas"]; si no hay o no valen, las de Madrid."""
    zonas = opciones.get("zonas") if isinstance(opciones, dict) else None
    if isinstance(zonas, str):
        zonas = [zonas]
    if not isinstance(zonas, list):
        return ZONAS_POR_DEFECTO
    limpias = [z.strip() for z in zonas if isinstance(z, str) and z.strip()]
    return limpias[:MAXIMO_ZONAS] or ZONAS_POR_DEFECTO


def fecha_iso(texto):
    """Convierte '2026-12-22T08:00:00+00:00' en datetime con zona, o None."""
    try:
        valor = datetime.fromisoformat(str(texto).strip())
    except (TypeError, ValueError):
        return None
    if valor.tzinfo is None:
        # Sin zona no sabemos a qué hora se refiere: mejor descartarlo.
        return None
    return valor


def nombre_fenomeno(evento):
    """'Moderate snow warning' → 'nieve'. Si no se conoce, el texto original."""
    palabras = normalizar(evento).split()
    sobrantes = {"moderate", "severe", "extreme", "minor", "warning"}
    clave = "".join(p for p in palabras if p not in sobrantes)
    clave = "".join(c for c in clave if c.isalpha())
    return FENOMENOS.get(clave, " ".join(str(evento or "").split()) or "aviso")


def leer_avisos(texto):
    """Convierte el XML del feed en una lista de diccionarios sencillos.

    Devuelve (avisos, motivo). `motivo` es None si el XML se pudo leer.
    """
    if not isinstance(texto, str) or not texto.strip():
        return [], "respuesta vacía"
    try:
        raiz = ET.fromstring(texto)
    except ET.ParseError as error:
        return [], f"XML inválido: {error}"
    avisos = []
    for entrada in raiz.findall("atom:entry", NS):
        def campo(nombre):
            return (entrada.findtext(f"cap:{nombre}", default="", namespaces=NS)
                    or "").strip()

        # Solo avisos reales; "Cancel" anula uno anterior y no se muestra.
        if campo("status").lower() not in ("", "actual"):
            continue
        if campo("message_type").lower() == "cancel":
            continue
        nivel = NIVELES.get(campo("severity").lower())
        inicio = fecha_iso(campo("onset")) or fecha_iso(campo("effective"))
        fin = fecha_iso(campo("expires"))
        zona = " ".join(campo("areaDesc").split())
        if not nivel or not inicio or not fin or not zona:
            continue
        avisos.append({
            "zona": zona,
            "fenomeno": nombre_fenomeno(campo("event")),
            "emoji": nivel[0],
            "color": nivel[1],
            "gravedad": nivel[2],
            "inicio": inicio,
            "fin": fin,
        })
    return avisos, None


def en_mis_zonas(aviso, zonas):
    """True si el nombre de la zona del aviso contiene alguna zona pedida."""
    nombre = normalizar(aviso["zona"])
    return any(normalizar(z) in nombre for z in zonas)


def vigentes(avisos, ahora, hoy):
    """Avisos que siguen activos ahora o empiezan antes de que acabe mañana.

    `ahora` debe llevar zona horaria: el límite (medianoche del día después de
    mañana) se calcula en esa misma zona local.
    """
    try:
        limite = datetime.combine(hoy + timedelta(days=2), time(), tzinfo=ahora.tzinfo)
    except OverflowError:  # `hoy` en el último día del calendario
        return []
    elegidos = []
    vistos = set()
    for aviso in avisos:
        if aviso["fin"] <= ahora or aviso["inicio"] >= limite:
            continue
        # El feed repite el mismo aviso como "Alert" y "Update": uno basta.
        clave = (aviso["zona"], aviso["fenomeno"], aviso["color"],
                 aviso["inicio"], aviso["fin"])
        if clave in vistos:
            continue
        vistos.add(clave)
        elegidos.append(aviso)
    elegidos.sort(key=lambda a: (a["inicio"], -a["gravedad"], a["zona"]))
    return elegidos


def hora_legible(momento, hoy, zona):
    """'hoy 09:00', 'mañana 17:59' o '24/12 10:00' en la hora local `zona`."""
    try:
        local = momento.astimezone(zona)
    except (OverflowError, OSError, ValueError):
        # Fechas absurdas del feed (año 1 o 9999): pasarlas a otra zona se
        # sale del calendario. Se muestran tal cual vienen.
        local = momento
    # Restar dos fechas nunca se sale del calendario (sumar un día a la
    # última fecha posible, sí): por eso se compara la diferencia en días.
    distancia = (local.date() - hoy).days
    if distancia == 0:
        dia = "hoy"
    elif distancia == 1:
        dia = "mañana"
    elif distancia == -1:
        dia = "ayer"
    else:
        dia = local.strftime("%d/%m")
    return f"{dia} {local.strftime('%H:%M')}"


def linea_aviso(aviso, hoy, zona):
    """'🟠 Sierra de Madrid: nieve (naranja) · hoy 09:00 → hoy 17:59'."""
    return (
        f"{aviso['emoji']} <b>{comun.escapar(aviso['zona'])}</b>: "
        f"{comun.escapar(aviso['fenomeno'])} ({aviso['color']}) · "
        f"{hora_legible(aviso['inicio'], hoy, zona)} → {hora_legible(aviso['fin'], hoy, zona)}"
    )


def ahora_con_zona(ahora):
    """`ahora` con zona horaria; si no vale (o Windows no puede convertirlo,
    como pasa con fechas anteriores a 1970), la hora actual del sistema."""
    if isinstance(ahora, datetime):
        try:
            return ahora.astimezone()
        except (OverflowError, OSError, ValueError):
            pass
    return datetime.now().astimezone()


def generar(ctx):
    """Avisos vigentes en las zonas pedidas, o None si no hay ninguno."""
    hoy = ctx.get("hoy")
    ahora = ctx.get("ahora")
    if not isinstance(hoy, date):
        return None
    if isinstance(hoy, datetime):  # un datetime también es un date: nos quedamos con el día
        hoy = hoy.date()
    # astimezone() sin argumentos añade la zona del sistema (TZ=Europe/Madrid
    # en el runner); si ya tenía zona, la respeta. Así se puede comparar con
    # las horas del feed, que vienen en UTC.
    ahora = ahora_con_zona(ahora)

    texto, motivo = ctx["descargar_texto"](URL)
    if motivo:
        return {"texto": None, "avisos": [f"MeteoAlarm: {motivo}"]}
    avisos, motivo = leer_avisos(texto)
    if motivo:
        return {"texto": None, "avisos": [f"MeteoAlarm: {motivo}"]}

    zonas = zonas_pedidas(ctx.get("opciones") or {})
    mios = vigentes([a for a in avisos if en_mis_zonas(a, zonas)], ahora, hoy)
    if not mios:
        return None
    lineas = [linea_aviso(aviso, hoy, ahora.tzinfo) for aviso in mios[:MAXIMO_AVISOS]]
    if len(mios) > MAXIMO_AVISOS:
        resto = comun.cantidad_con_nombre(len(mios) - MAXIMO_AVISOS, "aviso", "avisos")
        lineas.append(f"<i>…y {resto} más.</i>")
    lineas.append(f"<i>Detalles en {comun.enlace(ENLACE_AEMET, 'AEMET')}.</i>")
    return {"texto": "\n".join(lineas), "avisos": []}
