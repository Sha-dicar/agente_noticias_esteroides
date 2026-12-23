"""Tenis: partidos de Alcaraz (y otros tenistas seguidos) de ayer y de hoy.

Fuente: el marcador público de ESPN para el circuito ATP y el WTA (JSON, sin
clave). Sin `dates`, ESPN devuelve el torneo en curso (o el último) con
todos sus partidos, así que buscamos ahí:
- los partidos de ayer (hora de Madrid) de los tenistas seguidos, con el
  resultado;
- los partidos de hoy de los tenistas seguidos, con la hora;
- el campeón de un torneo cuya final individual fue ayer.
Si no hay nada de eso, la sección devuelve None.

Motor: se probó el marcador de MotoGP de ESPN (racing/motogp) y responde
"Failed to get events endpoint" (HTTP 400), y la Fórmula 1 ya tiene su propia
sección, así que de momento aquí solo hay tenis.

Tenistas seguidos: config.json → secciones → tenis_motor → "tenistas"
(por defecto ["Carlos Alcaraz"]).
"""

import datetime
import re

import resultados
import seguidos as modulo_seguidos
from secciones import comun


ID = "tenis_motor"
TITULO = "🎾 Tenis"
DESCRIPCION = "Partidos de Alcaraz (u otros tenistas) de ayer y hoy y campeones (ESPN)"
MOMENTOS = ("manana",)
ORDEN = 28

CIRCUITOS = (
    ("ATP", "https://site.api.espn.com/apis/site/v2/sports/tennis/atp/scoreboard?lang=es&region=es"),
    ("WTA", "https://site.api.espn.com/apis/site/v2/sports/tennis/wta/scoreboard?lang=es&region=es"),
)
TENISTAS_POR_DEFECTO = ("Carlos Alcaraz",)

# Zona para las horas UTC de ESPN. None = la del sistema (Europe/Madrid en
# GitHub Actions). Los tests la fijan.
ZONA = None

# Rondas de ESPN (en inglés) → español.
RONDAS = {
    "Final": "final", "Semifinal": "semifinal", "Quarterfinal": "cuartos",
    "Round of 16": "octavos", "Round 1": "1.ª ronda", "Round 2": "2.ª ronda",
    "Round 3": "3.ª ronda", "Round 4": "4.ª ronda", "Group Stage": "fase de grupos",
}


def _dic(valor):
    """El valor si es un diccionario; si no, uno vacío (respuestas raras)."""
    return valor if isinstance(valor, dict) else {}


def _lista(valor):
    """El valor si es una lista; si no, una vacía (respuestas raras)."""
    return valor if isinstance(valor, list) else []


def claves_tenistas(nombres):
    """Nombre completo y apellido normalizados: 'Carlos Alcaraz' → ['carlos alcaraz', 'alcaraz']."""
    claves = []
    for nombre in nombres:
        normalizado = " ".join(modulo_seguidos.normalizar(nombre).split())
        for clave in (normalizado, normalizado.split(" ")[-1] if normalizado else ""):
            if clave and clave not in claves:
                claves.append(clave)
    return claves


def es_seguido(nombre, claves):
    normalizado = " ".join(modulo_seguidos.normalizar(nombre).split())
    return any(re.search(rf"\b{re.escape(c)}\b", normalizado) for c in claves)


def ronda(competicion):
    nombre = _dic(competicion.get("round")).get("displayName")
    nombre = nombre if isinstance(nombre, str) else ""
    if nombre.startswith("Qualifying"):
        return "previa"
    return RONDAS.get(nombre, nombre)


def _jugador(competidor):
    """Nombre del tenista (o de la pareja, en dobles)."""
    atleta = _dic(competidor.get("athlete")) or _dic(competidor.get("roster"))
    return str(atleta.get("displayName") or "?")


def _sets(ganador, perdedor):
    """'6-2 7-6 (9-7)' desde el punto de vista del ganador."""
    sets = []
    for juego_g, juego_p in zip(_lista(ganador.get("linescores")),
                                _lista(perdedor.get("linescores"))):
        if not isinstance(juego_g, dict) or not isinstance(juego_p, dict):
            return ""
        try:
            texto = f"{int(juego_g['value'])}-{int(juego_p['value'])}"
            if juego_g.get("tiebreak") is not None and juego_p.get("tiebreak") is not None:
                texto += f" ({int(juego_g['tiebreak'])}-{int(juego_p['tiebreak'])})"
        except (KeyError, TypeError, ValueError, OverflowError):
            return ""
        sets.append(texto)
    return " ".join(sets)


def extraer_partidos(datos):
    """Lista plana de partidos individuales: torneo, fecha, ronda, jugadores...

    ESPN anida torneo → agrupación (individual masculino, dobles...) →
    partidos. Solo nos quedamos con los individuales ("-singles").
    """
    partidos = []
    eventos = datos.get("events") if isinstance(datos, dict) else None
    for evento in eventos if isinstance(eventos, list) else []:
        if not isinstance(evento, dict):
            continue
        torneo = str(evento.get("name") or "torneo")
        for grupo in _lista(evento.get("groupings")):
            slug = str(_dic(_dic(grupo).get("grouping")).get("slug") or "")
            if not slug.endswith("-singles"):
                continue
            for competicion in _lista(grupo.get("competitions")):
                if not isinstance(competicion, dict):
                    continue
                competidores = _lista(competicion.get("competitors"))
                estado = _dic(_dic(competicion.get("status")).get("type"))
                if len(competidores) < 2 or not estado:
                    continue
                uno, otro = competidores[0], competidores[1]
                fecha = resultados.fecha_utc(competicion.get("date"))
                if fecha is None or not isinstance(uno, dict) or not isinstance(otro, dict):
                    continue
                partidos.append({
                    # str(): el id sirve de clave de un conjunto (debe ser "hashable").
                    "id": str(competicion.get("id") or ""),
                    "torneo": torneo,
                    "fecha": fecha,
                    "ronda": ronda(competicion),
                    "a": uno,
                    "b": otro,
                    "terminado": estado.get("completed") is True,
                    "estado": estado.get("state"),
                })
    return partidos


def donde(partido):
    """'final, Nitto ATP Finals' (ya escapado); sin ronda, solo el torneo."""
    if partido["ronda"]:
        return f"{comun.escapar(partido['ronda'])}, {comun.escapar(partido['torneo'])}"
    return comun.escapar(partido["torneo"])


def linea_resultado(partido, claves):
    """'✅ Carlos Alcaraz gana a Alexander Zverev 6-2 7-6 (9-7) · final, Nitto ATP Finals'."""
    a, b = partido["a"], partido["b"]
    if a.get("winner") is True:
        ganador, perdedor = a, b
    elif b.get("winner") is True:
        ganador, perdedor = b, a
    else:
        return None
    nombre_g, nombre_p = _jugador(ganador), _jugador(perdedor)
    seguido_gana = es_seguido(nombre_g, claves)
    icono = "✅" if seguido_gana else "❌"
    if seguido_gana and partido["ronda"] == "final":
        icono = "🏆"
    if seguido_gana:
        frase = f"<b>{comun.escapar(nombre_g)}</b> gana a {comun.escapar(nombre_p)}"
    else:
        frase = f"<b>{comun.escapar(nombre_p)}</b> pierde ante {comun.escapar(nombre_g)}"
    marcador = _sets(ganador, perdedor)
    if seguido_gana:
        detalle = marcador
    else:
        # El marcador siempre se cuenta desde el ganador del partido.
        detalle = f"({marcador})" if marcador else ""
    return (
        f"{icono} {frase} {comun.escapar(detalle)}".rstrip()
        + f" · {donde(partido)}"
    )


def linea_hoy(partido, claves):
    """'🕒 15:10 · Carlos Alcaraz – Alexander Zverev · final, Nitto ATP Finals'."""
    hora = partido["fecha"].astimezone(ZONA).strftime("%H:%M")
    nombres = []
    for competidor in (partido["a"], partido["b"]):
        nombre = comun.escapar(_jugador(competidor))
        nombres.append(f"<b>{nombre}</b>" if es_seguido(_jugador(competidor), claves) else nombre)
    en_juego = " <i>(en juego)</i>" if partido["estado"] == "in" else ""
    return (
        f"🕒 {hora} · {' – '.join(nombres)}{en_juego}"
        f" · {donde(partido)}"
    )


def linea_campeon(partido):
    """'🏆 Nitto ATP Finals: campeón Carlos Alcaraz'."""
    for competidor in (partido["a"], partido["b"]):
        if competidor.get("winner") is True:
            return (
                f"🏆 {comun.escapar(partido['torneo'])}: gana "
                f"<b>{comun.escapar(_jugador(competidor))}</b>"
            )
    return None


def generar(ctx):
    """Resultados de ayer, partidos de hoy y campeones; None si no hay nada."""
    hoy = ctx["hoy"]
    ayer = hoy - datetime.timedelta(days=1)
    opciones = _dic(ctx.get("opciones"))
    nombres = opciones.get("tenistas") or TENISTAS_POR_DEFECTO
    if isinstance(nombres, str):
        nombres = [nombres]  # "tenistas": "Carlos Alcaraz" también vale
    if not isinstance(nombres, (list, tuple)):
        nombres = TENISTAS_POR_DEFECTO
    nombres = [n for n in nombres if isinstance(n, str)]
    claves = claves_tenistas(nombres)
    de_ayer, de_hoy, campeones = [], [], []
    avisos = []
    vistos = set()
    for circuito, url in CIRCUITOS:
        datos, motivo = ctx["descargar_json"](url)
        if motivo:
            avisos.append(f"{circuito}: {motivo}")
            continue
        for partido in extraer_partidos(datos):
            # En los Grand Slam el marcador ATP también trae el cuadro femenino.
            clave = (partido["id"], partido["torneo"])
            if partido["id"] and clave in vistos:
                continue
            vistos.add(clave)
            dia = partido["fecha"].astimezone(ZONA).date()
            seguido = any(es_seguido(_jugador(c), claves) for c in (partido["a"], partido["b"]))
            if dia == ayer and partido["terminado"]:
                if seguido:
                    linea = linea_resultado(partido, claves)
                    if linea:
                        de_ayer.append((partido["fecha"], linea))
                elif partido["ronda"] == "final":
                    linea = linea_campeon(partido)
                    if linea:
                        campeones.append((partido["fecha"], linea))
            # "post" sin terminar es un partido cancelado o suspendido.
            elif (
                dia == hoy and seguido and not partido["terminado"]
                and partido["estado"] != "post"
            ):
                de_hoy.append((partido["fecha"], linea_hoy(partido, claves)))
    bloques = []
    if de_ayer or campeones:
        lineas = [linea for _f, linea in sorted(de_ayer) + sorted(campeones)]
        bloques.append("<b>Ayer</b>\n" + "\n".join(lineas))
    if de_hoy:
        bloques.append("<b>Hoy</b>\n" + "\n".join(linea for _f, linea in sorted(de_hoy)))
    if not bloques:
        return {"texto": None, "avisos": avisos} if avisos else None
    return {"texto": "\n\n".join(bloques), "avisos": avisos}
