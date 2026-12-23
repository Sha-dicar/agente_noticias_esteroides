"""Tests de web_extras.py: estadísticas, boletín con quiz, EPUB y PWA.

Sin red: historiales y secciones sintéticos.
"""

import json
import os
import re
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

import web
import web_extras
from test_web import AHORA, ARCHIVOS, PAGINAS, radar_de_prueba, validar_html


SVG = "{http://www.w3.org/2000/svg}"
OPF = "{http://www.idpf.org/2007/opf}"
XHTML = "{http://www.w3.org/1999/xhtml}"
CONTENEDOR = "{urn:oasis:names:tc:opendocument:xmlns:container}"
# Texto peligroso tal y como queda tras limpiar el feed: las etiquetas reales
# se quitan, pero las que venían como entidades se convierten en "<" y ">"
# de texto. Es el caso que de verdad hay que escapar al pintarlo.
MALICIOSO = "Ataque </script><script>alert(1)</script> & <img src=x onerror=alert(2)>"
MALICIOSO_ENTIDADES = ("Ataque &lt;/script&gt;&lt;script&gt;alert(1)&lt;/script&gt; "
                       "&amp; &lt;img src=x onerror=alert(2)&gt;")
# Intenta cerrar un atributo, un <title>/<text> del SVG y meter etiquetas.
ROMPE_ATRIBUTO = '" onmouseover="alert(1)" x="</title></text></svg><img src=x onerror=alert(2)>'
ROMPE_ATRIBUTO_ENTIDADES = (ROMPE_ATRIBUTO.replace("&", "&amp;")
                            .replace("<", "&lt;").replace(">", "&gt;"))


class BuscaPeligros(HTMLParser):
    """Anota etiquetas <img>/<script> y atributos on* o javascript: reales."""

    def __init__(self):
        super().__init__()
        self.peligros = []

    def handle_starttag(self, etiqueta, atributos):
        if etiqueta in ("iframe", "object", "embed"):
            self.peligros.append(etiqueta)
        for nombre, valor in atributos:
            # El favicon propio (<link rel="icon">) sí es un data: fijo.
            peligrosa = etiqueta != "link" and (valor or "").strip().lower().startswith(
                ("javascript:", "data:", "vbscript:"))
            if nombre.startswith("on") or peligrosa:
                self.peligros.append(f"{etiqueta} {nombre}={valor}")
        if etiqueta == "img" and dict(atributos).get("src") == "x":
            self.peligros.append("img src=x")


def peligros_html(texto):
    """Lista de etiquetas o atributos peligrosos que el navegador sí vería."""
    buscador = BuscaPeligros()
    buscador.feed(texto)
    buscador.close()
    return buscador.peligros


def entrada(titulo, visto, fuente="Diario A", categoria="tec",
            enlace="https://a.example/n"):
    """Entrada con la forma de historial.py."""
    return {"clave_enlace": enlace, "clave_titulo": str(titulo).lower(),
            "titulo": titulo, "fuente": fuente, "categoria": categoria,
            "visto": visto.isoformat() if isinstance(visto, datetime) else visto}


def historial_sintetico(numero=400, dias=60):
    """~400 entradas repartidas en los últimos 60 días respecto a AHORA."""
    fuentes = [f"Medio {i}" for i in range(14)]
    categorias = ["tec", "deportes", "ciencia", "economia"]
    noticias = []
    for i in range(numero):
        visto = AHORA - timedelta(days=i % dias, hours=(i * 7) % 24, minutes=i % 60)
        noticias.append(entrada(f"Titular número {i} sobre satélites y eclipse",
                                visto, fuentes[i % len(fuentes)],
                                categorias[i % len(categorias)],
                                f"https://n.example/{i}"))
    return {"version": 1, "noticias": noticias}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.carpeta = os.path.join(self.tmp.name, "publico")

    def generar(self, radar=None, secciones=None, registro=None, ahora=AHORA):
        return web.generar_sitio(self.carpeta, radar, secciones, registro, ahora)

    def leer(self, nombre):
        with open(os.path.join(self.carpeta, nombre), encoding="utf-8") as f:
            return f.read()

    def epub(self):
        return zipfile.ZipFile(os.path.join(self.carpeta, "semana.epub"))


class TestEstadisticas(Base):
    def test_svg_bien_formados_con_titulo_y_tabla(self):
        self.generar(radar_de_prueba(), registro=historial_sintetico())
        pagina = self.leer("estadisticas.html")
        self.assertEqual(validar_html(pagina), [])
        svgs = re.findall(r"<svg\b.*?</svg>", pagina, re.S)
        self.assertEqual(len(svgs), 4)  # días, categorías, fuentes, mapa de calor
        for codigo in svgs:
            raiz = ET.fromstring(codigo)  # lanza si el SVG no es XML válido
            self.assertEqual(raiz.tag, SVG + "svg")
            self.assertEqual(raiz.get("role"), "img")
            self.assertTrue(raiz.find(SVG + "title").text)
            self.assertIsNotNone(raiz.find(SVG + "desc"))
        # Una tabla alternativa por gráfica.
        self.assertEqual(pagina.count("<table"), 4)
        self.assertIn("Palabras del mes", pagina)
        self.assertIn('class="nube"', pagina)
        self.assertIn("eclipse", pagina)  # palabra repetida en todos los titulares

    def test_cifras_del_resumen_y_top_fuentes(self):
        self.generar(None, registro=historial_sintetico())
        pagina = self.leer("estadisticas.html")
        # Los datos empiezan hace 60 días (61 con hoy): no se presume de 90.
        self.assertIn("<b>400</b><span>noticias en 61 días</span>", pagina)
        self.assertIn("<b>14</b><span>fuentes distintas</span>", pagina)
        self.assertIn("Las 10 fuentes con más noticias", pagina)
        fuentes = re.search(r'id="svg-fuentes".*?</svg>', pagina, re.S).group(0)
        self.assertEqual(fuentes.count('class="barra"'), 10)

    def test_mapa_de_calor_usa_la_hora_local(self):
        # Lunes, antes de AHORA (las noticias posteriores a la edición no cuentan).
        lunes = datetime(2026, 12, 21, 7, 15, tzinfo=timezone.utc)
        registro = {"noticias": [entrada(f"Uno {i}", lunes) for i in range(3)]}
        madrid = timezone(timedelta(hours=1))
        self.generar(None, registro=registro, ahora=AHORA.astimezone(madrid))
        pagina = self.leer("estadisticas.html")
        # 7:15 UTC son las 8:15 con la zona de la edición (+01:00).
        self.assertIn("Momento con más noticias: lunes de 8:00 a 8:59 (3).", pagina)

    def test_historial_vacio_o_none(self):
        for registro in (None, {}, {"noticias": []}, {"noticias": None}, []):
            rutas = self.generar(None, registro=registro)
            self.assertEqual(len(rutas), len(ARCHIVOS))
            pagina = self.leer("estadisticas.html")
            self.assertIn("historial está vacío", pagina)
            self.assertNotIn("<svg", pagina)

    def test_escapa_titulares_y_fuentes_maliciosas(self):
        registro = {"noticias": [
            entrada(MALICIOSO_ENTIDADES + " satélites", AHORA - timedelta(hours=2),
                    fuente='Fuente "<b>mala</b>" </title><script>x()</script>',
                    categoria="<i>cat</i>")]}
        self.generar(None, registro=registro)
        pagina = self.leer("estadisticas.html")
        self.assertNotIn("<script>x()", pagina)
        self.assertNotIn("</title><script>", pagina)
        for codigo in re.findall(r"<svg\b.*?</svg>", pagina, re.S):
            ET.fromstring(codigo)

    def test_svg_no_deja_romper_atributos_ni_title(self):
        """Fuente y categoría que intentan salir del <title>/<text> del SVG."""
        registro = {"noticias": [
            entrada(f"Titular {i} con satélites", AHORA - timedelta(hours=i),
                    fuente=ROMPE_ATRIBUTO_ENTIDADES, categoria=ROMPE_ATRIBUTO_ENTIDADES)
            for i in range(3)]}
        self.generar(None, registro=registro)
        pagina = self.leer("estadisticas.html")
        self.assertEqual(validar_html(pagina), [])
        self.assertEqual(peligros_html(pagina), [])
        textos = []
        for codigo in re.findall(r"<svg\b.*?</svg>", pagina, re.S):
            raiz = ET.fromstring(codigo)
            # Ningún elemento del SVG gana atributos on* ni etiquetas <img>.
            for nodo in raiz.iter():
                self.assertNotEqual(nodo.tag, SVG + "img")
                self.assertFalse([a for a in nodo.attrib if a.startswith("on")])
                textos.append("".join(nodo.itertext()))
        # El texto llega entero (como texto) al <title> de la barra.
        self.assertTrue(any(ROMPE_ATRIBUTO in texto for texto in textos))

    def test_nombres_larguisimos_se_recortan_en_el_svg(self):
        largo = "Fuente " + "W" * 300
        registro = {"noticias": [entrada("Algo", AHORA - timedelta(hours=1), fuente=largo,
                                         categoria="c" * 300)]}
        self.generar(None, registro=registro)
        pagina = self.leer("estadisticas.html")
        for id_svg in ("svg-cat", "svg-fuentes"):
            raiz = ET.fromstring(re.search(rf'<svg[^>]*id="{id_svg}".*?</svg>',
                                           pagina, re.S).group(0))
            for texto in raiz.iter(SVG + "text"):
                self.assertLessEqual(len(texto.text), 48)
            # Las barras y los números no pasan del ancho del viewBox.
            ancho = float(raiz.get("viewBox").split()[2])
            for nodo in raiz.iter():
                if nodo.get("x") is not None:
                    fin = float(nodo.get("x")) + float(nodo.get("width") or 0)
                    self.assertLessEqual(fin, ancho)
        # El nombre entero sigue en la tabla de datos.
        self.assertIn(largo, pagina)
        # Las palabras larguísimas de la nube pueden partirse (CSS).
        self.assertRegex(web.CSS, r"\.nube li\{[^}]*overflow-wrap:anywhere")

    def test_etiqueta_hoy_alineada_dentro_del_svg(self):
        self.generar(None, registro=historial_sintetico(20, 5))
        pagina = self.leer("estadisticas.html")
        dias = re.search(r'<svg[^>]*id="svg-dias".*?</svg>', pagina, re.S).group(0)
        self.assertIn('<text x="890" y="230" text-anchor="end">hoy</text>', dias)

    def test_noticias_del_futuro_no_cuentan(self):
        """entradas_historial tolera +1 día; las extras no deben usarlo."""
        registro = {"noticias": [entrada("Del futuro", AHORA + timedelta(hours=20)),
                                 entrada("De hace una hora", AHORA - timedelta(hours=1))]}
        self.generar(None, registro=registro)
        pagina = self.leer("estadisticas.html")
        self.assertIn("<b>1</b><span>noticias en 7 días</span>", pagina)
        self.assertIn("el 21/12, el día con más", pagina)
        with self.epub() as libro:
            capitulos = [n for n in libro.namelist() if "/dia-" in n]
            texto = "".join(libro.read(n).decode("utf-8") for n in capitulos)
        self.assertEqual(len(capitulos), 1)
        self.assertNotIn("Del futuro", texto)

    def test_rendimiento_con_20000_entradas(self):
        noticias = [entrada(f"Titular {i} sobre economía y satélites número {i % 977}",
                            AHORA - timedelta(minutes=6 * i), f"Medio {i % 300}",
                            f"cat{i % 25}", f"https://n.example/{i}")
                    for i in range(20000)]
        inicio = time.perf_counter()
        rutas = self.generar(radar_de_prueba(), registro={"noticias": noticias})
        segundos = time.perf_counter() - inicio
        self.assertEqual(len(rutas), len(ARCHIVOS))
        # En el equipo de desarrollo tarda menos de un segundo; el margen es
        # amplio para que no falle en una máquina lenta (GitHub Actions).
        self.assertLess(segundos, 15)
        TestEpub.comprobar_epub(self)

    def test_palabras_plan_b_sin_feedparser(self):
        self.assertEqual(web_extras._palabras_sencillas("Los Satélites del eclipse"),
                         frozenset({"satelites", "eclipse"}))


class TestBoletin(Base):
    SECCIONES = [
        {"id": "quiz", "titulo": "🧠 Quiz <b>", "imagen": None,
         "texto": "<b>Hola</b><script>alert(9)</script>",
         "encuestas": [
             {"pregunta": MALICIOSO_ENTIDADES,
              "opciones": ["<b>Uno</b>", "Dos </script>", "Tres &lt;b&gt;"],
              "correcta": 1, "explicacion": "Porque <script>sí</script>"},
             {"pregunta": "¿Sin respuesta?", "opciones": ["A", "B"], "correcta": None},
             {"pregunta": "Rota", "opciones": ["solo una"], "correcta": 0},
         ]},
        {"id": "tiempo", "titulo": "🌦️ El tiempo", "imagen": "javascript:alert(1)",
         "texto": "Sol", "encuestas": []},
    ]

    def datos_quiz(self, pagina):
        inicio = pagina.index('id="datos-quiz">') + len('id="datos-quiz">')
        bloque = pagina[inicio:pagina.index("</script>", inicio)]
        self.assertNotIn("<", bloque)
        self.assertNotIn(">", bloque)
        return json.loads(bloque)

    def test_quiz_embebido_escapa_texto_malicioso(self):
        self.generar(None, self.SECCIONES)
        pagina = self.leer("boletin.html")
        self.assertEqual(validar_html(pagina), [])
        self.assertNotIn("<script>alert", pagina)
        self.assertNotIn("<img src=x", pagina)
        self.assertNotIn("javascript:", pagina)
        datos = self.datos_quiz(pagina)
        self.assertEqual(datos["fecha"], "2026-12-21")
        preguntas = datos["preguntas"]
        # La encuesta con una sola opción no entra en el quiz.
        self.assertEqual(len(preguntas), 2)
        self.assertEqual(preguntas[0]["pregunta"], MALICIOSO)  # intacto en el JSON
        self.assertEqual(preguntas[0]["opciones"], ["Uno", "Dos", "Tres <b>"])
        # En el HTML visible, escapado.
        self.assertIn("📊 Ataque &lt;/script&gt;&lt;script&gt;alert(1)&lt;/script&gt; "
                      "&amp; &lt;img src=x onerror=alert(2)&gt;", pagina)
        self.assertIn("<li>Tres &lt;b&gt;</li>", pagina)
        self.assertEqual(preguntas[0]["correcta"], 1)
        self.assertIsNone(preguntas[1]["correcta"])
        self.assertEqual(len({p["id"] for p in preguntas}), 2)
        # Un hueco de quiz por pregunta, con su índice en el JSON.
        self.assertEqual(re.findall(r'class="quiz" data-indice="(\d+)"', pagina),
                         ["0", "1"])
        # Solo una de las dos tiene respuesta correcta: solo esa puntúa.
        self.assertIn('<b id="quiz-respondidas">0</b> de 1 ', pagina)
        self.assertIn('href="#sec-2"', pagina)

    def test_quiz_con_vectores_de_inyeccion(self):
        pregunta = "¿" + ROMPE_ATRIBUTO_ENTIDADES + "?"
        opciones = [ROMPE_ATRIBUTO_ENTIDADES, "Línea\u2028separada\u2029y más",
                    "&lt;!--&lt;script&gt;", "Larguísima" + "a" * 200]
        secciones = [{"id": "q", "titulo": ROMPE_ATRIBUTO_ENTIDADES, "imagen": "data:x",
                      "texto": '<a href="javascript:alert(1)">j</a>' + ROMPE_ATRIBUTO,
                      "encuestas": [{"pregunta": pregunta, "opciones": opciones,
                                     "correcta": 3, "explicacion": ROMPE_ATRIBUTO_ENTIDADES}]}]
        self.generar(None, secciones)
        pagina = self.leer("boletin.html")
        self.assertEqual(validar_html(pagina), [])
        self.assertEqual(peligros_html(pagina), [])
        self.assertNotIn("javascript:", pagina)
        # Los separadores U+2028/U+2029 no aparecen crudos dentro del <script>.
        inicio = pagina.index('id="datos-quiz">')
        bloque = pagina[inicio:pagina.index("</script>", inicio)]
        self.assertNotIn("\u2028", bloque)
        self.assertNotIn("\u2029", bloque)
        datos = self.datos_quiz(pagina)
        pregunta_json = datos["preguntas"][0]
        self.assertEqual(pregunta_json["pregunta"], "¿" + ROMPE_ATRIBUTO + "?")
        self.assertEqual(pregunta_json["opciones"][0], ROMPE_ATRIBUTO)
        self.assertEqual(pregunta_json["opciones"][2], "<!--<script>")
        self.assertEqual(pregunta_json["explicacion"], ROMPE_ATRIBUTO)
        # El enlace del índice y el <h2> llevan el título escapado.
        self.assertIn("&quot; onmouseover=&quot;alert(1)&quot;", pagina)
        # Las opciones largas pueden partirse en vez de salirse de la tarjeta.
        self.assertRegex(web.CSS, r"\.opcion\{[^}]*overflow-wrap:anywhere")
        self.assertIn("minmax(0,1fr) minmax(0,1fr)", web.CSS)

    def test_js_del_boletin_no_mete_html(self):
        # Ni innerHTML/outerHTML/insertAdjacentHTML ni document.write ni eval.
        for peligro in ("innerHTML", "outerHTML", "insertAdjacentHTML",
                        "document.write", "eval(", "Function(", "setAttribute('on"):
            self.assertNotIn(peligro, web.JS_BOLETIN)

    def test_boletin_carga_su_script_con_huella(self):
        self.generar(None, self.SECCIONES)
        pagina = self.leer("boletin.html")
        self.assertIn(f"<script>{web.JS_BOLETIN}</script>", pagina)
        self.assertIn(web.hash_csp(web.JS_BOLETIN), web.CSP)
        # El JS solo usa textContent (nunca innerHTML) para el texto del quiz.
        self.assertNotIn("innerHTML", web.JS_BOLETIN)

    def test_sin_secciones(self):
        self.generar(None, None)
        pagina = self.leer("boletin.html")
        self.assertIn("No hay secciones", pagina)
        self.assertEqual(self.datos_quiz(pagina)["preguntas"], [])


class TestEpub(Base):
    def comprobar_epub(self):
        """Comprueba la estructura EPUB 3 y devuelve {nombre: raíz XML}."""
        with self.epub() as libro:
            primero = libro.infolist()[0]
            self.assertEqual(primero.filename, "mimetype")
            self.assertEqual(primero.compress_type, zipfile.ZIP_STORED)
            self.assertEqual(primero.extra, b"")
            self.assertEqual(libro.read("mimetype"), b"application/epub+zip")
            self.assertIsNone(libro.testzip())
            nombres = set(libro.namelist())
            contenedor = ET.fromstring(libro.read("META-INF/container.xml"))
            ruta_opf = contenedor.find(f".//{CONTENEDOR}rootfile").get("full-path")
            opf = ET.fromstring(libro.read(ruta_opf))
            self.assertEqual(opf.get("version"), "3.0")
            carpeta = ruta_opf.rsplit("/", 1)[0] + "/"
            items = {i.get("id"): i for i in opf.iter(OPF + "item")}
            self.assertTrue(any(i.get("properties") == "nav" for i in items.values()))
            for item in items.values():
                self.assertIn(carpeta + item.get("href"), nombres)
            for referencia in opf.iter(OPF + "itemref"):
                self.assertIn(referencia.get("idref"), items)
            self.assertIsNotNone(opf.find(".//{http://purl.org/dc/elements/1.1/}identifier"))
            modificado = [m for m in opf.iter(OPF + "meta")
                          if m.get("property") == "dcterms:modified"][0].text
            self.assertRegex(modificado, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
            documentos = {}
            for nombre in nombres:
                if nombre.endswith(".xhtml"):
                    documentos[nombre] = ET.fromstring(libro.read(nombre))
                    self.assertEqual(documentos[nombre].tag, XHTML + "html")
            return documentos

    def test_epub_valido_con_los_ultimos_7_dias(self):
        registro = historial_sintetico()
        registro["noticias"].append(entrada(MALICIOSO_ENTIDADES, AHORA - timedelta(hours=1),
                                            enlace="javascript:alert(1)"))
        self.generar(None, registro=registro)
        documentos = self.comprobar_epub()
        capitulos = sorted(n for n in documentos if "/dia-" in n)
        self.assertEqual(len(capitulos), 7)  # un capítulo por día
        texto = "".join(ET.tostring(r, encoding="unicode") for r in documentos.values())
        self.assertNotIn("javascript:", texto)
        # El titular malicioso llega como TEXTO (no como etiquetas).
        titulares = [p.text or "".join(p.itertext())
                     for r in documentos.values()
                     for p in r.iter(XHTML + "p") if p.get("class") == "titular"]
        self.assertIn(MALICIOSO, titulares)
        scripts = [s for r in documentos.values() for s in r.iter(XHTML + "script")]
        self.assertEqual(scripts, [])
        # Una noticia de hace 20 días no entra en el libro de la semana.
        self.assertNotIn("Titular número 20 ", texto)

    def test_epub_escapa_fuente_y_categoria_y_filtra_enlaces(self):
        registro = {"noticias": [
            entrada(ROMPE_ATRIBUTO_ENTIDADES, AHORA - timedelta(hours=1),
                    fuente=ROMPE_ATRIBUTO_ENTIDADES, categoria=ROMPE_ATRIBUTO_ENTIDADES,
                    enlace="data:text/html,<script>alert(1)</script>"),
            entrada("Con vbscript", AHORA - timedelta(hours=2), enlace="vbscript:msgbox(1)"),
            entrada("Normal", AHORA - timedelta(hours=3), enlace="https://ok.example/a?b=1&c=2"),
        ]}
        self.generar(None, registro=registro)
        documentos = self.comprobar_epub()
        enlaces = [a.get("href") for r in documentos.values() for a in r.iter(XHTML + "a")]
        externos = [h for h in enlaces if not h.endswith(".xhtml")]
        self.assertEqual(externos, ["https://ok.example/a?b=1&c=2"])
        for raiz in documentos.values():
            for nodo in raiz.iter():
                self.assertNotIn(nodo.tag, (XHTML + "script", XHTML + "img"))
                self.assertFalse([a for a in nodo.attrib if a.startswith("on")])
        texto = "".join("".join(r.itertext()) for r in documentos.values())
        self.assertIn(ROMPE_ATRIBUTO, texto)

    def test_epub_metadatos_obligatorios(self):
        self.generar(None, registro=historial_sintetico(30, 3))
        with self.epub() as libro:
            opf = ET.fromstring(libro.read("EPUB/content.opf"))
            nav = ET.fromstring(libro.read("EPUB/nav.xhtml"))
        dc = "{http://purl.org/dc/elements/1.1/}"
        metadatos = opf.find(OPF + "metadata")
        identificador = metadatos.find(dc + "identifier")
        self.assertEqual(identificador.get("id"), opf.get("unique-identifier"))
        self.assertTrue(identificador.text.startswith("urn:uuid:"))
        self.assertTrue(metadatos.find(dc + "title").text)
        self.assertEqual(metadatos.find(dc + "language").text, "es")
        modificado = [m.text for m in metadatos.iter(OPF + "meta")
                      if m.get("property") == "dcterms:modified"]
        self.assertEqual(modificado, ["2026-12-21T08:30:00Z"])
        tocs = [n for n in nav.iter(XHTML + "nav")
                if n.get("{http://www.idpf.org/2007/ops}type") == "toc"]
        self.assertEqual(len(tocs), 1)
        # El índice enlaza, en el mismo orden, los documentos del spine.
        items = {i.get("id"): i.get("href") for i in opf.iter(OPF + "item")}
        spine = [items[r.get("idref")] for r in opf.iter(OPF + "itemref")]
        self.assertEqual([a.get("href") for a in tocs[0].iter(XHTML + "a")], spine)

    def test_epub_sin_historial(self):
        for registro in (None, {"noticias": []}):
            self.generar(None, registro=registro)
            documentos = self.comprobar_epub()
            self.assertEqual(sorted(os.path.basename(n) for n in documentos),
                             ["nav.xhtml", "portada.xhtml"])

    def test_epub_quita_caracteres_de_control(self):
        registro = {"noticias": [entrada("Hola\x01\x0bmundo \ud83d", AHORA - timedelta(hours=1))]}
        self.generar(None, registro=registro)
        self.comprobar_epub()


class TestPWAyNavegacion(Base):
    def test_manifest_e_icono(self):
        self.generar(None)
        manifest = json.loads(self.leer("manifest.webmanifest"))
        self.assertEqual(manifest["short_name"], web.NOMBRE_PERIODICO)
        self.assertEqual(manifest["start_url"], "index.html")
        self.assertEqual(manifest["icons"][0]["src"], "icono.svg")
        raiz = ET.fromstring(self.leer("icono.svg"))
        self.assertEqual(raiz.tag, SVG + "svg")
        self.assertIsNotNone(raiz.find(SVG + "title"))

    def test_todas_las_paginas_enlazan_manifest_y_nav(self):
        self.generar(radar_de_prueba(), registro=historial_sintetico(50, 5))
        for nombre in PAGINAS:
            pagina = self.leer(nombre)
            self.assertIn('<link rel="manifest" href="manifest.webmanifest">', pagina)
            for archivo, _ in web.PAGINAS_NAV:
                self.assertIn(f'href="{archivo}"', pagina, nombre)
            self.assertIn('href="semana.epub" download', pagina)
            self.assertIn("📚 Semana en EPUB", pagina)
            nav = re.search(r'<nav class="nav".*?</nav>', pagina, re.S).group(0)
            self.assertEqual(nav.count('aria-current="page"'), 1, nombre)

    def test_csp_sigue_estricta(self):
        directivas = dict(d.strip().split(" ", 1) for d in web.CSP.split(";"))
        self.assertNotIn("unsafe-inline", directivas["script-src"])
        self.assertNotIn("unsafe-eval", directivas["script-src"])
        self.assertEqual(directivas["default-src"], "'none'")
        self.assertEqual(directivas["manifest-src"], "'self'")
        self.assertIn("'self'", directivas["img-src"])
        self.assertNotIn("connect-src", directivas)
        self.assertNotIn("worker-src", directivas)


class TestFechasRaras(Base):
    def test_fechas_raras_no_rompen(self):
        registro = {"noticias": [
            entrada("Año 9999", "9999-12-31T23:59:59+00:00"),
            entrada("Año 1", "0001-01-01T00:00:00+05:00"),
            entrada("Vacía", ""), entrada("Nula", None), entrada("Número", 12345),
            entrada("Mes 13", "2026-13-45T00:00:00"),
            entrada("Sin zona", (AHORA - timedelta(hours=3)).replace(tzinfo=None).isoformat()),
            entrada(None, AHORA), entrada(["lista"], AHORA),
            {"visto": AHORA.isoformat()}, "texto", 7,
        ]}
        for ahora in (AHORA, AHORA.replace(tzinfo=None), None,
                      datetime(2026, 3, 29, 2, 30, tzinfo=timezone.utc)):
            rutas = web.generar_sitio(self.carpeta, None, None, registro, ahora)
            self.assertEqual(len(rutas), len(ARCHIVOS))
        self.generar(None, registro=registro)
        pagina = self.leer("estadisticas.html")
        self.assertIn("Sin zona", pagina + self.leer("archivo.html"))
        self.assertNotIn("Año 9999", pagina)
        self.assertNotIn("Año 1", pagina)
        TestEpub.comprobar_epub(self)


if __name__ == "__main__":
    unittest.main()
