"""Pruebas de telegram_envio con respuestas falsas y sin red real."""

import io
import json
import os
import tempfile
import unittest
import urllib.error
from unittest import mock

import telegram_envio


TOKEN = "123456:TOKEN-SECRETO-DE-PRUEBA"
CREDENCIALES = {
    "TELEGRAM_BOT_TOKEN": TOKEN,
    "TELEGRAM_CHAT_ID": "42",
}


class RespuestaFalsa:
    """Respuesta mínima compatible con el uso de urlopen como contexto."""

    def __init__(self, datos):
        self._datos = json.dumps(datos).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *argumentos):
        return False

    def read(self):
        return self._datos


class TestCredenciales(unittest.TestCase):
    def test_lee_credenciales_con_bom_y_comentarios(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "sintetico.env")
            with open(ruta, "w", encoding="utf-8-sig") as archivo:
                archivo.write(
                    "# comentario\n"
                    "\n"
                    f"TELEGRAM_BOT_TOKEN={TOKEN}\n"
                    "  TELEGRAM_CHAT_ID = 42  \n"
                )
            credenciales = telegram_envio.leer_credenciales(ruta)

        self.assertEqual(credenciales["TELEGRAM_BOT_TOKEN"], TOKEN)
        self.assertEqual(credenciales["TELEGRAM_CHAT_ID"], "42")

    def test_credenciales_incompletas(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "sintetico.env")
            with open(ruta, "w", encoding="utf-8-sig") as archivo:
                archivo.write(f"TELEGRAM_BOT_TOKEN={TOKEN}\n")

            with self.assertRaises(
                telegram_envio.ErrorTelegram
            ) as contexto:
                telegram_envio.leer_credenciales(ruta)

        mensaje = str(contexto.exception)
        self.assertIn("TELEGRAM_CHAT_ID", mensaje)
        self.assertNotIn(TOKEN, mensaje)


class TestEnvio(unittest.TestCase):
    def setUp(self):
        # Cualquier intento de conexión real hace fallar la prueba.
        parche = mock.patch(
            "socket.create_connection",
            side_effect=AssertionError("Se intentó abrir una conexión real."),
        )
        self.conectar = parche.start()
        self.addCleanup(parche.stop)

    def test_respuesta_ok(self):
        with mock.patch(
            "telegram_envio.urllib.request.urlopen"
        ) as abrir:
            abrir.return_value = RespuestaFalsa(
                {"ok": True, "result": {"message_id": 7}}
            )
            resultado = telegram_envio.enviar_mensaje(
                "Hola", CREDENCIALES
            )

        self.assertEqual(resultado, {"message_id": 7})
        peticion = abrir.call_args.args[0]
        datos = json.loads(peticion.data.decode("utf-8"))
        self.assertEqual(datos["chat_id"], "42")
        self.assertEqual(datos["text"], "Hola")
        self.assertEqual(datos["parse_mode"], "HTML")
        self.assertEqual(
            datos["link_preview_options"], {"is_disabled": True}
        )

    def test_respuesta_ok_false(self):
        with mock.patch(
            "telegram_envio.urllib.request.urlopen"
        ) as abrir:
            abrir.return_value = RespuestaFalsa(
                {
                    "ok": False,
                    "error_code": 403,
                    "description": "Forbidden: bot was blocked",
                }
            )
            with self.assertRaises(
                telegram_envio.ErrorTelegram
            ) as contexto:
                telegram_envio.enviar_mensaje("Hola", CREDENCIALES)

        mensaje = str(contexto.exception)
        self.assertIn("403", mensaje)
        self.assertIn("bot was blocked", mensaje)

    def test_http_4xx(self):
        error_http = urllib.error.HTTPError(
            f"https://api.telegram.org/bot{TOKEN}/sendMessage",
            400,
            "Bad Request",
            None,
            io.BytesIO(
                json.dumps(
                    {
                        "ok": False,
                        "error_code": 400,
                        "description": "Bad Request: chat not found",
                    }
                ).encode("utf-8")
            ),
        )

        with mock.patch(
            "telegram_envio.urllib.request.urlopen"
        ) as abrir:
            abrir.side_effect = error_http
            with self.assertRaises(
                telegram_envio.ErrorTelegram
            ) as contexto:
                telegram_envio.enviar_mensaje("Hola", CREDENCIALES)

        mensaje = str(contexto.exception)
        self.assertIn("HTTP 400", mensaje)
        self.assertIn("chat not found", mensaje)
        self.assertNotIn(TOKEN, mensaje)

    def test_timeout(self):
        with mock.patch(
            "telegram_envio.urllib.request.urlopen"
        ) as abrir:
            abrir.side_effect = TimeoutError()
            with self.assertRaises(
                telegram_envio.ErrorTelegram
            ) as contexto:
                telegram_envio.enviar_mensaje("Hola", CREDENCIALES)

        self.assertIn("Timeout", str(contexto.exception))

    def test_urlerror_con_timeout(self):
        with mock.patch(
            "telegram_envio.urllib.request.urlopen"
        ) as abrir:
            abrir.side_effect = urllib.error.URLError(TimeoutError())
            with self.assertRaises(
                telegram_envio.ErrorTelegram
            ) as contexto:
                telegram_envio.enviar_mensaje("Hola", CREDENCIALES)

        self.assertIn("Timeout", str(contexto.exception))

    def test_texto_vacio(self):
        with mock.patch(
            "telegram_envio.urllib.request.urlopen"
        ) as abrir:
            with self.assertRaises(telegram_envio.ErrorTelegram):
                telegram_envio.enviar_mensaje("", CREDENCIALES)
        abrir.assert_not_called()

    def test_texto_demasiado_largo(self):
        with mock.patch(
            "telegram_envio.urllib.request.urlopen"
        ) as abrir:
            with self.assertRaises(telegram_envio.ErrorTelegram):
                telegram_envio.enviar_mensaje(
                    "x" * (telegram_envio.LIMITE_TEXTO + 1),
                    CREDENCIALES,
                )
        abrir.assert_not_called()

    def test_el_token_no_aparece_en_los_errores(self):
        with mock.patch(
            "telegram_envio.urllib.request.urlopen"
        ) as abrir:
            abrir.return_value = RespuestaFalsa(
                {
                    "ok": False,
                    "error_code": 401,
                    "description": f"Unauthorized {TOKEN}",
                }
            )
            with self.assertRaises(
                telegram_envio.ErrorTelegram
            ) as contexto:
                telegram_envio.enviar_mensaje("Hola", CREDENCIALES)

        self.assertNotIn(TOKEN, str(contexto.exception))

    def test_enviar_mensajes_continua_tras_un_fallo(self):
        mensajes = [
            {"categoria": "futbol", "texto": "Primero"},
            {"categoria": "datos", "texto": "Segundo"},
        ]

        with mock.patch(
            "telegram_envio.urllib.request.urlopen"
        ) as abrir, mock.patch(
            "telegram_envio.time.sleep"
        ) as dormir:
            abrir.side_effect = [
                RespuestaFalsa(
                    {
                        "ok": False,
                        "error_code": 500,
                        "description": "Internal Server Error",
                    }
                ),
                RespuestaFalsa({"ok": True, "result": {"message_id": 2}}),
            ]
            resultados = telegram_envio.enviar_mensajes(
                mensajes, CREDENCIALES
            )

        self.assertEqual(len(resultados), 2)
        self.assertFalse(resultados[0]["ok"])
        self.assertTrue(resultados[1]["ok"])
        dormir.assert_called_once_with(1.1)

    def test_no_intenta_abrir_una_conexion_real(self):
        with mock.patch(
            "telegram_envio.urllib.request.urlopen"
        ) as abrir:
            abrir.return_value = RespuestaFalsa(
                {"ok": True, "result": {"message_id": 1}}
            )
            telegram_envio.enviar_mensaje("Hola", CREDENCIALES)

        self.conectar.assert_not_called()


class TestFoto(unittest.TestCase):
    def setUp(self):
        parche = mock.patch(
            "socket.create_connection",
            side_effect=AssertionError("Se intentó abrir una conexión real."),
        )
        parche.start()
        self.addCleanup(parche.stop)

    def test_envio_foto_ok(self):
        with mock.patch(
            "telegram_envio.urllib.request.urlopen"
        ) as abrir:
            abrir.return_value = RespuestaFalsa(
                {"ok": True, "result": {"message_id": 8}}
            )
            resultado = telegram_envio.enviar_foto(
                "https://example.com/foto.jpg",
                "<b>Hola</b>",
                CREDENCIALES,
            )

        self.assertEqual(resultado, {"message_id": 8})
        peticion = abrir.call_args.args[0]
        self.assertTrue(peticion.full_url.endswith("/sendPhoto"))
        datos = json.loads(peticion.data.decode("utf-8"))
        self.assertEqual(datos["photo"], "https://example.com/foto.jpg")
        self.assertEqual(datos["caption"], "<b>Hola</b>")
        self.assertEqual(datos["parse_mode"], "HTML")
        self.assertEqual(datos["chat_id"], "42")

    def test_caption_aprovecha_el_limite_utf16(self):
        with mock.patch(
            "telegram_envio.urllib.request.urlopen"
        ) as abrir:
            abrir.return_value = RespuestaFalsa(
                {"ok": True, "result": {"message_id": 8}}
            )
            telegram_envio.enviar_foto(
                "https://example.com/foto.jpg",
                "😀" * 512,
                CREDENCIALES,
            )

        abrir.assert_called_once()

    def test_caption_demasiado_largo_no_llama(self):
        with mock.patch(
            "telegram_envio.urllib.request.urlopen"
        ) as abrir:
            with self.assertRaises(telegram_envio.ErrorTelegram):
                telegram_envio.enviar_foto(
                    "https://example.com/foto.jpg",
                    "😀" * 513,
                    CREDENCIALES,
                )

        abrir.assert_not_called()

    def test_html_visible_permite_superar_4096_brutos(self):
        texto = "<b>" + ("x" * 4090) + "</b>"

        with mock.patch(
            "telegram_envio.urllib.request.urlopen"
        ) as abrir:
            abrir.return_value = RespuestaFalsa(
                {"ok": True, "result": {"message_id": 9}}
            )
            telegram_envio.enviar_mensaje(texto, CREDENCIALES)

        abrir.assert_called_once()

    def test_emoji_cuenta_dos_unidades_para_el_limite(self):
        with mock.patch(
            "telegram_envio.urllib.request.urlopen"
        ) as abrir:
            abrir.return_value = RespuestaFalsa(
                {"ok": True, "result": {"message_id": 10}}
            )
            telegram_envio.enviar_mensaje("😀" * 2048, CREDENCIALES)

        abrir.assert_called_once()

        with mock.patch(
            "telegram_envio.urllib.request.urlopen"
        ) as abrir:
            with self.assertRaises(telegram_envio.ErrorTelegram):
                telegram_envio.enviar_mensaje("😀" * 2049, CREDENCIALES)
        abrir.assert_not_called()

    def test_foto_falla_y_usa_texto(self):
        noticia = {"titulo": "Noticia"}
        mensaje = {
            "tipo": "foto",
            "categoria": "cat",
            "noticias": [noticia],
            "imagen": "https://example.com/foto.jpg",
            "caption": "Noticia",
            "texto": "Texto completo",
            "obligatoria": True,
        }

        with mock.patch(
            "telegram_envio.enviar_foto",
            side_effect=telegram_envio.ErrorTelegram("foto rechazada"),
        ), mock.patch("telegram_envio.enviar_mensaje") as enviar:
            resultados = telegram_envio.enviar_mensajes(
                [mensaje], CREDENCIALES
            )

        self.assertTrue(resultados[0]["ok"])
        self.assertEqual(resultados[0]["metodo"], "fallback_texto")
        enviar.assert_called_once_with("Texto completo", CREDENCIALES)

    def test_foto_opcional_falla_sin_fallback(self):
        noticia = {"titulo": "Noticia"}
        mensaje = {
            "tipo": "foto",
            "categoria": "cat",
            "noticias": [noticia],
            "imagen": "https://example.com/foto.jpg",
            "caption": "Noticia",
            "texto": "Texto completo",
            "obligatoria": False,
        }

        with mock.patch(
            "telegram_envio.enviar_foto",
            side_effect=telegram_envio.ErrorTelegram("foto rechazada"),
        ), mock.patch("telegram_envio.enviar_mensaje") as enviar:
            resultados = telegram_envio.enviar_mensajes(
                [mensaje], CREDENCIALES
            )

        self.assertFalse(resultados[0]["ok"])
        self.assertEqual(resultados[0]["metodo"], "sendPhoto")
        enviar.assert_not_called()

    def test_foto_opcional_falla_y_el_texto_entrega(self):
        noticia = {"titulo": "Noticia"}
        mensajes = [
            {
                "tipo": "foto",
                "categoria": "cat",
                "noticias": [noticia],
                "imagen": "https://example.com/foto.jpg",
                "caption": "Noticia",
                "texto": "Texto completo",
                "obligatoria": False,
            },
            {
                "tipo": "texto_individual",
                "categoria": "cat",
                "noticias": [noticia],
                "texto": "Texto completo",
                "obligatoria": True,
            },
        ]

        with mock.patch(
            "telegram_envio.enviar_foto",
            side_effect=telegram_envio.ErrorTelegram("foto rechazada"),
        ), mock.patch("telegram_envio.enviar_mensaje") as enviar, mock.patch(
            "telegram_envio.time.sleep"
        ) as dormir:
            resultados = telegram_envio.enviar_mensajes(
                mensajes, CREDENCIALES
            )

        self.assertFalse(resultados[0]["ok"])
        self.assertTrue(resultados[1]["ok"])
        self.assertEqual(
            telegram_envio.noticias_entregadas(mensajes, resultados),
            [noticia],
        )
        dormir.assert_called_once_with(1.1)
        enviar.assert_called_once_with("Texto completo", CREDENCIALES)


class TestNoticiasEntregadas(unittest.TestCase):
    def test_requiere_todos_los_mensajes_obligatorios(self):
        noticia = {"titulo": "Noticia"}
        mensajes = [
            {
                "tipo": "foto",
                "noticias": [noticia],
                "obligatoria": False,
            },
            {
                "tipo": "texto_individual",
                "noticias": [noticia],
                "obligatoria": True,
            },
        ]
        resultados = [{"ok": False}, {"ok": True}]

        self.assertEqual(
            telegram_envio.noticias_entregadas(mensajes, resultados),
            [noticia],
        )

        resultados = [{"ok": True}, {"ok": False}]
        self.assertEqual(
            telegram_envio.noticias_entregadas(mensajes, resultados),
            [],
        )

    def test_foto_obligatoria_entregada(self):
        noticia = {"titulo": "Noticia"}
        mensajes = [
            {
                "tipo": "foto",
                "noticias": [noticia],
                "obligatoria": True,
            }
        ]

        self.assertEqual(
            telegram_envio.noticias_entregadas(
                mensajes, [{"ok": True}]
            ),
            [noticia],
        )

    def test_texto_agrupado_entrega_varias_noticias(self):
        primera = {"titulo": "Primera"}
        segunda = {"titulo": "Segunda"}
        mensajes = [
            {
                "tipo": "texto",
                "noticias": [primera, segunda],
                "obligatoria": True,
            }
        ]

        self.assertEqual(
            telegram_envio.noticias_entregadas(
                mensajes, [{"ok": True}]
            ),
            [primera, segunda],
        )

    def test_resumen_no_cuenta(self):
        noticia = {"titulo": "Noticia"}
        mensajes = [
            {
                "tipo": "texto",
                "noticias": [noticia],
                "obligatoria": True,
            },
            {
                "tipo": "resumen",
                "noticias": [],
                "obligatoria": False,
            },
        ]
        resultados = [{"ok": True}, {"ok": False}]

        self.assertEqual(
            telegram_envio.noticias_entregadas(mensajes, resultados),
            [noticia],
        )


if __name__ == "__main__":
    unittest.main()
