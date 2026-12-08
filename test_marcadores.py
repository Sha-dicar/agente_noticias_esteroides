"""Pruebas de los marcadores "(sin enlace)" y "(sin título)".

Los marcadores no son datos reales: no deben usarse como clave para detectar
duplicados ni guardarse en el historial como si identificaran una noticia.
"""

import unittest

import fuentes
import historial
import noticias


def crear_noticia(titulo="Titular", enlace="https://example.com/a", fecha=1000):
    return {
        "titulo": titulo,
        "enlace": enlace,
        "fuente": "Fuente",
        "categoria": "cat",
        "fecha": fecha,
        "descripcion": "",
    }


class TestClaves(unittest.TestCase):
    def test_marcador_de_enlace_no_tiene_clave(self):
        self.assertIsNone(fuentes.clave_enlace(fuentes.SIN_ENLACE))
        self.assertIsNone(fuentes.clave_enlace(""))
        self.assertIsNone(fuentes.clave_enlace("   "))
        self.assertIsNone(fuentes.clave_enlace(None))

    def test_url_malformada_no_lanza_error_y_no_tiene_clave(self):
        self.assertIsNone(fuentes.clave_enlace("https://[roto"))
        self.assertIsNone(fuentes.clave_enlace("http://[::1"))

    def test_marcador_de_titulo_no_tiene_clave(self):
        self.assertIsNone(fuentes.clave_titulo(fuentes.SIN_TITULO))
        self.assertIsNone(fuentes.clave_titulo(""))
        self.assertIsNone(fuentes.clave_titulo("   "))
        self.assertIsNone(fuentes.clave_titulo(None))

    def test_valores_reales_siguen_teniendo_clave(self):
        self.assertEqual(
            fuentes.clave_enlace("HTTPS://Example.com/Noticia/?utm_source=x"),
            "https://example.com/Noticia",
        )
        self.assertEqual(fuentes.clave_titulo("Un  Titular"), "un titular")

    def test_normalizar_entrada_usa_los_marcadores(self):
        noticia = fuentes.normalizar_entrada(
            {}, "Fuente", "cat", "actualidad", "es", lambda texto: texto
        )

        self.assertEqual(noticia["titulo"], fuentes.SIN_TITULO)
        self.assertEqual(noticia["enlace"], fuentes.SIN_ENLACE)
        self.assertIsNone(fuentes.clave_enlace(noticia["enlace"]))
        self.assertIsNone(fuentes.clave_titulo(noticia["titulo"]))


class TestQuitarDuplicadas(unittest.TestCase):
    def test_dos_sin_enlace_con_titulos_distintos_se_conservan(self):
        lista = [
            crear_noticia("Uno", fuentes.SIN_ENLACE),
            crear_noticia("Dos", fuentes.SIN_ENLACE),
        ]

        resultado = noticias.quitar_duplicadas(lista, set(), set())

        self.assertEqual([n["titulo"] for n in resultado], ["Uno", "Dos"])

    def test_sin_enlace_con_el_mismo_titulo_se_deduplica_por_titulo(self):
        lista = [
            crear_noticia("Uno", fuentes.SIN_ENLACE),
            crear_noticia("uno", fuentes.SIN_ENLACE),
        ]

        resultado = noticias.quitar_duplicadas(lista, set(), set())

        self.assertEqual(len(resultado), 1)

    def test_sin_titulo_con_enlaces_distintos_se_conservan(self):
        lista = [
            crear_noticia(fuentes.SIN_TITULO, "https://example.com/a"),
            crear_noticia(fuentes.SIN_TITULO, "https://example.com/b"),
        ]

        resultado = noticias.quitar_duplicadas(lista, set(), set())

        self.assertEqual(len(resultado), 2)

    def test_sin_titulo_con_el_mismo_enlace_se_deduplica_por_enlace(self):
        lista = [
            crear_noticia(fuentes.SIN_TITULO, "https://example.com/a"),
            crear_noticia(fuentes.SIN_TITULO, "https://example.com/a/"),
        ]

        resultado = noticias.quitar_duplicadas(lista, set(), set())

        self.assertEqual(len(resultado), 1)

    def test_conjuntos_vistos_no_se_ensucian_con_marcadores(self):
        enlaces = set()
        titulos = set()
        lista = [crear_noticia(fuentes.SIN_TITULO, fuentes.SIN_ENLACE)]

        noticias.quitar_duplicadas(lista, enlaces, titulos)

        self.assertEqual(enlaces, set())
        self.assertEqual(titulos, set())

    def test_noticia_sin_ninguna_clave_no_se_deduplica(self):
        lista = [
            crear_noticia(fuentes.SIN_TITULO, fuentes.SIN_ENLACE),
            crear_noticia(fuentes.SIN_TITULO, fuentes.SIN_ENLACE),
        ]

        resultado = noticias.quitar_duplicadas(lista, set(), set())

        self.assertEqual(len(resultado), 2)


class TestRepartirPorTurnos(unittest.TestCase):
    def test_dos_fuentes_con_noticias_sin_enlace_no_se_confunden(self):
        listas = [
            [crear_noticia("Uno", fuentes.SIN_ENLACE, fecha=2000)],
            [crear_noticia("Dos", fuentes.SIN_ENLACE, fecha=1000)],
        ]

        elegidas, duplicadas, _ = noticias.repartir_por_turnos(
            listas, 5, set(), set()
        )

        self.assertEqual(
            sorted(n["titulo"] for n in elegidas), ["Dos", "Uno"]
        )
        self.assertEqual(duplicadas, 0)

    def test_mismo_titulo_sin_enlace_sigue_contando_como_duplicada(self):
        listas = [
            [crear_noticia("Igual", fuentes.SIN_ENLACE, fecha=2000)],
            [crear_noticia("igual", fuentes.SIN_ENLACE, fecha=1000)],
        ]

        elegidas, duplicadas, _ = noticias.repartir_por_turnos(
            listas, 5, set(), set()
        )

        self.assertEqual(len(elegidas), 1)
        self.assertEqual(duplicadas, 1)

    def test_sin_titulo_con_enlaces_distintos_no_se_confunden(self):
        listas = [
            [crear_noticia(fuentes.SIN_TITULO, "https://example.com/a", 2000)],
            [crear_noticia(fuentes.SIN_TITULO, "https://example.com/b", 1000)],
        ]

        elegidas, duplicadas, _ = noticias.repartir_por_turnos(
            listas, 5, set(), set()
        )

        self.assertEqual(len(elegidas), 2)
        self.assertEqual(duplicadas, 0)


class TestHistorial(unittest.TestCase):
    def test_registrar_noticia_sin_enlace_guarda_clave_nula(self):
        registro = historial.nuevo()

        historial.registrar(
            registro, crear_noticia("Uno", fuentes.SIN_ENLACE)
        )

        entrada = registro["noticias"][0]
        self.assertIsNone(entrada["clave_enlace"])
        self.assertEqual(entrada["clave_titulo"], "uno")

    def test_otra_noticia_sin_enlace_no_cuenta_como_vista(self):
        registro = historial.nuevo()
        historial.registrar(
            registro, crear_noticia("Uno", fuentes.SIN_ENLACE)
        )

        siguiente = crear_noticia("Dos", fuentes.SIN_ENLACE)

        self.assertFalse(historial.esta_vista(siguiente, registro))

    def test_sin_enlace_sigue_reconociendose_por_titulo(self):
        registro = historial.nuevo()
        historial.registrar(
            registro, crear_noticia("Uno", fuentes.SIN_ENLACE)
        )

        repetida = crear_noticia("UNO", fuentes.SIN_ENLACE)

        self.assertTrue(historial.esta_vista(repetida, registro))

    def test_sin_titulo_con_otro_enlace_no_cuenta_como_vista(self):
        registro = historial.nuevo()
        historial.registrar(
            registro,
            crear_noticia(fuentes.SIN_TITULO, "https://example.com/a"),
        )

        siguiente = crear_noticia(fuentes.SIN_TITULO, "https://example.com/b")

        self.assertFalse(historial.esta_vista(siguiente, registro))

    def test_entrada_antigua_con_marcador_no_bloquea(self):
        # Historiales guardados antes del cambio pueden tener el marcador como
        # clave; no deben afectar a noticias nuevas sin enlace.
        registro = {
            "version": 1,
            "noticias": [
                {
                    "clave_enlace": "(sin enlace)",
                    "clave_titulo": "(sin título)",
                }
            ],
        }

        nueva = crear_noticia(fuentes.SIN_TITULO, fuentes.SIN_ENLACE)

        self.assertFalse(historial.esta_vista(nueva, registro))

    def test_entrada_con_claves_nulas_no_bloquea(self):
        registro = {
            "version": 1,
            "noticias": [{"clave_enlace": None, "clave_titulo": None}],
        }

        nueva = crear_noticia(fuentes.SIN_TITULO, fuentes.SIN_ENLACE)

        self.assertFalse(historial.esta_vista(nueva, registro))


if __name__ == "__main__":
    unittest.main()
