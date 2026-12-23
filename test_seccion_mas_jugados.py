"""Tests de la sección mas_jugados (sin red)."""

import unittest
from datetime import date

from secciones import mas_jugados


def fila(puesto, appid, anterior=None, jugadores=1000):
    datos = {"rank": puesto, "appid": appid, "peak_in_game": jugadores}
    if anterior is not None:
        datos["last_week_rank"] = anterior
    return datos


def generar(ranking, motivo=None, sin_ficha=()):
    def descargar_json(url):
        if "GetMostPlayedGames" in url:
            return ranking, motivo
        appid = url.split("appids=")[1].split("&")[0]
        if int(appid) in sin_ficha:
            return {appid: {"success": False}}, None
        return {appid: {"success": True, "data": {"name": f"Juego <{appid}>"}}}, None
    if isinstance(ranking, list):
        ranking = {"response": {"ranks": ranking}}
    return mas_jugados.generar({"hoy": date(2026, 12, 27), "opciones": {},
                                "descargar_json": descargar_json})


class TestMasJugados(unittest.TestCase):
    def test_puestos_y_movimientos(self):
        texto = generar([fila(1, 730, 1, 1211235), fila(2, 5, 4), fila(3, 6, 2), fila(4, 7)])["texto"]
        self.assertIn('1. <b><a href="https://store.steampowered.com/app/730/">Juego &lt;730&gt;</a></b> '
                      "· 1.211.235 jugadores <i>(=)</i>", texto)
        self.assertIn("(↑2)", texto)
        self.assertIn("(↓1)", texto)
        self.assertIn("(🆕)", texto)

    def test_sin_ficha_se_salta_y_se_completa_hasta_siete(self):
        texto = generar([fila(i, i) for i in range(1, 15)], sin_ficha=(2, 3))["texto"]
        self.assertEqual(texto.count("jugadores <i>"), 7)
        self.assertNotIn("&lt;2&gt;", texto)

    def test_datos_raros_o_sin_red(self):
        for ranking in (None, {}, {"response": []}, [], [None, 3, {}, fila("1", 2), fila(1, True)]):
            with self.subTest(ranking=ranking):
                self.assertEqual(generar(ranking)["avisos"], ["la respuesta no trae juegos"])
        self.assertEqual(generar(None, "timeout")["avisos"], ["timeout"])


if __name__ == "__main__":
    unittest.main()
