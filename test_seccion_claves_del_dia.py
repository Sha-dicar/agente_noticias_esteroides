"""Pruebas de la sección claves_del_dia (sin red, con radares inventados)."""

import unittest
from datetime import date, datetime

import telegram_texto
from secciones import claves_del_dia as seccion


def noticia(titulo, descripcion, fuente="Diario", fecha=1000, enlace="https://ejemplo.com/a"):
    return {"titulo": titulo, "enlace": enlace, "fuente": fuente,
            "categoria": "actualidad", "fecha": fecha, "descripcion": descripcion,
            "imagen": None, "tipo": "noticias", "idioma": "es"}


def radar_con(*noticias):
    return {"categorias": [{"id": "actualidad", "titulo": "Actualidad",
                            "noticias": list(noticias), "omitidas": {}}],
            "resumen": {}, "avisos": [], "dormidas": []}


def ctx(radar):
    return {"hoy": date(2026, 12, 22), "ahora": datetime(2026, 12, 22, 7, 17),
            "momento": "manana", "opciones": {}, "radar": radar,
            "registro": None, "seguidos": []}


RADAR = radar_con(
    # Historia muy repetida: "presupuestos" y "gobierno" (palabras de 6+ letras).
    noticia("El Gobierno presenta los presupuestos generales",
            "El Consejo de Ministros aprobó ayer el proyecto. Los presupuestos "
            "generales incluyen más inversión pública en vivienda y presupuestos "
            "para transporte. Fin.", "Diario Uno", 2000),
    noticia("Los presupuestos del Gobierno llegan al Congreso",
            "La oposición critica los presupuestos.", "Diario Dos", 3000),
    noticia("Críticas a los presupuestos generales del Gobierno",
            "Los presupuestos generales del Gobierno reciben críticas de todos.",
            "Diario Tres", 1500),
    # Segunda historia: "temporal" y "nevadas".
    noticia("Un temporal deja nevadas en la sierra",
            "Las nevadas cortan carreteras en la sierra madrileña durante el temporal.",
            "Diario Cuatro", 2500),
    noticia("Avisos por nevadas y temporal en el norte",
            "AEMET activa avisos por nevadas intensas.", "Diario Cinco", 2600),
    # Noticia suelta (sin palabras compartidas).
    noticia("Descubren una galaxia lejanísima",
            "Astrónomos observan una galaxia muy antigua con el telescopio James Webb.",
            "Revista", 9999),
    # Sin descripción: nunca puede ser elegida.
    noticia("Presupuestos, Gobierno y temporal: el resumen", "", "Diario Seis", 99999),
)


class PruebasClavesDelDia(unittest.TestCase):
    def test_normal(self):
        resultado = seccion.generar(ctx(RADAR))
        texto = resultado["texto"]
        lineas = texto.split("\n")
        self.assertEqual(len(lineas), 6)  # 3 titulares + 3 frases
        # 1.º la historia más repetida; no repite historia (solo un "presupuestos" en titulares).
        self.assertTrue(lineas[0].startswith("1. <b>"))
        self.assertIn("presupuestos", lineas[0].lower())
        self.assertIn("temporal", lineas[2].lower() + lineas[4].lower())
        titulares = [lineas[0], lineas[2], lineas[4]]
        self.assertEqual(sum("resupuestos" in t for t in titulares), 1)
        self.assertNotIn("el resumen", texto)
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)

    def test_desempate_por_fecha(self):
        # "Diario Uno" y "Diario Tres" empatan a 3 palabras compartidas
        # (presupuesto, general, gobierno): gana la más reciente, Diario Uno.
        elegidas = seccion.elegir(seccion.noticias_del_radar(RADAR))
        self.assertEqual(elegidas[0]["fuente"], "Diario Uno")
        self.assertEqual(elegidas[0]["puntos"], 3)
        self.assertGreaterEqual(elegidas[0]["puntos"], elegidas[1]["puntos"])

    def test_mismo_medio_no_suma(self):
        """Un blog que repite su tema en todos sus titulares no gana puntos."""
        noticias = seccion.noticias_del_radar(radar_con(
            noticia("Novedades de Fabric en diciembre", "Texto largo de prueba aquí.", "Blog"),
            noticia("Trucos de Fabric para empezar", "Otro texto largo de prueba.", "Blog"),
            noticia("Fabric gana usuarios en empresas", "Más texto largo de prueba.", "Diario"),
        ))
        seccion.puntuar(noticias)
        self.assertEqual([n["puntos"] for n in noticias], [1, 1, 1])
        solo_blog = seccion.noticias_del_radar(radar_con(*[
            noticia(t, "Texto largo de prueba aquí.", "Blog")
            for t in ("Novedades de Fabric", "Trucos de Fabric")]))
        seccion.puntuar(solo_blog)
        self.assertEqual([n["puntos"] for n in solo_blog], [0, 0])

    def test_frase_clave(self):
        n = {"titulo": "El Gobierno presenta los presupuestos generales",
             "descripcion": "El Consejo de Ministros aprobó ayer el proyecto. Los "
                            "presupuestos generales incluyen más inversión y "
                            "presupuestos para transporte. Fin."}
        self.assertTrue(seccion.frase_clave(n).startswith("Los presupuestos generales"))
        # Si la única frase repite el titular, no hay frase clave.
        self.assertIsNone(seccion.frase_clave({"titulo": "Hola mundo feliz",
                                               "descripcion": "Hola mundo feliz."}))
        # Las frases de relleno de los feeds no cuentan.
        self.assertIsNone(seccion.frase_clave({"titulo": "Congress approves law",
                                               "descripcion": "Read the full story at The Verge."}))
        self.assertEqual(seccion.frase_clave({
            "titulo": "Algo pasa", "descripcion": "Seguir leyendo la noticia completa aquí. "
                                                  "El Congreso aprueba hoy una ley nueva importante."}),
            "El Congreso aprueba hoy una ley nueva importante.")
        largo = {"titulo": "x", "descripcion": "palabra " * 100}
        self.assertLessEqual(len(seccion.frase_clave(largo)), seccion.MAXIMO_FRASE)

    def test_sin_radar_o_sin_descripciones(self):
        self.assertIsNone(seccion.generar(ctx(None)))
        self.assertIsNone(seccion.generar(ctx({})))
        self.assertIsNone(seccion.generar(ctx(radar_con())))
        self.assertIsNone(seccion.generar(ctx(radar_con(noticia("Titular", "")))))

    def test_datos_raros(self):
        radar = {"categorias": [None, 5, {"noticias": None},
                                {"noticias": [None, "x", {"titulo": None},
                                              {"titulo": "Algo", "descripcion": 7,
                                               "fecha": "ayer"},
                                              noticia("Solo una noticia útil",
                                                      "Esta descripción tiene bastantes palabras útiles.",
                                                      fecha=None, enlace=None)]}]}
        texto = seccion.generar(ctx(radar))["texto"]
        self.assertIn("Solo una noticia útil", texto)
        self.assertNotIn("<a ", texto)  # sin enlace válido, solo texto

    def test_escapado_y_html_en_descripcion(self):
        radar = radar_con(noticia("Titular con <b>etiquetas</b> & más",
                                  "<p>Una descripción con &lt;script&gt; y otras palabras.</p>",
                                  fuente="Medio <i>raro</i>"))
        texto = seccion.generar(ctx(radar))["texto"]
        self.assertIn("Titular con etiquetas &amp; más", texto)
        self.assertIn("&lt;script&gt;", texto)
        self.assertIn("Medio raro", texto)
        self.assertNotIn("<p>", texto)
        self.assertNotIn("<script>", texto)


class PruebasRevisionClavesDelDia(unittest.TestCase):
    def test_listas_que_no_son_listas(self):
        for radar in ({"categorias": 5}, {"categorias": 1.5}, {"categorias": "abc"},
                      {"categorias": [{"noticias": 5}, {"noticias": 2.5}]},
                      {"categorias": {"a": 1}}):
            self.assertIsNone(seccion.generar(ctx(radar)))

    def test_fecha_nan_o_infinita(self):
        radar = radar_con(noticia("Una noticia con fecha rara", "Una descripción con palabras útiles.",
                                  fecha=float("nan")),
                          noticia("Otra noticia con fecha infinita", "Otra descripción con palabras útiles.",
                                  "Otro", fecha=float("inf")))
        self.assertIsNotNone(seccion.generar(ctx(radar)))


if __name__ == "__main__":
    unittest.main()
