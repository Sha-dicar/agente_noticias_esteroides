"""Pruebas del conteo de texto visible para los límites de Telegram."""

import unittest

import telegram_texto


class TestUnidadesUtf16(unittest.TestCase):
    def test_texto_ascii(self):
        self.assertEqual(telegram_texto.unidades_utf16("Hola"), 4)

    def test_texto_vacio(self):
        self.assertEqual(telegram_texto.unidades_utf16(""), 0)
        self.assertEqual(telegram_texto.unidades_utf16(None), 0)

    def test_emoji_fuera_del_bmp(self):
        self.assertEqual(telegram_texto.unidades_utf16("😀"), 2)
        self.assertEqual(telegram_texto.unidades_utf16("A😀"), 3)

    def test_emoji_compuesto(self):
        self.assertEqual(telegram_texto.unidades_utf16("👨‍👩‍👧‍👦"), 11)

    def test_salto_de_linea(self):
        self.assertEqual(telegram_texto.unidades_utf16("a\nb"), 3)


class TestLongitudVisibleHtml(unittest.TestCase):
    def test_texto_ascii(self):
        self.assertEqual(telegram_texto.longitud_visible_html("Hola"), 4)

    def test_entidades_html(self):
        self.assertEqual(
            telegram_texto.longitud_visible_html(
                "<b>A &amp; B &lt; C</b>"
            ),
            9,
        )

    def test_etiquetas_no_cuentan(self):
        self.assertEqual(
            telegram_texto.longitud_visible_html(
                '<a href="https://example.com">Hola</a>'
            ),
            4,
        )

    def test_saltos_de_linea(self):
        self.assertEqual(
            telegram_texto.longitud_visible_html("<p>a</p>\n<p>b</p>"),
            3,
        )

    def test_emoji_dentro_de_html(self):
        self.assertEqual(
            telegram_texto.longitud_visible_html("<b>😀</b>"), 2
        )

    def test_entidades_numericas(self):
        self.assertEqual(
            telegram_texto.longitud_visible_html("&#65;&#x42;"), 2
        )

    def test_caso_combinado(self):
        texto = "<b>A &amp; B</b>\n😀"
        self.assertEqual(telegram_texto.longitud_visible_html(texto), 8)

    def test_limite_de_caption_con_emoji(self):
        self.assertEqual(
            telegram_texto.longitud_visible_html("😀" * 512), 1024
        )
        self.assertEqual(
            telegram_texto.longitud_visible_html("😀" * 513), 1026
        )

    def test_html_mal_formado_conserva_texto_visible(self):
        self.assertEqual(
            telegram_texto.longitud_visible_html("<b>Hola"), 4
        )


if __name__ == "__main__":
    unittest.main()
