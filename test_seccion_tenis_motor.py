"""Tests de la sección tenis_motor (sin red: ctx falso con datos de ejemplo)."""

import datetime
import unittest

from secciones import tenis_motor


# Zonas fijas para que el test no dependa del ordenador. En producción
# ZONA es None: hora del sistema, que ya aplica el horario de verano.
ZONA_MADRID = datetime.timezone(datetime.timedelta(hours=1))
ZONA_MADRID_VERANO = datetime.timezone(datetime.timedelta(hours=2))


def jugador(nombre, ganador=None, juegos=(), tiebreaks=()):
    """Competidor con la forma del marcador de tenis de ESPN."""
    sets = []
    for indice, valor in enumerate(juegos):
        dato = {"value": float(valor)}
        if indice < len(tiebreaks) and tiebreaks[indice] is not None:
            dato["tiebreak"] = tiebreaks[indice]
        sets.append(dato)
    competidor = {"type": "athlete", "athlete": {"displayName": nombre}, "linescores": sets}
    if ganador is not None:
        competidor["winner"] = ganador
    return competidor


def partido(id_, fecha, ronda, a, b, estado="post"):
    return {
        "id": id_, "date": fecha, "round": {"displayName": ronda},
        "status": {"type": {"state": estado, "completed": estado == "post"}},
        "competitors": [a, b],
    }


def torneo(nombre, singles, dobles=(), slug="mens-singles"):
    return {"events": [{"name": nombre, "groupings": [
        {"grouping": {"slug": slug}, "competitions": list(singles)},
        {"grouping": {"slug": "mens-doubles"}, "competitions": list(dobles)},
    ]}]}


# Basado en la respuesta real de las Nitto ATP Finals 2026.
ATP = torneo("Nitto ATP Finals", [
    partido("1", "2026-11-22T17:15Z", "Final",
            jugador("Carlos Alcaraz", True, (6, 7), (None, 9)),
            jugador("Alexander Zverev", False, (2, 6), (None, 7))),
    partido("2", "2026-11-21T19:45Z", "Semifinal",
            jugador("Alexander Zverev", True, (7, 6)),
            jugador("Daniil Medvedev", False, (6, 4))),
    partido("3", "2026-11-23T15:00Z", "Round 1",
            jugador("Carlos Alcaraz"), jugador("Jannik Sinner"), estado="pre"),
], dobles=[
    partido("9", "2026-11-22T14:10Z", "Final",
            jugador("Pareja Uno", True, (6,)), jugador("Pareja Dos", False, (3,))),
])

WTA = torneo("WTA Finals", [
    partido("5", "2026-11-22T12:00Z", "Final",
            jugador("Aryna Sabalenka", True, (6, 6)), jugador("Iga Swiatek", False, (3, 4))),
], slug="womens-singles")


def ctx_falso(hoy, atp=(ATP, None), wta=(WTA, None), opciones=None):
    def descargar_json(url):
        return atp if "/atp/" in url else wta

    return {
        "hoy": hoy,
        "ahora": datetime.datetime.combine(hoy, datetime.time(7, 17)),
        "momento": "manana",
        "descargar_json": descargar_json,
        "descargar_texto": lambda url: (None, "no se usa"),
        "opciones": opciones or {},
        "seguidos": [],
    }


class TenisTest(unittest.TestCase):
    def setUp(self):
        self.zona_original = tenis_motor.ZONA
        tenis_motor.ZONA = ZONA_MADRID

    def tearDown(self):
        tenis_motor.ZONA = self.zona_original

    def test_caso_normal(self):
        resultado = tenis_motor.generar(ctx_falso(datetime.date(2026, 11, 23)))
        texto = resultado["texto"]
        self.assertIn("🏆 <b>Carlos Alcaraz</b> gana a Alexander Zverev 6-2 7-6 (9-7) "
                      "· final, Nitto ATP Finals", texto)
        # Campeona de la WTA aunque no sea seguida; los dobles no salen.
        self.assertIn("🏆 WTA Finals: gana <b>Aryna Sabalenka</b>", texto)
        self.assertNotIn("Pareja", texto)
        self.assertIn("<b>Hoy</b>\n🕒 16:00 · <b>Carlos Alcaraz</b> – Jannik Sinner "
                      "· 1.ª ronda", texto)
        self.assertNotIn("Medvedev", texto)  # semifinal de anteayer
        self.assertEqual(resultado["avisos"], [])

    def test_derrota_de_un_seguido(self):
        ctx = ctx_falso(datetime.date(2026, 11, 22), opciones={"tenistas": ["Daniil Medvedev"]})
        texto = tenis_motor.generar(ctx)["texto"]
        self.assertIn("❌ <b>Daniil Medvedev</b> pierde ante Alexander Zverev (7-6 6-4) "
                      "· semifinal", texto)

    def test_sin_nada_relevante(self):
        self.assertIsNone(tenis_motor.generar(ctx_falso(datetime.date(2026, 12, 21))))

    def test_red_caida(self):
        fallo = (None, "HTTP 500")
        resultado = tenis_motor.generar(ctx_falso(datetime.date(2026, 11, 23), fallo, fallo))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["ATP: HTTP 500", "WTA: HTTP 500"])

    def test_datos_mal_formados(self):
        raro = {"events": [None, {"groupings": [None, {"grouping": {"slug": "mens-singles"},
                                                       "competitions": [None, {"id": 1},
                                                                        {"competitors": [1]}]}]}]}
        ctx = ctx_falso(datetime.date(2026, 11, 23), atp=(raro, None), wta=("x", None))
        self.assertIsNone(tenis_motor.generar(ctx))

    def test_grand_slam_no_duplica(self):
        # En un Grand Slam ATP y WTA pueden traer el mismo partido.
        ctx = ctx_falso(datetime.date(2026, 11, 23), wta=(ATP, None))
        texto = tenis_motor.generar(ctx)["texto"]
        self.assertEqual(texto.count("Alexander Zverev 6-2"), 1)

    def test_horario_de_verano(self):
        # En verano Madrid va a UTC+2: un partido a las 22:30 UTC del día 6
        # se jugó el día 7 a las 00:30 en España, y uno a las 13:00 UTC es a las 15:00.
        tenis_motor.ZONA = ZONA_MADRID_VERANO
        datos = torneo("Wimbledon", [
            partido("1", "2027-07-06T22:30Z", "Quarterfinal",
                    jugador("Carlos Alcaraz", True, (6, 6)), jugador("Rival", False, (1, 2))),
            partido("2", "2027-07-08T13:00Z", "Semifinal",
                    jugador("Carlos Alcaraz"), jugador("Otro"), estado="pre"),
        ])
        texto = tenis_motor.generar(ctx_falso(datetime.date(2027, 7, 8),
                                              atp=(datos, None), wta=({}, None)))["texto"]
        self.assertIn("✅ <b>Carlos Alcaraz</b> gana a Rival 6-1 6-2 · cuartos", texto)
        self.assertIn("🕒 15:00 · <b>Carlos Alcaraz</b> – Otro · semifinal", texto)

    def test_por_defecto_usa_la_hora_del_sistema(self):
        self.assertIsNone(self.zona_original)
        tenis_motor.ZONA = None
        for fecha in ("2027-01-20T09:00Z", "2027-07-08T13:00Z"):
            datos = torneo("T", [partido("1", fecha, "Final", jugador("Carlos Alcaraz"),
                                         jugador("Otro"), estado="pre")])
            encontrado = tenis_motor.extraer_partidos(datos)[0]
            esperada = encontrado["fecha"].astimezone().strftime("%H:%M")
            self.assertIn(f"🕒 {esperada} ·", tenis_motor.linea_hoy(encontrado, ["alcaraz"]))

    def test_tipos_inesperados_no_rompen(self):
        raro = partido(["id", "lista"], "2026-11-22T12:00Z", "Final",
                       jugador("Carlos Alcaraz", True, (6,)), jugador("Rival", False, (1,)))
        raro["round"] = {"displayName": ["Final"]}
        raro["competitors"][1]["athlete"] = "texto"
        raro["competitors"][0]["linescores"] = [{"value": 6, "tiebreak": "<b>"}]
        otro = partido("2", "2026-11-22T12:00Z", "Final",
                       jugador("Carlos Alcaraz", True), jugador("X", False))
        otro["status"] = {"type": "post"}
        otro["round"] = "texto"
        datos = {"events": [{"name": "Open", "groupings": [
            {"grouping": {"slug": "mens-singles"}, "competitions": [raro, otro, 5]},
            {"grouping": "x", "competitions": True}]}, {"groupings": 3}]}
        resultado = tenis_motor.generar(ctx_falso(datetime.date(2026, 11, 23),
                                                  atp=(datos, None), wta=({}, None),
                                                  opciones={"tenistas": "Carlos Alcaraz"}))
        # Gana Alcaraz; el rival sin nombre sale como "?", el tie-break raro se
        # omite y, sin ronda legible, solo se nombra el torneo.
        self.assertIn("<b>Carlos Alcaraz</b> gana a ? 6-1 · Open", resultado["texto"])

    def test_escapa_html(self):
        datos = torneo("<b>Open</b> & Co", [
            partido("1", "2026-11-22T12:00Z", "Final",
                    jugador("Carlos Alcaraz", True, (6,)), jugador("<i>Rival</i>", False, (1,)))])
        texto = tenis_motor.generar(ctx_falso(datetime.date(2026, 11, 23),
                                              atp=(datos, None), wta=({}, None)))["texto"]
        self.assertIn("&lt;i&gt;Rival&lt;/i&gt;", texto)
        self.assertIn("&lt;b&gt;Open&lt;/b&gt; &amp; Co", texto)
        self.assertNotIn("<i>Rival", texto)


if __name__ == "__main__":
    unittest.main()
