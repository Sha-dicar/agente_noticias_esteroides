"""Tests de web.py (web estática). Sin red: radares e historiales sintéticos."""

import json
import os
import re
import tempfile
import unittest
import unittest.mock
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

import web


AHORA = datetime(2026, 12, 21, 8, 30, tzinfo=timezone.utc)
ARCHIVOS = ["index.html", "archivo.html", "juego.html", "feed.xml", "datos.json",
            "boletin.html", "estadisticas.html", "semana.epub",
            "manifest.webmanifest", "icono.svg", "palabra.html"]
# Páginas HTML (todas comparten cabecera, CSP y navegación).
PAGINAS = ("index.html", "archivo.html", "juego.html", "boletin.html",
           "estadisticas.html", "palabra.html")
ATOM = "{http://www.w3.org/2005/Atom}"


def noticia(titulo, enlace, fuente, horas=1, **extra):
    """Noticia con la forma de construir_radar."""
    datos = {
        "titulo": titulo,
        "enlace": enlace,
        "fuente": fuente,
        "categoria": "tec",
        "fecha": (AHORA - timedelta(hours=horas)).timestamp(),
        "descripcion": "Una descripción de prueba " * 30,
        "imagen": None,
        "tipo": "actualidad",
        "idioma": "es",
    }
    datos.update(extra)
    return datos


def radar_de_prueba():
    return {
        "categorias": [
            {
                "id": "tec",
                "titulo": "Tecnología",
                "noticias": [
                    noticia("Titular <script>alert('x')</script> y "
                            "&lt;img src=x onerror=alert(1)&gt;",
                            "javascript:alert(1)", "Medio <b>A</b>"),
                    noticia("Nuevo procesador", "https://a.example/p?x=1&y=2",
                            "Medio B", imagen="https://img.example/f.jpg",
                            seguido=True),
                    noticia("Sin fecha", "https://c.example/1", "Medio C",
                            fecha=None),
                ],
                "omitidas": {},
            },
            {"id": "vacia", "titulo": "Vacía", "noticias": [], "omitidas": {}},
        ],
        "resumen": {"fuentes_consultadas": 3, "con_error": 0},
        "avisos": [],
        "dormidas": [],
    }


def historial_de_prueba():
    def entrada(titulo, enlace, fuente, dias, categoria="tec"):
        return {
            "clave_enlace": enlace,
            "clave_titulo": titulo.lower(),
            "titulo": titulo,
            "fuente": fuente,
            "categoria": categoria,
            "visto": (AHORA - timedelta(days=dias)).isoformat(),
        }

    return {
        "version": 1,
        "noticias": [
            entrada("Ayer pasó algo", "https://h.example/ayer", "Diario H", 1),
            entrada("Enlace raro", "javascript:alert(2)", "Diario I", 2,
                    "deportes"),
            entrada("Muy antigua", "https://h.example/vieja", "Diario H", 60),
            {"titulo": "Fecha mala", "visto": "no-es-fecha"},
            "no soy un diccionario",
        ],
    }


class ValidadorHTML(HTMLParser):
    """Comprueba que las etiquetas abren y cierran bien (sin vacías)."""

    VACIAS = {"meta", "link", "img", "input", "br", "hr"}

    def __init__(self):
        super().__init__()
        self.pila = []
        self.errores = []

    def handle_starttag(self, etiqueta, atributos):
        if etiqueta not in self.VACIAS:
            self.pila.append(etiqueta)

    def handle_endtag(self, etiqueta):
        if not self.pila or self.pila[-1] != etiqueta:
            self.errores.append(f"cierre inesperado </{etiqueta}> con pila {self.pila[-3:]}")
            return
        self.pila.pop()


def validar_html(texto):
    validador = ValidadorHTML()
    validador.feed(texto)
    validador.close()
    return validador.errores + [f"sin cerrar: {e}" for e in validador.pila]


class TestGenerarSitio(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.carpeta = os.path.join(self.tmp.name, "publico")

    def tearDown(self):
        self.tmp.cleanup()

    def leer(self, nombre):
        with open(os.path.join(self.carpeta, nombre), encoding="utf-8") as f:
            return f.read()

    def generar(self, radar=None, secciones=None, registro=None):
        return web.generar_sitio(self.carpeta, radar, secciones, registro, AHORA)

    def test_genera_todos_los_archivos(self):
        rutas = self.generar(radar_de_prueba(), registro=historial_de_prueba())
        self.assertEqual([os.path.basename(r) for r in rutas], ARCHIVOS)
        for ruta in rutas:
            self.assertTrue(os.path.getsize(ruta) > 0)
        # No quedan temporales.
        self.assertEqual(sorted(os.listdir(self.carpeta)), sorted(ARCHIVOS))

    def test_html_bien_formado_y_cabeceras_comunes(self):
        self.generar(radar_de_prueba(), registro=historial_de_prueba())
        for nombre in PAGINAS:
            texto = self.leer(nombre)
            self.assertEqual(validar_html(texto), [], nombre)
            self.assertIn('<html lang="es">', texto)
            self.assertIn('name="viewport"', texto)
            self.assertIn('content="noindex', texto)
            self.assertIn('rel="icon" href="data:image/svg+xml,', texto)
            self.assertIn('href="archivo.html"', texto)
            # Nada externo: sin hojas de estilo ni scripts con src.
            self.assertNotIn("<script src", texto)
            self.assertNotIn('rel="stylesheet"', texto)

    def test_escapado_de_titulares_y_enlaces(self):
        self.generar(radar_de_prueba(), registro=historial_de_prueba())
        for nombre in PAGINAS:
            texto = self.leer(nombre)
            self.assertNotIn("<script>alert", texto, nombre)
            self.assertNotIn("javascript:", texto, nombre)
        portada = self.leer("index.html")
        # Las etiquetas reales se quitan; las que venían como entidades se
        # muestran como texto escapado.
        self.assertIn("Titular alert(&#x27;x&#x27;) y "
                      "&lt;img src=x onerror=alert(1)&gt;", portada)
        self.assertNotIn("<img src=x", portada)
        # El & de la URL se escapa dentro del atributo.
        self.assertIn('href="https://a.example/p?x=1&amp;y=2"', portada)
        self.assertIn('loading="lazy"', portada)
        self.assertIn('referrerpolicy="no-referrer"', portada)
        self.assertIn("⭐", portada)
        self.assertIn("hace 1 h", portada)
        # El nombre del medio llega sin la etiqueta <b>.
        self.assertIn("Medio A", portada)
        self.assertNotIn("<b>A</b>", portada)

    def test_portada_cuenta_noticias_y_omite_categorias_vacias(self):
        self.generar(radar_de_prueba())
        portada = self.leer("index.html")
        self.assertIn("3 noticias", portada)
        self.assertIn("Edición de mañana", portada)
        self.assertIn("Lunes 21 de diciembre de 2026", portada)
        self.assertNotIn('id="cat-vacia"', portada)
        self.assertIn('data-filtro="seguidos"', portada)

    def test_feed_atom_valido(self):
        self.generar(radar_de_prueba())
        raiz = ET.parse(os.path.join(self.carpeta, "feed.xml")).getroot()
        self.assertEqual(raiz.tag, ATOM + "feed")
        self.assertIsNotNone(raiz.find(ATOM + "id"))
        self.assertIsNotNone(raiz.find(ATOM + "updated"))
        entradas = raiz.findall(ATOM + "entry")
        self.assertEqual(len(entradas), 3)
        ids = [e.find(ATOM + "id").text for e in entradas]
        self.assertEqual(len(ids), len(set(ids)))
        for entrada in entradas:
            fecha = entrada.find(ATOM + "updated").text
            self.assertRegex(fecha, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
            for enlace in entrada.findall(ATOM + "link"):
                self.assertTrue(enlace.get("href").startswith("http"))
        # La del enlace javascript: no tiene <link> y su id es un tag:.
        primera = entradas[0]
        self.assertEqual(primera.findall(ATOM + "link"), [])
        self.assertTrue(ids[0].startswith("tag:"))

    def test_feed_usa_historial_si_radar_vacio(self):
        self.generar(web.RADAR_VACIO, registro=historial_de_prueba())
        raiz = ET.parse(os.path.join(self.carpeta, "feed.xml")).getroot()
        titulos = [e.find(ATOM + "title").text for e in raiz.findall(ATOM + "entry")]
        self.assertEqual(titulos, ["Ayer pasó algo", "Enlace raro"])

    def test_feed_quita_caracteres_de_control(self):
        radar = radar_de_prueba()
        radar["categorias"][0]["noticias"][1]["titulo"] = "Hola\x01\x0bmundo"
        self.generar(radar)
        ET.parse(os.path.join(self.carpeta, "feed.xml"))  # no lanza

    def test_datos_json_valido(self):
        secciones = [{"id": "tiempo", "titulo": "🌦️ El tiempo",
                      "texto": "<b>Sol</b> &amp; nubes", "imagen": None,
                      "encuestas": [], "segundos": 0.1}]
        self.generar(radar_de_prueba(), secciones)
        datos = json.loads(self.leer("datos.json"))
        self.assertEqual(datos["momento"], "manana")
        self.assertEqual(len(datos["categorias"][0]["noticias"]), 3)
        self.assertIsNone(datos["categorias"][0]["noticias"][0]["enlace"])
        self.assertEqual(datos["secciones"][0]["texto_plano"], "Sol & nubes")
        self.assertNotIn("segundos", datos["secciones"][0])

    def test_registro_none_y_radar_vacio_no_fallan(self):
        for radar in (None, {}, web.RADAR_VACIO, {"categorias": None}):
            rutas = self.generar(radar, None, None)
            self.assertEqual(len(rutas), len(ARCHIVOS))
        self.assertIn("No hay noticias nuevas", self.leer("index.html"))
        self.assertIn("historial está vacío", self.leer("archivo.html"))
        raiz = ET.parse(os.path.join(self.carpeta, "feed.xml")).getroot()
        self.assertEqual(raiz.findall(ATOM + "entry"), [])

    def test_hemeroteca_filtra_por_fecha_y_enlaces(self):
        self.generar(radar_de_prueba(), registro=historial_de_prueba())
        archivo = self.leer("archivo.html")
        self.assertIn("Ayer pasó algo", archivo)
        self.assertIn('href="https://h.example/ayer"', archivo)
        self.assertIn("Enlace raro", archivo)  # el titular sí, el enlace no
        self.assertNotIn("Muy antigua", archivo)
        self.assertNotIn("Fecha mala", archivo)
        self.assertIn('class="grafica"', archivo)
        # Título de categoría del radar y, si no existe, el id arreglado.
        self.assertIn("Tecnología", archivo)
        self.assertIn("Deportes", archivo)

    def test_juego_embebe_json_seguro(self):
        radar = radar_de_prueba()
        radar["categorias"][0]["noticias"].append(
            noticia("Cierro </script><script>alert(3)</script>",
                    "https://d.example/x", "Medio D"))
        self.generar(radar, registro=historial_de_prueba())
        juego = self.leer("juego.html")
        self.assertNotIn("</script><script>alert(3)", juego)
        inicio = juego.index('id="datos-juego">') + len('id="datos-juego">')
        fin = juego.index("</script>", inicio)
        titulares = json.loads(juego[inicio:fin])
        fuentes = {t["f"] for t in titulares}
        self.assertGreaterEqual(len(fuentes), 4)
        self.assertTrue(all(t["e"] == "" or t["e"].startswith("http")
                            for t in titulares))


class TestSaneador(unittest.TestCase):
    def test_conserva_lista_blanca(self):
        texto = "<b>a</b> <i>b</i> <u>c</u> <s>d</s> <code>e</code> " \
                "<pre>f</pre> <blockquote>g</blockquote>"
        self.assertEqual(web.sanear_html_telegram(texto), texto)

    def test_enlaces(self):
        limpio = web.sanear_html_telegram(
            '<a href="https://x.example/?a=1&amp;b=2">ok</a> '
            '<a href="javascript:alert(1)">malo</a> <a>sin href</a>')
        self.assertIn('<a href="https://x.example/?a=1&amp;b=2" '
                      'rel="noopener noreferrer" target="_blank">ok</a>', limpio)
        self.assertNotIn("javascript", limpio)
        self.assertIn(" malo ", limpio)
        self.assertEqual(limpio.count("<a "), 1)
        self.assertEqual(limpio.count("</a>"), 1)

    def test_quita_etiquetas_y_atributos_peligrosos(self):
        limpio = web.sanear_html_telegram(
            '<img src=x onerror="alert(1)"><script>alert(2)</script>'
            '<b onclick="x()">hola</b><div style="x">texto</div>'
            '<iframe src="https://e.example"></iframe>')
        self.assertEqual(limpio, "<b>hola</b>texto")

    def test_spoiler_y_entidades(self):
        limpio = web.sanear_html_telegram("<tg-spoiler>gana &lt;X&gt;</tg-spoiler>")
        self.assertTrue(limpio.startswith('<span class="spoiler"'))
        self.assertIn("gana &lt;X&gt;</span>", limpio)

    def test_cierra_etiquetas_mal_anidadas_o_abiertas(self):
        self.assertEqual(web.sanear_html_telegram("<b><i>x</b> y"),
                         "<b><i>x</i></b> y")
        self.assertEqual(web.sanear_html_telegram("<b>abierta"), "<b>abierta</b>")
        self.assertEqual(web.sanear_html_telegram("</i>suelto"), "suelto")
        self.assertEqual(web.sanear_html_telegram("1 < 2 & 3"), "1 &lt; 2 &amp; 3")

    def test_secciones_en_portada(self):
        with tempfile.TemporaryDirectory() as tmp:
            secciones = [{
                "id": "quiz", "titulo": "Quiz <b>", "imagen": "javascript:x",
                "texto": "<b>Hola</b>\n<script>alert(1)</script>",
                "encuestas": [{"pregunta": "¿2+2?", "opciones": ["3", "4"],
                               "correcta": 1, "explicacion": "Suma"}],
            }]
            web.generar_sitio(tmp, web.RADAR_VACIO, secciones, None, AHORA)
            with open(os.path.join(tmp, "index.html"), encoding="utf-8") as f:
                portada = f.read()
        self.assertIn("<b>Hola</b>", portada)
        self.assertIn("<h3>Quiz</h3>", portada)  # sin la etiqueta del título
        self.assertNotIn("alert(1)", portada)
        self.assertNotIn("javascript:", portada)
        self.assertIn("¿2+2?", portada)
        self.assertIn("Ver respuesta", portada)


class AuditorSalida(HTMLParser):
    """Recoge las etiquetas y atributos que produce el saneador."""

    PERMITIDAS = {
        "b": set(), "i": set(), "u": set(), "s": set(), "code": set(),
        "pre": set(), "blockquote": set(),
        "a": {"href", "rel", "target"},
        "span": {"class", "tabindex", "title"},
    }

    def __init__(self):
        super().__init__()
        self.problemas = []

    def handle_starttag(self, etiqueta, atributos):
        if etiqueta not in self.PERMITIDAS:
            self.problemas.append(f"etiqueta no permitida <{etiqueta}>")
            return
        for nombre, valor in atributos:
            if nombre not in self.PERMITIDAS[etiqueta]:
                self.problemas.append(f"atributo {nombre} en <{etiqueta}>")
            if nombre == "href" and not valor.startswith(("http://", "https://")):
                self.problemas.append(f"href peligroso {valor!r}")

    def handle_startendtag(self, etiqueta, atributos):
        self.problemas.append(f"etiqueta autocerrada <{etiqueta}/>")

    def handle_comment(self, datos):
        self.problemas.append("comentario HTML en la salida")


def auditar(html_limpio):
    auditor = AuditorSalida()
    auditor.feed(html_limpio)
    auditor.close()
    return auditor.problemas


class TestSeguridad(unittest.TestCase):
    """Vectores de XSS: la web es pública y muestra texto de terceros."""

    URLS_MALAS = [
        "javascript:alert(1)", "JAVASCRIPT:alert(1)", "JaVaScRiPt:alert(1)",
        " javascript:alert(1)", "\tjavascript:alert(1)", "java\tscript:alert(1)",
        "java\nscript:alert(1)", "\x00javascript:alert(1)",
        "\x01javascript:alert(1)", "javascript\x00:alert(1)",
        "​javascript:alert(1)", "&#106;avascript:alert(1)",
        "javascript&#58;alert(1)", "vbscript:msgbox(1)", "VBScript:msgbox(1)",
        "data:text/html,<script>alert(1)</script>",
        "data:image/svg+xml;base64,PHN2Zz4=", "https:evil.example",
        "https:\\\\evil.example", "//evil.example", "https://x.example/\"onx=1",
        "https://x.example/'onx=1", "https://x.example/<b>", "https://x.example/ a",
        "file:///etc/passwd", "", "   ",
    ]

    def test_url_segura_rechaza_esquemas_peligrosos(self):
        for mala in self.URLS_MALAS:
            self.assertIsNone(web.url_segura(mala), repr(mala))
        self.assertEqual(web.url_segura("HTTPS://X.example/a?b=1&c=2"),
                         "HTTPS://X.example/a?b=1&c=2")

    def test_saneador_vectores(self):
        vectores = [
            '<a href="&#106;avascript:alert(1)">x</a>',
            '<a href="&#x6A;avascript&#58;alert(1)">x</a>',
            '<a href="&#0000106;avascript:alert(1)">x</a>',
            '<a href="java&Tab;script:alert(1)">x</a>',
            '<a href="java&NewLine;script:alert(1)">x</a>',
            '<a href="  JaVaScRiPt:alert(1)">x</a>',
            '<a href="vbscript:msgbox(1)">x</a>',
            '<a href="data:text/html,&lt;script&gt;alert(1)&lt;/script&gt;">x</a>',
            '<a href="https://ok.example" onclick="alert(1)" style="x">x</a>',
            '<a href="https://x&quot; onmouseover=&quot;alert(1)">x</a>',
            "<a href='https://x.example/' onfocus=alert(1) autofocus>x</a>",
            '<b onmouseover=alert(1)>x</b>', '<i ONCLICK="alert(1)">x</i>',
            '<code class="x" onclick="y">c</code>',
            '<tg-spoiler onclick=alert(1)>s</tg-spoiler>',
            '<scr<script>ipt>alert(1)</script>',
            '<svg><script>alert(1)</script></svg>', '<svg onload=alert(1)>',
            '<img src=x onerror=alert(1)>', '<IMG SRC=x ONERROR=alert(1)>',
            '<iframe src="javascript:alert(1)"></iframe>',
            '<!--<img src=x onerror=alert(1)>-->', '<![CDATA[<img src=x onerror=1>]]>',
            '<noscript><p title="</noscript><img src=x onerror=alert(1)>"></noscript>',
            '<style>*{}</style><img src=x onerror=alert(1)>',
            '<textarea><img src=x onerror=alert(1)></textarea>',
            '<b>a<i>b</b>c</i>', '<b><a href="https://a.example">x</b>y</a>',
            '<a href="https://a.example"><a href="https://b.example">n</a></a>',
            '<a>sin href</a>', '<a href>vacío</a>', 'hola <b', '<plaintext><b>x',
            '<math><mi xlink:href="javascript:alert(1)">x</mi></math>',
            '<form action="javascript:alert(1)"><button>x</button></form>',
            '<meta http-equiv="refresh" content="0;url=javascript:alert(1)">',
            '<base href="https://evil.example/">', '<object data="x"></object>',
        ]
        for vector in vectores:
            limpio = web.sanear_html_telegram(vector)
            self.assertEqual(auditar(limpio), [], f"{vector!r} -> {limpio!r}")
            self.assertNotIn("javascript:", limpio.lower(), vector)
            self.assertNotIn("<img", limpio.lower(), vector)
            self.assertNotIn("<script", limpio.lower(), vector)

    def test_saneador_no_anida_enlaces(self):
        limpio = web.sanear_html_telegram(
            '<a href="https://a.example">x <a href="https://b.example">y</a> z</a>')
        self.assertEqual(limpio.count("<a "), 1)
        self.assertEqual(limpio.count("</a>"), 1)
        self.assertNotIn("b.example", limpio)

    def test_json_para_script_no_rompe_el_script(self):
        datos = ["</script><script>alert(1)</script>", "<!--<script>",
                 "a & b > c", "línea otra fin", "</SCRIPT >"]
        texto = web.json_para_script(datos)
        for peligroso in ("<", ">", "&", " ", " "):
            self.assertNotIn(peligroso, texto)
        self.assertEqual(json.loads(texto), datos)  # el contenido no cambia

    def generar(self, radar, secciones=None, registro=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        web.generar_sitio(tmp.name, radar, secciones, registro, AHORA)
        paginas = {}
        for nombre in ARCHIVOS:
            if nombre.endswith(".epub"):
                continue  # binario: tiene sus propios tests
            with open(os.path.join(tmp.name, nombre), encoding="utf-8") as f:
                paginas[nombre] = f.read()
        return paginas

    def radar_malicioso(self):
        malas = [
            noticia("Comentario <!--<script> que se traga la página",
                    "https://m.example/1", "Medio 1"),
            noticia("Con &lt;!--&lt;script&gt; en entidades", "https://m.example/2",
                    "Medio 2"),
            noticia('Comillas " y \' en el "titular"', "https://m.example/3?a='x'",
                    'Medio "3" <i>raro</i>', imagen='https://i.example/"onerror=1'),
            noticia("Imagen javascript", "https://m.example/4", "Medio 4",
                    imagen="javascript:alert(1)",
                    descripcion='<img src=x onerror=alert(1)> "desc" &amp; más'),
            noticia("Fuente con script", "  JAVASCRIPT:alert(1)",
                    "</script><script>alert(5)</script>"),
        ]
        return {"categorias": [{"id": 'x" onclick="alert(1)', "titulo": "<b>Cat</b>",
                                "noticias": malas}]}

    def test_paginas_con_titulares_maliciosos(self):
        paginas = self.generar(self.radar_malicioso(), registro=historial_de_prueba())
        for nombre in PAGINAS:
            texto = paginas[nombre]
            self.assertEqual(validar_html(texto), [], nombre)
            self.assertNotIn("javascript:", texto.lower(), nombre)
            self.assertNotIn("onerror=alert", texto, nombre)
            self.assertNotIn("<script>alert", texto, nombre)
            self.assertNotIn('onclick="alert', texto, nombre)
        portada = paginas["index.html"]
        self.assertIn("Comillas &quot; y &#x27; en el &quot;titular&quot;", portada)
        self.assertIn('data-fuente="Medio &quot;3&quot; raro"', portada)
        # Una URL con comillas se descarta entera (no se enlaza).
        self.assertNotIn("m.example/3", portada)
        self.assertNotIn("i.example", portada)  # imagen con comilla: descartada

    def test_juego_con_comentario_html_en_titular(self):
        juego = self.generar(self.radar_malicioso())["juego.html"]
        inicio = juego.index('id="datos-juego">') + len('id="datos-juego">')
        fin = juego.index("</script>", inicio)
        bloque = juego[inicio:fin]
        # Dentro del JSON no queda ningún "<": el navegador no puede entrar
        # en el modo "<!--<script>" que se tragaría el resto de la página.
        self.assertNotIn("<", bloque)
        titulos = [t["t"] for t in json.loads(bloque)]
        self.assertIn("Comentario que se traga la página", titulos)
        self.assertIn("Con <!--<script> en entidades", titulos)

    def test_csp_solo_permite_nuestros_scripts(self):
        paginas = self.generar(radar_de_prueba(), registro=historial_de_prueba())
        for nombre in PAGINAS:
            texto = paginas[nombre]
            csp = re.search(r'http-equiv="Content-Security-Policy" content="([^"]*)"',
                            texto).group(1)
            directivas = dict(d.strip().split(" ", 1) for d in csp.split(";"))
            self.assertEqual(directivas["default-src"], "'none'")
            self.assertEqual(directivas["base-uri"], "'none'")
            self.assertEqual(directivas["form-action"], "'none'")
            self.assertNotIn("unsafe-inline", directivas["script-src"])
            self.assertNotIn("unsafe-eval", directivas["script-src"])
            # Cada <script> ejecutable de la página tiene su huella en la CSP.
            for codigo in re.findall(r"<script>(.*?)</script>", texto, re.S):
                self.assertIn(web.hash_csp(codigo), directivas["script-src"], nombre)
            # La CSP va antes que cualquier script.
            self.assertLess(texto.index("Content-Security-Policy"),
                            texto.index("<script"))

    def test_sin_recursos_externos(self):
        paginas = self.generar(radar_de_prueba(), registro=historial_de_prueba())
        for nombre in PAGINAS:
            texto = paginas[nombre].lower()
            for prohibido in ("<script src", 'rel="stylesheet"', "@import",
                              "@font-face", "url(", "<iframe", "fonts.googleapis",
                              "cdn."):
                self.assertNotIn(prohibido, texto, f"{nombre}: {prohibido}")
            # Los únicos src externos son las fotos de las noticias.
            for src in re.findall(r'<(\w+)[^>]*\ssrc="([^"]*)"', texto):
                self.assertEqual(src[0], "img", src)

    def test_feed_escapa_titulares(self):
        paginas = self.generar(self.radar_malicioso())
        self.assertNotIn("<script>", paginas["feed.xml"])
        raiz = ET.fromstring(paginas["feed.xml"].encode("utf-8"))
        titulos = [e.find(ATOM + "title").text for e in raiz.findall(ATOM + "entry")]
        self.assertIn("Con <!--<script> en entidades", titulos)
        for enlace in raiz.iter(ATOM + "link"):
            self.assertFalse(enlace.get("href").lower().startswith("javascript"))

    def test_datos_raros_no_rompen_la_web(self):
        radar = radar_de_prueba()
        noticias = radar["categorias"][0]["noticias"]
        noticias[0]["fecha"] = float("nan")
        noticias[1]["fecha"] = float("inf")
        noticias[2]["fecha"] = 32503680000.0  # año 3000
        noticias.append(noticia("Surrogate suelto \ud83d aquí", "https://s.example",
                                "Medio S"))
        registro = historial_de_prueba()
        registro["noticias"].append({"titulo": "Año 1", "fuente": "X",
                                     "visto": "0001-01-01T00:00:00+05:00"})
        paginas = self.generar(radar, registro=registro)
        self.assertIn("Surrogate suelto ? aquí", paginas["index.html"])
        self.assertNotIn("Año 1", paginas["archivo.html"])


class TestUtilidades(unittest.TestCase):
    def test_url_segura(self):
        self.assertEqual(web.url_segura(" https://a.example/x "), "https://a.example/x")
        for mala in ("javascript:alert(1)", "data:text/html,x", "//a.example",
                     "https://a.example/\"x", "ftp://a.example", None, 5, "http://"):
            self.assertIsNone(web.url_segura(mala), mala)

    def test_hace_cuanto(self):
        base = AHORA.timestamp()
        self.assertEqual(web.hace_cuanto(base - 30, base), "hace un momento")
        self.assertEqual(web.hace_cuanto(base - 600, base), "hace 10 min")
        self.assertEqual(web.hace_cuanto(base - 3 * 3600, base), "hace 3 h")
        self.assertEqual(web.hace_cuanto(base - 86400, base), "hace 1 día")
        self.assertEqual(web.hace_cuanto(base - 3 * 86400, base), "hace 3 días")

    def test_momento(self):
        self.assertEqual(web.momento_de(datetime(2026, 1, 1, 7)), "manana")
        self.assertEqual(web.momento_de(datetime(2026, 1, 1, 15)), "tarde")
        self.assertEqual(web.momento_de(datetime(2026, 1, 1, 23)), "noche")


class TestMain(unittest.TestCase):
    def test_main_con_historial_y_con_datos(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta_historial = os.path.join(tmp, "historial.json")
            historial = historial_de_prueba()
            # Fechas recientes respecto al momento real de la prueba.
            for entrada in historial["noticias"][:2]:
                entrada["visto"] = datetime.now(timezone.utc).isoformat()
            with open(ruta_historial, "w", encoding="utf-8") as f:
                json.dump(historial, f)
            with open(ruta_historial, "rb") as f:
                original = f.read()
            salida = os.path.join(tmp, "sitio")
            with unittest.mock.patch("builtins.print"):
                self.assertEqual(web.main(["--salida", salida,
                                           "--historial", ruta_historial]), 0)
            with open(ruta_historial, "rb") as f:
                self.assertEqual(f.read(), original)  # solo se lee
            with open(os.path.join(salida, "archivo.html"), encoding="utf-8") as f:
                self.assertIn("Ayer pasó algo", f.read())

            # Segunda generación desde un datos.json previo.
            web.generar_sitio(os.path.join(tmp, "previo"), radar_de_prueba(),
                              None, None, AHORA)
            salida2 = os.path.join(tmp, "sitio2")
            with unittest.mock.patch("builtins.print"):
                self.assertEqual(web.main([
                    "--salida", salida2,
                    "--datos", os.path.join(tmp, "previo", "datos.json")]), 0)
            with open(os.path.join(salida2, "index.html"), encoding="utf-8") as f:
                self.assertIn("Nuevo procesador", f.read())

    def test_main_con_carpeta_de_historial_y_sin_ella(self):
        with tempfile.TemporaryDirectory() as tmp:
            carpeta = os.path.join(tmp, "historial")
            salida = os.path.join(tmp, "sitio")
            with unittest.mock.patch("builtins.print") as imprimir:
                self.assertEqual(web.main(["--salida", salida,
                                           "--historial", carpeta]), 0)
            self.assertIn("no existe", str(imprimir.call_args_list))

            ahora = datetime.now(timezone.utc).isoformat()
            entrada = dict(historial_de_prueba()["noticias"][0], visto=ahora,
                           titulo="Titular mensual")
            os.makedirs(carpeta)
            with open(os.path.join(carpeta, ahora[:7] + ".jsonl"), "w",
                      encoding="utf-8") as f:
                f.write(json.dumps(entrada) + "\n")
            with unittest.mock.patch("builtins.print"):
                self.assertEqual(web.main(["--salida", salida,
                                           "--historial", carpeta]), 0)
            with open(os.path.join(salida, "archivo.html"), encoding="utf-8") as f:
                self.assertIn("Titular mensual", f.read())

    def test_main_datos_inexistente(self):
        with tempfile.TemporaryDirectory() as tmp:
            with unittest.mock.patch("builtins.print"):
                self.assertEqual(web.main(["--salida", tmp, "--datos",
                                           os.path.join(tmp, "no.json")]), 1)


if __name__ == "__main__":
    unittest.main()
