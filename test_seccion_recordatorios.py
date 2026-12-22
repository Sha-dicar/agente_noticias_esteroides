"""Tests de la sección recordatorios (no usa la red: todo sale de las opciones)."""

import re
import unittest
from datetime import date, datetime

import telegram_texto
from secciones import recordatorios


HOY = date(2026, 12, 22)  # martes
ETIQUETAS_PERMITIDAS = {"b", "i", "u", "s", "code", "pre", "a", "blockquote", "tg-spoiler"}

OPCIONES = {
    "semanales": [
        {"dia": "martes", "texto": "Sacar el reciclaje"},
        {"dia": "Miércoles", "texto": "Clase de inglés"},
        {"dia": "MARTES ", "texto": "Regar las plantas"},
    ],
    "mensuales": [
        {"dia": 22, "texto": "Revisar la factura"},
        {"dia": 1, "texto": "Pagar el alquiler"},
        {"dia": "22", "texto": "Copia de seguridad"},
    ],
    "cuentas_atras": [
        {"fecha": "2027-08-01", "texto": "Vacaciones"},
        {"fecha": "2026-12-25", "texto": "Navidad"},
        {"fecha": "2026-12-22", "texto": "Cumple de Ana"},
        {"fecha": "2026-12-23", "texto": "Cena"},
        {"fecha": "2026-01-01", "texto": "Ya pasó"},
    ],
}


def contexto(opciones=None, hoy=HOY):
    return {"hoy": hoy, "ahora": datetime(2026, 12, 22, 7, 17), "momento": "manana",
            "opciones": opciones if opciones is not None else {},
            "descargar_json": lambda url: (None, "sin red"),
            "descargar_texto": lambda url: (None, "sin red")}


def etiquetas(texto):
    return {e.lower() for e in re.findall(r"</?([a-zA-Z-]+)", texto)}


class TestRecordatorios(unittest.TestCase):
    def test_caso_normal(self):
        resultado = recordatorios.generar(contexto(OPCIONES))
        texto = resultado["texto"]
        self.assertEqual(resultado["avisos"], [])
        self.assertIn("Martes 22 de diciembre", texto)
        for sale in ("Sacar el reciclaje", "Regar las plantas", "Revisar la factura",
                     "Copia de seguridad"):
            self.assertIn(sale, texto)
        for no_sale in ("Clase de inglés", "Pagar el alquiler", "Ya pasó"):
            self.assertNotIn(no_sale, texto)
        self.assertIn("<b>Cumple de Ana</b>: ¡es hoy!", texto)
        self.assertIn("<b>Cena</b>: ¡es mañana!", texto)
        self.assertIn("<b>Navidad</b>: faltan 3 días", texto)
        self.assertIn("<b>Vacaciones</b>: faltan 222 días <i>(1 de agosto de 2027)</i>", texto)
        # Las cuentas atrás van de la más cercana a la más lejana.
        self.assertLess(texto.index("Cumple"), texto.index("Navidad"))
        self.assertLess(texto.index("Navidad"), texto.index("Vacaciones"))
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)
        self.assertTrue(etiquetas(texto) <= ETIQUETAS_PERMITIDAS)

    def test_sin_nada_configurado_devuelve_none(self):
        self.assertIsNone(recordatorios.generar(contexto({})))
        self.assertIsNone(recordatorios.generar(contexto({"semanales": [], "cuentas_atras": []})))

    def test_nada_para_hoy_devuelve_none(self):
        opciones = {"semanales": [{"dia": "lunes", "texto": "X"}],
                    "cuentas_atras": [{"fecha": "2020-01-01", "texto": "Pasada"}]}
        self.assertIsNone(recordatorios.generar(contexto(opciones)))

    def test_dia_31_sale_el_ultimo_dia_del_mes(self):
        opciones = {"mensuales": [{"dia": 31, "texto": "Cerrar el mes"}]}
        self.assertIn("Cerrar el mes", recordatorios.generar(contexto(opciones, date(2027, 2, 28)))["texto"])
        self.assertIn("Cerrar el mes", recordatorios.generar(contexto(opciones, date(2026, 4, 30)))["texto"])
        self.assertIsNone(recordatorios.generar(contexto(opciones, date(2026, 4, 29))))
        self.assertIn("Cerrar el mes", recordatorios.generar(contexto(opciones, date(2026, 12, 31)))["texto"])

    def test_dias_con_y_sin_tilde(self):
        sabado = date(2026, 12, 26)
        miercoles = date(2026, 12, 23)
        for dia, fecha in (("sábado", sabado), ("sabado", sabado), ("SÁBADO", sabado),
                           ("miércoles", miercoles), ("miercoles", miercoles), (" Miercoles ", miercoles)):
            with self.subTest(dia=dia):
                opciones = {"semanales": [{"dia": dia, "texto": "Toca"}]}
                resultado = recordatorios.generar(contexto(opciones, fecha))
                self.assertIn("Toca", resultado["texto"])
                self.assertEqual(resultado["avisos"], [])
                # Y no sale otro día de la semana.
                self.assertIsNone(recordatorios.generar(contexto(opciones, date(2026, 12, 22))))

    def test_meses_cortos_y_bisiestos(self):
        opciones = {"mensuales": [{"dia": 30, "texto": "Día 30"}, {"dia": 29, "texto": "Día 29"},
                                  {"dia": "31", "texto": "Día 31"}]}
        # Febrero de 2028 (bisiesto): el 29 sale el 29 junto con el 30 y el 31.
        texto = recordatorios.generar(contexto(opciones, date(2028, 2, 29)))["texto"]
        for sale in ("Día 29", "Día 30", "Día 31"):
            self.assertIn(sale, texto)
        self.assertIsNone(recordatorios.generar(contexto(opciones, date(2028, 2, 28))))
        # Febrero de 2027 (no bisiesto): los tres salen el 28.
        texto = recordatorios.generar(contexto(opciones, date(2027, 2, 28)))["texto"]
        for sale in ("Día 29", "Día 30", "Día 31"):
            self.assertIn(sale, texto)
        # En un mes de 31 días cada uno sale en su día, una sola vez.
        texto = recordatorios.generar(contexto(opciones, date(2027, 1, 30)))["texto"]
        self.assertIn("Día 30", texto)
        self.assertNotIn("Día 31", texto)

    def test_cuentas_atras_pasadas_se_ignoran_sin_aviso(self):
        opciones = {"cuentas_atras": [{"fecha": "2026-12-21", "texto": "Ayer"},
                                      {"fecha": "0001-01-01", "texto": "Antigua"}]}
        self.assertIsNone(recordatorios.generar(contexto(opciones)))

    def test_muchos_textos_largos_no_desbordan_el_mensaje(self):
        largo = "x" * 300
        opciones = {"semanales": [{"dia": "martes", "texto": f"{i} {largo}"} for i in range(100)],
                    "mensuales": [{"dia": 22, "texto": largo}] * 100,
                    "cuentas_atras": [{"fecha": "2027-01-01", "texto": largo}] * 100}
        texto = recordatorios.generar(contexto(opciones))["texto"]
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)
        self.assertIn("más</i>", texto)
        self.assertTrue(etiquetas(texto) <= ETIQUETAS_PERMITIDAS)
        # El total de "y N más" de las cuentas atrás cuadra con las 100.
        bloque = texto.split("Cuentas atrás")[1]
        mostradas = bloque.count("\n• ")
        self.assertIn(f"y {100 - mostradas} más", bloque)

    def test_entradas_mal_formadas_dan_avisos_claros(self):
        opciones = {
            "semanales": [{"dia": "jueve", "texto": "A"}, {"dia": "martes"}, "texto suelto",
                          {"dia": 1, "texto": "B"}, {"dia": "martes", "texto": "Vale"}],
            "mensuales": [{"dia": 0, "texto": "C"}, {"dia": 32, "texto": "D"}, {"dia": True, "texto": "E"},
                          {"dia": 5.5, "texto": "F"}, {"dia": "cinco", "texto": "G"}],
            "cuentas_atras": [{"fecha": "31/12/2026", "texto": "H"}, {"fecha": "2026-02-30", "texto": "I"},
                              {"fecha": 20261231, "texto": "J"}, None],
        }
        resultado = recordatorios.generar(contexto(opciones))
        self.assertIn("Vale", resultado["texto"])
        avisos = resultado["avisos"]
        self.assertEqual(len(avisos), 13)
        self.assertTrue(any("semanales n.º 1: día 'jueve' no reconocido" in a for a in avisos))
        self.assertTrue(any("semanales n.º 2: falta el texto" in a for a in avisos))
        self.assertTrue(any("mensuales n.º 2: día 32 no válido" in a for a in avisos))
        self.assertTrue(any("cuentas_atras n.º 1: fecha '31/12/2026' no válida" in a for a in avisos))

    def test_solo_avisos_sin_texto(self):
        resultado = recordatorios.generar(contexto({"semanales": "martes"}))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["'semanales' debe ser una lista; se ignora"])

    def test_escapado(self):
        opciones = {"semanales": [{"dia": "martes", "texto": "<b>Ojo</b> & <a href='x'>"}],
                    "cuentas_atras": [{"fecha": "2026-12-30", "texto": "1 < 2"}]}
        texto = recordatorios.generar(contexto(opciones))["texto"]
        self.assertIn("&lt;b&gt;Ojo&lt;/b&gt; &amp; &lt;a href='x'&gt;", texto)
        self.assertIn("1 &lt; 2", texto)
        self.assertTrue(etiquetas(texto) <= ETIQUETAS_PERMITIDAS)

    def test_muchas_cuentas_atras_se_limitan(self):
        opciones = {"cuentas_atras": [{"fecha": f"2027-01-{d:02d}", "texto": f"Cosa {d}"}
                                      for d in range(1, 21)]}
        texto = recordatorios.generar(contexto(opciones))["texto"]
        self.assertEqual(texto.count("\n• "), recordatorios.MAXIMO_CUENTAS)
        self.assertIn("y 14 más", texto)


class TestRobustez(unittest.TestCase):
    RAROS = [None, [], {}, "", "x", 0, -5, 3.5, True, float("nan"), float("inf"),
             "9" * 5000, ["a"], {"a": 1}]

    def test_tipos_inesperados(self):
        for raro in self.RAROS:
            with self.subTest(raro=raro):
                for opciones in (raro,
                                 {"semanales": raro, "mensuales": raro, "cuentas_atras": raro},
                                 {"semanales": [raro], "mensuales": [raro], "cuentas_atras": [raro]},
                                 {"semanales": [{"dia": raro, "texto": raro}],
                                  "mensuales": [{"dia": raro, "texto": raro}],
                                  "cuentas_atras": [{"fecha": raro, "texto": raro}]},
                                 {"semanales": [{"dia": raro, "texto": "T"}],
                                  "mensuales": [{"dia": raro, "texto": "T"}],
                                  "cuentas_atras": [{"fecha": raro, "texto": "T"}]}):
                    resultado = recordatorios.generar(contexto(opciones))
                    self.assertTrue(resultado is None or isinstance(resultado, dict))

    def test_hoy_raro(self):
        opciones = {"cuentas_atras": [{"fecha": "9999-12-31", "texto": "Lejos"}]}
        for hoy in (None, "hoy", datetime(2026, 12, 22, 9, 0)):
            with self.subTest(hoy=hoy):
                self.assertIn("Lejos", recordatorios.generar(contexto(opciones, hoy=hoy))["texto"])

    def test_listas_enormes(self):
        opciones = {"semanales": [{"dia": "martes", "texto": "X"}] * 500}
        resultado = recordatorios.generar(contexto(opciones))
        self.assertTrue(any("más de 100 entradas" in a for a in resultado["avisos"]))


if __name__ == "__main__":
    unittest.main()
