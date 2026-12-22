"""Pruebas de la sección cumpleanos (sin red: solo opciones y fechas fijas)."""

import unittest
from datetime import date, datetime

import telegram_texto
from secciones import cumpleanos as seccion


HOY = date(2026, 12, 21)


def ctx(fechas, hoy=HOY):
    opciones = {} if fechas is None else {"fechas": fechas}
    return {"hoy": hoy, "ahora": datetime(hoy.year, hoy.month, hoy.day, 7, 17),
            "momento": "manana", "opciones": opciones, "radar": None,
            "registro": None, "seguidos": []}


class PruebasCumpleanos(unittest.TestCase):
    def test_normal_hoy_y_proximos(self):
        fechas = [
            {"nombre": "Ana", "fecha": "12-21", "anio": 1990, "tipo": "cumpleaños"},
            {"nombre": "Luis y Marta", "fecha": "12-24", "anio": 2016, "tipo": "aniversario"},
            {"nombre": "Pepe", "fecha": "12-22"},
            {"nombre": "Lejano", "fecha": "03-15"},
        ]
        resultado = seccion.generar(ctx(fechas))
        lineas = resultado["texto"].split("\n")
        self.assertEqual(resultado["avisos"], [])
        self.assertEqual(lineas[0], "🎂 <b>¡Hoy cumple Ana 36 años!</b>")
        self.assertEqual(lineas[1], "• 🎂 Cumpleaños de Pepe mañana")
        self.assertEqual(
            lineas[2],
            "• 💍 Aniversario de Luis y Marta (10 años) el jueves 24 de diciembre (en 3 días)",
        )
        self.assertNotIn("Lejano", resultado["texto"])

    def test_cambio_de_anio(self):
        # El 2 de enero de 2027 cumple 30 (nació en 1997): la edad es la del año que viene.
        fechas = [{"nombre": "Eva", "fecha": "01-02", "anio": 1997}]
        texto = seccion.generar(ctx(fechas, hoy=date(2026, 12, 28)))["texto"]
        self.assertIn("Eva cumple 30 años el sábado 2 de enero (en 5 días)", texto)

    def test_29_de_febrero(self):
        fechas = [{"nombre": "Bisi", "fecha": "02-29", "anio": 2000}]
        texto = seccion.generar(ctx(fechas, hoy=date(2027, 2, 28)))["texto"]
        self.assertIn("¡Hoy cumple Bisi 27 años!", texto)

    def test_otro_tipo(self):
        fechas = [{"nombre": "Día que llegó Toby", "fecha": "12-21", "anio": 2020, "tipo": "otro"},
                  {"nombre": "Raro", "fecha": "12-21", "tipo": "inventado"}]
        texto = seccion.generar(ctx(fechas))["texto"]
        self.assertIn("📌 <b>Hoy: Día que llegó Toby (hace 6 años)</b>", texto)
        self.assertIn("📌 <b>Hoy: Raro</b>", texto)

    def test_sin_fechas(self):
        self.assertIsNone(seccion.generar(ctx(None)))
        self.assertIsNone(seccion.generar(ctx([])))

    def test_nada_proximo(self):
        self.assertIsNone(seccion.generar(ctx([{"nombre": "Ana", "fecha": "06-01"}])))

    def test_entradas_mal_formadas(self):
        fechas = [
            "Ana 03-15",
            {"fecha": "12-21"},
            {"nombre": "Sin fecha"},
            {"nombre": "Formato", "fecha": "21/12"},
            {"nombre": "Imposible", "fecha": "02-30"},
            {"nombre": "Futuro", "fecha": "12-21", "anio": 2999},
            {"nombre": "Texto", "fecha": "12-21", "anio": "1990"},
            {"nombre": "Buena", "fecha": "12-21"},
        ]
        resultado = seccion.generar(ctx(fechas))
        self.assertEqual(resultado["texto"], "🎂 <b>¡Hoy es el cumpleaños de Buena!</b>")
        self.assertEqual(len(resultado["avisos"]), 7)
        self.assertTrue(resultado["avisos"][0].startswith("entrada 1 ignorada"))

    def test_solo_entradas_malas_avisa_sin_texto(self):
        resultado = seccion.generar(ctx([{"nombre": "X", "fecha": "13-01"}]))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(len(resultado["avisos"]), 1)
        resultado = seccion.generar(ctx("no es una lista"))
        self.assertIsNone(resultado["texto"])

    def test_escapado(self):
        fechas = [{"nombre": "<b>Ana</b> & Co", "fecha": "12-21"}]
        texto = seccion.generar(ctx(fechas))["texto"]
        self.assertIn("&lt;b&gt;Ana&lt;/b&gt; &amp; Co", texto)


    def test_contexto_roto_no_lanza(self):
        for raro in (None, {}, {"hoy": "hoy"}, 3):
            resultado = seccion.generar(raro)
            self.assertIsNone(resultado["texto"])
            self.assertTrue(resultado["avisos"])
        # Opciones que no son un diccionario: como si no hubiera fechas.
        contexto = ctx(None)
        contexto["opciones"] = ["Ana", "12-21"]
        self.assertIsNone(seccion.generar(contexto))

    def test_muchas_fechas_se_resumen(self):
        fechas = [{"nombre": f"Persona con un nombre bastante largo {i}", "fecha": "12-24",
                   "anio": 1990, "tipo": "aniversario"} for i in range(30)]
        texto = seccion.generar(ctx(fechas))["texto"]
        self.assertEqual(len(texto.split("\n")), seccion.MAXIMO_LINEAS + 1)
        self.assertIn("… y 22 fechas más esta semana", texto)
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)


if __name__ == "__main__":
    unittest.main()
