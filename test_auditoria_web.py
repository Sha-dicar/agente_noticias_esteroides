"""Auditoría de la web estática (web.py y web_extras.py). Sin red.

Completa test_web.py y test_web_extras.py con casos que no cubrían: enlaces
entre páginas, accesibilidad, cambio de hora, XML con titulares hostiles y
datos corruptos. Todo se escribe en carpetas temporales.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

import web
import web_extras


AHORA = datetime(2026, 12, 21, 8, 30, tzinfo=timezone.utc)
CARPETA_PROYECTO = os.path.dirname(os.path.abspath(__file__))
PAGINAS = ("index.html", "archivo.html", "juego.html", "boletin.html",
           "estadisticas.html", "palabra.html")
ATOM = "{http://www.w3.org/2005/Atom}"
XHTML = "{http://www.w3.org/1999/xhtml}"
OPF = "{http://www.idpf.org/2007/opf}"
# Un titular que intenta romper HTML, atributos, XML y JSON a la vez.
HOSTIL = "\"'><![CDATA[ ]]> &amp;lt;b --> \x0b\x1f\ufffe\ud83d fin"


def noticia(numero=1, **cambios):
    """Noticia con la forma que entrega noticias.construir_radar."""
    datos = {
        "titulo": f"Titular {numero}",
        "enlace": f"https://n.example/{numero}",
        "fuente": f"Medio {numero}",
        "categoria": "tec",
        "fecha": (AHORA - timedelta(hours=numero)).timestamp(),
        "descripcion": "Descripción",
        "imagen": None,
    }
    datos.update(cambios)
    return datos


def radar(*noticias, cat_id="tec", titulo="Tecnología"):
    return {"categorias": [
        {"id": cat_id, "titulo": titulo, "noticias": list(noticias)}]}


def entrada(numero=1, visto=None, **cambios):
    """Entrada con la forma que guarda historial.registrar."""
    datos = {
        "clave_enlace": f"https://h.example/{numero}",
        "clave_titulo": f"antigua {numero}",
        "titulo": f"Antigua {numero}",
        "fuente": f"Diario {numero}",
        "categoria": "tec",
        "visto": (visto or AHORA - timedelta(hours=numero)).isoformat(),
    }
    datos.update(cambios)
    return datos


def historial(*entradas):
    return {"version": 1, "noticias": list(entradas)}


def seccion(**cambios):
    datos = {
        "id": "quiz", "titulo": "Quiz", "texto": "<b>Hola</b>",
        "imagen": "https://i.example/s.jpg",
        "encuestas": [{"pregunta": "¿2+2?", "opciones": ["3", "4"],
                       "correcta": 1, "explicacion": "Suma"}],
    }
    datos.update(cambios)
    return datos


class Etiquetas(HTMLParser):
    """Guarda todas las etiquetas de una página: [(nombre, atributos)]."""

    def __init__(self, texto, nombre=""):
        super().__init__()
        self.nombre = nombre  # para saber qué página falla
        self.lista = []
        self.feed(texto)
        self.close()

    def handle_starttag(self, etiqueta, atributos):
        self.lista.append((etiqueta, dict(atributos)))

    def ids(self):
        return [a["id"] for _, a in self.lista if "id" in a]


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.carpeta = os.path.join(tmp.name, "publico")

    def generar(self, datos=None, secciones=None, registro=None, ahora=AHORA):
        return web.generar_sitio(self.carpeta, datos, secciones, registro, ahora)

    def leer(self, nombre):
        with open(os.path.join(self.carpeta, nombre), encoding="utf-8") as f:
            return f.read()

    def json_embebido(self, pagina, id_script):
        """JSON que lee el JavaScript de la página."""
        patron = rf'<script type="application/json" id="{id_script}">(.*?)</script>'
        return json.loads(re.search(patron, self.leer(pagina), re.S).group(1))

    def feed(self):
        return ET.parse(os.path.join(self.carpeta, "feed.xml")).getroot()


class TestEnlacesInternosYAccesibilidad(Base):
    """Se revisan una web llena y otra vacía: cambian las partes que salen."""

    def webs(self):
        llena = (radar(noticia(1, imagen="https://i.example/1.jpg", seguido=True),
                       noticia(2)), [seccion(), seccion(id="b")],
                 historial(entrada(1), entrada(2, categoria="deportes")))
        for nombre, datos in (("llena", llena), ("vacía", (None, None, None))):
            self.generar(*datos)
            for pagina in PAGINAS:
                yield Etiquetas(self.leer(pagina), f"{pagina} (web {nombre})")

    def test_los_enlaces_internos_llevan_a_algo_que_existe(self):
        for pagina in self.webs():
            for _, atributos in pagina.lista:
                destino = atributos.get("href") or ""
                if destino.startswith("#"):
                    self.assertIn(destino[1:], pagina.ids(), pagina.nombre)
                elif destino and not destino.startswith(("https://", "data:")):
                    self.assertTrue(
                        os.path.isfile(os.path.join(self.carpeta, destino)),
                        f"{destino} en {pagina.nombre}")

    def test_ids_unicos_y_referencias_correctas(self):
        # Un id repetido hace que getElementById y los lectores de pantalla
        # cojan el elemento equivocado.
        for pagina in self.webs():
            ids = pagina.ids()
            self.assertEqual(len(ids), len(set(ids)), pagina.nombre)
            for _, atributos in pagina.lista:
                for clave in ("aria-labelledby", "for"):
                    for referencia in (atributos.get(clave) or "").split():
                        self.assertIn(referencia, ids, pagina.nombre)

    def test_idioma_alt_etiquetas_y_un_solo_h1(self):
        for pagina in self.webs():
            self.assertEqual(dict(pagina.lista)["html"].get("lang"), "es")
            nombres = [etiqueta for etiqueta, _ in pagina.lista]
            self.assertEqual(nombres.count("h1"), 1, pagina.nombre)
            con_label = [a.get("for") for e, a in pagina.lista if e == "label"]
            for etiqueta, atributos in pagina.lista:
                if etiqueta == "img":
                    self.assertIn("alt", atributos, pagina.nombre)
                if etiqueta == "input":
                    self.assertIn(atributos.get("id"), con_label, pagina.nombre)
                if etiqueta == "a" and atributos.get("target") == "_blank":
                    self.assertIn("noopener", atributos.get("rel", ""))

    def test_los_scripts_tienen_los_elementos_que_buscan(self):
        # Juego y quiz usan getElementById sin comprobar si el elemento existe.
        self.generar(radar(noticia(1)), [seccion()])
        ids = Etiquetas(self.leer("juego.html")).ids()
        for buscado in re.findall(r"getElementById\('([^']+)'\)", web.JS_JUEGO):
            self.assertIn(buscado, ids)
        ids = Etiquetas(self.leer("boletin.html")).ids()
        for buscado in re.findall(r"getElementById\('([^']+)'\)", web.JS_BOLETIN):
            self.assertIn(buscado, ids)


class TestPortada(Base):
    def test_lista_de_lectura_tambien_sin_noticias(self):
        # Lo guardado vive en el navegador. En una edición sin noticias la
        # portada incluye el panel "Mi lista de lectura", que nace oculto: si
        # falta el script que lo rellena, el usuario no puede ver lo guardado.
        self.generar(None, [seccion()])
        portada = self.leer("index.html")
        self.assertIn('id="lectura"', portada)
        self.assertIn(web.JS_GUARDADAS, portada)

    def test_una_noticia_en_singular(self):
        self.generar(radar(noticia(1)))
        self.assertRegex(self.leer("index.html"), "· 1 noticia[ <]")

    def test_titular_con_signos_de_comparacion_no_pierde_texto(self):
        # "< 10" no es una etiqueta HTML (a "<" le sigue un espacio): no se
        # puede borrar todo lo que hay hasta el siguiente ">".
        titulo = "Inflación < 2 % en España y > 5 % en Turquía"
        self.generar(radar(noticia(1, titulo=titulo)))
        self.assertIn("Inflación &lt; 2 % en España y &gt; 5 % en Turquía",
                      self.leer("index.html"))
        self.assertEqual(self.feed().find(f"{ATOM}entry/{ATOM}title").text, titulo)

    def test_noticia_con_campos_vacios(self):
        vacia = {"titulo": None, "enlace": None, "fuente": None, "fecha": None,
                 "descripcion": None, "imagen": None}
        self.generar(radar(vacia, {}, "no es un diccionario"))
        portada = self.leer("index.html")
        self.assertEqual(portada.count("<article"), 2)
        self.assertIn("(sin título)", portada)
        self.assertNotIn("None", Etiquetas(portada).ids())
        self.assertNotIn(">None<", portada)

    def test_descripcion_en_el_limite_exacto(self):
        justa = "a" * web.MAX_DESCRIPCION
        self.assertEqual(web.recortar(justa, web.MAX_DESCRIPCION), justa)
        larga = web.recortar(justa + "a", web.MAX_DESCRIPCION)
        self.assertEqual(len(larga), web.MAX_DESCRIPCION)
        self.assertTrue(larga.endswith("…"))


class TestHemeroteca(Base):
    def test_limite_de_30_dias_naturales(self):
        medianoche = AHORA.replace(hour=0, minute=0)
        primera = medianoche - timedelta(days=web.DIAS_ARCHIVO - 1)
        self.generar(None, registro=historial(
            entrada(1, primera, titulo="Entra justa"),
            entrada(2, primera - timedelta(seconds=1), titulo="Se queda fuera")))
        archivo = self.leer("archivo.html")
        self.assertIn("Entra justa", archivo)
        self.assertNotIn("Se queda fuera", archivo)

    def test_entradas_corruptas_no_tapan_a_las_buenas(self):
        self.generar(None, registro=historial(
            None, 7, [], {}, entrada(1, titulo="La buena"),
            entrada(2, visto=None, clave_enlace=5, titulo="Enlace numérico"),
            entrada(3, titulo=None), {"titulo": "Sin fecha"},
            {"titulo": "Fecha numérica", "visto": 123},
            entrada(4, categoria=None, fuente=None, titulo="Sin medio")))
        archivo = self.leer("archivo.html")
        for esperado in ("La buena", "Enlace numérico", "Sin medio",
                         "Fuente desconocida"):
            self.assertIn(esperado, archivo)
        self.assertNotIn("Fecha numérica", archivo)
        self.assertEqual(archivo.count('<li class="filtrable"'), 3)

    def test_hora_de_verano_en_la_hemeroteca(self):
        # generar_sitio dice que sin `ahora` con zona usa la del sistema, "que
        # respeta el horario de verano". En noviembre, una noticia de octubre
        # vista a las 22:30 UTC se vio a las 00:30 del día siguiente (CEST).
        # Va en otro proceso para fijar la zona sin tocar la de estos tests.
        codigo = (
            "import sys, web\n"
            "from datetime import datetime\n"
            "registro = {'noticias': [{'titulo': 'De octubre', 'fuente': 'D',\n"
            "    'categoria': 'tec', 'clave_enlace': 'https://h.example/1',\n"
            "    'visto': '2026-10-20T22:30:00+00:00'}]}\n"
            "web.generar_sitio(sys.argv[1], None, None, registro,\n"
            "                  datetime(2026, 11, 10, 12, 0))\n"
        )
        proceso = subprocess.run(
            [sys.executable, "-B", "-c", codigo, self.carpeta],
            cwd=CARPETA_PROYECTO, env={**os.environ, "TZ": "CET-1CEST"},
            capture_output=True, text=True, timeout=60)
        self.assertEqual(proceso.returncode, 0, proceso.stderr)
        # Las estadísticas ya lo hacen bien: sirven para saber que la zona
        # del proceso se ha aplicado de verdad.
        self.assertRegex(self.leer("estadisticas.html"),
                         r"miércoles 21/10/2026</th><td class=\"num\">1<")
        archivo = self.leer("archivo.html")
        self.assertIn("Miércoles 21 de octubre de 2026", archivo)
        self.assertIn(">00:30</time>", archivo)


class TestFeed(Base):
    def test_titulares_hostiles_dan_xml_valido(self):
        self.generar(radar(noticia(1, titulo=HOSTIL, fuente=HOSTIL,
                                   descripcion=HOSTIL), titulo=HOSTIL))
        entradas = self.feed().findall(ATOM + "entry")
        self.assertEqual(len(entradas), 1)
        self.assertIn("fin", entradas[0].find(ATOM + "title").text)

    def test_cada_entrada_tiene_lo_que_exige_atom(self):
        # RFC 4287: id, title y updated son obligatorios y no vacíos.
        self.generar(radar(noticia(1), noticia(2, enlace="(sin enlace)", fecha=None)))
        for nodo in self.feed().findall(ATOM + "entry"):
            for campo in ("id", "title", "updated"):
                self.assertTrue(nodo.find(ATOM + campo).text)
            self.assertRegex(nodo.find(ATOM + "updated").text,
                             r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_ids_unicos_con_tres_noticias_iguales(self):
        # Sin enlace ni título el radar no puede saber si son la misma noticia
        # y las deja pasar. Con ids repetidos un lector RSS muestra solo una.
        iguales = [noticia(1, titulo="(sin título)", enlace="(sin enlace)")
                   for _ in range(3)]
        self.generar(radar(*iguales))
        ids = [e.find(ATOM + "id").text for e in self.feed().findall(ATOM + "entry")]
        self.assertEqual(len(ids), 3)
        self.assertEqual(len(set(ids)), 3, ids)

    def test_historial_largo_se_limita_a_las_mas_nuevas(self):
        total = web.MAX_FEED_HISTORIAL + 5
        self.generar(None, registro=historial(
            *(entrada(n) for n in range(total, 0, -1))))
        titulos = [e.find(ATOM + "title").text
                   for e in self.feed().findall(ATOM + "entry")]
        self.assertEqual(len(titulos), web.MAX_FEED_HISTORIAL)
        self.assertEqual(titulos[0], "Antigua 1")

    def test_feed_vacio_sigue_siendo_valido(self):
        self.generar()
        raiz = self.feed()
        self.assertEqual(raiz.findall(ATOM + "entry"), [])
        self.assertEqual(raiz.find(ATOM + "updated").text, "2026-12-21T08:30:00Z")


class TestJuegoYBoletin(Base):
    def test_juego_no_repite_titulares_y_respeta_el_maximo(self):
        noticias = [noticia(n) for n in range(web.MAX_JUEGO + 10)]
        noticias.insert(0, noticia(0, titulo="TITULAR 0"))
        self.generar(radar(*noticias))
        titulares = [d["t"].lower() for d in
                     self.json_embebido("juego.html", "datos-juego")]
        self.assertEqual(len(titulares), web.MAX_JUEGO)
        self.assertEqual(len(titulares), len(set(titulares)))

    def test_juego_completa_con_el_historial(self):
        # Con pocos medios no se puede jugar: hacen falta al menos cuatro.
        self.generar(radar(noticia(1)),
                     registro=historial(*(entrada(n) for n in range(1, 5))))
        medios = {d["f"] for d in self.json_embebido("juego.html", "datos-juego")}
        self.assertGreaterEqual(len(medios), 4)

    def test_opciones_del_quiz_con_signos_de_comparacion(self):
        # La respuesta correcta no puede quedarse sin texto ni cambiar.
        opciones = ["a < b y b > c", "a > b"]
        encuesta = {"pregunta": "¿Qué se cumple si x < 3 y z > 4?",
                    "opciones": opciones, "correcta": 0, "explicacion": ""}
        self.generar(None, [seccion(encuestas=[encuesta])])
        pregunta = self.json_embebido("boletin.html", "datos-quiz")["preguntas"][0]
        self.assertEqual(pregunta["opciones"], opciones)
        self.assertEqual(pregunta["pregunta"], encuesta["pregunta"])

    def test_respuesta_correcta_fuera_de_rango(self):
        # Un índice imposible se trata como encuesta sin respuesta correcta.
        for correcta in (-1, 2, "1", None, 1.0):
            with self.subTest(correcta=correcta):
                encuesta = {"pregunta": "¿?", "opciones": ["a", "b"],
                            "correcta": correcta}
                self.generar(None, [seccion(encuestas=[encuesta, None])])
                datos = self.json_embebido("boletin.html", "datos-quiz")
                self.assertIsNone(datos["preguntas"][0]["correcta"])
                self.assertNotIn("Ver respuesta", self.leer("index.html"))

    def test_preguntas_repetidas_tienen_id_distinto(self):
        # El navegador guarda cada respuesta por su id.
        self.generar(None, [seccion(), seccion(), seccion()])
        datos = self.json_embebido("boletin.html", "datos-quiz")
        self.assertEqual(len({p["id"] for p in datos["preguntas"]}), 3)


class TestEpub(Base):
    def abrir(self):
        libro = zipfile.ZipFile(os.path.join(self.carpeta, "semana.epub"))
        self.addCleanup(libro.close)
        return libro

    def test_titulares_hostiles_dan_xhtml_valido(self):
        self.generar(None, registro=historial(
            entrada(1, titulo=HOSTIL, fuente=HOSTIL, categoria=HOSTIL,
                    clave_enlace="https://h.example/?a=1&b=2")))
        libro = self.abrir()
        self.assertIsNone(libro.testzip())
        for nombre in libro.namelist():
            if nombre.endswith((".xhtml", ".opf", ".xml")):
                ET.fromstring(libro.read(nombre))  # lanza si no es XML válido
        capitulo = ET.fromstring(libro.read("EPUB/dia-1.xhtml"))
        self.assertEqual(capitulo.find(f".//{XHTML}li//{XHTML}a").get("href"),
                         "https://h.example/?a=1&b=2")

    def test_indice_y_manifest_apuntan_a_archivos_que_existen(self):
        self.generar(None, registro=historial(
            *(entrada(d, AHORA - timedelta(days=d)) for d in range(10))))
        libro = self.abrir()
        nombres = libro.namelist()
        self.assertEqual(nombres[0], "mimetype")
        self.assertEqual(len(nombres), len(set(nombres)))
        opf = ET.fromstring(libro.read("EPUB/content.opf"))
        items = {i.get("id"): i.get("href") for i in opf.iter(OPF + "item")}
        for destino in items.values():
            self.assertIn("EPUB/" + destino, nombres)
        for referencia in opf.iter(OPF + "itemref"):
            self.assertIn(referencia.get("idref"), items)
        nav = ET.fromstring(libro.read("EPUB/nav.xhtml"))
        enlaces = [a.get("href") for a in nav.iter(XHTML + "a")]
        self.assertEqual(len(enlaces), 1 + web_extras.DIAS_EPUB)
        for enlace in enlaces:
            self.assertIn("EPUB/" + enlace, nombres)


class TestArchivosYDatos(Base):
    def test_regenerar_sustituye_y_no_deja_temporales(self):
        # La carpeta se reutiliza entre ediciones: no puede quedar lo viejo.
        self.generar(radar(noticia(1, titulo="Edición vieja")))
        rutas = self.generar(radar(noticia(2, titulo="Edición nueva")))
        self.assertNotIn("Edición vieja", self.leer("index.html"))
        self.assertIn("Edición nueva", self.leer("index.html"))
        self.assertEqual(sorted(os.listdir(self.carpeta)),
                         sorted(os.path.basename(r) for r in rutas))

    def test_no_modifica_el_radar_ni_el_historial(self):
        # El historial se guarda en disco: la web solo puede leerlo.
        datos, registro = radar(noticia(1)), historial(entrada(1), entrada(2))
        antes = json.dumps([datos, registro])
        self.generar(datos, [seccion()], registro)
        self.assertEqual(json.dumps([datos, registro]), antes)

    def test_datos_json_conserva_lo_importante(self):
        original = noticia(1, seguido=True)
        self.generar(radar(original), [seccion(texto="1 &lt; 2 <b>sí</b>")])
        datos = json.loads(self.leer("datos.json"))
        copia = datos["categorias"][0]["noticias"][0]
        for campo in ("titulo", "enlace", "fuente", "fecha", "seguido"):
            self.assertEqual(copia[campo], original[campo])
        self.assertEqual(datos["secciones"][0]["texto_plano"], "1 < 2 sí")


if __name__ == "__main__":
    unittest.main()
