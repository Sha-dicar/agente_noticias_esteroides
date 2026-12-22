"""Tests de la sección formula1 (sin red: ctx falso con datos de ejemplo)."""

import datetime
import unittest

from secciones import formula1


# Zonas fijas para que el test no dependa del ordenador. En producción
# ZONA es None: hora del sistema, que ya aplica el horario de verano.
ZONA_MADRID = datetime.timezone(datetime.timedelta(hours=1))
ZONA_MADRID_VERANO = datetime.timezone(datetime.timedelta(hours=2))


def piloto(driver_id, nombre, apellido):
    return {"driverId": driver_id, "givenName": nombre, "familyName": apellido}


# Basado en la respuesta real de /current/last/results.json (Abu Dhabi 2026).
ULTIMA = {"MRData": {"RaceTable": {"Races": [{
    "raceName": "Abu Dhabi Grand Prix",
    "date": "2026-12-06", "time": "13:00:00Z",
    "Circuit": {"circuitName": "Yas Marina Circuit", "Location": {"country": "UAE"}},
    "Results": [
        {"position": "1", "positionText": "1", "points": "25", "status": "Finished",
         "Driver": piloto("max_verstappen", "Max", "Verstappen"),
         "Constructor": {"name": "Red Bull"}},
        {"position": "2", "positionText": "2", "points": "18", "status": "Finished",
         "Driver": piloto("piastri", "Oscar", "Piastri"), "Constructor": {"name": "McLaren"}},
        {"position": "3", "positionText": "3", "points": "15", "status": "Finished",
         "Driver": piloto("antonelli", "Andrea Kimi", "Antonelli"),
         "Constructor": {"name": "Mercedes"}},
        {"position": "9", "positionText": "9", "points": "2", "status": "+1 Lap",
         "Driver": piloto("sainz", "Carlos", "Sainz"), "Constructor": {"name": "Williams"}},
        {"position": "16", "positionText": "R", "points": "0", "status": "Retired",
         "Driver": piloto("alonso", "Fernando", "Alonso"),
         "Constructor": {"name": "Aston Martin"}},
    ],
}]}}}

PROXIMA = {"MRData": {"RaceTable": {"Races": [{
    "raceName": "Australian Grand Prix",
    "date": "2027-03-14", "time": "04:00:00Z",
    "Circuit": {"circuitName": "Albert Park", "Location": {"country": "Australia"}},
    "Sprint": {"date": "2027-03-13", "time": "01:00:00Z"},
    "Qualifying": {"date": "2027-03-13", "time": "05:00:00Z"},
}]}}}

SIN_CARRERAS = {"MRData": {"RaceTable": {"season": "2027", "Races": []}}}

MUNDIAL = {"MRData": {"StandingsTable": {"StandingsLists": [{"DriverStandings": [
    {"position": "1", "points": "442", "Driver": piloto("antonelli", "A", "Antonelli")},
    {"position": "2", "points": "341", "Driver": piloto("max_verstappen", "M", "Verstappen")},
    {"position": "3", "points": "294", "Driver": piloto("russell", "G", "Russell")},
    {"position": "16", "points": "11", "Driver": piloto("sainz", "C", "Sainz")},
    {"position": "18", "points": "7", "Driver": piloto("alonso", "F", "Alonso")},
]}]}}}


def ctx_falso(hoy, ultima=(SIN_CARRERAS, None), proxima=(SIN_CARRERAS, None),
              mundial=(MUNDIAL, None), opciones=None):
    respuestas = {formula1.URL_ULTIMA: ultima, formula1.URL_PROXIMA: proxima,
                  formula1.URL_MUNDIAL: mundial}
    return {
        "hoy": hoy,
        "ahora": datetime.datetime.combine(hoy, datetime.time(7, 17)),
        "momento": "manana",
        "descargar_json": lambda url: respuestas[url],
        "descargar_texto": lambda url: (None, "no se usa"),
        "opciones": opciones or {},
        "seguidos": [],
    }


class Formula1Test(unittest.TestCase):
    def setUp(self):
        self.zona_original = formula1.ZONA
        formula1.ZONA = ZONA_MADRID

    def tearDown(self):
        formula1.ZONA = self.zona_original

    def test_podio_tras_la_carrera(self):
        ctx = ctx_falso(datetime.date(2026, 12, 7), ultima=(ULTIMA, None))
        resultado = formula1.generar(ctx)
        texto = resultado["texto"]
        self.assertIn("🏆 <b>GP de Abu Dhabi</b>", texto)
        self.assertIn("🥇 Max Verstappen (Red Bull)", texto)
        self.assertIn("🥉 Andrea Kimi Antonelli (Mercedes)", texto)
        self.assertIn("⭐ Carlos Sainz: P9, 2 pts (doblado)", texto)
        # Sin puesto ("R"): solo el estado, nada de "PR".
        self.assertIn("⭐ Fernando Alonso: abandono\n", texto)
        self.assertNotIn("PR", texto)
        self.assertIn("📊 Mundial: 1. Antonelli 442", texto)
        self.assertIn("⭐ Alonso 18.º (7 pts)", texto)
        self.assertEqual(resultado["avisos"], [])

    def test_cuenta_atras(self):
        ctx = ctx_falso(datetime.date(2027, 3, 10), proxima=(PROXIMA, None))
        texto = formula1.generar(ctx)["texto"]
        self.assertIn("🏁 <b>GP de Australia</b> (faltan 4 días)", texto)
        self.assertIn("Sprint: sábado 13 de marzo a las 02:00", texto)
        self.assertIn("Clasificación: sábado 13 de marzo a las 06:00", texto)
        self.assertIn("Carrera: domingo 14 de marzo a las 05:00", texto)
        # La sprint va antes que la clasificación.
        self.assertLess(texto.index("Sprint"), texto.index("Clasificación"))

    def test_cuenta_atras_en_verano(self):
        # En verano Madrid va a UTC+2: 13:00 UTC son las 15:00.
        formula1.ZONA = ZONA_MADRID_VERANO
        carrera = {"MRData": {"RaceTable": {"Races": [{
            "raceName": "Spanish Grand Prix", "date": "2027-06-13", "time": "13:00:00Z",
            "Qualifying": {"date": "2027-06-12", "time": "14:00:00Z"},
            # Sprint después de la clasificación: se ordena por fecha.
            "Sprint": {"date": "2027-06-12", "time": "18:00:00Z"},
        }]}}}
        texto = formula1.generar(ctx_falso(datetime.date(2027, 6, 12),
                                           proxima=(carrera, None)))["texto"]
        self.assertIn("🏁 <b>GP de España</b> (mañana)", texto)
        self.assertIn("Clasificación: sábado 12 de junio a las 16:00", texto)
        self.assertIn("Sprint: sábado 12 de junio a las 20:00", texto)
        self.assertIn("Carrera: domingo 13 de junio a las 15:00", texto)
        self.assertLess(texto.index("Clasificación"), texto.index("Sprint"))

    def test_por_defecto_usa_la_hora_del_sistema(self):
        self.assertIsNone(self.zona_original)
        formula1.ZONA = None
        for sesion in ({"date": "2027-01-10", "time": "13:00:00Z"},
                       {"date": "2027-07-10", "time": "13:00:00Z"}):
            fecha = formula1.fecha_sesion(sesion)
            self.assertTrue(formula1.cuando(fecha).endswith(fecha.astimezone().strftime("%H:%M")))

    def test_tipos_inesperados_no_rompen(self):
        carrera = {"MRData": {"RaceTable": {"Races": [{
            "raceName": "X Grand Prix", "date": "2026-12-06", "time": 5,
            "Circuit": "texto",
            "Results": [{"Driver": "x", "Constructors": {"name": "A"}, "status": ["raro"]},
                        {"Driver": piloto("alonso", "F", "Alonso"), "status": ["raro"],
                         "positionText": "7", "Constructors": [None]}],
        }]}}}
        mundial = {"MRData": {"StandingsTable": {"StandingsLists": [{"DriverStandings": [
            {"position": "1", "Driver": [1]}]}]}}}
        resultado = formula1.generar(ctx_falso(datetime.date(2026, 12, 7),
                                               ultima=(carrera, None), proxima=(carrera, None),
                                               mundial=(mundial, None),
                                               opciones={"pilotos": "alonso"}))
        self.assertIn("⭐ F Alonso: P7", resultado["texto"])

    def test_fuera_de_plazo_y_fuera_de_temporada(self):
        # Carrera hace 15 días y próxima dentro de 3 meses → nada.
        ctx = ctx_falso(datetime.date(2026, 12, 21), ultima=(ULTIMA, None),
                        proxima=(PROXIMA, None))
        self.assertIsNone(formula1.generar(ctx))
        self.assertIsNone(formula1.generar(ctx_falso(datetime.date(2026, 12, 21))))

    def test_red_caida(self):
        fallo = (None, "timeout")
        resultado = formula1.generar(ctx_falso(datetime.date(2026, 12, 7),
                                               ultima=fallo, proxima=fallo))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(len(resultado["avisos"]), 2)

    def test_mundial_caido_no_impide_el_podio(self):
        ctx = ctx_falso(datetime.date(2026, 12, 6), ultima=(ULTIMA, None),
                        mundial=(None, "HTTP 429"))
        resultado = formula1.generar(ctx)
        self.assertIn("🥇", resultado["texto"])
        self.assertIn("Mundial: HTTP 429", resultado["avisos"][0])

    def test_datos_mal_formados(self):
        raro = {"MRData": {"RaceTable": {"Races": [{"date": "ayer", "Results": "x"}]}}}
        ctx = ctx_falso(datetime.date(2026, 12, 7), ultima=([1], None),
                        proxima=(raro, None))
        self.assertIsNone(formula1.generar(ctx))
        self.assertIsNone(formula1.linea_mundial({"MRData": None}, ()))

    def test_escapa_html(self):
        carrera = {"MRData": {"RaceTable": {"Races": [{
            "raceName": "<b>Malo</b> & Grand Prix", "date": "2026-12-06",
            "time": "13:00:00Z",
            "Results": [{"position": "1", "status": "Finished",
                         "Driver": piloto("x", "<i>Ana</i>", "Pérez"),
                         "Constructor": {"name": "A&B"}}],
        }]}}}
        ctx = ctx_falso(datetime.date(2026, 12, 6), ultima=(carrera, None),
                        mundial=(None, "sin datos"))
        texto = formula1.generar(ctx)["texto"]
        self.assertIn("&lt;b&gt;Malo&lt;/b&gt; &amp;", texto)
        self.assertIn("&lt;i&gt;Ana&lt;/i&gt; Pérez (A&amp;B)", texto)
        self.assertNotIn("<i>Ana", texto)


if __name__ == "__main__":
    unittest.main()
