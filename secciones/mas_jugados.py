"""Los juegos con más jugadores a la vez en Steam (domingos por la mañana).

`steam_ofertas` cuenta lo que está rebajado; aquí, a qué está jugando la gente
y qué ha subido o bajado desde la semana pasada. API pública de Steam, sin clave.
"""

from secciones import comun


ID = "mas_jugados"
TITULO = "🕹️ Lo más jugado en Steam"
DESCRIPCION = "Top 7 de jugadores simultáneos en Steam y cambios de la semana (domingos)"
MOMENTOS = ("manana",)
ORDEN = 78
DIAS_SEMANA = (6,)

URL_RANKING = "https://api.steampowered.com/ISteamChartsService/GetMostPlayedGames/v1/"
URL_JUEGO = "https://store.steampowered.com/api/appdetails?appids={appid}&filters=basic&l=spanish"
CUANTOS = 7


def entero(valor):
    """Entero positivo de tamaño razonable, o None."""
    if isinstance(valor, bool) or not isinstance(valor, int) or not 0 < valor < 10**12:
        return None
    return valor


def movimiento(puesto, anterior):
    """Cómo ha cambiado de puesto respecto a la semana pasada."""
    if anterior is None:
        return "🆕"
    if anterior == puesto:
        return "="
    return f"↑{anterior - puesto}" if anterior > puesto else f"↓{puesto - anterior}"


def nombre_juego(ctx, appid):
    """Nombre del juego en la tienda, o None si no se puede saber."""
    datos, motivo = ctx["descargar_json"](URL_JUEGO.format(appid=appid))
    try:
        nombre = None if motivo else datos[str(appid)]["data"]["name"]
    except (KeyError, TypeError):
        return None
    return nombre if isinstance(nombre, str) and nombre.strip() else None


def generar(ctx):
    datos, motivo = ctx["descargar_json"](URL_RANKING)
    if motivo:
        return {"texto": None, "avisos": [motivo]}
    try:
        puestos = datos["response"]["ranks"]
    except (KeyError, TypeError):
        puestos = None
    lineas = []
    # Se miran algunos de más por si alguno ya no tiene ficha en la tienda.
    for fila in puestos[:CUANTOS + 5] if isinstance(puestos, list) else []:
        if not isinstance(fila, dict):
            continue
        puesto, appid = entero(fila.get("rank")), entero(fila.get("appid"))
        jugadores = entero(fila.get("peak_in_game"))
        if None in (puesto, appid, jugadores):
            continue
        nombre = nombre_juego(ctx, appid)
        if nombre is None:
            continue
        enlace = comun.enlace(f"https://store.steampowered.com/app/{appid}/",
                              comun.recortar(nombre, 60))
        lineas.append(f"{puesto}. <b>{enlace}</b> · {comun.numero(jugadores)} jugadores "
                      f"<i>({movimiento(puesto, entero(fila.get('last_week_rank')))})</i>")
        if len(lineas) == CUANTOS:
            break
    if not lineas:
        return {"texto": None, "avisos": ["la respuesta no trae juegos"]}
    lineas.append("<i>Orden del ranking de Steam, con el pico de jugadores del día y "
                  "el cambio de puesto en una semana</i>")
    return {"texto": "\n".join(lineas), "avisos": []}
