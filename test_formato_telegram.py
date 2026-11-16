"""Pruebas puras del formateador de mensajes para Telegram."""

import unittest

import formato_telegram


IMAGEN = "https://example.com/foto.jpg"


def hace_cuanto(fecha):
    return "hace 1 h"


def crear_noticia(numero=1, **cambios):
    noticia = {
        "titulo": f"Noticia {numero}",
        "enlace": f"https://example.com/noticia-{numero}",
        "fuente": "Fuente",
        "categoria": "cat",
        "fecha": 1000,
        "descripcion": "",
        "imagen": None,
    }
    noticia.update(cambios)
    return noticia


def crear_categoria(noticias, id_categoria="cat", titulo="Categoría"):
    return {
        "id": id_categoria,
        "titulo": titulo,
        "noticias": noticias,
        "omitidas": {
            "sin_fecha": 0,
            "excluidas": 0,
            "duplicadas": 0,
            "ya_vistas": 0,
        },
    }


def crear_radar(categorias):
    return {
        "categorias": categorias,
        "resumen": {"fuentes_consultadas": 1, "con_error": 0},
        "avisos": [],
    }


def formatear(noticias, max_imagenes=None, max_descripcion=400):
    radar = crear_radar([crear_categoria(noticias)])
    return formato_telegram.formatear_radar(
        radar,
        max_descripcion,
        hace_cuanto,
        max_imagenes,
    )


class TestSeleccionImagenes(unittest.TestCase):
    def test_por_defecto_envia_todas_las_imagenes(self):
        noticias = [
            crear_noticia(1, imagen=IMAGEN),
            crear_noticia(2),
            crear_noticia(3, imagen="https://example.com/otra.jpg"),
        ]

        mensajes = formatear(noticias)

        fotos = [m for m in mensajes if m["tipo"] == "foto"]
        textos = [m for m in mensajes if m["tipo"] == "texto"]
        self.assertEqual(len(fotos), 2)
        self.assertEqual(
            [m["imagen"] for m in fotos],
            [IMAGEN, "https://example.com/otra.jpg"],
        )
        self.assertEqual(len(textos), 1)
        self.assertEqual([n["titulo"] for n in textos[0]["noticias"]], ["Noticia 2"])

    def test_por_defecto_envia_mas_de_dos_imagenes_y_el_resto_texto(self):
        noticias = [
            crear_noticia(1, imagen=IMAGEN),
            crear_noticia(2),
            crear_noticia(3, imagen="https://example.com/tres.jpg"),
            crear_noticia(4, imagen="https://example.com/cuatro.jpg"),
        ]

        mensajes = formatear(noticias, max_imagenes=None)

        fotos = [m for m in mensajes if m["tipo"] == "foto"]
        textos = [m for m in mensajes if m["tipo"] == "texto"]

        self.assertEqual(
            [m["imagen"] for m in fotos],
            [
                IMAGEN,
                "https://example.com/tres.jpg",
                "https://example.com/cuatro.jpg",
            ],
        )
        self.assertEqual(len(textos), 1)
        self.assertEqual(
            [n["titulo"] for n in textos[0]["noticias"]],
            ["Noticia 2"],
        )

    def test_limite_de_imagenes_por_categoria(self):
        noticias = [
            crear_noticia(1, imagen=IMAGEN),
            crear_noticia(2, imagen="https://example.com/dos.jpg"),
            crear_noticia(3, imagen="https://example.com/tres.jpg"),
        ]

        mensajes = formatear(noticias, max_imagenes=1)

        fotos = [m for m in mensajes if m["tipo"] == "foto"]
        textos = [m for m in mensajes if m["tipo"] == "texto"]
        self.assertEqual(len(fotos), 1)
        self.assertEqual(fotos[0]["imagen"], IMAGEN)
        self.assertEqual(
            [n["titulo"] for n in textos[0]["noticias"]],
            ["Noticia 2", "Noticia 3"],
        )

    def test_cero_desactiva_las_fotos(self):
        noticias = [
            crear_noticia(1, imagen=IMAGEN),
            crear_noticia(2, imagen="https://example.com/dos.jpg"),
        ]

        mensajes = formatear(noticias, max_imagenes=0)

        self.assertFalse(any(m["tipo"] == "foto" for m in mensajes))
        textos = [m for m in mensajes if m["tipo"] == "texto"]
        self.assertEqual(len(textos), 1)
        self.assertEqual(len(textos[0]["noticias"]), 2)

    def test_imagen_http_no_es_valida(self):
        noticias = [crear_noticia(1, imagen="http://example.com/foto.jpg")]

        mensajes = formatear(noticias)

        self.assertFalse(any(m["tipo"] == "foto" for m in mensajes))
        self.assertEqual(mensajes[0]["tipo"], "texto")

    def test_limite_negativo_es_error(self):
        with self.assertRaises(ValueError):
            formatear([crear_noticia(1)], max_imagenes=-1)


class TestCaptions(unittest.TestCase):
    def test_caption_completo_si_cabe(self):
        noticias = [
            crear_noticia(
                1,
                imagen=IMAGEN,
                descripcion="Descripción breve.",
            )
        ]

        mensajes = formatear(noticias)

        self.assertEqual(len(mensajes), 2)
        foto = mensajes[0]
        self.assertEqual(foto["tipo"], "foto")
        self.assertIn("Descripción breve.", foto["caption"])
        self.assertNotIn("texto_individual", [m["tipo"] for m in mensajes])

    def test_caption_largo_usa_foto_corta_y_texto_completo(self):
        descripcion = "x " * 600
        noticias = [
            crear_noticia(1, imagen=IMAGEN, descripcion=descripcion)
        ]

        mensajes = formatear(noticias, max_descripcion=1500)

        foto = mensajes[0]
        texto = mensajes[1]
        self.assertEqual(foto["tipo"], "foto")
        self.assertFalse(foto["obligatoria"])
        self.assertNotIn("x x", foto["caption"])
        self.assertEqual(texto["tipo"], "texto_individual")
        self.assertTrue(texto["obligatoria"])
        self.assertIn("x x", texto["texto"])

    def test_caption_corto_tampoco_cabe_entonces_foto_sin_caption(self):
        noticias = [
            crear_noticia(
                1,
                titulo="T" * 1100,
                imagen=IMAGEN,
                descripcion="Texto.",
            )
        ]

        mensajes = formatear(noticias)

        foto = mensajes[0]
        self.assertEqual(foto["tipo"], "foto")
        self.assertEqual(foto["caption"], "")
        self.assertEqual(mensajes[1]["tipo"], "texto_individual")
        self.assertIn("T" * 1100, mensajes[1]["texto"])

    def test_caption_utf16_justo_en_el_limite(self):
        noticias = [
            crear_noticia(
                1,
                titulo="T",
                imagen=IMAGEN,
                # El encabezado "Categoría" y su salto suman 10 unidades.
                descripcion="😀" * 497,
            )
        ]

        mensajes = formatear(noticias, max_descripcion=1500)

        self.assertEqual(len(mensajes), 2)
        self.assertEqual(mensajes[0]["tipo"], "foto")
        self.assertIn("😀", mensajes[0]["caption"])

    def test_caption_utf16_pasado_el_limite(self):
        noticias = [
            crear_noticia(
                1,
                titulo="T",
                imagen=IMAGEN,
                descripcion="😀" * 498,
            )
        ]

        mensajes = formatear(noticias, max_descripcion=1500)

        self.assertEqual(
            [m["tipo"] for m in mensajes],
            ["foto", "texto_individual", "resumen"],
        )
        self.assertNotIn("😀", mensajes[0]["caption"])
        self.assertIn("😀", mensajes[1]["texto"])

    def test_texto_individual_demasiado_largo_es_error(self):
        noticias = [
            crear_noticia(
                1,
                imagen=IMAGEN,
                descripcion="x " * 3000,
            )
        ]

        with self.assertRaises(ValueError):
            formatear(noticias, max_descripcion=6000)


class TestTextoYHtml(unittest.TestCase):
    def test_conserva_parrafos(self):
        noticias = [
            crear_noticia(1, descripcion="Primer párrafo.\n\nSegundo párrafo.")
        ]

        mensajes = formatear(noticias)

        self.assertIn(
            "Primer párrafo.\n\nSegundo párrafo.",
            mensajes[0]["texto"],
        )

    def test_numeracion_solo_en_texto(self):
        noticias = [
            crear_noticia(1, imagen=IMAGEN),
            crear_noticia(2),
        ]

        mensajes = formatear(noticias)

        foto = mensajes[0]
        texto = mensajes[1]
        self.assertNotIn("1. ", foto["caption"])
        self.assertIn("1. ", texto["texto"])

    def test_encabezado_en_foto_y_en_texto(self):
        noticias = [
            crear_noticia(1, imagen=IMAGEN),
            crear_noticia(2),
        ]

        mensajes = formatear(noticias)

        self.assertTrue(
            mensajes[0]["caption"].startswith("<b>Categoría</b>\n")
        )
        self.assertTrue(
            mensajes[0]["texto"].startswith("<b>Categoría</b>\n")
        )
        self.assertIn("<b>Categoría</b>", mensajes[1]["texto"])

    def test_cada_foto_lleva_el_encabezado(self):
        noticias = [
            crear_noticia(1, imagen=IMAGEN),
            crear_noticia(2, imagen="https://example.com/dos.jpg"),
        ]

        mensajes = formatear(noticias)

        fotos = [m for m in mensajes if m["tipo"] == "foto"]
        self.assertEqual(len(fotos), 2)
        for foto in fotos:
            self.assertTrue(foto["caption"].startswith("<b>Categoría</b>\n"))

    def test_encabezado_de_foto_se_escapa(self):
        radar = crear_radar(
            [
                crear_categoria(
                    [crear_noticia(1, imagen=IMAGEN)], titulo="IA & <datos>"
                )
            ]
        )

        mensajes = formato_telegram.formatear_radar(
            radar, 400, hace_cuanto, None
        )

        self.assertTrue(
            mensajes[0]["caption"].startswith(
                "<b>IA &amp; &lt;datos&gt;</b>\n"
            )
        )

    def test_caption_largo_lleva_encabezado_en_foto_y_texto(self):
        noticias = [
            crear_noticia(1, imagen=IMAGEN, descripcion="x " * 600)
        ]

        mensajes = formatear(noticias, max_descripcion=1500)

        self.assertEqual(mensajes[0]["tipo"], "foto")
        self.assertTrue(
            mensajes[0]["caption"].startswith("<b>Categoría</b>\n")
        )
        self.assertEqual(mensajes[1]["tipo"], "texto_individual")
        self.assertTrue(
            mensajes[1]["texto"].startswith("<b>Categoría</b>\n")
        )

    def test_enlace_invalido_no_crea_etiqueta_a(self):
        noticias = [
            crear_noticia(1, enlace="javascript:alert(1)")
        ]

        mensajes = formatear(noticias)

        self.assertNotIn("<a ", mensajes[0]["texto"])
        self.assertIn("Noticia 1", mensajes[0]["texto"])

    def test_enlace_http_se_escapa(self):
        noticias = [
            crear_noticia(
                1,
                enlace="https://example.com/?a=1&b=2",
            )
        ]

        mensajes = formatear(noticias)

        self.assertIn(
            'href="https://example.com/?a=1&amp;b=2"',
            mensajes[0]["texto"],
        )

    def test_texto_agrupado_demasiado_largo_es_error(self):
        noticias = [
            crear_noticia(1, descripcion="x " * 3000)
        ]

        with self.assertRaises(ValueError):
            formatear(noticias, max_descripcion=6000)

    def test_resumen_es_independiente(self):
        mensajes = formatear([crear_noticia(1)])

        resumen = mensajes[-1]
        self.assertEqual(resumen["tipo"], "resumen")
        self.assertIsNone(resumen["categoria"])
        self.assertEqual(resumen["noticias"], [])
        self.assertFalse(resumen["obligatoria"])


if __name__ == "__main__":
    unittest.main()
