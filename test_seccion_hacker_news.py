"""Tests de la sección hacker_news (sin red: la descarga es falsa)."""

import unittest
from datetime import date, datetime

from secciones import hacker_news


# Datos de ejemplo con la forma real de la API de Firebase.
PORTADA = [101, 102, 103, 104, 105, 106, 107, 108]
ITEMS = {
    101: {"id": 101, "type": "story", "title": "Opus 5.6 and Sonnet 5.6", "score": 780,
          "descendants": 764, "url": "https://www.anthropic.com/news"},
    102: {"id": 102, "type": "story", "title": "Ask HN: What are you working on?", "score": 1234,
          "descendants": 2001},  # sin url: debe enlazar al hilo
    103: {"id": 103, "deleted": True},
    104: {"id": 104, "type": "story", "title": "Show HN: Mi proyecto", "score": 50,
          "descendants": 3, "url": "https://example.com/a"},
    105: {"id": 105, "type": "story", "title": "Quinta", "score": 10, "descendants": 0,
          "url": "https://example.com/b"},
    106: {"id": 106, "type": "story", "title": "Sexta", "score": 9, "descendants": 1,
          "url": "https://example.com/c"},
}


def contexto(portada=PORTADA, items=ITEMS, fallo_portada=None, fallan=()):
    """ctx falso: responde según la URL pedida."""
    def descargar_json(url):
        if url == hacker_news.URL_PORTADA:
            return (None, fallo_portada) if fallo_portada else (portada, None)
        id_item = int(url.rsplit("/", 1)[1].split(".")[0])
        if id_item in fallan:
            return None, "Timeout de 15 segundos."
        return items.get(id_item), None

    return {
        "hoy": date(2026, 12, 21), "ahora": datetime(2026, 12, 21, 23, 17),
        "momento": "noche", "descargar_json": descargar_json,
        "descargar_texto": lambda url: (None, "no se usa"), "opciones": {},
    }


class PruebasHackerNews(unittest.TestCase):
    def test_caso_normal(self):
        resultado = hacker_news.generar(contexto())
        texto = resultado["texto"]
        self.assertIn('<a href="https://www.anthropic.com/news">Opus 5.6 and Sonnet 5.6</a>', texto)
        self.assertIn("▲ 780", texto)
        self.assertIn("💬 764 comentarios", texto)
        self.assertIn('href="https://news.ycombinator.com/item?id=101"', texto)
        # Ask HN sin url → el título enlaza al hilo.
        self.assertIn('<a href="https://news.ycombinator.com/item?id=102">Ask HN', texto)
        self.assertIn("▲ 1.234", texto)
        # 5 noticias (la borrada se salta y entra la sexta).
        self.assertEqual(texto.count("• "), 5)
        self.assertIn("Sexta", texto)
        self.assertEqual(resultado["avisos"], [])

    def test_red_caida(self):
        resultado = hacker_news.generar(contexto(fallo_portada="Error de conexión: sin red"))
        self.assertIsNone(resultado["texto"])
        self.assertIn("sin red", resultado["avisos"][0])

    def test_falla_alguna_noticia(self):
        resultado = hacker_news.generar(contexto(fallan=(101,)))
        self.assertNotIn("Opus", resultado["texto"])
        self.assertTrue(any("101" in a for a in resultado["avisos"]))

    def test_datos_vacios_o_mal_formados(self):
        for portada in ([], {}, None, "texto", ["x", True]):
            resultado = hacker_news.generar(contexto(portada=portada))
            self.assertIsNone(resultado["texto"], portada)
            self.assertTrue(resultado["avisos"])
        raros = {101: "no es un dict", 102: {"id": 102}, 103: {"id": "103", "title": "x"}}
        resultado = hacker_news.generar(contexto(portada=[101, 102, 103], items=raros))
        self.assertIsNone(resultado["texto"])

    def test_escapa_html(self):
        items = {1: {"id": 1, "title": "<b>Hola</b> & adiós", "score": "mucho",
                     "descendants": None, "url": 'javascript:alert("x")'}}
        texto = hacker_news.generar(contexto(portada=[1], items=items))["texto"]
        self.assertIn("&lt;b&gt;Hola&lt;/b&gt; &amp; adiós", texto)
        self.assertNotIn("javascript", texto)
        self.assertIn("▲ 0", texto)


    def test_singular_y_ofertas_de_empleo(self):
        items = {
            1: {"id": 1, "type": "job", "title": "Acme (YC S25) is hiring",
                "url": "https://example.com/empleo"},
            2: {"id": 2, "type": "story", "title": "Uno", "score": 1, "descendants": 1,
                "url": "https://example.com/uno"},
        }
        texto = hacker_news.generar(contexto(portada=[1, 2], items=items))["texto"]
        self.assertNotIn("hiring", texto)  # las ofertas de empleo se saltan
        self.assertIn("💬 1 comentario<", texto)  # singular, sin "s"

    def test_opciones_que_no_son_diccionario(self):
        ctx = contexto()
        ctx["opciones"] = "cinco"
        self.assertEqual(hacker_news.generar(ctx)["texto"].count("• "), 5)

if __name__ == "__main__":
    unittest.main()
