"""Tests de la sección juegos_gratis (sin red: ctx falso con datos de ejemplo)."""

import datetime
import unittest

import telegram_texto
from secciones import juegos_gratis


ZONA_MADRID = datetime.timezone(datetime.timedelta(hours=1))
ZONA_MADRID_VERANO = datetime.timezone(datetime.timedelta(hours=2))
# Hora "local" con zona fija para que el test no dependa del ordenador.
AHORA = datetime.datetime(2026, 12, 21, 18, 0, tzinfo=ZONA_MADRID)


def oferta(inicio, fin, descuento=0):
    return {"promotionalOffers": [{
        "startDate": inicio, "endDate": fin,
        "discountSetting": {"discountType": "PERCENTAGE", "discountPercentage": descuento},
    }]}


def juego(titulo, slug=None, actuales=(), proximas=(), imagen=None, mapeos=()):
    """Elemento con la forma del JSON de juegos gratis de Epic."""
    elemento = {
        "title": titulo,
        "productSlug": slug,
        "offerMappings": [{"pageSlug": m} for m in mapeos],
        "catalogNs": {"mappings": []},
        "keyImages": [{"type": "OfferImageWide", "url": imagen}] if imagen else [],
        "promotions": {
            "promotionalOffers": list(actuales),
            "upcomingPromotionalOffers": list(proximas),
        },
    }
    return elemento


def epic(*juegos):
    return {"data": {"Catalog": {"searchStore": {"elements": list(juegos)}}}}


# Basado en la respuesta real del 21/12/2026 (rebajas de Navidad).
EPIC = epic(
    juego("Mystery Game 7 - Holiday Sale 2026",
          proximas=[oferta("2026-12-22T16:00:00.000Z", "2026-12-23T16:00:00.000Z")]),
    juego("Demonic Mahjong", slug="demonic-mahjong-b2778d",
          actuales=[oferta("2026-12-21T16:00:00.000Z", "2026-12-22T16:00:00.000Z")],
          imagen="https://cdn1.epicgames.com/demonic.png"),
    # Rebajado pero no gratis: no debe salir.
    juego("Juego rebajado", slug="rebajado",
          actuales=[oferta("2026-12-20T16:00:00.000Z", "2026-12-30T16:00:00.000Z", 50)]),
    # Gratis hasta ayer: ya caducó.
    juego("Juego caducado", slug="caducado",
          actuales=[oferta("2026-12-10T16:00:00.000Z", "2026-12-20T16:00:00.000Z")]),
)

GAMERPOWER = [
    {"title": "Dwarven Realms (Steam) Key Giveaway", "worth": "$9.99", "status": "Active",
     "open_giveaway_url": "https://www.gamerpower.com/open/dwarven-realms"},
    {"title": "Otro Giveaway", "worth": "N/A", "status": "Active",
     "open_giveaway_url": "https://www.gamerpower.com/open/otro"},
    {"title": "Caducado", "status": "Expired", "open_giveaway_url": "https://x.y/z"},
    {"title": "Tres", "status": "Active", "gamerpower_url": "https://www.gamerpower.com/3"},
    {"title": "Cuatro", "status": "Active", "gamerpower_url": "https://www.gamerpower.com/4"},
]


def ctx_falso(epic_respuesta, gamerpower_respuesta, ahora=AHORA):
    respuestas = {juegos_gratis.URL_EPIC: epic_respuesta,
                  juegos_gratis.URL_GAMERPOWER: gamerpower_respuesta}
    return {
        "hoy": ahora.date(),
        "ahora": ahora,
        "momento": "tarde",
        "descargar_json": lambda url: respuestas[url],
        "descargar_texto": lambda url: (None, "no se usa"),
        "opciones": {},
        "seguidos": [],
    }


class JuegosGratisTest(unittest.TestCase):
    def setUp(self):
        self.zona_original = juegos_gratis.ZONA
        juegos_gratis.ZONA = ZONA_MADRID

    def tearDown(self):
        juegos_gratis.ZONA = self.zona_original

    def test_caso_normal(self):
        resultado = juegos_gratis.generar(ctx_falso((EPIC, None), (GAMERPOWER, None)))
        texto = resultado["texto"]
        self.assertIn(
            '🆓 <a href="https://store.epicgames.com/es-ES/p/demonic-mahjong-b2778d">'
            "Demonic Mahjong</a> <i>(hasta el mar 22/12 17:00)</i>", texto)
        self.assertIn("⏳ Juego misterioso (se desvela ese día) "
                      "<i>(del mar 22/12 17:00 al mié 23/12 17:00)</i>", texto)
        self.assertNotIn("rebajado", texto)
        self.assertNotIn("caducado", texto)
        self.assertIn('>Dwarven Realms (Steam)</a> <i>(vale $9.99)</i>', texto)
        self.assertIn(">Otro</a>\n", texto)
        self.assertNotIn("Caducado", texto)
        self.assertNotIn("Cuatro", texto)  # máximo 3 sorteos
        self.assertEqual(resultado["imagen"], "https://cdn1.epicgames.com/demonic.png")
        self.assertEqual(resultado["avisos"], [])

    def test_enlaces_de_epic(self):
        self.assertEqual(juegos_gratis.enlace_epic({"productSlug": "juego/home"}),
                         "https://store.epicgames.com/es-ES/p/juego")
        self.assertEqual(juegos_gratis.enlace_epic({"productSlug": None,
                                                    "offerMappings": [{"pageSlug": "otro"}]}),
                         "https://store.epicgames.com/es-ES/p/otro")
        self.assertEqual(juegos_gratis.enlace_epic({"productSlug": "[]"}),
                         juegos_gratis.PAGINA_GRATIS_EPIC)
        self.assertEqual(juegos_gratis.enlace_epic({"productSlug": "a\"><script>"}),
                         juegos_gratis.PAGINA_GRATIS_EPIC)

    def test_imagen_solo_https(self):
        datos = epic(juego("X", slug="x", imagen="http://inseguro/x.png",
                           actuales=[oferta("2026-12-21T00:00:00Z", "2026-12-25T00:00:00Z")]))
        resultado = juegos_gratis.generar(ctx_falso((datos, None), ([], None)))
        self.assertNotIn("imagen", resultado)

    def test_red_caida(self):
        resultado = juegos_gratis.generar(ctx_falso((None, "timeout"), (None, "HTTP 500")))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["Epic: timeout", "GamerPower: HTTP 500"])

    def test_datos_vacios_o_mal_formados(self):
        # GamerPower sin sorteos responde con un objeto, no con una lista.
        sin_sorteos = {"status": 0, "status_message": "No active giveaways"}
        raro = {"data": {"Catalog": {"searchStore": {"elements": [
            None, {"title": "A", "promotions": "x"},
            {"title": "B", "promotions": {"promotionalOffers": [{"promotionalOffers": [
                {"startDate": "mal", "endDate": None,
                 "discountSetting": {"discountPercentage": 0}}]}]}},
        ]}}}}
        resultado = juegos_gratis.generar(ctx_falso((raro, None), (sin_sorteos, None)))
        self.assertIsNone(resultado["texto"])
        self.assertIn("no se encontraron", resultado["avisos"][0])

    def test_horario_de_verano(self):
        # En verano Madrid va a UTC+2: las 15:00 UTC son las 17:00.
        juegos_gratis.ZONA = ZONA_MADRID_VERANO
        ahora = datetime.datetime(2027, 7, 1, 18, 0, tzinfo=ZONA_MADRID_VERANO)
        datos = epic(juego("Verano", slug="verano",
                           actuales=[oferta("2027-06-24T15:00:00Z", "2027-07-01T17:00:00Z")]))
        texto = juegos_gratis.generar(ctx_falso((datos, None), ([], None), ahora))["texto"]
        self.assertIn("(hasta el jue 01/07 19:00)", texto)

    def test_por_defecto_usa_la_hora_del_sistema(self):
        self.assertIsNone(self.zona_original)
        juegos_gratis.ZONA = None
        for fecha in (datetime.datetime(2027, 1, 7, 16, tzinfo=datetime.timezone.utc),
                      datetime.datetime(2027, 7, 1, 15, tzinfo=datetime.timezone.utc)):
            self.assertTrue(juegos_gratis.fecha_corta(fecha).endswith(
                fecha.astimezone().strftime("%H:%M")))

    def test_siempre_cabe_en_el_pie_de_foto(self):
        # Muchos juegos con títulos larguísimos: se recortan y se quitan
        # juegos hasta que título + texto quepan en los 1024 del caption.
        largo = "Un título larguísimo de juego " * 5
        juegos = [juego(f"{largo}{n}", slug=f"j{n}", imagen="https://cdn1.epicgames.com/x.png",
                        actuales=[oferta("2026-12-21T00:00:00Z", "2026-12-25T00:00:00Z")],
                        proximas=[oferta("2026-12-26T00:00:00Z", "2026-12-27T00:00:00Z")])
                  for n in range(8)]
        sorteos = [{"title": largo, "worth": "$" + "9" * 40, "status": "Active",
                    "open_giveaway_url": "https://www.gamerpower.com/open/x"}] * 5
        resultado = juegos_gratis.generar(ctx_falso((epic(*juegos), None), (sorteos, None)))
        bloque = f"<b>{juegos_gratis.TITULO}</b>\n{resultado['texto']}"
        self.assertLessEqual(telegram_texto.longitud_visible_html(bloque),
                             telegram_texto.LIMITE_CAPTION)
        self.assertIn("imagen", resultado)
        self.assertIn("🆓", resultado["texto"])

    def test_tipos_inesperados_no_rompen(self):
        raro = juego("Raro", slug="raro",
                     actuales=[{"promotionalOffers": [
                         {"startDate": "2026-12-21T00:00:00Z", "endDate": "2026-12-25T00:00:00Z",
                          "discountSetting": "x"}]}, 5])
        raro["keyImages"] = 3
        raro["offerMappings"] = 1.5
        raro["catalogNs"] = "x"
        raro["promotions"]["upcomingPromotionalOffers"] = True
        # discountPercentage False no es "gratis" (en Python False == 0).
        falso = juego("Falso", slug="falso", actuales=[
            oferta("2026-12-21T00:00:00Z", "2026-12-25T00:00:00Z", descuento=False)])
        resultado = juegos_gratis.generar(ctx_falso((epic(raro, falso), None), ([], None)))
        self.assertIsNone(resultado["texto"])

    def test_escapa_html(self):
        datos = epic(juego("<b>Hack</b> & Co", slug="hack",
                           actuales=[oferta("2026-12-21T00:00:00Z", "2026-12-25T00:00:00Z")]))
        sorteos = [{"title": "<i>Sorteo</i>", "worth": "<5€>", "status": "Active",
                    "open_giveaway_url": "javascript:alert(1)"}]
        texto = juegos_gratis.generar(ctx_falso((datos, None), (sorteos, None)))["texto"]
        self.assertIn("&lt;b&gt;Hack&lt;/b&gt; &amp; Co", texto)
        self.assertIn("🎁 &lt;i&gt;Sorteo&lt;/i&gt;", texto)  # URL no válida: sin enlace
        self.assertIn("&lt;5€&gt;", texto)
        self.assertNotIn("javascript", texto)


if __name__ == "__main__":
    unittest.main()
