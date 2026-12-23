"""Auditoría de TODAS las secciones: contrato común, datos raros y casos límite.

Sin red y sin escribir nada. La idea central es `RESPUESTAS`: una respuesta
de ejemplo (con la forma real) por cada API. Primero se comprueba que con ella
cada sección cumple el contrato de `secciones/__init__.py`; después se cambia
cada dato, uno a uno, por valores raros y se comprueba que nada se rompe.

Ejecutar: .venv/Scripts/python -B -m unittest test_auditoria_secciones
"""

import ast
import copy
import functools
import http.client
import json
import re
import unittest
import urllib.error
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from unittest import mock

import motor_secciones
import telegram_texto
from secciones import (
    arxiv, avisos_meteo, buenos_dias, carburantes, cielo, comun, cumpleanos,
    dia_mundial, divisas, festivos, github_trending, hacker_news, libro_semanal,
    luz, quiz_historia, quiz_titulares, recordatorios, repaso, reto_python,
    series_hoy, tenis_motor,
)


HOY = date(2026, 12, 21)                     # lunes
AHORA = datetime(2026, 12, 21, 7, 17)        # la ejecución de la mañana
AHORA_UTC = AHORA.astimezone(timezone.utc)   # con la zona del sistema, como el código

SECCIONES, PROBLEMAS = motor_secciones.descubrir()

# Texto externo con todo lo que puede romper el HTML de Telegram.
MALICIOSO = "Tom & Jerry <b>x</i> </pre> <script> \"q\" 'a' 🎉 &amp; ñ"

# Lo que puede llegar en un JSON en lugar del dato esperado.
RAROS = (None, True, 0, -7, "", "12", float("nan"), float("inf"), [], {}, [None], [[]], {"a": 1}, MALICIOSO)


def iso(horas):
    """Fecha ISO en UTC a `horas` de AHORA."""
    return (AHORA_UTC + timedelta(hours=horas)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _partido_espn(horas, local, visitante):
    return {
        "date": iso(horas), "name": "x", "status": {"type": {"state": "pre", "completed": False}},
        "competitions": [{
            "broadcasts": [{"names": ["DAZN"]}],
            "competitors": [
                {"homeAway": "home", "team": {"displayName": local},
                 "leaders": [{"leaders": [{"athlete": {"displayName": "Alguien"}}]}]},
                {"homeAway": "away", "team": {"displayName": visitante}},
            ]}]}


def _equipo(puesto):
    return {"team": {"displayName": f"Equipo {puesto}", "shortDisplayName": f"Eq {puesto}"},
            "stats": [{"name": "rank", "value": puesto}, {"name": "points", "value": 60 - puesto},
                      {"name": "gamesPlayed", "value": 17}, {"name": "pointDifferential", "value": 9 - puesto}]}


def _tenista(nombre, gana, juegos):
    return {"athlete": {"displayName": nombre}, "winner": gana,
            "linescores": [{"value": j} for j in juegos]}


def _piloto(id_, nombre, puesto):
    return {"position": str(puesto), "positionText": str(puesto), "points": "18", "status": "Finished",
            "Driver": {"driverId": id_, "givenName": "N.", "familyName": nombre},
            "Constructors": [{"name": "Equipo"}]}


def _emision(nombre, temporada, episodio, **serie):
    base = {"id": sum(map(ord, nombre)), "name": nombre, "type": "Scripted", "weight": 95,
            "url": "https://www.tvmaze.com/shows/1", "rating": {"average": 8.1},
            "webChannel": {"name": "Netflix"}, "network": None}
    base.update(serie)
    return {"season": temporada, "number": episodio, "show": base, "_embedded": {"show": base},
            "url": "https://www.tvmaze.com/episodes/1"}


def _prevision(dias=(0, 1)):
    n = len(dias)
    return {"daily": {
        "time": [(HOY + timedelta(days=d)).isoformat() for d in dias],
        "weather_code": [61, 0][:n], "temperature_2m_max": [12.4, 18.6][:n],
        "temperature_2m_min": [1.2, 5.0][:n], "precipitation_probability_max": [80, 0][:n],
        "uv_index_max": [2.0, 8.0][:n], "wind_speed_10m_max": [20.0, 60.0][:n]}}


def _luz(dia):
    return {"included": [{"type": "PVPC", "attributes": {"values": [
        {"value": 100 + h, "datetime": f"{dia.isoformat()}T{h:02d}:00:00.000+01:00"} for h in range(24)]}}]}


def _articulo_wiki(titulo, visitas):
    return {"title": titulo, "titles": {"normalized": titulo}, "views": visitas, "type": "standard",
            "namespace": {"id": 0}, "description": "descripción", "extract": "Un extracto.",
            "content_urls": {"desktop": {"page": "https://es.wikipedia.org/wiki/X"}}}


MESES_JPL = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

# (trozo de la URL, respuesta). Se usa la primera cuyo trozo está en la URL.
RESPUESTAS = {
    "agenda_hoy": [("scoreboard", {"events": [_partido_espn(5, "Real Madrid", "Getafe"),
                                              _partido_espn(6, "Betis", "Celta")]})],
    "ajedrez": [("puzzle/daily", {"game": {"perf": {"key": "blitz"}}, "puzzle": {
        "id": "abc12", "rating": 1800, "initialPly": 40, "solution": ["c1c5", "a5c7"],
        "themes": ["fork", "endgame"], "lastMove": "a1a2",
        "fen": "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"}})],
    "boe": [("boe.es", {"data": {"sumario": {"diario": [{"seccion": [{"codigo": "3", "departamento": [{
        "item": {"titulo": "Orden de 1 de diciembre, por la que se convocan becas",
                 "url_html": "https://www.boe.es/a"},
        "epigrafe": [{"item": [{"titulo": "Resolución, por la que se conceden ayudas",
                                "url_html": "https://www.boe.es/b"}]}]}]}]}]}}})],
    "calidad_aire": [("air-quality", {"hourly": dict(
        {"time": [f"{HOY}T{h:02d}:00" for h in range(3)], "european_aqi": [20, 65, 40],
         "pm2_5": [3.0, 4.5, 2.0], "ozone": [50, 60.4, 40]},
        grass_pollen=[0, 60, 1], olive_pollen=[None, None, None])})],
    "carburantes": [("Carburantes", {"ListaEESSPrecio": [
        {"Provincia": "MADRID", "Municipio": "Getafe", "Rótulo": "REPSOL", "Dirección": "CALLE MAYOR, 1",
         "Precio Gasolina 95 E5": "1,459", "Precio Gasoleo A": "1,399"},
        {"Provincia": "MADRID", "Municipio": "Madrid", "Rótulo": "BP", "Dirección": "CALLE SOL, 2",
         "Precio Gasolina 95 E5": "1,399", "Precio Gasoleo A": ""}]})],
    "clasificacion": [("standings", {"children": [{"standings": {
        "entries": [_equipo(i) for i in range(1, 13)]}}]})],
    "dato_ine": [("wstempus", {"Data": [
        {"Anyo": 2026, "FK_Periodo": 10, "Valor": 3.1}, {"Anyo": 2026, "FK_Periodo": 11, "Valor": 3.0}]})],
    "divisas": [("frankfurter", {"rates": {
        "2026-12-17": {"USD": 1.07, "GBP": 0.85, "CHF": 0.93, "JPY": 173.1},
        "2026-12-18": {"USD": 1.08, "GBP": 0.85, "CHF": 0.92, "JPY": 174.0}}})],
    "espacio_ahora": [
        ("wheretheiss", {"latitude": 40.4, "longitude": -3.7, "altitude": 420.5, "velocity": 27600.1,
                         "timestamp": int(AHORA_UTC.timestamp()), "visibility": "daylight"}),
        ("astros", {"people": [{"craft": "ISS", "name": "A"}, {"craft": "Tiangong", "name": "B"}]})],
    "estado_servicios": [
        ("githubstatus", {"status": {"indicator": "major", "description": "Partial outage"}}),
        ("status.json", {"status": {"indicator": "none", "description": "All good"}})],
    "festivos": [("PublicHolidays", [
        {"date": "2026-12-25", "localName": "Navidad", "name": "Christmas Day", "global": True, "counties": None},
        {"date": "2027-01-01", "localName": "Año Nuevo", "name": "New Year's Day", "global": True, "counties": None},
        {"date": "2027-01-06", "localName": "Reyes", "name": "Epiphany", "global": False, "counties": ["ES-MD"]}])],
    "formula1": [
        ("last/results", {"MRData": {"RaceTable": {"Races": [{
            "raceName": "Qatar Grand Prix", "date": "2026-12-20", "time": "12:00:00Z",
            "Results": [_piloto("max", "Uno", 1), _piloto("sainz", "Sainz", 2), _piloto("x", "Tres", 3)]}]}}}),
        ("next.json", {"MRData": {"RaceTable": {"Races": [{
            "raceName": "Spanish Grand Prix", "date": "2026-12-27", "time": "12:00:00Z",
            "Circuit": {"circuitName": "Montmeló", "Location": {"country": "Spain"}},
            "Qualifying": {"date": "2026-12-26", "time": "12:00:00Z"}}]}}}),
        ("driverStandings", {"MRData": {"StandingsTable": {"StandingsLists": [
            {"DriverStandings": [_piloto("max", "Uno", 1), _piloto("alonso", "Alonso", 2)]}]}}})],
    "foto_del_dia": [("featured", {"image": {
        "title": "File:X.jpg", "file_page": "https://commons.wikimedia.org/wiki/File:X.jpg",
        "thumbnail": {"source": "https://upload.wikimedia.org/thumb/x/960px-X.jpg"},
        "image": {"source": "https://upload.wikimedia.org/x/X.jpg", "width": 4000},
        "artist": {"text": "Autora"}, "license": {"type": "CC BY-SA 4.0"},
        "description": {"text": "Una foto"}, "structured": {"captions": {"es": "Pie"}}}})],
    "github_trending": [("search/repositories", {"items": [
        {"full_name": "a/b", "html_url": "https://github.com/a/b", "stargazers_count": 1234,
         "language": "Python", "description": "Hace cosas"}]})],
    "hacker_news": [
        ("topstories", [1, 2]),
        ("/item/", {"id": 1, "type": "story", "title": "Show HN", "url": "https://a.com", "score": 10,
                    "descendants": 3})],
    "juegos_gratis": [
        ("epicgames", {"data": {"Catalog": {"searchStore": {"elements": [
            {"title": "Juego A", "productSlug": "juego-a", "offerMappings": [{"pageSlug": "a"}],
             "catalogNs": {"mappings": [{"pageSlug": "a"}]},
             "keyImages": [{"type": "OfferImageWide", "url": "https://cdn.epic.com/a.jpg"}],
             "promotions": {"promotionalOffers": [{"promotionalOffers": [
                 {"startDate": iso(-24), "endDate": iso(48), "discountSetting": {"discountPercentage": 0}}]}],
                 "upcomingPromotionalOffers": []}},
            {"title": "Juego B", "productSlug": "juego-b", "keyImages": [],
             "promotions": {"promotionalOffers": [], "upcomingPromotionalOffers": [{"promotionalOffers": [
                 {"startDate": iso(48), "endDate": iso(96), "discountSetting": {"discountPercentage": 0}}]}]}},
        ]}}}}),
        ("gamerpower", [{"title": "Cosa (Steam) Giveaway", "worth": "$9.99", "status": "Active",
                         "open_giveaway_url": "https://www.gamerpower.com/open/x"}])],
    "lanzamientos": [("thespacedevs", {"results": [{
        "name": "Falcon 9 | Starlink", "net": iso(20), "probability": 90,
        "status": {"abbrev": "Go"}, "net_precision": {"abbrev": "MIN"},
        "rocket": {"configuration": {"full_name": "Falcon 9"}}, "mission": {"name": "Starlink"},
        "pad": {"name": "SLC-40", "location": {"name": "Florida"}},
        "launch_service_provider": {"name": "SpaceX"}}]})],
    "libro_semanal": [("gutendex", {"results": [
        {"id": 2000, "title": "Don Quijote", "download_count": 9000,
         "authors": [{"name": "Cervantes Saavedra, Miguel de", "birth_year": 1547, "death_year": 1616}],
         "formats": {"text/html": "https://www.gutenberg.org/2000.html",
                     "image/jpeg": "https://www.gutenberg.org/2000.jpg"}}]})],
    "luz": [("ree.es", _luz(HOY))],
    "clima_espacial": [
        ("jpl.nasa", {"fields": ["des", "cd", "dist", "h", "fullname"], "data": [
            ["2026 YO1", (AHORA_UTC + timedelta(hours=9)).strftime("%Y-") + MESES_JPL[
                (AHORA_UTC + timedelta(hours=9)).month - 1]
             + (AHORA_UTC + timedelta(hours=9)).strftime("-%d %H:%M"), "0.001", "28.1", "(2026 YO1)"]]}),
        ("noaa", [{"time_tag": (AHORA_UTC + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%S"), "kp": 7.0}])],
    "ia_tendencias": [
        ("models", [{"id": "org/Modelo-30B", "likes": 2516, "downloads": 34632, "pipeline_tag": "text-generation"}]),
        ("daily_papers", [{"paper": {"id": "2612.1", "title": "Un artículo", "upvotes": 9}}])],
    "mas_jugados": [
        ("GetMostPlayedGames", {"response": {"ranks": [
            {"rank": 1, "appid": 730, "last_week_rank": 2, "peak_in_game": 1211235}]}}),
        ("appdetails", {"730": {"success": True, "data": {"name": "Counter-Strike 2"}}})],
    "mercados": [("finance.yahoo", {"chart": {"result": [{
        "meta": {"currency": "EUR", "gmtoffset": 3600},
        "timestamp": [int(AHORA_UTC.timestamp()) - 86400 * d for d in (1, 0)],
        "indicators": {"quote": [{"close": [100.0, 101.5]}]}}]}})],
    "proximos_partidos": [("schedule", {"events": [{
        "date": iso(48), "timeValid": True, "league": {"name": "Spanish LALIGA"},
        "competitions": [{"date": iso(48), "competitors": [
            {"homeAway": "home", "team": {"id": "86", "displayName": "Real Madrid"}},
            {"homeAway": "away", "team": {"id": "9", "displayName": "Getafe"}}]}]}]})],
    "nacimientos": [("births", {"births": [
        {"text": "Fulana, actriz española.", "year": 1962, "pages": [{
            "title": "Fulana", "titles": {"normalized": "Fulana"}, "description": "actriz española",
            "extract": "Larga vida.", "thumbnail": {"source": "x"},
            "content_urls": {"desktop": {"page": "https://es.wikipedia.org/wiki/Fulana"}}}]}]})],
    "quiz_historia": [("events", {"events": [
        {"year": 1968, "text": "Despega el Apolo 8, la primera misión tripulada que orbita la Luna"}]})],
    "series_hoy": [("schedule/web", [_emision("Serie Uno", 1, 1), _emision("Serie Dos", 3, 4)]),
                   ("schedule?country", [_emision("Serie Tres", 2, 1)])],
    "steam_ofertas": [("steampowered", {"specials": {"items": [
        {"id": 10, "name": "Juego", "discount_percent": 70, "final_price": 1799, "original_price": 5999,
         "currency": "EUR", "discount_expiration": int(AHORA_UTC.timestamp()) + 86400 * 3}]}})],
    "tenis_motor": [("tennis", {"events": [{"name": "Torneo", "groupings": [
        {"grouping": {"slug": "mens-singles"}, "competitions": [
            {"id": "1", "date": iso(-20), "round": {"displayName": "Final"},
             "status": {"type": {"state": "post", "completed": True}},
             "competitors": [_tenista("Carlos Alcaraz", True, (6, 7)), _tenista("Otro", False, (2, 5))]},
            {"id": "2", "date": iso(5), "round": {"displayName": "Round 1"},
             "status": {"type": {"state": "pre", "completed": False}},
             "competitors": [_tenista("Carlos Alcaraz", None, ()), _tenista("Otro", None, ())]}]}]}]})],
    "terremotos": [("usgs", {"features": [{
        "properties": {"mag": 6.1, "time": (AHORA_UTC.timestamp() - 3600) * 1000,
                       "place": "54 km W of Atka, Alaska", "url": "https://earthquake.usgs.gov/x",
                       "alert": "yellow"},
        "geometry": {"coordinates": [1.0, 2.0, 35.0]}}]})],
    "tiempo": [("api.open-meteo", _prevision())],
    "versiones": [("endoflife", [
        {"cycle": "3.14", "releaseDate": "2025-10-07", "latest": "3.14.2", "latestReleaseDate": "2026-12-05",
         "eol": "2030-10-31", "lts": False, "codename": "X"},
        {"cycle": "3.12", "releaseDate": "2023-10-02", "latest": "3.12.12", "latestReleaseDate": "2026-10-05",
         "eol": "2027-01-31", "lts": True}])],
    "wikipedia": [("featured", {"tfa": _articulo_wiki("Destacado", 1), "mostread": {
        "date": "2026-12-20Z", "articles": [_articulo_wiki("Uno", 900), _articulo_wiki("Dos", 800)]}})],
}


def _entrada_aviso(zona="Sierra de Madrid", evento="Moderate snow warning", desde=1, hasta=9):
    return (f"<entry><cap:areaDesc>{zona}</cap:areaDesc><cap:event>{evento}</cap:event>"
            f"<cap:severity>Moderate</cap:severity><cap:status>Actual</cap:status>"
            f"<cap:onset>{iso(desde)}</cap:onset><cap:expires>{iso(hasta)}</cap:expires></entry>")


def feed_avisos(entradas):
    return ('<feed xmlns="http://www.w3.org/2005/Atom" xmlns:cap="urn:oasis:names:tc:emergency:cap:1.2">'
            + "".join(entradas) + "</feed>")


def _rss(enlace):
    cuando = (AHORA_UTC - timedelta(hours=3)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    return (f"<rss version='2.0'><channel><item><title>No, esto no es verdad</title><link>{enlace}</link>"
            f"<category>Verificaciones</category><pubDate>{cuando}</pubDate></item></channel></rss>")


TEXTOS = {
    "arxiv": [("arxiv", '<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/abs/1</id>'
               '<title>An LLM agent</title><summary>We do things. More.</summary>'
               '<link href="http://arxiv.org/abs/1"/></entry></feed>')],
    "avisos_meteo": [("meteoalarm", feed_avisos([_entrada_aviso()]))],
    "bulos": [("maldita", _rss("https://maldita.es/malditobulo/1")), ("efe", _rss("https://verifica.efe.com/2"))],
    "terremotos": [("ign.es", '<rss xmlns:geo="http://www.w3.org/2003/01/geo/wgs84_pos#"><channel><item>'
                    "<link>https://www.ign.es/x</link><description>Se ha producido un terremoto de magnitud 2.8 en "
                    "GOLFO DE CÁDIZ en la fecha "
                    + (AHORA_UTC - timedelta(hours=2)).strftime("%d/%m/%Y %H:%M:%S")
                    + "</description><geo:lat>36.5</geo:lat><geo:long>-7.0</geo:long></item></channel></rss>")],
}


def _noticia(titulo, fuente, horas=2, categoria="futbol", **extra):
    return dict({"titulo": titulo, "enlace": "https://ejemplo.com/n", "fuente": fuente, "categoria": categoria,
                 "descripcion": "El equipo presenta un estadio renovado con capacidad enorme para aficionados.",
                 "fecha": AHORA_UTC.timestamp() - horas * 3600, "seguido": False}, **extra)


RADAR = {
    "avisos": [{"fuente": "Medio Roto", "categoria": "futbol", "motivo": "HTTP 500"}],
    "dormidas": [{"fuente": "Medio Dormido", "categoria": "futbol", "dias": 90}],
    "categorias": [
        {"id": "futbol", "titulo": "Fútbol", "noticias": [
            _noticia("No creerás lo del estadio Bernabéu renovado", "Marca", seguido=True),
            _noticia("El estadio Bernabéu renovado estrena cubierta", "Xataka", 3)]},
        {"id": "ia", "titulo": "IA", "noticias": [
            _noticia("Bernabéu: estadio renovado con robots", "Genbeta", 4, "ia"),
            _noticia("Python estrena versión", "El País", 5, "ia")]}]}


def _visto(dias, titulo, fuente, categoria):
    momento = (AHORA_UTC - timedelta(days=dias) + timedelta(hours=5)).isoformat()
    return {"clave_enlace": "https://ejemplo.com/v", "titulo": titulo, "fuente": fuente,
            "categoria": categoria, "visto": momento}


REGISTRO = {"version": 1, "noticias": [
    _visto(7, "Titular de hace una semana", "Marca", "futbol"),
    _visto(3, "Noticia de hace tres días", "Xataka", "ia"),
    _visto(2, "Otra cosa", "AS", "nba"), _visto(4, "Más cosas", "Genbeta", "datos")]
    + [_visto(20 + i, f"Vieja {i}", "Medio Callado", "datos") for i in range(3)]}

OPCIONES = {
    "agenda_hoy": {"tv": True},
    "arxiv": {"palabras": ["agent"], "cantidad": 3},
    "avisos_meteo": {"zonas": ["Madrid"]},
    "boe": {"palabras": ["becas"]},
    "bulos": {"fuentes": ["maldita"], "horas": 24},
    "calidad_aire": {"ciudades": [{"nombre": "Lugo", "lat": 43.0, "lon": -7.5}]},
    "carburantes": {"provincia": 28, "municipio": "Getafe"},
    "cielo": {"lugar": "Lugo", "lat": 43.0, "lon": -7.5},
    "clasificacion": {"equipos": ["Betis"]},
    "cumpleanos": {"fechas": [{"nombre": "Ana", "fecha": "12-23", "anio": 1990, "tipo": "cumpleaños"}]},
    "dato_ine": {"series": [{"codigo": "IPC290750", "nombre": "IPC"}]},
    "divisas": {"monedas": ["USD"]},
    "festivos": {"comunidad": "ES-MD"},
    "formula1": {"pilotos": ["alonso"]},
    "github_trending": {"dias": 7, "cantidad": 5},
    "hacker_news": {"cantidad": 5},
    "proyecto_del_dia": {"excluir_categorias": ["Juegos"]},
    "recordatorios": {"semanales": [{"dia": "lunes", "texto": "Reciclar"}],
                      "mensuales": [{"dia": 21, "texto": "Pagar"}],
                      "cuentas_atras": [{"fecha": "2027-08-01", "texto": "Vacaciones"}]},
    "series_hoy": {"maximo": 5},
    "tenis_motor": {"tenistas": ["Carlos Alcaraz"]},
    "terremotos": {"magnitud_mundo": 5.5, "magnitud_espana": 2.5},
    "tiempo": {"ciudades": [{"nombre": "Lugo", "lat": 43.0, "lon": -7.5}]},
    "versiones": {"productos": ["python"]},
}


# ---------------------------------------------------------------- ayudas ---

def _servir(tabla):
    def descargar(url):
        for trozo, datos in tabla:
            if trozo in url:
                return datos, None
        return None, "HTTP 404"
    return descargar


def contexto(id_=None, jsons=None, textos=None, momento="manana", opciones=None, **otros):
    """ctx falso con las respuestas de ejemplo de la sección `id_`.

    Las respuestas se sirven sin copiar: ninguna sección debe modificarlas (lo
    comprueba test_no_modifica_sus_datos).
    """
    ctx = {
        "hoy": HOY, "ahora": AHORA, "momento": momento, "seguidos": [], "opciones_todas": {},
        "descargar_json": _servir(RESPUESTAS.get(id_, []) if jsons is None else jsons),
        "descargar_texto": _servir(TEXTOS.get(id_, []) if textos is None else textos),
        "opciones": copy.deepcopy(OPCIONES.get(id_, {})) if opciones is None else opciones,
    }
    ctx.update(otros)
    # Copias para que ningún test ensucie los datos de los demás.
    for clave, ejemplo in (("radar", RADAR), ("registro", REGISTRO)):
        if clave not in ctx:
            ctx[clave] = copy.deepcopy(ejemplo)
    return ctx


def generar(modulo, ctx):
    """modulo.generar(ctx). El BOE trae su propia descarga: se sustituye."""
    if modulo.ID == "boe":
        with mock.patch.object(modulo, "descargar_json_boe", ctx["descargar_json"]):
            return modulo.generar(ctx)
    return modulo.generar(ctx)


ETIQUETAS = {"b", "i", "u", "s", "code", "pre", "a", "blockquote", "tg-spoiler"}


class _Validador(HTMLParser):
    """Comprueba el HTML con las reglas de Telegram y apunta los errores."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pila, self.errores = [], []

    def handle_starttag(self, tag, attrs):
        if tag not in ETIQUETAS:
            self.errores.append(f"etiqueta no admitida <{tag}>")
        if tag != "code" and any(t in ("code", "pre") for t in self.pila):
            self.errores.append(f"<{tag}> dentro de code/pre")
        if tag == "a":
            href = dict(attrs).get("href") or ""
            if [n for n, _ in attrs] != ["href"] or not re.match(r"https?://[^\s\"<>]+$", href):
                self.errores.append(f"enlace no válido {attrs}")
        elif attrs:
            self.errores.append(f"<{tag}> con atributos")
        self.pila.append(tag)

    def handle_endtag(self, tag):
        if not self.pila or self.pila.pop() != tag:
            self.errores.append(f"</{tag}> descolocada")


@functools.lru_cache(maxsize=None)
def errores_html(texto):
    validador = _Validador()
    validador.feed(texto)
    validador.close()
    errores = validador.errores + [f"<{t}> sin cerrar" for t in validador.pila]
    sueltos = re.sub(r"</?[a-z][a-z-]*(?: href=\"[^\"]*\")?>", "", texto)
    if "<" in sueltos:
        errores.append("'<' sin escapar")
    if re.search(r"&(?!(?:amp|lt|gt|quot|#\d+|#x[0-9a-fA-F]+);)", texto):
        errores.append("'&' sin escapar")
    return errores


def codigo_anidado(texto):
    """<code> o <pre> dentro de otra etiqueta. Telegram no lo admite.

    "bold, italic, underline, strikethrough, and spoiler entities can contain
    and can be part of any other entities, except pre and code."
    (https://core.telegram.org/bots/api#formatting-options)
    """
    fallos, pila = [], []
    for cierre, tag in re.findall(r"<(/?)([a-z-]+)[^>]*>", texto):
        if cierre:
            pila.pop()
        else:
            if tag in ("code", "pre") and pila:
                fallos.append(f"<{tag}> dentro de <{pila[-1]}>")
            pila.append(tag)
    return fallos


def errores_encuesta(encuesta):
    """Límites de sendPoll: pregunta 1-300, 2-12 opciones de 1-100, explicación 0-200."""
    if not isinstance(encuesta, dict):
        return ["la encuesta no es un diccionario"]
    errores = []
    largo = telegram_texto.unidades_utf16
    pregunta, opciones = encuesta.get("pregunta"), encuesta.get("opciones")
    if not isinstance(pregunta, str) or not 1 <= largo(pregunta) <= 300:
        errores.append("pregunta fuera de 1-300")
    if not isinstance(opciones, list) or not 2 <= len(opciones) <= 12:
        return errores + ["número de opciones"]
    if not all(isinstance(o, str) and 1 <= largo(o) <= 100 for o in opciones):
        errores.append("opción fuera de 1-100")
    if len({str(o).strip().lower() for o in opciones}) != len(opciones):
        errores.append(f"opciones que se ven iguales: {opciones}")
    correcta = encuesta.get("correcta")
    if isinstance(correcta, bool) or not isinstance(correcta, int) or not 0 <= correcta < len(opciones):
        errores.append("índice de la correcta")
    explicacion = encuesta.get("explicacion") or ""
    if largo(explicacion) > 200 or explicacion.count("\n") > 2:
        errores.append("explicación demasiado larga")
    return errores


def errores_contrato(resultado):
    """Lista de incumplimientos del contrato de secciones/__init__.py."""
    if resultado is None:
        return []
    if not isinstance(resultado, dict):
        return [f"devuelve {type(resultado).__name__}"]
    errores = []
    texto = resultado.get("texto")
    if texto is not None:
        if not isinstance(texto, str):
            return ["texto no es str"]
        errores += errores_html(texto)
    avisos = resultado.get("avisos", [])
    if not isinstance(avisos, list) or not all(isinstance(a, str) for a in avisos):
        errores.append("avisos no es una lista de textos")
    imagen = resultado.get("imagen")
    if imagen is not None and comun.url_segura(imagen) != imagen:
        errores.append(f"imagen no válida: {imagen!r}")
    if set(resultado) - {"texto", "avisos", "imagen", "encuestas"}:
        errores.append("claves desconocidas")
    for encuesta in resultado.get("encuestas") or []:
        errores += errores_encuesta(encuesta)
    return errores


def rutas(dato, base=()):
    """Todas las posiciones de una estructura JSON (la raíz es la ruta vacía)."""
    yield base
    if isinstance(dato, dict):
        for clave, valor in dato.items():
            yield from rutas(valor, base + (clave,))
    elif isinstance(dato, list):
        # Los dos primeros elementos bastan: el resto tiene la misma forma.
        for indice, valor in enumerate(dato[:2]):
            yield from rutas(valor, base + (indice,))


BORRAR = object()


def cambiado(dato, ruta, valor):
    """Copia de `dato` con lo que hay en `ruta` cambiado (o borrado)."""
    if not ruta:
        return None if valor is BORRAR else copy.deepcopy(valor)
    copia = copy.deepcopy(dato)
    destino = copia
    for paso in ruta[:-1]:
        destino = destino[paso]
    if valor is BORRAR:
        del destino[ruta[-1]]
    else:
        destino[ruta[-1]] = copy.deepcopy(valor)
    return copia


# -------------------------------------------------------- contrato común ---

class TestContrato(unittest.TestCase):
    def test_todas_se_descubren_sin_problemas(self):
        self.assertEqual(PROBLEMAS, [])
        self.assertGreaterEqual(len(SECCIONES), 45)

    def test_metadatos(self):
        for id_, modulo in SECCIONES.items():
            with self.subTest(id_):
                self.assertRegex(id_, r"^[a-z][a-z0-9_]*$")
                for campo in (modulo.TITULO, modulo.DESCRIPCION):
                    self.assertIsInstance(campo, str)
                    self.assertTrue(campo.strip())
                    self.assertNotIn("\n", campo)
                self.assertIsInstance(modulo.MOMENTOS, tuple)
                self.assertTrue(modulo.MOMENTOS)
                self.assertLessEqual(set(modulo.MOMENTOS), set(motor_secciones.MOMENTOS))
                self.assertEqual(len(set(modulo.MOMENTOS)), len(modulo.MOMENTOS))
                self.assertIs(type(modulo.ORDEN), int)
                dias = getattr(modulo, "DIAS_SEMANA", None)
                if dias is not None:
                    self.assertTrue(dias)
                    self.assertLessEqual(set(dias), set(range(7)))
                    self.assertEqual(len(set(dias)), len(dias))
                self.assertTrue(callable(modulo.generar))

    def test_titulos_unicos(self):
        repetidos = [t for t, n in Counter(m.TITULO for m in SECCIONES.values()).items() if n > 1]
        self.assertEqual(repetidos, [])

    def test_caso_normal_de_todas(self):
        """Con datos correctos cada sección saca texto válido y sin avisos."""
        for id_, modulo in SECCIONES.items():
            with self.subTest(id_):
                resultado = generar(modulo, contexto(id_))
                self.assertIsNotNone(resultado)
                self.assertTrue(resultado["texto"])
                self.assertEqual(resultado["avisos"], [])
                self.assertEqual(errores_contrato(resultado), [])
                # Si se pasa, el motor lo deja en texto plano y pierde enlaces y spoilers.
                bloque = f"<b>{modulo.TITULO}</b>\n{resultado['texto']}"
                self.assertLessEqual(telegram_texto.longitud_visible_html(bloque),
                                     motor_secciones.LIMITE_SECCION)

    def test_es_estable_si_se_repite(self):
        """El workflow puede repetirse: mismo ctx, mismo resultado."""
        for id_, modulo in SECCIONES.items():
            with self.subTest(id_):
                self.assertEqual(generar(modulo, contexto(id_)), generar(modulo, contexto(id_)))

    def test_no_modifica_sus_datos(self):
        """El radar se usa después para enviar las noticias: no se toca."""
        antes = copy.deepcopy((RESPUESTAS, OPCIONES))
        for id_, modulo in SECCIONES.items():
            with self.subTest(id_):
                ctx = contexto(id_)
                generar(modulo, ctx)
                self.assertEqual(ctx["radar"], RADAR)
                self.assertEqual(ctx["registro"], REGISTRO)
        self.assertEqual((RESPUESTAS, OPCIONES), antes)

    def test_descarga_caida(self):
        """Sin red no hay texto inventado y se avisa del motivo."""
        caida = lambda url: (None, "Timeout de 15 segundos.")
        for id_ in sorted(set(RESPUESTAS) | set(TEXTOS)):
            with self.subTest(id_):
                resultado = generar(SECCIONES[id_], contexto(id_, descargar_json=caida, descargar_texto=caida))
                self.assertIsNone(resultado["texto"])
                self.assertIn("Timeout", " ".join(resultado["avisos"]))

    def test_excepciones_reales_de_red(self):
        """urllib lanza de todo: ni comun ni las secciones lo dejan escapar."""
        errores = (TimeoutError("lento"), urllib.error.URLError("dns"), ConnectionResetError("corte"),
                   http.client.RemoteDisconnected("adiós"), http.client.IncompleteRead(b"x"),
                   urllib.error.HTTPError("https://x", 429, "Too Many", {}, None))
        for error in errores:
            with mock.patch("urllib.request.urlopen", side_effect=error), \
                    mock.patch("urllib.request.OpenerDirector.open", side_effect=error):
                for id_ in sorted(set(RESPUESTAS) | set(TEXTOS)):
                    with self.subTest(id_, error=type(error).__name__):
                        ctx = contexto(id_, descargar_json=comun.descargar_json,
                                       descargar_texto=comun.descargar_texto)
                        resultado = SECCIONES[id_].generar(ctx)
                        self.assertEqual(errores_contrato(resultado), [])
                        self.assertIsNone((resultado or {}).get("texto"))

    def test_sin_radar_ni_historial(self):
        """--solo-secciones: radar y registro son None."""
        for id_, modulo in SECCIONES.items():
            for radar, registro in ((None, None), ({"categorias": []}, {"noticias": []}), ({}, {})):
                with self.subTest(id_, radar=radar):
                    resultado = generar(modulo, contexto(id_, radar=radar, registro=registro))
                    self.assertEqual(errores_contrato(resultado), [])

    def test_fechas_limite_en_los_tres_momentos(self):
        """Fin de año, semana 53, 29 de febrero y cambios de hora."""
        fechas = (date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 3), date(2028, 2, 28),
                  date(2028, 2, 29), date(2028, 3, 1), date(2027, 3, 28), date(2027, 10, 31))
        for id_, modulo in SECCIONES.items():
            for dia in fechas:
                for momento, hora in (("manana", 7), ("tarde", 15), ("noche", 23)):
                    with self.subTest(id_, dia=dia, momento=momento):
                        ctx = contexto(id_, momento=momento, hoy=dia,
                                       ahora=datetime(dia.year, dia.month, dia.day, hora, 17))
                        self.assertEqual(errores_contrato(generar(modulo, ctx)), [])

    def test_codigo_nunca_dentro_de_otra_etiqueta(self):
        """En reto_python el spoiler se perdería y la solución quedaría a la vista."""
        for id_, modulo in SECCIONES.items():
            with self.subTest(id_):
                self.assertEqual(codigo_anidado(generar(modulo, contexto(id_))["texto"]), [])


class TestDatosRaros(unittest.TestCase):
    """Se cambia un solo dato cada vez: nunca lanza y el resultado es válido."""

    maxDiff = None

    def revisar(self, id_, casos):
        """`casos` son pares (descripción, ctx). Un fallo por excepción distinta."""
        fallos = {}
        for descripcion, ctx in casos:
            try:
                errores = errores_contrato(generar(SECCIONES[id_], ctx))
            except Exception as error:
                errores = [f"lanza {type(error).__name__}: {error}"]
            for error in errores:
                fallos.setdefault(error, descripcion)
        self.assertEqual([f"{donde} → {error}" for error, donde in fallos.items()], [])

    def test_json_de_las_apis(self):
        for id_, tabla in RESPUESTAS.items():
            def casos():
                for i, (trozo, datos) in enumerate(tabla):
                    for ruta in rutas(datos):
                        for raro in RAROS + (BORRAR,):
                            nueva = list(tabla)
                            nueva[i] = (trozo, cambiado(datos, ruta, raro))
                            nombre = "(borrado)" if raro is BORRAR else repr(raro)
                            yield f"{trozo}{list(ruta)} = {nombre}", contexto(id_, jsons=nueva, radar=None, registro=None)
            with self.subTest(id_):
                self.revisar(id_, casos())

    def test_textos_de_los_feeds(self):
        raros = (None, "", " ", "<", "no es xml", "<rss/>", "<feed/>", "\x00", "https://ejemplo.com",
                 "<html><body>Error 503 & más</body></html>", "ñ" * 1000)
        for id_, tabla in TEXTOS.items():
            def casos():
                for i, (trozo, texto) in enumerate(tabla):
                    variantes = raros + (texto[:len(texto) // 2], texto.replace("https://", "javascript:"),
                                         texto.replace("https://", "https://["))
                    for variante in variantes:
                        nueva = list(tabla)
                        nueva[i] = (trozo, variante)
                        yield f"{trozo}: {str(variante)[:40]!r}", contexto(id_, textos=nueva, radar=None, registro=None)
            with self.subTest(id_):
                self.revisar(id_, casos())

    def test_opciones_mal_escritas_en_config(self):
        """config.json se edita a mano: cualquier opción puede venir mal."""
        for id_, opciones in OPCIONES.items():
            def casos():
                for ruta in rutas(opciones):
                    if not ruta:
                        continue  # que no sea un diccionario ya lo filtra el motor
                    for raro in RAROS + (BORRAR,):
                        nombre = "(borrado)" if raro is BORRAR else repr(raro)
                        yield (f"opciones{list(ruta)} = {nombre}",
                               contexto(id_, opciones=cambiado(opciones, ruta, raro), radar=None, registro=None))
            with self.subTest(id_):
                self.revisar(id_, casos())

    def test_noticias_del_radar_incompletas(self):
        """Los feeds traen noticias sin fecha, sin enlace o con HTML."""
        campos = {"titulo": (None, "", MALICIOSO), "fuente": (None, "", MALICIOSO), "fecha": (None, 0),
                  "enlace": (None, "", "javascript:alert(1)", "https://[roto"),
                  "descripcion": (None, "", MALICIOSO, "x" * 5000)}
        for id_ in ("lectura", "claves_del_dia", "clickbait", "palabras_del_dia", "quiz_titulares",
                    "salud_fuentes", "repaso", "hace_una_semana", "semana"):
            def casos():
                for campo, raros in campos.items():
                    for raro in raros + (BORRAR,):
                        radar = copy.deepcopy(RADAR)
                        for categoria in radar["categorias"]:
                            for noticia in categoria["noticias"]:
                                noticia[campo] = raro
                                if raro is BORRAR:
                                    del noticia[campo]
                        yield f"{campo} = {raro!r:.40}", contexto(id_, radar=radar)
            with self.subTest(id_):
                self.revisar(id_, casos())

    def test_historial_danado(self):
        for id_ in ("palabras_del_dia", "salud_fuentes", "repaso", "hace_una_semana", "semana"):
            def casos():
                for ruta in rutas(REGISTRO):
                    for raro in RAROS + (BORRAR, "0001-01-01T00:00:00+00:00", "9999-12-31T23:59:59-10:00"):
                        nombre = "(borrado)" if raro is BORRAR else repr(raro)
                        yield f"registro{list(ruta)} = {nombre}", contexto(id_, registro=cambiado(REGISTRO, ruta, raro))
            with self.subTest(id_):
                self.revisar(id_, casos())


# ------------------------------------------------ casos límite concretos ---

class TestFechasLimite(unittest.TestCase):
    def test_buenos_dias_semana_53_y_fin_de_anio(self):
        def texto(dia):
            return buenos_dias.generar({"hoy": dia})["texto"]
        self.assertIn("día 365 del año, último día del año", texto(date(2026, 12, 31)))
        self.assertIn("100 % del año · semana 53", texto(date(2026, 12, 31)))
        self.assertIn("día 1 del año, quedan 364", texto(date(2027, 1, 1)))
        self.assertIn("semana 53", texto(date(2027, 1, 3)))
        self.assertIn("semana 1", texto(date(2027, 1, 4)))
        self.assertIn("día 60 del año, quedan 306", texto(date(2028, 2, 29)))
        self.assertIn("día 366 del año", texto(date(2028, 12, 31)))

    def test_pascua_conocida(self):
        for esperado in (date(2024, 3, 31), date(2025, 4, 20), date(2026, 4, 5), date(2027, 3, 28), date(2038, 4, 25)):
            self.assertEqual(buenos_dias.domingo_de_pascua(esperado.year), esperado)

    def test_reto_y_libro_en_la_semana_53(self):
        self.assertIn("Semana 53", reto_python.generar({"hoy": date(2026, 12, 28)})["texto"])
        self.assertIn("Semana 1<", reto_python.generar({"hoy": date(2027, 1, 4)})["texto"])
        libros = {"results": [{"id": i, "title": f"Libro {i}"} for i in range(1, 33)]}
        for dia in (date(2026, 12, 26), date(2027, 1, 2), date(2027, 1, 9)):
            resultado = libro_semanal.generar({"hoy": dia, "descargar_json": lambda url: (libros, None)})
            self.assertIn("Libro ", resultado["texto"])

    def test_cumpleanos_del_29_de_febrero(self):
        self.assertEqual(cumpleanos.proxima_vez(2, 29, date(2027, 2, 28)), date(2027, 2, 28))
        self.assertEqual(cumpleanos.proxima_vez(2, 29, date(2027, 3, 1)), date(2028, 2, 29))
        self.assertEqual(cumpleanos.proxima_vez(2, 29, date(2028, 2, 28)), date(2028, 2, 29))

    def test_recordatorio_del_31_no_se_pierde_ni_se_repite(self):
        for anio in (2027, 2028):
            dias = [date(anio, 1, 1) + timedelta(days=n) for n in range(365 + (anio == 2028))]
            salen = [d for d in dias if recordatorios.mensuales_de_hoy([{"dia": 31, "texto": "x"}], d, [])]
            self.assertEqual(Counter(d.month for d in salen), Counter(range(1, 13)))
            self.assertTrue(all((d + timedelta(days=1)).day == 1 for d in salen))

    def test_festivos_de_enero_vistos_en_diciembre(self):
        pedidos = []

        def descargar(url):
            pedidos.append(url)
            datos = [{"date": "2027-01-06", "localName": "Reyes", "global": True}] if "/2027/" in url else []
            return datos, None
        texto = festivos.generar({"hoy": date(2026, 12, 31), "descargar_json": descargar, "opciones": {}})["texto"]
        self.assertEqual(len(pedidos), 2)
        self.assertIn("Miércoles 6 de enero</b> (en 6 días): Reyes", texto)

    def test_festivo_en_el_limite_de_21_dias(self):
        datos = [{"date": "2027-04-22", "localName": "Dentro", "global": True},
                 {"date": "2027-04-23", "localName": "Fuera", "global": True}]
        texto = festivos.generar({"hoy": date(2027, 4, 1), "descargar_json": lambda url: (datos, None)})["texto"]
        self.assertIn("Dentro", texto)
        self.assertNotIn("Fuera", texto)

    def test_luz_con_dias_de_23_y_25_horas(self):
        for dia, horas in ((date(2027, 3, 28), [h for h in range(24) if h != 2]),
                           (date(2027, 10, 31), [0, 1, 2, 2] + list(range(3, 24)))):
            valores = [{"value": 100, "datetime": f"{dia}T{h:02d}:00:00.000+01:00"} for h in horas]
            datos = {"included": [{"type": "PVPC", "attributes": {"values": valores}}]}
            resultado = luz.generar({"hoy": dia, "momento": "manana", "descargar_json": lambda url: (datos, None)})
            self.assertIn("Media del día: <b>0,100 €/kWh</b>", resultado["texto"])

    def test_cielo_cambio_de_hora(self):
        """31-10-2027 a la 01:00 UTC se pasa de UTC+2 a UTC+1; 28-3-2027, al revés."""
        utc = timezone.utc
        self.assertEqual(cielo.a_madrid(datetime(2027, 10, 31, 0, 59, tzinfo=utc)), datetime(2027, 10, 31, 2, 59))
        self.assertEqual(cielo.a_madrid(datetime(2027, 10, 31, 1, 0, tzinfo=utc)), datetime(2027, 10, 31, 2, 0))
        self.assertEqual(cielo.a_madrid(datetime(2027, 3, 28, 0, 59, tzinfo=utc)), datetime(2027, 3, 28, 1, 59))
        self.assertEqual(cielo.a_madrid(datetime(2027, 3, 28, 1, 0, tzinfo=utc)), datetime(2027, 3, 28, 3, 0))

    def test_cielo_fases_conocidas(self):
        """Luna nueva del 18-1-2026 (19:52 UTC) y llena del 3-1-2026 (10:03 UTC)."""
        for momento, posicion in ((datetime(2026, 1, 15, tzinfo=timezone.utc), 1),
                                  (datetime(2026, 1, 1, tzinfo=timezone.utc), 0)):
            calculada = cielo.proximas_fases(momento)[posicion]
            real = (datetime(2026, 1, 18, 19, 52, tzinfo=timezone.utc) if posicion
                    else datetime(2026, 1, 3, 10, 3, tzinfo=timezone.utc))
            self.assertLess(abs(calculada - real), timedelta(hours=1))


class TestPlurales(unittest.TestCase):
    def test_cumpleanos_de_un_anio(self):
        """El primer cumpleaños es '1 año', también en aniversarios y otras fechas."""
        for tipo in ("cumpleaños", "aniversario", "otro"):
            for fecha in ("12-21", "12-25"):
                with self.subTest(tipo, fecha=fecha):
                    opciones = {"fechas": [{"nombre": "Leo", "fecha": fecha, "anio": 2025, "tipo": tipo}]}
                    texto = cumpleanos.generar({"hoy": HOY, "opciones": opciones})["texto"]
                    self.assertRegex(texto, r"\b1 año\b")

    def test_una_fecha_mas(self):
        fechas = [{"nombre": f"P{i}", "fecha": "12-24"} for i in range(cumpleanos.MAXIMO_LINEAS + 1)]
        texto = cumpleanos.generar({"hoy": HOY, "opciones": {"fechas": fechas}})["texto"]
        self.assertIn("1 fecha más", texto)

    def test_un_aviso_meteo_mas(self):
        entradas = [_entrada_aviso(zona=f"Madrid {i}") for i in range(avisos_meteo.MAXIMO_AVISOS + 1)]
        texto = avisos_meteo.generar(contexto("avisos_meteo", textos=[("", feed_avisos(entradas))]))["texto"]
        self.assertIn("1 aviso más", texto)

    def test_una_sola_gasolinera(self):
        """Con "municipio" de un pueblo pequeño solo hay una."""
        texto = carburantes.generar(contexto("carburantes"))["texto"]
        self.assertIn("(1 gasolinera)", texto)

    def test_ultimo_dia_en_repos(self):
        texto = github_trending.generar(contexto("github_trending", opciones={"dias": 1}))["texto"]
        self.assertNotIn("últimos 1 días", texto)

    def test_plurales_correctos(self):
        self.assertIn("1 comentario<", hacker_news.linea_noticia({"id": 1, "title": "t", "descendants": 1}))
        self.assertIn("0 comentarios<", hacker_news.linea_noticia({"id": 1, "title": "t"}))


class TestQuizzes(unittest.TestCase):
    def test_anios_del_quiz_para_cualquier_anio(self):
        """Cuatro años distintos, ordenados, entre 1 y el actual, con la correcta en su sitio."""
        for anio in list(range(1, 60)) + list(range(1900, 2026)):
            for dia in (HOY, HOY + timedelta(days=1), HOY + timedelta(days=2)):
                anios, correcta = quiz_historia.opciones_de_anios(anio, 2026, comun.aleatorio_del_dia(dia, str(anio)))
                self.assertEqual(anios[correcta], anio)
                self.assertEqual(anios, sorted(set(anios)))
                self.assertEqual(len(anios), 4)
                self.assertTrue(1 <= anios[0] and anios[-1] <= 2026, anios)

    def test_pregunta_con_emojis_en_el_limite(self):
        datos = {"events": [{"year": 1968, "text": "🎉" * 400}]}
        encuesta = quiz_historia.generar(contexto(jsons=[("", datos)]))["encuestas"][0]
        self.assertEqual(errores_encuesta(encuesta), [])

    def test_titulares_y_medios_larguisimos(self):
        radar = copy.deepcopy(RADAR)
        for i, categoria in enumerate(radar["categorias"]):
            for j, noticia in enumerate(categoria["noticias"]):
                noticia["titulo"] = "palabra 🎉 " * 80
                noticia["fuente"] = f"{i}{j} " + "medio 🎉 " * 40
        encuesta = quiz_titulares.generar(contexto(radar=radar))["encuestas"][0]
        self.assertEqual(errores_encuesta(encuesta), [])

    def test_repaso_no_ofrece_el_mismo_medio_dos_veces(self):
        """quiz_titulares ya lo dice: "Marca" y "MARCA" cuentan como el mismo medio."""
        noticias = [_visto(3, "Un titular", "Marca", ""), _visto(5, "Otro titular", "MARCA", ""),
                    _visto(5, "Tercero", "Xataka", ""), _visto(5, "Cuarto", "Genbeta", "")]
        resultado = repaso.generar(contexto(registro={"noticias": noticias}))
        for encuesta in (resultado or {}).get("encuestas", []):
            self.assertEqual(errores_encuesta(encuesta), [])


class TestSeccionesConcretas(unittest.TestCase):
    def test_partido_de_tenis_cancelado_no_se_anuncia(self):
        """ESPN: suspendido o cancelado = "post" con completed=False (ver resultados.py)."""
        datos = copy.deepcopy(RESPUESTAS["tenis_motor"][0][1])
        partidos = datos["events"][0]["groupings"][0]["competitions"]
        partidos[1]["status"]["type"] = {"name": "STATUS_CANCELED", "state": "post", "completed": False}
        texto = tenis_motor.generar(contexto(jsons=[("", datos)]))["texto"]
        self.assertIn("<b>Ayer</b>", texto)
        self.assertNotIn("<b>Hoy</b>", texto)

    def test_series_estreno_con_la_temporada_correcta(self):
        """Hoy salen el final de la T2 y el estreno de la T3: el estreno es de la 3."""
        emisiones = [_emision("Serie", 2, 10), _emision("Serie", 3, 1)]
        texto = series_hoy.generar(contexto(jsons=[("schedule/web", emisiones), ("country", [])]))["texto"]
        self.assertIn("estreno de la temporada 3", texto)
        self.assertNotIn("estreno de la temporada 2", texto)

    def test_una_serie_con_muchas_temporadas_no_ocupa_todos_los_huecos(self):
        emisiones = [_emision("Serie", temporada, 1) for temporada in range(1, 7)]
        emisiones += [_emision(nombre, 2, 4) for nombre in ("Alfa", "Beta", "Gamma", "Delta")]
        texto = series_hoy.generar(contexto(jsons=[("schedule/web", emisiones), ("country", [])]))["texto"]
        self.assertEqual(texto.count(">Serie<"), 1)
        self.assertIn("Delta", texto)

    def test_series_empate_por_orden_alfabetico(self):
        emisiones = [_emision("Zeta", 2, 4), _emision("Alfa", 2, 4)]
        texto = series_hoy.generar(contexto(jsons=[("schedule/web", emisiones), ("country", [])]))["texto"]
        self.assertLess(texto.index("Alfa"), texto.index("Zeta"))

    def test_divisas_sin_cambios_y_sin_dia_anterior(self):
        dos = {"rates": {"2026-12-17": {"USD": 1.07}, "2026-12-18": {"USD": 1.07}}}
        self.assertIn("= 0,00 %", divisas.generar(contexto(jsons=[("", dos)], opciones={"monedas": "usd"}))["texto"])
        uno = {"rates": {"2026-12-18": {"USD": 1.07}}}
        texto = divisas.generar(contexto(jsons=[("", uno)], opciones={"monedas": ["USD"]}))["texto"]
        self.assertNotIn("%", texto)

    def test_arxiv_empate_gana_el_mas_reciente(self):
        articulos = [{"titulo": t} for t in ("Nada", "Agent A", "Agent B", "LLM agent")]
        elegidos = [a["titulo"] for a, _ in arxiv.elegir(articulos, ["agent", "llm"], 3)]
        self.assertEqual(elegidos, ["LLM agent", "Agent A", "Agent B"])


# ------------------------------------------------------- datos estáticos ---

def estatico(nombre):
    datos, motivo = comun.cargar_estatico(nombre)
    if motivo:
        raise AssertionError(motivo)
    return datos


class TestDatosEstaticos(unittest.TestCase):
    LISTAS = {  # archivo → (clave de la lista, campo que no se repite, campos obligatorios)
        "cita_del_dia.json": ("citas", "texto", ("texto", "autor")),
        "palabra_del_dia.json": ("palabras", "palabra", ("palabra", "categoria", "definicion", "ejemplo")),
        "refran_del_dia.json": ("refranes", "refran", ("refran", "significado")),
        "reto_python.json": (None, "titulo", ("titulo", "enunciado", "pista", "solucion")),
        "proyecto_del_dia.json": (None, "url", ("nombre", "url", "explicacion", "categoria", "dificultad")),
    }

    def lista(self, archivo):
        datos, clave = estatico(archivo), self.LISTAS[archivo][0]
        return datos[clave] if clave else datos

    def test_campos_rellenos_y_sin_espacios_sobrantes(self):
        for archivo, (_clave, _unico, campos) in self.LISTAS.items():
            for i, entrada in enumerate(self.lista(archivo)):
                for campo in campos:
                    valor = entrada.get(campo)
                    if isinstance(valor, list):
                        valor = "\n".join(valor)
                    with self.subTest(archivo, i=i, campo=campo):
                        self.assertIsInstance(valor, str)
                        self.assertTrue(valor.strip())
                        self.assertEqual(valor, valor.strip())
                        self.assertNotRegex(valor, r"\ufffd|Ã.|&(amp|lt|gt|quot|#\d+);")

    def test_sin_duplicados(self):
        for archivo, (_clave, unico, _campos) in self.LISTAS.items():
            valores = Counter(re.sub(r"\W+", " ", e[unico].lower()).strip() for e in self.lista(archivo))
            with self.subTest(archivo):
                self.assertEqual([v for v, n in valores.items() if n > 1], [])

    def test_nada_se_recorta(self):
        """Lo escrito a mano tiene que salir entero en el mensaje."""
        for archivo in ("cita_del_dia.json", "palabra_del_dia.json", "refran_del_dia.json"):
            modulo, campos = SECCIONES[archivo[:-5]], self.LISTAS[archivo][2]
            for entrada in self.lista(archivo):
                texto = modulo.generar({"hoy": HOY}, cargar=lambda _nombre: ([entrada], None))["texto"]
                for campo in campos:
                    self.assertIn(comun.escapar(entrada[campo]), texto)

    def test_reto_python_uno_por_semana_y_codigo_valido(self):
        retos = self.lista("reto_python.json")
        self.assertEqual(len(retos), 52)
        for reto in retos:
            with self.subTest(reto["titulo"]):
                ast.parse("\n".join(reto["solucion"]))

    def test_proyectos_con_enlace_de_github_y_dificultad_conocida(self):
        for proyecto in self.lista("proyecto_del_dia.json"):
            with self.subTest(proyecto["nombre"]):
                self.assertRegex(proyecto["url"], r"^https://github\.com/[\w.-]+/[\w.-]+/?$")
                self.assertEqual(comun.url_segura(proyecto["url"]), proyecto["url"])
                self.assertIn(proyecto["dificultad"].lower(), ("baja", "media", "alta", "variable"))

    def test_dias_mundiales(self):
        datos = estatico("dia_mundial.json")
        for clave, nombres in datos["fijos"].items():
            with self.subTest(clave):
                self.assertRegex(clave, r"^\d\d-\d\d$")
                date(2028, *map(int, clave.split("-")))  # 2028 es bisiesto; falla si no existe
                self.assertTrue(nombres)
                self.assertTrue(all(isinstance(n, str) and n.strip() for n in nombres))
                self.assertEqual(len(set(nombres)), len(nombres))
        for regla in datos["moviles"]:
            with self.subTest(regla.get("nombre")):
                self.assertIsNotNone(dia_mundial.regla_valida(regla))

    def test_dias_mundiales_no_se_quedan_fuera(self):
        """Ningún día supera el máximo que se muestra (también con los móviles)."""
        datos = estatico("dia_mundial.json")
        for n in range(365 * 4):
            dia = date(2026, 1, 1) + timedelta(days=n)
            nombres, rotas = dia_mundial.dias_de_hoy(datos, dia)
            self.assertEqual(rotas, 0)
            self.assertLessEqual(len(nombres), dia_mundial.MAXIMO_DIAS, dia)

    def test_moviles_conocidos(self):
        datos = estatico("dia_mundial.json")
        self.assertIn("Día de la Madre en España", dia_mundial.dias_de_hoy(datos, date(2027, 5, 2))[0])
        self.assertIn("Día de Acción de Gracias en Estados Unidos",
                      dia_mundial.dias_de_hoy(datos, date(2026, 11, 26))[0])

    def test_json_sin_claves_repetidas(self):
        """json.load se queda con la última: una fecha repetida perdería días."""
        def sin_repetir(pares):
            claves = [c for c, _ in pares]
            self.assertEqual(len(set(claves)), len(claves), [c for c, n in Counter(claves).items() if n > 1])
            return dict(pares)
        for archivo in ("dia_mundial.json", *self.LISTAS):
            with self.subTest(archivo), open(f"{comun.CARPETA_ESTATICOS}/{archivo}", encoding="utf-8") as f:
                json.load(f, object_pairs_hook=sin_repetir)


if __name__ == "__main__":
    unittest.main()
