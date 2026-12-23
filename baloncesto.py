"""Baloncesto: resultados del Real Madrid en la Euroliga y la noche de la NBA.

- Euroliga: API pública de la propia Euroliga (JSON, sin clave). Solo los
  partidos del Real Madrid. La Liga Endesa no tiene una fuente abierta
  equivalente (ESPN da de alta la liga pero sin partidos), así que no está.
- NBA: marcador público de ESPN, el mismo servicio que los resultados de
  fútbol. Se buscan los equipos y jugadores seguidos de config.json.

Como en resultados.py, cada fallo es un aviso y nunca detiene el radar, y las
funciones de análisis y formato son puras.
"""

import datetime
import html
import re
import time

import resultados
from seguidos import normalizar


URL_EUROLIGA = (
    "https://api-live.euroleague.net/v2/competitions/E/seasons/"
    "E{temporada}/games?teamCode=MAD"
)
URL_NBA_MARCADOR = (
    "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
    "?dates={fecha}"
)
URL_NBA_RESUMEN = (
    "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary"
    "?event={id}"
)

# Pausa entre resúmenes de partidos NBA, para no saturar el servicio.
PAUSA_RESUMENES = 1


def temporada_euroliga(dia):
    """Año en que empezó la temporada: diciembre de 2026 -> 2026 (E2026)."""
    return dia.year if dia.month >= 8 else dia.year - 1


def _nombre_club(equipo):
    club = equipo.get("club") or {}
    return club.get("abbreviatedName") or club.get("name") or ""


def extraer_partidos_euroliga(datos):
    """Partidos de la API de la Euroliga con la forma de resultados.py.

    Así se puede reutilizar resultados.terminados_del_dia. Los partidos mal
    formados se ignoran.
    """
    partidos = []
    lista = datos.get("data") if isinstance(datos, dict) else None
    if not isinstance(lista, list):
        return partidos
    for juego in lista:
        try:
            local = juego["local"]
            visitante = juego["road"]
            partido = {
                "id": str(juego["gameCode"]),
                # "2026-12-04T19:45:00Z": el mismo formato que ESPN.
                "fecha": resultados.fecha_utc(juego["utcDate"]),
                "local": _nombre_club(local),
                "visitante": _nombre_club(visitante),
                "goles_local": (
                    "" if local.get("score") is None else str(local.get("score", ""))
                ),
                "goles_visitante": (
                    ""
                    if visitante.get("score") is None
                    else str(visitante.get("score", ""))
                ),
                "terminado": juego.get("played") is True,
            }
        except (KeyError, TypeError, AttributeError):
            continue
        if partido["fecha"] is None or not partido["local"] or not partido["visitante"]:
            continue
        partidos.append(partido)
    return partidos


def madrid_euroliga(dia, descargar=resultados.descargar_json):
    """Devuelve (líneas HTML, aviso) del Real Madrid en la Euroliga de `dia`."""
    url = URL_EUROLIGA.format(temporada=temporada_euroliga(dia))
    datos, error = descargar(url)
    if error:
        return [], f"Euroliga: {error}"
    del_dia = resultados.terminados_del_dia(extraer_partidos_euroliga(datos), dia)
    return [resultados.linea_partido(partido) for partido in del_dia], None


def _coincide(nombre, seguido):
    """True si el nombre completo de ESPN es el de un jugador seguido.

    Se exige el nombre completo (o un texto de "buscar" idéntico): con el
    apellido solo, "Curry" sumaría también las estadísticas de Seth Curry.
    """
    return " ".join(normalizar(nombre).split()) in seguido["claves"]


def _es_equipo_seguido(nombre_equipo, equipos):
    texto = " ".join(normalizar(nombre_equipo).split())
    return any(
        re.search(rf"(?<!\w){re.escape(clave)}(?!\w)", texto)
        for equipo in equipos
        for clave in equipo["claves"]
    )


def lineas_jugadores(resumen, jugadores, en_juego=False):
    """Líneas de estadísticas de los jugadores seguidos en un partido.

    Lee el "boxscore" del resumen de ESPN: por equipo, una tabla con los
    nombres de las columnas ("MIN", "PTS", "REB", "AST"...) y una fila por
    jugador. Se usan los nombres de columna en lugar de posiciones fijas por
    si ESPN cambia el orden. Con `en_juego=True` añade "(en juego)" para
    partidos de la Costa Oeste que siguen activos a las 07:17.
    """
    lineas = []
    sufijo = " (en juego)" if en_juego else ""
    try:
        equipos = resumen["boxscore"]["players"]
    except (KeyError, TypeError):
        return lineas
    for equipo in equipos if isinstance(equipos, list) else []:
        try:
            siglas = equipo["team"].get("abbreviation", "")
            tabla = equipo["statistics"][0]
            # Con "or []", una tabla nula (null) cuenta como vacía.
            columnas = tabla["names"] or []
            filas = tabla["athletes"] or []
        except (KeyError, IndexError, TypeError, AttributeError):
            continue
        for fila in filas:
            try:
                nombre = fila["athlete"]["displayName"]
            except (KeyError, TypeError):
                continue
            seguido = next((j for j in jugadores if _coincide(nombre, j)), None)
            if seguido is None:
                continue
            valores = dict(zip(columnas, fila.get("stats") or []))
            nombre_html = html.escape(seguido["nombre"], quote=False)
            siglas_html = html.escape(siglas, quote=False)
            # A veces ESPN marca didNotPlay=False pero devuelve todo a cero
            # (0 min, 0 pts, 0 reb, 0 ast); lo tratamos igual que "no jugó"
            # para no imprimir "0 pts, 0 reb, 0 ast en 0 min".
            sin_actividad = (
                valores.get("MIN", "") in ("", "0", "0:00", "--")
                and all(
                    valores.get(campo, "") in ("", "0", "--")
                    for campo in ("PTS", "REB", "AST")
                )
            )
            if fila.get("didNotPlay") or not valores or sin_actividad:
                estado_txt = (
                    "sin minutos aún (en juego)" if en_juego else "no jugó"
                )
                lineas.append(f"{nombre_html} ({siglas_html}): {estado_txt}")
                continue
            lineas.append(
                f"{nombre_html} ({siglas_html}): "
                f"{html.escape(valores.get('PTS', '?'))} pts, "
                f"{html.escape(valores.get('REB', '?'))} reb, "
                f"{html.escape(valores.get('AST', '?'))} ast en "
                f"{html.escape(valores.get('MIN', '?'))} min{sufijo}"
            )
    return lineas


def noche_nba(dia_eeuu, jugadores, equipos, descargar=resultados.descargar_json,
              pausa=PAUSA_RESUMENES):
    """Devuelve (líneas HTML, avisos) de la jornada NBA de `dia_eeuu`.

    Primero los marcadores de los partidos de equipos seguidos y después las
    estadísticas de los jugadores seguidos. ESPN agrupa por fecha de Estados
    Unidos: la noche española del 1 al 2 de diciembre es el 1 de diciembre.
    Incluye tanto partidos terminados como los que siguen en juego a primera
    hora de la mañana (Costa Oeste), para no perder estadísticas de jugadores
    seguidos ni de los españoles.
    """
    if not jugadores and not equipos:
        return [], []
    avisos = []
    datos, error = descargar(
        URL_NBA_MARCADOR.format(fecha=dia_eeuu.strftime("%Y%m%d"))
    )
    if error:
        return [], [f"NBA: {error}"]
    activos = [
        p
        for p in resultados.extraer_partidos(datos)
        if p["terminado"] or p.get("en_juego")
    ]

    lineas = []
    for partido in activos:
        if _es_equipo_seguido(partido["local"], equipos) or _es_equipo_seguido(
            partido["visitante"], equipos
        ):
            sufijo = " (en juego)" if partido.get("en_juego") else ""
            lineas.append(resultados.linea_partido(partido) + sufijo)

    if jugadores:
        for indice, partido in enumerate(activos):
            if indice and pausa:
                time.sleep(pausa)
            resumen, error = descargar(URL_NBA_RESUMEN.format(id=partido["id"]))
            if error:
                avisos.append(f"NBA ({partido['local']}): {error}")
                continue
            lineas.extend(
                lineas_jugadores(
                    resumen, jugadores, en_juego=bool(partido.get("en_juego"))
                )
            )
    return lineas, avisos


def dia_nba_de_la_noche(hoy):
    """Fecha de EE. UU. de los partidos jugados la noche anterior a `hoy`."""
    return hoy - datetime.timedelta(days=1)
