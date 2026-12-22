"""Pruebas de la sección quiz_titulares (sin red, con radares inventados)."""

import unittest
from datetime import date, datetime

import motor_secciones
import telegram_texto
from secciones import quiz_titulares as seccion


HOY = date(2026, 12, 21)


def noticia(titulo, fuente, categoria="actualidad"):
    return {"titulo": titulo, "enlace": "https://ejemplo.com/a", "fuente": fuente,
            "categoria": categoria, "fecha": None, "descripcion": "",
            "imagen": None, "tipo": "noticias", "idioma": "es"}


def radar_con(noticias):
    return {"categorias": [{"id": "actualidad", "titulo": "Actualidad",
                            "noticias": noticias, "omitidas": {}}],
            "resumen": {}, "avisos": [], "dormidas": []}


def ctx(radar, hoy=HOY):
    return {"hoy": hoy, "ahora": datetime(2026, 12, 21, 23, 17), "momento": "noche",
            "opciones": {}, "radar": radar, "registro": None, "seguidos": []}


RADAR_NORMAL = radar_con([
    noticia("El Gobierno aprueba la reforma", "Diario Uno"),
    noticia("Nuevo récord de temperatura", "Diario Dos"),
    noticia("La bolsa cierra en verde", "Gaceta Tres"),
    noticia("Llega el nuevo móvil plegable", "Revista Cuatro"),
    noticia("Resumen de la jornada", "Google News"),
])


class PruebasQuizTitulares(unittest.TestCase):
    def comprobar_encuesta(self, encuesta, radar):
        """La respuesta correcta es el medio real del titular preguntado."""
        self.assertEqual(len(encuesta["opciones"]), 4)
        self.assertEqual(len(set(encuesta["opciones"])), 4)
        self.assertNotIn("Google News", encuesta["opciones"])
        self.assertLessEqual(telegram_texto.unidades_utf16(encuesta["pregunta"]), 300)
        for opcion in encuesta["opciones"]:
            self.assertLessEqual(telegram_texto.unidades_utf16(opcion), 100)
        correcta = encuesta["opciones"][encuesta["correcta"]]
        titulares = {n["titulo"]: n["fuente"]
                     for n in radar["categorias"][0]["noticias"]}
        titular = encuesta["pregunta"].split("«", 1)[1].rstrip("»")
        if titular in titulares:
            self.assertEqual(titulares[titular], correcta)

    def test_normal(self):
        resultado = seccion.generar(ctx(RADAR_NORMAL))
        self.assertEqual(len(resultado["encuestas"]), 1)
        self.comprobar_encuesta(resultado["encuestas"][0], RADAR_NORMAL)
        self.assertIn("quiz", resultado["texto"])

    def test_determinista_por_dia(self):
        uno = seccion.generar(ctx(RADAR_NORMAL))
        dos = seccion.generar(ctx(RADAR_NORMAL))
        self.assertEqual(uno, dos)

    def test_varios_dias_siempre_coherente(self):
        for dia in range(1, 29):
            resultado = seccion.generar(ctx(RADAR_NORMAL, date(2026, 2, dia)))
            self.comprobar_encuesta(resultado["encuestas"][0], RADAR_NORMAL)

    def test_menos_de_cuatro_fuentes_devuelve_none(self):
        radar = radar_con([noticia("A uno", "Uno"), noticia("B dos", "Dos"),
                           noticia("C tres", "Tres"), noticia("D", "Google News")])
        self.assertIsNone(seccion.generar(ctx(radar)))

    def test_vacio_o_none(self):
        self.assertIsNone(seccion.generar(ctx(None)))
        self.assertIsNone(seccion.generar(ctx(radar_con([]))))
        self.assertIsNone(seccion.generar(ctx({})))
        self.assertIsNone(seccion.generar(ctx(RADAR_NORMAL, hoy=None)))

    def test_datos_raros_no_rompen(self):
        raro = {"categorias": [None, "x", {"noticias": [None, 3, {"titulo": None},
                                                       {"titulo": "x", "fuente": 9}]}]}
        self.assertIsNone(seccion.generar(ctx(raro)))
        self.assertIsNone(seccion.generar(ctx(["no", "es", "un", "radar"])))

    def test_titular_largo_se_recorta(self):
        largo = "Palabra " * 80 + "😀" * 50
        radar = radar_con([noticia(largo, "Medio " + "😀" * 60), noticia("b", "Dos"),
                           noticia("c", "Tres"), noticia("d", "Cuatro")])
        for dia in range(1, 15):
            resultado = seccion.generar(ctx(radar, date(2026, 3, dia)))
            encuesta = resultado["encuestas"][0]
            self.assertLessEqual(telegram_texto.unidades_utf16(encuesta["pregunta"]), 300)
            for opcion in encuesta["opciones"]:
                self.assertLessEqual(telegram_texto.unidades_utf16(opcion), 100)
            self.assertLessEqual(telegram_texto.unidades_utf16(encuesta["explicacion"]), 200)

    def test_titular_con_el_nombre_del_medio_no_se_pregunta(self):
        radar = radar_con([noticia("Todo sobre la jornada | Uno", "Uno"),
                           noticia("Otro titular", "Dos"),
                           noticia("Más cosas", "Tres"), noticia("Y más", "Cuatro")])
        for dia in range(1, 15):
            encuesta = seccion.generar(ctx(radar, date(2026, 4, dia)))["encuestas"][0]
            self.assertNotIn("| Uno", encuesta["pregunta"])

    def test_medio_corto_no_se_confunde_con_otras_palabras(self):
        # Antes se buscaba "as" como subcadena: cualquier titular con "las" o
        # "más" quedaba fuera y las noticias de AS no se preguntaban nunca.
        radar = radar_con([noticia("Las claves del derbi de esta noche", "AS"),
                           noticia("Otro titular", "Dos"), noticia("Más cosas", "Tres"),
                           noticia("Y más", "Cuatro")])
        self.assertIn({"titulo": "Las claves del derbi de esta noche", "fuente": "AS",
                       "categoria": "Actualidad"}, seccion.noticias_validas(radar))
        self.assertTrue(seccion.nombra_al_medio("Lo último | AS", "AS"))
        self.assertFalse(seccion.nombra_al_medio("El marcador final", "Marca"))

    def test_mismo_medio_con_mayusculas_distintas_es_una_opcion(self):
        radar = radar_con([noticia("Titular uno", "Marca"), noticia("Titular dos", "MARCA"),
                           noticia("Titular tres", "Dos"), noticia("Titular cuatro", "Tres")])
        # Solo hay 3 medios distintos de verdad: no hay quiz.
        self.assertIsNone(seccion.generar(ctx(radar)))
        radar["categorias"][0]["noticias"].append(noticia("Titular cinco", "Cuatro"))
        for dia in range(1, 15):
            encuesta = seccion.generar(ctx(radar, date(2026, 5, dia)))["encuestas"][0]
            minusculas = [opcion.lower() for opcion in encuesta["opciones"]]
            self.assertEqual(len(set(minusculas)), 4)

    def test_opciones_iguales_tras_recortar_no_hay_quiz(self):
        prefijo = "Diario " + "x" * 120
        radar = radar_con([noticia("Uno", prefijo + " A"), noticia("Dos", prefijo + " B"),
                           noticia("Tres", prefijo + " C"), noticia("Cuatro", prefijo + " D")])
        self.assertIsNone(seccion.generar(ctx(radar)))

    def test_explicacion_con_titulo_de_categoria(self):
        encuesta = seccion.generar(ctx(RADAR_NORMAL))["encuestas"][0]
        self.assertIn("(categoría «Actualidad»)", encuesta["explicacion"])

    def test_escapado_texto_sin_html_externo(self):
        radar = radar_con([noticia("<b>Ojo</b> & más", "<i>Uno</i>"), noticia("b", "Dos"),
                           noticia("c", "Tres"), noticia("d", "Cuatro")])
        resultado = seccion.generar(ctx(radar))
        # El texto HTML de la sección no lleva nada externo sin escapar.
        self.assertNotIn("<b>", resultado["texto"])
        self.assertNotIn("<i>", resultado["texto"])

    def test_cumple_contrato_con_el_motor(self):
        resultados, avisos = motor_secciones.ejecutar([seccion], ctx(RADAR_NORMAL))
        self.assertEqual(avisos, [])
        self.assertEqual(len(resultados[0]["encuestas"]), 1)


if __name__ == "__main__":
    unittest.main()
