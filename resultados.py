"""Resultados de fútbol del día anterior (LaLiga, Premier League y Champions).

Los datos salen del marcador público de ESPN (JSON, sin clave). No es una API
oficial: puede cambiar o fallar, y por eso cada fallo se convierte en un aviso
y nunca detiene el radar.

Las funciones de análisis y de formato son puras (no usan red) para poder
probarlas con datos de ejemplo.
"""

import datetime
import html
import json
import re

import fuentes


# (nombre que se muestra, código de la liga en ESPN), en el orden del mensaje.
COMPETICIONES = (
    ("LaLiga", "esp.1"),
    ("Premier League", "eng.1"),
    ("Champions League", "uefa.champions"),
)

# lang y region piden los nombres de los equipos en español.
URL_MARCADOR = (
    "https://site.api.espn.com/apis/site/v2/sports/soccer/{liga}/scoreboard"
    "?dates={fecha}&lang=es&region=es"
)

# Una respuesta normal ocupa unos cientos de KB; el límite evita descargas
# enormes si el servicio devuelve algo inesperado.
LIMITE_BYTES = 3 * 1024 * 1024

MESES = (
    "ene", "feb", "mar", "abr", "may", "jun",
    "jul", "ago", "sep", "oct", "nov", "dic",
)


def descargar_json(url):
    """Descarga y analiza un JSON. Devuelve (datos, None) o (None, motivo).

    Reutiliza fuentes.descargar_datos para compartir timeout, User-Agent y
    descompresión gzip acotada en memoria (protección frente a gzip enormes).
    """
    contenido, _codigo, motivo = fuentes.descargar_datos(
        url, limite_bytes=LIMITE_BYTES
    )
    if motivo:
        return None, motivo

    try:
        return json.loads(contenido), None
    except ValueError as error:
        return None, f"JSON inválido: {error}"


def fecha_utc(texto):
    """Convierte una fecha ISO-8601 ('2026-11-24T20:00Z', '.000Z', '+00:00') en datetime UTC."""
    if not isinstance(texto, str) or not texto.strip():
        return None
    limpio = texto.strip()
    for formato in ("%Y-%m-%dT%H:%MZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            fecha = datetime.datetime.strptime(limpio, formato)
        except ValueError:
            continue
        return fecha.replace(tzinfo=datetime.timezone.utc)
    if "T" not in limpio and "t" not in limpio:
        return None
    try:
        iso = limpio[:-1] + "+00:00" if limpio.endswith(("Z", "z")) else limpio
        fecha = datetime.datetime.fromisoformat(iso)
    except ValueError:
        return None
    if fecha.tzinfo is None:
        return fecha.replace(tzinfo=datetime.timezone.utc)
    return fecha.astimezone(datetime.timezone.utc)


# Alias de compatibilidad para llamadas internas anteriores.
_fecha_utc = fecha_utc


def _equipo(competidores, lado):
    """Devuelve el competidor local ("home") o visitante ("away")."""
    for competidor in competidores:
        if isinstance(competidor, dict) and competidor.get("homeAway") == lado:
            return competidor
    return None


def _marcador(competidor):
    """Goles de un equipo como texto.

    El marcador del día trae "2"; el calendario de un equipo (el de la
    selección) trae {"value": 2.0, "displayValue": "2"}. Si viene None,
    devuelve "".
    """
    goles = competidor.get("score", "")
    if isinstance(goles, dict):
        goles = goles.get("displayValue", "")
    if goles is None:
        return ""
    return str(goles)


def extraer_partidos(datos):
    """Convierte la respuesta de ESPN en una lista de partidos sencillos.

    Cada partido es un diccionario con id, fecha (datetime UTC), local,
    visitante, goles_local, goles_visitante y terminado. Los eventos con un
    formato inesperado se ignoran en vez de romper el radar. Sirve para el
    marcador del día y para el calendario de un equipo, que guarda el estado
    dentro de la competición en lugar de en el evento.
    """
    partidos = []
    eventos = datos.get("events") if isinstance(datos, dict) else None
    if not isinstance(eventos, list):
        return partidos

    for evento in eventos:
        try:
            competicion = evento["competitions"][0]
            local = _equipo(competicion["competitors"], "home")
            visitante = _equipo(competicion["competitors"], "away")
            estado_contenedor = evento.get("status")
            if not isinstance(estado_contenedor, dict) or "type" not in estado_contenedor:
                estado_contenedor = competicion["status"]
            estado = estado_contenedor["type"]
            terminado = estado.get("completed") is True
            state = estado.get("state")
            partido = {
                "id": str(evento["id"]),
                "fecha": fecha_utc(evento.get("date")),
                "local": local["team"]["displayName"],
                "visitante": visitante["team"]["displayName"],
                "goles_local": _marcador(local),
                "goles_visitante": _marcador(visitante),
                "terminado": terminado,
                # En ESPN, status.type.state vale "pre" antes de empezar,
                # "in" durante el partido y "post" cuando termina (o si se
                # suspende/cancela con completed=False).
                "en_juego": state == "in" and not terminado,
                "programado": (state in (None, "pre")) and not terminado,
            }
        except (KeyError, IndexError, TypeError, AttributeError):
            continue
        if partido["fecha"] is None:
            continue
        partidos.append(partido)
    return partidos


def terminados_del_dia(partidos, dia):
    """Partidos terminados cuya fecha local (hora del sistema) es `dia`.

    En GitHub Actions la hora del sistema es Europe/Madrid (variable TZ).
    Se ordenan por hora y se quitan los repetidos por id.
    """
    vistos = set()
    elegidos = []
    for partido in sorted(partidos, key=lambda p: p["fecha"]):
        if not partido["terminado"] or partido["id"] in vistos:
            continue
        if partido["fecha"].astimezone().date() != dia:
            continue
        vistos.add(partido["id"])
        elegidos.append(partido)
    return elegidos


def resultados_del_dia(dia, descargar=descargar_json):
    """Devuelve (bloques, avisos) con los resultados de `dia`.

    `bloques` es una lista de (nombre de la competición, partidos) solo con
    las competiciones que jugaron. ESPN agrupa los partidos por la fecha de
    Estados Unidos, que va unas horas por detrás de España: se piden ese día
    y el anterior, y después se filtra por la fecha local.
    """
    bloques = []
    avisos = []
    fechas = [dia - datetime.timedelta(days=1), dia]

    for nombre, liga in COMPETICIONES:
        partidos = []
        fallo = None
        for fecha in fechas:
            url = URL_MARCADOR.format(liga=liga, fecha=fecha.strftime("%Y%m%d"))
            datos, error = descargar(url)
            if error:
                fallo = error
                continue
            partidos.extend(extraer_partidos(datos))
        if fallo:
            avisos.append(f"Resultados de {nombre}: {fallo}")
        del_dia = terminados_del_dia(partidos, dia)
        if del_dia:
            bloques.append((nombre, del_dia))
    return bloques, avisos


# Calendario de la selección española de fútbol en ESPN (164 es su id). Trae
# los partidos de todas las competiciones: Nations League, amistosos, etc.
URL_SELECCION = (
    "https://site.api.espn.com/apis/site/v2/sports/soccer/all/teams/164/"
    "schedule?lang=es&region=es"
)


def resultado_seleccion(dia, descargar=descargar_json):
    """Devuelve (bloque, aviso) con el partido de España de `dia`.

    `bloque` es ("Selección española", partidos) o None si España no jugó.
    """
    datos, error = descargar(URL_SELECCION)
    if error:
        return None, f"Resultados de la selección: {error}"
    del_dia = terminados_del_dia(extraer_partidos(datos), dia)
    if not del_dia:
        return None, None
    return ("Selección española", del_dia), None


def _dia_legible(dia):
    return f"{dia.day} {MESES[dia.month - 1]}"


def linea_partido(partido):
    """"Local 2-1 Visitante" con los nombres escapados para HTML."""
    local = html.escape(partido["local"], quote=False)
    visitante = html.escape(partido["visitante"], quote=False)
    marcador = f"{partido['goles_local']}-{partido['goles_visitante']}"
    return f"{local} {html.escape(marcador)} {visitante}"


def formatear_resultados(dia, bloques, extras=()):
    """Devuelve el texto HTML del mensaje, o None si no hubo nada que contar.

    `bloques` son (competición, partidos) de fútbol. `extras` son
    (título, líneas HTML ya escapadas) de otros deportes, como el baloncesto,
    y van detrás.
    """
    extras = [(titulo, lineas) for titulo, lineas in extras if lineas]
    if not bloques and not extras:
        return None

    lineas = [f"<b>Resultados del {_dia_legible(dia)}</b>"]
    for nombre, partidos in bloques:
        lineas.append("")
        lineas.append(f"<b>{html.escape(nombre, quote=False)}</b>")
        for partido in partidos:
            lineas.append(linea_partido(partido))
    for titulo, lineas_extra in extras:
        lineas.append("")
        lineas.append(f"<b>{html.escape(titulo, quote=False)}</b>")
        lineas.extend(lineas_extra)
    return "\n".join(lineas)


def texto_plano(texto_html):
    """Quita las etiquetas HTML para mostrar el mensaje en la consola."""
    return html.unescape(re.sub(r"<[^>]+>", "", texto_html))
