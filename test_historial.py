"""Pruebas del guardado del historial local."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

import historial


class TestGuardar(unittest.TestCase):
    def test_guarda_y_devuelve_true(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "datos", "historial.json")
            registro = historial.nuevo()

            with redirect_stdout(io.StringIO()):
                resultado = historial.guardar(registro, ruta)

            with open(ruta, encoding="utf-8") as archivo:
                datos = json.load(archivo)

        self.assertTrue(resultado)
        self.assertEqual(datos, {"version": 1, "noticias": []})

    def test_devuelve_false_si_falla_os_replace(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "historial.json")
            registro = historial.nuevo()
            salida = io.StringIO()

            with mock.patch(
                "historial.os.replace",
                side_effect=OSError("fallo simulado"),
            ), redirect_stdout(salida):
                resultado = historial.guardar(registro, ruta)

            temporal = ruta + ".tmp"
            existe_temporal = os.path.exists(temporal)
            existe_final = os.path.exists(ruta)

        self.assertFalse(resultado)
        self.assertIn("No se pudo guardar el historial", salida.getvalue())
        self.assertFalse(existe_temporal)
        self.assertFalse(existe_final)


if __name__ == "__main__":
    unittest.main()
