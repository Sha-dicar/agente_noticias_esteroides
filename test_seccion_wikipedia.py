"""Tests de la sección wikipedia (sin red: la descarga es falsa)."""

import unittest
from datetime import date, datetime

from secciones import wikipedia


HOY = date(2026, 12, 20)


def articulo(titulo, visitas, descripcion="", tipo="standard", espacio=0):
    """Artículo de "mostread" con la forma de la respuesta real."""
    return {
        "views": visitas,
        "type": tipo,
        "title": titulo.replace(" ", "_"),
        "normalizedtitle": titulo,
        "namespace": {"id": espacio, "text": ""},
        "description": descripcion,
        "content_urls": {"desktop": {"page": "https://es.wikipedia.org/wiki/" + titulo.replace(" ", "_")}},
    }


DATOS = {
    "mostread": {
        "date": "2026-12-19Z",
        "articles": [
            articulo("Avengers: Doomsday", 39581, "película de 2026 dirigida por Anthony Russo y Joe Russo"),
            articulo("Luis Landriscina", 38119, "actor, cuentista y humorista argentino"),
            articulo("Portada", 900000),
            articulo("Especial:Buscar", 500000),
            articulo("XXX", 7094, "página de desambiguación de Wikimedia", tipo="disambiguation"),
            articulo("Pornografía", 7146),
            articulo("Usuario:Alguien", 9000, espacio=2),
            articulo("Tiago Nunes", 13571, "entrenador de fútbol brasileño"),
            articulo("Óscar Freire", 7103, "ciclista español"),
            articulo("Luigi Mangione", 17014),
            articulo("Geneviève Bujold", 6614, "actriz canadiense"),
        ],
    },
    "tfa": {
        "normalizedtitle": "Castillo de Brissac",
        "extract": "El castillo de Brissac es un castillo francés del valle del Loira.",
        "content_urls": {"desktop": {"page": "https://es.wikipedia.org/wiki/Castillo_de_Brissac"}},
    },
}


def contexto(datos=None, fallo=None):
    return {"hoy": HOY, "ahora": datetime(2026, 12, 20, 23, 17), "momento": "noche",
            "opciones": {},
            "descargar_json": lambda url: (None, fallo) if fallo else (datos, None)}


class TestWikipedia(unittest.TestCase):
    def test_caso_normal(self):
        resultado = wikipedia.generar(contexto(DATOS))
        texto = resultado["texto"]
        self.assertEqual(resultado["avisos"], [])
        self.assertIn("Ayer, sábado 19 de diciembre", texto)
        self.assertIn("1. <a href=\"https://es.wikipedia.org/wiki/Avengers:_Doomsday\">"
                      "Avengers: Doomsday</a> — 39.581 visitas", texto)
        self.assertIn("5. ", texto)
        self.assertNotIn("6. ", texto)
        self.assertIn("Óscar Freire", texto)          # el 5.º válido
        self.assertNotIn("Geneviève", texto)          # el 6.º se queda fuera
        for excluido in ("Portada", "Especial:", "XXX", "Pornografía", "Usuario:"):
            self.assertNotIn(excluido, texto)
        self.assertIn("⭐ <b>Artículo destacado:</b>", texto)
        self.assertIn("Castillo de Brissac", texto)
        self.assertLess(len(texto), 1500)

    def test_sin_destacado(self):
        datos = {"mostread": DATOS["mostread"]}
        texto = wikipedia.generar(contexto(datos))["texto"]
        self.assertNotIn("destacado", texto)

    def test_si_hoy_no_hay_mas_leidos_usa_el_feed_de_ayer(self):
        anterior = {"mostread": dict(DATOS["mostread"], date="2026-12-18Z")}
        urls = []

        def descargar_json(url):
            urls.append(url)
            return ({}, None) if url.endswith("/2026/12/20") else (anterior, None)

        ctx = dict(contexto(), descargar_json=descargar_json)
        texto = wikipedia.generar(ctx)["texto"]
        self.assertEqual(len(urls), 2)
        self.assertTrue(urls[1].endswith("/2026/12/19"))
        self.assertIn("El viernes 18 de diciembre", texto)
        self.assertIn("Avengers: Doomsday", texto)

    def test_red_caida(self):
        resultado = wikipedia.generar(contexto(fallo="timeout"))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["Wikipedia: timeout"])

    def test_datos_vacios_o_mal_formados(self):
        for datos in ({}, {"mostread": None}, {"mostread": {"articles": [None, 5, {"views": "mil"}]}}):
            resultado = wikipedia.generar(contexto(datos))
            self.assertIsNone(resultado["texto"])
            self.assertTrue(resultado["avisos"])
        resultado = wikipedia.generar(contexto("no es un diccionario"))
        self.assertIn("formato inesperado", resultado["avisos"][0])
        # Fecha rara: se supone que los datos son de ayer.
        datos = {"mostread": {"date": "ayer", "articles": [articulo("Algo", 10)]}}
        self.assertIn("Ayer, sábado 19 de diciembre", wikipedia.generar(contexto(datos))["texto"])

    def test_escapa_html(self):
        datos = {"mostread": {"articles": [
            dict(articulo("A <b>& B", 100, "desc <i>x</i> & y"),
                 content_urls={"desktop": {"page": "javascript:alert(1)"}}),
        ]}}
        texto = wikipedia.generar(contexto(datos))["texto"]
        self.assertIn("A &lt;b&gt;&amp; B", texto)
        self.assertIn("desc x &amp; y", texto)
        self.assertNotIn("javascript", texto)


class TestFiltroAdultos(unittest.TestCase):
    def test_descarta_contenido_adulto_por_titulo_o_descripcion(self):
        datos = {"mostread": {"date": "2026-12-19Z", "articles": [
            articulo("Mia Ejemplo", 90000, "actriz pornográfica estadounidense"),
            articulo("Sexo anal", 80000),
            articulo("Masturbación", 70000),
            articulo("Lista de películas eróticas", 60000),
            articulo("Ejemplo (modelo)", 50000, "creadora de contenido para adultos"),
            articulo("Tiago Nunes", 13571, "entrenador de fútbol brasileño"),
        ]}}
        texto = wikipedia.generar(contexto(datos))["texto"]
        self.assertIn("Tiago Nunes", texto)
        for fuera in ("Mia Ejemplo", "Sexo anal", "Masturbación", "eróticas", "Ejemplo (modelo)"):
            self.assertNotIn(fuera, texto)

    def test_no_descarta_articulos_normales(self):
        for titulo, descripcion in (("Copa del Rey de baloncesto", "competición española"),
                                    ("Sexto sentido", "película de 1999"),
                                    ("Asesinato de JonBenét Ramsey", "caso de homicidio")):
            self.assertFalse(wikipedia.es_adulto(articulo(titulo, 100, descripcion)))


class TestRobustez(unittest.TestCase):
    """La sección nunca debe lanzar excepciones, venga lo que venga."""

    RAROS = [None, [], {}, "", "x", 5, 3.5, True, float("nan"), float("inf"), ["a"], {"a": 1}]

    def test_campos_de_tipos_inesperados(self):
        for raro in self.RAROS:
            with self.subTest(raro=raro):
                for datos in (
                    {"mostread": raro, "tfa": raro},
                    {"mostread": {"articles": raro, "date": raro}},
                    {"mostread": {"articles": [{"title": "Uno", "views": 5, "titles": raro,
                                                "content_urls": raro, "namespace": raro,
                                                "description": raro, "normalizedtitle": raro}]},
                     "tfa": {"title": "Dos", "titles": raro, "content_urls": {"desktop": raro},
                             "extract": raro}},
                ):
                    resultado = wikipedia.generar(contexto(datos))
                    self.assertIsInstance(resultado, dict)
                    self.assertNotIn("{", resultado.get("texto") or "")

    def test_visitas_infinitas_o_nan_no_cuentan(self):
        datos = {"mostread": {"articles": [articulo("Uno", float("inf")),
                                           articulo("Dos", float("nan"))]}}
        self.assertIsNone(wikipedia.generar(contexto(datos))["texto"])


if __name__ == "__main__":
    unittest.main()
