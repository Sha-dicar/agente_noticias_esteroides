"""Pruebas de limpieza y selección de descripciones RSS."""

import unittest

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

    def test_no_concatena_campos_distintos(self):
        entrada = {
            "summary": "<p>Uno</p>",
            "description": "<p>Dos y tres</p>",
        }

        resultado = fuentes.descripcion_mas_larga(entrada, LIMPIAR)

        self.assertEqual(resultado, "Dos y tres")
        self.assertNotIn("Uno", resultado)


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


if __name__ == "__main__":
    unittest.main()
