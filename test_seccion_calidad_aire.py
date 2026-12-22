"""Tests de la sección calidad_aire (sin red).

Ejecutar: .venv/Scripts/python -B -m unittest test_seccion_calidad_aire -q
"""

import unittest
from datetime import date, datetime

from secciones import calidad_aire


HOY = date(2026, 12, 21)


def respuesta_open_meteo(aqi, pm25=None, ozono=None, polen=None):
    """Imita la respuesta real (datos horarios de un día en hora de Madrid)."""
    horas = [f"{HOY.isoformat()}T{h:02d}:00" for h in range(24)]
    horario = {"time": horas, "european_aqi": aqi}
    horario["pm2_5"] = pm25 if pm25 is not None else [3.0] * 24
    horario["ozone"] = ozono if ozono is not None else [60.0] * 24
    for clave in calidad_aire.POLENES:
        horario[clave] = (polen or {}).get(clave, [0.0] * 24)
    return {"latitude": 40.4, "longitude": -3.7, "timezone": "Europe/Madrid",
            "hourly": horario}


# Índice horario real de Madrid el 21/12/2026 (máximo 42).
AQI_REAL = [21, 23, 23, 24, 24, 24, 22, 21, 31, 39, 35, 29,
            26, 23, 23, 21, 24, 29, 36, 42, 41, 38, 33, 25]


def contexto(respuestas, opciones=None):
    """ctx falso: `respuestas` es una lista de (datos, motivo) por llamada."""
    pendientes = list(respuestas)

    def descargar_json(url):
        return pendientes.pop(0)

    return {
        "hoy": HOY,
        "ahora": datetime(2026, 12, 21, 7, 17),
        "momento": "manana",
        "descargar_json": descargar_json,
        "descargar_texto": lambda url: (None, "no se usa"),
        "opciones": opciones or {},
    }


class TestCalidadAire(unittest.TestCase):
    def test_caso_normal_invierno(self):
        pm25 = [4.2] * 19 + [7.8] + [5.0] * 4
        ctx = contexto([(respuesta_open_meteo(AQI_REAL, pm25=pm25), None)])
        resultado = calidad_aire.generar(ctx)
        texto = resultado["texto"]
        self.assertIn("🟠 <b>Madrid</b>: moderada (índice máx. 42)", texto)
        self.assertIn("PM2,5 7,8 µg/m³", texto)
        self.assertIn("ozono 60 µg/m³", texto)
        self.assertIn("Polen: apenas hay", texto)
        self.assertNotIn("evita", texto)
        self.assertEqual(resultado["avisos"], [])

    def test_polen_alto_y_aire_malo(self):
        polen = {"grass_pollen": [0.0] * 12 + [80.0] * 12,
                 "olive_pollen": [25.0] * 24}
        ctx = contexto([(respuesta_open_meteo([70] * 24, polen=polen), None)])
        texto = calidad_aire.generar(ctx)["texto"]
        self.assertIn("mala (índice máx. 70)", texto)
        self.assertIn("gramíneas alto (80), olivo moderado (25)", texto)
        self.assertIn("evita el ejercicio intenso", texto)

    def test_tramos(self):
        self.assertEqual(calidad_aire.tramo_aqi(15)[1], "buena")
        self.assertEqual(calidad_aire.tramo_aqi(35)[1], "razonable")
        self.assertEqual(calidad_aire.tramo_aqi(85)[1], "muy mala")
        self.assertEqual(calidad_aire.tramo_aqi(140)[1], "extremadamente mala")

    def test_sin_polen_en_la_api(self):
        datos = respuesta_open_meteo([10] * 24)
        for clave in calidad_aire.POLENES:
            datos["hourly"][clave] = [None] * 24
        texto = calidad_aire.generar(contexto([(datos, None)]))["texto"]
        self.assertIn("buena", texto)
        self.assertNotIn("Polen", texto)

    def test_red_caida(self):
        resultado = calidad_aire.generar(contexto([(None, "HTTP 503: Service Unavailable")]))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["Madrid: HTTP 503: Service Unavailable"])

    def test_datos_vacios_o_raros(self):
        for raro in (None, {}, [], {"hourly": "x"}, {"hourly": {"time": [], "european_aqi": []}},
                     respuesta_open_meteo([None] * 24),
                     respuesta_open_meteo(["alto"] * 24)):
            resultado = calidad_aire.generar(contexto([(raro, None)]))
            self.assertIsNone(resultado["texto"], raro)
            self.assertIn("sin datos", resultado["avisos"][0])

    def test_otro_dia_no_cuenta(self):
        datos = respuesta_open_meteo([50] * 24)
        datos["hourly"]["time"] = [t.replace("2026-12-21", "2026-12-20") for t in datos["hourly"]["time"]]
        resultado = calidad_aire.generar(contexto([(datos, None)]))
        self.assertIsNone(resultado["texto"])

    def test_escapado_nombre_ciudad(self):
        opciones = {"ciudades": [{"nombre": "<b>Villa&Co</b>", "lat": 40, "lon": -3},
                                 {"nombre": "Mala", "lat": "x", "lon": 0}]}
        ctx = contexto([(respuesta_open_meteo([10] * 24), None)], opciones)
        texto = calidad_aire.generar(ctx)["texto"]
        self.assertIn("&lt;b&gt;Villa&amp;Co&lt;/b&gt;", texto)
        self.assertNotIn("<b>Villa", texto)
        self.assertNotIn("Mala", texto)

    def test_url(self):
        url = calidad_aire.construir_url(calidad_aire.CIUDADES_POR_DEFECTO[0])
        self.assertIn("european_aqi", url)
        self.assertIn("grass_pollen", url)
        self.assertIn("timezone=Europe%2FMadrid", url)


    def test_opciones_y_datos_de_tipo_inesperado(self):
        """Ni opciones raras ni NaN/infinitos en la API deben lanzar excepciones."""
        for opciones in ({"ciudades": 5}, {"ciudades": "Madrid"}, {"ciudades": [None, 3]}):
            self.assertEqual(calidad_aire.ciudades_validas(opciones),
                             calidad_aire.CIUDADES_POR_DEFECTO)
        self.assertEqual(calidad_aire.ciudades_validas(None), calidad_aire.CIUDADES_POR_DEFECTO)
        raros = [{"hourly": {"time": 5, "european_aqi": [1]}},
                 {"hourly": {"time": [f"{HOY}T00:00"], "european_aqi": 7}},
                 {"hourly": {"time": [f"{HOY}T00:00"], "european_aqi": [float("nan")]}},
                 {"hourly": {"time": [f"{HOY}T00:00"], "european_aqi": [float("inf")]}}]
        for raro in raros:
            resultado = calidad_aire.generar(contexto([(raro, None)]))
            self.assertIsNone(resultado["texto"], raro)
            self.assertIn("sin datos", resultado["avisos"][0])
        # Un NaN suelto se ignora y el resto de horas sí cuenta.
        aqi = list(AQI_REAL)
        aqi[0] = float("nan")
        texto = calidad_aire.generar(contexto([(respuesta_open_meteo(aqi), None)]))["texto"]
        self.assertIn("índice máx. 42", texto)

    def test_nombre_de_ciudad_larguisimo_se_recorta(self):
        opciones = {"ciudades": [{"nombre": "Villa " * 50, "lat": 40, "lon": -3}]}
        ciudad = calidad_aire.ciudades_validas(opciones)[0]
        self.assertLessEqual(len(ciudad["nombre"]), 40)

if __name__ == "__main__":
    unittest.main()
