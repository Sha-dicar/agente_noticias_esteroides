"""Problema de ajedrez del día de Lichess, con la solución oculta en spoiler.

Fuente: https://lichess.org/api/puzzle/daily (pública, gratuita y sin clave).

Imagen del tablero: Lichess genera un GIF de cualquier posición en
lichess1.org/export/fen.gif a partir de su FEN (la descripción de la posición
en una línea). No hace falta reproducir la partida jugada a jugada: la
respuesta de la API ya trae `puzzle.fen` con la posición del problema. Si
algún día no viniera, la sección sale sin imagen en lugar de meter aquí un
reproductor de ajedrez (validar jugadas, enroques, capturas al paso...), que
sería mucho código frágil para un detalle visual.
"""

import re
import urllib.parse

from secciones import comun


ID = "ajedrez"
TITULO = "♟️ Problema de ajedrez"
DESCRIPCION = "Problema del día de Lichess con tablero y solución en spoiler"
MOMENTOS = ("tarde",)
ORDEN = 92

URL = "https://lichess.org/api/puzzle/daily"
URL_PROBLEMA = "https://lichess.org/training/"
URL_TABLERO = "https://lichess1.org/export/fen.gif?"

MAXIMO_TEMAS = 4

# Temas de Lichess (en inglés) → español. Los que no estén salen tal cual.
TEMAS = {
    "mate": "mate", "mateIn1": "mate en 1", "mateIn2": "mate en 2",
    "mateIn3": "mate en 3", "mateIn4": "mate en 4", "mateIn5": "mate en 5+",
    "advantage": "ventaja", "crushing": "ventaja decisiva", "equality": "igualdad",
    "opening": "apertura", "middlegame": "medio juego", "endgame": "final",
    "oneMove": "una jugada", "short": "corto", "long": "largo", "veryLong": "muy largo",
    "fork": "ataque doble", "pin": "clavada", "skewer": "enfilada",
    "sacrifice": "sacrificio", "discoveredAttack": "ataque a la descubierta",
    "doubleCheck": "jaque doble", "hangingPiece": "pieza colgada",
    "trappedPiece": "pieza atrapada", "deflection": "desviación",
    "attraction": "atracción", "clearance": "despeje", "interference": "interferencia",
    "intermezzo": "jugada intermedia", "quietMove": "jugada tranquila",
    "defensiveMove": "jugada defensiva", "zugzwang": "zugzwang",
    "xRayAttack": "rayos X", "capturingDefender": "captura del defensor",
    "exposedKing": "rey expuesto", "kingsideAttack": "ataque en el flanco de rey",
    "queensideAttack": "ataque en el flanco de dama", "backRankMate": "mate del pasillo",
    "smotheredMate": "mate de la coz", "promotion": "coronación",
    "underPromotion": "subpromoción", "advancedPawn": "peón avanzado",
    "enPassant": "captura al paso", "castling": "enroque",
    "rookEndgame": "final de torres", "pawnEndgame": "final de peones",
    "bishopEndgame": "final de alfiles", "knightEndgame": "final de caballos",
    "queenEndgame": "final de damas", "queenRookEndgame": "final de dama y torre",
    "master": "partida de maestros", "masterVsMaster": "maestro contra maestro",
    "superGM": "partida de súper GM",
}

RITMOS = {
    "ultraBullet": "ultrabala", "bullet": "bala", "blitz": "blitz",
    "rapid": "rápida", "classical": "clásica", "correspondence": "por correspondencia",
}

# Una jugada UCI: casilla de origen, de destino y, si corona, la pieza.
PATRON_UCI = re.compile(r"[a-h][1-8][a-h][1-8][qrbn]?")
# Posición FEN: 8 filas con piezas o números, turno, y el resto de campos.
PATRON_FEN = re.compile(r"([pnbrqkPNBRQK1-8]+/){7}[pnbrqkPNBRQK1-8]+ [wb] [KQkq-]+ [a-h1-8-]+ \d+ \d+")


def turno(problema):
    """'blancas' o 'negras': a quién le toca mover en el problema.

    Se lee del FEN; si no está, se deduce de `initialPly` (la última jugada
    ya hecha, contando desde 0): tras un número par de medias jugadas mueven
    las blancas.
    """
    fen = problema.get("fen")
    if isinstance(fen, str) and PATRON_FEN.fullmatch(fen.strip()):
        return "blancas" if fen.split()[1] == "w" else "negras"
    jugada = problema.get("initialPly")
    if isinstance(jugada, int) and jugada >= 0:
        return "blancas" if (jugada + 1) % 2 == 0 else "negras"
    return None


def solucion_legible(jugadas):
    """['c1c5', 'a5c7', 'e7e8q'] → 'c1-c5, a5-c7, e7-e8q'. None si hay algo raro."""
    if not isinstance(jugadas, list) or not jugadas:
        return None
    legibles = []
    for jugada in jugadas:
        if not isinstance(jugada, str) or not PATRON_UCI.fullmatch(jugada):
            return None
        legibles.append(f"{jugada[:2]}-{jugada[2:]}")
    return ", ".join(legibles)


def url_tablero(problema, color):
    """URL del GIF de Lichess con la posición, o None si el FEN no es válido."""
    fen = problema.get("fen")
    if not isinstance(fen, str) or not PATRON_FEN.fullmatch(fen.strip()):
        return None
    parametros = {"fen": fen.strip(), "color": "white" if color == "blancas" else "black"}
    ultima = problema.get("lastMove")
    if isinstance(ultima, str) and PATRON_UCI.fullmatch(ultima):
        parametros["lastMove"] = ultima  # resalta la última jugada del rival
    return URL_TABLERO + urllib.parse.urlencode(parametros, quote_via=urllib.parse.quote)


def temas_legibles(temas):
    """Los primeros temas traducidos y separados por comas."""
    if not isinstance(temas, list):
        return ""
    nombres = [TEMAS.get(t, t) for t in temas if isinstance(t, str)]
    return ", ".join(nombres[:MAXIMO_TEMAS])


def generar(ctx):
    """Problema del día con enlace, imagen del tablero y solución oculta."""
    datos, motivo = ctx["descargar_json"](URL)
    if motivo:
        return {"texto": None, "avisos": [f"Lichess: {motivo}"]}
    problema = datos.get("puzzle") if isinstance(datos, dict) else None
    if not isinstance(problema, dict):
        return {"texto": None, "avisos": ["Lichess: respuesta sin 'puzzle'"]}
    identificador = problema.get("id")
    solucion = solucion_legible(problema.get("solution"))
    if not isinstance(identificador, str) or not re.fullmatch(r"[A-Za-z0-9]+", identificador):
        return {"texto": None, "avisos": ["Lichess: problema sin identificador válido"]}
    if not solucion:
        return {"texto": None, "avisos": ["Lichess: problema sin solución válida"]}

    color = turno(problema)
    # El ritmo de la partida original (rápida, blitz...) es un dato curioso.
    partida = datos.get("game") if isinstance(datos.get("game"), dict) else {}
    perf = partida.get("perf") if isinstance(partida.get("perf"), dict) else {}
    ritmo = perf.get("key") if isinstance(perf.get("key"), str) else None

    cabecera = "🧩 <b>Problema del día</b>"
    rating = problema.get("rating")
    # bool es un tipo de int en Python: lo descartamos aparte.
    if isinstance(rating, int) and not isinstance(rating, bool):
        cabecera += f" · dificultad {rating}"
    lineas = [cabecera]
    temas = temas_legibles(problema.get("themes"))
    if temas:
        lineas.append(f"<i>{comun.escapar(temas)}</i>")
    if color:
        frase = f"Juegan las <b>{color}</b>: encuentra la mejor jugada"
        if ritmo in RITMOS:
            frase += f" (sale de una partida {RITMOS[ritmo]})"
        lineas.append(frase + ".")
    lineas.append("👉 " + comun.enlace(URL_PROBLEMA + identificador, "Resolver en Lichess"))
    # La solución alterna nuestras jugadas con las respuestas del rival.
    lineas.append(
        "Solución <i>(origen-destino, alternando con el rival)</i>: "
        f"<tg-spoiler>{comun.escapar(solucion)}</tg-spoiler>"
    )

    resultado = {"texto": "\n".join(lineas), "avisos": []}
    imagen = url_tablero(problema, color)
    if imagen:
        resultado["imagen"] = imagen
    else:
        resultado["avisos"].append("Lichess: sin FEN válido, se envía sin tablero")
    return resultado
