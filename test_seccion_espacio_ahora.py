"""Tests de la sección espacio_ahora (sin red: la descarga es falsa)."""

import re
import unittest
from datetime import datetime

import telegram_texto
from secciones import espacio_ahora


ETIQUETAS_PERMITIDAS = {"b", "i", "u", "s", "code", "pre", "a", "blockquote", "tg-spoiler"}

# Basado en una respuesta real de wheretheiss.at.
ISS = {"name": "iss", "id": 25544, "latitude": 43.3357, "longitude": 57.4670,
       "altitude": 421.32, "velocity": 27589.9, "visibility": "eclipsed",
       "timestamp": 1797895348, "units": "kilometers"}

ASTROS = {"message": "success", "number": 4, "people": [
    {"craft": "ISS", "name": "A"}, {"craft": "ISS", "name": "B"},
    {"craft": "ISS", "name": "C"}, {"craft": "Tiangong", "name": "D"}]}


def contexto(iss=None, astros=None, fallo_iss=None, fallo_astros=None):
    def descargar_json(url):
        if "wheretheiss" in url:
            return (None, fallo_iss) if fallo_iss else (iss, None)
        return (None, fallo_astros) if fallo_astros else (astros, None)

    return {"hoy": datetime(2026, 12, 22).date(), "ahora": datetime(2026, 12, 22, 23, 17),
            "momento": "noche", "opciones": {}, "descargar_json": descargar_json,
            "descargar_texto": lambda url: (None, "no")}


def etiquetas(texto):
    return {e.lower() for e in re.findall(r"</?([a-zA-Z-]+)", texto)}


class TestLugar(unittest.TestCase):
    def test_lugares_conocidos(self):
        casos = [
            ((40.4, -3.7), "España"),
            ((48.8, 2.3), "Europa"),
            ((35.0, 18.0), "el mar Mediterráneo"),
            ((-15.0, -55.0), "Sudamérica"),
            ((40.0, -100.0), "Estados Unidos"),
            ((-25.0, 135.0), "Australia"),
            ((43.3, 57.5), "Asia central"),
            ((35.7, 139.7), "Japón"),
            ((0.0, -140.0), "el Pacífico Norte"),
            ((-30.0, -150.0), "el Pacífico Sur"),
            ((30.0, -40.0), "el Atlántico Norte"),
            ((-30.0, -15.0), "el Atlántico Sur"),
            ((-20.0, 80.0), "el océano Índico"),
            ((-51.0, 100.0), "el océano Austral"),
            ((10.0, 20.0), "el norte de África"),
        ]
        for (lat, lon), esperado in casos:
            with self.subTest(lat=lat, lon=lon):
                self.assertEqual(espacio_ahora.lugar_aproximado(lat, lon), esperado)

    def test_diez_lugares_de_referencia(self):
        # Las 10 coordenadas que pidió la revisión: ninguna debe salir absurda.
        casos = [
            ((40.42, -3.70), "España"),               # Madrid
            ((40.71, -74.01), "Estados Unidos"),      # Nueva York
            ((-33.87, 151.21), "Australia"),          # Sídney
            ((0.0, -160.0), "el Pacífico Norte"),     # centro del Pacífico
            ((30.0, -40.0), "el Atlántico Norte"),    # Atlántico
            ((-20.0, 80.0), "el océano Índico"),      # Índico
            ((23.0, 10.0), "el norte de África"),     # Sáhara
            ((-15.8, -47.9), "Sudamérica"),           # Brasilia
            ((21.0, 78.0), "la India"),               # India
            ((-80.0, 0.0), "la Antártida"),           # Antártida
        ]
        for (lat, lon), esperado in casos:
            with self.subTest(lat=lat, lon=lon):
                self.assertEqual(espacio_ahora.lugar_aproximado(lat, lon), esperado)

    def test_casos_que_antes_salian_mal(self):
        # Errores encontrados en la revisión con la tabla antigua de cajas.
        casos = [
            ((38.72, -9.14), "Portugal"),             # Lisboa salía "España"
            ((39.47, -0.38), "España"),               # Valencia salía "mar Mediterráneo"
            ((38.35, -0.48), "España"),               # Alicante, ídem
            ((36.80, 10.18), "el norte de África"),   # Túnez salía "Europa"
            ((36.75, 3.06), "el norte de África"),    # Argel salía "mar Mediterráneo"
            ((64.15, -21.94), "Islandia"),            # Reikiavik salía "Groenlandia"
            ((68.0, -70.0), "Canadá"),                # isla de Baffin, ídem
            ((25.67, -100.31), "México"),             # Monterrey salía "Estados Unidos"
            ((43.65, -79.38), "Canadá"),              # Toronto salía "Estados Unidos"
            ((45.50, -73.57), "Canadá"),              # Montreal, ídem
            ((48.7, 44.5), "Rusia"),                  # Volgogrado salía "el Pacífico Norte"
            ((32.5, 64.5), "Afganistán y Pakistán"),  # Afganistán salía "el Pacífico Norte"
            ((8.5, 38.5), "el este de África"),       # Etiopía salía "el océano Índico"
            ((37.57, 126.98), "la península de Corea"),  # Seúl salía "China"
            ((24.86, 67.0), "Afganistán y Pakistán"), # Karachi salía "el océano Índico"
            ((15.0, 62.0), "el océano Índico"),       # mar Arábigo salía "Oriente Medio"
            ((51.17, 71.43), "Asia central"),         # Astaná salía "Rusia"
            ((36.9, 30.7), "Turquía"),                # Antalya
            ((23.11, -82.37), "las Antillas"),        # La Habana
        ]
        for (lat, lon), esperado in casos:
            with self.subTest(lat=lat, lon=lon):
                self.assertEqual(espacio_ahora.lugar_aproximado(lat, lon), esperado)

    def test_ningun_oceano_dentro_de_eurasia_ni_africa(self):
        # Rejilla sobre tierra firme (interior de Europa, Asia y África): nunca
        # debe salir un océano por un hueco entre cajas.
        for lat in range(0, 52, 2):
            for lon in range(22, 110, 2):
                if lat < 30 and not (lon <= 30 or (62 <= lon <= 76 and lat >= 26)):
                    continue  # al sur de 30° hay mar (golfo de Bengala, mar Arábigo…)
                with self.subTest(lat=lat, lon=lon):
                    lugar = espacio_ahora.lugar_aproximado(lat + 0.5, lon + 0.5)
                    self.assertNotIn("océano", lugar)
                    self.assertNotIn("Pacífico", lugar)
                    self.assertNotIn("Atlántico", lugar)

    def test_coordenadas_invalidas(self):
        for lat, lon in ((None, 0), (91, 0), (0, 181), ("x", 1), (float("nan"), 0), (True, 0)):
            with self.subTest(lat=lat, lon=lon):
                self.assertIsNone(espacio_ahora.lugar_aproximado(lat, lon))

    def test_vuelta(self):
        self.assertEqual(espacio_ahora.minutos_por_vuelta(421, 27590), 93)
        self.assertIsNone(espacio_ahora.minutos_por_vuelta(None, 27590))
        self.assertIsNone(espacio_ahora.minutos_por_vuelta(421, 0))


class TestEspacioAhora(unittest.TestCase):
    def test_caso_normal(self):
        resultado = espacio_ahora.generar(contexto(ISS, ASTROS))
        texto = resultado["texto"]
        self.assertEqual(resultado["avisos"], [])
        self.assertIn("Asia central", texto)
        self.assertIn("43,3° N, 57,5° E", texto)
        self.assertIn("421 km", texto)
        self.assertIn("27.590 km/h", texto)
        self.assertIn("cada 93 minutos", texto)
        self.assertIn("sombra de la Tierra", texto)
        self.assertIn("openstreetmap.org", texto)
        self.assertIn("<b>4 personas</b>", texto)
        self.assertIn("3 en la ISS", texto)
        self.assertIn("1 en la Tiangong", texto)
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)
        self.assertTrue(etiquetas(texto) <= ETIQUETAS_PERMITIDAS)

    def test_open_notify_caido_omite_la_linea(self):
        resultado = espacio_ahora.generar(contexto(ISS, fallo_astros="timeout"))
        self.assertIn("Asia central", resultado["texto"])
        self.assertNotIn("personas", resultado["texto"])
        self.assertEqual(len(resultado["avisos"]), 1)
        self.assertIn("Open Notify: timeout", resultado["avisos"][0])

    def test_iss_caida_sigue_con_astronautas(self):
        resultado = espacio_ahora.generar(contexto(fallo_iss="HTTP 503", astros=ASTROS))
        self.assertIn("4 personas", resultado["texto"])
        self.assertEqual(resultado["avisos"], ["ISS: HTTP 503"])

    def test_red_caida(self):
        resultado = espacio_ahora.generar(contexto(fallo_iss="timeout", fallo_astros="timeout"))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(len(resultado["avisos"]), 2)

    def test_escapado(self):
        astros = {"people": [{"craft": "<b>Nave</b> & Co", "name": "X"}]}
        texto = espacio_ahora.generar(contexto(ISS, astros))["texto"]
        self.assertIn("&lt;b&gt;Nave&lt;/b&gt; &amp; Co", texto)
        self.assertIn("<b>1 persona</b>:", texto)

    def test_datos_mal_formados(self):
        resultado = espacio_ahora.generar(contexto({"latitude": "lejos"}, {"people": "nadie"}))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(len(resultado["avisos"]), 2)
        self.assertTrue(all("formato inesperado" in a for a in resultado["avisos"]))


class TestRobustez(unittest.TestCase):
    RAROS = [None, [], {}, "", "x", 0, -5, 3.5, True, float("nan"), float("inf"),
             1e300, -1e300, ["a"], {"a": 1}]

    def test_campos_de_tipos_inesperados(self):
        for raro in self.RAROS:
            with self.subTest(raro=raro):
                for clave in ("latitude", "longitude", "altitude", "velocity", "visibility", "timestamp"):
                    iss = dict(ISS, **{clave: raro})
                    resultado = espacio_ahora.generar(contexto(iss, {"people": [raro, {"craft": raro}]}))
                    self.assertIsInstance(resultado, dict)
                resultado = espacio_ahora.generar(contexto(raro, raro))
                self.assertIsInstance(resultado, dict)


if __name__ == "__main__":
    unittest.main()
