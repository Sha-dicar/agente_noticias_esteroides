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
            )

        titulos = [noticia["titulo"] for noticia in resultado["noticias"]]
        self.assertEqual(len(titulos), 3)
        self.assertNotIn("Lidl agota su freidora", titulos)
        self.assertEqual(resultado["contenido"], 1)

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

        self.assertEqual(len(resultado["noticias"]), 1)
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


GUIAS_REALES = (
    "Cómo conseguir dinero rápido durante el Capítulo 1 en GTA 6",
    "Cómo conseguir gratis el mapa de GTA 6 para colgarlo en tu habitación",
    "Dónde está el cachalote gigante de GTA 6: localización del animal más "
    "grande del juego",
    "Cómo encontrar al Kraken en GTA 6: localización de uno de los mejores "
    "easter eggs",
    "Cómo funciona la relación de amor entre Jason y Lucía en GTA 6",
    "Todos los logros y trofeos de GTA 6 - lista completa en PlayStation 5",
)
OFERTAS_REALES = (
    "Los mejores videojuegos rebajados en el Black Friday de Amazon",
    "9 juegos de PS5 y PS4 en oferta por menos de 9,99 euros que no son "
    "grandes AAA",
    "GAME da la bienvenida a sus ofertas Black Friday con hasta un 60% de "
    "descuento en juegos",
)
INDUSTRIA_REAL = (
    "Ubisoft despide a 166 empleados en sus estudios de Quebec y Montreal",
    "Take-Two despide a un tercio de la plantilla de Firaxis",
    "Bandai Namco anuncia el cierre del estudio Reflector Entertainment",
    "Todos los anuncios del Nintendo Indie World Showcase de octubre de 2026",
    "Ventas España: The Legend of Zelda: Ocarina of Time Remake vende más de "
    "110.000 copias físicas en su estreno",
    "El creador de Deus Ex critica duramente el caro desarrollo de Grand "
    "Theft Auto VI",
    "PlayStation 5 supera los 100 millones de unidades distribuidas",
)


def motivo_videojuegos(titulo, categoria="videojuegos"):
    return noticias.motivo_descarte_contenido(
        crear_noticia(titulo, "https://example.com/noticia", categoria)
    )


class TestFiltrosVideojuegos(unittest.TestCase):
    def test_las_guias_reales_se_descartan(self):
        for titulo in GUIAS_REALES:
            with self.subTest(titulo=titulo):
                self.assertEqual(motivo_videojuegos(titulo), "guia")

    def test_las_ofertas_reales_se_descartan(self):
        for titulo in OFERTAS_REALES:
            with self.subTest(titulo=titulo):
                self.assertEqual(motivo_videojuegos(titulo), "oferta")

    def test_las_noticias_de_industria_se_mantienen(self):
        for titulo in INDUSTRIA_REAL:
            with self.subTest(titulo=titulo):
                self.assertIsNone(motivo_videojuegos(titulo))

    def test_la_guia_solo_cuenta_al_principio_del_titulo(self):
        self.assertIsNone(
            motivo_videojuegos("Rockstar explica cómo creó el mapa de GTA 6")
        )
        self.assertEqual(
            motivo_videojuegos("  cómo conseguir el coche secreto"), "guia"
        )

    def test_variantes_de_guia(self):
        for titulo in (
            "Como subir de nivel rápido",
            "Donde encontrar todas las armas",
            "Guía completa de Elden Ring",
            "Guia de jefes",
            "Truco para dinero infinito",
            "Trucos de GTA 6",
            "Todas las coleccionables de Astro Bot",
            "Todos los secretos del mapa",
        ):
            with self.subTest(titulo=titulo):
                self.assertEqual(motivo_videojuegos(titulo), "guia")

    def test_palabras_parecidas_no_son_guia(self):
        for titulo in (
            "Comodoro anuncia un juego retro",
            "Guiado por la IA, Ubisoft cambia su estrategia",
            "Todos los empleados de BioWare, afectados por el cierre",
        ):
            with self.subTest(titulo=titulo):
                self.assertIsNone(motivo_videojuegos(titulo))

    def test_variantes_de_oferta(self):
        for titulo in (
            "Elden Ring a precio mínimo histórico",
            "Descuentos de hasta el 80% en Steam",
            "Amazon rebaja la PlayStation 5 por el Prime Day",
            "Ya está en oferta el último Zelda",
        ):
            with self.subTest(titulo=titulo):
                self.assertEqual(motivo_videojuegos(titulo), "oferta")

    def test_por_menos_de_sin_euros_no_es_oferta(self):
        self.assertIsNone(
            motivo_videojuegos("Rockstar terminó el juego por menos de lo previsto")
        )

    def test_solo_se_aplica_en_la_categoria_videojuegos(self):
        for categoria in ("datos", "ia_programacion", "actualidad_finanzas", "futbol"):
            with self.subTest(categoria=categoria):
                self.assertIsNone(
                    motivo_videojuegos(GUIAS_REALES[0], categoria=categoria)
                )
                self.assertIsNone(
                    motivo_videojuegos(OFERTAS_REALES[1], categoria=categoria)
                )

    def test_los_filtros_anteriores_siguen_igual(self):
        self.assertEqual(
            noticias.motivo_descarte_contenido(
                crear_noticia(
                    "Quiz: ¿cuánto sabes de la Euroliga?",
                    "https://example.com/q",
                    "baloncesto",
                )
            ),
            "quiz",
        )

    def test_rebaja_o_descuento_a_secas_no_bastan(self):
        for titulo in (
            "La rebaja de PS5 Pro llega a España",
            "Sony anuncia un descuento para estudiantes",
        ):
            with self.subTest(titulo=titulo):
                self.assertIsNone(motivo_videojuegos(titulo))

    def test_en_el_radar_cuentan_como_contenido(self):
        noticias_feed = [
            crear_noticia_integracion(GUIAS_REALES[0], "https://example.com/1", "videojuegos"),
            crear_noticia_integracion(OFERTAS_REALES[0], "https://example.com/2", "videojuegos"),
            crear_noticia_integracion(INDUSTRIA_REAL[0], "https://example.com/3", "videojuegos"),
        ]
        fuente = {
            "nombre": "Fuente de prueba",
            "url": "https://example.com/feed",
            "tipo": "actualidad",
            "idioma": "es",
        }
        feed = SimpleNamespace(entries=[object() for _ in noticias_feed])

        with mock.patch(
            "noticias.fuentes.descargar_feed", return_value=(feed, None)
        ), mock.patch(
            "noticias.fuentes.normalizar_entrada", side_effect=noticias_feed
        ):
            resultado = noticias.procesar_fuente(
                fuente, "videojuegos", 30, 3, noticias.limpiar_descripcion, None
            )

        self.assertEqual(
            [n["titulo"] for n in resultado["noticias"]], [INDUSTRIA_REAL[0]]
        )
        self.assertEqual(resultado["contenido"], 2)


# Muestra fija de títulos reales (feeds de videojuegos y Google News del
# 2026-11-20). Si se cambian los filtros, estas listas indican qué debe seguir
# descartándose y qué debe mantenerse.
MUESTRA_GUIAS = (
    "Cómo activar la primera persona en GTA 6",
    "Cómo cambiar las millas, grados y libras a metros, centígrados y "
    "kilogramos en GTA 6",
    "Cómo conseguir Minecraft gratis en Nintendo Switch 2: requisitos y guía "
    "paso a paso",
    "Cómo estudiar animales en GTA VI: los 255 del registro y cuántos "
    "necesitas para el 100%",
    "Cómo guardar tu partida en GTA 6: esto es lo que necesitas saber",
    "Cómo hacer que GTA 6 vaya a 60 FPS en PS5 y Xbox Series",
    "Cómo jugar a GTA VI en primera persona: así puedes activar este 'modo "
    "secreto'",
    "Cómo convertirte en creador de contenido de Nintendo",
    "Dónde encontrar los mejores coches de GTA VI: puntos fijos, lista de "
    "Randy y destacados",
    "Dónde renovar PS Plus Essential al mejor precio: estas son las tiendas",
    "Guía Hollow Knight: Silksong: Trucos, consejos y secretos",
    "Guía de trofeos de GTA 6: cómo conseguirlos todos y desbloquear el "
    "platino",
    "Guía de retrocompatibilidad de Nintendo Switch 2: Qué pasa con tus "
    "juegos físicos",
    "Guía definitiva sobre GTA VI: trucos, códigos, misiones y el mapa "
    "completo",
)
MUESTRA_OFERTAS = (
    "Amazon adelanta el Black Friday 2026 con descuentos de hasta el 40% en "
    "videojuegos",
    "Amazon rebaja el precio de los lanzamientos más esperados de los "
    "próximos meses",
    "Aprovecha las ofertas Planeta de Descuentos en PS Store con sus nuevos "
    "precios mínimos",
    "Chollazo en Nintendo Switch 2 poco antes del Black Friday 2026",
    "Las 14 ofertas en la PlayStation Store, de Resident Evil a Persona a "
    "menos de 10 euros",
    "MediaMarkt rebaja el precio de Nintendo Switch 2 a lo loco",
    "Outlet de mandos DualSense en Amazon: rebajan varios colores en el "
    "Black Friday anticipado",
    "PlayStation Store rebaja el precio del juego mejor valorado de toda la "
    "tienda de PS5: llévate Dispatch a precio reducido",
    "PlayStation Store rompe el precio del mejor juego de la historia con un "
    "75 % de descuento",
    "PlayStation arranca sus Days of Play con descuentos en juegos, PS Plus "
    "y hasta 100 euros menos en PS VR2",
    "Seis años después, este RPG de acción sigue siendo un éxito: consigue "
    "su Ultimate Edition por menos de 40 euros",
    "Si estabas esperando para comprar la Nintendo Switch 2, esta oferta es "
    "la señal que necesitabas",
    "Va a volar: MediaMarkt rebaja el precio de PS5 Pro a un precio nunca "
    "antes visto",
)
MUESTRA_SE_MANTIENEN = (
    "Cómo Nintendo forjó el ADN visual de toda una generación de videojuegos",
    "Sony rebaja el precio de la PS3 a 299 euros y anuncia una versión más "
    "pequeña",
    "Nintendo rebaja el precio mayorista de Switch 2 en Japón para fomentar "
    "las ventas en tiendas físicas",
    "Nintendo rebaja el precio de los juegos digitales de la Switch 2",
    "Sony decidió una importante rebaja en el precio de la PlayStation 2",
    "Xbox rebaja el precio del Game Pass Ultimate en 7 dólares tras subida "
    "de precios de octubre",
    "Microsoft anuncia los juegos de Game Pass para la primera mitad del mes "
    "de noviembre",
    "Anunciados los juegos de la segunda mitad de noviembre en Xbox Game Pass",
    "PS Plus ofrece descuentos del 50% en las suscripciones para los "
    "usuarios que cancelan en señal de protesta",
    "PlayStation Plus ofrece descuentos a ciertos usuarios para intentar "
    "frenar la sangría de las cancelaciones",
    "Kojima Productions confirma que la saga Death Stranding ha superado los "
    "28 millones de jugadores",
    "Ubisoft despide a 166 empleados en sus estudios de Quebec y Montreal",
    "Bandai Namco anuncia el cierre del estudio Reflector Entertainment",
)


class TestMuestraRealVideojuegos(unittest.TestCase):
    def test_guias_de_la_muestra(self):
        for titulo in MUESTRA_GUIAS:
            with self.subTest(titulo=titulo):
                self.assertEqual(motivo_videojuegos(titulo), "guia")

    def test_ofertas_de_la_muestra(self):
        for titulo in MUESTRA_OFERTAS:
            with self.subTest(titulo=titulo):
                self.assertEqual(motivo_videojuegos(titulo), "oferta")

    def test_noticias_de_la_muestra_que_se_mantienen(self):
        for titulo in MUESTRA_SE_MANTIENEN:
            with self.subTest(titulo=titulo):
                self.assertIsNone(motivo_videojuegos(titulo))

    def test_como_o_donde_con_nombre_propio_no_es_guia(self):
        for titulo in (
            "Cómo Ubisoft perdió el rumbo con sus juegos de mundo abierto",
            "Cómo GTA 6 ha cambiado la industria",
            "Dónde Nintendo fabricará la Switch 2 tras los aranceles",
        ):
            with self.subTest(titulo=titulo):
                self.assertIsNone(motivo_videojuegos(titulo))

    def test_game_pass_no_es_la_tienda_game(self):
        self.assertIsNone(
            motivo_videojuegos("Xbox anuncia un descuento en Game Pass")
        )
        self.assertEqual(
            motivo_videojuegos("GAME rebaja sus consolas este fin de semana"),
            "oferta",
        )

    def test_la_tienda_puede_ir_antes_o_despues(self):
        self.assertEqual(
            motivo_videojuegos("Descuentos en juegos de Switch en la eShop"),
            "oferta",
        )
        self.assertEqual(
            motivo_videojuegos("Steam rebaja cientos de juegos indie"),
            "oferta",
        )

    def test_menos_de_sin_euros_no_es_oferta(self):
        self.assertIsNone(
            motivo_videojuegos("GTA 6 se terminó en menos de 10 años")
        )

    # Limitaciones conocidas: se documentan para que se note si cambian.
    def test_limitacion_noticias_de_industria_con_palabras_de_oferta(self):
        for titulo in (
            "Sony ofrece hasta 50% de descuento en suscripciones de "
            "PlayStation Plus a jugadores que cancelan su membresía",
            "PlayStation realiza ofertas selectivas para frenar las "
            "cancelaciones en los planes PS Plus Extra y Premium",
            "¿Sony te quitará los exclusivos que compraste con casi 100% de "
            "descuento?",
        ):
            with self.subTest(titulo=titulo):
                self.assertEqual(motivo_videojuegos(titulo), "oferta")

    def test_limitacion_promocion_sin_palabras_de_chollo(self):
        self.assertIsNone(
            motivo_videojuegos(
                "Promoción exclusiva de Nintendo Switch 2 en internet: cómo "
                "aprovechar la rebaja"
            )
        )


if __name__ == "__main__":
    unittest.main()


class TestFiltroPasatiempos(unittest.TestCase):
    """El Wordle y sus soluciones diarias se descartan en cualquier categoría."""

    def motivo(self, titulo, categoria="videojuegos"):
        noticia = crear_noticia(titulo, "https://example.com/n", categoria)
        return noticias.motivo_descarte_contenido(noticia)

    def test_wordle_real_de_hobbyconsolas(self):
        # Título real de HobbyConsolas (25 nov 2026).
        titulo = (
            "Wordle español y tildes: Solución para hoy 25 de noviembre "
            "de 2026"
        )
        self.assertEqual(self.motivo(titulo), "pasatiempo")

    def test_variantes_de_pasatiempo(self):
        titulos = [
            "Wordle en español hoy: pistas y respuesta",
            "WORDLE 1620: la palabra de hoy",
            "La palabra del día: solución del miércoles",
            "Soluciones de hoy del crucigrama",
        ]
        for titulo in titulos:
            with self.subTest(titulo=titulo):
                self.assertEqual(self.motivo(titulo), "pasatiempo")

    def test_se_aplica_en_cualquier_categoria(self):
        titulo = "Wordle en español: solución de hoy"
        for categoria in ("futbol", "actualidad_finanzas", "ia_programacion"):
            with self.subTest(categoria=categoria):
                self.assertEqual(self.motivo(titulo, categoria), "pasatiempo")

    def test_noticias_reales_parecidas_se_mantienen(self):
        # Títulos reales que comparten palabras con los pasatiempos.
        titulos = [
            "How Grupo Boticário uses AI to strengthen human connections",
            "From the Hugging Face Hub to robot hardware with Strands Agents",
            '"La violencia de hoy no es producto del acuerdo de paz"',
            "La solución de Valve para la Steam Machine llegará en 2027",
        ]
        for titulo in titulos:
            with self.subTest(titulo=titulo):
                self.assertIsNone(self.motivo(titulo, "actualidad_finanzas"))


class TestFiltrosDirectosYOfertasIndustria(unittest.TestCase):
    def test_descarta_directos_en_deportes_y_actualidad(self):
        casos = (
            ("Real Madrid - Barcelona, en directo: resultado y goles", "futbol"),
            ("Minuto a minuto del Madrid en Euroliga", "baloncesto"),
            ("Directo: sesión del Ibex 35 hoy", "actualidad_finanzas"),
            ("Premier League live blog: deadline day", "futbol"),
        )
        for titulo, categoria in casos:
            with self.subTest(titulo=titulo):
                self.assertEqual(
                    noticias.motivo_descarte_contenido(
                        crear_noticia(titulo, "https://example.com/n", categoria)
                    ),
                    "directo",
                )

    def test_no_descarta_directos_en_otras_categorias_ni_palabras_normales(self):
        self.assertIsNone(
            noticias.motivo_descarte_contenido(
                crear_noticia(
                    "Evento en directo de OpenAI para desarrolladores",
                    "https://example.com/n",
                    "ia_programacion",
                )
            )
        )
        self.assertIsNone(
            noticias.motivo_descarte_contenido(
                crear_noticia(
                    "El Real Madrid apunta directo a la final",
                    "https://example.com/n",
                    "futbol",
                )
            )
        )

    def test_ofertas_de_compra_o_empleo_en_videojuegos_se_mantienen(self):
        for titulo in (
            "Tencent lanza una oferta de compra por el estudio británico",
            "Una oferta de empleo en Naughty Dog revela su próximo proyecto",
            "Oferta pública de adquisición sobre Bandai Namco",
        ):
            with self.subTest(titulo=titulo):
                self.assertIsNone(motivo_videojuegos(titulo))

    def test_guia_no_cruza_letras_de_como_y_donde(self):
        self.assertIsNone(motivo_videojuegos("Cónde anuncia su nuevo juego"))
        self.assertIsNone(motivo_videojuegos("Dómo se presenta en el Summer Game Fest"))
