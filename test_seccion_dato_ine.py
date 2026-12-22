"""Pruebas de la sección dato_ine (sin red, con respuestas inventadas del INE)."""

import unittest
from datetime import date

import telegram_texto
from secciones import dato_ine as seccion


HOY = date(2026, 12, 21)  # lunes


def serie(codigo, nombre, datos):
    return {"COD": codigo, "Nombre": nombre, "Data": [
        {"Fecha": 0, "FK_TipoDato": 1, "FK_Periodo": p, "Anyo": a, "Valor": v,
         "Secreto": False} for a, p, v in datos]}


RESPUESTAS = {
    "IPC290750": serie("IPC290750", "Nacional. Índice general. Variación anual.",
                       [(2026, 10, 4.9), (2026, 11, 4.0)]),
    "EPA452434": serie("EPA452434", "Tasa de paro. Total Nacional.",
                       [(2026, 20, 9.87), (2026, 21, 10.18)]),
}


def ctx(respuestas=RESPUESTAS, fallos=None, opciones=None, hoy=HOY):
    fallos = fallos or {}

    def descargar_json(url):
        codigo = url.split("DATOS_SERIE/")[1].split("?")[0]
        ctx.urls.append(url)
        if codigo in fallos:
            return None, fallos[codigo]
        return respuestas.get(codigo), None

    ctx.urls = []
    return {"hoy": hoy, "momento": "manana", "opciones": opciones or {},
            "descargar_json": descargar_json, "descargar_texto": None,
            "radar": None, "registro": None, "seguidos": []}


class PruebasDatoIne(unittest.TestCase):
    def test_normal(self):
        resultado = seccion.generar(ctx())
        texto = resultado["texto"]
        self.assertEqual(resultado["avisos"], [])
        self.assertIn("IPC general (variación anual)</b>: 4,0 % en noviembre de 2026", texto)
        self.assertIn("↘️ −0,9 puntos respecto a octubre de 2026", texto)
        self.assertIn("Tasa de paro (EPA)</b>: 10,18 % en el tercer trimestre de 2026", texto)
        self.assertIn("↗️ +0,31 puntos respecto al segundo trimestre de 2026", texto)
        self.assertIn("Solo informativo", texto)
        self.assertIn("DATOS_SERIE/IPC290750?nult=2", ctx.urls[0])
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)

    def test_orden_descendente_y_sin_cambios(self):
        # DATOS_TABLA devuelve los datos al revés: se ordenan igual.
        respuestas = {"IPC290750": serie("IPC290750", "x", [(2026, 11, 3.0), (2026, 10, 3.0)]),
                      "EPA452434": serie("EPA452434", "x", [(2026, 21, 10.0)])}
        texto = seccion.generar(ctx(respuestas))["texto"]
        self.assertIn("3,0 % en noviembre de 2026\n   ➡️ sin cambios respecto a octubre", texto)
        self.assertIn("10,00 % en el tercer trimestre de 2026\n<i>", texto)  # sin anterior

    def test_serie_antigua_avisa(self):
        respuestas = dict(RESPUESTAS, IPC290750=serie("IPC290750", "x",
                                                      [(2025, 11, 3.0), (2025, 12, 2.9)]))
        resultado = seccion.generar(ctx(respuestas))
        self.assertIn("diciembre de 2025", resultado["texto"])
        self.assertIn("¿serie sin actualizar?", resultado["avisos"][0])

    def test_red_caida(self):
        resultado = seccion.generar(ctx(fallos={"IPC290750": "HTTP 500", "EPA452434": "timeout"}))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(len(resultado["avisos"]), 2)
        resultado = seccion.generar(ctx(fallos={"EPA452434": "timeout"}))
        self.assertIn("IPC", resultado["texto"])
        self.assertEqual(resultado["avisos"], ["INE EPA452434: timeout"])

    def test_datos_raros(self):
        for raro in [None, [], {}, {"Data": None}, {"Data": [None, 5]},
                     {"Data": [{"Anyo": "2026", "FK_Periodo": 1, "Valor": 1.0},
                               {"Anyo": 2026, "FK_Periodo": True, "Valor": 1.0},
                               {"Anyo": 2026, "FK_Periodo": 1, "Valor": None},
                               {"Anyo": 2026, "FK_Periodo": 1, "Valor": 2.0, "Secreto": True}]}]:
            resultado = seccion.generar(ctx({"IPC290750": raro, "EPA452434": raro}))
            self.assertIsNone(resultado["texto"])
            self.assertEqual(len(resultado["avisos"]), 2)
        # Periodo desconocido: se muestra solo el año.
        respuestas = dict(RESPUESTAS, IPC290750=serie("IPC290750", "x", [(2026, 28, 3.1)]))
        self.assertIn("3,1 % en 2026", seccion.generar(ctx(respuestas))["texto"])

    def test_opciones_y_escapado(self):
        opciones = {"series": [{"codigo": "ipc290750", "nombre": "IPC <b>raro</b> & más"},
                               {"codigo": "../../etc", "nombre": "malo"},
                               {"codigo": "EPA1?x=1"}, "no es dict"]}
        texto = seccion.generar(ctx(opciones=opciones))["texto"]
        self.assertIn("IPC &lt;b&gt;raro&lt;/b&gt; &amp; más", texto)
        self.assertNotIn("malo", texto)
        self.assertEqual(len(ctx.urls), 1)  # solo la serie con código válido
        # Opciones sin series válidas: las de por defecto.
        self.assertEqual(seccion.series_pedidas({"series": [{"codigo": "x"}]}),
                         seccion.SERIES_POR_DEFECTO)
        self.assertEqual(seccion.series_pedidas({"series": "IPC"}), seccion.SERIES_POR_DEFECTO)

    def test_contrato(self):
        self.assertEqual(seccion.DIAS_SEMANA, (0,))
        self.assertEqual(seccion.MOMENTOS, ("manana",))
        self.assertIsNone(seccion.generar({"hoy": None}))


class PruebasRevisionDatoIne(unittest.TestCase):
    def test_nan_e_infinito_no_son_datos(self):
        for raro in (float("nan"), float("inf"), float("-inf")):
            respuestas = {"IPC290750": serie("IPC290750", "x", [(2026, 10, 4.9), (2026, 11, raro)]),
                          "EPA452434": serie("EPA452434", "x", [(2026, 21, raro)])}
            resultado = seccion.generar(ctx(respuestas))
            # IPC: se queda con octubre (el único dato válido); EPA: sin datos.
            self.assertIn("4,9 % en octubre de 2026", resultado["texto"])
            self.assertNotIn("nan %", resultado["texto"])
            self.assertNotIn("inf %", resultado["texto"])
            self.assertIn("INE EPA452434: respuesta sin datos", resultado["avisos"])

    def test_nombre_periodo_y_preposicion(self):
        self.assertEqual(seccion.nombre_periodo(2026, 21), "el tercer trimestre de 2026")
        self.assertEqual(seccion.respecto_a("el segundo trimestre de 2026"),
                         "respecto al segundo trimestre de 2026")
        self.assertEqual(seccion.respecto_a("octubre de 2026"), "respecto a octubre de 2026")


if __name__ == "__main__":
    unittest.main()
