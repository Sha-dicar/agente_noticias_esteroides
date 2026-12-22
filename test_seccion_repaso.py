"""Pruebas de la sección repaso (sin red, con historiales inventados)."""

import unittest
from datetime import date, datetime, timedelta, timezone

import telegram_texto
from secciones import repaso as seccion


MADRID = timezone(timedelta(hours=1))
HOY = date(2026, 12, 22)
AHORA = datetime(2026, 12, 22, 7, 17, tzinfo=MADRID)


def entrada(titulo, fuente, categoria, visto):
    return {"clave_enlace": "https://ejemplo.com/" + titulo.replace(" ", "-"),
            "clave_titulo": titulo.lower(), "titulo": titulo, "fuente": fuente,
            "categoria": categoria, "visto": visto}


# Hace 3 días = 19 de diciembre (hora de Madrid).
REGISTRO = {"version": 1, "noticias": [
    entrada("El Madrid gana en Mestalla", "Marca", "futbol", "2026-12-19T09:00:00+00:00"),
    entrada("Nuevo modelo de lenguaje abierto", "Xataka", "ia_programacion",
            "2026-12-19T22:30:00+00:00"),  # 23:30 en Madrid: sigue siendo día 19
    entrada("Los Lakers caen en casa", "AS", "nba", "2026-12-17T10:00:00+00:00"),
    entrada("El IBEX sube un 2 %", "Expansión", "actualidad_finanzas",
            "2026-12-16T10:00:00+00:00"),
    entrada("Análisis de Power BI", "SQLBI", "datos", "2026-12-15T10:00:00+00:00"),
    entrada("Del 20 en Madrid", "Google News", "futbol",
            "2026-12-19T23:30:00+00:00"),  # 00:30 del 20 en Madrid: no vale
]}

RADAR = {"categorias": [{"id": "futbol", "titulo": "Fútbol", "noticias": []},
                        {"id": "nba", "titulo": "NBA", "noticias": []}]}


def ctx(registro=REGISTRO, hoy=HOY, radar=RADAR):
    return {"hoy": hoy, "ahora": AHORA.replace(day=hoy.day) if hoy.month == 12 else AHORA,
            "momento": "manana", "opciones": {}, "radar": radar,
            "registro": registro, "seguidos": []}


class PruebasRepaso(unittest.TestCase):
    def comprobar(self, encuesta):
        self.assertEqual(len(encuesta["opciones"]), 4)
        self.assertEqual(len(set(encuesta["opciones"])), 4)
        self.assertIn(encuesta["correcta"], range(4))
        self.assertLessEqual(telegram_texto.unidades_utf16(encuesta["pregunta"]), 300)
        self.assertLessEqual(telegram_texto.unidades_utf16(encuesta["explicacion"]), 200)
        for opcion in encuesta["opciones"]:
            self.assertLessEqual(telegram_texto.unidades_utf16(opcion), 100)

    def test_normal(self):
        resultado = seccion.generar(ctx())
        self.assertEqual(len(resultado["encuestas"]), 1)
        self.assertNotIn("\n", resultado["texto"])
        encuesta = resultado["encuestas"][0]
        self.comprobar(encuesta)
        self.assertIn("sábado 19 de diciembre", encuesta["pregunta"])
        correcta = encuesta["opciones"][encuesta["correcta"]]
        if "Mestalla" in encuesta["pregunta"]:
            self.assertIn(correcta, ("Fútbol", "Marca"))
            self.assertIn("Salió en Fútbol, publicada por Marca.", encuesta["explicacion"])
        else:
            self.assertIn("Nuevo modelo de lenguaje abierto", encuesta["pregunta"])
            self.assertIn(correcta, ("Ia programacion", "Xataka"))
        self.assertNotIn("Del 20 en Madrid", encuesta["pregunta"])
        self.assertNotIn("Google News", encuesta["opciones"])

    def test_determinista_y_coherente_varios_dias(self):
        self.assertEqual(seccion.generar(ctx()), seccion.generar(ctx()))
        for dias in range(0, 40):
            registro = {"noticias": [dict(e, visto=(datetime.fromisoformat(e["visto"])
                                                    + timedelta(days=dias)).isoformat())
                                     for e in REGISTRO["noticias"]]}
            hoy = HOY + timedelta(days=dias)
            resultado = seccion.generar({"hoy": hoy, "ahora": None, "radar": None,
                                         "registro": registro, "opciones": {}})
            self.assertIsNotNone(resultado)
            self.comprobar(resultado["encuestas"][0])

    def test_sin_datos_suficientes(self):
        self.assertIsNone(seccion.generar(ctx(None)))
        self.assertIsNone(seccion.generar(ctx({"noticias": []})))
        # Nada visto hace 3 días.
        self.assertIsNone(seccion.generar(ctx(hoy=date(2026, 12, 25))))
        # Solo 2 categorías y 2 medios distintos: no hay 4 opciones.
        pocas = {"noticias": REGISTRO["noticias"][:2]}
        self.assertIsNone(seccion.generar(ctx(pocas)))

    def test_datos_raros(self):
        raros = {"noticias": [None, 5, "x", {"titulo": None},
                              {"titulo": "Sin fecha", "fuente": "A", "categoria": "b"},
                              {"titulo": "Fecha mala", "visto": "ayer"},
                              {"titulo": "Muy antigua", "visto": "0001-01-01T00:00:00+00:00",
                               "fuente": "Z", "categoria": "z"},
                              {"titulo": "Sin zona", "visto": "2026-12-19T10:00:00",
                               "fuente": 7, "categoria": ["x"]}]
                 + REGISTRO["noticias"]}
        resultado = seccion.generar(ctx(raros))
        self.comprobar(resultado["encuestas"][0])
        self.assertIsNone(seccion.generar(ctx({"noticias": "no es lista"})))
        self.assertIsNone(seccion.generar({"hoy": "hoy", "registro": REGISTRO}))

    def test_texto_raro_no_rompe(self):
        # El quiz va en texto plano: no se escapa, pero se recorta a los límites.
        registro = {"noticias": [dict(e, titulo=e["titulo"] + " <b>&</b> " + "😀" * 200)
                                 for e in REGISTRO["noticias"]]}
        self.comprobar(seccion.generar(ctx(registro))["encuestas"][0])


class PruebasRevisionRepaso(unittest.TestCase):
    def test_hoy_en_el_limite_del_calendario(self):
        self.assertIsNone(seccion.generar(ctx(hoy=date.min)))
        self.assertIsNone(seccion.generar(dict(ctx(), hoy=date.max)))

    def test_radar_con_categorias_que_no_son_lista(self):
        for radar in ({"categorias": 5}, {"categorias": "x"}, {"categorias": [5, None]}):
            self.comprobar_seguro(seccion.generar(ctx(radar=radar)))

    def comprobar_seguro(self, resultado):
        self.assertIsNotNone(resultado)
        encuesta = resultado["encuestas"][0]
        self.assertEqual(len(set(encuesta["opciones"])), 4)

    def test_google_news_no_aparece_como_medio_en_la_explicacion(self):
        registro = {"noticias": [
            entrada("Doncic anota 50 puntos", "Google News", "nba", "2026-12-19T10:00:00+00:00"),
            entrada("Otro titular", "Marca", "futbol", "2026-12-15T10:00:00+00:00"),
            entrada("Tercer titular", "Xataka", "ia_programacion", "2026-12-15T10:00:00+00:00"),
            entrada("Cuarto titular", "SQLBI", "datos", "2026-12-15T10:00:00+00:00"),
        ]}
        encuesta = seccion.generar(ctx(registro))["encuestas"][0]
        self.assertIn("Doncic", encuesta["pregunta"])
        self.assertEqual(encuesta["explicacion"], "Salió en NBA.")
        self.assertEqual(encuesta["opciones"][encuesta["correcta"]], "NBA")


if __name__ == "__main__":
    unittest.main()
