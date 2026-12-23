"""Pruebas de la portada de Telegram (índice con enlaces y botones), sin red."""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from html.parser import HTMLParser
from unittest import mock

import formato_telegram
import noticias
import portada_telegram
import telegram_envio
import telegram_texto

DIA = date(2026, 12, 23)
CREDENCIALES = {"TELEGRAM_BOT_TOKEN": "falso", "TELEGRAM_CHAT_ID": "-1001234"}


def noticia(titulo="Titular", **extra):
    return {"titulo": titulo, "enlace": "https://x.es/a", "fuente": "Medio",
            "fecha": None, "descripcion": "", "imagen": None, **extra}


def radar(*categorias):
    return {"categorias": [{"id": i, "titulo": t, "noticias": n} for i, t, n in categorias],
            "resumen": {"fuentes_consultadas": 1, "con_error": 0}}


class Equilibrio(HTMLParser):
    """Comprueba que cada etiqueta se cierra."""

    def __init__(self, texto):
        super().__init__()
        self.abiertas = []
        self.feed(texto)

    def handle_starttag(self, tag, attrs):
        self.abiertas.append(tag)

    def handle_endtag(self, tag):
        assert self.abiertas.pop() == tag


class TestTexto(unittest.TestCase):
    def test_indice_con_solo_las_categorias_que_traen_algo(self):
        texto = portada_telegram.texto(
            radar(("futbol", "Fútbol", [noticia(), noticia()]), ("nba", "NBA", [])),
            [{"categoria": "secciones"}], "noche", DIA)
        self.assertIn("🌙 Boletín de la noche", texto)
        self.assertIn("miércoles 23 de diciembre · 2 noticias", texto)
        self.assertIn("▸ Fútbol · 2", texto)
        self.assertIn("🧩 Secciones y juegos", texto)
        self.assertNotIn("NBA", texto)
        self.assertNotIn("Tendencias", texto)
        self.assertNotIn("De los tuyos", texto)

    def test_seguidas_como_mucho_tres(self):
        seguidas = [noticia(f"T{i}", seguido=True) for i in range(5)]
        texto = portada_telegram.texto(radar(("nba", "NBA", seguidas)), [], "tarde", DIA)
        self.assertEqual(texto.count("• "), 3)
        self.assertIn("…y 2 más", texto)

    def test_escapa_titulares_y_categorias(self):
        texto = portada_telegram.texto(
            radar(("a", "A&B <x>", [noticia('<b>"hola"</b>', seguido=True, enlace="javascript:1")])),
            [], "manana", DIA, {"a": "https://t.me/c/1/2"})
        self.assertIn('<a href="https://t.me/c/1/2">A&amp;B &lt;x&gt;</a> · 1', texto)
        self.assertNotIn("javascript", texto)
        self.assertEqual(Equilibrio(texto).abiertas, [])

    def test_sin_noticias_ni_extras(self):
        texto = portada_telegram.texto(radar(), [], "manana", DIA)
        self.assertIn("0 noticias", texto)
        self.assertNotIn("En esta edición", texto)

    def test_cabe_en_telegram_con_muchas_categorias(self):
        enorme = radar(*((f"c{i}", "Categoría " * 5, [noticia("x" * 900, seguido=True)] * 9)
                         for i in range(20)))
        texto = portada_telegram.texto(enorme, [], "noche", DIA)
        self.assertLess(telegram_texto.longitud_visible_html(texto), telegram_texto.LIMITE_TEXTO)


class TestOpcionesYEnlaces(unittest.TestCase):
    def test_solo_se_activa_a_proposito(self):
        for datos in ({}, None, {"portada": "si"}, {"portada": {}}, {"portada": {"activa": "true"}}):
            with self.subTest(datos=datos):
                self.assertIsNone(portada_telegram.opciones(datos))
        self.assertEqual(portada_telegram.opciones({"portada": {"activa": True, "web": "ftp://x"}}),
                         {"web": None})

    def test_config_del_proyecto(self):
        with open(os.path.join(os.path.dirname(__file__), "config.json"), encoding="utf-8") as archivo:
            opciones = portada_telegram.opciones(json.load(archivo))
        self.assertTrue(opciones["web"].startswith("https://"))

    def test_botones(self):
        self.assertIsNone(portada_telegram.botones(None))
        fila, = portada_telegram.botones("https://a.b/c/")["inline_keyboard"]
        self.assertEqual([b["url"] for b in fila],
                         ["https://a.b/c/index.html", "https://a.b/c/juego.html"])

    def test_enlaces_segun_el_tipo_de_chat(self):
        resultados = [
            {"categoria": None, "message_id": 1, "ok": True},
            {"categoria": "a", "message_id": 2, "ok": False},
            {"categoria": "a", "message_id": 3, "ok": True},
            {"categoria": "a", "message_id": 4, "ok": True},
            {"categoria": "b", "message_id": None, "ok": True},
        ]
        funcion = portada_telegram.enlaces_a_mensajes
        self.assertEqual(funcion("-100987", resultados), {"a": "https://t.me/c/987/3"})
        self.assertEqual(funcion("@mi_canal", resultados), {"a": "https://t.me/mi_canal/3"})
        for privado in ("12345", "-55", None, "", "@", "-100x", "@a/b"):
            with self.subTest(chat=privado):
                self.assertEqual(funcion(privado, resultados), {})


class TestEnvio(unittest.TestCase):
    """main() completo con un Telegram falso que apunta las peticiones."""

    def ejecutar(self, *opciones, portada=True, falla_edicion=False, chat="-1001234"):
        peticiones = []

        def peticion(metodo, datos, credenciales, timeout=15):
            peticiones.append((metodo, datos))
            if metodo == "editMessageText" and falla_edicion:
                raise telegram_envio.ErrorTelegram("HTTP 400")
            return {"message_id": 100 + len(peticiones)}

        config = {"categorias": {"a": {"titulo": "Cat A", "fuentes": []}}}
        if portada:
            config["portada"] = {"activa": True, "web": "https://a.b/c/"}
        salida = io.StringIO()
        datos = radar(("a", "Cat A", [noticia("Uno"), noticia("Dos", imagen="https://x.es/f.jpg")]))
        datos.update(avisos=[], dormidas=[])
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "config.json")
            with open(ruta, "w", encoding="utf-8") as archivo:
                json.dump(config, archivo)
            with mock.patch.object(sys, "argv", ["noticias.py", "--sin-historial", "--no-guardar",
                                                 "--config", ruta, "--momento", "tarde", *opciones]), \
                 mock.patch("noticias.validar_config", return_value=config["categorias"]), \
                 mock.patch("noticias.construir_radar", return_value=datos), \
                 mock.patch("noticias.telegram_envio.leer_credenciales",
                            return_value=dict(CREDENCIALES, TELEGRAM_CHAT_ID=chat)), \
                 mock.patch("telegram_envio._peticion", side_effect=peticion), \
                 mock.patch("telegram_envio.time.sleep"), redirect_stdout(salida):
                codigo = noticias.main()
        return codigo, salida.getvalue(), peticiones

    def test_va_la_primera_suena_y_luego_se_enlaza(self):
        codigo, salida, peticiones = self.ejecutar("--telegram")
        self.assertEqual(codigo, 0)
        metodo, primera = peticiones[0]
        self.assertEqual(metodo, "sendMessage")
        self.assertIn("Boletín de la tarde", primera["text"])
        self.assertFalse(primera["disable_notification"])
        self.assertTrue(all(d["disable_notification"] for m, d in peticiones[1:-1]))
        metodo, edicion = peticiones[-1]
        self.assertEqual((metodo, edicion["message_id"]), ("editMessageText", 101))
        # La primera noticia de la categoría es el segundo mensaje.
        self.assertIn('<a href="https://t.me/c/1234/102">Cat A</a> · 2', edicion["text"])
        self.assertEqual(edicion["reply_markup"], primera["reply_markup"])
        self.assertIn("Portada enlazada", salida)
        # turnos.py necesita esta línea, y antes que las de cada mensaje.
        lineas = salida.splitlines()
        self.assertLess(lineas.index("Empieza el envío"), lineas.index("Mensaje 1/4 enviado"))
        # El identificador del canal es un secreto: no se escribe en el registro.
        self.assertNotIn("1234", salida)

    def test_si_falla_la_edicion_solo_avisa(self):
        codigo, salida, _ = self.ejecutar("--telegram", falla_edicion=True)
        self.assertEqual(codigo, 0)
        self.assertIn("no se pudo enlazar la portada", salida)

    def test_en_un_chat_privado_no_se_edita(self):
        _, _, peticiones = self.ejecutar("--telegram", chat="555")
        self.assertNotIn("editMessageText", [m for m, _ in peticiones])

    def test_sin_activar_no_cambia_nada(self):
        _, _, peticiones = self.ejecutar("--telegram", portada=False)
        self.assertNotIn("Boletín", peticiones[0][1].get("text", ""))
        self.assertNotIn("editMessageText", [m for m, _ in peticiones])

    def test_se_ve_en_la_simulacion(self):
        codigo, salida, peticiones = self.ejecutar("--telegram-simular")
        self.assertEqual((codigo, peticiones), (0, []))
        self.assertIn("Mensaje 1/4 (portada", salida)


class TestDescripcionPlegable(unittest.TestCase):
    def test_solo_se_pliega_si_es_larga(self):
        def bloque(descripcion):
            return formato_telegram._bloque_noticia(noticia(descripcion=descripcion), None, 400, str)
        self.assertNotIn("blockquote", bloque("a" * 200))
        largo = bloque("palabra & " * 30)
        self.assertIn("<blockquote expandable>palabra &amp;", largo)
        self.assertTrue(largo.endswith("</blockquote>"))


if __name__ == "__main__":
    unittest.main()
