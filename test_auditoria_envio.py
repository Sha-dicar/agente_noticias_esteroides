"""Casos normales y límite del envío a Telegram, el historial y la caché.

Ninguna prueba abre una conexión: se sustituye urlopen o la función de envío.
"""

import io
import json
import os
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from unittest import mock

import cache_feeds
import historial
import telegram_envio

CREDENCIALES = {"TELEGRAM_BOT_TOKEN": "TOKEN-FALSO", "TELEGRAM_CHAT_ID": "123"}


def respuesta(datos):
    """Imita lo que devuelve urlopen con un JSON de Telegram."""
    falsa = mock.MagicMock()
    falsa.__enter__.return_value.read.return_value = json.dumps(datos).encode()
    return falsa


def datos_enviados(urlopen, llamada=0):
    return json.loads(urlopen.call_args_list[llamada].args[0].data)


class TestQuiz(unittest.TestCase):
    def enviar(self, **extra):
        with mock.patch("urllib.request.urlopen",
                        return_value=respuesta({"ok": True, "result": {}})) as urlopen:
            telegram_envio.enviar_encuesta("¿Cuál?", ["a", "b"], CREDENCIALES, **extra)
        return datos_enviados(urlopen)

    def test_usa_el_parametro_vigente_de_la_api(self):
        # Bot API 9.6 (3-4-2026) sustituyó correct_option_id por la lista
        # correct_option_ids: https://core.telegram.org/bots/api-changelog
        datos = self.enviar(correcta=1)
        self.assertEqual(datos["type"], "quiz")
        self.assertEqual(datos["correct_option_ids"], [1])
        self.assertNotIn("correct_option_id", datos)

    def test_la_primera_opcion_tambien_puede_ser_la_correcta(self):
        # El 0 es "falso" en Python: no debe confundirse con "sin respuesta".
        self.assertEqual(self.enviar(correcta=0)["correct_option_ids"], [0])

    def test_encuesta_normal_no_es_quiz(self):
        datos = self.enviar()
        self.assertNotIn("type", datos)
        self.assertNotIn("correct_option_ids", datos)

    def test_limites_exactos(self):
        with mock.patch("urllib.request.urlopen",
                        return_value=respuesta({"ok": True, "result": {}})) as urlopen:
            telegram_envio.enviar_encuesta("p" * 300, ["o" * 100] * 10, CREDENCIALES,
                                           correcta=9, explicacion="e" * 200)
            self.assertEqual(urlopen.call_count, 1)
            malas = [
                ("p" * 301, ["a", "b"], {}),
                ("p", ["a"], {}),
                ("p", ["a"] * 11, {}),
                ("p", ["o" * 101, "b"], {}),
                ("p", ["", "b"], {}),
                ("p", ["a", "b"], {"correcta": 2}),
                ("p", ["a", "b"], {"correcta": -1}),
                ("p", ["a", "b"], {"correcta": 0, "explicacion": "e" * 201}),
                # Cada emoji ocupa 2 unidades UTF-16: 151 ya son 302.
                ("😀" * 151, ["a", "b"], {}),
            ]
            for pregunta, opciones, extra in malas:
                with self.subTest(pregunta=pregunta[:5], opciones=len(opciones), **extra):
                    with self.assertRaises(telegram_envio.ErrorTelegram):
                        telegram_envio.enviar_encuesta(
                            pregunta, opciones, CREDENCIALES, **extra)
            self.assertEqual(urlopen.call_count, 1)


class TestFotoDeSeccion(unittest.TestCase):
    """Las fotos opcionales no son todas iguales: algunas llevan el único texto."""

    def enviar(self, mensajes, error="HTTP 400: wrong file identifier"):
        with mock.patch.object(telegram_envio, "enviar_foto",
                               side_effect=telegram_envio.ErrorTelegram(error)), \
             mock.patch.object(telegram_envio, "enviar_mensaje") as texto, \
             mock.patch.object(telegram_envio.time, "sleep"):
            return telegram_envio.enviar_mensajes(mensajes, CREDENCIALES), texto

    def mensajes(self, cuerpo):
        import motor_secciones
        return motor_secciones.a_mensajes([{
            "id": "x", "titulo": "Foto", "texto": cuerpo,
            "imagen": "https://ejemplo.com/a.jpg", "encuestas": [], "segundos": 0,
        }])

    def test_si_falla_la_imagen_el_texto_corto_llega_igual(self):
        # El texto solo iba en el pie de foto: sin este plan B se perdía entero.
        resultados, texto = self.enviar(self.mensajes("cuerpo corto"))
        texto.assert_called_once()
        self.assertIn("cuerpo corto", texto.call_args.args[0])
        self.assertTrue(resultados[0]["ok"])
        self.assertEqual(resultados[0]["metodo"], "fallback_texto")

    def test_si_el_texto_largo_va_aparte_no_se_repite(self):
        _, texto = self.enviar(self.mensajes("palabra " * 200))
        texto.assert_called_once()

    def test_con_un_429_no_se_insiste(self):
        resultados, texto = self.enviar(
            self.mensajes("corto"), "Error de Telegram 429: demasiadas peticiones.")
        texto.assert_not_called()
        self.assertFalse(resultados[0]["ok"])

    def test_sigue_sin_ser_obligatoria(self):
        # Una sección nunca debe hacer fallar el código de salida del boletín.
        resultados, _ = self.enviar(self.mensajes("corto"))
        self.assertFalse(resultados[0]["obligatoria"])


class TestErroresDeRed(unittest.TestCase):
    def test_ningun_fallo_muestra_el_token(self):
        fallos = [
            ValueError("https://api.telegram.org/botTOKEN-FALSO/x"),
            ConnectionResetError("TOKEN-FALSO"),
            urllib.error.URLError("TOKEN-FALSO"),
            urllib.error.HTTPError("https://x/botTOKEN-FALSO", 502, "TOKEN-FALSO", {},
                                   io.BytesIO(b"<html>Bad gateway</html>")),
            urllib.error.HTTPError("u", 400, "m", {}, io.BytesIO(
                b'{"description": "bad TOKEN-FALSO"}')),
        ]
        for fallo in fallos:
            with self.subTest(type(fallo).__name__), \
                 mock.patch("urllib.request.urlopen", side_effect=fallo):
                with self.assertRaises(telegram_envio.ErrorTelegram) as contexto:
                    telegram_envio.enviar_mensaje("hola", CREDENCIALES)
                self.assertNotIn("TOKEN-FALSO", str(contexto.exception))

    def test_respuestas_que_no_son_un_objeto_json(self):
        for cuerpo in (b"", b"no json", b"\xff\xfe", b"[]", b"null", b"3"):
            falsa = mock.MagicMock()
            falsa.__enter__.return_value.read.return_value = cuerpo
            with self.subTest(cuerpo), \
                 mock.patch("urllib.request.urlopen", return_value=falsa):
                with self.assertRaises(telegram_envio.ErrorTelegram):
                    telegram_envio.enviar_mensaje("hola", CREDENCIALES)

    def test_lista_vacia_no_envia_ni_espera(self):
        with mock.patch.object(telegram_envio.time, "sleep") as dormir:
            self.assertEqual(telegram_envio.enviar_mensajes([], CREDENCIALES), [])
        dormir.assert_not_called()

    def test_un_error_inesperado_no_corta_los_mensajes_siguientes(self):
        with mock.patch.object(telegram_envio, "enviar_mensaje",
                               side_effect=[RuntimeError("x"), {}]), \
             mock.patch.object(telegram_envio.time, "sleep"):
            resultados = telegram_envio.enviar_mensajes(
                [{"texto": "a"}, {"texto": "b"}], CREDENCIALES)
        self.assertEqual([r["ok"] for r in resultados], [False, True])


class TestCredenciales(unittest.TestCase):
    def leer(self, contenido):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "falso.txt")
            with open(ruta, "wb") as archivo:
                archivo.write(contenido)
            with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "",
                                              "TELEGRAM_CHAT_ID": ""}):
                return telegram_envio.leer_credenciales(ruta)

    def test_archivo_normal_con_crlf(self):
        datos = self.leer(b"TELEGRAM_BOT_TOKEN=a=b\r\nTELEGRAM_CHAT_ID=-100\r\n")
        # El valor puede contener "=": solo se corta por el primero.
        self.assertEqual(datos, {"TELEGRAM_BOT_TOKEN": "a=b", "TELEGRAM_CHAT_ID": "-100"})

    def test_archivo_utf16_da_un_error_controlado(self):
        # Windows PowerShell 5.1 guarda en UTF-16 al usar ">": debe explicarse
        # con un ErrorTelegram y no terminar con un error de Python.
        contenido = "TELEGRAM_BOT_TOKEN=abc\nTELEGRAM_CHAT_ID=1\n".encode("utf-16")
        with self.assertRaises(telegram_envio.ErrorTelegram) as contexto:
            self.leer(contenido)
        self.assertNotIn("abc", str(contexto.exception))


class TestNoticiasEntregadas(unittest.TestCase):
    def test_noticia_repartida_en_dos_mensajes_necesita_los_dos(self):
        a, b = {"titulo": "a"}, {"titulo": "b"}
        mensajes = [{"noticias": [a, b]}, {"noticias": [b]}]
        casos = [((True, True), [a, b]), ((True, False), [a]), ((False, True), [])]
        for oks, esperado in casos:
            with self.subTest(oks):
                self.assertEqual(telegram_envio.noticias_entregadas(
                    mensajes, [{"ok": ok} for ok in oks]), esperado)


class TestHistorialYCache(unittest.TestCase):
    def test_ida_y_vuelta_con_caracteres_dificiles(self):
        noticia = {"titulo": 'Año "ñ" \u2028 <b> 😀\nfin', "enlace": "https://e.com/a",
                   "fuente": "F", "categoria": "c"}
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "historial")
            registro = historial.nuevo()
            historial.registrar(registro, noticia)
            self.assertTrue(historial.guardar(registro, ruta))
            leido = historial.cargar(ruta)
        self.assertEqual(leido["noticias"][0]["titulo"], noticia["titulo"])
        self.assertTrue(historial.esta_vista(noticia, leido, historial.crear_indice(leido)))

    def test_cache_corrupta_de_cualquier_forma_se_ignora(self):
        # La caché solo ahorra descargas: nunca debe impedir el boletín.
        casos = [b"", b"{", b"[]", b"null", b'{"feeds": []}', b"\xff\xfe\x00",
                 b'{"feeds": {"u": 3, "v": {"etag": "x"}}}', b"[" * 200000]
        for contenido in casos:
            with self.subTest(contenido[:20]), tempfile.TemporaryDirectory() as carpeta:
                ruta = os.path.join(carpeta, "c.json")
                with open(ruta, "wb") as archivo:
                    archivo.write(contenido)
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(cache_feeds.cargar(ruta), cache_feeds.nueva())

    def test_cache_no_mezcla_etag_viejo_con_fecha_nueva(self):
        # Son la pareja de UNA respuesta. Un ETag viejo tiene prioridad sobre la
        # fecha en el servidor y haría que el feed nunca diera 304.
        cache = cache_feeds.nueva()
        cache_feeds.actualizar(cache, "u", etag="viejo", last_modified="lunes")
        cache_feeds.actualizar(cache, "u", last_modified="martes")
        self.assertEqual(cache_feeds.obtener(cache, "u"), (None, "martes"))

    def test_cache_con_304_conserva_la_cabecera_que_no_se_repite(self):
        # Un 304 puede traer solo una de las dos: el contenido es el mismo.
        cache = cache_feeds.nueva()
        cache_feeds.actualizar(cache, "u", etag="e", last_modified="lunes")
        cache_feeds.actualizar(cache, "u", etag="e", sin_cambios=True)
        self.assertEqual(cache_feeds.obtener(cache, "u"), ("e", "lunes"))

    def test_cache_actualizar_y_eliminar(self):
        cache = cache_feeds.nueva()
        self.assertFalse(cache_feeds.actualizar(cache, "u"))
        self.assertTrue(cache_feeds.actualizar(cache, "u", etag="1"))
        self.assertFalse(cache_feeds.actualizar(cache, "u", etag="1"))
        self.assertTrue(cache_feeds.eliminar(cache, "u"))
        self.assertFalse(cache_feeds.eliminar(cache, "u"))
        self.assertEqual(cache_feeds.obtener(cache, "u"), (None, None))
        self.assertEqual(cache_feeds.obtener(None, "u"), (None, None))

    def test_cache_limite_de_90_dias(self):
        ahora = datetime(2026, 12, 23, tzinfo=timezone.utc)
        cache = cache_feeds.nueva()
        for nombre, dias in (("justo", 90), ("pasado", 91)):
            cache_feeds.actualizar(cache, nombre, etag="1", ahora=ahora - timedelta(days=dias))
        cache["feeds"]["sin_fecha"] = {"etag": "1"}
        cache["feeds"]["rara"] = 5
        cache_feeds.purgar(cache, ahora=ahora)
        self.assertEqual(list(cache["feeds"]), ["justo"])

    def test_cache_que_no_se_puede_guardar_devuelve_false(self):
        with tempfile.TemporaryDirectory() as carpeta, redirect_stdout(io.StringIO()):
            ruta = os.path.join(carpeta, "c.json")
            with mock.patch("os.replace", side_effect=OSError("disco lleno")):
                self.assertFalse(cache_feeds.guardar(cache_feeds.nueva(), ruta))
            self.assertEqual(os.listdir(carpeta), [])  # sin restos temporales


if __name__ == "__main__":
    unittest.main()
