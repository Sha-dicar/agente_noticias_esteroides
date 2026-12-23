"""Auditoría de formato_telegram.py: límites, HTML y reparto de noticias.

Completa test_formato_telegram.py. Sin red y sin enviar nada: solo se
comprueba el contenido de los mensajes que se construirían.
"""

import random
import re
import unittest
from html.parser import HTMLParser

import formato_telegram
import telegram_texto


# Con titulares así un recorte mal hecho partiría una entidad o un emoji.
HOSTIL = '<b>R&D</b> "x" &lt; 👩‍🚀🇪🇸 </a>'


def noticia(numero=1, **cambios):
    datos = {
        "titulo": f"Titular {numero}",
        "enlace": f"https://n.example/{numero}",
        "fuente": "Medio",
        "categoria": "cat",
        "fecha": 1000,
        "descripcion": "",
        "imagen": None,
    }
    datos.update(cambios)
    return datos


def foto(numero):
    return f"https://i.example/{numero}.jpg"


def formatear(*categorias, max_descripcion=400, max_imagenes=None,
              hace_cuanto=lambda fecha: "hace 1 h"):
    """Mensajes para listas de noticias (una lista por categoría)."""
    radar = {
        "categorias": [{"id": f"c{i}", "titulo": f"Cat & {i}", "noticias": lista}
                       for i, lista in enumerate(categorias)],
        "resumen": {"fuentes_consultadas": 3, "con_error": 1},
    }
    return formato_telegram.formatear_radar(
        radar, max_descripcion, hace_cuanto, max_imagenes)


class LectorEstricto(HTMLParser):
    """Falla con lo que Telegram rechazaría: etiquetas raras o sin cerrar."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pila = []
        self.errores = []

    def handle_starttag(self, etiqueta, atributos):
        # Telegram admite citas plegables, pero no unas dentro de otras.
        plegable = (etiqueta == "blockquote" and atributos == [("expandable", None)]
                    and "blockquote" not in self.pila)
        if etiqueta not in ("a", "b", "i") and not plegable:
            self.errores.append(f"<{etiqueta}>")
        self.pila.append(etiqueta)

    def handle_endtag(self, etiqueta):
        if not self.pila or self.pila.pop() != etiqueta:
            self.errores.append(f"</{etiqueta}>")


def errores_html(texto):
    lector = LectorEstricto()
    lector.feed(texto)
    lector.close()
    # Un "&" que no empieza una entidad completa es una entidad partida.
    sueltos = re.findall(r"&(?!(?:amp|lt|gt|quot|#x27);)", texto)
    return lector.errores + lector.pila + sueltos


class Base(unittest.TestCase):
    def comprobar(self, mensajes, noticias):
        """Reglas que debe cumplir cualquier envío."""
        for mensaje in mensajes:
            texto = mensaje["texto"]
            self.assertEqual(errores_html(texto), [], texto[:200])
            self.assertLessEqual(telegram_texto.longitud_visible_html(texto), 4096)
            if mensaje["tipo"] == "foto":
                pie = mensaje["caption"]
                self.assertEqual(errores_html(pie), [], pie[:200])
                self.assertLessEqual(telegram_texto.longitud_visible_html(pie), 1024)
            # Python no parte un emoji en dos, pero un recorte por unidades
            # UTF-16 mal hecho sí dejaría la mitad: eso no se puede enviar.
            texto.encode("utf-8")
        # Cada noticia va en un único mensaje obligatorio: ni se pierde ni se
        # duplica (con eso se decide qué se apunta en el historial).
        obligatorias = [id(n) for m in mensajes if m["obligatoria"]
                        for n in m["noticias"]]
        self.assertCountEqual(obligatorias, [id(n) for n in noticias])


class TestReparto(Base):
    def test_combinaciones_al_azar_no_pierden_ni_duplican(self):
        # Semilla fija: los casos son variados pero siempre los mismos.
        azar = random.Random(20261223)
        for caso in range(150):
            categorias, total = [], 0
            for _ in range(azar.randint(0, 3)):
                lista = []
                for _ in range(azar.randint(0, 12)):
                    total += 1
                    lista.append(noticia(
                        total,
                        titulo=f"{total} " + HOSTIL * azar.choice([0, 1, 5, 60]),
                        descripcion=HOSTIL * azar.choice([0, 1, 20, 300]),
                        imagen=azar.choice([None, foto(total)]),
                        seguido=azar.random() < 0.3,
                        enlace=azar.choice(["https://n.example/?a=1&b=\"2\"",
                                            "(sin enlace)", None]),
                    ))
                categorias.append(lista)
            with self.subTest(caso=caso):
                mensajes = formatear(
                    *categorias, max_descripcion=azar.choice([0, 50, 400, 5000]),
                    max_imagenes=azar.choice([None, 0, 1, 3]))
                self.comprobar(mensajes, [n for c in categorias for n in c])

    def test_muchas_noticias_se_paginan_en_orden(self):
        noticias = [noticia(n, descripcion="palabra " * 45) for n in range(1, 41)]
        mensajes = formatear(noticias)
        self.comprobar(mensajes, noticias)
        textos = [m for m in mensajes if m["tipo"] == "texto"]
        self.assertGreater(len(textos), 1)
        for numero, mensaje in enumerate(textos, start=1):
            self.assertIn(f"</b> ({numero}/{len(textos)})", mensaje["texto"])
        self.assertEqual([n for m in textos for n in m["noticias"]], noticias)
        # La numeración sigue de un mensaje a otro.
        self.assertIn("\n40. ", textos[-1]["texto"])

    def test_cada_categoria_va_en_su_mensaje(self):
        uno, dos = [noticia(1)], [noticia(2)]
        mensajes = formatear(uno, [], dos)
        self.assertEqual([m["categoria"] for m in mensajes], ["c0", "c2", None])
        self.assertIn("Categorías sin novedades: Cat &amp; 1.", mensajes[-1]["texto"])

    def test_radar_sin_categorias(self):
        mensajes = formatear()
        self.assertEqual([m["tipo"] for m in mensajes], ["resumen"])
        self.assertEqual(errores_html(mensajes[0]["texto"]), [])


class TestLimites(Base):
    def test_todos_los_largos_alrededor_del_limite(self):
        # Con y sin foto, justo por debajo y por encima de 1024 y de 4096.
        for limite in (1024, 4096):
            for largo in range(limite - 70, limite + 10):
                for imagen in (None, foto(1)):
                    una = noticia(1, descripcion="&" * largo, imagen=imagen)
                    with self.subTest(largo=largo, imagen=imagen):
                        self.comprobar(formatear([una], max_descripcion=9999), [una])

    def test_titulo_de_emojis_sin_espacios(self):
        for largo in (505, 511, 512, 2030, 2048, 5000):
            una = noticia(1, titulo="😀" * largo, imagen=foto(1), seguido=True)
            with self.subTest(largo=largo):
                mensajes = formatear([una])
                self.comprobar(mensajes, [una])
                self.assertIn("😀", mensajes[-2]["texto"])

    def test_entidades_que_ya_venian_en_el_texto(self):
        # "&amp;lt;" debe verse como "&lt;", no convertirse en "<".
        mensaje = formatear([noticia(1, titulo="Usa &lt;b&gt; en HTML")])[0]
        self.assertIn("Usa &amp;lt;b&amp;gt; en HTML", mensaje["texto"])


class TestDatosRaros(Base):
    def test_campos_vacios_o_ausentes(self):
        raras = [{}, {"titulo": None, "enlace": 5, "fuente": None, "fecha": None,
                      "descripcion": None, "imagen": 7}]
        mensajes = formatear(raras)
        self.comprobar(mensajes, raras)
        self.assertEqual(mensajes[0]["texto"].count("(sin título)"), 2)
        self.assertEqual(mensajes[0]["texto"].count("sin fecha"), 2)
        self.assertNotIn("None", mensajes[0]["texto"])

    def test_fecha_que_hace_cuanto_no_entiende(self):
        def falla(fecha):
            raise ValueError("fecha imposible")

        mensaje = formatear([noticia(1)], hace_cuanto=falla)[0]
        self.assertIn("Medio · sin fecha", mensaje["texto"])

    def test_enlaces_peligrosos_no_se_enlazan(self):
        for malo in ("javascript:alert(1)", "data:text/html,x", "//n.example",
                     "https://", "https://n.example/a b", "https://n.example:x/",
                     "https://n.example/\x01", "https:\\\\n.example", "http://[::1"):
            with self.subTest(enlace=malo):
                mensaje = formatear([noticia(1, enlace=malo)])[0]
                self.assertNotIn("<a ", mensaje["texto"])
                self.assertIn("Titular 1", mensaje["texto"])


if __name__ == "__main__":
    unittest.main()
