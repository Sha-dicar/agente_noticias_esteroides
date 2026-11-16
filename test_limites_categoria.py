"""Pruebas del límite opcional de noticias por categoría."""

import io
import unittest
from contextlib import redirect_stdout
from unittest import mock

import noticias


def crear_categoria(maximo=None):
    categoria = {
        "titulo": "Categoría",
        "fuentes": [
            {
                "nombre": "Fuente A",
                "url": "https://example.com/a",
                "idioma": "es",
                "tipo": "actualidad",
            },
            {
                "nombre": "Fuente B",
                "url": "https://example.com/b",
                "idioma": "es",
                "tipo": "actualidad",
            },
            {
                "nombre": "Fuente C",
                "url": "https://example.com/c",
                "idioma": "es",
                "tipo": "actualidad",
            },
        ],
    }
    if maximo is not None:
        categoria["max"] = maximo
    return categoria


def crear_noticia(titulo, fuente, fecha):
    return {
        "titulo": titulo,
        "enlace": f"https://example.com/{titulo.lower()}",
        "fuente": fuente,
        "categoria": "cat",
        "fecha": fecha,
        "descripcion": "",
    }


def ejecutar_radar(categoria, max_categoria, listas):
    def procesar(fuente, *args, **kwargs):
        return {
            "noticias": listas[fuente["nombre"]],
            "sin_fecha": 0,
            "excluidas": 0,
            "ya_vistas": 0,
            "duplicadas": 0,
            "contenido": 0,
            "dormida": None,
            "motivo": None,
        }

    with mock.patch(
        "noticias.procesar_fuente", side_effect=procesar
    ), mock.patch("noticias.time.sleep"):
        radar = noticias.construir_radar(
            {"cat": categoria},
            7,
            3,
            max_categoria,
            None,
        )

    return radar["categorias"][0]["noticias"]


class TestValidarMaxCategoria(unittest.TestCase):
    def validar(self, categoria):
        datos = {"categorias": {"cat": categoria}}
        with redirect_stdout(io.StringIO()):
            return noticias.validar_config(datos, "config.json")

    def test_acepta_entero_positivo(self):
        self.assertIsNotNone(self.validar(crear_categoria(2)))

    def test_acepta_si_no_existe(self):
        self.assertIsNotNone(self.validar(crear_categoria()))

    def test_rechaza_valores_invalidos(self):
        for valor in (0, -1, "2", True, False):
            with self.subTest(valor=valor):
                self.assertIsNone(self.validar(crear_categoria(valor)))

        categoria = crear_categoria()
        categoria["max"] = None
        self.assertIsNone(self.validar(categoria))


class TestLimiteCategoriaRadar(unittest.TestCase):
    def test_categoria_limita_a_dos(self):
        categoria = crear_categoria(2)
        listas = {
            "Fuente A": [
                crear_noticia("A1", "Fuente A", 100),
                crear_noticia("A2", "Fuente A", 90),
            ],
            "Fuente B": [
                crear_noticia("B1", "Fuente B", 95),
                crear_noticia("B2", "Fuente B", 85),
            ],
            "Fuente C": [
                crear_noticia("C1", "Fuente C", 80),
                crear_noticia("C2", "Fuente C", 70),
            ],
        }

        noticias_mostradas = ejecutar_radar(categoria, 10, listas)

        self.assertEqual(len(noticias_mostradas), 2)

    def test_sin_max_usa_limite_global(self):
        categoria = crear_categoria()
        listas = {
            "Fuente A": [crear_noticia("A1", "Fuente A", 100)],
            "Fuente B": [crear_noticia("B1", "Fuente B", 95)],
            "Fuente C": [crear_noticia("C1", "Fuente C", 90)],
        }

        noticias_mostradas = ejecutar_radar(categoria, 3, listas)

        self.assertEqual(len(noticias_mostradas), 3)

    def test_limite_global_menor_gana(self):
        categoria = crear_categoria(5)
        listas = {
            "Fuente A": [crear_noticia("A1", "Fuente A", 100)],
            "Fuente B": [crear_noticia("B1", "Fuente B", 95)],
            "Fuente C": [crear_noticia("C1", "Fuente C", 90)],
        }

        noticias_mostradas = ejecutar_radar(categoria, 2, listas)

        self.assertEqual(len(noticias_mostradas), 2)

    def test_reparto_por_turnos_sigue_funcionando(self):
        categoria = crear_categoria(2)
        listas = {
            "Fuente A": [
                crear_noticia("A1", "Fuente A", 100),
                crear_noticia("A2", "Fuente A", 90),
            ],
            "Fuente B": [
                crear_noticia("B1", "Fuente B", 95),
                crear_noticia("B2", "Fuente B", 85),
            ],
            "Fuente C": [],
        }

        noticias_mostradas = ejecutar_radar(categoria, 10, listas)

        self.assertEqual(
            [noticia["titulo"] for noticia in noticias_mostradas],
            ["A1", "B1"],
        )

    def test_una_fuente_puede_cubrir_el_limite(self):
        categoria = crear_categoria(2)
        listas = {
            "Fuente A": [
                crear_noticia("A1", "Fuente A", 100),
                crear_noticia("A2", "Fuente A", 90),
                crear_noticia("A3", "Fuente A", 80),
            ],
            "Fuente B": [],
            "Fuente C": [],
        }

        noticias_mostradas = ejecutar_radar(categoria, 10, listas)

        self.assertEqual(
            [noticia["titulo"] for noticia in noticias_mostradas],
            ["A1", "A2"],
        )


if __name__ == "__main__":
    unittest.main()
