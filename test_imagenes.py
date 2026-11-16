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


BBC_240 = "https://ichef.bbci.co.uk/ace/standard/240/cpsprodpb/a1/foto.jpg"
BBC_WS_240 = "https://ichef.bbci.co.uk/ace/ws/240/cpsprodpb/a1/foto.jpg"
BBC_976 = "https://ichef.bbci.co.uk/ace/standard/976/cpsprodpb/a1/foto.jpg"
MARCA_150 = "https://e00-marca.uecdn.es/assets/multimedia/imagenes/foto_150x0.jpg"
MARCA_800 = "https://e00-marca.uecdn.es/assets/multimedia/imagenes/foto_800x0.jpg"
NBA_300 = "https://www.nbamaniacs.com/wp-content/uploads/2026/11/foto-300x169.jpg"
NBA_1024 = "https://www.nbamaniacs.com/wp-content/uploads/2026/11/foto-1024x576.jpg"


class TestMiniaturasPorUrl(unittest.TestCase):
    def test_rechaza_las_miniaturas_de_los_casos_reales(self):
        for url in (BBC_240, BBC_WS_240, MARCA_150, NBA_300):
            with self.subTest(url=url):
                self.assertEqual(extraer({"media_thumbnail": [{"url": url}]}), [])
                self.assertEqual(
                    extraer({"summary": f'<img src="{url}">'}), []
                )
                self.assertEqual(
                    extraer(
                        {
                            "media_content": [
                                {"url": url, "type": "image/jpeg"}
                            ]
                        }
                    ),
                    [],
                )

    def test_acepta_las_versiones_grandes(self):
        for url in (BBC_976, MARCA_800, NBA_1024):
            with self.subTest(url=url):
                self.assertEqual(
                    extraer({"media_thumbnail": [{"url": url}]}), [url]
                )

    def test_urls_sin_dimensiones_se_aceptan(self):
        self.assertEqual(extraer({"media_thumbnail": [{"url": URL1}]}), [URL1])

    def test_limite_399_se_rechaza_y_400_se_acepta(self):
        pequena = "https://example.com/foto-399x200.jpg"
        justa = "https://example.com/foto-400x200.jpg"

        self.assertEqual(extraer({"media_thumbnail": [{"url": pequena}]}), [])
        self.assertEqual(extraer({"media_thumbnail": [{"url": justa}]}), [justa])

    def test_extensiones_y_mayusculas(self):
        for extension in ("jpg", "jpeg", "png", "webp", "gif", "JPG"):
            with self.subTest(extension=extension):
                url = f"https://example.com/foto_200x0.{extension}"
                self.assertEqual(
                    extraer({"media_thumbnail": [{"url": url}]}), []
                )

    def test_numeros_parecidos_que_no_son_dimensiones_no_se_rechazan(self):
        for url in (
            "https://example.com/foto-2024x.jpg",
            "https://example.com/200x100/foto.jpg",
            "https://example.com/foto.jpg?size=200x100",
            "https://example.com/standard/foto.jpg",
        ):
            with self.subTest(url=url):
                self.assertEqual(
                    extraer({"media_thumbnail": [{"url": url}]}), [url]
                )

    def test_si_la_miniatura_va_primero_se_usa_la_grande(self):
        entrada = {
            "media_thumbnail": [{"url": MARCA_150}],
            "summary": f'<img src="{MARCA_800}">',
        }

        self.assertEqual(extraer(entrada), [MARCA_800])

    def test_solo_miniatura_deja_imagen_en_none(self):
        entrada = {
            "title": "Titulo",
            "link": "https://example.com/noticia",
            "media_thumbnail": [{"url": BBC_240}],
        }

        noticia = fuentes.normalizar_entrada(
            entrada, "Fuente", "categoria", "tipo", "es", fuentes.limpiar_texto
        )

        self.assertIsNone(noticia["imagen"])

    def test_noticia_con_miniatura_se_envia_como_texto(self):
        import formato_telegram

        entrada = {
            "title": "Titulo",
            "link": "https://example.com/noticia",
            "published_parsed": None,
            "media_thumbnail": [{"url": NBA_300}],
        }
        noticia = fuentes.normalizar_entrada(
            entrada, "Fuente", "cat", "tipo", "es", fuentes.limpiar_texto
        )
        radar = {
            "categorias": [
                {
                    "id": "cat",
                    "titulo": "Categoría",
                    "noticias": [noticia],
                    "omitidas": {
                        "sin_fecha": 0,
                        "excluidas": 0,
                        "duplicadas": 0,
                        "ya_vistas": 0,
                    },
                }
            ],
            "resumen": {"fuentes_consultadas": 1, "con_error": 0},
            "avisos": [],
        }

        mensajes = formato_telegram.formatear_radar(
            radar, 400, lambda fecha: "hace 1 h", None
        )

        tipos = [mensaje["tipo"] for mensaje in mensajes]
        self.assertNotIn("foto", tipos)
        self.assertIn("texto", tipos)


class TestAnalisisDeImagenes(unittest.TestCase):
    def test_html_cuenta_cada_motivo_de_descarte(self):
        html = (
            '<img src="https://example.com/ok.jpg">'
            '<img src="https://example.com/pequena.jpg" width="1">'
            '<img src="http://example.com/http.jpg">'
            "<img>"
            f'<img src="{BBC_240}">'
        )

        resultado = fuentes.analizar_imagenes_html(html)

        self.assertEqual(
            resultado,
            {
                "aceptadas": ["https://example.com/ok.jpg"],
                "descartadas_tamano": 1,
                "descartadas_url": 2,
                "descartadas_miniatura": 1,
            },
        )

    def test_html_vacio_o_no_texto(self):
        for valor in ("", "   ", None, 5):
            with self.subTest(valor=valor):
                resultado = fuentes.analizar_imagenes_html(valor)

                self.assertEqual(resultado["aceptadas"], [])
                self.assertEqual(resultado["descartadas_miniatura"], 0)

    def test_campos_separan_por_origen_y_cuentan_descartes(self):
        entrada = {
            "media_thumbnail": [{"url": BBC_240}, {"url": URL1}],
            "media_content": [
                {"url": URL2, "type": "image/jpeg"},
                {"url": "http://example.com/x.jpg", "type": "image/jpeg"},
            ],
            "enclosures": [{"href": MARCA_150, "type": "image/jpeg"}],
        }

        resultado = fuentes.analizar_imagenes_campos(entrada)

        self.assertEqual(resultado["media_thumbnail"], [URL1])
        self.assertEqual(resultado["media_content"], [URL2])
        self.assertEqual(resultado["enclosures"], [])
        self.assertEqual(resultado["urls_invalidas"], 1)
        self.assertEqual(resultado["miniaturas"], 2)

    def test_bloques_suman_los_contadores_de_todos_los_bloques(self):
        entrada = {
            "description": f'<img src="{BBC_240}">',
            "summary": f'<img src="{URL1}"><img src="{MARCA_150}">',
            "content": [{"value": f'<img src="{URL2}">'}],
        }

        resultado = fuentes.analizar_imagenes_bloques(entrada)

        self.assertEqual(resultado["aceptadas"], [URL1, URL2])
        self.assertEqual(resultado["descartadas_miniatura"], 2)

    def test_valores_contenido_y_bloques_html(self):
        entrada = {
            "description": "d",
            "summary": "s",
            "content": [{"value": "c1"}, {"value": ""}, "x", {"value": "c2"}],
        }

        self.assertEqual(fuentes.valores_contenido(entrada), ["c1", "c2"])
        self.assertEqual(
            fuentes.bloques_html(entrada), ["d", "s", "c1", "c2"]
        )

    def test_extraer_conserva_prioridad_y_quita_repetidas(self):
        entrada = {
            "media_thumbnail": [{"url": URL1}],
            "media_content": [{"url": URL1, "type": "image/jpeg"}],
            "summary": f'<img src="{URL2}"><img src="{URL1}">',
        }

        self.assertEqual(fuentes.extraer_imagenes(entrada), [URL1, URL2])


class TestImagenSeguraDeTelegram(unittest.TestCase):
    def test_coincide_con_la_validacion_del_radar(self):
        import formato_telegram

        casos = (
            URL1,
            f"  {URL1}  ",
            "http://example.com/a.jpg",
            "https://localhost/a.jpg",
            "https://127.0.0.1/a.jpg",
            "https://example.com/a b.jpg",
            "https://example.com/a\\b.jpg",
            "",
            None,
            5,
        )
        for url in casos:
            with self.subTest(url=url):
                esperado = url.strip() if fuentes.url_imagen_valida(url) else None
                self.assertEqual(formato_telegram._imagen_segura(url), esperado)


if __name__ == "__main__":
    unittest.main()
