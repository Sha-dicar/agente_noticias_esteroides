"""Tests de la integración de las secciones y la web en noticias.py.

Usan secciones que no necesitan red (buenos_dias, cielo) para no depender de
internet, y nunca envían nada a Telegram.
"""

import contextlib
import io
import os
import tempfile
import unittest
from unittest import mock

import noticias


def ejecutar_main(*argumentos):
    """Ejecuta noticias.main() con esos argumentos y devuelve (código, salida)."""
    salida = io.StringIO()
    with mock.patch("sys.argv", ["noticias.py", *argumentos]), contextlib.redirect_stdout(salida):
        codigo = noticias.main()
    return codigo, salida.getvalue()


class TestAnadirMensajesSecciones(unittest.TestCase):
    def test_van_antes_del_resumen(self):
        mensajes = [{"tipo": "texto"}, {"tipo": "resumen"}]
        nuevos = [{"tipo": "texto", "categoria": "secciones"}, {"tipo": "encuesta"}]
        noticias.anadir_mensajes_secciones(mensajes, nuevos)
        self.assertEqual(
            [m["tipo"] for m in mensajes], ["texto", "texto", "encuesta", "resumen"]
        )

    def test_sin_resumen_van_al_final(self):
        mensajes = [{"tipo": "texto"}]
        noticias.anadir_mensajes_secciones(mensajes, [{"tipo": "foto"}])
        self.assertEqual([m["tipo"] for m in mensajes], ["texto", "foto"])

    def test_nada_que_anadir(self):
        mensajes = [{"tipo": "resumen"}]
        self.assertEqual(noticias.anadir_mensajes_secciones(mensajes, []), mensajes)


class TestMainSecciones(unittest.TestCase):
    def test_listar_secciones(self):
        codigo, salida = ejecutar_main("--listar-secciones")
        self.assertEqual(codigo, 0)
        self.assertIn("tiempo", salida)
        self.assertIn("buenos_dias", salida)
        self.assertNotIn("Aviso:", salida)

    def test_solo_secciones_simulado_sin_red(self):
        with mock.patch.object(noticias, "construir_radar") as radar:
            codigo, salida = ejecutar_main(
                "--solo-secciones", "--secciones", "buenos_dias,cielo",
                "--telegram-simular", "--momento", "noche",
            )
        self.assertEqual(codigo, 0)
        radar.assert_not_called()  # no descarga noticias
        self.assertIn("Secciones (noche): buenos_dias, cielo", salida)
        self.assertIn("Cielo", salida)
        self.assertNotIn("Fuentes consultadas", salida)  # sin resumen

    def test_seccion_inexistente_es_aviso(self):
        with mock.patch.object(noticias, "construir_radar"):
            codigo, salida = ejecutar_main(
                "--solo-secciones", "--secciones", "no_existe", "--telegram-simular",
            )
        self.assertEqual(codigo, 0)
        self.assertIn("no existe la sección 'no_existe'", salida)

    def test_terminal_muestra_texto_plano(self):
        codigo, salida = ejecutar_main(
            "--solo-secciones", "--secciones", "cielo", "--momento", "noche",
        )
        self.assertEqual(codigo, 0)
        self.assertNotIn("<b>", salida)
        self.assertIn("Cielo", salida)

    def test_momento_invalido(self):
        with self.assertRaises(SystemExit):
            ejecutar_main("--solo-secciones", "--momento", "madrugada")

    def test_web_se_genera(self):
        with tempfile.TemporaryDirectory() as carpeta:
            destino = os.path.join(carpeta, "publico")
            codigo, salida = ejecutar_main(
                "--solo-secciones", "--secciones", "cielo", "--telegram-simular",
                "--momento", "noche", "--web", destino,
            )
            self.assertEqual(codigo, 0)
            self.assertIn("Web generada", salida)
            self.assertTrue(os.path.isfile(os.path.join(destino, "index.html")))
            with open(os.path.join(destino, "index.html"), encoding="utf-8") as archivo:
                self.assertIn("Cielo", archivo.read())

    def test_fallo_de_la_web_no_tumba_la_ejecucion(self):
        with mock.patch.object(noticias.web, "generar_sitio", side_effect=OSError("disco lleno")):
            codigo, salida = ejecutar_main(
                "--solo-secciones", "--secciones", "cielo", "--telegram-simular",
                "--web", "loquesea",
            )
        self.assertEqual(codigo, 0)
        self.assertIn("no se pudo generar la web (disco lleno)", salida)


if __name__ == "__main__":
    unittest.main()
