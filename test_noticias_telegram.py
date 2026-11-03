"""Pruebas de integración del historial con la entrega por Telegram."""

import io
import sys
import unittest
from contextlib import redirect_stdout
from unittest import mock

import noticias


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


def ejecutar_main(argumentos, radar, mensajes, resultados):
    registro = {"version": 1, "noticias": []}

    with mock.patch.object(
        sys, "argv", ["noticias.py"] + argumentos
    ), mock.patch(
        "noticias.cargar_config", return_value={"categorias": {}}
    ), mock.patch(
        "noticias.validar_config",
        return_value={"cat": {"titulo": "Categoría", "fuentes": []}},
    ), mock.patch(
        "noticias.construir_radar", return_value=radar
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
        "noticias.historial.cargar", return_value=registro
    ), mock.patch(
        "noticias.historial.registrar"
    ) as registrar, mock.patch(
        "noticias.historial.guardar"
    ) as guardar, redirect_stdout(io.StringIO()):
        noticias.main()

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

        registrar, guardar = ejecutar_main(
            ["--telegram"], radar, mensajes, resultados
        )

        registrar.assert_called_once()
        self.assertIs(registrar.call_args.args[1], primera)
        guardar.assert_called_once()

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

        registrar, guardar = ejecutar_main(
            ["--telegram"], radar, mensajes, resultados
        )

        registrar.assert_not_called()
        guardar.assert_not_called()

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

        registrar, guardar = ejecutar_main(
            ["--telegram"], radar, mensajes, resultados
        )

        registrar.assert_not_called()
        guardar.assert_not_called()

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

        registrar, guardar = ejecutar_main(
            ["--telegram-simular"], radar, mensajes, []
        )

        registrar.assert_not_called()
        guardar.assert_not_called()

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

        registrar, guardar = ejecutar_main(
            ["--telegram", "--no-guardar"],
            radar,
            mensajes,
            resultados,
        )

        registrar.assert_not_called()
        guardar.assert_not_called()

    def test_radar_normal_sigue_guardando_todas(self):
        primera = crear_noticia("Primera")
        segunda = crear_noticia("Segunda")
        radar = crear_radar([primera, segunda])

        registrar, guardar = ejecutar_main([], radar, [], [])

        self.assertEqual(registrar.call_count, 2)
        self.assertIs(registrar.call_args_list[0].args[1], primera)
        self.assertIs(registrar.call_args_list[1].args[1], segunda)
        guardar.assert_called_once()


if __name__ == "__main__":
    unittest.main()
