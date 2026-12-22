"""Hoy se juega: partidos de hoy de fútbol y de la NBA de esta noche.

Fuente: el marcador público de ESPN (JSON, sin clave), el mismo servicio que
usan `resultados.py` y `baloncesto.py`. No es una API oficial: si cambia o
falla, la sección devuelve avisos y el boletín sigue adelante.

- Fútbol (LaLiga, Champions, Copa del Rey y Premier): partidos cuya hora de
  Madrid cae hoy y que aún no han terminado.
- NBA: ESPN agrupa por fecha de Estados Unidos, así que los partidos con la
  fecha de hoy se juegan esta noche/madrugada en España.

Se marcan con ⭐ los partidos del Real Madrid y los de los equipos y jugadores
de `ctx["seguidos"]` (config.json → seguidos).
"""

import re

import resultados
import seguidos as modulo_seguidos
from secciones import comun


ID = "agenda_hoy"
TITULO = "📅 Hoy se juega"
DESCRIPCION = "Partidos de hoy (LaLiga, Champions, Copa, Premier) y NBA de esta noche"
MOMENTOS = ("manana",)
ORDEN = 25

# (nombre que se muestra, ruta de ESPN, ¿es la NBA?) en el orden del mensaje.
COMPETICIONES = (
    ("LaLiga", "soccer/esp.1", False),
    ("Champions League", "soccer/uefa.champions", False),
    ("Copa del Rey", "soccer/esp.copa_del_rey", False),
    ("Premier League", "soccer/eng.1", False),
    ("NBA", "basketball/nba", True),
)

URL = (
    "https://site.api.espn.com/apis/site/v2/sports/{ruta}/scoreboard"
    "?dates={fecha}&lang=es&region=es"
)

# Siempre destacamos al Real Madrid, aunque no esté en config.json.
EQUIPOS_FIJOS = ("Real Madrid",)

# En una noche normal hay 10-15 partidos de NBA: mostramos pocos para que la
# sección no se coma el boletín (primero los destacados).
MAXIMO_NBA = 4
MAXIMO_POR_COMPETICION = 10
MAXIMO_CANALES = 2

# Zona horaria para convertir las horas UTC de ESPN. None = la del sistema
# (en GitHub Actions es Europe/Madrid por la variable TZ). Los tests la fijan.
ZONA = None


def _dic(valor):
    """El valor si es un diccionario; si no, uno vacío (respuestas raras)."""
    return valor if isinstance(valor, dict) else {}


def _lista(valor):
    """El valor si es una lista; si no, una vacía (respuestas raras)."""
    return valor if isinstance(valor, list) else []


def _claves(seguido):
    """Textos normalizados que identifican a un seguido.

    `seguidos.validar_seguidos` ya deja la lista "claves"; si no está (por
    ejemplo, en un ctx escrito a mano) la construimos con nombre y "buscar".
    """
    claves = _lista(seguido.get("claves"))
    if not claves:
        claves = [seguido.get("nombre", "")] + _lista(seguido.get("buscar"))
    return [
        " ".join(modulo_seguidos.normalizar(c).split())
        for c in claves
        if isinstance(c, str) and c.strip()
    ]


def preparar_seguidos(lista):
    """Separa los seguidos en (claves de equipos, claves de jugadores)."""
    equipos = [" ".join(modulo_seguidos.normalizar(e).split()) for e in EQUIPOS_FIJOS]
    jugadores = []
    for seguido in lista or []:
        if not isinstance(seguido, dict):
            continue
        destino = jugadores if seguido.get("tipo") == "jugador" else equipos
        destino.extend(_claves(seguido))
    return equipos, jugadores


def _coincide(textos, claves):
    """True si alguna clave aparece como palabra completa en algún texto."""
    for texto in textos:
        normalizado = " ".join(modulo_seguidos.normalizar(texto).split())
        for clave in claves:
            if clave and re.search(rf"\b{re.escape(clave)}\b", normalizado):
                return True
    return False


def _nombre(competidor):
    equipo = _dic(competidor.get("team"))
    return str(equipo.get("displayName") or equipo.get("name") or "?")


def _canales(competicion):
    """Nombres de las cadenas de TV que da ESPN (sin repetir, como mucho 2)."""
    canales = []
    for emision in _lista(competicion.get("broadcasts")):
        for nombre in _lista(_dic(emision).get("names")):
            if isinstance(nombre, str) and nombre.strip() and nombre not in canales:
                canales.append(nombre.strip())
    return canales[:MAXIMO_CANALES]


def _atletas(competicion):
    """Nombres de los jugadores "líderes" que ESPN incluye en cada equipo.

    Es la única pista de jugadores que trae el marcador: sirve para destacar
    a un jugador seguido sin descargar plantillas enteras.
    """
    nombres = []
    for competidor in _lista(competicion.get("competitors")):
        for lider in _lista(_dic(competidor).get("leaders")):
            for dato in _lista(_dic(lider).get("leaders")):
                nombre = _dic(_dic(dato).get("athlete")).get("displayName")
                if isinstance(nombre, str):
                    nombres.append(nombre)
    return nombres


def extraer_partidos(datos):
    """Convierte la respuesta de ESPN en una lista de partidos sencillos.

    Cada partido: fecha (datetime UTC), local, visitante, estado ("pre", "in"
    o "post"), canales y atletas. Los eventos raros se ignoran.
    """
    partidos = []
    eventos = datos.get("events") if isinstance(datos, dict) else None
    if not isinstance(eventos, list):
        return partidos
    for evento in eventos:
        try:
            competicion = evento["competitions"][0]
            competidores = competicion["competitors"]
            local = next(c for c in competidores if c.get("homeAway") == "home")
            visitante = next(c for c in competidores if c.get("homeAway") == "away")
            estado = (evento.get("status") or competicion.get("status") or {})["type"]
        except (KeyError, IndexError, TypeError, StopIteration, AttributeError):
            continue
        fecha = resultados.fecha_utc(evento.get("date"))
        if fecha is None:
            continue
        partidos.append({
            "fecha": fecha,
            "local": _nombre(local),
            "visitante": _nombre(visitante),
            "estado": estado.get("state") if isinstance(estado, dict) else None,
            "terminado": isinstance(estado, dict) and estado.get("completed") is True,
            "canales": _canales(competicion),
            "atletas": _atletas(competicion),
        })
    return partidos


def es_destacado(partido, equipos, jugadores):
    """⭐ si juega un equipo seguido (o el Real Madrid) o un jugador seguido."""
    return _coincide([partido["local"], partido["visitante"]], equipos) or _coincide(
        partido["atletas"], jugadores
    )


def linea_partido(partido, destacado, con_canales=True):
    """'⭐ 21:00 · Real Madrid – Barcelona · 📺 DAZN'."""
    hora = partido["fecha"].astimezone(ZONA).strftime("%H:%M")
    linea = (
        f"{'⭐ ' if destacado else ''}{hora} · "
        f"{comun.escapar(partido['local'])} – {comun.escapar(partido['visitante'])}"
    )
    if partido["estado"] == "in":
        linea += " <i>(en juego)</i>"
    if con_canales and partido["canales"]:
        linea += " · 📺 " + comun.escapar(", ".join(partido["canales"]))
    return linea


def bloque_futbol(nombre, partidos, hoy, equipos, jugadores, con_canales=True):
    """Líneas de una competición de fútbol con los partidos de hoy (hora local)."""
    del_dia = [
        p for p in partidos
        if p["fecha"].astimezone(ZONA).date() == hoy
        and not p["terminado"] and p["estado"] in ("pre", "in", None)
    ]
    if not del_dia:
        return None
    del_dia.sort(key=lambda p: p["fecha"])
    lineas = [f"<b>{comun.escapar(nombre)}</b>"]
    for partido in del_dia[:MAXIMO_POR_COMPETICION]:
        destacado = es_destacado(partido, equipos, jugadores)
        lineas.append(linea_partido(partido, destacado, con_canales))
    if len(del_dia) > MAXIMO_POR_COMPETICION:
        lineas.append(f"<i>y {len(del_dia) - MAXIMO_POR_COMPETICION} más</i>")
    return "\n".join(lineas)


def bloque_nba(partidos, equipos, jugadores):
    """Partidos de la NBA de esta noche: primero los destacados, como mucho 4.

    Los canales que da ESPN para la NBA son de Estados Unidos (League Pass,
    cadenas locales), así que no se muestran.
    """
    pendientes = [p for p in partidos if not p["terminado"] and p["estado"] in ("pre", "in", None)]
    if not pendientes:
        return None
    marcados = [(p, es_destacado(p, equipos, jugadores)) for p in pendientes]
    # Destacados primero y, dentro de cada grupo, por hora.
    marcados.sort(key=lambda par: (not par[1], par[0]["fecha"]))
    elegidos = marcados[:MAXIMO_NBA]
    elegidos.sort(key=lambda par: par[0]["fecha"])
    lineas = ["<b>NBA</b> <i>(esta noche, hora de España)</i>"]
    for partido, destacado in elegidos:
        lineas.append(linea_partido(partido, destacado, con_canales=False))
    if len(marcados) > MAXIMO_NBA:
        resto = len(marcados) - MAXIMO_NBA
        lineas.append(f"<i>y {resto} partido{'s' if resto > 1 else ''} más</i>")
    return "\n".join(lineas)


def generar(ctx):
    """Agenda de hoy agrupada por competición; None si no se juega nada."""
    hoy = ctx["hoy"]
    fecha = hoy.strftime("%Y%m%d")
    equipos, jugadores = preparar_seguidos(ctx.get("seguidos"))
    # Las cadenas que da ESPN suelen ser de EE. UU. (ESPN+, ESPN Deportes);
    # config.json → secciones → agenda_hoy → "tv": false las oculta.
    con_canales = _dic(ctx.get("opciones")).get("tv", True) is not False
    bloques = []
    avisos = []
    for nombre, ruta, es_nba in COMPETICIONES:
        datos, motivo = ctx["descargar_json"](URL.format(ruta=ruta, fecha=fecha))
        if motivo:
            avisos.append(f"{nombre}: {motivo}")
            continue
        partidos = extraer_partidos(datos)
        if es_nba:
            bloque = bloque_nba(partidos, equipos, jugadores)
        else:
            bloque = bloque_futbol(nombre, partidos, hoy, equipos, jugadores, con_canales)
        if bloque:
            bloques.append(bloque)
    if not bloques:
        # Sin partidos no hay sección; si hubo fallos, los avisos sí se ven.
        return {"texto": None, "avisos": avisos} if avisos else None
    cabecera = f"<i>{comun.fecha_legible(hoy).capitalize()}</i>"
    return {"texto": cabecera + "\n" + "\n\n".join(bloques), "avisos": avisos}
