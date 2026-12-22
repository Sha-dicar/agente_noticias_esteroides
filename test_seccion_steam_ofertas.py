"""Tests de la sección steam_ofertas (sin red: la descarga es falsa)."""

import re
import unittest
from datetime import date, datetime

import telegram_texto
from secciones import steam_ofertas


HOY = date(2026, 12, 25)  # viernes
ETIQUETAS_PERMITIDAS = {"b", "i", "u", "s", "code", "pre", "a", "blockquote", "tg-spoiler"}
# 4 de enero de 2027 a mediodía (hora local del equipo, como la sección).
FIN = int(datetime(2027, 1, 4, 12, 0).timestamp())


def juego(id_juego, nombre, descuento, final, original, fin=FIN, moneda="EUR"):
    """Un juego de "specials" como los de la respuesta real de Steam."""
    return {"id": id_juego, "type": 0, "name": nombre, "discounted": True,
            "discount_percent": descuento, "original_price": original,
            "final_price": final, "currency": moneda, "discount_expiration": fin}


DATOS = {
    "specials": {"id": "cat_specials", "name": "Ofertas", "items": [
        juego(1091500, "Cyberpunk 2077", 70, 1799, 5999),
        juego(1174180, "Red Dead Redemption 2", 75, 1499, 5999),
        juego(1091500, "Cyberpunk 2077", 70, 1799, 5999),        # repetido
        juego(10, "Sin descuento", 0, 1000, 1000),               # no es oferta
        juego(11, "En dólares", 50, 500, 1000, moneda="USD"),    # otra moneda
        juego(361420, "ASTRONEER", 90, 299, 2999),
        juego(12, "Gratis hoy", 100, 0, 1999),
        juego(13, "Juego 5", 10, 900, 1000),
        juego(14, "Juego 6 (sobra)", 20, 800, 1000),
    ]},
    "top_sellers": {},
}


def contexto(datos=None, fallo=None, hoy=HOY):
    def descargar_json(url):
        return (None, fallo) if fallo else (datos, None)

    return {"hoy": hoy, "ahora": datetime(2026, 12, 25, 15, 17), "momento": "tarde",
            "opciones": {}, "descargar_json": descargar_json,
            "descargar_texto": lambda url: (None, "no")}


def etiquetas(texto):
    return {e.lower() for e in re.findall(r"</?([a-zA-Z-]+)", texto)}


class TestSteamOfertas(unittest.TestCase):
    def test_caso_normal(self):
        resultado = steam_ofertas.generar(contexto(DATOS))
        texto = resultado["texto"]
        self.assertEqual(resultado["avisos"], [])
        self.assertIn("Cyberpunk 2077", texto)
        self.assertEqual(texto.count("Cyberpunk 2077"), 1)
        # Céntimos → euros con coma decimal; el original, tachado.
        self.assertIn("17,99 €", texto)
        self.assertIn("<s>59,99 €</s>", texto)
        self.assertIn("-70 %", texto)
        self.assertIn("2,99 €", texto)
        self.assertIn("gratis", texto)
        self.assertIn('href="https://store.steampowered.com/app/1091500/"', texto)
        self.assertIn("hasta el 4 de enero", texto)
        # Fuera: sin descuento, otra moneda y el sexto válido.
        for fuera in ("Sin descuento", "En dólares", "sobra"):
            self.assertNotIn(fuera, texto)
        self.assertEqual(texto.count("\n• "), 5)
        # Se respeta el orden en que Steam destaca los juegos.
        self.assertLess(texto.index("Cyberpunk"), texto.index("ASTRONEER"))
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)
        self.assertTrue(etiquetas(texto) <= ETIQUETAS_PERMITIDAS)

    def test_contrato(self):
        self.assertEqual(steam_ofertas.DIAS_SEMANA, (4, 5))
        self.assertEqual(steam_ofertas.MOMENTOS, ("tarde",))

    def test_red_caida(self):
        resultado = steam_ofertas.generar(contexto(fallo="HTTP 429"))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["Steam: HTTP 429"])

    def test_sin_ofertas_devuelve_none(self):
        self.assertIsNone(steam_ofertas.generar(contexto({"specials": {"items": []}})))
        self.assertIsNone(steam_ofertas.generar(contexto({})))

    def test_formato_inesperado(self):
        resultado = steam_ofertas.generar(contexto(["lista"]))
        self.assertEqual(resultado["avisos"], ["Steam: respuesta con formato inesperado"])

    def test_escapado(self):
        datos = {"specials": {"items": [juego("5", "<b>Juego</b> & 'Co'", 50, 500, 1000)]}}
        texto = steam_ofertas.generar(contexto(datos))["texto"]
        self.assertIn("&lt;b&gt;Juego&lt;/b&gt; &amp; 'Co'", texto)
        self.assertIn("/app/5/", texto)

    def test_euros_con_formato_espanol(self):
        self.assertEqual(steam_ofertas.euros(3899), "38,99 €")
        self.assertEqual(steam_ofertas.euros(123456), "1.234,56 €")
        self.assertEqual(steam_ofertas.euros(5), "0,05 €")
        self.assertEqual(steam_ofertas.euros(0), "gratis")

    def test_no_muestra_juegos_sin_descuento_real(self):
        # Steam a veces marca un porcentaje pero el precio no baja (o sube).
        datos = {"specials": {"items": [
            juego(1, "Mismo precio", 50, 1000, 1000),
            juego(2, "Sube", 10, 1200, 1000),
            juego(3, "Sin porcentaje", None, 500, 1000),
            juego(4, "Negativo", -20, 500, 1000),
        ]}}
        self.assertIsNone(steam_ofertas.generar(contexto(datos)))

    def test_oferta_caducada_no_muestra_fecha(self):
        pasado = int(datetime(2026, 12, 1, 12, 0).timestamp())
        datos = {"specials": {"items": [juego(1, "Viejo", 50, 500, 1000, fin=pasado)]}}
        texto = steam_ofertas.generar(contexto(datos))["texto"]
        self.assertNotIn("hasta el", texto)


class TestRobustez(unittest.TestCase):
    RAROS = [None, [], {}, "", "x", 0, -5, 3.5, True, float("nan"), float("inf"),
             1e300, -1e300, 10 ** 30, ["a"], {"a": 1}]

    def test_campos_de_tipos_inesperados(self):
        for raro in self.RAROS:
            with self.subTest(raro=raro):
                for datos in ({"specials": raro},
                              {"specials": {"items": raro}},
                              {"specials": {"items": [raro]}},
                              {"specials": {"items": [juego(raro, raro, raro, raro, raro, raro, raro)]}},
                              {"specials": {"items": [juego(1, "A", 50, 500, 1000, fin=raro)]}},
                              {"specials": {"items": [juego(1, "A", 50, raro, 1000)]}},
                              {"specials": {"items": [juego(1, "A", raro, 500, 1000)]}}):
                    resultado = steam_ofertas.generar(contexto(datos))
                    self.assertTrue(resultado is None or isinstance(resultado, dict))
                resultado = steam_ofertas.generar(contexto(raro))
                self.assertTrue(resultado is None or isinstance(resultado, dict))

    def test_hoy_raro(self):
        for hoy in (None, "ayer", datetime(2026, 12, 25, 10, 0)):
            with self.subTest(hoy=hoy):
                self.assertIn("Cyberpunk", steam_ofertas.generar(contexto(DATOS, hoy=hoy))["texto"])


if __name__ == "__main__":
    unittest.main()
