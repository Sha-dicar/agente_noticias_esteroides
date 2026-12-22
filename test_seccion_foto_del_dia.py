"""Tests de la sección foto_del_dia (sin red: la descarga es falsa)."""

import unittest
from datetime import date, datetime

import telegram_texto
from secciones import comun, foto_del_dia


# Recorte de una respuesta real del feed featured (20-12-2026).
IMAGEN = {
    "title": "File:Fanal (Madeira, Portugal), Lorbeerwald -- 2025 -- 1532.jpg",
    "thumbnail": {
        "source": "https://thumb.wikimedia.org/wikipedia/commons/thumb/6/65/Fanal_%28Madeira%2C_Portugal%29%2C_Lorbeerwald_--_2025_--_1532.jpg/960px-Fanal_%28Madeira%2C_Portugal%29%2C_Lorbeerwald_--_2025_--_1532.jpg?utm_source=commons.wikimedia.org&utm_campaign=imageinfo&utm_content=thumbnail",
        "width": 640, "height": 427,
    },
    "image": {
        "source": "https://upload.wikimedia.org/wikipedia/commons/6/65/Fanal_%28Madeira%2C_Portugal%29%2C_Lorbeerwald_--_2025_--_1532.jpg?utm_source=commons.wikimedia.org",
        "width": 6610, "height": 4407,
    },
    "file_page": "https://commons.wikimedia.org/wiki/File:Fanal_(Madeira,_Portugal),_Lorbeerwald_--_2025_--_1532.jpg",
    "artist": {"html": "<bdi><a href=\"x\">Dietmar Rabich</a></bdi>", "text": "Dietmar Rabich"},
    "license": {"type": "CC BY-SA 4.0", "code": "cc-by-sa-4.0"},
    "description": {
        "html": "Ejemplares de <a href=\"x\"><i>Ocotea foetens</i></a> entre la niebla",
        "text": "Ejemplares de Ocotea foetens entre la niebla en Fanal, en la isla de Madeira, Portugal.",
        "lang": "es",
    },
}

HOY = date(2026, 12, 20)


def contexto(datos=None, fallo=None):
    urls = []

    def descargar_json(url):
        urls.append(url)
        return (None, fallo) if fallo else (datos, None)

    ctx = {"hoy": HOY, "ahora": datetime(2026, 12, 20, 7, 17), "momento": "manana",
           "opciones": {}, "descargar_json": descargar_json}
    return ctx, urls


class TestFotoDelDia(unittest.TestCase):
    def test_caso_normal(self):
        ctx, urls = contexto({"image": IMAGEN, "mostread": {}})
        resultado = foto_del_dia.generar(ctx)
        self.assertEqual(urls, ["https://es.wikipedia.org/api/rest_v1/feed/featured/2026/12/20"])
        self.assertEqual(resultado["avisos"], [])
        imagen = resultado["imagen"]
        self.assertTrue(imagen.startswith("https://thumb.wikimedia.org/"))
        self.assertIn("/1280px-Fanal", imagen)
        self.assertNotIn("utm_source", imagen)
        self.assertEqual(comun.url_segura(imagen), imagen)
        texto = resultado["texto"]
        self.assertIn("Ocotea foetens entre la niebla", texto)
        self.assertIn("Dietmar Rabich · CC BY-SA 4.0", texto)
        self.assertIn('<a href="https://commons.wikimedia.org/wiki/File:Fanal', texto)
        # Debe caber como pie de foto con el título.
        self.assertLess(len(texto) + len(foto_del_dia.TITULO), 1024)

    def test_original_pequeno_se_usa_tal_cual(self):
        pequena = dict(IMAGEN, image={"source": "https://upload.wikimedia.org/a/b/Foto.jpg",
                                      "width": 800})
        self.assertEqual(foto_del_dia.url_imagen(pequena), "https://upload.wikimedia.org/a/b/Foto.jpg")

    def test_red_caida(self):
        ctx, _ = contexto(fallo="HTTP 500")
        resultado = foto_del_dia.generar(ctx)
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["Wikipedia: HTTP 500"])

    def test_datos_vacios_o_mal_formados(self):
        for datos in ({}, {"image": None}, ["lista"], {"image": "texto"}):
            ctx, _ = contexto(datos)
            resultado = foto_del_dia.generar(ctx)
            self.assertIsNone(resultado["texto"])
            self.assertTrue(resultado["avisos"])
        # Imagen sin URLs válidas.
        ctx, _ = contexto({"image": {"thumbnail": {"source": "javascript:alert(1)"}}})
        resultado = foto_del_dia.generar(ctx)
        self.assertIsNone(resultado["texto"])
        self.assertIn("URL válida", resultado["avisos"][0])

    def test_escapa_html(self):
        rara = dict(IMAGEN,
                    description={"text": "Gatos <b>&</b> perros"},
                    artist={"text": "Ana & Luis <script>"},
                    file_page='https://x.org/"><script>')
        ctx, _ = contexto({"image": rara})
        texto = foto_del_dia.generar(ctx)["texto"]
        self.assertIn("Gatos &amp; perros", texto)       # las etiquetas se quitan
        self.assertIn("Ana &amp; Luis", texto)
        self.assertNotIn("<script>", texto)
        self.assertNotIn('href="https://x.org', texto)   # enlace inseguro descartado

    def test_descripcion_larga_se_recorta(self):
        larga = dict(IMAGEN, description={"text": "palabra " * 200})
        ctx, _ = contexto({"image": larga})
        texto = foto_del_dia.generar(ctx)["texto"]
        self.assertIn("…", texto)
        self.assertLess(len(texto), 1024)


class TestRobustez(unittest.TestCase):
    """La sección nunca debe lanzar excepciones, venga lo que venga."""

    RAROS = [None, [], {}, "", "x", 5, 3.5, True, float("nan"), float("inf"), ["a"], {"a": 1}]

    def test_campos_de_tipos_inesperados(self):
        for raro in self.RAROS:
            with self.subTest(raro=raro):
                campos = {"thumbnail": raro, "image": raro, "description": raro,
                          "artist": raro, "license": raro, "structured": raro,
                          "file_page": raro, "title": raro}
                resultado = foto_del_dia.generar(contexto({"image": campos})[0])
                self.assertIsInstance(resultado, dict)
                campos["thumbnail"] = IMAGEN["thumbnail"]
                resultado = foto_del_dia.generar(contexto({"image": campos})[0])
                self.assertTrue(resultado["imagen"].startswith("https://"))
                self.assertNotIn("{", resultado["texto"])

    def test_url_peligrosa_nunca_llega_a_imagen(self):
        imagen = dict(IMAGEN, thumbnail={"source": "javascript:alert(1)//960px-a.jpg"},
                      image={"source": 'https://upload.wikimedia.org/a.jpg"><b>', "width": 100})
        resultado = foto_del_dia.generar(contexto({"image": imagen})[0])
        self.assertNotIn("imagen", resultado)
        self.assertTrue(resultado["avisos"])

    def test_si_la_preferida_no_vale_usa_la_miniatura(self):
        # El original pequeño tiene una URL rara: se usa la miniatura segura.
        imagen = dict(IMAGEN, image={"source": "javascript:x.jpg", "width": 800})
        resultado = foto_del_dia.generar(contexto({"image": imagen})[0])
        self.assertEqual(resultado["imagen"], IMAGEN["thumbnail"]["source"].split("?")[0])

    def test_credito_siempre_presente(self):
        imagen = dict(IMAGEN)
        for clave in ("artist", "license", "file_page"):
            imagen.pop(clave)
        texto = foto_del_dia.generar(contexto({"image": imagen})[0])["texto"]
        self.assertIn("autor no indicado", texto)
        self.assertIn("licencia en Commons", texto)
        # Sin "file_page", el enlace se construye con el título del archivo.
        self.assertIn('<a href="https://commons.wikimedia.org/wiki/File:Fanal_%28Madeira', texto)

    def test_caption_cabe_aunque_todo_sea_largo_y_con_emojis(self):
        imagen = dict(IMAGEN, description={"text": "🌋 lava & <roca> " * 200},
                      artist={"text": "🧑‍🎨 autor " * 100}, license={"type": "Licencia 🎉 " * 50})
        resultado = foto_del_dia.generar(contexto({"image": imagen})[0])
        bloque = f"<b>{foto_del_dia.TITULO}</b>\n" + resultado["texto"]
        self.assertLessEqual(telegram_texto.longitud_visible_html(bloque), 1024)


if __name__ == "__main__":
    unittest.main()
