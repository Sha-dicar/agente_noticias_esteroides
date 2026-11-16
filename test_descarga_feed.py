"""Pruebas del límite de tamaño de fuentes.descargar_feed, con mocks y sin red."""

import gzip
import unittest
from unittest import mock

import fuentes


RSS = (
    b'<?xml version="1.0" encoding="UTF-8"?>'
    b'<rss version="2.0"><channel><title>Prueba</title>'
    b"<item><title>Noticia</title><link>https://example.com/n</link></item>"
    b"</channel></rss>"
)
LIMITE = fuentes.LIMITE_BYTES_FEED


class RespuestaFalsa:
    """Respuesta de urlopen que respeta el tamaño pedido a read()."""

    def __init__(self, datos):
        self._datos = datos
        self.pedidos = []

    def __enter__(self):
        return self

    def __exit__(self, *argumentos):
        return False

    def read(self, tamano=None):
        self.pedidos.append(tamano)
        if tamano is None:
            return self._datos
        return self._datos[:tamano]


def descargar(datos):
    respuesta = RespuestaFalsa(datos)
    with mock.patch(
        "fuentes.urllib.request.urlopen", return_value=respuesta
    ):
        resultado = fuentes.descargar_feed("https://example.com/feed")
    return resultado, respuesta


class TestLimiteDeLectura(unittest.TestCase):
    def test_el_limite_es_de_5_mb(self):
        self.assertEqual(LIMITE, 5 * 1024 * 1024)

    def test_feed_normal_se_descarga(self):
        (feed, motivo), _ = descargar(RSS)

        self.assertIsNone(motivo)
        self.assertEqual(len(feed.entries), 1)

    def test_lee_con_tope_y_nunca_sin_argumento(self):
        _, respuesta = descargar(RSS)

        self.assertEqual(respuesta.pedidos, [LIMITE + 1])

    def test_respuesta_mayor_que_el_limite_se_rechaza(self):
        (feed, motivo), respuesta = descargar(RSS + b" " * (LIMITE + 1000))

        self.assertIsNone(feed)
        self.assertIn("supera el límite de 5 MB", motivo)
        self.assertEqual(respuesta.pedidos, [LIMITE + 1])

    def test_respuesta_de_exactamente_el_limite_se_acepta(self):
        relleno = b" " * (LIMITE - len(RSS))
        datos = RSS + relleno
        self.assertEqual(len(datos), LIMITE)

        (feed, motivo), _ = descargar(datos)

        self.assertIsNone(motivo)
        self.assertEqual(len(feed.entries), 1)

    def test_un_byte_por_encima_del_limite_se_rechaza(self):
        datos = RSS + b" " * (LIMITE - len(RSS) + 1)
        self.assertEqual(len(datos), LIMITE + 1)

        (feed, motivo), _ = descargar(datos)

        self.assertIsNone(feed)
        self.assertIn("supera el límite", motivo)


class TestLimiteDeGzip(unittest.TestCase):
    def test_gzip_pequeno_se_acepta(self):
        (feed, motivo), _ = descargar(gzip.compress(RSS))

        self.assertIsNone(motivo)
        self.assertEqual(len(feed.entries), 1)

    def test_gzip_que_se_expande_por_encima_del_limite_se_rechaza(self):
        comprimido = gzip.compress(RSS + b" " * (LIMITE + 100))
        # Es pequeño comprimido, así que pasa la primera comprobación.
        self.assertLess(len(comprimido), LIMITE)

        (feed, motivo), _ = descargar(comprimido)

        self.assertIsNone(feed)
        self.assertIn("descomprimida supera el límite de 5 MB", motivo)

    def test_gzip_incompleto_da_error_de_descompresion(self):
        comprimido = gzip.compress(RSS)[:-10]

        (feed, motivo), _ = descargar(comprimido)

        self.assertIsNone(feed)
        self.assertIn("No se pudo descomprimir", motivo)

    def test_gzip_corrupto_da_error_de_descompresion(self):
        (feed, motivo), _ = descargar(b"\x1f\x8b" + b"no es gzip")

        self.assertIsNone(feed)
        self.assertIn("No se pudo descomprimir", motivo)


class TestIntegracionConElRadar(unittest.TestCase):
    def test_procesar_fuente_cuenta_el_fallo_sin_lanzar_excepcion(self):
        respuesta = RespuestaFalsa(RSS + b" " * (LIMITE + 10))
        fuente = {
            "nombre": "Feed enorme",
            "url": "https://example.com/feed",
            "idioma": "es",
            "tipo": "actualidad",
        }

        import noticias

        with mock.patch(
            "fuentes.urllib.request.urlopen", return_value=respuesta
        ):
            resultado = noticias.procesar_fuente(
                fuente, "cat", 7, 3, noticias.limpiar_descripcion, None
            )

        self.assertEqual(resultado["noticias"], [])
        self.assertIn("supera el límite de 5 MB", resultado["motivo"])
        self.assertIsNone(resultado["dormida"])


if __name__ == "__main__":
    unittest.main()
