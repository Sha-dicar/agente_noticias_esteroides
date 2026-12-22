"""Tests de la sección agenda_hoy (sin red: ctx falso con datos de ejemplo)."""

import datetime
import unittest

from secciones import agenda_hoy


HOY = datetime.date(2027, 1, 3)
# Hora de Madrid en invierno (+01:00) fija para que los tests no dependan
# de la zona horaria del ordenador que los ejecuta. En producción ZONA es None
# y se usa la hora del sistema, que ya sabe cuándo hay horario de verano.
ZONA_MADRID = datetime.timezone(datetime.timedelta(hours=1))
ZONA_MADRID_VERANO = datetime.timezone(datetime.timedelta(hours=2))


def evento(fecha, local, visitante, estado="pre", canales=None, lideres=None):
    """Evento con la forma mínima del marcador de ESPN."""
    competidores = [
        {"homeAway": "home", "team": {"displayName": local}},
        {"homeAway": "away", "team": {"displayName": visitante}},
    ]
    if lideres:
        competidores[0]["leaders"] = [
            {"name": "pointsPerGame",
             "leaders": [{"athlete": {"displayName": n}} for n in lideres]}
        ]
    return {
        "id": "1",
        "date": fecha,
        "status": {"type": {"state": estado, "completed": estado == "post"}},
        "competitions": [{
            "competitors": competidores,
            "broadcasts": [{"names": canales}] if canales else [],
        }],
    }


LALIGA = {"events": [
    evento("2027-01-03T15:15Z", "Real Madrid", "Getafe", canales=["ESPN+"]),
    evento("2027-01-03T13:00Z", "Villarreal", "Sevilla FC"),
    # Este ya terminó: no debe salir.
    evento("2027-01-03T11:00Z", "Elche", "Málaga", estado="post"),
    # Es de mañana en hora de Madrid: no debe salir.
    evento("2027-01-04T20:00Z", "Celta", "Osasuna"),
]}

NBA = {"events": [
    evento("2027-01-04T00:00Z", "Orlando Magic", "Memphis Grizzlies"),
    evento("2027-01-03T22:00Z", "Denver Nuggets", "Detroit Pistons"),
    evento("2027-01-04T01:00Z", "Toronto Raptors", "Los Angeles Lakers",
           lideres=["Luka Dončić"]),
    evento("2027-01-04T03:30Z", "Golden State Warriors", "Utah Jazz"),
    evento("2027-01-04T02:00Z", "Miami Heat", "Boston Celtics"),
    evento("2027-01-04T02:30Z", "Chicago Bulls", "Atlanta Hawks"),
]}

SEGUIDOS = [
    {"nombre": "Luka Dončić", "tipo": "jugador", "claves": ["luka doncic", "doncic"]},
    {"nombre": "Golden State Warriors", "tipo": "equipo", "claves": ["warriors"]},
]


def ctx_falso(respuestas, seguidos=None, opciones=None, hoy=HOY):
    """ctx cuyo descargar_json responde según un trozo de la URL."""
    def descargar_json(url):
        for trozo, respuesta in respuestas.items():
            if trozo in url:
                return respuesta
        return {"events": []}, None

    return {
        "hoy": hoy,
        "ahora": datetime.datetime.combine(hoy, datetime.time(7, 17)),
        "momento": "manana",
        "descargar_json": descargar_json,
        "descargar_texto": lambda url: (None, "no se usa"),
        "opciones": opciones or {},
        "seguidos": seguidos or [],
    }


class AgendaHoyTest(unittest.TestCase):
    def setUp(self):
        self.zona_original = agenda_hoy.ZONA
        agenda_hoy.ZONA = ZONA_MADRID

    def tearDown(self):
        agenda_hoy.ZONA = self.zona_original

    def test_caso_normal(self):
        ctx = ctx_falso({"esp.1": (LALIGA, None), "nba": (NBA, None)}, SEGUIDOS)
        resultado = agenda_hoy.generar(ctx)
        texto = resultado["texto"]
        self.assertIn("<b>LaLiga</b>", texto)
        self.assertIn("⭐ 16:15 · Real Madrid – Getafe · 📺 ESPN+", texto)
        self.assertIn("14:00 · Villarreal – Sevilla FC", texto)
        # Ordenados por hora: Villarreal (14:00) antes que el Madrid (16:15).
        self.assertLess(texto.index("Villarreal"), texto.index("Real Madrid"))
        self.assertNotIn("Elche", texto)
        self.assertNotIn("Celta", texto)
        self.assertIn("Domingo 3 de enero", texto)
        self.assertEqual(resultado["avisos"], [])

    def test_nba_destacados_primero_y_limite(self):
        ctx = ctx_falso({"nba": (NBA, None)}, SEGUIDOS)
        texto = agenda_hoy.generar(ctx)["texto"]
        self.assertIn("⭐ 02:00 · Toronto Raptors – Los Angeles Lakers", texto)
        self.assertIn("⭐ 04:30 · Golden State Warriors – Utah Jazz", texto)
        # 6 partidos y máximo 4: los dos destacados entran seguro.
        self.assertIn("y 2 partidos más", texto)
        self.assertEqual(texto.count("\n⭐"), 2)
        # Sin canales de EE. UU. en la NBA.
        self.assertNotIn("📺", texto)

    def test_sin_partidos_devuelve_none(self):
        self.assertIsNone(agenda_hoy.generar(ctx_falso({})))

    def test_red_caida(self):
        ctx = ctx_falso({"": (None, "HTTP 503")})
        resultado = agenda_hoy.generar(ctx)
        self.assertIsNone(resultado["texto"])
        self.assertEqual(len(resultado["avisos"]), len(agenda_hoy.COMPETICIONES))
        self.assertIn("HTTP 503", resultado["avisos"][0])

    def test_datos_mal_formados(self):
        raros = {"events": [None, {"id": 1}, {"competitions": []},
                            {"date": "mal", "competitions": [{"competitors": []}]}]}
        ctx = ctx_falso({"esp.1": (raros, None), "eng.1": ([1, 2], None),
                         "nba": ("texto", None)})
        self.assertIsNone(agenda_hoy.generar(ctx))

    def test_escapa_html(self):
        datos = {"events": [evento("2027-01-03T20:00Z", "<b>Malo</b>", "A & B",
                                   canales=["<TV>"])]}
        texto = agenda_hoy.generar(ctx_falso({"esp.1": (datos, None)}))["texto"]
        self.assertIn("&lt;b&gt;Malo&lt;/b&gt; – A &amp; B", texto)
        self.assertIn("&lt;TV&gt;", texto)
        self.assertNotIn("<b>Malo", texto)

    def test_opcion_sin_tv(self):
        ctx = ctx_falso({"esp.1": (LALIGA, None)}, opciones={"tv": False})
        self.assertNotIn("📺", agenda_hoy.generar(ctx)["texto"])

    def test_horario_de_verano(self):
        # En verano Madrid va a UTC+2: 19:00 UTC son las 21:00, y un partido a
        # las 22:30 UTC ya es "mañana" en España (00:30).
        agenda_hoy.ZONA = ZONA_MADRID_VERANO
        hoy = datetime.date(2027, 8, 22)
        datos = {"events": [evento("2027-08-22T19:00Z", "Real Madrid", "Osasuna"),
                            evento("2027-08-22T22:30Z", "Tarde", "Noche")]}
        texto = agenda_hoy.generar(ctx_falso({"esp.1": (datos, None)}, hoy=hoy))["texto"]
        self.assertIn("⭐ 21:00 · Real Madrid – Osasuna", texto)
        self.assertNotIn("Tarde", texto)

    def test_por_defecto_usa_la_hora_del_sistema(self):
        # ZONA = None → astimezone() con la zona del sistema (TZ=Europe/Madrid
        # en GitHub), válida en verano e invierno sin instalar tzdata.
        self.assertIsNone(self.zona_original)
        agenda_hoy.ZONA = None
        for fecha in ("2027-01-03T20:00Z", "2027-07-03T19:00Z"):
            partido = agenda_hoy.extraer_partidos({"events": [evento(fecha, "A", "B")]})[0]
            esperada = partido["fecha"].astimezone().strftime("%H:%M")
            self.assertTrue(agenda_hoy.linea_partido(partido, False).startswith(esperada))

    def test_tipos_inesperados_no_rompen(self):
        raro = evento("2027-01-03T20:00Z", "A", "B")
        raro["competitions"][0]["broadcasts"] = 5
        raro["competitions"][0]["competitors"][0]["team"] = "texto"
        raro["competitions"][0]["competitors"][1]["leaders"] = [True, {"leaders": 3}]
        seguidos = [None, {"nombre": "X", "claves": 5}, {"tipo": "jugador", "buscar": 7}]
        resultado = agenda_hoy.generar(ctx_falso({"esp.1": ({"events": [raro]}, None)},
                                                 seguidos=seguidos, opciones=None))
        self.assertIn("? – B", resultado["texto"])

    def test_seguidos_con_buscar_sin_claves(self):
        equipos, jugadores = agenda_hoy.preparar_seguidos(
            [{"nombre": "Stephen Curry", "tipo": "jugador", "buscar": ["Curry"]}]
        )
        self.assertIn("real madrid", equipos)
        self.assertIn("curry", jugadores)


if __name__ == "__main__":
    unittest.main()
