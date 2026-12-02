"""Pruebas de comprobar_feeds.py (sin red: la descarga se simula)."""

import gzip
import io
import unittest
from contextlib import redirect_stdout
from unittest import mock

import comprobar_feeds
import fuentes


RSS = b"""<?xml version="1.0"?>
<rss version="2.0"><channel><title>Feed de prueba</title>
<item><title>Una noticia</title><link>https://example.com/1</link>
<pubDate>Tue, 24 Nov 2026 10:00:00 GMT</pubDate></item>
</channel></rss>"""


class RespuestaFalsa:
    """Respuesta de urlopen con código HTTP y lectura limitada."""

    def __init__(self, contenido, status=200):
        self.contenido = contenido
        self.status = status

    def read(self, limite=-1):
        return self.contenido if limite < 0 else self.contenido[:limite]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def comprobar(url="https://example.com/feed"):
    salida = io.StringIO()
    with redirect_stdout(salida):
        grupo = comprobar_feeds.comprobar_feed("cat", "Fuente", url)
    return grupo, salida.getvalue()


class TestComprobarFeed(unittest.TestCase):
    def test_usa_la_misma_descarga_que_el_radar(self):
        with mock.patch.object(
            fuentes, "descargar_datos", return_value=(RSS, 200, None)
        ) as descargar:
            grupo, salida = comprobar("https://example.com/x")

        descargar.assert_called_once_with("https://example.com/x")
        self.assertEqual(grupo, "ok")
        self.assertIn("HTTP 200", salida)
        self.assertIn("entradas 1", salida)

    def test_feed_gzip_ya_no_falla(self):
        # Antes el comprobador no descomprimía y daba "XML inválido".
        respuesta = RespuestaFalsa(gzip.compress(RSS))
        with mock.patch(
            "fuentes.urllib.request.urlopen", return_value=respuesta
        ):
            grupo, salida = comprobar()

        self.assertEqual(grupo, "ok")
        self.assertIn("título Feed de prueba", salida)

    def test_respeta_el_limite_de_tamano(self):
        grande = b" " * (fuentes.LIMITE_BYTES_FEED + 1)
        with mock.patch(
            "fuentes.urllib.request.urlopen",
            return_value=RespuestaFalsa(grande),
        ):
            grupo, salida = comprobar()

        self.assertEqual(grupo, "fallo")
        self.assertIn("supera el límite", salida)

    def test_fallo_http_muestra_codigo_y_motivo(self):
        with mock.patch.object(
            fuentes,
            "descargar_datos",
            return_value=(None, 404, "HTTP 404: Not Found"),
        ):
            grupo, salida = comprobar()

        self.assertEqual(grupo, "fallo")
        self.assertIn("HTTP 404", salida)
        self.assertIn("Motivo: HTTP 404: Not Found", salida)

    def test_fallo_de_red_sin_codigo(self):
        with mock.patch.object(
            fuentes,
            "descargar_datos",
            return_value=(None, None, "Timeout de 15 segundos."),
        ):
            grupo, salida = comprobar()

        self.assertEqual(grupo, "fallo")
        self.assertIn("HTTP - |", salida)

    def test_feed_sin_entradas_es_fallo(self):
        vacio = b"<rss version='2.0'><channel><title>T</title></channel></rss>"
        with mock.patch.object(
            fuentes, "descargar_datos", return_value=(vacio, 200, None)
        ):
            grupo, salida = comprobar()

        self.assertEqual(grupo, "fallo")
        self.assertIn("no contiene entradas", salida)


class TestDescargarDatos(unittest.TestCase):
    def test_devuelve_bytes_y_codigo(self):
        with mock.patch(
            "fuentes.urllib.request.urlopen",
            return_value=RespuestaFalsa(RSS, status=200),
        ):
            datos, codigo, motivo = fuentes.descargar_datos("https://e.com")

        self.assertEqual((datos, codigo, motivo), (RSS, 200, None))

    def test_descargar_feed_sigue_igual(self):
        with mock.patch(
            "fuentes.urllib.request.urlopen",
            return_value=RespuestaFalsa(gzip.compress(RSS)),
        ):
            feed, motivo = fuentes.descargar_feed("https://e.com")

        self.assertIsNone(motivo)
        self.assertEqual(len(feed.entries), 1)


if __name__ == "__main__":
    unittest.main()
