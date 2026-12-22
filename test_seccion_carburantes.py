"""Tests de la sección carburantes (sin red).

Los datos imitan el formato documentado del servicio REST del Ministerio:
precios como texto con coma decimal y vacíos si no se vende ese combustible.

Ejecutar: .venv/Scripts/python -B -m unittest test_seccion_carburantes -q
"""

import unittest
from datetime import date, datetime

from secciones import carburantes


def estacion(rotulo, direccion, municipio, gasolina, gasoleo):
    return {
        "C.P.": "28001", "Dirección": direccion, "Horario": "L-D: 24H",
        "Localidad": municipio.upper(), "Municipio": municipio, "Provincia": "MADRID",
        "Precio Gasolina 95 E5": gasolina, "Precio Gasoleo A": gasoleo,
        "Precio Gasolina 98 E5": "", "Rótulo": rotulo, "IDProvincia": "28",
    }


RESPUESTA = {
    "Fecha": "21/12/2026 8:12:34",
    "ListaEESSPrecio": [
        estacion("REPSOL", "CALLE ALCALÁ, 23", "Madrid", "1,509", "1,459"),
        estacion("BALLENOIL", "AVENIDA DE ANDALUCÍA, KM 9", "Madrid", "1,389", "1,329"),
        estacion("PLENOIL", "CALLE MAYOR, 1", "Getafe", "1,399", "1,339"),
        estacion("CEPSA", "PASEO DEL PRADO, 2", "Madrid", "1,559", ""),
        estacion("<b>Raro & Cía</b>", "CALLE <script>", "Alcalá de Henares", "1,419", "1,349"),
        estacion("ERROR", "CALLE CERO", "Madrid", "0,000", "abc"),
    ],
    "Nota": "Archivo de todos los productos en todas las estaciones de servicio.",
    "ResultadoConsulta": "OK",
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


class TestCarburantes(unittest.TestCase):
    def test_caso_normal(self):
        ctx, pedidas = contexto(RESPUESTA)
        resultado = carburantes.generar(ctx)
        texto = resultado["texto"]
        self.assertTrue(pedidas[0].endswith("/FiltroProvincia/28"))
        self.assertIn("Madrid · lunes 21 de diciembre", texto)
        # Media de gasolina 95: (1,509+1,389+1,399+1,559+1,419)/5 = 1,455.
        self.assertIn("<b>Gasolina 95</b>: media 1,455 €/l (5 gasolineras)", texto)
        # Media de gasóleo A: (1,459+1,329+1,339+1,349)/4 = 1,369.
        self.assertIn("<b>Gasóleo A</b>: media 1,369 €/l (4 gasolineras)", texto)
        # La más barata va primero y la dirección se pasa a formato título.
        self.assertIn("1,389 € · Ballenoil — Avenida De Andalucía, Km 9 (Madrid)", texto)
        self.assertNotIn("Error", texto)
        self.assertLess(texto.index("Ballenoil"), texto.index("Plenoil"))
        self.assertEqual(resultado["avisos"], [])

    def test_escapado_html(self):
        texto = carburantes.generar(contexto(RESPUESTA)[0])["texto"]
        self.assertIn("&lt;b&gt;Raro &amp; Cía&lt;/b&gt;", texto)
        self.assertNotIn("<script>", texto)

    def test_opciones_provincia_y_municipio(self):
        ctx, pedidas = contexto(RESPUESTA, opciones={"provincia": "8", "municipio": "getafe"})
        texto = carburantes.generar(ctx)["texto"]
        self.assertTrue(pedidas[0].endswith("/FiltroProvincia/08"))
        self.assertIn("getafe ·", texto)
        self.assertIn("(1 gasolineras)", texto)
        self.assertNotIn("Repsol", texto)

    def test_provincia_invalida_usa_madrid(self):
        for mala in ("abc", 99, None):
            ctx, pedidas = contexto(RESPUESTA, opciones={"provincia": mala})
            carburantes.generar(ctx)
            self.assertTrue(pedidas[0].endswith("/FiltroProvincia/28"), mala)

    def test_red_caida(self):
        ctx, _ = contexto(motivo="HTTP 503: Service Unavailable")
        resultado = carburantes.generar(ctx)
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["HTTP 503: Service Unavailable"])

    def test_datos_vacios_o_raros(self):
        for raro in (None, {}, [], "x", {"ListaEESSPrecio": None},
                     {"ListaEESSPrecio": ["x", 3]}):
            resultado = carburantes.generar(contexto(raro)[0])
            self.assertIsNone(resultado["texto"], raro)
            self.assertIn("sin gasolineras", resultado["avisos"][0])

    def test_sin_precios_validos(self):
        datos = {"ListaEESSPrecio": [estacion("A", "B", "Madrid", "", " ")]}
        resultado = carburantes.generar(contexto(datos)[0])
        self.assertIsNone(resultado["texto"])
        self.assertIn("precios válidos", resultado["avisos"][0])

    def test_leer_precio(self):
        self.assertEqual(carburantes.leer_precio("1,459"), 1.459)
        self.assertIsNone(carburantes.leer_precio(""))
        self.assertIsNone(carburantes.leer_precio(None))
        self.assertIsNone(carburantes.leer_precio("99,9"))

    def test_contrato(self):
        self.assertEqual(carburantes.DIAS_SEMANA, (0, 4))
        self.assertEqual(carburantes.MOMENTOS, ("manana",))


    def test_opciones_y_datos_de_tipo_inesperado(self):
        """Provincia infinita, lista que no es lista u opciones que no son dict."""
        for mala in (float("inf"), float("nan"), [1], {"a": 1}):
            ctx, pedidas = contexto(RESPUESTA, opciones={"provincia": mala})
            carburantes.generar(ctx)
            self.assertTrue(pedidas[0].endswith("/FiltroProvincia/28"), mala)
        for raro in ({"ListaEESSPrecio": 5}, {"ListaEESSPrecio": {"a": 1}},
                     {"ListaEESSPrecio": "abc"}):
            resultado = carburantes.generar(contexto(raro)[0])
            self.assertIsNone(resultado["texto"], raro)
        ctx, pedidas = contexto(RESPUESTA)
        ctx["opciones"] = None
        self.assertIn("Gasolina 95", carburantes.generar(ctx)["texto"])

if __name__ == "__main__":
    unittest.main()
