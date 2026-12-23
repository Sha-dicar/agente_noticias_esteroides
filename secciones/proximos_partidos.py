"""Los próximos partidos de tu equipo de fútbol, en todas las competiciones.

`agenda_hoy` cuenta los de hoy; esta sección mira más adelante (lunes y jueves).
Fuente: calendario público de ESPN (no oficial, sin clave).

Opciones en config.json → secciones → proximos_partidos:
    "equipo": 86          (id de ESPN; 86 = Real Madrid)
    "nombre": "Real Madrid"
    "cuantos": 4
"""

from datetime import datetime, timedelta

from secciones import comun


ID = "proximos_partidos"
TITULO = "🗓️ Próximos partidos"
DESCRIPCION = "Los próximos partidos del Real Madrid en cualquier competición (ESPN)"
MOMENTOS = ("manana",)
ORDEN = 61
DIAS_SEMANA = (0, 3)

URL = ("https://site.api.espn.com/apis/site/v2/sports/soccer/all/teams/"
       "{equipo}/schedule?fixture=true")
EQUIPO_POR_DEFECTO = 86
CUANTOS_POR_DEFECTO = 4
DIAS_VISTA = 30

COMPETICIONES = {
    "Spanish LALIGA": "LaLiga",
    "UEFA Champions League": "Champions",
    "Spanish Copa del Rey": "Copa del Rey",
    "Spanish Supercopa": "Supercopa",
    "FIFA Club World Cup": "Mundial de Clubes",
}


def entero(valor, por_defecto, maximo):
    """Entero positivo hasta `maximo`; si no lo es, el valor por defecto."""
    if isinstance(valor, bool) or not isinstance(valor, int) or not 0 < valor <= maximo:
        return por_defecto
    return valor


def leer_partido(evento, equipo):
    """Convierte un evento de ESPN en un diccionario, o None si no sirve."""
    try:
        competicion = evento["competitions"][0]
        cuando = datetime.fromisoformat(competicion.get("date") or evento["date"])
        if cuando.tzinfo is None:
            return None
        rivales = {c["homeAway"]: c["team"] for c in competicion["competitors"]}
        local, visitante = rivales["home"], rivales["away"]
        en_casa = str(local.get("id")) == str(equipo)
        rival = visitante if en_casa else local
        if not rival.get("displayName"):
            return None
        return {
            "cuando": cuando.astimezone(),
            # ESPN pone una hora provisional hasta que la liga fija el horario.
            "hora_segura": evento.get("timeValid") is not False,
            "en_casa": en_casa,
            "rival": str(rival["displayName"]),
            "competicion": str((evento.get("league") or {}).get("name") or ""),
        }
    except (KeyError, IndexError, TypeError, ValueError, AttributeError,
            OverflowError, OSError):
        return None


def faltan(dias):
    return {0: "hoy", 1: "mañana"}.get(dias, f"en {dias} días")


def generar(ctx):
    opciones = ctx.get("opciones") or {}
    equipo = entero(opciones.get("equipo"), EQUIPO_POR_DEFECTO, 10**7)
    cuantos = entero(opciones.get("cuantos"), CUANTOS_POR_DEFECTO, 10)
    nombre = opciones.get("nombre")
    if not isinstance(nombre, str) or not nombre.strip():
        nombre = "Real Madrid"
    datos, motivo = ctx["descargar_json"](URL.format(equipo=equipo))
    if motivo:
        return {"texto": None, "avisos": [motivo]}
    eventos = datos.get("events") if isinstance(datos, dict) else None
    limite = ctx["hoy"] + timedelta(days=DIAS_VISTA)
    partidos = [leer_partido(e, equipo) for e in eventos] if isinstance(eventos, list) else []
    partidos = sorted(
        (p for p in partidos if p and ctx["hoy"] <= p["cuando"].date() <= limite),
        key=lambda p: p["cuando"],
    )[:cuantos]
    if not partidos:
        return None
    lineas = [f"<b>{comun.escapar(nombre)}</b>"]
    for partido in partidos:
        dia = partido["cuando"].date()
        hora = f", {partido['cuando']:%H:%M}" if partido["hora_segura"] else ", hora por fijar"
        sitio = "🏠" if partido["en_casa"] else "✈️"
        competicion = COMPETICIONES.get(partido["competicion"], partido["competicion"])
        final = f" · {comun.escapar(competicion)}" if competicion else ""
        lineas.append(
            f"{sitio} <b>{comun.escapar(partido['rival'])}</b> · "
            f"{comun.fecha_legible(dia)}{hora}{final} "
            f"<i>({faltan((dia - ctx['hoy']).days)})</i>"
        )
    return {"texto": "\n".join(lineas), "avisos": []}
