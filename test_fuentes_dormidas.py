"""Pruebas del aviso de fuentes "dormidas" (sin publicar hace más de 60 días)."""

import io
import time
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest import mock

import noticias


AHORA = 1_800_000_000
DIA = 86400
FUENTE = {
    "nombre": "Feed de prueba",
    "url": "https://example.com/feed",
    "idioma": "es",
    "tipo": "actualidad",
}


def crear_entrada(numero, hace_dias=None):
    """Crea una entrada de feedparser publicada `hace_dias` días (o sin fecha)."""
    entrada = {
        "title": f"Noticia {numero}",
        "link": f"https://example.com/noticia-{numero}",
        "summary": "",
    }
    if hace_dias is not None:
        fecha = time.gmtime(AHORA - hace_dias * DIA)
        entrada["published_parsed"] = fecha
    return entrada


def feed_con(*entradas):
    return SimpleNamespace(entries=list(entradas), bozo=0)


def procesar(feed):
    with mock.patch(
        "noticias.fuentes.descargar_feed", return_value=(feed, None)
    ), mock.patch("noticias.time.time", return_value=AHORA):
        return noticias.procesar_fuente(
            FUENTE,
            "cat",
            7,
            3,
            noticias.limpiar_descripcion,
            None,
        )


class TestDeteccion(unittest.TestCase):
    def test_entrada_mas_reciente_de_70_dias_es_dormida(self):
        resultado = procesar(
            feed_con(crear_entrada(1, 70), crear_entrada(2, 130))
        )

        self.assertEqual(
            resultado["dormida"],
            {"fuente": "Feed de prueba", "dias": 70},
        )

    def test_entrada_de_10_dias_no_es_dormida(self):
        resultado = procesar(feed_con(crear_entrada(1, 10)))

        self.assertIsNone(resultado["dormida"])

    def test_el_limite_es_de_60_dias(self):
        # Valor fijo a propósito: un cambio accidental de la constante debe
        # notarse. Un blog que publica cada mes o mes y medio no es dormido.
        self.assertEqual(noticias.DIAS_FUENTE_DORMIDA, 60)
        for dias, dormida in ((35, False), (45, False), (59, False), (60, False), (61, True)):
            with self.subTest(dias=dias):
                resultado = procesar(feed_con(crear_entrada(1, dias)))

                self.assertEqual(resultado["dormida"] is not None, dormida)

    def test_justo_en_el_limite_no_es_dormida(self):
        resultado = procesar(
            feed_con(crear_entrada(1, noticias.DIAS_FUENTE_DORMIDA))
        )

        self.assertIsNone(resultado["dormida"])

    def test_pasado_el_limite_es_dormida(self):
        resultado = procesar(
            feed_con(crear_entrada(1, noticias.DIAS_FUENTE_DORMIDA + 1))
        )

        self.assertIsNotNone(resultado["dormida"])

    def test_cuenta_la_entrada_mas_reciente(self):
        resultado = procesar(
            feed_con(crear_entrada(1, 90), crear_entrada(2, 2))
        )

        self.assertIsNone(resultado["dormida"])

    def test_sin_fechas_no_hay_aviso_ni_error(self):
        resultado = procesar(feed_con(crear_entrada(1), crear_entrada(2)))

        self.assertIsNone(resultado["dormida"])
        self.assertIsNone(resultado["motivo"])

    def test_no_depende_de_dias(self):
        # Con --dias 7 no queda ninguna noticia, pero la fuente sí está viva.
        resultado = procesar(feed_con(crear_entrada(1, 15)))

        self.assertEqual(resultado["noticias"], [])
        self.assertIsNone(resultado["dormida"])

    def test_el_resultado_es_un_diccionario_con_nombres_claros(self):
        resultado = procesar(feed_con(crear_entrada(1, 70)))

        self.assertEqual(
            set(resultado),
            {
                "noticias",
                "sin_fecha",
                "excluidas",
                "ya_vistas",
                "duplicadas",
                "contenido",
                "dormida",
                "motivo",
            },
        )
        self.assertIsNone(resultado["motivo"])


class TestConstruirRadar(unittest.TestCase):
    def construir(self, feeds):
        categorias = {
            "cat": {
                "titulo": "Categoría",
                "fuentes": [
                    dict(FUENTE, nombre=nombre) for nombre in feeds
                ],
            }
        }
        respuestas = [(feed, None) for feed in feeds.values()]
        with mock.patch(
            "noticias.fuentes.descargar_feed", side_effect=respuestas
        ), mock.patch("noticias.time.time", return_value=AHORA), mock.patch(
            "noticias.time.sleep"
        ):
            return noticias.construir_radar(categorias, 7, 3, 8, None)

    def test_dormida_va_en_su_campo_y_no_cuenta_como_error(self):
        radar = self.construir(
            {
                "Viva": feed_con(crear_entrada(1, 1)),
                "Congelada": feed_con(crear_entrada(2, 400)),
            }
        )

        self.assertEqual(
            radar["dormidas"],
            [{"categoria": "cat", "fuente": "Congelada", "dias": 400}],
        )
        self.assertEqual(radar["avisos"], [])
        self.assertEqual(radar["resumen"]["con_error"], 0)
        self.assertEqual(radar["resumen"]["fuentes_consultadas"], 2)

    def test_sin_dormidas_el_campo_es_una_lista_vacia(self):
        radar = self.construir({"Viva": feed_con(crear_entrada(1, 1))})

        self.assertEqual(radar["dormidas"], [])

    def test_fuente_que_falla_es_error_y_no_dormida(self):
        categorias = {
            "cat": {"titulo": "Categoría", "fuentes": [dict(FUENTE)]}
        }
        with mock.patch(
            "noticias.fuentes.descargar_feed",
            return_value=(None, "HTTP 500: error"),
        ), mock.patch("noticias.time.sleep"):
            radar = noticias.construir_radar(categorias, 7, 3, 8, None)

        self.assertEqual(radar["dormidas"], [])
        self.assertEqual(radar["resumen"]["con_error"], 1)
        self.assertEqual(len(radar["avisos"]), 1)


class TestMostrarDormidas(unittest.TestCase):
    def mostrar(self, radar):
        salida = io.StringIO()
        with redirect_stdout(salida):
            noticias.mostrar_dormidas(radar)
        return salida.getvalue()

    def test_muestra_categoria_fuente_y_dias(self):
        texto = self.mostrar(
            {
                "dormidas": [
                    {"categoria": "futbol", "fuente": "Congelada", "dias": 580}
                ]
            }
        )

        self.assertIn("más de 60 días", texto)
        self.assertIn("futbol / Congelada", texto)
        self.assertIn("hace 580 días", texto)

    def test_lista_vacia_no_imprime_nada(self):
        self.assertEqual(self.mostrar({"dormidas": []}), "")

    def test_radar_sin_la_clave_no_imprime_ni_falla(self):
        self.assertEqual(self.mostrar({"avisos": []}), "")


if __name__ == "__main__":
    unittest.main()
