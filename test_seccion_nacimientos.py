"""Pruebas de la sección nacimientos (sin red, con respuestas inventadas)."""

import unittest
from datetime import date

import telegram_texto
from secciones import nacimientos as seccion


HOY = date(2026, 12, 22)


def nacimiento(anio, nombre, descripcion, texto=None, foto=True, extracto=300):
    pagina = {
        "title": nombre.replace(" ", "_"),
        "titles": {"normalized": nombre},
        "description": descripcion,
        "extract": "x" * extracto,
        "content_urls": {"desktop": {"page": "https://es.wikipedia.org/wiki/"
                                             + nombre.replace(" ", "_")}},
    }
    if foto:
        pagina["thumbnail"] = {"source": "https://upload.wikimedia.org/a.jpg"}
    return {"year": anio, "text": texto or f"{nombre}, {descripcion}.",
            "pages": [pagina]}


DATOS_NORMALES = {"births": [
    nacimiento(1887, "Srinivasa Ramanujan", "matemático indio",
               "Srinivasa Ramanujan, matemático indio (f. 1920)."),
    nacimiento(1959, "Bernd Schuster", "futbolista y entrenador alemán"),
    nacimiento(1962, "Ralph Fiennes", "actor británico"),
    nacimiento(1970, "Ana Ejemplo", "ingeniera informática española"),
    nacimiento(1960, "Pol Ítico", "político español"),
]}


def ctx(datos=DATOS_NORMALES, motivo=None, hoy=HOY):
    def descargar_json(url):
        ctx.ultima_url = url
        return (None, motivo) if motivo else (datos, None)

    return {"hoy": hoy, "momento": "tarde", "opciones": {},
            "descargar_json": descargar_json, "descargar_texto": None,
            "radar": None, "registro": None, "seguidos": []}


class PruebasNacimientos(unittest.TestCase):
    def test_normal(self):
        resultado = seccion.generar(ctx())
        texto = resultado["texto"]
        self.assertEqual(ctx.ultima_url[-6:], "/12/22")
        # 3 personas, de categorías de interés y nunca el político.
        self.assertEqual(texto.count("\n"), 3)
        self.assertNotIn("Pol Ítico", texto)
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)
        if "Ramanujan" in texto:
            self.assertIn("(1887)", texto)
            self.assertIn("cumpliría 139 años", texto)
        if "Fiennes" in texto:
            self.assertIn("cumple 64 años", texto)

    def test_categorias_distintas_todos_los_dias(self):
        for dia in range(1, 29):
            resultado = seccion.generar(ctx(hoy=date(2026, 2, dia)))
            emojis = [l.split(" ", 1)[0] for l in resultado["texto"].split("\n")[1:]]
            self.assertEqual(len(emojis), 3)
            self.assertEqual(len(set(emojis)), 3)

    def test_clasificar(self):
        self.assertEqual(seccion.clasificar("futbolista español"), "deporte")
        self.assertEqual(seccion.clasificar("física y química polaca"), "ciencia")
        self.assertEqual(seccion.clasificar("programador estadounidense"), "tecnologia")
        self.assertEqual(seccion.clasificar("pintora mexicana"), "cultura")
        self.assertIsNone(seccion.clasificar("político chileno"))

    def test_completa_si_faltan_categorias(self):
        datos = {"births": [nacimiento(1960, "Pol Ítico", "político español"),
                            nacimiento(1980, "Ana Actriz", "actriz española")]}
        texto = seccion.generar(ctx(datos))["texto"]
        self.assertIn("Ana Actriz", texto)
        self.assertIn("Pol Ítico", texto)  # relleno: no hay más

    def test_red_caida(self):
        resultado = seccion.generar(ctx(motivo="HTTP 500"))
        self.assertIsNone(resultado["texto"])
        self.assertIn("HTTP 500", resultado["avisos"][0])

    def test_datos_raros(self):
        for raro in [None, [], {}, {"births": None}, {"births": "x"}]:
            resultado = seccion.generar(ctx(raro))
            self.assertIsNone(resultado["texto"])
            self.assertTrue(resultado["avisos"])
        raros = {"births": [None, 5, {"year": "1900"}, {"year": True, "pages": []},
                            {"year": 1900, "pages": [None]}, {"year": -50, "pages": [{}]},
                            {"year": 2030, "pages": [{"title": "Futuro"}]},
                            {"year": 1900, "pages": [{"title": ""}]}]}
        self.assertIsNone(seccion.generar(ctx(raros)))
        # Sin descripción ni enlace: usa el texto y crea el enlace.
        sin_nada = {"births": [{"year": 1900, "text": "Juan Raro, pintor francés.",
                                "pages": [{"title": "Juan_Raro (pintor)"}]}]}
        texto = seccion.generar(ctx(sin_nada))["texto"]
        self.assertIn("pintor francés", texto)
        self.assertIn("https://es.wikipedia.org/wiki/Juan_Raro_%28pintor%29", texto)
        self.assertIn(">Juan Raro</a>", texto)

    def test_escapado(self):
        datos = {"births": [nacimiento(1950, "Eva <b>Mala</b> & Co", "actriz <i>rara</i>")]}
        texto = seccion.generar(ctx(datos))["texto"]
        self.assertIn("Eva &lt;b&gt;Mala&lt;/b&gt; &amp; Co", texto)
        self.assertIn("actriz &lt;i&gt;rara&lt;/i&gt;", texto)

    def test_url_peligrosa_se_reemplaza(self):
        dato = nacimiento(1950, "Ana Actriz", "actriz")
        dato["pages"][0]["content_urls"]["desktop"]["page"] = 'javascript:alert("x")'
        texto = seccion.generar(ctx({"births": [dato]}))["texto"]
        self.assertNotIn("javascript", texto)
        self.assertIn("https://es.wikipedia.org/wiki/Ana_Actriz", texto)


class PruebasRevisionNacimientos(unittest.TestCase):
    def test_titulo_con_sustitutos_sueltos(self):
        """JSON con '\\ud800' (json.loads lo acepta): el enlace no debe romper."""
        datos = {"births": [{"year": 1950, "text": "Ana, actriz.",
                             "pages": [{"title": "Ana\ud800", "description": "actriz"}]}]}
        resultado = seccion.generar(ctx(datos))
        self.assertIn("es.wikipedia.org/wiki/Ana", resultado["texto"])

    def test_clasifica_con_el_texto_si_la_descripcion_no_sirve(self):
        # Errata real de la Wikipedia: "actiz estadounidense".
        datos = {"births": [nacimiento(1922, "Ruth Roman", "actiz estadounidense",
                                       "Ruth Roman, actriz estadounidense (f. 1999).")]}
        texto = seccion.generar(ctx(datos))["texto"]
        self.assertIn("🎭", texto)
        self.assertIn("cumpliría 104 años", texto)


if __name__ == "__main__":
    unittest.main()
