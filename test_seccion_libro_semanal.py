"""Pruebas de la sección libro_semanal (sin red: respuesta de Gutendex inventada)."""

import unittest
from datetime import date, datetime

import motor_secciones
import telegram_texto
from secciones import libro_semanal as seccion


HOY = date(2026, 12, 26)  # sábado, semana ISO 52


def libro(identificador, titulo="Libro", autor="Galdós, Benito Pérez", **extra):
    datos = {
        "id": identificador,
        "title": titulo,
        "authors": [{"name": autor, "birth_year": 1843, "death_year": 1920}],
        "formats": {
            "text/html": f"https://www.gutenberg.org/ebooks/{identificador}.html.images",
            "image/jpeg": f"https://www.gutenberg.org/cache/epub/{identificador}/cover.jpg",
        },
        "download_count": 12345,
    }
    datos.update(extra)
    return datos


def ctx(respuesta=None, motivo=None, hoy=HOY):
    return {"hoy": hoy, "ahora": datetime(hoy.year, hoy.month, hoy.day, 7, 17),
            "momento": "manana", "opciones": {},
            "descargar_json": lambda url: (respuesta, motivo),
            "radar": None, "registro": None, "seguidos": []}


class PruebasLibroSemanal(unittest.TestCase):
    def test_normal(self):
        libros = [libro(i, titulo=f"Libro {i}") for i in range(1, 41)]
        resultado = seccion.generar(ctx({"results": libros}))
        texto = resultado["texto"]
        # Semana 52 entre los 32 primeros: 52 % 32 = 20 → el libro con id 21.
        self.assertIn("📖 <b>Libro 21</b>", texto)
        self.assertIn("✍️ Benito Pérez Galdós (1843–1920)", texto)
        self.assertIn("⬇️ 12.345 descargas", texto)
        self.assertIn('<a href="https://www.gutenberg.org/ebooks/21">Ficha y descargas</a>', texto)
        self.assertIn(">Leer online</a>", texto)
        self.assertEqual(resultado["imagen"],
                         "https://www.gutenberg.org/cache/epub/21/cover.jpg")
        self.assertEqual(resultado["avisos"], [])
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1000)

    def test_mismo_libro_toda_la_semana(self):
        libros = {"results": [libro(i, titulo=f"L{i}") for i in range(1, 33)]}
        lunes = seccion.generar(ctx(libros, hoy=date(2026, 12, 21)))["texto"]
        domingo = seccion.generar(ctx(libros, hoy=date(2026, 12, 27)))["texto"]
        self.assertEqual(lunes, domingo)

    def test_nombre_natural(self):
        self.assertEqual(seccion.nombre_natural("Cervantes Saavedra, Miguel de"),
                         "Miguel de Cervantes Saavedra")
        self.assertEqual(seccion.nombre_natural("Hugo, Victor (Victor Marie)"), "Victor Hugo")
        self.assertEqual(seccion.nombre_natural("Anónimo"), "Anónimo")
        self.assertEqual(seccion.nombre_natural("Smith, John, Jr."), "John Smith Jr.")
        self.assertEqual(seccion.nombre_natural(None), "")

    def test_red_caida(self):
        resultado = seccion.generar(ctx(motivo="timeout"))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["Gutendex: timeout"])

    def test_datos_raros(self):
        raros = {"results": [None, {"id": "7", "title": "id texto"}, {"id": 8, "title": ""},
                             {"id": True, "title": "bool"},
                             {"id": 9, "title": "Sin nada más", "authors": "x",
                              "formats": None, "download_count": "mucho"}]}
        resultado = seccion.generar(ctx(raros))
        texto = resultado["texto"]
        self.assertIn("<b>Sin nada más</b>", texto)
        self.assertIn("Autor desconocido", texto)
        self.assertNotIn("descargas en", texto)
        self.assertNotIn("Leer online", texto)
        self.assertNotIn("imagen", resultado)
        for respuesta in ({"results": []}, {"results": "no"}, [1, 2], None):
            vacio = seccion.generar(ctx(respuesta))
            self.assertIsNone(vacio["texto"])
            self.assertTrue(vacio["avisos"])

    def test_portada_http_o_rara_no_se_usa(self):
        uno = libro(1, formats={"image/jpeg": "http://inseguro.com/a.jpg",
                                "text/html": "javascript:alert(1)"})
        resultado = seccion.generar(ctx({"results": [uno]}))
        self.assertNotIn("imagen", resultado)
        self.assertNotIn("javascript", resultado["texto"])

    def test_escapado(self):
        uno = libro(1, titulo="<b>Título</b> & más", autor="<script>, Pepe")
        texto = seccion.generar(ctx({"results": [uno]}))["texto"]
        self.assertIn("<b>&lt;b&gt;Título&lt;/b&gt; &amp; más</b>", texto)
        self.assertIn("Pepe &lt;script&gt;", texto)


    def test_contexto_roto_no_lanza(self):
        for raro in (None, {}, {"hoy": HOY}, {"descargar_json": print}, "x"):
            resultado = seccion.generar(raro)
            self.assertIsNone(resultado["texto"])
            self.assertTrue(resultado["avisos"])

    def test_anios_raros_de_autor(self):
        autores = [{"name": "Platón", "birth_year": -428, "death_year": -348},
                   {"name": "Raro", "birth_year": True, "death_year": False}]
        self.assertEqual(seccion.texto_autores(autores),
                         "Platón (428 a. C.–348 a. C.), Raro")

    def test_caption_con_imagen_cabe(self):
        # Peor caso: título y autores muy largos; el bloque con imagen debe ir
        # entero como caption (<= 1024) sin partirse.
        autores = [{"name": "Apellido " * 30 + ", Nombre", "birth_year": 1800,
                    "death_year": 1880}] * 3
        libros = [libro(i, titulo="Título " * 60, authors=autores) for i in range(1, 33)]
        resultados, avisos = motor_secciones.ejecutar([seccion], ctx({"results": libros}))
        self.assertEqual(avisos, [])
        mensajes = motor_secciones.a_mensajes(resultados)
        self.assertEqual(mensajes[0]["tipo"], "foto")
        self.assertEqual(len(mensajes), 1)
        self.assertLessEqual(telegram_texto.longitud_visible_html(mensajes[0]["caption"]),
                             motor_secciones.LIMITE_CAPTION)


if __name__ == "__main__":
    unittest.main()
