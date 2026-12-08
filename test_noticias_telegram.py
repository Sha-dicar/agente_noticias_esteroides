"""Pruebas de integración del historial con la entrega por Telegram."""

import io
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest import mock

import noticias
import presentacion


def crear_noticia(titulo):
    return {
        "titulo": titulo,
        "enlace": f"https://example.com/{titulo.lower()}",
        "fuente": "Fuente",
        "categoria": "cat",
        "fecha": 1000,
        "descripcion": "",
        "imagen": None,
    }


def crear_radar(noticias):
    return {
        "categorias": [
            {
                "id": "cat",
                "titulo": "Categoría",
                "noticias": noticias,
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


def ejecutar_main(
    argumentos,
    radar,
    mensajes,
    resultados,
    devolver_contexto=False,
    guardar_ok=True,
    credenciales_error=None,
):
    registro = {"version": 1, "noticias": []}
    salida = io.StringIO()

    if credenciales_error is None:
        parche_credenciales = mock.patch(
            "noticias.telegram_envio.leer_credenciales",
            return_value={
                "TELEGRAM_BOT_TOKEN": "token-de-prueba",
                "TELEGRAM_CHAT_ID": "1",
            },
        )
    else:
        parche_credenciales = mock.patch(
            "noticias.telegram_envio.leer_credenciales",
            side_effect=credenciales_error,
        )

    with mock.patch.object(
        sys, "argv", ["noticias.py"] + argumentos
    ), mock.patch(
        "noticias.cargar_config", return_value={"categorias": {}}
    ) as cargar_config, mock.patch(
        "noticias.validar_config",
        return_value={"cat": {"titulo": "Categoría", "fuentes": []}},
    ), mock.patch(
        "noticias.construir_radar", return_value=radar
    ) as construir_radar, mock.patch(
        "noticias.mostrar_radar"
    ), mock.patch(
        "noticias.formato_telegram.formatear_radar",
        return_value=mensajes,
    ) as formatear_radar, mock.patch(
        "noticias.telegram_envio.enviar_mensajes",
        return_value=resultados,
    ) as enviar_mensajes, parche_credenciales as leer_credenciales, mock.patch(
        "noticias.historial.cargar", return_value=registro
    ) as cargar, mock.patch(
        "noticias.historial.registrar"
    ) as registrar, mock.patch(
        "noticias.historial.guardar", return_value=guardar_ok
    ) as guardar, redirect_stdout(salida):
        codigo = noticias.main()

    if devolver_contexto:
        return {
            "cargar_config": cargar_config,
            "construir_radar": construir_radar,
            "formatear_radar": formatear_radar,
            "enviar_mensajes": enviar_mensajes,
            "leer_credenciales": leer_credenciales,
            "cargar": cargar,
            "registrar": registrar,
            "guardar": guardar,
            "salida": salida.getvalue(),
            "codigo": codigo,
        }

    return registrar, guardar


class TestHistorialTelegram(unittest.TestCase):
    def test_solo_registra_noticias_entregadas(self):
        primera = crear_noticia("Primera")
        segunda = crear_noticia("Segunda")
        radar = crear_radar([primera, segunda])
        mensajes = [
            {
                "tipo": "texto",
                "categoria": "cat",
                "noticias": [primera],
                "texto": "Primera",
                "obligatoria": True,
            },
            {
                "tipo": "texto",
                "categoria": "cat",
                "noticias": [segunda],
                "texto": "Segunda",
                "obligatoria": True,
            },
            {
                "tipo": "resumen",
                "categoria": None,
                "noticias": [],
                "texto": "Resumen",
                "obligatoria": False,
            },
        ]
        resultados = [
            {"ok": True, "error": None},
            {"ok": False, "error": "fallo"},
            {"ok": True, "error": None},
        ]

        contexto = ejecutar_main(
            ["--telegram"],
            radar,
            mensajes,
            resultados,
            devolver_contexto=True,
        )

        contexto["registrar"].assert_called_once()
        self.assertIs(contexto["registrar"].call_args.args[1], primera)
        contexto["guardar"].assert_called_once()
        self.assertEqual(contexto["codigo"], 1)

    def test_no_guarda_si_no_se_entrego_ninguna(self):
        primera = crear_noticia("Primera")
        radar = crear_radar([primera])
        mensajes = [
            {
                "tipo": "texto",
                "categoria": "cat",
                "noticias": [primera],
                "texto": "Primera",
                "obligatoria": True,
            }
        ]
        resultados = [{"ok": False, "error": "fallo"}]

        contexto = ejecutar_main(
            ["--telegram"],
            radar,
            mensajes,
            resultados,
            devolver_contexto=True,
        )

        contexto["registrar"].assert_not_called()
        contexto["guardar"].assert_not_called()
        self.assertEqual(contexto["codigo"], 1)

    def test_foto_y_fallback_fallidos_no_registran(self):
        noticia = crear_noticia("Primera")
        radar = crear_radar([noticia])
        mensajes = [
            {
                "tipo": "foto",
                "categoria": "cat",
                "noticias": [noticia],
                "imagen": "https://example.com/foto.jpg",
                "caption": "Primera",
                "texto": "Texto completo",
                "obligatoria": True,
            }
        ]
        registro = {"version": 1, "noticias": []}
        credenciales = {
            "TELEGRAM_BOT_TOKEN": "token-de-prueba",
            "TELEGRAM_CHAT_ID": "1",
        }

        with mock.patch.object(
            sys, "argv", ["noticias.py", "--telegram"]
        ), mock.patch(
            "noticias.cargar_config", return_value={"categorias": {}}
        ), mock.patch(
            "noticias.validar_config",
            return_value={"cat": {"titulo": "Categoría", "fuentes": []}},
        ), mock.patch(
            "noticias.construir_radar", return_value=radar
        ), mock.patch(
            "noticias.formato_telegram.formatear_radar",
            return_value=mensajes,
        ), mock.patch(
            "noticias.telegram_envio.leer_credenciales",
            return_value=credenciales,
        ), mock.patch(
            "noticias.telegram_envio.enviar_foto",
            side_effect=noticias.telegram_envio.ErrorTelegram(
                "foto rechazada"
            ),
        ) as enviar_foto, mock.patch(
            "noticias.telegram_envio.enviar_mensaje",
            side_effect=noticias.telegram_envio.ErrorTelegram(
                "texto rechazado"
            ),
        ) as enviar_texto, mock.patch(
            "noticias.historial.cargar", return_value=registro
        ), mock.patch(
            "noticias.historial.registrar"
        ) as registrar, mock.patch(
            "noticias.historial.guardar"
        ) as guardar, redirect_stdout(io.StringIO()):
            codigo = noticias.main()

        enviar_foto.assert_called_once_with(
            "https://example.com/foto.jpg",
            "Primera",
            credenciales,
            silencioso=False,
        )
        enviar_texto.assert_called_once_with(
            "Texto completo", credenciales, silencioso=False
        )
        registrar.assert_not_called()
        guardar.assert_not_called()
        self.assertEqual(codigo, 1)

    def test_resumen_no_cuenta_como_entrega(self):
        primera = crear_noticia("Primera")
        radar = crear_radar([primera])
        mensajes = [
            {
                "tipo": "resumen",
                "categoria": None,
                "noticias": [],
                "texto": "Resumen",
                "obligatoria": False,
            }
        ]
        resultados = [{"ok": True, "error": None}]

        contexto = ejecutar_main(
            ["--telegram"],
            radar,
            mensajes,
            resultados,
            devolver_contexto=True,
        )

        contexto["registrar"].assert_not_called()
        contexto["guardar"].assert_not_called()
        self.assertEqual(contexto["codigo"], 0)

    def test_simulacion_no_guarda(self):
        primera = crear_noticia("Primera")
        radar = crear_radar([primera])
        mensajes = [
            {
                "tipo": "texto",
                "categoria": "cat",
                "noticias": [primera],
                "texto": "Primera",
                "obligatoria": True,
            }
        ]

        contexto = ejecutar_main(
            ["--telegram-simular"],
            radar,
            mensajes,
            [],
            devolver_contexto=True,
        )

        contexto["registrar"].assert_not_called()
        contexto["guardar"].assert_not_called()
        self.assertEqual(contexto["codigo"], 0)

    def test_simulacion_no_lee_credenciales_ni_envia(self):
        primera = crear_noticia("Primera")
        radar = crear_radar([primera])
        mensajes = [
            {
                "tipo": "texto",
                "categoria": "cat",
                "noticias": [primera],
                "texto": "Primera",
                "obligatoria": True,
            }
        ]

        contexto = ejecutar_main(
            ["--telegram-simular"],
            radar,
            mensajes,
            [],
            devolver_contexto=True,
        )

        contexto["leer_credenciales"].assert_not_called()
        contexto["enviar_mensajes"].assert_not_called()
        contexto["registrar"].assert_not_called()
        contexto["guardar"].assert_not_called()
        self.assertEqual(contexto["codigo"], 0)

    def test_no_guardar_no_modifica_el_historial(self):
        primera = crear_noticia("Primera")
        radar = crear_radar([primera])
        mensajes = [
            {
                "tipo": "texto",
                "categoria": "cat",
                "noticias": [primera],
                "texto": "Primera",
                "obligatoria": True,
            }
        ]
        resultados = [{"ok": True, "error": None}]

        contexto = ejecutar_main(
            ["--telegram", "--no-guardar"],
            radar,
            mensajes,
            resultados,
            devolver_contexto=True,
        )

        contexto["registrar"].assert_not_called()
        contexto["guardar"].assert_not_called()
        self.assertEqual(contexto["codigo"], 0)

    def test_sin_historial_no_carga_ni_pasa_registro(self):
        primera = crear_noticia("Primera")
        radar = crear_radar([primera])

        contexto = ejecutar_main(
            ["--sin-historial"],
            radar,
            [],
            [],
            devolver_contexto=True,
        )

        contexto["cargar"].assert_not_called()
        self.assertIsNone(
            contexto["construir_radar"].call_args.args[-1]
        )
        self.assertEqual(contexto["codigo"], 0)

    def test_sin_historial_no_registra_ni_guarda(self):
        primera = crear_noticia("Primera")
        radar = crear_radar([primera])

        contexto = ejecutar_main(
            ["--sin-historial"],
            radar,
            [],
            [],
            devolver_contexto=True,
        )

        contexto["registrar"].assert_not_called()
        contexto["guardar"].assert_not_called()
        self.assertEqual(contexto["codigo"], 0)

    def test_sin_historial_no_consulta_ya_vistas(self):
        noticia = crear_noticia("Primera")
        noticia["fecha"] = int(time.time())
        fuente = {
            "nombre": "Fuente",
            "url": "https://example.com/feed",
            "tipo": "actualidad",
            "idioma": "es",
        }
        categorias = {
            "cat": {
                "titulo": "Categoría",
                "fuentes": [fuente],
            }
        }
        feed = SimpleNamespace(entries=[object()])
        registro = {"version": 1, "noticias": []}

        with mock.patch.object(
            sys,
            "argv",
            ["noticias.py", "--sin-historial", "--categoria", "cat"],
        ), mock.patch(
            "noticias.cargar_config",
            return_value={"categorias": {}},
        ), mock.patch(
            "noticias.validar_config",
            return_value=categorias,
        ), mock.patch(
            "noticias.fuentes.descargar_feed",
            return_value=(feed, None),
        ), mock.patch(
            "noticias.fuentes.normalizar_entrada",
            return_value=noticia,
        ), mock.patch(
            "noticias.historial.cargar",
            return_value=registro,
        ) as cargar, mock.patch(
            "noticias.historial.esta_vista"
        ) as esta_vista, mock.patch(
            "noticias.historial.registrar"
        ) as registrar, mock.patch(
            "noticias.historial.guardar"
        ) as guardar, mock.patch(
            "noticias.mostrar_radar"
        ), redirect_stdout(io.StringIO()):
            codigo = noticias.main()

        cargar.assert_not_called()
        esta_vista.assert_not_called()
        registrar.assert_not_called()
        guardar.assert_not_called()
        self.assertEqual(codigo, 0)

    def test_procesar_fuente_sin_registro_no_consulta_historial(self):
        noticia = crear_noticia("Primera")
        noticia["fecha"] = int(time.time())
        fuente = {
            "nombre": "Fuente",
            "url": "https://example.com/feed",
            "tipo": "actualidad",
            "idioma": "es",
        }
        feed = SimpleNamespace(entries=[object()])

        with mock.patch(
            "noticias.fuentes.descargar_feed",
            return_value=(feed, None),
        ), mock.patch(
            "noticias.fuentes.normalizar_entrada",
            return_value=noticia,
        ), mock.patch(
            "noticias.historial.esta_vista"
        ) as esta_vista:
            resultado = noticias.procesar_fuente(
                fuente,
                "cat",
                30,
                3,
                noticias.limpiar_descripcion,
                None,
            )

        esta_vista.assert_not_called()
        self.assertEqual(len(resultado["noticias"]), 1)

    def test_imagenes_por_defecto_pasa_none(self):
        contexto = ejecutar_main(
            ["--telegram-simular"],
            crear_radar([]),
            [],
            [],
            devolver_contexto=True,
        )

        self.assertIsNone(
            contexto["formatear_radar"].call_args.args[-1]
        )

    def test_imagenes_n_se_pasa_al_formateador(self):
        contexto = ejecutar_main(
            ["--telegram-simular", "--imagenes", "2"],
            crear_radar([]),
            [],
            [],
            devolver_contexto=True,
        )

        self.assertEqual(
            contexto["formatear_radar"].call_args.args[-1],
            2,
        )

    def test_imagenes_cero_se_pasa_al_formateador(self):
        contexto = ejecutar_main(
            ["--telegram-simular", "--imagenes", "0"],
            crear_radar([]),
            [],
            [],
            devolver_contexto=True,
        )

        self.assertEqual(
            contexto["formatear_radar"].call_args.args[-1],
            0,
        )

    def test_imagenes_negativas_se_rechazan(self):
        contexto = ejecutar_main(
            ["--telegram-simular", "--imagenes", "-1"],
            crear_radar([]),
            [],
            [],
            devolver_contexto=True,
        )

        contexto["cargar_config"].assert_not_called()
        contexto["construir_radar"].assert_not_called()
        contexto["formatear_radar"].assert_not_called()
        self.assertIn(
            "no puede ser negativo",
            contexto["salida"],
        )
        self.assertEqual(contexto["codigo"], 1)

    def test_radar_normal_sigue_guardando_todas(self):
        primera = crear_noticia("Primera")
        segunda = crear_noticia("Segunda")
        radar = crear_radar([primera, segunda])

        contexto = ejecutar_main(
            [], radar, [], [], devolver_contexto=True
        )

        self.assertEqual(contexto["registrar"].call_count, 2)
        self.assertIs(
            contexto["registrar"].call_args_list[0].args[1], primera
        )
        self.assertIs(
            contexto["registrar"].call_args_list[1].args[1], segunda
        )
        contexto["guardar"].assert_called_once()
        self.assertEqual(contexto["codigo"], 0)

    def test_todas_las_fuentes_fallidas_devuelve_1(self):
        radar = crear_radar([])
        radar["resumen"] = {"fuentes_consultadas": 2, "con_error": 2}

        contexto = ejecutar_main(
            ["--telegram"],
            radar,
            [],
            [],
            devolver_contexto=True,
        )

        contexto["formatear_radar"].assert_not_called()
        contexto["enviar_mensajes"].assert_not_called()
        contexto["registrar"].assert_not_called()
        contexto["guardar"].assert_not_called()
        self.assertEqual(contexto["codigo"], 1)
        self.assertIn("Todas las fuentes fallaron", contexto["salida"])

    def test_error_de_credenciales_devuelve_1(self):
        contexto = ejecutar_main(
            ["--telegram"],
            crear_radar([]),
            [],
            [],
            devolver_contexto=True,
            credenciales_error=noticias.telegram_envio.ErrorTelegram(
                "faltan credenciales"
            ),
        )

        contexto["construir_radar"].assert_not_called()
        contexto["enviar_mensajes"].assert_not_called()
        contexto["cargar"].assert_not_called()
        self.assertEqual(contexto["codigo"], 1)
        self.assertIn("faltan credenciales", contexto["salida"])

    def test_fallo_de_guardado_devuelve_1(self):
        noticia = crear_noticia("Primera")
        radar = crear_radar([noticia])
        mensajes = [
            {
                "tipo": "texto",
                "categoria": "cat",
                "noticias": [noticia],
                "texto": "Primera",
                "obligatoria": True,
            }
        ]
        resultados = [
            {"ok": True, "error": None, "obligatoria": True}
        ]

        contexto = ejecutar_main(
            ["--telegram"],
            radar,
            mensajes,
            resultados,
            devolver_contexto=True,
            guardar_ok=False,
        )

        contexto["registrar"].assert_called_once()
        contexto["guardar"].assert_called_once()
        self.assertEqual(contexto["codigo"], 1)
        self.assertIn(
            "El historial no se pudo guardar",
            contexto["salida"],
        )

    def test_foto_opcional_fallida_no_hace_fallar(self):
        noticia = crear_noticia("Primera")
        radar = crear_radar([noticia])
        mensajes = [
            {
                "tipo": "foto",
                "categoria": "cat",
                "noticias": [noticia],
                "imagen": "https://example.com/foto.jpg",
                "caption": "Primera",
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
        resultados = [
            {"ok": False, "error": "foto", "obligatoria": False},
            {"ok": True, "error": None, "obligatoria": True},
        ]

        contexto = ejecutar_main(
            ["--telegram"],
            radar,
            mensajes,
            resultados,
            devolver_contexto=True,
        )

        contexto["registrar"].assert_called_once()
        contexto["guardar"].assert_called_once()
        self.assertEqual(contexto["codigo"], 0)

    def test_resumen_fallido_no_hace_fallar(self):
        radar = crear_radar([])
        mensajes = [
            {
                "tipo": "resumen",
                "categoria": None,
                "noticias": [],
                "texto": "Resumen",
                "obligatoria": False,
            }
        ]
        resultados = [
            {"ok": False, "error": "resumen", "obligatoria": False}
        ]

        contexto = ejecutar_main(
            ["--telegram"],
            radar,
            mensajes,
            resultados,
            devolver_contexto=True,
        )

        contexto["registrar"].assert_not_called()
        contexto["guardar"].assert_not_called()
        self.assertEqual(contexto["codigo"], 0)

    def test_sin_noticias_conserva_el_historial_intacto(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "historial.json")
            contenido = (
                "{\n"
                '  "version": 1,\n'
                '  "noticias": [\n'
                "    {\n"
                '      "clave_enlace": "https://example.com/antes",\n'
                '      "clave_titulo": "antes",\n'
                '      "titulo": "Antes",\n'
                '      "fuente": "Fuente",\n'
                '      "categoria": "cat",\n'
                '      "visto": "2026-01-01T00:00:00+00:00"\n'
                "    }\n"
                "  ]\n"
                "}\n"
            )
            with open(
                ruta, "w", encoding="utf-8", newline="\n"
            ) as archivo:
                archivo.write(contenido)

            radar = crear_radar([])
            mensajes = [
                {
                    "tipo": "resumen",
                    "categoria": None,
                    "noticias": [],
                    "texto": "Resumen",
                    "obligatoria": False,
                }
            ]
            resultados = [
                {"ok": True, "error": None, "obligatoria": False}
            ]

            with mock.patch.object(
                sys,
                "argv",
                [
                    "noticias.py",
                    "--telegram",
                    "--historial",
                    ruta,
                ],
            ), mock.patch(
                "noticias.cargar_config",
                return_value={"categorias": {}},
            ), mock.patch(
                "noticias.validar_config",
                return_value={
                    "cat": {"titulo": "Categoría", "fuentes": []}
                },
            ), mock.patch(
                "noticias.construir_radar",
                return_value=radar,
            ), mock.patch(
                "noticias.mostrar_radar"
            ), mock.patch(
                "noticias.formato_telegram.formatear_radar",
                return_value=mensajes,
            ), mock.patch(
                "noticias.telegram_envio.enviar_mensajes",
                return_value=resultados,
            ), mock.patch(
                "noticias.telegram_envio.leer_credenciales",
                return_value={
                    "TELEGRAM_BOT_TOKEN": "token-de-prueba",
                    "TELEGRAM_CHAT_ID": "1",
                },
            ), mock.patch(
                "noticias.historial.registrar"
            ) as registrar, mock.patch(
                "noticias.historial.guardar"
            ) as guardar, redirect_stdout(io.StringIO()):
                codigo = noticias.main()

            with open(
                ruta, encoding="utf-8", newline=""
            ) as archivo:
                contenido_final = archivo.read()

        self.assertEqual(codigo, 0)
        registrar.assert_not_called()
        guardar.assert_not_called()
        self.assertEqual(contenido_final, contenido)


class TestAvisosFuentes(unittest.TestCase):
    def test_normaliza_y_limita_motivo(self):
        motivo = "Error\n\n  HTTP   500\t" + ("x" * 250)

        normalizado = presentacion.normalizar_motivo(motivo)

        self.assertEqual(len(normalizado), 200)
        self.assertNotIn("\n", normalizado)
        self.assertNotIn("\t", normalizado)
        self.assertNotIn("  ", normalizado)
        self.assertTrue(normalizado.startswith("Error HTTP 500 "))

    def test_no_muestra_bloque_sin_avisos(self):
        salida = io.StringIO()

        with redirect_stdout(salida):
            noticias.mostrar_avisos({"avisos": []})

        self.assertEqual(salida.getvalue(), "")

    def test_muestra_categoria_fuente_y_motivo_sin_url(self):
        radar = {
            "avisos": [
                {
                    "categoria": "cat",
                    "fuente": "Fuente caída",
                    "motivo": (
                        "HTTP 500: error interno "
                        "https://example.com/feed"
                    ),
                    "url": "https://example.com/otra-url",
                }
            ]
        }
        salida = io.StringIO()

        with redirect_stdout(salida):
            noticias.mostrar_avisos(radar)

        texto = salida.getvalue()
        self.assertIn("cat", texto)
        self.assertIn("Fuente caída", texto)
        self.assertIn("HTTP 500: error interno", texto)
        self.assertIn("[url omitida]", texto)
        self.assertNotIn("https://example.com/feed", texto)
        self.assertNotIn("https://example.com/otra-url", texto)

    def test_simulacion_muestra_avisos_y_sigue_siendo_segura(self):
        radar = crear_radar([])
        radar["resumen"] = {"fuentes_consultadas": 2, "con_error": 1}
        radar["avisos"] = [
            {
                "categoria": "cat",
                "fuente": "Fuente caída",
                "motivo": "Timeout de 15 segundos.",
                "url": "https://example.com/feed",
            }
        ]

        contexto = ejecutar_main(
            ["--telegram-simular"],
            radar,
            [],
            [],
            devolver_contexto=True,
        )

        self.assertIn("Fuente caída", contexto["salida"])
        self.assertIn("Timeout de 15 segundos.", contexto["salida"])
        self.assertNotIn("https://example.com/feed", contexto["salida"])
        contexto["leer_credenciales"].assert_not_called()
        contexto["enviar_mensajes"].assert_not_called()
        contexto["registrar"].assert_not_called()
        contexto["guardar"].assert_not_called()
        self.assertEqual(contexto["codigo"], 0)

    def test_produccion_muestra_avisos_y_mantiene_envio_e_historial(self):
        noticia = crear_noticia("Primera")
        radar = crear_radar([noticia])
        radar["resumen"] = {"fuentes_consultadas": 2, "con_error": 1}
        radar["avisos"] = [
            {
                "categoria": "cat",
                "fuente": "Fuente caída",
                "motivo": "HTTP 403: acceso denegado",
            }
        ]
        mensajes = [
            {
                "tipo": "texto",
                "categoria": "cat",
                "noticias": [noticia],
                "texto": "Primera",
                "obligatoria": True,
            }
        ]
        resultados = [
            {"ok": True, "error": None, "obligatoria": True}
        ]

        contexto = ejecutar_main(
            ["--telegram"],
            radar,
            mensajes,
            resultados,
            devolver_contexto=True,
        )

        self.assertIn("Fuente caída", contexto["salida"])
        self.assertIn("HTTP 403: acceso denegado", contexto["salida"])
        contexto["enviar_mensajes"].assert_called_once_with(
            mensajes,
            {
                "TELEGRAM_BOT_TOKEN": "token-de-prueba",
                "TELEGRAM_CHAT_ID": "1",
            },
        )
        contexto["registrar"].assert_called_once()
        contexto["guardar"].assert_called_once()
        self.assertEqual(contexto["codigo"], 0)

    def test_todas_las_fuentes_fallidas_muestran_avisos(self):
        radar = crear_radar([])
        radar["resumen"] = {"fuentes_consultadas": 1, "con_error": 1}
        radar["avisos"] = [
            {
                "categoria": "cat",
                "fuente": "Fuente caída",
                "motivo": "Error de conexión: fallo simulado",
            }
        ]

        contexto = ejecutar_main(
            ["--telegram-simular"],
            radar,
            [],
            [],
            devolver_contexto=True,
        )

        self.assertIn("Fuente caída", contexto["salida"])
        self.assertIn(
            "Error de conexión: fallo simulado",
            contexto["salida"],
        )
        contexto["formatear_radar"].assert_not_called()
        contexto["enviar_mensajes"].assert_not_called()
        self.assertEqual(contexto["codigo"], 1)


class TestFuentesDormidasEnMain(unittest.TestCase):
    def radar_con_dormida(self):
        radar = crear_radar([crear_noticia("Primera")])
        radar["dormidas"] = [
            {"categoria": "futbol", "fuente": "Feed congelado", "dias": 580}
        ]
        return radar

    def test_modo_terminal_muestra_la_fuente_dormida(self):
        contexto = ejecutar_main(
            [], self.radar_con_dormida(), [], [], devolver_contexto=True
        )

        self.assertIn("Feed congelado", contexto["salida"])
        self.assertIn("580 días", contexto["salida"])
        self.assertEqual(contexto["codigo"], 0)

    def test_simulacion_muestra_la_fuente_dormida_y_sigue_siendo_segura(self):
        contexto = ejecutar_main(
            ["--telegram-simular"],
            self.radar_con_dormida(),
            [],
            [],
            devolver_contexto=True,
        )

        self.assertIn("Feed congelado", contexto["salida"])
        self.assertIn("580 días", contexto["salida"])
        contexto["enviar_mensajes"].assert_not_called()
        contexto["registrar"].assert_not_called()
        contexto["guardar"].assert_not_called()
        self.assertEqual(contexto["codigo"], 0)

    def test_no_se_presenta_como_error(self):
        contexto = ejecutar_main(
            ["--telegram-simular"],
            self.radar_con_dormida(),
            [],
            [],
            devolver_contexto=True,
        )

        self.assertNotIn("Fuentes con error", contexto["salida"])
        self.assertNotIn("falló", contexto["salida"])

    def test_sin_dormidas_no_aparece_el_bloque(self):
        contexto = ejecutar_main(
            ["--telegram-simular"],
            crear_radar([crear_noticia("Primera")]),
            [],
            [],
            devolver_contexto=True,
        )

        self.assertNotIn("sin publicar", contexto["salida"])
        self.assertEqual(contexto["codigo"], 0)


class TestAislamientoPorraYHistorial(unittest.TestCase):
    def test_excepcion_en_porra_no_impide_guardar_historial_entregado(self):
        noticia = crear_noticia("Entregada")
        radar = crear_radar([noticia])
        mensajes = [
            {
                "tipo": "texto",
                "categoria": "cat",
                "noticias": [noticia],
                "texto": "Entregada",
                "obligatoria": True,
            }
        ]
        resultados = [{"ok": True, "error": None, "obligatoria": True}]

        with mock.patch(
            "noticias.ejecutar_porra", side_effect=RuntimeError("fallo porra")
        ):
            contexto = ejecutar_main(
                ["--telegram", "--porra"],
                radar,
                mensajes,
                resultados,
                devolver_contexto=True,
            )

        contexto["registrar"].assert_called_once()
        contexto["guardar"].assert_called_once()
        self.assertIn("Error inesperado en la porra: fallo porra", contexto["salida"])
        self.assertEqual(contexto["codigo"], 1)


if __name__ == "__main__":
    unittest.main()
