"""Pruebas de la sección acertijo (sin red: todo se genera por código)."""

import re
import unittest
from datetime import date, timedelta
from unittest import mock

import telegram_texto
from secciones import acertijo as seccion


HOY = date(2026, 12, 22)
ETIQUETAS_PERMITIDAS = {"b", "i", "u", "s", "code", "pre", "a", "blockquote", "tg-spoiler"}


def ctx(hoy=HOY):
    return {"hoy": hoy, "momento": "tarde", "opciones": {}, "radar": None,
            "registro": None, "seguidos": []}


class PruebasAcertijo(unittest.TestCase):
    def test_normal_un_anio_entero(self):
        """365 días seguidos: siempre sale, con spoiler y sin avisos."""
        tipos = set()
        for i in range(365):
            hoy = HOY + timedelta(days=i)
            resultado = seccion.generar(ctx(hoy))
            texto = resultado["texto"]
            self.assertEqual(resultado["avisos"], [], hoy)
            self.assertEqual(texto.count("<tg-spoiler>"), 1)
            self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)
            etiquetas = set(re.findall(r"</?([a-z-]+)", texto))
            self.assertLessEqual(etiquetas, ETIQUETAS_PERMITIDAS)
            tipos.add(texto.split("Hoy toca: ", 1)[1].split("<", 1)[0])
        self.assertEqual(len(tipos), 5)

    def test_rueda_de_tipos(self):
        vistos = [seccion.tipo_del_dia(HOY + timedelta(days=i)) for i in range(5)]
        self.assertEqual(sorted(vistos), sorted(seccion.TIPOS))

    def test_determinista(self):
        self.assertEqual(seccion.generar(ctx()), seccion.generar(ctx()))

    def test_ecuacion_verificada(self):
        for i in range(200):
            acertijo = seccion.ecuacion(seccion.comun.aleatorio_del_dia(HOY, str(i)))
            a, op, b, c = re.search(r"(\d+)x (\+|−) (\d+) = (−?\d+)",
                                    acertijo["enunciado"]).groups()
            c = c.replace("−", "-")
            x = int(re.search(r"x = (-?\d+)", acertijo["solucion"]).group(1))
            signo = 1 if op == "+" else -1
            self.assertEqual(int(a) * x + signo * int(b), int(c))

    def test_cuadrado_verificado(self):
        for i in range(100):
            acertijo = seccion.cuadrado_magico(seccion.comun.aleatorio_del_dia(HOY, str(i)))
            filas = re.findall(r"fila \d: ([\d ]+)", acertijo["solucion"])
            cuadrado = [[int(n) for n in fila.split()] for fila in filas]
            self.assertTrue(seccion.es_magico(cuadrado))
            # Los números visibles del dibujo coinciden con la solución.
            dibujo = acertijo["enunciado"].split("<pre>")[1].split("</pre>")[0]
            celdas = [c.strip() for linea in dibujo.split("\n") if "|" in linea
                      for c in linea.split("|")]
            completas = [str(n) for fila in cuadrado for n in fila]
            for celda, numero in zip(celdas, completas):
                self.assertIn(celda, ("?", numero))
            self.assertEqual(celdas.count("?"), 5)

    def test_cripto_verificada(self):
        for i in range(50):
            acertijo = seccion.criptoaritmetica(seccion.comun.aleatorio_del_dia(HOY, str(i)))
            x, y, z = map(int, re.search(r"(\d+) \+ (\d+) = (\d+)",
                                          acertijo["solucion"]).groups())
            self.assertEqual(x + y, z)
        # Un caso hecho a mano: A5 + 5A = 121 → solo A = 6 (65 + 56).
        soluciones = seccion.resolver_cripto(("A5", "5A", "121"))
        self.assertEqual(soluciones, [{"A": 6}])
        # Ambiguo: AB + BA = 99 tiene varias soluciones.
        self.assertEqual(len(seccion.resolver_cripto(("AB", "BA", "99"))), 2)

    def test_edades_verificadas(self):
        for i in range(200):
            acertijo = seccion.edades(seccion.comun.aleatorio_del_dia(HOY, str(i)))
            adulto, peque = map(int, re.search(r"tiene (\d+) años y \w+, (\d+)\.",
                                               acertijo["enunciado"]).groups())
            n = int(re.search(r"dentro de (\d+) años", acertijo["solucion"]).group(1))
            veces = 2 if "el doble" in acertijo["enunciado"] else 3
            self.assertEqual(adulto + n, veces * (peque + n))

    def test_series_verificadas(self):
        for i in range(200):
            acertijo = seccion.serie_numerica(seccion.comun.aleatorio_del_dia(HOY, str(i)))
            self.assertRegex(acertijo["enunciado"], r"<code>(\d+, ){6}\?</code>")
            self.assertRegex(acertijo["solucion"], r"^\d+: ")

    def test_reserva_si_falla_un_tipo(self):
        """Si un generador no consigue acertijo, sale una ecuación y un aviso."""
        con_fallo = {tipo: (lambda azar: None) for tipo in seccion.TIPOS}
        with mock.patch.dict(seccion.GENERADORES, con_fallo):
            resultado = seccion.generar(ctx())
        self.assertIn("Hoy toca: ecuación", resultado["texto"])
        self.assertEqual(len(resultado["avisos"]), 1)

    def test_datos_raros(self):
        self.assertIsNone(seccion.generar({"hoy": None}))
        self.assertIsNone(seccion.generar({"hoy": "2026-12-22"}))
        self.assertIsNone(seccion.generar({}))


class PruebasRevisionAcertijo(unittest.TestCase):
    def test_resultado_negativo_con_signo_tipografico(self):
        """'2x − 11 = −5': el menos del resultado es el mismo que el del operador."""
        negativos = 0
        for i in range(400):
            acertijo = seccion.ecuacion(seccion.comun.aleatorio_del_dia(HOY, f"neg{i}"))
            self.assertNotIn("-", acertijo["enunciado"] + acertijo["solucion"])
            if "= −" in acertijo["enunciado"]:
                negativos += 1
                self.assertIn("= −", acertijo["solucion"])
        self.assertGreater(negativos, 0)  # el caso existe de verdad


if __name__ == "__main__":
    unittest.main()
