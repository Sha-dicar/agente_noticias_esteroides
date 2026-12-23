"""Tests de la sección clima_espacial (sin red)."""

import unittest
from datetime import datetime, timedelta, timezone

from secciones import clima_espacial

AHORA = datetime(2026, 12, 23, 20, 0, tzinfo=timezone.utc)
CAMPOS = ["des", "cd", "dist", "h", "fullname"]


def asteroide(cd, ua="0.001", h="28.1", nombre="       (2026 YO1)"):
    return ["2026 YO1", cd, ua, h, nombre]


def kp(horas, valor):
    momento = (AHORA + timedelta(hours=horas)).replace(tzinfo=None)
    return {"time_tag": momento.isoformat(), "kp": valor}


def generar(filas=(), previsiones=(), motivos=(None, None)):
    pedidas = []

    def descargar_json(url):
        pedidas.append(url)
        if "jpl" in url:
            return {"fields": CAMPOS, "data": list(filas)}, motivos[0]
        return list(previsiones), motivos[1]

    return clima_espacial.generar({"hoy": AHORA.date(), "ahora": AHORA, "opciones": {},
                                   "descargar_json": descargar_json}), pedidas


class TestClimaEspacial(unittest.TestCase):
    def test_casi_siempre_no_hay_nada(self):
        self.assertIsNone(generar([], [kp(3, 2.67)])[0])

    def test_asteroide_mas_cerca_que_la_luna(self):
        resultado, pedidas = generar([asteroide("2026-Dec-24 06:30")])
        self.assertIn("<b>2026 YO1</b> (de 6 a 14 m) pasa", resultado["texto"])
        self.assertIn("<b>149.598 km</b>, el 39 % de la distancia a la Luna", resultado["texto"])
        self.assertIn("date-min=2026-12-23&date-max=2026-12-26", pedidas[0])

    def test_no_salen_los_que_ya_pasaron_ni_los_lejanos(self):
        self.assertIsNone(generar([asteroide("2026-Dec-23 18:44"),
                                   asteroide("2026-Dec-24 06:30", ua="0.0064")])[0])

    def test_tormenta_solo_a_partir_de_kp_6(self):
        self.assertIsNone(generar(previsiones=[kp(3, 5.67)])[0])
        texto = generar(previsiones=[kp(3, 6.0), kp(6, 7.33)])[0]["texto"]
        self.assertIn("Tormenta geomagnética G3", texto)
        self.assertIn("Kp 7,3", texto)
        self.assertIn("norte de Europa", texto)
        self.assertIn("G5", generar(previsiones=[kp(1, 9)])[0]["texto"])
        self.assertIn("España", generar(previsiones=[kp(1, 8.33)])[0]["texto"])

    def test_tormenta_pasada_o_de_dentro_de_dias_no_cuenta(self):
        self.assertIsNone(generar(previsiones=[kp(-5, 8), kp(30, 8)])[0])

    def test_datos_raros(self):
        filas = [None, [], ["x"], asteroide("hoy"), asteroide("2026-Xxx-24 06:30"),
                 asteroide("2026-Dec-99 06:30"), asteroide("2026-Dec-24 06:30", ua="nan"),
                 asteroide("2026-Dec-24 06:30", ua=None)]
        self.assertIsNone(generar(filas, [None, 3, {}, {"kp": 9}, {"kp": 9, "time_tag": "x"},
                                          kp(1, float("nan")), kp(1, 99)])[0])
        # Sin tamaño ni nombre completo también vale.
        texto = generar([asteroide("2026-Dec-24 06:30", h=None, nombre=None)])[0]["texto"]
        self.assertIn("<b>2026 YO1</b> pasa", texto)

    def test_sin_red_avisa_de_cada_fuente(self):
        resultado, _ = generar(motivos=("timeout", "HTTP 500"))
        self.assertEqual(resultado["avisos"], ["asteroides: timeout", "índice Kp: HTTP 500"])


if __name__ == "__main__":
    unittest.main()
