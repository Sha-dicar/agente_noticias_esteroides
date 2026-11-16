"""Pruebas de la configuración real de fuentes."""

import json
import unittest
from pathlib import Path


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

        self.assertEqual(len(urls), 45)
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
        }

        self.assertEqual(fuentes[1], esperada)
        self.assertEqual(
            sum(1 for fuente in fuentes if fuente["url"] == esperada["url"]),
            1,
        )

    def test_baloncesto_sustituye_marca_por_nbamaniacs(self):
        categoria = self.categorias["baloncesto"]
        fuentes = categoria["fuentes"]
        esperada = {
            "nombre": "NBAmaniacs",
            "url": "https://www.nbamaniacs.com/feed/",
            "idioma": "es",
            "tipo": "actualidad",
        }

        self.assertEqual(categoria["max"], 2)
        self.assertEqual(
            [fuente["nombre"] for fuente in fuentes],
            ["NBAmaniacs", "Gigantes del Basket"],
        )
        self.assertEqual(self.por_url[esperada["url"]], esperada)
        self.assertNotIn(
            "https://e00-marca.uecdn.es/rss/baloncesto.xml", self.por_url
        )

    def test_exclusiones_indicadas_por_url(self):
        esperadas = {
            "https://www.skysports.com/rss/11095": [
                "/live/",
                "/live-blog/",
            ],
            "https://feeds.bbci.co.uk/sport/football/rss.xml": [
                "/iplayer/"
            ],
            (
                "https://feeds.bbci.co.uk/sport/football/"
                "premier-league/rss.xml"
            ): ["/iplayer/"],
        }

        for url, excluir in esperadas.items():
            self.assertEqual(self.por_url[url]["excluir"], excluir)

    def test_youtube_excluye_shorts(self):
        youtube = [
            fuente
            for _, fuente in self.fuentes
            if "youtube.com/feeds/videos.xml" in fuente["url"]
        ]

        self.assertEqual(len(youtube), 5)
        for fuente in youtube:
            self.assertEqual(fuente["excluir"], ["/shorts/"])

    def test_opencode_tiene_max_uno(self):
        fuente = self.por_url[
            "https://github.com/anomalyco/opencode/releases.atom"
        ]

        self.assertEqual(fuente["max"], 1)

    def test_solo_las_fuentes_esperadas_tienen_campos_opcionales(self):
        con_campos = {
            fuente["url"]
            for _, fuente in self.fuentes
            if "excluir" in fuente or "max" in fuente
        }
        esperadas = {
            "https://www.youtube.com/feeds/videos.xml?"
            "channel_id=UCFp1vaKzpfvoGai0vE5VJ0w",
            "https://github.com/anomalyco/opencode/releases.atom",
            "https://www.youtube.com/feeds/videos.xml?"
            "channel_id=UCxPD7bsocoAMq8Dj18kmGyQ",
            "https://www.youtube.com/feeds/videos.xml?"
            "channel_id=UC8LeXCWOalN8SxlrPcG-PaQ",
            "https://www.youtube.com/feeds/videos.xml?"
            "channel_id=UCOTko-zmnQTcOxSRdg5_uOQ",
            "https://www.youtube.com/feeds/videos.xml?"
            "channel_id=UCy5znSnfMsDwaLlROnZ7Qbg",
            "https://feeds.elpais.com/mrss-s/list/ep/site/"
            "cincodias.elpais.com/section/economia",
            "https://feeds.bbci.co.uk/sport/football/rss.xml",
            (
                "https://feeds.bbci.co.uk/sport/football/"
                "premier-league/rss.xml"
            ),
            "https://www.skysports.com/rss/11095",
            "https://www.gigantes.com/feed/",
        }

        self.assertEqual(con_campos, esperadas)


if __name__ == "__main__":
    unittest.main()
