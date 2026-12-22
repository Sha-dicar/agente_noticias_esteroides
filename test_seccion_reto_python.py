"""Tests de la sección reto_python (sin red)."""

import unittest
from datetime import date, datetime

from secciones import comun, reto_python


RETOS = [
    {"titulo": "Uno", "enunciado": "Primer reto", "pista": "Pista 1", "solucion": ["print(1)"]},
    {"titulo": "Dos", "enunciado": "Segundo reto", "pista": "", "solucion": "x = 2\nprint(x)"},
]


def contexto(dia=date(2026, 12, 21)):
    return {
        "hoy": dia, "ahora": datetime(dia.year, dia.month, dia.day, 7, 17),
        "momento": "manana", "descargar_json": lambda url: (None, "no se usa"),
        "descargar_texto": lambda url: (None, "no se usa"), "opciones": {},
    }


def cargador(datos, motivo=None):
    return lambda nombre: (None, motivo) if motivo else (datos, None)


class PruebasRetoPython(unittest.TestCase):
    def test_caso_normal(self):
        # 5 de enero de 2026 es lunes de la semana ISO 2 → segundo reto.
        resultado = reto_python.generar(contexto(date(2026, 1, 5)), cargar=cargador(RETOS))
        texto = resultado["texto"]
        self.assertIn("Semana 2", texto)
        self.assertIn("Segundo reto", texto)
        self.assertIn("<tg-spoiler><code>x = 2\nprint(x)</code></tg-spoiler>", texto)
        self.assertNotIn("Pista:", texto)  # sin pista no hay línea vacía
        self.assertEqual(resultado["avisos"], [])

    def test_cada_semana_un_reto_distinto(self):
        datos, motivo = comun.cargar_estatico(reto_python.ARCHIVO)
        self.assertIsNone(motivo)
        retos = reto_python.retos_validos(datos)
        self.assertEqual(len(retos), 52)
        vistos = set()
        lunes = date(2026, 1, 5)
        for semana in range(52):
            dia = date.fromordinal(lunes.toordinal() + 7 * semana)
            vistos.add(reto_python.reto_de_la_semana(retos, dia)[1]["titulo"])
        self.assertEqual(len(vistos), 52)

    def test_soluciones_del_archivo_compilan(self):
        datos, _ = comun.cargar_estatico(reto_python.ARCHIVO)
        for reto in reto_python.retos_validos(datos):
            compile(reto["solucion"], reto["titulo"], "exec")

    def test_solucion_larga_va_en_pre(self):
        largo = [{"enunciado": "Largo", "solucion": ["x = 1"] * 100}]
        texto = reto_python.generar(contexto(), cargar=cargador(largo))["texto"]
        self.assertIn("<pre>", texto)
        self.assertNotIn("tg-spoiler", texto)

    def test_archivo_ilegible(self):
        resultado = reto_python.generar(contexto(), cargar=cargador(None, "no se pudo leer"))
        self.assertIsNone(resultado["texto"])
        self.assertTrue(resultado["avisos"])

    def test_datos_vacios_o_mal_formados(self):
        for datos in ([], {}, None, [None, {"enunciado": ""}, {"enunciado": "x", "solucion": []}]):
            resultado = reto_python.generar(contexto(), cargar=cargador(datos))
            self.assertIsNone(resultado["texto"], datos)
            self.assertTrue(resultado["avisos"])

    def test_escapa_html_y_codigo(self):
        malo = [{"titulo": "<b>", "enunciado": "a < b & c", "pista": "<i>",
                 "solucion": ["if a < b and c > d: print('<ok>')"]}]
        texto = reto_python.generar(contexto(), cargar=cargador(malo))["texto"]
        self.assertIn("a &lt; b &amp; c", texto)
        self.assertIn("if a &lt; b and c &gt; d: print('&lt;ok&gt;')", texto)
        self.assertNotIn("<ok>", texto)

    def test_solo_lunes(self):
        self.assertEqual(reto_python.DIAS_SEMANA, (0,))


    def test_todas_las_soluciones_reales_van_ocultas_y_caben(self):
        """Las 52 soluciones caben en el spoiler y ningún reto pasa de 1200."""
        import telegram_texto
        datos, _ = comun.cargar_estatico(reto_python.ARCHIVO)
        for numero, reto in enumerate(reto_python.retos_validos(datos), start=1):
            texto = reto_python.presentar(reto, numero)
            self.assertIn("<tg-spoiler><code>", texto, reto["titulo"])
            self.assertLess(telegram_texto.longitud_visible_html(texto), 1200, reto["titulo"])
            # Código legible para principiantes: una instrucción por línea.
            self.assertNotIn(";", reto["solucion"], reto["titulo"])

if __name__ == "__main__":
    unittest.main()
