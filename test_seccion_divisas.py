"""Tests de la sección divisas (sin red).

Ejecutar: .venv/Scripts/python -B -m unittest test_seccion_divisas -q
"""

import unittest
from datetime import date, datetime

from secciones import divisas


# Respuesta real de Frankfurter (recortada) del 21/12/2026.
SERIE_REAL = {
    "amount": 1.0, "base": "EUR", "start_date": "2026-12-11", "end_date": "2026-12-21",
    "rates": {
        "2026-12-17": {"CHF": 0.9302, "GBP": 0.83848, "JPY": 172.65, "USD": 1.0711},
        "2026-12-21": {"CHF": 0.9277, "GBP": 0.83743, "JPY": 173.05, "USD": 1.0707},
        "2026-12-18": {"CHF": 0.9293, "GBP": 0.83648, "JPY": 172.87, "USD": 1.0704},
    },
}


def contexto(respuesta=None, motivo=None, opciones=None):
    pedidas = []

    def descargar_json(url):
        pedidas.append(url)
        return respuesta, motivo

    ctx = {
        "hoy": date(2026, 12, 21),
        "ahora": datetime(2026, 12, 21, 7, 17),
        "momento": "manana",
        "descargar_json": descargar_json,
        "descargar_texto": lambda url: (None, "no se usa"),
        "opciones": opciones or {},
    }
    return ctx, pedidas


class TestDivisas(unittest.TestCase):
    def test_caso_normal(self):
        ctx, pedidas = contexto(SERIE_REAL)
        resultado = divisas.generar(ctx)
        texto = resultado["texto"]
        self.assertIn("/v1/2026-12-11..?from=EUR&to=USD%2CGBP%2CCHF%2CJPY", pedidas[0])
        # Compara el último día (21) con el anterior (18), aunque lleguen desordenados.
        self.assertIn("lunes 21 de diciembre (vs. viernes 18 de diciembre)", texto)
        self.assertIn("🇺🇸 1 € = <b>1,0707 $</b> (USD) ↑ 0,03 %", texto)
        self.assertIn("🇨🇭 1 € = <b>0,9277 CHF</b> ↓ 0,17 %", texto)
        self.assertIn("🇯🇵 1 € = <b>173,05 ¥</b> (JPY) ↑ 0,10 %", texto)
        self.assertIn("no es una recomendación de inversión", texto)
        # El orden es el de las monedas pedidas.
        self.assertLess(texto.index("USD"), texto.index("GBP"))
        self.assertEqual(resultado["avisos"], [])

    def test_un_solo_dia_sin_variacion(self):
        datos = {"rates": {"2026-12-21": {"USD": 1.07}}}
        texto = divisas.generar(contexto(datos)[0])["texto"]
        self.assertIn("1,0700 $", texto)
        self.assertNotIn("↑", texto)
        self.assertNotIn("vs.", texto)

    def test_sin_cambio(self):
        datos = {"rates": {"2026-12-18": {"USD": 1.07}, "2026-12-21": {"USD": 1.07}}}
        self.assertIn("= 0,00 %", divisas.generar(contexto(datos)[0])["texto"])

    def test_opciones_monedas(self):
        ctx, pedidas = contexto(
            {"rates": {"2026-12-21": {"MXN": 20.5, "XYZ": 2.5}}},
            opciones={"monedas": ["mxn", "EUR", "<b>", "XYZ", "mxn"]},
        )
        texto = divisas.generar(ctx)["texto"]
        self.assertIn("to=MXN%2CXYZ", pedidas[0])
        self.assertIn("🇲🇽 1 € = <b>20,50 $</b> (MXN)", texto)
        self.assertIn("💶 1 € = <b>2,5000 XYZ</b>", texto)

    def test_red_caida(self):
        resultado = divisas.generar(contexto(motivo="Timeout de 15 segundos.")[0])
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["Timeout de 15 segundos."])

    def test_datos_vacios_o_raros(self):
        for raro in (None, {}, [], "x", {"rates": []}, {"rates": {"no-fecha": {"USD": 1}}},
                     {"rates": {"2026-12-21": "x"}}):
            resultado = divisas.generar(contexto(raro)[0])
            self.assertIsNone(resultado["texto"], raro)
            self.assertIn("sin tipos", resultado["avisos"][0])

    def test_valores_raros_se_saltan(self):
        datos = {"rates": {"2026-12-18": {"USD": "<b>", "GBP": 0.8},
                           "2026-12-21": {"USD": "<script>", "GBP": 0.84, "CHF": -1, "JPY": True}}}
        texto = divisas.generar(contexto(datos)[0])["texto"]
        self.assertNotIn("script", texto)
        self.assertNotIn("USD", texto)
        self.assertIn("GBP", texto)
        self.assertIn("↑ 5,00 %", texto)

    def test_ninguna_moneda_con_tipo(self):
        resultado = divisas.generar(contexto({"rates": {"2026-12-21": {"AAA": 1}}})[0])
        self.assertIsNone(resultado["texto"])
        self.assertTrue(resultado["avisos"])

    def test_contrato(self):
        self.assertEqual(divisas.DIAS_SEMANA, (0, 1, 2, 3, 4))


    def test_opciones_y_tipos_absurdos(self):
        """Opciones de tipo raro y tipos NaN/infinitos/absurdos no rompen ni salen."""
        self.assertEqual(divisas.monedas_validas({"monedas": 5}), divisas.MONEDAS_POR_DEFECTO)
        self.assertEqual(divisas.monedas_validas({"monedas": "usd"}), ["USD"])
        self.assertEqual(divisas.monedas_validas(None), divisas.MONEDAS_POR_DEFECTO)
        for valor in (float("nan"), float("inf"), 1e300, 1e-300, 0):
            self.assertIsNone(divisas.numero_valido(valor), valor)
        datos = {"rates": {"2026-12-18": {"USD": 1e-300, "GBP": 0.8},
                           "2026-12-21": {"USD": float("inf"), "GBP": 0.84}}}
        texto = divisas.generar(contexto(datos)[0])["texto"]
        self.assertNotIn("inf", texto.replace("informativo", ""))
        self.assertNotIn("USD", texto)
        self.assertIn("GBP", texto)

    def test_sin_consejos_de_inversion(self):
        texto = divisas.generar(contexto(SERIE_REAL)[0])["texto"].lower()
        self.assertIn("no es una recomendación de inversión", texto)
        for palabra in ("compra", "vende", "invierte", "aprovecha"):
            self.assertNotIn(palabra, texto)

if __name__ == "__main__":
    unittest.main()
