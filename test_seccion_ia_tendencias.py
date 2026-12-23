"""Tests de la sección ia_tendencias (sin red)."""

import unittest
from datetime import date

from secciones import ia_tendencias


def modelo(id_, likes=100, descargas=45627, tarea="text-generation"):
    return {"id": id_, "likes": likes, "downloads": descargas, "pipeline_tag": tarea}


def articulo(titulo, votos, id_="2612.1"):
    return {"paper": {"id": id_, "title": titulo, "upvotes": votos}}


def generar(modelos, articulos=None, motivos=(None, None)):
    def descargar_json(url):
        return (modelos, motivos[0]) if "models" in url else (articulos, motivos[1])
    return ia_tendencias.generar({"hoy": date(2026, 12, 22), "opciones": {},
                                  "descargar_json": descargar_json})


class TestIaTendencias(unittest.TestCase):
    def test_modelo_con_sus_cifras(self):
        texto = generar([modelo("org/Muse-30B", 11434, 2408280)])["texto"]
        self.assertIn('<a href="https://huggingface.co/org/Muse-30B">Muse-30B</a></b> <i>(org)</i>', texto)
        self.assertIn("texto · ❤️ 11 mil · ⬇️ 2,4 M", texto)

    def test_las_copias_en_otro_formato_no_se_repiten(self):
        texto = generar([modelo("meta/Muse-30B"), modelo("unsloth/Muse-30B-GGUF")])["texto"]
        self.assertEqual(texto.count("•"), 1)
        self.assertIn("(meta)", texto)

    def test_maximo_cinco(self):
        self.assertEqual(generar([modelo(f"a/m{i}") for i in range(9)])["texto"].count("•"), 5)

    def test_articulo_mas_votado(self):
        texto = generar([], [articulo("Poco", 3), articulo("Mucho", 94, "2612.9"), articulo("Nada", 0)])["texto"]
        self.assertIn('<a href="https://huggingface.co/papers/2612.9">Mucho</a> · 👍 94', texto)

    def test_si_falla_una_mitad_sale_la_otra(self):
        resultado = generar(None, [articulo("Uno", 5)], ("HTTP 500", None))
        self.assertIn("Uno", resultado["texto"])
        self.assertEqual(resultado["avisos"], ["modelos: HTTP 500"])
        self.assertIsNone(generar(None, None, ("a", "b"))["texto"])

    def test_datos_raros(self):
        raros = [None, 3, {}, {"id": 5}, {"id": "sin-autor"},
                 {"id": "a/<b>", "likes": "x", "downloads": None, "pipeline_tag": ["x"]}]
        texto = generar(raros, [None, {"paper": 3}, articulo(None, 5), articulo("x", "nan")])["texto"]
        self.assertEqual(texto, "• <b>&lt;b&gt;</b> <i>(a)</i>")
        self.assertIsNone(generar({}, {}))

    def test_formato_corto(self):
        for cantidad, esperado in ((999, "999"), (9999, "9.999"), (45627, "46 mil"),
                                   (1_000_000, "1,0 M")):
            self.assertEqual(ia_tendencias.corto(cantidad), esperado)


if __name__ == "__main__":
    unittest.main()
