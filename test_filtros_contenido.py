"""Pruebas de los filtros editoriales de contenido del radar."""

import io
import time
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest import mock

import noticias


def crear_noticia(
    titulo,
    enlace,
    categoria="actualidad_finanzas",
    descripcion="",
):
    """Crea una noticia mínima para probar los filtros puros."""
    return {
        "titulo": titulo,
        "enlace": enlace,
        "categoria": categoria,
        "descripcion": descripcion,
    }


def crear_noticia_integracion(titulo, enlace, categoria="actualidad_finanzas"):
    """Crea una noticia normalizada como la que devuelve fuentes.py."""
    ahora = time.gmtime()
    return {
        "titulo": titulo,
        "enlace": enlace,
        "fuente": "Fuente de prueba",
        "categoria": categoria,
        "fecha": int(time.time()),
        "descripcion": "",
        "imagen": None,
        "tipo": "actualidad",
        "idioma": "es",
        "published_parsed": ahora,
        "updated_parsed": None,
    }


class TestMotivoDescarteContenido(unittest.TestCase):
    def test_descarta_comentario_hn_de_simon_willison(self):
        noticia = crear_noticia(
            "The Web Is More Than Enough, by Paul Ford",
            "https://simonwillison.net/2026/Nov/9/hn-50421091/",
            categoria="ia_programacion",
        )

        self.assertEqual(
            noticias.motivo_descarte_contenido(noticia),
            "hacker_news",
        )

    def test_mantiene_articulo_normal_de_simon_willison(self):
        noticia = crear_noticia(
            "Hide your slop PR descriptions",
            "https://simonwillison.net/2026/Nov/9/details-summary/",
            categoria="ia_programacion",
        )

        self.assertIsNone(noticias.motivo_descarte_contenido(noticia))

    def test_no_descarta_solo_por_mencionar_hacker_news(self):
        noticia = crear_noticia(
            "Why Hacker News still matters",
            "https://example.com/articulo-sobre-hacker-news",
            categoria="ia_programacion",
            descripcion="Un análisis sobre Hacker News y sus comunidades.",
        )

        self.assertIsNone(noticias.motivo_descarte_contenido(noticia))

    def test_descarta_seleccion_de_xataka(self):
        noticia = crear_noticia(
            "Lidl está agotando la freidora de aire Moulinex",
            "https://www.xataka.com/seleccion/lidl-esta-agotando-freidora-aire",
        )

        self.assertEqual(
            noticias.motivo_descarte_contenido(noticia),
            "comercial",
        )

    def test_mantiene_noticia_tecnologica_de_xataka_con_precio(self):
        noticia = crear_noticia(
            "El nuevo portátil cuesta 999 euros y llega con más autonomía",
            "https://www.xataka.com/tecnologia/nuevo-portatil-999-euros",
        )

        self.assertIsNone(noticias.motivo_descarte_contenido(noticia))

    def test_descarta_promociones_de_marca(self):
        noticia = crear_noticia(
            "Los mejores chollos del día en Amazon",
            "https://www.marca.com/regalos-promociones/2025/04/03/67ee405346.html",
            categoria="futbol",
        )

        self.assertEqual(
            noticias.motivo_descarte_contenido(noticia),
            "comercial",
        )

    def test_mantiene_rumor_de_fichajes_de_marca(self):
        noticia = crear_noticia(
            "El Real Madrid prepara una oferta por un centrocampista",
            "https://www.marca.com/futbol/real-madrid/2026/11/09/rumor.html",
            categoria="futbol",
        )

        self.assertIsNone(noticias.motivo_descarte_contenido(noticia))

    def test_descarta_promocion_de_gigantes_por_url(self):
        noticia = crear_noticia(
            "Una promoción especial",
            "https://www.gigantes.com/nba/la-nba-de-los-70-gratis-suscripcion-papel/",
            categoria="baloncesto",
        )

        self.assertEqual(
            noticias.motivo_descarte_contenido(noticia),
            "comercial",
        )

    def test_descarta_promocion_de_gigantes_por_titulo_especifico(self):
        noticia = crear_noticia(
            "GRATIS el libro de la NBA con tu suscripción",
            "https://www.gigantes.com/nba/noticia-normal/",
            categoria="baloncesto",
        )

        self.assertEqual(
            noticias.motivo_descarte_contenido(noticia),
            "comercial",
        )

    def test_mantiene_noticia_legitima_sobre_suscripcion_gratuita(self):
        noticia = crear_noticia(
            "Gigantes ofrece suscripción gratuita para estudiantes",
            "https://www.gigantes.com/liga-endesa/suscripcion-estudiantes/",
            categoria="baloncesto",
        )

        self.assertIsNone(noticias.motivo_descarte_contenido(noticia))

    def test_mantiene_podcast_de_gigantes(self):
        noticia = crear_noticia(
            "Zona de Gigantes: análisis de la Jornada 7",
            "https://www.gigantes.com/liga-endesa/zona-gigantes-jornada-7/",
            categoria="baloncesto",
        )

        self.assertIsNone(noticias.motivo_descarte_contenido(noticia))

    def test_descarta_quiz_de_bbc_sport(self):
        noticia = crear_noticia(
            "Who am I? Plus today's other quizzes",
            "https://www.bbc.co.uk/sport/football/articles/c6ly0w4n7d91o",
            categoria="futbol",
            descripcion="Test your ball knowledge.",
        )

        self.assertEqual(
            noticias.motivo_descarte_contenido(noticia),
            "quiz",
        )

    def test_descarta_trivia_de_baloncesto(self):
        noticia = crear_noticia(
            "La trivia de la jornada",
            "https://example.com/baloncesto/trivia",
            categoria="baloncesto",
        )

        self.assertEqual(
            noticias.motivo_descarte_contenido(noticia),
            "quiz",
        )

    def test_no_descarta_quiz_en_otra_categoria(self):
        noticia = crear_noticia(
            "OpenAI lanza quizzes para estudiantes",
            "https://openai.com/index/quizzes-estudiantes",
            categoria="ia_programacion",
        )

        self.assertIsNone(noticias.motivo_descarte_contenido(noticia))

    def test_no_analiza_la_descripcion_para_quiz(self):
        noticia = crear_noticia(
            "Helping teens learn, plan, and shape the future of AI",
            "https://openai.com/index/teens-learn-and-plan",
            categoria="ia_programacion",
            descripcion="Incluye flashcards, quizzes y un consejo de IA para adolescentes.",
        )

        self.assertIsNone(noticias.motivo_descarte_contenido(noticia))

    def test_mantiene_ask_me_anything(self):
        noticia = crear_noticia(
            "Why are Manchester United fans wearing green and gold?",
            "https://www.bbc.co.uk/sport/football/articles/cwe8l8y2egk2o",
            categoria="futbol",
            descripcion="Our Ask Me Anything team explain why.",
        )

        self.assertIsNone(noticias.motivo_descarte_contenido(noticia))

    def test_mantiene_noticia_tecnologica_con_precio_y_compra(self):
        noticia = crear_noticia(
            "Apple’s $50 Intelligence Usage Packs extend access to AI features",
            "https://www.theverge.com/tech/1030084/apple-intelligence-usage-packs",
        )

        self.assertIsNone(noticias.motivo_descarte_contenido(noticia))

    def test_mantiene_lanzamiento_en_marketplace(self):
        noticia = crear_noticia(
            "ChatGPT Enterprise now available in AWS Marketplace",
            "https://openai.com/index/chatgpt-enterprise-aws-marketplace",
            categoria="ia_programacion",
        )

        self.assertIsNone(noticias.motivo_descarte_contenido(noticia))

    def test_mantiene_noticia_economica_con_oferta_de_alquiler(self):
        noticia = crear_noticia(
            "Más de la mitad de la oferta de alquiler es de habitaciones",
            "https://elpais.com/economia/vivienda/2026-11-09/oferta-alquiler.html",
        )

        self.assertIsNone(noticias.motivo_descarte_contenido(noticia))

    def test_no_analiza_la_descripcion_para_contenido_comercial(self):
        noticia = crear_noticia(
            "Acesur y Dcoop ganan la puja por Deoleo",
            "https://www.expansion.com/empresas/2026/11/05/acesur-dcoop.html",
            descripcion="Los accionistas se decantan por la oferta española.",
        )

        self.assertIsNone(noticias.motivo_descarte_contenido(noticia))

    def test_mantiene_audio_de_bbc_sport(self):
        noticia = crear_noticia(
            "Listen to Monday Night Club",
            "https://www.bbc.co.uk/sounds/play/live:bbc_radio_five_live",
            categoria="futbol",
        )

        self.assertIsNone(noticias.motivo_descarte_contenido(noticia))

    def test_mantiene_video_de_bbc_sport(self):
        noticia = crear_noticia(
            "Every goal from the Women's Super League",
            "https://www.bbc.co.uk/sport/football/videos/cm4g1g3p2qngo",
            categoria="futbol",
        )

        self.assertIsNone(noticias.motivo_descarte_contenido(noticia))

    def test_mantiene_video_de_sky_sports(self):
        noticia = crear_noticia(
            "Manchester United 4-4 Aston Villa highlights",
            "https://www.skysports.com/watch/video/13609907/highlights",
            categoria="futbol",
        )

        self.assertIsNone(noticias.motivo_descarte_contenido(noticia))

    def test_mantiene_rumor_de_fichajes_de_bbc(self):
        noticia = crear_noticia(
            "Villa's Kamara on Chelsea watchlist - Monday's gossip",
            "https://www.bbc.co.uk/sport/football/articles/c8qlnqggwge0o",
            categoria="futbol",
            descripcion="Aston Villa midfielder Boubacar Kamara is on Chelsea's watchlist.",
        )

        self.assertIsNone(noticias.motivo_descarte_contenido(noticia))

    def test_mantiene_url_invalida(self):
        noticia = crear_noticia(
            "Noticia con enlace roto",
            "https://[url-invalida",
        )

        self.assertIsNone(noticias.motivo_descarte_contenido(noticia))

    def test_mantiene_noticia_sin_titulo(self):
        noticia = {
            "titulo": "",
            "enlace": "https://example.com/noticia",
            "categoria": "futbol",
        }

        self.assertIsNone(noticias.motivo_descarte_contenido(noticia))


class TestIntegracionFiltrosContenido(unittest.TestCase):
    def test_descarte_no_consume_el_limite_por_fuente(self):
        noticias_feed = [
            crear_noticia_integracion(
                "Lidl agota su freidora",
                "https://www.xataka.com/seleccion/lidl-freidora",
            ),
            crear_noticia_integracion(
                "Primera noticia válida",
                "https://example.com/primera",
            ),
            crear_noticia_integracion(
                "Segunda noticia válida",
                "https://example.com/segunda",
            ),
            crear_noticia_integracion(
                "Tercera noticia válida",
                "https://example.com/tercera",
            ),
        ]
        fuente = {
            "nombre": "Fuente de prueba",
            "url": "https://example.com/feed",
            "tipo": "actualidad",
            "idioma": "es",
        }
        feed = SimpleNamespace(entries=[object() for _ in noticias_feed])
        contadores = {"contenido": 0}

        with mock.patch(
            "noticias.fuentes.descargar_feed",
            return_value=(feed, None),
        ), mock.patch(
            "noticias.fuentes.normalizar_entrada",
            side_effect=noticias_feed,
        ):
            resultado = noticias.procesar_fuente(
                fuente,
                "actualidad_finanzas",
                30,
                3,
                noticias.limpiar_descripcion,
                None,
                contadores,
            )

        titulos = [noticia["titulo"] for noticia in resultado[0]]
        self.assertEqual(len(titulos), 3)
        self.assertNotIn("Lidl agota su freidora", titulos)
        self.assertEqual(contadores["contenido"], 1)

    def test_descarte_ocurre_antes_del_historial(self):
        noticias_feed = [
            crear_noticia_integracion(
                "Comentario de Hacker News",
                "https://simonwillison.net/2026/Nov/9/hn-50421091/",
                categoria="ia_programacion",
            ),
            crear_noticia_integracion(
                "Artículo normal",
                "https://example.com/articulo",
                categoria="ia_programacion",
            ),
        ]
        fuente = {
            "nombre": "Fuente de prueba",
            "url": "https://example.com/feed",
            "tipo": "actualidad",
            "idioma": "es",
        }
        feed = SimpleNamespace(entries=[object() for _ in noticias_feed])

        with mock.patch(
            "noticias.fuentes.descargar_feed",
            return_value=(feed, None),
        ), mock.patch(
            "noticias.fuentes.normalizar_entrada",
            side_effect=noticias_feed,
        ), mock.patch(
            "noticias.historial.esta_vista",
            return_value=False,
        ) as esta_vista:
            resultado = noticias.procesar_fuente(
                fuente,
                "ia_programacion",
                30,
                3,
                noticias.limpiar_descripcion,
                {"version": 1, "noticias": []},
            )

        self.assertEqual(len(resultado[0]), 1)
        self.assertEqual(esta_vista.call_count, 1)

    def test_mostrar_radar_informa_de_descartes_por_contenido(self):
        radar = {
            "categorias": [
                {
                    "id": "cat",
                    "titulo": "Categoría",
                    "noticias": [],
                    "omitidas": {
                        "sin_fecha": 0,
                        "excluidas": 0,
                        "duplicadas": 0,
                        "ya_vistas": 0,
                        "contenido": 2,
                    },
                }
            ],
            "resumen": {"fuentes_consultadas": 1, "con_error": 0},
            "avisos": [],
        }
        salida = io.StringIO()

        with redirect_stdout(salida):
            noticias.mostrar_radar(radar, 100)

        self.assertIn("2 descartadas por contenido", salida.getvalue())


if __name__ == "__main__":
    unittest.main()
