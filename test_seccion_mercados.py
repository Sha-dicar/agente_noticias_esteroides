"""Tests de la sección mercados (sin red)."""

import unittest
from datetime import date, datetime, timezone

from secciones import mercados

DIA = 86400
BASE = 1797840000  # lunes 21/12/2026 08:00 UTC
HOY = date(2026, 12, 23)


def respuesta(*cierres, moneda="EUR", base=BASE):
    return {"chart": {"result": [{
        "meta": {"currency": moneda, "gmtoffset": 3600},
        "timestamp": [base + i * DIA for i in range(len(cierres))],
        "indicators": {"quote": [{"close": list(cierres)}]},
    }]}}


def generar(datos, motivo=None, valores=(("^IBEX", "IBEX"),), hoy=HOY):
    pedidas = []

    def descargar_json(url):
        pedidas.append(url)
        return (datos(url) if callable(datos) else datos), motivo

    ctx = {"hoy": hoy, "ahora": datetime(2026, 12, 23, 23, 17), "descargar_json": descargar_json,
           "opciones": {"valores": [list(v) for v in valores]} if valores else {}}
    return mercados.generar(ctx), pedidas


class TestMercados(unittest.TestCase):
    def test_subida_con_el_dia_de_referencia(self):
        resultado, pedidas = generar(respuesta(100.0, 102.5, 105.0))
        self.assertIn("IBEX: <b>105,00</b> 🟢 ↑ 2,44 % <i>desde el martes</i>", resultado["texto"])
        self.assertNotIn("cierre del", resultado["texto"])  # es el dato de hoy
        self.assertIn("/chart/%5EIBEX?", pedidas[0])

    def test_un_dia_en_blanco_se_salta_y_se_dice(self):
        # Caso real: Yahoo devolvió None el martes 22.
        texto = generar(respuesta(19138.5, None, 19464.3))[0]["texto"]
        self.assertIn("<b>19.464</b> 🟢 ↑ 1,70 % <i>desde el lunes</i>", texto)

    def test_bajada_e_igual(self):
        self.assertIn("🔴 ↓ 50,00 %", generar(respuesta(10, 5))[0]["texto"])
        self.assertIn("⚪ = 0,00 %", generar(respuesta(10, 10))[0]["texto"])

    def test_la_moneda_solo_en_lo_que_no_es_indice(self):
        texto = generar(respuesta(3600, 3630.7, moneda="USD"), valores=[("GC=F", "Oro")])[0]["texto"]
        self.assertIn("<b>3.631 $</b>", texto)

    def test_un_valor_que_falla_no_tapa_a_los_demas(self):
        def datos(url):
            return respuesta(1, 2) if "MAL" not in url else {"chart": {"result": None}}
        resultado, _ = generar(datos, valores=[("MAL", "Malo"), ("^OK", "Bueno")])
        # Un cambio del 100 % se considera dato roto.
        self.assertIsNone(resultado["texto"])
        self.assertEqual(len(resultado["avisos"]), 2)
        resultado, _ = generar(lambda u: respuesta(10, 11) if "OK" in u else [],
                               valores=[("MAL", "Malo"), ("^OK", "Bueno")])
        self.assertIn("Bueno", resultado["texto"])
        self.assertEqual(resultado["avisos"], ["Malo: sin datos suficientes"])

    def test_bolsa_cerrada_hace_dias_no_sale(self):
        self.assertIsNone(generar(respuesta(10, 11), hoy=date(2026, 12, 28))[0])

    def test_dice_que_bolsa_no_ha_abierto_hoy(self):
        # Navidad: el IBEX cerró el jueves 24 y el bitcoin no descansa.
        def serie(*dias):
            horas = [int(datetime(2026, 12, d, 8, tzinfo=timezone.utc).timestamp()) for d in dias]
            return {"chart": {"result": [{"meta": {"currency": "EUR"}, "timestamp": horas,
                    "indicators": {"quote": [{"close": [100 + d for d in dias]}]}}]}}
        texto = mercados.generar({
            "hoy": date(2026, 12, 25),
            "opciones": {"valores": [["^IBEX", "IBEX"], ["BTC-EUR", "Bitcoin"]]},
            "descargar_json": lambda url: (serie(24, 25, 26) if "BTC" in url else serie(23, 24), None),
        })["texto"].splitlines()
        self.assertTrue(texto[0].endswith("<i>(cierre del jueves)</i>"))
        self.assertIn("<b>125,00 €</b>", texto[1])  # el del 25, no el del 26
        self.assertNotIn("cierre del", texto[1])

    def test_datos_raros_y_sin_red(self):
        horas_de_texto = respuesta(1, 2)
        horas_de_texto["chart"]["result"][0]["timestamp"] = ["x", None]
        for datos in (None, [], {}, {"chart": {}}, respuesta(), respuesta(5), respuesta("x", None),
                      respuesta(float("nan"), 5), respuesta(-1, 0),
                      respuesta(1, 2, base=1e30), horas_de_texto):
            with self.subTest(datos=datos):
                self.assertIsNone(generar(datos)[0]["texto"])
        self.assertEqual(generar(None, "timeout")[0]["avisos"], ["IBEX: timeout"])

    def test_opciones_malas_usan_las_de_por_defecto(self):
        for valores in (None, "x", [], [["a"]], [[1, 2]], [["", "x"]]):
            with self.subTest(valores=valores):
                self.assertEqual(mercados.valores_validos({"valores": valores}),
                                 mercados.VALORES_POR_DEFECTO)

    def test_escapa_el_nombre(self):
        self.assertIn("&lt;b&gt;", generar(respuesta(10, 11), valores=[("^X", "<b>")])[0]["texto"])


if __name__ == "__main__":
    unittest.main()
