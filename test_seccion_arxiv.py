"""Tests de la sección arxiv (sin red: el Atom de ejemplo va aquí dentro)."""

import unittest
from datetime import date, datetime

from secciones import arxiv


def entrada(numero, titulo, resumen="Primera frase del resumen. Segunda frase."):
    """Una <entry> Atom con la forma que usa arXiv."""
    return f"""
  <entry>
    <id>http://arxiv.org/abs/2612.{numero}v1</id>
    <title>{titulo}</title>
    <summary>{resumen}</summary>
    <published>2026-12-18T18:59:47Z</published>
    <link href="https://arxiv.org/abs/2612.{numero}v1" rel="alternate" type="text/html"/>
  </entry>"""


def atom(*entradas):
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<feed xmlns="http://www.w3.org/2005/Atom"><title>arXiv Query</title>'
            + "".join(entradas) + "\n</feed>")


# Basado en títulos reales de la consulta (más reciente primero).
FEED = atom(
    entrada(1, "CaRP: Confidence and Reliability in Parsing"),
    entrada(2, "Optimal Sequential Calibration"),
    entrada(3, "Can Misalignment Spiral out of Control in AI Agent Teams?"),
    entrada(4, "LLM as a Privacy Agent: Investigating Interdependent Privacy Decisions"),
    entrada(5, "A comprehensive benchmark for water"),
    entrada(6, "Easy Scaling with Batched Transformers"),
)


def contexto(texto=FEED, motivo=None, opciones=None):
    pedidas = []

    def descargar_texto(url):
        pedidas.append(url)
        return (None, motivo) if motivo else (texto, None)

    ctx = {
        "hoy": date(2026, 12, 21), "ahora": datetime(2026, 12, 21, 15, 17),
        "momento": "tarde", "descargar_json": lambda url: (None, "no se usa"),
        "descargar_texto": descargar_texto, "opciones": opciones or {},
    }
    return ctx, pedidas


class PruebasArxiv(unittest.TestCase):
    def test_caso_normal_prioriza_palabras(self):
        ctx, pedidas = contexto()
        resultado = arxiv.generar(ctx)
        texto = resultado["texto"]
        self.assertEqual(len(pedidas), 1)  # arXiv: una sola petición
        self.assertEqual(texto.count("• "), 3)
        # El que tiene 2 palabras (llm + agent) va primero.
        self.assertTrue(texto.index("LLM as a Privacy") < texto.index("Agent Teams"))
        self.assertIn("benchmark for water", texto)
        self.assertNotIn("CaRP", texto)
        self.assertIn('<a href="https://arxiv.org/abs/2612.4v1">', texto)
        self.assertIn("Primera frase del resumen", texto)
        self.assertNotIn("Segunda frase", texto)
        self.assertEqual(resultado["avisos"], [])

    def test_sin_coincidencias_usa_los_mas_recientes(self):
        ctx, _ = contexto(opciones={"palabras": ["quantum"]})
        texto = arxiv.generar(ctx)["texto"]
        self.assertIn("CaRP", texto)
        self.assertIn("Optimal Sequential", texto)
        self.assertIn("Agent Teams", texto)
        self.assertNotIn("Easy Scaling", texto)

    def test_red_caida(self):
        ctx, _ = contexto(motivo="HTTP 503: Service Unavailable")
        resultado = arxiv.generar(ctx)
        self.assertIsNone(resultado["texto"])
        self.assertIn("503", resultado["avisos"][0])

    def test_datos_vacios_o_mal_formados(self):
        for texto in ("", "esto no es XML", atom(), None, "<feed><entry></entry></feed>"):
            ctx, _ = contexto(texto=texto)
            resultado = arxiv.generar(ctx)
            self.assertIsNone(resultado["texto"], texto)
            self.assertTrue(resultado["avisos"])

    def test_opciones_raras(self):
        ctx, _ = contexto(opciones={"palabras": "agent", "cantidad": "dos"})
        self.assertEqual(arxiv.generar(ctx)["texto"].count("• "), 3)

    def test_escapa_html(self):
        # En el XML van escapados una vez; feedparser los devuelve como texto
        # "<u>bold</u> & 1 < 2" y la sección debe volver a escaparlos.
        malo = atom(entrada(9, "Agents &lt;u&gt;bold&lt;/u&gt; &amp; 1 &lt; 2",
                            "Uses &lt;i&gt;tags&lt;/i&gt; inside."))
        ctx, _ = contexto(texto=malo)
        texto = arxiv.generar(ctx)["texto"]
        self.assertNotIn("<u>", texto)
        self.assertNotIn("<i>tags", texto)
        self.assertIn("&lt;u&gt;bold&lt;/u&gt; &amp; 1 &lt; 2", texto)
        self.assertIn("&lt;i&gt;tags&lt;/i&gt;", texto)


    def test_entrada_de_error_de_arxiv_no_es_un_articulo(self):
        # Así responde arXiv cuando la consulta falla: una entrada "Error".
        error = atom("""
  <entry>
    <id>http://arxiv.org/api/errors#incorrect_id_format</id>
    <title>Error</title>
    <summary>incorrect id format</summary>
    <link href="http://arxiv.org/api/errors#incorrect_id_format" rel="alternate" type="text/html"/>
  </entry>""")
        ctx, _ = contexto(texto=error)
        resultado = arxiv.generar(ctx)
        self.assertIsNone(resultado["texto"])
        self.assertTrue(resultado["avisos"])

    def test_texto_con_forma_de_ruta_no_se_abre(self):
        # feedparser abre rutas y URLs si recibe una cadena; la sección solo
        # debe leer el contenido descargado, nunca un archivo del disco.
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "feed.xml")
            with open(ruta, "w", encoding="utf-8") as archivo:
                archivo.write(FEED)
            ctx, _ = contexto(texto=ruta)
            self.assertIsNone(arxiv.generar(ctx)["texto"])

    def test_tipos_inesperados_no_fallan(self):
        for texto in (True, 1, 0, 3.5, [], b"bytes"):
            ctx, _ = contexto(texto=texto)
            ctx["opciones"] = "no es un diccionario"
            resultado = arxiv.generar(ctx)
            self.assertIsNone(resultado["texto"], texto)
            self.assertTrue(resultado["avisos"])

if __name__ == "__main__":
    unittest.main()
