"""Pruebas de la caché HTTP condicional (ETag / Last-Modified) y HTTP 304."""

import io
import os
import tempfile
import time
import unittest
import urllib.error
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from email.message import Message
from unittest import mock

import cache_feeds
import fuentes
import noticias


RSS = (
    b'<?xml version="1.0" encoding="UTF-8"?>'
    b'<rss version="2.0"><channel><title>Prueba</title>'
    b"<item><title>Noticia nueva</title><link>https://example.com/n1</link>"
    b"<pubDate>Tue, 08 Dec 2026 10:00:00 GMT</pubDate></item>"
    b"</channel></rss>"
)


class RespuestaConCabeceras:
    def __init__(self, datos, status=200, etag=None, last_modified=None):
        self._datos = datos
        self.status = status
        self.headers = {}
        if etag:
            self.headers["ETag"] = etag
        if last_modified:
            self.headers["Last-Modified"] = last_modified

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, tamano=None):
        return self._datos if tamano is None else self._datos[:tamano]


class TestPersistenciaCache(unittest.TestCase):
    def test_guardar_y_cargar(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "datos", "cache_feeds.json")
            cache = cache_feeds.nueva()
            self.assertTrue(
                cache_feeds.actualizar(
                    cache,
                    "https://example.com/feed",
                    etag='"v1"',
                    last_modified="Tue, 08 Dec 2026 10:00:00 GMT",
                )
            )
            self.assertTrue(cache_feeds.guardar(cache, ruta))
            cargada = cache_feeds.cargar(ruta)

        self.assertEqual(
            cache_feeds.obtener(cargada, "https://example.com/feed"),
            ('"v1"', "Tue, 08 Dec 2026 10:00:00 GMT"),
        )

    def test_sin_archivo_o_corrupto_devuelve_vacia(self):
        with tempfile.TemporaryDirectory() as carpeta:
            self.assertEqual(
                cache_feeds.cargar(os.path.join(carpeta, "no.json")),
                cache_feeds.nueva(),
            )
            roto = os.path.join(carpeta, "roto.json")
            with open(roto, "w", encoding="utf-8") as archivo:
                archivo.write("{roto")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(cache_feeds.cargar(roto), cache_feeds.nueva())

    def test_purga_entradas_antiguas(self):
        ahora = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)
        cache = cache_feeds.nueva()
        cache_feeds.actualizar(
            cache,
            "https://vieja.example.com/feed",
            etag='"old"',
            ahora=ahora - timedelta(days=100),
        )
        cache_feeds.actualizar(
            cache,
            "https://reciente.example.com/feed",
            etag='"new"',
            ahora=ahora - timedelta(days=2),
        )

        cache_feeds.purgar(cache, dias=90, ahora=ahora)

        self.assertNotIn("https://vieja.example.com/feed", cache["feeds"])
        self.assertIn("https://reciente.example.com/feed", cache["feeds"])


class TestDescargaCondicional(unittest.TestCase):
    def test_envia_cabeceras_y_devuelve_etag_en_200(self):
        peticiones = []

        def falso_urlopen(peticion, timeout=15):
            peticiones.append(peticion)
            return RespuestaConCabeceras(
                RSS,
                etag='"abc"',
                last_modified="Tue, 08 Dec 2026 10:00:00 GMT",
            )

        with mock.patch("fuentes.urllib.request.urlopen", side_effect=falso_urlopen):
            feed, motivo, meta = fuentes.descargar_feed_condicional(
                "https://example.com/feed",
                etag='"prev"',
                last_modified="Mon, 07 Dec 2026 10:00:00 GMT",
            )

        self.assertIsNone(motivo)
        self.assertEqual(len(feed.entries), 1)
        self.assertFalse(meta["sin_cambios"])
        self.assertEqual(meta["etag"], '"abc"')
        self.assertEqual(peticiones[0].get_header("If-none-match"), '"prev"')
        self.assertEqual(
            peticiones[0].get_header("If-modified-since"),
            "Mon, 07 Dec 2026 10:00:00 GMT",
        )

    def test_http_304_devuelve_sin_cambios_y_sin_error(self):
        cabeceras = Message()
        cabeceras["ETag"] = '"prev"'
        error_304 = urllib.error.HTTPError(
            "https://example.com/feed", 304, "Not Modified", cabeceras, None
        )

        with mock.patch("fuentes.urllib.request.urlopen", side_effect=error_304):
            feed, motivo, meta = fuentes.descargar_feed_condicional(
                "https://example.com/feed", etag='"prev"'
            )

        self.assertIsNone(feed)
        self.assertIsNone(motivo)
        self.assertTrue(meta["sin_cambios"])
        self.assertEqual(meta["etag"], '"prev"')


class TestIntegracionCacheEnRadar(unittest.TestCase):
    def test_radar_actualiza_cache_y_en_304_no_cuenta_error(self):
        categorias = {
            "datos": {
                "titulo": "Datos",
                "fuentes": [
                    {
                        "nombre": "Blog",
                        "url": "https://blog.example.com/feed",
                        "idioma": "es",
                        "tipo": "actualidad",
                    }
                ],
            }
        }
        cache = cache_feeds.nueva()
        ahora = time.mktime((2026, 12, 8, 12, 0, 0, 0, 0, 0))

        # 1ª ejecución: HTTP 200 -> guarda ETag y marca la caché como modificada.
        with mock.patch(
            "fuentes.urllib.request.urlopen",
            return_value=RespuestaConCabeceras(RSS, etag='"v1"'),
        ), mock.patch("noticias.time.time", return_value=ahora):
            radar1 = noticias.construir_radar(
                categorias, 7, 3, 8, None, usar_temas=False, cache_http=cache
            )

        self.assertEqual(len(radar1["categorias"][0]["noticias"]), 1)
        self.assertEqual(radar1["resumen"]["con_error"], 0)
        self.assertTrue(cache.get("_modificada"))
        self.assertEqual(
            cache_feeds.obtener(cache, "https://blog.example.com/feed"),
            ('"v1"', None),
        )

        # 2ª ejecución: HTTP 304 -> 0 noticias nuevas y 0 errores.
        error_304 = urllib.error.HTTPError(
            "https://blog.example.com/feed", 304, "Not Modified", Message(), None
        )
        with mock.patch(
            "fuentes.urllib.request.urlopen", side_effect=error_304
        ), mock.patch("noticias.time.time", return_value=ahora):
            radar2 = noticias.construir_radar(
                categorias, 7, 3, 8, None, usar_temas=False, cache_http=cache
            )

        self.assertEqual(radar2["categorias"][0]["noticias"], [])
        self.assertEqual(radar2["resumen"], {"fuentes_consultadas": 1, "con_error": 0})
        self.assertEqual(radar2["avisos"], [])

    def test_no_guarda_cache_si_falla_mensaje_obligatorio_en_telegram(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta_hist = os.path.join(carpeta, "historial.json")
            ruta_cache = os.path.join(carpeta, "cache_feeds.json")
            ruta_cfg = os.path.join(carpeta, "config.json")
            with open(ruta_cfg, "w", encoding="utf-8") as archivo:
                archivo.write(
                    '{"categorias": {"datos": {"titulo": "Datos", "fuentes": ['
                    '{"nombre": "Blog", "url": "https://blog.example.com/feed", '
                    '"idioma": "es", "tipo": "actualidad"}]}}}'
                )
            ahora = time.mktime((2026, 12, 8, 12, 0, 0, 0, 0, 0))
            argv = [
                "noticias.py",
                "--config",
                ruta_cfg,
                "--historial",
                ruta_hist,
                "--cache-feeds",
                ruta_cache,
                "--telegram",
                "--sin-temas",
            ]
            fallo = [{"ok": False, "obligatoria": True, "error": "timeout"}]
            with redirect_stdout(io.StringIO()), mock.patch(
                "sys.argv", argv
            ), mock.patch(
                "noticias.telegram_envio.leer_credenciales",
                return_value={"TELEGRAM_BOT_TOKEN": "x", "TELEGRAM_CHAT_ID": "1"},
            ), mock.patch(
                "noticias.telegram_envio.enviar_mensajes", return_value=fallo
            ), mock.patch(
                "noticias.telegram_envio.noticias_entregadas", return_value=[]
            ), mock.patch(
                "fuentes.urllib.request.urlopen",
                return_value=RespuestaConCabeceras(RSS, etag='"v1"'),
            ), mock.patch("noticias.time.time", return_value=ahora):
                codigo = noticias.main()

            self.assertEqual(codigo, 1)
            self.assertFalse(os.path.exists(ruta_cache))

    def test_no_cachea_fuente_si_quedan_noticias_pendientes_por_tope_de_categoria(self):
        import historial

        rss_tres = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<rss version="2.0"><channel><title>Sorpresa</title>'
            b"<item><title>N1</title><link>https://example.com/1</link>"
            b"<pubDate>Tue, 08 Dec 2026 11:00:00 GMT</pubDate></item>"
            b"<item><title>N2</title><link>https://example.com/2</link>"
            b"<pubDate>Tue, 08 Dec 2026 10:00:00 GMT</pubDate></item>"
            b"<item><title>N3</title><link>https://example.com/3</link>"
            b"<pubDate>Tue, 08 Dec 2026 09:00:00 GMT</pubDate></item>"
            b"</channel></rss>"
        )
        categorias = {
            "sorpresa": {
                "titulo": "Sorpresa",
                "max": 2,
                "fuentes": [
                    {
                        "nombre": "Blog",
                        "url": "https://blog.example.com/feed",
                        "idioma": "es",
                        "tipo": "actualidad",
                    }
                ],
            }
        }
        cache = cache_feeds.nueva()
        reg = {"version": 1, "noticias": []}
        ahora = time.mktime((2026, 12, 8, 12, 0, 0, 0, 0, 0))

        # 1ª ejecución: salen 2 de 3 -> queda 1 pendiente -> NO guarda ETag.
        with mock.patch(
            "fuentes.urllib.request.urlopen",
            return_value=RespuestaConCabeceras(rss_tres, etag='"v1"'),
        ), mock.patch("noticias.time.time", return_value=ahora):
            r1 = noticias.construir_radar(
                categorias, 7, 3, 8, reg, usar_temas=False, cache_http=cache
            )
        self.assertEqual([n["titulo"] for n in r1["categorias"][0]["noticias"]], ["N1", "N2"])
        self.assertEqual(cache_feeds.obtener(cache, "https://blog.example.com/feed"), (None, None))
        for n in r1["categorias"][0]["noticias"]:
            historial.registrar(reg, n)

        # 2ª ejecución: re-lee el feed (sin If-None-Match), entrega N3 y AHORA sí guarda ETag.
        with mock.patch(
            "fuentes.urllib.request.urlopen",
            return_value=RespuestaConCabeceras(rss_tres, etag='"v1"'),
        ), mock.patch("noticias.time.time", return_value=ahora):
            r2 = noticias.construir_radar(
                categorias, 7, 3, 8, reg, usar_temas=False, cache_http=cache
            )
        self.assertEqual([n["titulo"] for n in r2["categorias"][0]["noticias"]], ["N3"])
        self.assertEqual(cache_feeds.obtener(cache, "https://blog.example.com/feed"), ('"v1"', None))


if __name__ == "__main__":
    unittest.main()
