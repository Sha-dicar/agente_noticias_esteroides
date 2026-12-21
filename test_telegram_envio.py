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
            with mock.patch.dict(os.environ, {}, clear=True):
                credenciales = telegram_envio.leer_credenciales(ruta)

        self.assertEqual(credenciales["TELEGRAM_BOT_TOKEN"], TOKEN)
        self.assertEqual(credenciales["TELEGRAM_CHAT_ID"], "42")

    def test_credenciales_incompletas(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "sintetico.env")
            with open(ruta, "w", encoding="utf-8-sig") as archivo:
                archivo.write(f"TELEGRAM_BOT_TOKEN={TOKEN}\n")

            with mock.patch.dict(os.environ, {}, clear=True):
                with self.assertRaises(
                    telegram_envio.ErrorTelegram
                ) as contexto:
                    telegram_envio.leer_credenciales(ruta)

        mensaje = str(contexto.exception)
        self.assertIn("TELEGRAM_CHAT_ID", mensaje)
        self.assertNotIn(TOKEN, mensaje)

    def test_lee_credenciales_desde_entorno(self):
        entorno = {
            "TELEGRAM_BOT_TOKEN": TOKEN,
            "TELEGRAM_CHAT_ID": "42",
        }

        with mock.patch.dict(os.environ, entorno, clear=True):
            credenciales = telegram_envio.leer_credenciales(
                "ruta/que/no/existe.env"
            )

        self.assertEqual(credenciales, entorno)

    def test_entorno_incompleto_no_usa_el_archivo(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "sintetico.env")
            with open(ruta, "w", encoding="utf-8-sig") as archivo:
                archivo.write(
                    f"TELEGRAM_BOT_TOKEN={TOKEN}\n"
                    "TELEGRAM_CHAT_ID=42\n"
                )

            # El archivo está completo, pero si hay una variable de entorno
            # se exige el par completo y no se mezcla con el archivo.
            with mock.patch.dict(
                os.environ,
                {"TELEGRAM_BOT_TOKEN": TOKEN},
                clear=True,
            ):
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
        self.assertIs(datos["disable_notification"], False)

    def test_payload_silencioso_en_texto(self):
        with mock.patch(
            "telegram_envio.urllib.request.urlopen"
        ) as abrir:
            abrir.return_value = RespuestaFalsa(
                {"ok": True, "result": {"message_id": 7}}
            )
            telegram_envio.enviar_mensaje(
                "Hola", CREDENCIALES, silencioso=True
            )

        peticion = abrir.call_args.args[0]
        datos = json.loads(peticion.data.decode("utf-8"))
        self.assertIs(datos["disable_notification"], True)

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
        self.assertEqual(
            [
                json.loads(llamada.args[0].data)["disable_notification"]
                for llamada in abrir.call_args_list
            ],
            [False, False],
        )

    def test_texto_primero_suena_y_siguientes_silenciosos(self):
        mensajes = [
            {"categoria": "cat", "texto": "Primero"},
            {"categoria": "cat", "texto": "Segundo"},
            {"categoria": "cat", "texto": "Tercero"},
        ]

        with mock.patch(
            "telegram_envio.enviar_mensaje"
        ) as enviar, mock.patch("telegram_envio.time.sleep"):
            resultados = telegram_envio.enviar_mensajes(
                mensajes, CREDENCIALES
            )

        self.assertTrue(all(resultado["ok"] for resultado in resultados))
        self.assertEqual(
            [
                llamada.kwargs["silencioso"]
                for llamada in enviar.call_args_list
            ],
            [False, True, True],
        )

    def test_si_el_primero_falla_el_segundo_suena(self):
        mensajes = [
            {"categoria": "cat", "texto": "Primero"},
            {"categoria": "cat", "texto": "Segundo"},
        ]

        with mock.patch(
            "telegram_envio.enviar_mensaje",
            side_effect=[
                telegram_envio.ErrorTelegram("fallo"),
                None,
            ],
        ) as enviar, mock.patch("telegram_envio.time.sleep"):
            resultados = telegram_envio.enviar_mensajes(
                mensajes, CREDENCIALES
            )

        self.assertFalse(resultados[0]["ok"])
        self.assertTrue(resultados[1]["ok"])
        self.assertEqual(
            [
                llamada.kwargs["silencioso"]
                for llamada in enviar.call_args_list
            ],
            [False, False],
        )

    def test_error_de_entrega_no_expone_el_token(self):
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
            resultados = telegram_envio.enviar_mensajes(
                [{"categoria": "cat", "texto": "Hola"}],
                CREDENCIALES,
            )

        self.assertFalse(resultados[0]["ok"])
        self.assertNotIn(TOKEN, resultados[0]["error"])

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
        self.assertIs(datos["disable_notification"], False)

    def test_payload_silencioso_en_foto(self):
        with mock.patch(
            "telegram_envio.urllib.request.urlopen"
        ) as abrir:
            abrir.return_value = RespuestaFalsa(
                {"ok": True, "result": {"message_id": 8}}
            )
            telegram_envio.enviar_foto(
                "https://example.com/foto.jpg",
                "Hola",
                CREDENCIALES,
                silencioso=True,
            )

        peticion = abrir.call_args.args[0]
        datos = json.loads(peticion.data.decode("utf-8"))
        self.assertIs(datos["disable_notification"], True)

    def test_foto_primera_suena_y_segunda_silenciosa(self):
        mensajes = [
            {
                "tipo": "foto",
                "categoria": "cat",
                "imagen": "https://example.com/1.jpg",
                "caption": "Primera",
                "texto": "Primera",
            },
            {
                "tipo": "foto",
                "categoria": "cat",
                "imagen": "https://example.com/2.jpg",
                "caption": "Segunda",
                "texto": "Segunda",
            },
        ]

        with mock.patch(
            "telegram_envio.enviar_foto"
        ) as enviar, mock.patch("telegram_envio.time.sleep"):
            resultados = telegram_envio.enviar_mensajes(
                mensajes, CREDENCIALES
            )

        self.assertTrue(all(resultado["ok"] for resultado in resultados))
        self.assertEqual(
            [
                llamada.kwargs["silencioso"]
                for llamada in enviar.call_args_list
            ],
            [False, True],
        )

    def test_fallback_del_primero_conserva_el_sonido(self):
        mensajes = [
            {
                "tipo": "foto",
                "categoria": "cat",
                "imagen": "https://example.com/1.jpg",
                "caption": "Primera",
                "texto": "Texto de la primera",
            },
            {
                "tipo": "texto",
                "categoria": "cat",
                "texto": "Segunda",
            },
        ]

        with mock.patch(
            "telegram_envio.enviar_foto",
            side_effect=telegram_envio.ErrorTelegram("foto rechazada"),
        ) as enviar_foto, mock.patch(
            "telegram_envio.enviar_mensaje"
        ) as enviar_texto, mock.patch("telegram_envio.time.sleep"):
            resultados = telegram_envio.enviar_mensajes(
                mensajes, CREDENCIALES
            )

        self.assertEqual(resultados[0]["metodo"], "fallback_texto")
        self.assertTrue(resultados[0]["ok"])
        self.assertTrue(resultados[1]["ok"])
        self.assertIs(enviar_foto.call_args.kwargs["silencioso"], False)
        self.assertEqual(
            [
                llamada.kwargs["silencioso"]
                for llamada in enviar_texto.call_args_list
            ],
            [False, True],
        )

    def test_fallback_posterior_conserva_el_silencio(self):
        mensajes = [
            {
                "tipo": "texto",
                "categoria": "cat",
                "texto": "Primera",
            },
            {
                "tipo": "foto",
                "categoria": "cat",
                "imagen": "https://example.com/2.jpg",
                "caption": "Segunda",
                "texto": "Texto de la segunda",
            },
        ]

        with mock.patch(
            "telegram_envio.enviar_foto",
            side_effect=telegram_envio.ErrorTelegram("foto rechazada"),
        ) as enviar_foto, mock.patch(
            "telegram_envio.enviar_mensaje"
        ) as enviar_texto, mock.patch("telegram_envio.time.sleep"):
            resultados = telegram_envio.enviar_mensajes(
                mensajes, CREDENCIALES
            )

        self.assertTrue(all(resultado["ok"] for resultado in resultados))
        self.assertIs(enviar_foto.call_args.kwargs["silencioso"], True)
        self.assertEqual(
            [
                llamada.kwargs["silencioso"]
                for llamada in enviar_texto.call_args_list
            ],
            [False, True],
        )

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
        enviar.assert_called_once_with(
            "Texto completo", CREDENCIALES, silencioso=False
        )

    def test_foto_y_fallback_fallan(self):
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
        ) as enviar_foto, mock.patch(
            "telegram_envio.enviar_mensaje",
            side_effect=telegram_envio.ErrorTelegram("texto rechazado"),
        ) as enviar_texto:
            resultados = telegram_envio.enviar_mensajes(
                [mensaje], CREDENCIALES
            )

        self.assertFalse(resultados[0]["ok"])
        self.assertEqual(resultados[0]["metodo"], "fallback_texto")
        self.assertEqual(resultados[0]["error"], "texto rechazado")
        enviar_foto.assert_called_once_with(
            "https://example.com/foto.jpg",
            "Noticia",
            CREDENCIALES,
            silencioso=False,
        )
        enviar_texto.assert_called_once_with(
            "Texto completo", CREDENCIALES, silencioso=False
        )
        self.assertEqual(
            telegram_envio.noticias_entregadas([mensaje], resultados),
            [],
        )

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
        enviar.assert_called_once_with(
            "Texto completo", CREDENCIALES, silencioso=False
        )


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


def error_429_http(espera=3, parametros=True):
    """Crea un HTTPError 429 como el que devuelve la Bot API."""
    cuerpo = {
        "ok": False,
        "error_code": 429,
        "description": "Too Many Requests: retry after 3",
    }
    if parametros:
        cuerpo["parameters"] = {"retry_after": espera}
    return urllib.error.HTTPError(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        429,
        "Too Many Requests",
        None,
        io.BytesIO(json.dumps(cuerpo).encode("utf-8")),
    )


def respuesta_429(espera=3):
    """Respuesta con ok false y error_code 429, sin HTTPError."""
    return RespuestaFalsa(
        {
            "ok": False,
            "error_code": 429,
            "description": "Too Many Requests: retry after 3",
            "parameters": {"retry_after": espera},
        }
    )


OK = {"ok": True, "result": {"message_id": 7}}


class TestLimite429(unittest.TestCase):
    def setUp(self):
        parche = mock.patch(
            "socket.create_connection",
            side_effect=AssertionError("Se intentó abrir una conexión real."),
        )
        parche.start()
        self.addCleanup(parche.stop)

        parche_sleep = mock.patch("telegram_envio.time.sleep")
        self.dormir = parche_sleep.start()
        self.addCleanup(parche_sleep.stop)

    def enviar(self, efectos):
        with mock.patch("telegram_envio.urllib.request.urlopen") as abrir:
            abrir.side_effect = efectos
            try:
                resultado = telegram_envio.enviar_mensaje(
                    "Hola", CREDENCIALES
                )
                error = None
            except telegram_envio.ErrorTelegram as excepcion:
                resultado = None
                error = excepcion
        return resultado, error, abrir

    def test_429_http_espera_y_reintenta(self):
        resultado, error, abrir = self.enviar(
            [error_429_http(3), RespuestaFalsa(OK)]
        )

        self.assertIsNone(error)
        self.assertEqual(resultado, {"message_id": 7})
        self.assertEqual(abrir.call_count, 2)
        self.dormir.assert_called_once_with(3)

    def test_429_como_respuesta_ok_false_reintenta(self):
        resultado, error, abrir = self.enviar(
            [respuesta_429(2), RespuestaFalsa(OK)]
        )

        self.assertIsNone(error)
        self.assertEqual(abrir.call_count, 2)
        self.dormir.assert_called_once_with(2)

    def test_el_reintento_repite_la_misma_peticion(self):
        _, _, abrir = self.enviar([error_429_http(1), RespuestaFalsa(OK)])

        primera = abrir.call_args_list[0].args[0]
        segunda = abrir.call_args_list[1].args[0]
        self.assertEqual(primera.data, segunda.data)
        self.assertEqual(primera.full_url, segunda.full_url)

    def test_espera_mayor_que_el_tope_no_reintenta(self):
        _, error, abrir = self.enviar([error_429_http(120)])

        self.assertIsNotNone(error)
        self.assertEqual(abrir.call_count, 1)
        self.dormir.assert_not_called()
        self.assertIn("429", str(error))
        self.assertIn("120", str(error))
        self.assertIn(str(telegram_envio.TOPE_ESPERA_429), str(error))

    def test_foto_con_429_mayor_que_el_tope_no_lanza_fallback_texto(self):
        mensaje = {
            "tipo": "foto",
            "categoria": "cat",
            "noticias": [{"titulo": "Noticia"}],
            "imagen": "https://example.com/foto.jpg",
            "caption": "Noticia",
            "texto": "Texto completo",
            "obligatoria": True,
        }
        with mock.patch("telegram_envio.urllib.request.urlopen") as abrir:
            abrir.side_effect = [error_429_http(120)]
            resultados = telegram_envio.enviar_mensajes(
                [mensaje], CREDENCIALES, pausa=0
            )

        self.assertFalse(resultados[0]["ok"])
        self.assertEqual(resultados[0]["metodo"], "sendPhoto")
        self.assertEqual(abrir.call_count, 1)

    def test_espera_igual_al_tope_si_reintenta(self):
        resultado, error, abrir = self.enviar(
            [error_429_http(telegram_envio.TOPE_ESPERA_429), RespuestaFalsa(OK)]
        )

        self.assertIsNone(error)
        self.dormir.assert_called_once_with(telegram_envio.TOPE_ESPERA_429)

    def test_retry_after_invalido_usa_la_espera_por_defecto(self):
        for valor in (None, "tres", -4, True):
            with self.subTest(valor=valor):
                self.dormir.reset_mock()
                _, error, _ = self.enviar(
                    [error_429_http(valor), RespuestaFalsa(OK)]
                )

                self.assertIsNone(error)
                self.dormir.assert_called_once_with(
                    telegram_envio.ESPERA_429_POR_DEFECTO
                )

    def test_sin_parameters_usa_la_espera_por_defecto(self):
        _, error, _ = self.enviar(
            [error_429_http(parametros=False), RespuestaFalsa(OK)]
        )

        self.assertIsNone(error)
        self.dormir.assert_called_once_with(
            telegram_envio.ESPERA_429_POR_DEFECTO
        )

    def test_dos_429_seguidos_solo_reintentan_una_vez(self):
        _, error, abrir = self.enviar(
            [error_429_http(1), error_429_http(1), RespuestaFalsa(OK)]
        )

        self.assertIsNotNone(error)
        self.assertEqual(abrir.call_count, 2)
        self.dormir.assert_called_once_with(1)
        self.assertIn("429", str(error))

    def test_429_seguido_de_otro_error_informa_el_segundo(self):
        error_400 = urllib.error.HTTPError(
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

        _, error, abrir = self.enviar([error_429_http(1), error_400])

        self.assertEqual(abrir.call_count, 2)
        self.assertIn("chat not found", str(error))

    def test_otros_errores_no_se_reintentan(self):
        _, error, abrir = self.enviar([TimeoutError()])

        self.assertIsNotNone(error)
        self.assertEqual(abrir.call_count, 1)
        self.dormir.assert_not_called()

    def test_foto_con_429_reintenta(self):
        with mock.patch("telegram_envio.urllib.request.urlopen") as abrir:
            abrir.side_effect = [error_429_http(2), RespuestaFalsa(OK)]
            resultado = telegram_envio.enviar_foto(
                "https://example.com/foto.jpg", "Pie", CREDENCIALES
            )

        self.assertEqual(resultado, {"message_id": 7})
        self.assertEqual(abrir.call_count, 2)
        self.dormir.assert_called_once_with(2)

    def test_enviar_mensajes_recupera_un_429(self):
        mensajes = [{"tipo": "texto", "texto": "Hola", "obligatoria": True}]
        with mock.patch("telegram_envio.urllib.request.urlopen") as abrir:
            abrir.side_effect = [error_429_http(1), RespuestaFalsa(OK)]
            resultados = telegram_envio.enviar_mensajes(
                mensajes, CREDENCIALES, pausa=0
            )

        self.assertEqual(len(resultados), 1)
        self.assertTrue(resultados[0]["ok"])

    def test_los_errores_no_exponen_token_ni_url(self):
        casos = (
            [error_429_http(120)],
            [error_429_http(1), error_429_http(1)],
            [respuesta_429(1), respuesta_429(1)],
        )
        for efectos in casos:
            with self.subTest(efectos=len(efectos)):
                _, error, _ = self.enviar(efectos)

                texto = str(error)
                self.assertNotIn(TOKEN, texto)
                self.assertNotIn("api.telegram.org", texto)


if __name__ == "__main__":
    unittest.main()
