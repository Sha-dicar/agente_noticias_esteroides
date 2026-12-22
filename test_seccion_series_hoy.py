"""Tests de la sección series_hoy (sin red: la descarga es falsa)."""

import re
import unittest
from datetime import date, datetime

import telegram_texto
from secciones import series_hoy


HOY = date(2026, 12, 22)
ETIQUETAS_PERMITIDAS = {"b", "i", "u", "s", "code", "pre", "a", "blockquote", "tg-spoiler"}


def emision_web(nombre, temporada, episodio, plataforma, peso=60, nota=None,
                tipo="Scripted", id_serie=None):
    """Una emisión de /schedule/web (la serie va en _embedded.show)."""
    return {
        "season": temporada, "number": episodio,
        "url": "https://www.tvmaze.com/episodes/1/x",
        "_embedded": {"show": {
            "id": id_serie or abs(hash(nombre)) % 100000, "name": nombre, "type": tipo,
            "weight": peso, "rating": {"average": nota},
            "webChannel": {"name": plataforma}, "network": None,
            "url": f"https://www.tvmaze.com/shows/1/{nombre.lower().replace(' ', '-')}",
        }},
    }


def emision_tv(nombre, temporada, episodio, cadena, peso=60, nota=None, tipo="Scripted"):
    """Una emisión de /schedule?country=US (la serie va en show)."""
    return {
        "season": temporada, "number": episodio,
        "show": {"id": abs(hash(nombre)) % 100000 + 1, "name": nombre, "type": tipo,
                 "weight": peso, "rating": {"average": nota}, "network": {"name": cadena},
                 "webChannel": None, "url": "https://www.tvmaze.com/shows/2/tv"},
    }


WEB = [
    emision_web("Serie Nueva", 1, 1, "Netflix", peso=70),
    emision_web("Vuelve Temporada", 3, 1, "HBO Max", peso=80, nota=8.1),
    emision_web("Muy Popular", 2, 5, "Hulu", peso=100, nota=7.0),
    emision_web("Desconocida", 1, 4, "Plataforma X", peso=20),
    emision_web("Telediario", 2026, 250, "CBS News", peso=99, tipo="News"),
    emision_web("Maratón", 1, 1, "BBC iPlayer", peso=95, id_serie=777),
    emision_web("Maratón", 1, 2, "BBC iPlayer", peso=95, id_serie=777),
    emision_web("Maratón", 1, 3, "BBC iPlayer", peso=95, id_serie=777),
]
TV = [
    emision_tv("Culebrón", 67, 234, "ABC", peso=99),
    emision_tv("Programa Diario", 2026, 1, "NBC", peso=99),
    emision_tv("Tertulia", 5, 3, "CBS", peso=99, tipo="Talk Show"),
    emision_tv("Drama de Cadena", 4, 7, "NBC", peso=90, nota=7.5),
]


def contexto(web=None, tv=None, fallo_web=None, fallo_tv=None, opciones=None, hoy=HOY):
    """ctx falso: según la URL devuelve la parrilla web o la de TV."""
    def descargar_json(url):
        if "schedule/web" in url:
            return (None, fallo_web) if fallo_web else (web, None)
        return (None, fallo_tv) if fallo_tv else (tv, None)

    return {"hoy": hoy, "ahora": datetime(2026, 12, 22, 15, 17), "momento": "tarde",
            "opciones": {} if opciones is None else opciones,
            "descargar_json": descargar_json, "descargar_texto": lambda url: (None, "no")}


def etiquetas(texto):
    return {e.lower() for e in re.findall(r"</?([a-zA-Z-]+)", texto)}


class TestSeriesHoy(unittest.TestCase):
    def test_caso_normal(self):
        resultado = series_hoy.generar(contexto(WEB, TV))
        texto = resultado["texto"]
        self.assertEqual(resultado["avisos"], [])
        # Los estrenos van primero y se marcan.
        self.assertIn("🆕", texto)
        self.assertIn("estreno de la serie", texto)
        self.assertIn("estreno de la temporada 3", texto)
        self.assertLess(texto.index("Serie Nueva"), texto.index("Muy Popular"))
        # Se descartan noticias, tertulias, programas diarios y culebrones.
        for fuera in ("Telediario", "Tertulia", "Programa Diario", "Culebrón", "Desconocida"):
            self.assertNotIn(fuera, texto)
        # Los episodios de la misma serie se agrupan en una línea.
        self.assertEqual(texto.count("Maratón"), 1)
        self.assertIn("T1·E1-3", texto)
        self.assertIn("Netflix", texto)
        self.assertIn("https://www.tvmaze.com/shows/", texto)
        # Como mucho 5 series.
        self.assertLessEqual(texto.count("\n• "), 5)
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)
        self.assertTrue(etiquetas(texto) <= ETIQUETAS_PERMITIDAS)

    def test_puntuacion_y_criterio(self):
        serie = {"episodios": [1], "temporada": 1, "peso": 50, "nota": None, "plataforma": "Netflix"}
        otra = {"episodios": [5], "temporada": 2, "peso": 100, "nota": 9.0, "plataforma": "Hulu"}
        self.assertGreater(series_hoy.puntuacion(serie), series_hoy.puntuacion(otra))

    def test_maximo_configurable(self):
        texto = series_hoy.generar(contexto(WEB, TV, opciones={"maximo": 2}))["texto"]
        self.assertEqual(texto.count("\n• "), 2)
        # Valores raros de "maximo" usan el de por defecto o se acotan.
        for raro in ("muchos", None, -3, 999, float("nan"), [1]):
            with self.subTest(raro=raro):
                self.assertIsNotNone(series_hoy.generar(contexto(WEB, TV, opciones={"maximo": raro})))

    def test_nombres_largos_no_desbordan_el_mensaje(self):
        largas = [emision_web("N" * 200 + str(i), 12, 1, "P" * 100, peso=100, nota=9.9, id_serie=i + 1)
                  for i in range(20)]
        texto = series_hoy.generar(contexto(largas, [], opciones={"maximo": 8}))["texto"]
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200 - 20)
        self.assertGreaterEqual(texto.count("\n• "), 1)
        self.assertTrue(texto.endswith("</i>"))  # el pie de la fuente sigue al final

    def test_red_caida(self):
        resultado = series_hoy.generar(contexto(fallo_web="timeout", fallo_tv="HTTP 503"))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(len(resultado["avisos"]), 2)
        self.assertIn("TVmaze (streaming): timeout", resultado["avisos"])

    def test_una_fuente_caida(self):
        resultado = series_hoy.generar(contexto(web=WEB, fallo_tv="HTTP 500"))
        self.assertIn("Serie Nueva", resultado["texto"])
        self.assertEqual(resultado["avisos"], ["TVmaze (TV de EE. UU.): HTTP 500"])

    def test_sin_series_devuelve_none(self):
        self.assertIsNone(series_hoy.generar(contexto([], [])))

    def test_escapado(self):
        mala = [emision_web("<b>Serie</b> & Co", 1, 1, "Net<flix>", peso=90)]
        mala[0]["_embedded"]["show"]["url"] = "javascript:alert(1)"
        texto = series_hoy.generar(contexto(mala, []))["texto"]
        self.assertIn("&lt;b&gt;Serie&lt;/b&gt; &amp; Co", texto)
        self.assertIn("Net&lt;flix&gt;", texto)
        self.assertNotIn("javascript", texto)

    def test_datos_mal_formados(self):
        resultado = series_hoy.generar(contexto({"no": "lista"}, "texto"))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(len(resultado["avisos"]), 2)
        self.assertTrue(all("formato inesperado" in a for a in resultado["avisos"]))


class TestRobustez(unittest.TestCase):
    """La sección nunca debe lanzar excepciones, venga lo que venga."""

    RAROS = [None, [], {}, "", "x", 5, -1, 3.5, True, float("nan"), float("inf"), 1e300,
             ["a"], {"a": 1}]

    def test_campos_de_tipos_inesperados(self):
        for raro in self.RAROS:
            with self.subTest(raro=raro):
                web = [raro,
                       {"season": raro, "number": raro, "_embedded": raro},
                       {"season": raro, "number": raro, "_embedded": {"show": raro}},
                       {"season": raro, "number": raro, "url": raro,
                        "_embedded": {"show": {"id": raro, "name": "Algo", "type": raro,
                                               "weight": raro, "rating": raro,
                                               "webChannel": raro, "network": raro,
                                               "url": raro}}},
                       {"season": 1, "number": 1,
                        "_embedded": {"show": {"name": "Otra", "rating": {"average": raro},
                                               "webChannel": {"name": raro}}}}]
                tv = [raro, {"show": raro}, {"show": {"name": raro}}]
                resultado = series_hoy.generar(contexto(web, tv))
                self.assertTrue(resultado is None or isinstance(resultado, dict))
                resultado = series_hoy.generar(contexto(raro, raro))
                self.assertTrue(resultado is None or isinstance(resultado, dict))

    def test_contexto_raro(self):
        for hoy in (None, "2026-12-22", datetime(2026, 12, 22, 10, 0)):
            with self.subTest(hoy=hoy):
                resultado = series_hoy.generar(contexto(WEB, TV, hoy=hoy))
                self.assertIn("Serie Nueva", resultado["texto"])
        for opciones in ("texto", [1, 2], 5, None):
            with self.subTest(opciones=opciones):
                ctx = contexto(WEB, TV)
                ctx["opciones"] = opciones
                self.assertIsNotNone(series_hoy.generar(ctx)["texto"])


if __name__ == "__main__":
    unittest.main()
