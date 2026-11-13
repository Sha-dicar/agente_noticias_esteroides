"""Pruebas del diagnóstico de contenido."""

import io
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest import mock

import diagnostico_contenido as diagnostico
import fuentes


class TestDescripcionesDiagnostico(unittest.TestCase):
    def test_usa_todos_los_content_y_no_solo_el_primero(self):
        entrada = {
            "title": "Titular",
            "summary": "Resumen breve.",
            "content": [
                {"value": "<p>Parte corta.</p>"},
                {"value": "<p>Parte larga con información detallada.</p>"},
            ],
        }

        datos = diagnostico.analizar_descripcion(entrada, "Fuente")
        actual = diagnostico.descripcion_actual(entrada, "Titular", "Fuente")

        self.assertEqual(datos["content_piezas"], 2)
        self.assertTrue(datos["content_multiple"])
        self.assertIn("Parte larga", actual)
        self.assertEqual(datos["actual"], len(actual))
        self.assertGreater(datos["actual"], len("Parte corta."))

    def test_limpia_html_entidades_titulo_y_duplicados(self):
        entrada = {
            "title": "Titular",
            "summary": "<p>Titular</p><p>Texto &amp; m&aacute;s.</p>",
            "content": [
                {"value": "<p>Texto &amp; m&aacute;s.</p>"},
                {"value": "<p>Texto &amp; m&aacute;s.</p>"},
            ],
        }

        actual = diagnostico.descripcion_actual(entrada, "Titular", "Fuente")

        self.assertEqual(actual, "Texto & más.")


class TestImagenesDiagnostico(unittest.TestCase):
    def test_extraccion_coincide_con_la_del_radar(self):
        entrada = {
            "media_thumbnail": [{"url": " https://example.com/thumb.jpg "}],
            "media_content": [
                {"url": "https://example.com/media.jpg", "type": "image/jpeg"}
            ],
            "enclosures": [
                {"href": "https://example.com/enclosure.jpg", "type": "image/png"}
            ],
            "summary": (
                '<p><img src="https://example.com/html.jpg"></p>'
                '<img src="https://example.com/thumb.jpg">'
            ),
        }

        self.assertEqual(
            diagnostico.imagenes_extraidas(entrada),
            fuentes.extraer_imagenes(entrada),
        )

    def test_medium_imagen_sin_type_no_cuenta(self):
        entrada = {
            "media_content": [
                {"url": "https://example.com/media.jpg", "medium": "image"}
            ]
        }

        self.assertEqual(diagnostico.imagenes_extraidas(entrada), [])
        self.assertEqual(fuentes.extraer_imagenes(entrada), [])

    def test_ejemplo_respeta_prioridad_del_radar(self):
        entrada = {
            "media_thumbnail": [{"url": "https://example.com/thumb.jpg"}],
            "media_content": [
                {"url": "https://example.com/media.jpg", "type": "image/jpeg"}
            ],
        }

        resultado = diagnostico.analizar_entrada(entrada, "Fuente")

        self.assertEqual(resultado["ejemplo"], "https://example.com/thumb.jpg")

    def test_urls_invalidas_se_descartan_igual_que_en_el_radar(self):
        urls = (
            "https://sub.localhost/imagen.jpg",
            "https://example.com/a\\b.jpg",
            "https://example.com/imagen con espacios.jpg",
            "http://example.com/imagen.jpg",
        )

        for url in urls:
            with self.subTest(url=url):
                self.assertFalse(diagnostico.url_https_valida(url))


class TestSalidaDiagnostico(unittest.TestCase):
    def test_fuente_correcta_muestra_las_nuevas_longitudes(self):
        feed = SimpleNamespace(
            entries=[
                {
                    "title": "Titular",
                    "summary": "<p>Resumen.</p>",
                    "content": [{"value": "<p>Texto más largo.</p>"}],
                }
            ]
        )
        fuente = {"nombre": "Fuente", "url": "https://example.com/feed"}

        with mock.patch.object(
            diagnostico.fuentes, "descargar_feed", return_value=(feed, None)
        ):
            resultado = diagnostico.analizar_fuente("datos", "Datos", fuente)

        self.assertIn("actual", resultado["longitudes"])
        self.assertIn("simples", resultado["longitudes"])
        self.assertNotIn("todos", resultado["longitudes"])

        salida = io.StringIO()
        with redirect_stdout(salida):
            diagnostico.mostrar_fuente(resultado)

        texto = salida.getvalue()
        self.assertIn("solo summary/description", texto)
        self.assertIn("referencia con párrafos", texto)
        self.assertIn("Descripciones: vacías", texto)
        self.assertIn("<160", texto)

    def test_cuenta_vacias_y_descripciones_cortas(self):
        feed = SimpleNamespace(
            entries=[
                {"title": "Vacía"},
                {"title": "Corta", "summary": "Corto."},
                {"title": "Media", "summary": "x" * 100},
                {"title": "Larga", "summary": "x" * 250},
            ]
        )
        fuente = {"nombre": "Fuente", "url": "https://example.com/feed"}

        with mock.patch.object(
            diagnostico.fuentes,
            "descargar_feed",
            return_value=(feed, None),
        ):
            resultado = diagnostico.analizar_fuente(
                "datos", "Datos", fuente
            )

        self.assertEqual(
            resultado["cortas"],
            {"vacias": 1, "bajo80": 2, "bajo160": 3, "bajo200": 3},
        )


class TestAvisosDiagnostico(unittest.TestCase):
    def test_fallo_conserva_categoria_fuente_y_motivo(self):
        fallo = diagnostico.resultado_fallo(
            "datos",
            "Datos",
            {"nombre": "SQLBI", "url": "https://example.com/feed"},
            "HTTP 500",
        )

        self.assertEqual(fallo["categoria"], "datos")
        self.assertEqual(fallo["fuente"], "SQLBI")
        self.assertEqual(fallo["motivo"], "HTTP 500")

        salida = io.StringIO()
        with redirect_stdout(salida):
            diagnostico.mostrar_fuente(fallo)

        texto = salida.getvalue()
        self.assertIn("[datos] SQLBI", texto)
        self.assertIn("FALLO: HTTP 500", texto)


if __name__ == "__main__":
    unittest.main()
