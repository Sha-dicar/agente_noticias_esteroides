"""Pruebas de la configuración real de fuentes."""

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import noticias


RUTA = Path(__file__).with_name("config.json")


class TestConfig(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contenido = RUTA.read_bytes()
        cls.datos = json.loads(cls.contenido.decode("utf-8"))
        cls.categorias = cls.datos["categorias"]
        cls.fuentes = [
            (categoria_id, fuente)
            for categoria_id, categoria in cls.categorias.items()
            for fuente in categoria["fuentes"]
        ]
        cls.por_url = {
            fuente["url"]: fuente for _, fuente in cls.fuentes
        }

    def test_utf8_sin_bom(self):
        self.assertFalse(self.contenido.startswith(b"\xef\xbb\xbf"))

    def test_total_y_urls_unicas(self):
        urls = [fuente["url"] for _, fuente in self.fuentes]

        self.assertEqual(len(urls), 53)
        self.assertEqual(len(urls), len(set(urls)))

    def test_cinco_dias_economia(self):
        fuentes = self.categorias["actualidad_finanzas"]["fuentes"]
        esperada = {
            "nombre": "Cinco Días Economía",
            "url": (
                "https://feeds.elpais.com/mrss-s/list/ep/site/"
                "cincodias.elpais.com/section/economia"
            ),
            "idioma": "es",
            "tipo": "actualidad",
            "max": 2,
        }

        self.assertEqual(fuentes[-1], esperada)
        self.assertEqual(
            sum(1 for fuente in fuentes if fuente["url"] == esperada["url"]),
            1,
        )

    def test_gigantes_del_basket(self):
        fuentes = self.categorias["baloncesto"]["fuentes"]
        esperada = {
            "nombre": "Gigantes del Basket",
            "url": "https://www.gigantes.com/feed/",
            "idioma": "es",
            "tipo": "actualidad",
            "max": 2,
            "excluir": ["/wnba/"],
        }

        self.assertEqual(fuentes[0], esperada)
        self.assertEqual(
            sum(1 for fuente in fuentes if fuente["url"] == esperada["url"]),
            1,
        )

    def test_baloncesto_y_nbamaniacs_en_nba(self):
        baloncesto = self.categorias["baloncesto"]
        nba = self.categorias["nba"]
        esperada = {
            "nombre": "NBAmaniacs",
            "url": "https://www.nbamaniacs.com/feed/",
            "idioma": "es",
            "tipo": "actualidad",
            "max": 2,
            "excluir": ["/previas/"],
        }

        self.assertEqual(baloncesto["max"], 2)
        self.assertEqual(
            [fuente["nombre"] for fuente in baloncesto["fuentes"]],
            ["Gigantes del Basket"],
        )
        self.assertEqual(baloncesto["temas_excluir"], ["acb.com"])
        self.assertEqual([fuente["nombre"] for fuente in nba["fuentes"]], ["NBAmaniacs"])
        self.assertEqual(self.por_url[esperada["url"]], esperada)
        self.assertNotIn(
            "https://e00-marca.uecdn.es/rss/baloncesto.xml", self.por_url
        )

    def test_exclusiones_indicadas_por_url(self):
        esperadas = {
            "https://e00-elmundo.uecdn.es/elmundodeporte/rss/futbol.xml": [
                "/directo/",
                "en directo",
                "minuto a minuto",
            ],
            "https://e00-marca.uecdn.es/rss/futbol/real-madrid.xml": [
                "/directo/",
                "en directo",
                "minuto a minuto",
            ],
            "https://www.skysports.com/rss/11095": [
                "/live/",
                "/live-blog/",
                "/watch/video/",
            ],
            "https://feeds.bbci.co.uk/sport/football/rss.xml": [
                "/iplayer/",
                "/videos/",
            ],
            "https://www.xataka.com/feedburner.xml": ["/magnet/"],
            (
                "https://feeds.bbci.co.uk/sport/football/"
                "premier-league/rss.xml"
            ): ["/iplayer/", "/videos/"],
            "https://feeds.bbci.co.uk/news/business/rss.xml": ["/videos/"],
            "https://www.theverge.com/rss/index.xml": ["/entertainment/"],
            "https://www.gigantes.com/feed/": ["/wnba/"],
        }

        for url, excluir in esperadas.items():
            self.assertEqual(self.por_url[url]["excluir"], excluir)
        self.assertEqual(
            self.categorias["futbol"]["temas_excluir"],
            ["realmadrid.com", "Real Madrid CF", "laliga.com"],
        )
        self.assertEqual(
            self.por_url["https://powerbi.microsoft.com/es-es/blog/feed/"]["idioma"],
            "es",
        )

    def test_youtube_excluye_shorts(self):
        youtube = [
            fuente
            for _, fuente in self.fuentes
            if "youtube.com/feeds/videos.xml" in fuente["url"]
        ]

        self.assertEqual(len(youtube), 4)
        for fuente in youtube:
            self.assertEqual(fuente["excluir"], ["/shorts/"])

    def test_dot_csv_youtube_eliminada_y_dot_csv_lab_se_conserva(self):
        self.assertNotIn(
            "https://www.youtube.com/feeds/videos.xml?"
            "channel_id=UCy5znSnfMsDwaLlROnZ7Qbg",
            self.por_url,
        )
        self.assertIn(
            "https://www.youtube.com/feeds/videos.xml?"
            "channel_id=UCOTko-zmnQTcOxSRdg5_uOQ",
            self.por_url,
        )

    def test_baloncesto_limita_los_extras_de_temas_a_uno(self):
        self.assertEqual(self.categorias["baloncesto"]["temas_max"], 1)
        # Solo baloncesto y nba definen "temas_max"; el resto usa el valor por
        # defecto.
        otras = [
            categoria_id
            for categoria_id, categoria in self.categorias.items()
            if "temas_max" in categoria
        ]
        self.assertEqual(otras, ["baloncesto", "nba"])

    def test_baloncesto_ya_no_busca_la_nba_generica(self):
        self.assertEqual(
            self.categorias["baloncesto"]["temas"],
            ["Real Madrid baloncesto", "Euroliga", "Liga Endesa"],
        )

    def test_categoria_nba_personalizada(self):
        # Justo después de baloncesto, con NBAmaniacs como feed directo y temas
        # de Google News de los jugadores seguidos y españoles.
        categoria = self.categorias["nba"]
        orden = list(self.categorias)

        self.assertEqual(orden.index("nba"), orden.index("baloncesto") + 1)
        self.assertEqual(categoria["titulo"], "NBA: tus jugadores")
        self.assertEqual(
            [f["nombre"] for f in categoria["fuentes"]], ["NBAmaniacs"]
        )
        self.assertEqual(categoria["temas_max"], 3)
        self.assertEqual(categoria["temas_orden"], "fecha")
        self.assertIn("Luka Doncic", categoria["temas"])
        self.assertIn("españoles en la NBA", categoria["temas"])

    def test_seguidos_validos(self):
        import seguidos

        lista, problema = seguidos.validar_seguidos(self.datos)
        nombres = [s["nombre"] for s in lista]

        self.assertIsNone(problema)
        for jugador in (
            "Luka Dončić",
            "Stephen Curry",
            "LeBron James",
            "Santi Aldama",
            "Hugo González",
            "Aday Mara",
            "Sergio de Larrea",
            "Baba Miller",
        ):
            self.assertIn(jugador, nombres)
        self.assertIn(
            "Golden State Warriors",
            [s["nombre"] for s in seguidos.nombres_de_tipo(lista, "equipo")],
        )

    def test_opencode_tiene_max_uno(self):
        fuente = self.por_url[
            "https://github.com/anomalyco/opencode/releases.atom"
        ]

        self.assertEqual(fuente["max"], 1)

    def test_fuentes_con_max_uno(self):
        # BBC Sport futbol y Simon Willison se limitan a una noticia.
        for url in (
            "https://feeds.bbci.co.uk/sport/football/rss.xml",
            "https://simonwillison.net/atom/everything/",
        ):
            self.assertEqual(self.por_url[url]["max"], 1)

    def test_as_sustituido_por_el_mundo_futbol(self):
        # AS traía muchos directos, encuestas y promociones (25 nov 2026).
        urls = [fuente["url"] for fuente in self.categorias["futbol"]["fuentes"]]
        self.assertNotIn(
            "https://feeds.as.com/mrss-s/pages/as/site/as.com/"
            "section/futbol/portada/",
            urls,
        )
        self.assertIn(
            "https://e00-elmundo.uecdn.es/elmundodeporte/rss/futbol.xml", urls
        )

    def test_bbc_news_world_eliminada(self):
        self.assertNotIn(
            "https://feeds.bbci.co.uk/news/world/rss.xml", self.por_url
        )

    def test_solo_las_fuentes_esperadas_tienen_campos_opcionales(self):
        con_campos = {
            fuente["url"]
            for _, fuente in self.fuentes
            if "excluir" in fuente or "max" in fuente
        }
        esperadas = {
            "https://e00-elmundo.uecdn.es/elmundodeporte/rss/futbol.xml",
            "https://e00-marca.uecdn.es/rss/futbol/real-madrid.xml",
            "https://www.youtube.com/feeds/videos.xml?"
            "channel_id=UCFp1vaKzpfvoGai0vE5VJ0w",
            "https://github.com/anomalyco/opencode/releases.atom",
            "https://www.youtube.com/feeds/videos.xml?"
            "channel_id=UCxPD7bsocoAMq8Dj18kmGyQ",
            "https://www.youtube.com/feeds/videos.xml?"
            "channel_id=UC8LeXCWOalN8SxlrPcG-PaQ",
            "https://www.youtube.com/feeds/videos.xml?"
            "channel_id=UCOTko-zmnQTcOxSRdg5_uOQ",
            "https://feeds.elpais.com/mrss-s/list/ep/site/"
            "cincodias.elpais.com/section/economia",
            "https://feeds.bbci.co.uk/sport/football/rss.xml",
            (
                "https://feeds.bbci.co.uk/sport/football/"
                "premier-league/rss.xml"
            ),
            "https://www.skysports.com/rss/11095",
            "https://www.gigantes.com/feed/",
            "https://www.xataka.com/feedburner.xml",
            "https://www.nbamaniacs.com/feed/",
            "https://simonwillison.net/atom/everything/",
            "https://feeds.bbci.co.uk/news/business/rss.xml",
            "https://www.theverge.com/rss/index.xml",
            "https://www.anaitgames.com/feed",
            "https://www.3djuegos.com/feedburner.xml",
            "https://www.vidaextra.com/feedburner.xml",
            "https://www.hobbyconsolas.com/rss",
        }

        self.assertEqual(con_campos, esperadas)

    def test_categoria_de_videojuegos(self):
        categoria = self.categorias["videojuegos"]

        self.assertEqual(categoria["titulo"], "Videojuegos (industria)")
        self.assertEqual(categoria["temas"], ["estudio de videojuegos"])
        self.assertNotIn("max", categoria)
        self.assertNotIn("temas_max", categoria)
        self.assertEqual(
            [fuente["nombre"] for fuente in categoria["fuentes"]],
            ["Eurogamer.es", "AnaitGames", "3DJuegos", "Vida Extra", "HobbyConsolas"],
        )
        for fuente in categoria["fuentes"]:
            with self.subTest(fuente=fuente["nombre"]):
                self.assertEqual(fuente["idioma"], "es")
                self.assertEqual(fuente["tipo"], "actualidad")

    def test_videojuegos_excluye_secciones_que_no_son_industria(self):
        esperadas = {
            "https://www.eurogamer.es/feed": None,
            "https://www.anaitgames.com/feed": ["/podcast/"],
            "https://www.3djuegos.com/feedburner.xml": [
                "/tv-series/",
                "/manga-anime/",
                "/3djuegos-trivia/",
            ],
            "https://www.vidaextra.com/feedburner.xml": [
                "/cine/",
                "/series/",
                "/guias-y-trucos/",
            ],
            "https://www.hobbyconsolas.com/rss": [
                "/hobbycine/",
                "/recomendados/",
                "/branded/",
            ],
        }

        for url, excluir in esperadas.items():
            with self.subTest(url=url):
                self.assertEqual(self.por_url[url].get("excluir"), excluir)

    def test_videojuegos_va_la_penultima_y_sorpresa_la_ultima(self):
        # Las categorías del final pierden ante las anteriores con la regla de
        # misma historia entre categorías. Sorpresa va la última para que una
        # noticia de ciencia que ya salió en otra categoría no se repita en ella.
        self.assertEqual(list(self.categorias)[-2:], ["videojuegos", "sorpresa"])

    def test_categoria_sorpresa(self):
        categoria = self.categorias["sorpresa"]

        self.assertEqual(categoria["titulo"], "Sorpresa")
        # Dos noticias por envío, sin temas de Google News: la sorpresa la
        # ponen sus fuentes, que están fuera de las demás categorías.
        self.assertEqual(categoria["max"], 2)
        self.assertNotIn("temas", categoria)
        self.assertNotIn("temas_max", categoria)
        self.assertEqual(
            [fuente["nombre"] for fuente in categoria["fuentes"]],
            [
                "Microsiervos",
                "La Brújula Verde",
                "El País Ciencia",
                "Quanta Magazine",
                "NASA",
            ],
        )

    def test_las_fuentes_de_sorpresa_estan_en_candidatos(self):
        # Todo feed nuevo se prueba antes con comprobar_feeds.py.
        candidatos = RUTA.with_name("feeds_candidatos.txt").read_text(
            encoding="utf-8"
        )

        for fuente in self.categorias["sorpresa"]["fuentes"]:
            with self.subTest(fuente=fuente["nombre"]):
                self.assertIn(f"sorpresa|{fuente['nombre']}|{fuente['url']}", candidatos)

    def test_las_fuentes_de_videojuegos_estan_en_candidatos(self):
        candidatos = RUTA.with_name("feeds_candidatos.txt").read_text(
            encoding="utf-8"
        )

        for fuente in self.categorias["videojuegos"]["fuentes"]:
            with self.subTest(fuente=fuente["nombre"]):
                self.assertIn(f"|{fuente['url']}", candidatos)

    def test_todas_las_fuentes_reales_son_validas(self):
        for categoria_id, fuente in self.fuentes:
            with self.subTest(fuente=fuente["nombre"]):
                self.assertIsNone(noticias.validar_fuente(fuente))

    def test_config_real_pasa_validar_config(self):
        with redirect_stdout(io.StringIO()):
            categorias = noticias.validar_config(self.datos, str(RUTA))

        self.assertIsNotNone(categorias)


FUENTE_VALIDA = {
    "nombre": "Fuente de prueba",
    "url": "https://example.com/feed",
    "idioma": "es",
    "tipo": "actualidad",
}


def fuente_con(**cambios):
    fuente = dict(FUENTE_VALIDA)
    fuente.update(cambios)
    return fuente


class TestValidacionUrlYTipo(unittest.TestCase):
    def test_fuente_valida(self):
        self.assertIsNone(noticias.validar_fuente(FUENTE_VALIDA))

    def test_url_http_y_https_se_aceptan(self):
        for url in (
            "http://example.com/feed",
            "https://example.com/feed",
            "HTTPS://example.com/feed",
            "  https://example.com/feed",
        ):
            with self.subTest(url=url):
                self.assertIsNone(
                    noticias.validar_fuente(fuente_con(url=url))
                )

    def test_url_sin_esquema_http_se_rechaza(self):
        for url in (
            "example.com/feed",
            "www.example.com/feed",
            "ftp://example.com/feed",
            "//example.com/feed",
            "file:///tmp/feed.xml",
            "javascript:alert(1)",
            "/feed",
        ):
            with self.subTest(url=url):
                problema = noticias.validar_fuente(fuente_con(url=url))
                self.assertIsNotNone(problema)
                self.assertIn('"url"', problema)
                self.assertIn("http://", problema)
                self.assertIn("Fuente de prueba", problema)

    def test_url_vacia_sigue_dando_el_error_de_texto_vacio(self):
        problema = noticias.validar_fuente(fuente_con(url="  "))

        self.assertIn('"url"', problema)
        self.assertIn("texto no vacío", problema)

    def test_los_cuatro_tipos_se_aceptan(self):
        for tipo in ("actualidad", "analisis", "novedades", "aprender"):
            with self.subTest(tipo=tipo):
                self.assertIsNone(
                    noticias.validar_fuente(fuente_con(tipo=tipo))
                )

    def test_tipo_desconocido_se_rechaza(self):
        for tipo in ("noticias", "Actualidad", "análisis", "otro", " "):
            with self.subTest(tipo=tipo):
                problema = noticias.validar_fuente(fuente_con(tipo=tipo))
                self.assertIsNotNone(problema)
                self.assertIn('"tipo"', problema)

    def test_mensaje_de_tipo_lista_los_validos(self):
        problema = noticias.validar_fuente(fuente_con(tipo="noticias"))

        self.assertIn("Fuente de prueba", problema)
        for tipo in ("actualidad", "analisis", "novedades", "aprender"):
            self.assertIn(tipo, problema)

    def test_tipo_no_texto_sigue_dando_el_error_de_texto(self):
        problema = noticias.validar_fuente(fuente_con(tipo=3))

        self.assertIn("texto no vacío", problema)

    def test_validar_config_rechaza_la_fuente_con_su_categoria(self):
        datos = {
            "categorias": {
                "cat": {
                    "titulo": "Categoría",
                    "fuentes": [fuente_con(url="example.com/feed")],
                }
            }
        }
        salida = io.StringIO()

        with redirect_stdout(salida):
            categorias = noticias.validar_config(datos, "config.json")

        self.assertIsNone(categorias)
        self.assertIn("cat", salida.getvalue())
        self.assertIn("Fuente de prueba", salida.getvalue())
        self.assertIn("http://", salida.getvalue())


if __name__ == "__main__":
    unittest.main()
