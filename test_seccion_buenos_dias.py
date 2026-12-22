"""Pruebas de la sección buenos_dias (sin red: solo depende de la fecha)."""

import unittest
from datetime import date, datetime

import motor_secciones
import telegram_texto
from secciones import buenos_dias as seccion


def ctx(hoy):
    return {"hoy": hoy, "ahora": datetime(hoy.year, hoy.month, hoy.day, 7, 17),
            "momento": "manana", "opciones": {}, "radar": None,
            "registro": None, "seguidos": []}


class PruebasBuenosDias(unittest.TestCase):
    def test_normal_21_diciembre(self):
        resultado = seccion.generar(ctx(date(2026, 12, 21)))
        texto = resultado["texto"]
        self.assertEqual(resultado["avisos"], [])
        self.assertIn("hoy es lunes 21 de diciembre (día 355 del año, quedan 10)", texto)
        self.assertIn("▓▓▓▓▓▓▓▓▓░ 97 % del año · semana 52", texto)
        self.assertIn("¡Hoy empieza el invierno!", texto)
        self.assertIn("Faltan 3 días para Nochebuena", texto)
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1000)

    def test_computus_pascua(self):
        # Fechas conocidas del Domingo de Pascua.
        self.assertEqual(seccion.domingo_de_pascua(2024), date(2024, 3, 31))
        self.assertEqual(seccion.domingo_de_pascua(2025), date(2025, 4, 20))
        self.assertEqual(seccion.domingo_de_pascua(2026), date(2026, 4, 5))
        self.assertEqual(seccion.domingo_de_pascua(2027), date(2027, 3, 28))
        self.assertEqual(seccion.domingo_de_pascua(2038), date(2038, 4, 25))

    def test_semana_santa_en_cuenta_atras(self):
        # 2027: Domingo de Ramos el 21 de marzo; el 20 empieza la primavera.
        texto = seccion.generar(ctx(date(2027, 3, 20)))["texto"]
        self.assertIn("¡Hoy empieza la primavera!", texto)
        self.assertIn("¡Mañana empieza la Semana Santa!", texto)

    def test_cambio_de_anio_y_ultimo_dia(self):
        texto = seccion.generar(ctx(date(2026, 12, 31)))["texto"]
        self.assertIn("último día del año", texto)
        self.assertIn("¡Hoy es Nochevieja!", texto)
        self.assertIn("¡Mañana es Año Nuevo!", texto)
        self.assertIn("semana 53", texto)  # 31/12/2026 cae en la semana ISO 53

    def test_bisiesto_y_singular(self):
        texto = seccion.generar(ctx(date(2028, 12, 30)))["texto"]
        self.assertIn("(día 365 del año, queda 1)", texto)

    def test_barra(self):
        self.assertEqual(seccion.barra(0), "░" * 10)
        self.assertEqual(seccion.barra(100), "▓" * 10)
        self.assertEqual(seccion.barra(150), "▓" * 10)  # valores raros se acotan
        self.assertEqual(seccion.barra(-5), "░" * 10)

    def test_html_valido_para_telegram(self):
        # Solo usa etiquetas permitidas y no deja "<" sueltos.
        texto = seccion.generar(ctx(date(2026, 6, 23)))["texto"]
        sin_etiquetas = texto.replace("<b>", "").replace("</b>", "")
        self.assertNotIn("<", sin_etiquetas)

    def test_motor(self):
        resultados, avisos = motor_secciones.ejecutar([seccion], ctx(date(2026, 1, 1)))
        self.assertEqual(avisos, [])
        self.assertEqual(resultados[0]["id"], "buenos_dias")


    def test_contexto_roto_no_lanza(self):
        # El contrato pide no lanzar nunca: con un ctx raro devuelve un aviso.
        for raro in (None, {}, {"hoy": "2026-12-22"}, ["hoy"], 5):
            resultado = seccion.generar(raro)
            self.assertIsNone(resultado["texto"])
            self.assertTrue(resultado["avisos"])

    def test_computus_mas_anios(self):
        # Casos límite conocidos: la Pascua más temprana (22 de marzo) y la
        # más tardía (25 de abril), y algunos años de control.
        casos = {1818: date(1818, 3, 22), 2285: date(2285, 3, 22),
                 1943: date(1943, 4, 25), 2000: date(2000, 4, 23),
                 2008: date(2008, 3, 23), 2011: date(2011, 4, 24),
                 2019: date(2019, 4, 21), 2030: date(2030, 4, 21)}
        for anio, pascua in casos.items():
            self.assertEqual(seccion.domingo_de_pascua(anio), pascua, anio)

    def test_dos_fechas_el_mismo_dia(self):
        # 2016: Pascua el 27 de marzo, Domingo de Ramos el 20 (con la primavera).
        texto = seccion.generar(ctx(date(2016, 3, 19)))["texto"]
        self.assertIn("¡Mañana empieza la Semana Santa y empieza la primavera!", texto)
        texto = seccion.generar(ctx(date(2016, 3, 15)))["texto"]
        self.assertIn("Faltan 5 días para Semana Santa y la primavera", texto)

    def test_fecha_ya_pasada_salta_a_la_siguiente(self):
        texto = seccion.generar(ctx(date(2026, 12, 26)))["texto"]
        self.assertIn("Faltan 5 días para Nochevieja", texto)
        self.assertNotIn("Navidad", texto)
        texto = seccion.generar(ctx(date(2027, 1, 2)))["texto"]
        self.assertIn("Faltan 4 días para Reyes", texto)

    def test_porcentaje_no_llega_a_100_antes_de_tiempo(self):
        texto = seccion.generar(ctx(date(2026, 12, 30)))["texto"]
        self.assertIn("99 % del año", texto)
        texto = seccion.generar(ctx(date(2026, 12, 31)))["texto"]
        self.assertIn("▓▓▓▓▓▓▓▓▓▓ 100 % del año", texto)


if __name__ == "__main__":
    unittest.main()
