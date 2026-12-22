"""Tests de la sección quiz_historia (sin red: la descarga es falsa)."""

import random
import unittest
from datetime import date, datetime

from secciones import quiz_historia


HOY = date(2026, 12, 21)

# Recorte de la respuesta real de onthisday/events/12/21.
DATOS = {
    "events": [
        {"year": 1968, "text": "en Cabo Cañaveral (EE. UU.) despega la nave espacial Apolo 8, "
                               "que circunvalará la Luna.",
         "pages": [{"normalizedtitle": "Apolo 8"}]},
        {"year": 1937, "text": "en los Estados Unidos, Walt Disney Pictures preestrena su primer "
                               "clásico de animación, Blancanieves y los siete enanitos.",
         "pages": []},
        {"year": 2008, "text": "en Madrid, RBD hace su último concierto hasta el 2023.",
         "pages": []},                       # trae otro año en el texto: descartado
        {"year": 2026, "text": "algo que ha pasado este mismo año y no vale para el quiz.",
         "pages": []},                       # año actual: descartado
    ],
}


def contexto(datos=None, fallo=None, hoy=HOY):
    urls = []

    def descargar_json(url):
        urls.append(url)
        return (None, fallo) if fallo else (datos, None)

    ctx = {"hoy": hoy, "ahora": datetime(hoy.year, hoy.month, hoy.day, 15, 17),
           "momento": "tarde", "opciones": {}, "descargar_json": descargar_json}
    return ctx, urls


class TestQuizHistoria(unittest.TestCase):
    def comprobar_encuesta(self, encuesta, anio_actual):
        """Reglas de Telegram y del quiz que siempre deben cumplirse."""
        u16 = quiz_historia.unidades_utf16
        self.assertLessEqual(u16(encuesta["pregunta"]), 300)
        self.assertEqual(len(encuesta["opciones"]), 4)
        self.assertEqual(len(set(encuesta["opciones"])), 4)
        for opcion in encuesta["opciones"]:
            self.assertLessEqual(u16(opcion), 100)
            self.assertLessEqual(int(opcion), anio_actual)
            self.assertGreaterEqual(int(opcion), 1)
        self.assertIn(encuesta["correcta"], range(4))
        self.assertLessEqual(u16(encuesta["explicacion"]), 200)
        anios = [int(o) for o in encuesta["opciones"]]
        self.assertEqual(anios, sorted(anios))

    def test_caso_normal(self):
        ctx, urls = contexto(DATOS)
        resultado = quiz_historia.generar(ctx)
        self.assertEqual(urls, ["https://es.wikipedia.org/api/rest_v1/feed/onthisday/events/12/21"])
        self.assertIn("adivinar el año", resultado["texto"])
        encuesta = resultado["encuestas"][0]
        self.comprobar_encuesta(encuesta, 2026)
        correcta = encuesta["opciones"][encuesta["correcta"]]
        self.assertIn(correcta, ("1968", "1937"))
        self.assertIn(f"Fue en {correcta}", encuesta["explicacion"])
        self.assertTrue(encuesta["pregunta"].startswith("📅 Un 21 de diciembre… «En "))
        self.assertTrue(encuesta["pregunta"].endswith("¿En qué año ocurrió?"))
        self.assertNotIn("RBD", encuesta["pregunta"])

    def test_misma_pregunta_todo_el_dia(self):
        primera = quiz_historia.generar(contexto(DATOS)[0])["encuestas"]
        segunda = quiz_historia.generar(contexto(DATOS)[0])["encuestas"]
        self.assertEqual(primera, segunda)

    def test_opciones_cerca_del_anio_actual(self):
        # Un suceso del año pasado: no puede haber opciones del futuro.
        for semilla in range(200):
            anios, posicion = quiz_historia.opciones_de_anios(2025, 2026, random.Random(semilla))
            self.assertEqual(anios[posicion], 2025)
            self.assertEqual(len(set(anios)), 4)
            self.assertLessEqual(max(anios), 2026)
            self.assertEqual(anios, sorted(anios))
        # Y uno muy antiguo no baja del año 1.
        for semilla in range(200):
            anios, posicion = quiz_historia.opciones_de_anios(2, 2026, random.Random(semilla))
            self.assertEqual(anios[posicion], 2)
            self.assertGreaterEqual(min(anios), 1)

    def test_red_caida(self):
        resultado = quiz_historia.generar(contexto(fallo="HTTP 404")[0])
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["Wikipedia: HTTP 404"])

    def test_datos_vacios_o_mal_formados(self):
        for datos in ({}, {"events": []}, {"events": [None, {"year": "1900", "text": "x"},
                                                      {"year": True, "text": "y"},
                                                      {"year": -50, "text": "z"}]}):
            resultado = quiz_historia.generar(contexto(datos)[0])
            self.assertIsNone(resultado["texto"])
            self.assertTrue(resultado["avisos"])
        resultado = quiz_historia.generar(contexto(["lista"])[0])
        self.assertIn("formato inesperado", resultado["avisos"][0])

    def test_texto_largo_y_simbolos(self):
        # Texto muy largo con emojis y "&": se recorta a 300 unidades y no se
        # escapa (las encuestas son texto plano en Telegram).
        largo = "en Sevilla & Cádiz 🎉 " * 40
        datos = {"events": [{"year": 1900, "text": largo, "pages": []}]}
        encuesta = quiz_historia.generar(contexto(datos)[0])["encuestas"][0]
        self.comprobar_encuesta(encuesta, 2026)
        self.assertIn("Sevilla & Cádiz", encuesta["pregunta"])
        self.assertNotIn("&amp;", encuesta["pregunta"])
        self.assertIn("…", encuesta["pregunta"])


class TestRobustez(unittest.TestCase):
    """La sección nunca debe lanzar excepciones, venga lo que venga."""

    RAROS = [None, [], {}, "", "x", 5, 3.5, True, float("nan"), float("inf"), ["a"], {"a": 1}]

    def unidades(self, texto):
        return len(texto.encode("utf-16-le")) // 2

    def test_campos_de_tipos_inesperados(self):
        for raro in self.RAROS:
            with self.subTest(raro=raro):
                datos = {"events": [{"year": raro, "text": raro}, {"year": 1900, "text": raro}]}
                resultado = quiz_historia.generar(contexto(datos)[0])
                if raro == "x":
                    # Un texto corto es válido (lista de "aceptables").
                    self.assertIn("«X»", resultado["encuestas"][0]["pregunta"])
                else:
                    self.assertIsNone(resultado["texto"])   # ninguno sirve
                resultado = quiz_historia.generar(contexto({"events": raro})[0])
                self.assertIsNone(resultado["texto"])

    def test_descarta_si_el_texto_contiene_el_anio_de_tres_cifras(self):
        datos = {"events": [{"year": 711, "text": "En 711 los musulmanes cruzan el estrecho de Gibraltar"}]}
        self.assertIsNone(quiz_historia.generar(contexto(datos)[0])["texto"])

    def test_anios_antiguos_y_recientes(self):
        # Para cualquier año entre el 1 y el anterior al actual: cuatro
        # opciones distintas, ordenadas, entre 1 y el año actual, con la buena.
        for anio in list(range(1, 40)) + list(range(1990, 2026)):
            for semilla in range(30):
                anios, correcta = quiz_historia.opciones_de_anios(anio, 2026, random.Random(semilla))
                self.assertEqual(len(set(anios)), 4)
                self.assertEqual(anios, sorted(anios))
                self.assertEqual(anios[correcta], anio)
                self.assertGreaterEqual(anios[0], 1)
                self.assertLessEqual(anios[-1], 2026)

    def test_sin_sitio_para_cuatro_anios_no_rompe(self):
        self.assertEqual(quiz_historia.opciones_de_anios(1, 2, random.Random(1)), (None, None))

    def test_limites_utf16_con_emojis(self):
        for texto in ("🎉" * 400, "🧑‍🚀 astronauta " * 60, "a" * 1000):
            with self.subTest(texto=texto[:10]):
                datos = {"events": [{"year": 1850, "text": texto}]}
                encuesta = quiz_historia.generar(contexto(datos)[0])["encuestas"][0]
                self.assertLessEqual(self.unidades(encuesta["pregunta"]), 300)
                self.assertTrue(all(1 <= self.unidades(o) <= 100 for o in encuesta["opciones"]))
                self.assertEqual(len(set(encuesta["opciones"])), 4)
                self.assertLessEqual(self.unidades(encuesta["explicacion"]), 200)


if __name__ == "__main__":
    unittest.main()
