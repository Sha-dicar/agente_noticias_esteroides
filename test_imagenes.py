"""Pruebas de extracción de imágenes desde entradas de feeds."""

import unittest

import fuentes


URL1 = "https://example.com/uno.jpg"
URL2 = "https://example.com/dos.jpg"
URL3 = "https://example.com/tres.jpg"
URL4 = "https://example.com/cuatro.jpg"


def extraer(entrada):
    """Atajo para probar la extracción sin normalizar toda la noticia."""
    return fuentes.extraer_imagenes(entrada)


class TestValidacionUrls(unittest.TestCase):
    def test_acepta_dominios_normales_y_subdominios(self):
        urls = [
            URL1,
            "https://sub.example.com/foto.jpg",
            "https://example.co.uk/foto.jpg",
            "https://example.com:8443/foto.jpg",
            "https://example.com/foto.jpg?w=1200#top",
            "HTTPS://Example.COM/foto.jpg",
        ]

        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(
                    extraer({"media_thumbnail": [{"url": url}]}),
                    [url],
                )

    def test_recorta_espacios_exteriores(self):
        self.assertEqual(
            extraer({"media_thumbnail": [{"url": "  " + URL1 + "  "}]}),
            [URL1],
        )

    def test_rechaza_http_relativas_y_protocolo_relativo(self):
        urls = [
            "http://example.com/foto.jpg",
            "//example.com/foto.jpg",
            "/foto.jpg",
            "foto.jpg",
            "ftp://example.com/foto.jpg",
            "data:image/png;base64,abc",
        ]

        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(extraer({"media_thumbnail": [{"url": url}]}), [])

    def test_rechaza_localhost_e_ip_literales(self):
        urls = [
            "https://localhost/foto.jpg",
            "https://app.localhost/foto.jpg",
            "https://127.0.0.1/foto.jpg",
            "https://[::1]/foto.jpg",
        ]

        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(extraer({"media_thumbnail": [{"url": url}]}), [])

    def test_rechaza_urls_mal_formadas(self):
        urls = [
            "",
            "https://",
            "https:///foto.jpg",
            "https://example/foto.jpg",
            "https://example.com:bad/foto.jpg",
            "https://example.com:99999/foto.jpg",
            "https://example.com/foo bar.jpg",
            "https://example.com\\foto.jpg",
            "https://[::1/foto.jpg",
        ]

        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(extraer({"media_thumbnail": [{"url": url}]}), [])


class TestCamposMultimedia(unittest.TestCase):
    def test_media_thumbnail_usa_url_o_href(self):
        entrada = {
            "media_thumbnail": [
                {"url": URL1},
                {"href": URL2},
            ]
        }

        self.assertEqual(extraer(entrada), [URL1, URL2])

    def test_media_content_imagen_aceptada(self):
        entrada = {
            "media_content": [
                {"type": "image/jpeg", "url": URL1},
                {"type": "IMAGE/PNG", "href": URL2},
            ]
        }

        self.assertEqual(extraer(entrada), [URL1, URL2])

    def test_media_content_sin_tipo_o_medium_no_se_acepta(self):
        entrada = {
            "media_content": [
                {"medium": "image", "url": URL1},
                {"url": URL2},
                {"type": "", "url": URL3},
                {"type": "video/mp4", "url": URL4},
            ]
        }

        self.assertEqual(extraer(entrada), [])

    def test_enclosures_imagen_aceptada(self):
        entrada = {
            "enclosures": [
                {"type": "image/jpeg", "href": URL1},
                {"type": "image/png", "url": URL2},
            ]
        }

        self.assertEqual(extraer(entrada), [URL1, URL2])

    def test_enclosures_sin_tipo_o_no_imagen_no_se_acepta(self):
        entrada = {
            "enclosures": [
                {"href": URL1},
                {"type": "video/mp4", "href": URL2},
                {"type": "audio/mpeg", "href": URL3},
            ]
        }

        self.assertEqual(extraer(entrada), [])

    def test_prioridad_multimedia_frente_a_html(self):
        entrada = {
            "media_thumbnail": [{"url": URL1}],
            "media_content": [{"type": "image/jpeg", "url": URL2}],
            "enclosures": [{"type": "image/png", "href": URL3}],
            "summary": f'<img src="{URL4}">',
        }

        self.assertEqual(extraer(entrada), [URL1, URL2, URL3, URL4])

    def test_deduplica_entre_multimedia_y_html(self):
        entrada = {
            "media_thumbnail": [{"url": URL1}],
            "media_content": [{"type": "image/jpeg", "url": URL1}],
            "summary": f'<img src="{URL1}">',
        }

        self.assertEqual(extraer(entrada), [URL1])


class TestImagenesHTML(unittest.TestCase):
    def test_acepta_img_src(self):
        entrada = {"summary": f'<p>Texto <img src="{URL1}"></p>'}

        self.assertEqual(extraer(entrada), [URL1])

    def test_srcset_o_data_src_solos_no_se_aceptan(self):
        entrada = {
            "summary": (
                f'<img srcset="{URL1} 1x">'
                f'<img data-src="{URL2}">'
            )
        }

        self.assertEqual(extraer(entrada), [])

    def test_src_tiene_prioridad_sobre_srcset(self):
        entrada = {
            "summary": f'<img src="{URL1}" srcset="{URL2} 2x">'
        }

        self.assertEqual(extraer(entrada), [URL1])

    def test_descarta_imagenes_pequenas(self):
        bloques = [
            f'<img src="{URL1}" width="1" height="1">',
            f'<img src="{URL2}" width="2">',
            f'<img src="{URL3}" height="0">',
        ]

        for bloque in bloques:
            with self.subTest(bloque=bloque):
                self.assertEqual(extraer({"summary": bloque}), [])

    def test_acepta_imagenes_sin_dimensiones_o_mayores(self):
        entrada = {
            "summary": (
                f'<img src="{URL1}">'
                f'<img src="{URL2}" width="3">'
                f'<img src="{URL3}" width="auto" height="100%">'
            )
        }

        self.assertEqual(extraer(entrada), [URL1, URL2, URL3])

    def test_no_lanza_error_con_html_mal_formado(self):
        entrada = {"summary": f'<img src="{URL1}"><div><span>'}

        self.assertEqual(extraer(entrada), [URL1])

    def test_deduplica_y_conserva_orden_dentro_de_html(self):
        entrada = {
            "summary": (
                f'<img src="{URL1}">'
                f'<img src="{URL1}">'
                f'<img src="{URL2}">'
            )
        }

        self.assertEqual(extraer(entrada), [URL1, URL2])

    def test_revisa_description_summary_y_todos_los_content(self):
        entrada = {
            "description": f'<img src="{URL1}">',
            "summary": f'<img src="{URL2}">',
            "content": [
                {"value": f'<img src="{URL3}">'},
                {"value": f'<img src="{URL4}">'},
            ],
        }

        self.assertEqual(extraer(entrada), [URL1, URL2, URL3, URL4])

    def test_content_puede_ser_un_solo_diccionario(self):
        entrada = {"content": {"value": f'<img src="{URL1}">'}}

        self.assertEqual(extraer(entrada), [URL1])

    def test_rechaza_imagenes_html_http_o_relativas(self):
        entrada = {
            "summary": (
                '<img src="http://example.com/foto.jpg">'
                '<img src="/foto.jpg">'
            )
        }

        self.assertEqual(extraer(entrada), [])


class TestCasosAusentesOInesperados(unittest.TestCase):
    def test_entrada_vacia(self):
        self.assertEqual(extraer({}), [])

    def test_entrada_no_es_diccionario(self):
        self.assertEqual(extraer(None), [])

    def test_campos_ausentes_o_con_tipos_inesperados(self):
        entrada = {
            "media_thumbnail": None,
            "media_content": "no es una lista",
            "enclosures": 3,
            "description": 42,
            "summary": None,
            "content": "texto",
        }

        self.assertEqual(extraer(entrada), [])

    def test_elementos_sin_url(self):
        entrada = {
            "media_thumbnail": [{"url": None}],
            "media_content": [{"type": "image/jpeg"}],
            "enclosures": [{"type": "image/png"}],
        }

        self.assertEqual(extraer(entrada), [])


class TestNormalizacion(unittest.TestCase):
    def test_anade_la_imagen_prioritaria(self):
        entrada = {
            "title": "Titulo de prueba",
            "link": "https://example.com/noticia",
            "summary": f'<p>Descripcion <img src="{URL2}"></p>',
            "media_thumbnail": [{"url": URL1}],
        }

        noticia = fuentes.normalizar_entrada(
            entrada,
            "Fuente",
            "categoria",
            "tipo",
            "es",
            fuentes.limpiar_texto,
        )

        self.assertEqual(noticia["imagen"], URL1)
        self.assertEqual(noticia["titulo"], "Titulo de prueba")
        self.assertEqual(noticia["enlace"], "https://example.com/noticia")
        self.assertEqual(noticia["descripcion"], "Descripcion")

    def test_sin_imagen_el_campo_es_none(self):
        entrada = {
            "title": "Titulo sin imagen",
            "link": "https://example.com/noticia",
            "summary": "Solo texto",
        }

        noticia = fuentes.normalizar_entrada(
            entrada,
            "Fuente",
            "categoria",
            "tipo",
            "es",
            fuentes.limpiar_texto,
        )

        self.assertIsNone(noticia["imagen"])
        self.assertEqual(noticia["titulo"], "Titulo sin imagen")
        self.assertEqual(noticia["descripcion"], "Solo texto")


if __name__ == "__main__":
    unittest.main()
