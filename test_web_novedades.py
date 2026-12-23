"""Pruebas del rediseño de la web: orden de la portada, gráficas ajustadas a
los días con datos, atajos, compartir y «La palabra del día». Sin red."""

import json
import os
import re
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

import web
import web_palabra

AHORA = datetime(2026, 12, 21, 8, 30, tzinfo=timezone.utc)
SECCION = [{"id": "s", "titulo": "Sección", "texto": "Hola"}]


def radar(*noticias):
    return {"categorias": [{"id": "tec", "titulo": "Tecnología", "noticias": list(noticias)}]}


def noticia(titulo="Titular", enlace="https://x.es/1", **extra):
    return {"titulo": titulo, "enlace": enlace, "fuente": "Medio",
            "fecha": AHORA.timestamp() - 3600, **extra}


def historial(*dias):
    return {"noticias": [{"titulo": f"T{d}", "fuente": "M", "categoria": "tec",
                          "clave_enlace": f"https://x.es/{d}",
                          "visto": (AHORA - timedelta(days=d)).isoformat()} for d in dias]}


def sitio(*argumentos):
    """{nombre: contenido} de una generación completa, sin pasar por el disco."""
    paginas = {}

    def apuntar(ruta, contenido):
        paginas[os.path.basename(ruta)] = contenido

    with mock.patch("web._escribir", apuntar), mock.patch("web.os.makedirs"):
        web.generar_sitio("publico", *(argumentos or (None,)), ahora=AHORA)
    return paginas


class TestPortada(unittest.TestCase):
    def test_las_noticias_van_antes_que_el_boletin(self):
        portada = sitio(radar(noticia()), SECCION)["index.html"]
        self.assertLess(portada.index('id="noticias"'), portada.index('id="cat-tec"'))
        self.assertLess(portada.index('id="cat-tec"'), portada.index('id="boletin"'))
        self.assertIn('href="#boletin"', portada)

    def test_sin_noticias_o_sin_boletin_no_hay_enlaces_huerfanos(self):
        for argumentos in ((None, SECCION), (radar(noticia()), None), (None, None)):
            with self.subTest(argumentos=argumentos):
                portada = sitio(*argumentos)["index.html"]
                self.assertNotIn('href="#boletin"', portada)
                self.assertNotIn('href="#noticias"', portada)

    def test_foto_enlazada_y_compartir_solo_si_hay_enlace(self):
        foto = "https://x.es/f.jpg"
        con = sitio(radar(noticia(imagen=foto)))["index.html"]
        self.assertRegex(con, r'<div class="foto"><a href="https://x\.es/1"[^>]*'
                              r'rel="noopener noreferrer" tabindex="-1" aria-hidden="true"><img')
        self.assertIn('class="compartir"', con)
        sin = sitio(radar(noticia(enlace="javascript:alert(1)", imagen=foto)))["index.html"]
        self.assertIn('<div class="foto"><img', sin)
        self.assertNotIn('class="compartir"', sin)

    def test_los_scripts_de_la_portada_encuentran_sus_elementos(self):
        portada = sitio(radar(noticia()))["index.html"]
        for codigo in (web.JS_NOTICIAS, web.JS_COMUN, web.JS_FILTROS):
            self.assertIn(codigo, portada)
            for buscado in re.findall(r"getElementById\('([^']+)'\)", codigo):
                self.assertIn(f'id="{buscado}"', portada)
        # "Sin leer" necesita la marca que pone JS_NOTICIAS.
        self.assertLess(portada.index(web.JS_NOTICIAS), portada.index(web.JS_FILTROS))


class TestGraficas(unittest.TestCase):
    def test_dias_de_grafica(self):
        hoy = date(2026, 12, 21)
        for hace, esperado in ((-1, 7), (0, 7), (6, 7), (7, 8), (29, 30), (30, 30), (500, 30)):
            with self.subTest(hace=hace):
                dias = web.dias_de_grafica(hoy - timedelta(days=hace), hoy, 30)
                self.assertEqual(len(dias), esperado)
                self.assertEqual(dias[-1], hoy)
                self.assertEqual(dias, sorted(set(dias)))

    def test_cada_barra_lleva_a_un_dia_que_existe(self):
        pagina = sitio(None, None, historial(0, 0, 3, 12))["archivo.html"]
        destinos = re.findall(r'<a class="col" href="#(dia-[\d-]+)"', pagina)
        self.assertEqual(destinos, ["dia-2026-12-09", "dia-2026-12-18", "dia-2026-12-21"])
        for destino in destinos:
            self.assertEqual(pagina.count(f'id="{destino}"'), 1)
        self.assertEqual(len(re.findall('class="col"', pagina)), 13)

    def test_estadisticas_hasta_noventa_dias(self):
        for hace, texto in ((2, "en 7 días"), (40, "en 41 días"), (89, "en 90 días"), (300, "en 7 días")):
            with self.subTest(hace=hace):
                pagina = sitio(None, None, historial(0, hace))["estadisticas.html"]
                self.assertIn(f"noticias {texto}", pagina)

    def test_la_media_de_la_grafica_es_la_del_resumen(self):
        pagina = sitio(None, None, historial(0, 0, 0, 1))["estadisticas.html"]
        self.assertIn("<b>2,0</b><span>de media al día", pagina)
        self.assertIn("media de 2,0 por día", pagina)

    def test_etiquetas_del_eje_sin_amontonarse(self):
        for hace in (2, 20, 45, 89):
            pagina = sitio(None, None, historial(0, hace))["estadisticas.html"]
            grafica = re.search(r'id="svg-dias".*?</svg>', pagina, re.S).group(0)
            etiquetas = re.findall(r">\d+/\d+</text>", grafica)
            self.assertTrue(3 <= len(etiquetas) <= 7, (hace, etiquetas))


class TestPalabra(unittest.TestCase):
    def test_lista_valida(self):
        with open(web_palabra.RUTA_PALABRAS, encoding="utf-8") as archivo:
            crudas = json.load(archivo)["palabras"]
        self.assertEqual(web_palabra.cargar_palabras(), crudas)  # no se descarta ninguna
        self.assertEqual(len(crudas), len(set(crudas)))
        self.assertGreaterEqual(len(crudas), 365)  # más de un año sin repetir

    def test_lista_que_falta_o_rota(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "p.json")
            self.assertEqual(web_palabra.cargar_palabras(ruta), [])
            for contenido, esperado in (("{", []), ("[]", []), ('{"palabras": 3}', []),
                                        ('{"palabras": ["perro", "PERRO", "gato", 5, "ratón", "</scr"]}', ["perro"])):
                with open(ruta, "w", encoding="utf-8") as archivo:
                    archivo.write(contenido)
                self.assertEqual(web_palabra.cargar_palabras(ruta), esperado)

    def test_pagina_completa(self):
        paginas = sitio(None)
        pagina = paginas["palabra.html"]
        self.assertEqual(pagina.count('class="fila-letras"'), 6)
        self.assertEqual(pagina.count('class="letra"'), 30)
        self.assertEqual(len(re.findall(r'data-tecla="[a-zñ]"', pagina)), 27)
        for buscado in re.findall(r"getElementById\('([^']+)'\)", web_palabra.JS_PALABRA):
            self.assertIn(f'id="{buscado}"', pagina)
        for clave in ("jugadas", "ganadas", "racha"):
            self.assertIn(f'id="p-{clave}"', pagina)
        self.assertIn(web.hash_csp(web_palabra.JS_PALABRA), pagina)
        # Los dos juegos se enlazan entre sí.
        self.assertIn('href="palabra.html"', paginas["juego.html"])
        self.assertIn('<a href="palabra.html" aria-current="true">', pagina)

    def test_accesos_directos_del_manifest(self):
        paginas = sitio(None)
        for acceso in json.loads(paginas["manifest.webmanifest"])["shortcuts"]:
            self.assertIn(acceso["url"], paginas)


if __name__ == "__main__":
    unittest.main()
