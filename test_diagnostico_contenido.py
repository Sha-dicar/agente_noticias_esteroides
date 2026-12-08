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

    def test_youtube_limpia_publicidad_inicial_igual_que_el_radar(self):
        entrada = {
            "title": "Cómo funciona DAX",
            "link": "https://www.youtube.com/watch?v=abc123",
            "summary": (
                "Usa el cupón PROMO en https://tienda.example.com\n\n"
                "En este vídeo explicamos cómo optimizar medidas DAX."
            ),
        }

        actual = diagnostico.descripcion_actual(entrada, "Cómo funciona DAX", "Canal")
        datos = diagnostico.analizar_descripcion(entrada, "Canal")

        self.assertEqual(
            actual, "En este vídeo explicamos cómo optimizar medidas DAX."
        )
        self.assertEqual(datos["actual"], len(actual))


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


MINIATURA_BBC = "https://ichef.bbci.co.uk/ace/standard/240/foto.jpg"
MINIATURA_MARCA = "https://e00-marca.uecdn.es/foto_150x0.jpg"
GRANDE = "https://example.com/grande-800x600.jpg"


class TestUnaSolaDefinicion(unittest.TestCase):
    def test_el_diagnostico_reutiliza_las_funciones_de_fuentes(self):
        self.assertIs(diagnostico.url_https_valida, fuentes.url_imagen_valida)
        self.assertIs(diagnostico.dimension_pequena, fuentes.dimension_pequena)
        self.assertIs(diagnostico.como_lista, fuentes.como_lista)
        self.assertIs(
            diagnostico.es_elemento_imagen, fuentes.es_elemento_imagen
        )
        self.assertIs(diagnostico.valores_contenido, fuentes.valores_contenido)
        self.assertIs(diagnostico.bloques_html, fuentes.bloques_html)
        self.assertIs(
            diagnostico.imagenes_extraidas, fuentes.extraer_imagenes
        )
        self.assertIs(
            diagnostico.imagenes_de_campos, fuentes.analizar_imagenes_campos
        )
        self.assertIs(
            diagnostico.imagenes_html, fuentes.analizar_imagenes_html
        )
        self.assertIs(
            diagnostico.analizar_html, fuentes.analizar_imagenes_bloques
        )

    def test_constantes_compartidas_con_fuentes(self):
        self.assertIs(diagnostico.ETIQUETAS_BLOQUE, fuentes.ETIQUETAS_BLOQUE)
        self.assertIs(
            diagnostico.ETIQUETAS_IGNORADAS, fuentes.ETIQUETAS_IGNORADAS
        )
        self.assertIs(diagnostico.RE_ESPACIOS, fuentes.RE_ESPACIOS)


class TestMiniaturasEnElDiagnostico(unittest.TestCase):
    def test_miniatura_del_feed_no_cuenta_como_imagen(self):
        entrada = {"media_thumbnail": [{"url": MINIATURA_BBC}]}

        resultado = diagnostico.analizar_entrada(entrada, "Fuente")

        self.assertEqual(resultado["clasificacion"], "sin_imagen")
        self.assertEqual(resultado["urls"], [])
        self.assertIsNone(resultado["ejemplo"])
        self.assertEqual(resultado["imagenes"]["miniaturas"], 1)
        self.assertEqual(resultado["imagenes"]["urls_invalidas"], 0)

    def test_miniatura_html_se_cuenta_aparte(self):
        entrada = {
            "summary": f'<img src="{MINIATURA_MARCA}"><img src="{GRANDE}">'
        }

        resultado = diagnostico.analizar_entrada(entrada, "Fuente")

        self.assertEqual(resultado["html"]["aceptadas"], [GRANDE])
        self.assertEqual(resultado["html"]["descartadas_miniatura"], 1)
        self.assertEqual(resultado["html"]["descartadas_tamano"], 0)
        self.assertEqual(resultado["html"]["descartadas_url"], 0)
        self.assertEqual(resultado["clasificacion"], "solo_html")

    def test_el_diagnostico_coincide_con_el_radar_con_miniaturas(self):
        entrada = {
            "media_thumbnail": [{"url": MINIATURA_BBC}],
            "summary": f'<img src="{MINIATURA_MARCA}"><img src="{GRANDE}">',
        }

        self.assertEqual(
            diagnostico.imagenes_extraidas(entrada),
            fuentes.extraer_imagenes(entrada),
        )
        self.assertEqual(diagnostico.imagenes_extraidas(entrada), [GRANDE])

    def test_el_resumen_de_la_fuente_suma_las_miniaturas(self):
        feed = SimpleNamespace(
            entries=[
                {"title": "Uno", "media_thumbnail": [{"url": MINIATURA_BBC}]},
                {
                    "title": "Dos",
                    "summary": f'<img src="{MINIATURA_MARCA}">',
                },
                {"title": "Tres", "media_thumbnail": [{"url": GRANDE}]},
            ]
        )
        fuente = {"nombre": "Fuente", "url": "https://example.com/feed"}

        with mock.patch.object(
            diagnostico.fuentes, "descargar_feed", return_value=(feed, None)
        ):
            resultado = diagnostico.analizar_fuente("datos", "Datos", fuente)

        self.assertEqual(resultado["imagenes"]["miniaturas"], 2)
        self.assertEqual(
            resultado["clasificacion"],
            {"feed": 1, "solo_html": 0, "sin_imagen": 2},
        )

        salida = io.StringIO()
        with redirect_stdout(salida):
            diagnostico.mostrar_fuente(resultado)

        self.assertIn("miniaturas por URL 2", salida.getvalue())
        self.assertIn(f"Ejemplo de imagen: {GRANDE}", salida.getvalue())

    def test_el_diagnostico_no_descarga_ni_guarda_imagenes(self):
        entrada = {"media_thumbnail": [{"url": GRANDE}]}

        with mock.patch(
            "urllib.request.urlopen",
            side_effect=AssertionError("No debe descargar nada."),
        ), mock.patch(
            "builtins.open",
            side_effect=AssertionError("No debe escribir archivos."),
        ):
            resultado = diagnostico.analizar_entrada(entrada, "Fuente")

        self.assertEqual(resultado["ejemplo"], GRANDE)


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
