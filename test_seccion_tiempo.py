"""Tests de la sección tiempo (sin red: ctx falso con respuestas de Open-Meteo).

Ejecutar: .venv/Scripts/python -B -m unittest test_seccion_tiempo
"""

import unittest
import urllib.parse
from datetime import date, datetime, timedelta

import motor_secciones
from secciones import tiempo


HOY = date(2026, 12, 21)

# Un día de previsión: (código, máxima, mínima, lluvia %, UV, viento).
LLUVIOSO = (61, 12.4, 5.2, 80, 2.0, 20.0)
SOLEADO = (0, 18.6, 7.0, 0, 3.0, 10.0)
CLAVES = ("weather_code", "temperature_2m_max", "temperature_2m_min",
          "precipitation_probability_max", "uv_index_max", "wind_speed_10m_max")


def respuesta(*dias, desde=HOY):
    """Imita el JSON de Open-Meteo: una lista por variable, un valor por día."""
    diario = {"time": [(desde + timedelta(days=i)).isoformat() for i in range(len(dias))]}
    for posicion, clave in enumerate(CLAVES):
        diario[clave] = [dia[posicion] for dia in dias]
    return {"latitude": 40.4, "longitude": -3.7, "timezone": "Europe/Madrid", "daily": diario}


def contexto(datos=None, motivo=None, momento="manana", opciones=None, hoy=HOY):
    datos = respuesta(LLUVIOSO, SOLEADO) if datos is None else datos
    return {
        "hoy": hoy, "ahora": datetime(hoy.year, hoy.month, hoy.day, 7, 17), "momento": momento,
        "opciones": opciones or {}, "radar": None, "registro": None, "seguidos": [],
        "descargar_json": lambda url: (None, motivo) if motivo else (datos, None),
        "descargar_texto": lambda url: (None, "no se usa"),
    }


def linea(dia):
    """Línea de Madrid para un único día de previsión."""
    return tiempo.linea_ciudad("Madrid", respuesta(dia), 0)


class TestCasoNormal(unittest.TestCase):
    def test_manana_da_la_prevision_de_hoy(self):
        resultado = tiempo.generar(contexto())
        self.assertEqual(resultado["texto"].split("\n"), [
            "<i>Hoy, lunes 21 de diciembre</i>",
            "🌧️ <b>Madrid</b>: lluvia débil, 5° / 12° · lluvia 80 %",
            "   ☂️ coge paraguas",
        ])
        self.assertEqual(resultado["avisos"], [])

    def test_noche_da_la_prevision_de_manana(self):
        resultado = tiempo.generar(contexto(momento="noche"))
        self.assertEqual(resultado["texto"].split("\n"), [
            "<i>Mañana, martes 22 de diciembre</i>",
            "☀️ <b>Madrid</b>: despejado, 7° / 19° · lluvia 0 %",
        ])

    def test_noche_de_fin_de_anio_y_de_febrero(self):
        for hoy, esperado in ((date(2026, 12, 31), "Mañana, viernes 1 de enero"),
                              (date(2028, 2, 28), "Mañana, martes 29 de febrero"),
                              (date(2027, 2, 28), "Mañana, lunes 1 de marzo")):
            with self.subTest(hoy):
                datos = respuesta(LLUVIOSO, SOLEADO, desde=hoy)
                self.assertIn(esperado, tiempo.generar(contexto(datos, momento="noche", hoy=hoy))["texto"])

    def test_varias_ciudades_en_orden(self):
        ciudades = [{"nombre": "Sevilla", "lat": 37.39, "lon": -5.99}, {"nombre": "Lugo", "lat": 43, "lon": -7.5}]
        texto = tiempo.generar(contexto(opciones={"ciudades": ciudades}))["texto"]
        self.assertLess(texto.index("Sevilla"), texto.index("Lugo"))
        self.assertNotIn("Madrid", texto)

    def test_url(self):
        url = tiempo.construir_url({"nombre": "X", "lat": 37.39, "lon": -5.99})
        parametros = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        self.assertTrue(url.startswith("https://api.open-meteo.com/"))
        self.assertEqual((parametros["latitude"], parametros["longitude"]), (["37.39"], ["-5.99"]))
        self.assertEqual(parametros["timezone"], ["Europe/Madrid"])
        self.assertLessEqual(set(CLAVES), set(parametros["daily"][0].split(",")))

    def test_todos_los_codigos_wmo_de_open_meteo(self):
        codigos = (0, 1, 2, 3, 45, 48, 51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 71, 73, 75, 77,
                   80, 81, 82, 85, 86, 95, 96, 99)
        for codigo in codigos:
            self.assertNotIn("sin descripción", linea((codigo,) + SOLEADO[1:]), codigo)


class TestNocheRetrasada(unittest.TestCase):
    def test_pasada_la_medianoche_manana_no_salta_dos_dias(self):
        """GitHub ejecuta a las 00:30 del 22 el boletín del 21 por la noche.

        `hoy` sigue siendo el 21 (motor_secciones.crear_contexto), pero para
        Open-Meteo el primer día ya es el 22: "Mañana, martes 22" tiene que
        llevar los datos del 22, no los del 23.
        """
        previsiones = {date(2026, 12, 21): (45, 9.0, 4.0, 0, 1.0, 5.0),
                       date(2026, 12, 22): LLUVIOSO, date(2026, 12, 23): SOLEADO}

        def open_meteo(url):
            # Sin start_date, la API empieza en el día real (el 22) y da
            # `forecast_days` días; past_days añade los anteriores.
            pedido = {c: v[0] for c, v in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query).items()}
            if "start_date" in pedido:
                inicio, fin = (date.fromisoformat(pedido[c]) for c in ("start_date", "end_date"))
            else:
                inicio = date(2026, 12, 22) - timedelta(days=int(pedido.get("past_days", 0)))
                fin = date(2026, 12, 21) + timedelta(days=int(pedido.get("forecast_days", 7)))
            dias = [previsiones.get(inicio + timedelta(days=i), SOLEADO) for i in range((fin - inicio).days + 1)]
            return respuesta(*dias, desde=inicio), None

        ctx = motor_secciones.crear_contexto(datetime(2026, 12, 22, 0, 30), "noche", descargar_json=open_meteo)
        ctx["opciones"] = {}
        texto = tiempo.generar(ctx)["texto"]
        self.assertIn("Mañana, martes 22 de diciembre", texto)
        self.assertIn("lluvia débil, 5° / 12°", texto)


class TestDatosParciales(unittest.TestCase):
    def test_sin_datos_secundarios_se_omiten(self):
        self.assertEqual(linea((3, 12.0, 5.0, None, None, None)), "☁️ <b>Madrid</b>: nublado, 5° / 12°")

    def test_faltan_las_listas_secundarias(self):
        datos = {"daily": {"weather_code": [3], "temperature_2m_max": [12], "temperature_2m_min": [5]}}
        self.assertEqual(tiempo.linea_ciudad("Madrid", datos, 0), "☁️ <b>Madrid</b>: nublado, 5° / 12°")

    def test_codigo_desconocido_o_ausente(self):
        for codigo in (None, 42, -1):
            self.assertIn("🌡️ <b>Madrid</b>: sin descripción, 7° / 19°", linea((codigo,) + SOLEADO[1:]))

    def test_sin_temperatura_no_hay_linea(self):
        self.assertIsNone(linea((3, None, 5.0, 0, 0, 0)))
        self.assertIsNone(linea((3, 12.0, None, 0, 0, 0)))

    def test_respuestas_vacias_no_dan_texto(self):
        for datos in ({}, {"daily": None}, {"daily": {}}, {"error": True, "reason": "x"}, respuesta()):
            with self.subTest(datos=datos):
                self.assertIsNone(tiempo.generar(contexto(datos))["texto"])

    def test_json_null(self):
        ctx = contexto()
        ctx["descargar_json"] = lambda url: (None, None)
        self.assertIsNone(tiempo.generar(ctx)["texto"])

    def test_solo_llega_un_dia_por_la_noche(self):
        """Falta el día de mañana: mejor nada que dar el de hoy por el de mañana."""
        self.assertIsNone(tiempo.generar(contexto(respuesta(LLUVIOSO), momento="noche"))["texto"])

    def test_datos_con_otro_formato_no_lanzan(self):
        """El contrato: una sección nunca deja escapar una excepción."""
        raras = ([], ["x"], "texto", 5, {"daily": []}, {"daily": "x"}, {"daily": [1, 2]},
                 {"daily": {"temperature_2m_max": 12, "temperature_2m_min": 5}},
                 respuesta(("61", "12.4", "5.2", "80", "2.0", "20")),
                 respuesta((61, float("nan"), 5.0, 0, 0, 0)), respuesta((61, 12.0, 5.0, float("nan"), 0, 0)),
                 respuesta((61, float("inf"), 5.0, 0, 0, 0)), respuesta(([61], 12.0, 5.0, 0, 0, 0)))
        for datos in raras:
            with self.subTest(datos=str(datos)[:80]):
                try:
                    resultado = tiempo.generar(contexto(datos))
                except Exception as error:
                    self.fail(f"lanza {type(error).__name__}: {error}")
                self.assertNotIn("nan", (resultado or {}).get("texto") or "")


class TestRedondeosYConsejos(unittest.TestCase):
    def test_redondeo_y_bajo_cero(self):
        self.assertIn(", -3° / 0° ", linea((71, 0.4, -2.6, 10, 0, 0)))
        # -0,4 redondea a 0: nunca "-0°".
        self.assertIn(", 0° / 5° ", linea((0, 5.0, -0.4, 10, 0, 0)))

    def test_umbrales_exactos(self):
        #         (lluvia, uv, máxima, mínima, viento)
        self.assertEqual(tiempo.consejo(49, 6.9, 34.9, 2.1, 49.9), "")
        self.assertIn("paraguas", tiempo.consejo(50, 0, 20, 10, 0))
        self.assertIn("UV alto", tiempo.consejo(0, 7, 20, 10, 0))
        self.assertIn("calor", tiempo.consejo(0, 0, 35, 10, 0))
        self.assertIn("abrígate", tiempo.consejo(0, 0, 20, 2, 0))
        self.assertIn("viento", tiempo.consejo(0, 0, 20, 10, 50))

    def test_sin_datos_no_hay_consejo_y_varios_se_unen(self):
        self.assertEqual(tiempo.consejo(None, None, None, None, None), "")
        self.assertEqual(tiempo.consejo(90, 0, 10, 0, 0), "☂️ coge paraguas, 🧣 abrígate, helará o casi")


class TestApiCaida(unittest.TestCase):
    def test_todo_caido_solo_avisos(self):
        self.assertEqual(tiempo.generar(contexto(motivo="HTTP 503")),
                         {"texto": None, "avisos": ["Madrid: HTTP 503"]})

    def test_una_ciudad_caida_no_quita_las_demas(self):
        ctx = contexto(opciones={"ciudades": [{"nombre": "Sevilla", "lat": 37.39, "lon": -5.99},
                                              {"nombre": "Lugo", "lat": 43.0, "lon": -7.5}]})
        buena = ctx["descargar_json"]
        ctx["descargar_json"] = lambda url: (None, "Timeout") if "37.39" in url else buena(url)
        resultado = tiempo.generar(ctx)
        self.assertIn("Lugo", resultado["texto"])
        self.assertNotIn("Sevilla", resultado["texto"])
        self.assertEqual(resultado["avisos"], ["Sevilla: Timeout"])


class TestConfiguracion(unittest.TestCase):
    def test_ciudades_mal_escritas_se_saltan(self):
        buena = {"nombre": " Lugo ", "lat": "43.0", "lon": -7.5}
        malas = [None, "Madrid", {}, {"nombre": "", "lat": 1, "lon": 1}, {"nombre": "Sin coordenadas"},
                 {"nombre": "A", "lat": "norte", "lon": 1}, {"nombre": "B", "lat": 91, "lon": 0},
                 {"nombre": "C", "lat": 0, "lon": -181}, {"nombre": "D", "lat": float("nan"), "lon": 0}]
        self.assertEqual(tiempo.ciudades_validas({"ciudades": malas + [buena]}),
                         [{"nombre": "Lugo", "lat": 43.0, "lon": -7.5}])

    def test_sin_ciudades_validas_madrid(self):
        """"si no hay o están mal, Madrid" (docstring), sea cual sea el error."""
        for ciudades in (None, [], {}, "", "Sevilla", {"nombre": "Lugo", "lat": 43, "lon": -7}, [None], 5, True):
            with self.subTest(ciudades=ciudades):
                try:
                    validas = tiempo.ciudades_validas({"ciudades": ciudades})
                except Exception as error:
                    self.fail(f"lanza {type(error).__name__}: {error}")
                self.assertEqual(validas, tiempo.CIUDADES_POR_DEFECTO)

    def test_coordenadas_en_el_limite(self):
        polo = {"nombre": "Polo", "lat": -90, "lon": 180}
        self.assertEqual(tiempo.ciudades_validas({"ciudades": [polo]})[0]["lat"], -90.0)

    def test_maximo_de_ciudades(self):
        ciudades = [{"nombre": f"C{i}", "lat": i, "lon": i} for i in range(9)]
        validas = tiempo.ciudades_validas({"ciudades": ciudades})
        self.assertEqual([c["nombre"] for c in validas], ["C0", "C1", "C2", "C3"])

    def test_nombre_con_html_y_emoji(self):
        opciones = {"ciudades": [{"nombre": "A <b>& 🎉", "lat": 1, "lon": 1}]}
        self.assertIn("<b>A &lt;b&gt;&amp; 🎉</b>:", tiempo.generar(contexto(opciones=opciones))["texto"])


if __name__ == "__main__":
    unittest.main()
