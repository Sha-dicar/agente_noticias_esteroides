"""Pruebas de limpieza y selección de descripciones RSS."""

import unittest

import descripciones
import fuentes
import noticias


LIMPIAR = fuentes.limpiar_texto_con_parrafos


class TestLimpiezaHTML(unittest.TestCase):
    def test_conserva_parrafos(self):
        texto = "<p>Primer párrafo.</p><p>Segundo párrafo.</p>"

        self.assertEqual(
            LIMPIAR(texto),
            "Primer párrafo.\n\nSegundo párrafo.",
        )

    def test_conserva_salto_br(self):
        self.assertEqual(
            LIMPIAR("Línea uno<br>Línea dos"),
            "Línea uno\nLínea dos",
        )

    def test_conserva_bloques_separados(self):
        self.assertEqual(
            LIMPIAR("<div>Uno</div><div>Dos</div>"),
            "Uno\n\nDos",
        )

    def test_elimina_etiquetas_reales_y_conserva_texto(self):
        self.assertEqual(
            LIMPIAR("<p>Texto <b>negrita</b></p>"),
            "Texto negrita",
        )

    def test_ignora_script_style_y_comentarios(self):
        texto = (
            "<p>Visible</p>"
            "<script>oculto()</script>"
            "<style>.x{}</style>"
            "<!-- comentario -->"
        )

        self.assertEqual(LIMPIAR(texto), "Visible")

    def test_decodifica_entidades_una_sola_vez(self):
        self.assertEqual(
            LIMPIAR("<p>&amp; &lt;tres&gt; &nbsp; cuatro</p>"),
            "& <tres> cuatro",
        )

    def test_conserva_angulos_de_entidades_dobles(self):
        self.assertEqual(
            LIMPIAR("<p>&amp;lt;b&amp;gt;</p>"),
            "&lt;b&gt;",
        )

    def test_decodifica_nbsp_escapado_dos_veces(self):
        self.assertEqual(
            LIMPIAR("El joven talento&amp;nbsp;llegó al Real Madrid"),
            "El joven talento llegó al Real Madrid",
        )

    def test_decodifica_otras_entidades_dobles(self):
        self.assertEqual(
            LIMPIAR("<p>&amp;quot;Hola&amp;quot; &amp;aacute; &amp;#233;</p>"),
            '"Hola" á é',
        )

    def test_decodifica_entidades_numericas_hexadecimales_dobles(self):
        self.assertEqual(LIMPIAR("a&amp;#xE9;b"), "aéb")

    def test_segunda_pasada_conserva_lt_gt_y_amp(self):
        self.assertEqual(
            LIMPIAR("&amp;lt;b&amp;gt; &amp;amp; fin"),
            "&lt;b&gt; &amp; fin",
        )

    def test_triple_escape_solo_decodifica_una_pasada_extra(self):
        self.assertEqual(LIMPIAR("a&amp;amp;nbsp;b"), "a&amp;nbsp;b")

    def test_ampersand_suelto_no_se_altera(self):
        self.assertEqual(LIMPIAR("AT&T y Tom & Jerry"), "AT&T y Tom & Jerry")

    def test_nbsp_doble_conserva_parrafos(self):
        self.assertEqual(
            LIMPIAR("<p>Uno&amp;nbsp;dos</p><p>Tres</p>"),
            "Uno dos\n\nTres",
        )

    def test_conserva_etiqueta_escapada_como_texto(self):
        self.assertEqual(
            LIMPIAR("<p>Texto &lt;b&gt;literal&lt;/b&gt;</p>"),
            "Texto <b>literal</b>",
        )

    def test_normaliza_espacios_horizontales(self):
        self.assertEqual(
            LIMPIAR("<p>Uno   dos\t\ttres</p>"),
            "Uno dos tres",
        )

    def test_limita_lineas_en_blanco(self):
        self.assertEqual(
            LIMPIAR("<p>Uno</p><br><br><p>Dos</p>"),
            "Uno\n\nDos",
        )

    def test_texto_vacio_o_solo_etiquetas(self):
        for texto in ("", "   ", "<p> </p>", "<br>", "<!-- solo comentario -->"):
            with self.subTest(texto=texto):
                self.assertEqual(LIMPIAR(texto), "")

    def test_html_mal_formado_conserva_texto(self):
        self.assertEqual(
            LIMPIAR("<p>Uno <b>dos <p>Tres"),
            "Uno dos\n\nTres",
        )

    def test_texto_largo_no_se_recorta(self):
        texto = "a" * 5000

        self.assertEqual(LIMPIAR(texto), texto)


class TestSeleccionDescripcion(unittest.TestCase):
    def test_summary_y_description_iguales_no_se_duplican(self):
        entrada = {
            "summary": "<p>Mismo texto</p>",
            "description": "<div>Mismo texto</div>",
        }

        self.assertEqual(
            fuentes.descripcion_mas_larga(entrada, LIMPIAR),
            "Mismo texto",
        )

    def test_content_que_contiene_el_resumen_aporta_el_resto(self):
        entrada = {
            "summary": "<p>Resumen</p>",
            "content": [
                {"value": "<p>Resumen</p><p>Información adicional.</p>"},
            ],
        }

        self.assertEqual(
            fuentes.descripcion_mas_larga(entrada, LIMPIAR),
            "Resumen\n\nInformación adicional.",
        )

    def test_content_duplicado_no_se_concatena(self):
        entrada = {
            "summary": "<p>Resumen</p>",
            "content": [{"value": "<div>Resumen</div>"}],
        }

        self.assertEqual(
            fuentes.descripcion_mas_larga(entrada, LIMPIAR),
            "Resumen",
        )

    def test_no_concatena_varias_piezas_content(self):
        entrada = {
            "content": [
                {"value": "<p>Corto</p>"},
                {"value": "<p>Este texto es más largo.</p>"},
            ]
        }

        self.assertEqual(
            fuentes.descripcion_mas_larga(entrada, LIMPIAR),
            "Este texto es más largo.",
        )

    def test_content_puede_ser_un_diccionario(self):
        entrada = {"content": {"value": "<p>Texto único</p>"}}

        self.assertEqual(
            fuentes.descripcion_mas_larga(entrada, LIMPIAR),
            "Texto único",
        )

    def test_elimina_vacios_y_tipos_inesperados(self):
        entrada = {
            "summary": None,
            "description": 42,
            "content": [
                None,
                {"value": ""},
                {"value": 3},
                {"value": "<p>Texto válido</p>"},
            ],
        }

        self.assertEqual(
            fuentes.descripcion_mas_larga(entrada, LIMPIAR),
            "Texto válido",
        )

    def test_sin_candidatos_devuelve_vacio(self):
        self.assertEqual(fuentes.descripcion_mas_larga({}, LIMPIAR), "")

    def test_candidato_contenido_en_otro_mas_largo(self):
        entrada = {
            "summary": "<p>Hola</p>",
            "content": [{"value": "<p>Hola mundo</p>"}],
        }

        self.assertEqual(
            fuentes.descripcion_mas_larga(entrada, LIMPIAR),
            "Hola mundo",
        )

    def test_contenido_exige_limites_de_palabra(self):
        self.assertTrue(fuentes._esta_contenido("Hola", "Hola mundo"))
        self.assertTrue(fuentes._esta_contenido("Hola", "Hola, mundo"))
        self.assertFalse(fuentes._esta_contenido("Hola", "Alhola"))
        # La primera aparición no vale, pero la segunda sí.
        self.assertTrue(fuentes._esta_contenido("sol", "girasol y sol"))
        self.assertFalse(fuentes._esta_contenido("sol", "sol_1 y soles"))
        self.assertTrue(fuentes._esta_contenido("a.b(", "x a.b( y"))

    def test_no_concatena_campos_distintos(self):
        entrada = {
            "summary": "<p>Uno</p>",
            "description": "<p>Dos y tres</p>",
        }

        resultado = fuentes.descripcion_mas_larga(entrada, LIMPIAR)

        self.assertEqual(resultado, "Dos y tres")
        self.assertNotIn("Uno", resultado)


class TestFallbackDescripcion(unittest.TestCase):
    def test_combina_fragmentos_complementarios_cortos(self):
        entrada = {
            "summary": "<p>El banco central subió los tipos de interés.</p>",
            "content": [
                {"value": "<p>La medida encarece las hipotecas variables.</p>"}
            ],
        }

        resultado = fuentes.descripcion_para_noticia(
            entrada, LIMPIAR, "Titular"
        )

        self.assertIn("El banco central", resultado)
        self.assertIn("La medida encarece", resultado)
        self.assertIn("\n\n", resultado)

    def test_no_combina_fragmento_insignificante(self):
        entrada = {
            "summary": "Corto",
            "content": [{"value": "<p>Este texto es más largo.</p>"}],
        }

        self.assertEqual(
            fuentes.descripcion_para_noticia(entrada, LIMPIAR, "Titular"),
            "Este texto es más largo.",
        )

    def test_mantiene_descripcion_larga_exacta(self):
        larga = "Contenido " * 30
        entrada = {
            "summary": "Resumen corto.",
            "content": [{"value": larga}],
        }

        self.assertEqual(
            fuentes.descripcion_para_noticia(entrada, LIMPIAR, "Titular"),
            LIMPIAR(larga),
        )

    def test_no_repite_el_titulo(self):
        entrada = {
            "title": "Titular",
            "summary": "<p>Titular</p>",
            "content": [
                {
                    "value": (
                        "<p>Texto complementario con información útil.</p>"
                    )
                }
            ],
        }

        resultado = fuentes.descripcion_para_noticia(
            entrada, LIMPIAR, "Titular"
        )

        self.assertNotIn("Titular", resultado)
        self.assertIn("Texto complementario", resultado)

    def test_no_repite_frases_entre_candidatos(self):
        entrada = {
            "summary": (
                "<p>La medida afecta a las hipotecas. El euríbor sube.</p>"
            ),
            "content": [
                {
                    "value": (
                        "<p>El euríbor sube. Los bancos revisan precios.</p>"
                    )
                }
            ],
        }

        resultado = fuentes.descripcion_para_noticia(
            entrada, LIMPIAR, "Titular"
        )

        self.assertEqual(resultado.count("El euríbor sube."), 1)
        self.assertIn("Los bancos revisan precios.", resultado)

    def test_no_usa_media_text_ni_metadatos(self):
        entrada = {
            "title": "Titular",
            "media_text": "Pie de foto con información que no es el resumen.",
            "author": "Autor",
            "tags": [{"term": "IA"}],
        }

        self.assertEqual(
            fuentes.descripcion_para_noticia(entrada, LIMPIAR, "Titular"),
            "",
        )

    def test_titulo_solo_no_se_usa_como_descripcion(self):
        entrada = {"title": "Titular", "summary": "<p>Titular</p>"}

        self.assertEqual(
            fuentes.descripcion_para_noticia(entrada, LIMPIAR, "Titular"),
            "",
        )

    def test_normalizar_entrada_usa_el_fallback(self):
        entrada = {
            "title": "Titular",
            "link": "https://example.com/noticia",
            "summary": "<p>El banco central subió los tipos.</p>",
            "content": [
                {"value": "<p>La medida encarece las hipotecas.</p>"}
            ],
        }

        noticia = fuentes.normalizar_entrada(
            entrada,
            "Fuente",
            "categoria",
            "tipo",
            "es",
            noticias.limpiar_descripcion,
        )

        self.assertIn("El banco central", noticia["descripcion"])
        self.assertIn("La medida encarece", noticia["descripcion"])

    def test_normalizar_entrada_sin_campos_no_inventa(self):
        entrada = {
            "title": "Solo título",
            "link": "https://example.com/noticia",
        }

        noticia = fuentes.normalizar_entrada(
            entrada,
            "Hugging Face",
            "ia",
            "actualidad",
            "en",
            noticias.limpiar_descripcion,
        )

        self.assertEqual(noticia["descripcion"], "")


class TestIntegracionNoticias(unittest.TestCase):
    def test_limpiar_descripcion_conserva_parrafos(self):
        self.assertEqual(
            noticias.limpiar_descripcion("<p>Uno</p><p>Dos</p>"),
            "Uno\n\nDos",
        )

    def test_quitar_titulo_repetido_con_parrafos(self):
        self.assertEqual(
            noticias.limpiar_descripcion_noticia(
                "Titulo",
                "Titulo\n\nPrimer párrafo.\n\nSegundo párrafo.",
                "Fuente",
            ),
            "Primer párrafo.\n\nSegundo párrafo.",
        )

    def test_quitar_coletilla_con_parrafos(self):
        self.assertEqual(
            noticias.limpiar_descripcion_noticia(
                "Titulo",
                "Texto útil.\n\nLeer más",
                "Fuente",
            ),
            "Texto útil.",
        )

    def test_quita_credito_de_foto_de_unsplash(self):
        self.assertEqual(
            noticias.limpiar_descripcion_noticia(
                "Titulo",
                "Photo by Ana Pérez on Unsplash\n\nTexto útil.",
                "Noahpinion",
            ),
            "Texto útil.",
        )

    def test_credito_de_foto_inline(self):
        self.assertEqual(
            noticias.limpiar_descripcion_noticia(
                "Titulo",
                "Photo by J. Smith on Unsplash. El texto sigue aquí.",
                "Noahpinion",
            ),
            "El texto sigue aquí.",
        )

    def test_photo_by_sin_unsplash_no_se_toca(self):
        texto = "Photo by Ana Pérez en la portada del libro."
        self.assertEqual(
            noticias.limpiar_descripcion_noticia("Titulo", texto, "Fuente"),
            texto,
        )

    def test_quita_tags_finales(self):
        self.assertEqual(
            noticias.limpiar_descripcion_noticia(
                "Titulo",
                "Texto útil.\n\nTags: python, generative-ai, llm…",
                "Simon Willison",
            ),
            "Texto útil.",
        )

    def test_quita_tags_con_tres_puntos(self):
        self.assertEqual(
            noticias.limpiar_descripcion_noticia(
                "Titulo", "Texto útil.\nTags: ai, open source...", "Fuente"
            ),
            "Texto útil.",
        )

    def test_tags_en_frase_normal_no_se_toca(self):
        texto = "Se explican los Tags: qué son y para qué sirven en HTML."
        self.assertEqual(
            noticias.limpiar_descripcion_noticia("Titulo", texto, "Fuente"),
            texto,
        )

    def test_tags_en_medio_no_se_toca(self):
        texto = "Primero.\n\nTags: python, llm\n\nDespués."
        self.assertEqual(
            noticias.limpiar_descripcion_noticia("Titulo", texto, "Fuente"),
            texto,
        )

    def test_release_seguido_del_titulo_se_quita(self):
        self.assertEqual(
            noticias.limpiar_descripcion_noticia(
                "datasette 1.0",
                "Release: datasette 1.0\n\nNueva versión estable.",
                "Simon Willison",
            ),
            "Nueva versión estable.",
        )

    def test_release_sin_titulo_detras_no_se_toca(self):
        texto = "Release: notas de otra cosa distinta."
        self.assertEqual(
            noticias.limpiar_descripcion_noticia(
                "datasette 1.0", texto, "Simon Willison"
            ),
            texto,
        )

    def test_quita_lineas_mas_de_gigantes(self):
        self.assertEqual(
            noticias.limpiar_descripcion_noticia(
                "Titulo",
                "Primer párrafo.\n\nMás: Otro partido de la jornada\n\n"
                "Segundo párrafo.",
                "Gigantes del Basket",
            ),
            "Primer párrafo.\n\nSegundo párrafo.",
        )

    def test_linea_mas_sin_dos_puntos_no_se_toca(self):
        texto = "Más de mil aficionados llenaron el pabellón."
        self.assertEqual(
            noticias.limpiar_descripcion_noticia("Titulo", texto, "Fuente"),
            texto,
        )

    def test_simon_willison_caso_combinado(self):
        self.assertEqual(
            noticias.limpiar_descripcion_noticia(
                "llm 0.5",
                "Release: llm 0.5\n\nAñade plugins nuevos.\n\n"
                "Tags: llm, python, ai…",
                "Simon Willison",
            ),
            "Añade plugins nuevos.",
        )

    def test_descripcion_que_queda_vacia(self):
        self.assertEqual(
            noticias.limpiar_descripcion_noticia(
                "Titulo", "Photo by Ana on Unsplash", "Noahpinion"
            ),
            "",
        )

    def test_normalizar_entrada_conserva_parrafos(self):
        entrada = {
            "title": "Titulo",
            "link": "https://example.com/noticia",
            "summary": "<p>Primer párrafo.</p><p>Segundo párrafo.</p>",
        }

        noticia = fuentes.normalizar_entrada(
            entrada,
            "Fuente",
            "categoria",
            "tipo",
            "es",
            noticias.limpiar_descripcion,
        )

        self.assertEqual(
            noticia["descripcion"],
            "Primer párrafo.\n\nSegundo párrafo.",
        )
        self.assertIsNone(noticia["imagen"])


YOUTUBE = "https://www.youtube.com/watch?v=ef3QC7jhDJU"
PUBLICIDAD = (
    "🔥 ¡El Black Friday ya llegó a DonDominio! Dominios y hosting con "
    "descuento: https://dondominio.com/blackfriday"
)
ENLACE_Y_CUPON = (
    "🔗 DonDominio: https://dondominio.com/\n🎁 Usa el cupón: MIDUCLUB26"
)
UTIL = "El 12 de noviembre, Microsoft 365 se cayó en más de 70 países."
QUITAR = descripciones.quitar_publicidad_inicial_youtube


class TestPublicidadInicialYouTube(unittest.TestCase):
    def test_ejemplo_real_de_midudev(self):
        descripcion = "\n\n".join([PUBLICIDAD, ENLACE_Y_CUPON, UTIL])

        self.assertEqual(QUITAR(descripcion), UTIL)

    def test_la_url_hace_que_el_parrafo_se_quite(self):
        self.assertEqual(QUITAR("Visita https://example.com hoy\n\n" + UTIL), UTIL)
        self.assertEqual(QUITAR("Web: http://example.com\n\n" + UTIL), UTIL)
        self.assertEqual(QUITAR("Web: www.example.com\n\n" + UTIL), UTIL)

    def test_la_palabra_cupon_con_y_sin_tilde_plural_y_mayusculas(self):
        for texto in (
            "Usa el cupón MIDU",
            "Usa el cupon MIDU",
            "Tienes cupones de descuento",
            "CUPÓN: AHORRA",
            "Cupon exclusivo",
        ):
            with self.subTest(texto=texto):
                self.assertEqual(QUITAR(texto + "\n\n" + UTIL), UTIL)

    def test_se_quita_hasta_el_primer_parrafo_sin_ellas(self):
        descripcion = "\n\n".join(
            [
                "Primero https://a.example.com",
                "Segundo con cupón",
                UTIL,
                "Después más texto.",
            ]
        )

        self.assertEqual(QUITAR(descripcion), UTIL + "\n\nDespués más texto.")

    def test_los_parrafos_posteriores_no_se_tocan(self):
        descripcion = "\n\n".join(
            [
                PUBLICIDAD + " https://dondominio.com",
                UTIL,
                "Mis redes: https://twitter.com/midudev",
                "Cupón del curso: ABC",
            ]
        )

        self.assertEqual(
            QUITAR(descripcion),
            UTIL
            + "\n\nMis redes: https://twitter.com/midudev"
            + "\n\nCupón del curso: ABC",
        )

    def test_sin_publicidad_la_descripcion_no_cambia(self):
        descripcion = UTIL + "\n\nSegundo párrafo con más detalles."

        self.assertEqual(QUITAR(descripcion), descripcion)

    def test_conserva_los_saltos_de_linea_dentro_de_un_parrafo(self):
        descripcion = (
            "Anuncio https://x.com\n\nLínea uno\nLínea dos\n\nTercer párrafo"
        )

        self.assertEqual(
            QUITAR(descripcion), "Línea uno\nLínea dos\n\nTercer párrafo"
        )

    def test_si_todos_los_parrafos_coinciden_queda_vacia(self):
        self.assertEqual(
            QUITAR("Web https://a.com\n\nUsa el cupón X\n\nwww.b.com"), ""
        )

    def test_descripcion_vacia_o_solo_espacios(self):
        self.assertEqual(QUITAR(""), "")
        self.assertEqual(QUITAR("   \n\n  "), "")

    def test_una_direccion_sin_esquema_ni_www_no_cuenta_como_url(self):
        descripcion = "Fuente: es.wikipedia.org/wiki/Falla\n\n" + UTIL

        self.assertEqual(QUITAR(descripcion), descripcion)

    def test_un_parrafo_promocional_sin_url_ni_cupon_detiene_el_recorte(self):
        # Limitación conocida: solo cuentan las URL y la palabra "cupón".
        promocional = "🔥 ¡El Black Friday ya llegó a DonDominio!"
        descripcion = "\n\n".join([promocional, ENLACE_Y_CUPON, UTIL])

        self.assertEqual(QUITAR(descripcion), descripcion)

    def test_cupon_dentro_de_otra_palabra_no_cuenta(self):
        descripcion = "Un cuponazo de la lotería\n\n" + UTIL

        self.assertEqual(QUITAR(descripcion), descripcion)


class TestLimpiezaSoloEnYouTube(unittest.TestCase):
    DESCRIPCION = "\n\n".join([PUBLICIDAD, ENLACE_Y_CUPON, UTIL])

    def limpiar(self, enlace):
        return noticias.limpiar_descripcion_noticia(
            "Titulo", self.DESCRIPCION, "midudev (YouTube)", enlace
        )

    def test_enlaces_de_youtube(self):
        for enlace in (
            "https://www.youtube.com/watch?v=abc",
            "https://youtube.com/watch?v=abc",
            "https://m.youtube.com/watch?v=abc",
            "https://music.youtube.com/watch?v=abc",
            "https://www.youtube.com/shorts/abc",
            "HTTPS://WWW.YOUTUBE.COM/watch?v=abc",
        ):
            with self.subTest(enlace=enlace):
                self.assertEqual(self.limpiar(enlace), UTIL)

    def test_otros_enlaces_no_se_tocan(self):
        for enlace in (
            "https://example.com/noticia",
            "https://notyoutube.com/watch",
            "https://youtube.com.example.org/x",
            "https://youtu.be/abc",
            "",
            None,
            "(sin enlace)",
        ):
            with self.subTest(enlace=enlace):
                self.assertEqual(self.limpiar(enlace), self.DESCRIPCION)

    def test_sin_el_parametro_enlace_no_cambia_el_comportamiento_anterior(self):
        self.assertEqual(
            noticias.limpiar_descripcion_noticia(
                "Titulo", self.DESCRIPCION, "Fuente"
            ),
            self.DESCRIPCION,
        )

    def test_si_no_queda_nada_la_descripcion_es_vacia(self):
        self.assertEqual(
            noticias.limpiar_descripcion_noticia(
                "Titulo", "Web https://a.com\n\ncupón X", "Fuente", YOUTUBE
            ),
            "",
        )

    def test_el_titulo_repetido_se_quita_despues_de_la_publicidad(self):
        descripcion = "Anuncio https://a.com\n\nTitulo\n\nTexto útil."

        self.assertEqual(
            noticias.limpiar_descripcion_noticia(
                "Titulo", descripcion, "Fuente", YOUTUBE
            ),
            "Texto útil.",
        )

    def test_las_coletillas_se_siguen_quitando(self):
        self.assertEqual(
            noticias.limpiar_descripcion_noticia(
                "Titulo", "Anuncio https://a.com\n\nTexto útil.\n\nLeer más",
                "Fuente", YOUTUBE,
            ),
            "Texto útil.",
        )


class TestPublicidadYouTubeEnElRadar(unittest.TestCase):
    FUENTE = {
        "nombre": "midudev (YouTube)",
        "url": "https://www.youtube.com/feeds/videos.xml?channel_id=x",
        "idioma": "es",
        "tipo": "aprender",
    }

    def procesar(self, enlace, summary):
        import time
        from types import SimpleNamespace
        from unittest import mock

        entrada = {
            "title": "Titular del vídeo",
            "link": enlace,
            "summary": summary,
            "published_parsed": time.gmtime(),
        }
        feed = SimpleNamespace(entries=[entrada], bozo=0)
        with mock.patch(
            "noticias.fuentes.descargar_feed", return_value=(feed, None)
        ):
            return noticias.procesar_fuente(
                self.FUENTE, "ia", 7, 3, noticias.limpiar_descripcion, None
            )

    def test_el_radar_quita_la_publicidad_de_un_video_de_youtube(self):
        summary = "\n\n".join([PUBLICIDAD, ENLACE_Y_CUPON, UTIL])

        resultado = self.procesar(YOUTUBE, summary)

        self.assertEqual(resultado["noticias"][0]["descripcion"], UTIL)

    def test_el_radar_no_toca_otros_enlaces(self):
        summary = "\n\n".join([PUBLICIDAD, ENLACE_Y_CUPON, UTIL])

        resultado = self.procesar("https://example.com/video", summary)

        descripcion = resultado["noticias"][0]["descripcion"]
        self.assertIn("DonDominio", descripcion)
        self.assertIn("cupón", descripcion)

    def test_el_radar_deja_la_descripcion_vacia_si_todo_es_publicidad(self):
        resultado = self.procesar(
            YOUTUBE, "Web https://a.com\n\nUsa el cupón X"
        )

        self.assertEqual(resultado["noticias"][0]["descripcion"], "")


class TestEnlacesDelCanal(unittest.TestCase):
    VIDEO = "https://www.youtube.com/watch?v=x"

    def limpiar(self, texto, enlace=VIDEO):
        return descripciones.limpiar_descripcion_noticia("Título", texto, "Canal", enlace)

    def test_se_queda_con_el_resumen_del_video(self):
        casos = {
            "Hablemos claro de la IA. ━━━━━━━━━━ 🚀 MIS RECURSOS": "Hablemos claro de la IA.",
            "Resumen.\n__________\nSígueme en https://x.es": "Resumen.",
            "Este es el resumen y va en la misma línea que nada más.\n"
            "PDF: https://x.es\n━━━━━━━━\n🚀 MI ACADEMIA":
                "Este es el resumen y va en la misma línea que nada más.",
            "━━━━━━━━ Resumen. ━━━━━━━━ Redes": "Resumen.",
            "CUPÓN en https://x.es\n========\nResumen.": "Resumen.",
            "Un guion - normal y -- otro": "Un guion - normal y -- otro",
            "━━━━━━━━": "",
        }
        for texto, esperado in casos.items():
            with self.subTest(texto=texto):
                self.assertEqual(self.limpiar(texto), esperado)

    def test_fuera_de_youtube_no_se_corta(self):
        texto = "Primera parte ━━━━━━━━ segunda parte"
        self.assertEqual(self.limpiar(texto, "https://medio.es/n"), texto)


if __name__ == "__main__":
    unittest.main()
