"""Pruebas del historial local y de su reactivación."""

import io
import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest import mock

import fuentes
import historial
import noticias


FUENTE = {
    "nombre": "Fuente",
    "url": "https://example.com/feed",
    "idioma": "es",
    "tipo": "actualidad",
}


def crear_noticia(
    titulo="Noticia nueva",
    enlace="https://example.com/nueva",
):
    fecha = int(time.time())
    return {
        "titulo": titulo,
        "enlace": enlace,
        "fuente": "Fuente",
        "categoria": "futbol",
        "fecha": fecha,
        "published_parsed": time.gmtime(fecha),
        "descripcion": "",
    }


def crear_radar(noticia):
    return {
        "categorias": [
            {
                "id": "futbol",
                "titulo": "Fútbol",
                "noticias": [noticia],
                "omitidas": {
                    "sin_fecha": 0,
                    "excluidas": 0,
                    "duplicadas": 0,
                    "ya_vistas": 0,
                    "contenido": 0,
                },
            }
        ],
        "resumen": {"fuentes_consultadas": 1, "con_error": 0},
        "avisos": [],
    }


def escribir_historial(ruta, noticia):
    registro = historial.nuevo()
    historial.registrar(registro, noticia)
    with open(ruta, "w", encoding="utf-8") as archivo:
        json.dump(registro, archivo, ensure_ascii=False, indent=2)


def leer_bytes(ruta):
    with open(ruta, "rb") as archivo:
        return archivo.read()


def ejecutar_main_con_historial(argumentos, ruta, noticia):
    radar = crear_radar(noticia)

    with mock.patch.object(
        sys, "argv", ["noticias.py"] + argumentos + ["--historial", ruta]
    ), mock.patch(
        "noticias.cargar_config", return_value={"categorias": {}}
    ), mock.patch(
        "noticias.validar_config",
        return_value={"futbol": {"titulo": "Fútbol", "fuentes": []}},
    ), mock.patch(
        "noticias.construir_radar", return_value=radar
    ) as construir_radar, mock.patch(
        "noticias.mostrar_radar"
    ), mock.patch(
        "noticias.mostrar_avisos"
    ), mock.patch(
        "noticias.formato_telegram.formatear_radar",
        return_value=[],
    ), redirect_stdout(io.StringIO()):
        codigo = noticias.main()

    return codigo, construir_radar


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


class TestEstaVista(unittest.TestCase):
    def test_coincide_por_enlace(self):
        noticia = crear_noticia(
            "Titular actual",
            "https://example.com/noticia?utm_source=feed",
        )
        registro = {
            "version": 1,
            "noticias": [
                {
                    "clave_enlace": fuentes.clave_enlace(
                        "https://example.com/noticia"
                    ),
                    "clave_titulo": "otro titular",
                }
            ],
        }

        self.assertTrue(historial.esta_vista(noticia, registro))

    def test_coincide_por_titulo(self):
        noticia = crear_noticia(
            "Titular  repetido",
            "https://example.com/nueva",
        )
        registro = {
            "version": 1,
            "noticias": [
                {
                    "clave_enlace": fuentes.clave_enlace(
                        "https://example.com/otra"
                    ),
                    "clave_titulo": "titular repetido",
                }
            ],
        }

        self.assertTrue(historial.esta_vista(noticia, registro))

    def test_no_coincide_por_enlace_ni_titulo(self):
        noticia = crear_noticia(
            "Titular nuevo",
            "https://example.com/nueva",
        )
        registro = {
            "version": 1,
            "noticias": [
                {
                    "clave_enlace": fuentes.clave_enlace(
                        "https://example.com/otra"
                    ),
                    "clave_titulo": "otro titular",
                }
            ],
        }

        self.assertFalse(historial.esta_vista(noticia, registro))


class TestRegistrarYGuardar(unittest.TestCase):
    def test_noticia_nueva_se_registra_y_guarda(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "historial.json")
            noticia = crear_noticia()
            registro = historial.nuevo()

            historial.registrar(registro, noticia)
            self.assertTrue(historial.guardar(registro, ruta))

            with open(ruta, encoding="utf-8") as archivo:
                datos = json.load(archivo)

        self.assertEqual(datos["version"], 1)
        self.assertEqual(len(datos["noticias"]), 1)
        entrada = datos["noticias"][0]
        self.assertEqual(
            entrada["clave_enlace"],
            fuentes.clave_enlace(noticia["enlace"]),
        )
        self.assertEqual(
            entrada["clave_titulo"],
            fuentes.clave_titulo(noticia["titulo"]),
        )
        self.assertEqual(entrada["titulo"], noticia["titulo"])
        self.assertEqual(entrada["fuente"], noticia["fuente"])
        self.assertEqual(entrada["categoria"], noticia["categoria"])
        self.assertTrue(entrada["visto"])


class TestReactivacion(unittest.TestCase):
    def test_noticia_registrada_no_aparece_en_segunda_ejecucion(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "historial.json")
            noticia = crear_noticia(
                "Noticia repetida",
                "https://example.com/repetida",
            )
            feed = SimpleNamespace(entries=[object()])

            def ejecutar():
                registro = historial.cargar(ruta)
                with mock.patch(
                    "noticias.fuentes.descargar_feed",
                    return_value=(feed, None),
                ), mock.patch(
                    "noticias.fuentes.normalizar_entrada",
                    return_value=noticia,
                ):
                    resultado = noticias.procesar_fuente(
                        FUENTE,
                        "futbol",
                        30,
                        3,
                        noticias.limpiar_descripcion,
                        registro,
                    )
                return resultado, registro

            primera, registro = ejecutar()
            self.assertEqual(len(primera[0]), 1)

            historial.registrar(registro, primera[0][0])
            self.assertTrue(historial.guardar(registro, ruta))

            segunda, _ = ejecutar()
            self.assertEqual(segunda[0], [])
            self.assertEqual(segunda[3], 1)


class TestHistorialNoSeModifica(unittest.TestCase):
    def test_sin_historial_no_carga_ni_modifica(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "historial.json")
            escribir_historial(
                ruta,
                crear_noticia("Ya vista", "https://example.com/vieja"),
            )
            antes = leer_bytes(ruta)
            noticia = crear_noticia()

            with mock.patch(
                "noticias.historial.cargar"
            ) as cargar, mock.patch(
                "noticias.historial.registrar"
            ) as registrar, mock.patch(
                "noticias.historial.guardar"
            ) as guardar:
                codigo, construir_radar = ejecutar_main_con_historial(
                    ["--sin-historial"], ruta, noticia
                )

            self.assertEqual(codigo, 0)
            cargar.assert_not_called()
            registrar.assert_not_called()
            guardar.assert_not_called()
            self.assertIsNone(construir_radar.call_args.args[-1])
            self.assertEqual(leer_bytes(ruta), antes)

    def test_no_guardar_consulta_pero_no_modifica(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "historial.json")
            escribir_historial(
                ruta,
                crear_noticia("Ya vista", "https://example.com/vieja"),
            )
            antes = leer_bytes(ruta)
            noticia = crear_noticia()

            with mock.patch(
                "noticias.historial.cargar", wraps=historial.cargar
            ) as cargar, mock.patch(
                "noticias.historial.registrar"
            ) as registrar, mock.patch(
                "noticias.historial.guardar"
            ) as guardar:
                codigo, construir_radar = ejecutar_main_con_historial(
                    ["--no-guardar"], ruta, noticia
                )

            self.assertEqual(codigo, 0)
            cargar.assert_called_once_with(ruta)
            registrar.assert_not_called()
            guardar.assert_not_called()
            self.assertIsNotNone(construir_radar.call_args.args[-1])
            self.assertEqual(leer_bytes(ruta), antes)

    def test_simulacion_telegram_no_modifica(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "historial.json")
            escribir_historial(
                ruta,
                crear_noticia("Ya vista", "https://example.com/vieja"),
            )
            antes = leer_bytes(ruta)
            noticia = crear_noticia()

            with mock.patch(
                "noticias.historial.registrar"
            ) as registrar, mock.patch(
                "noticias.historial.guardar"
            ) as guardar:
                codigo, _ = ejecutar_main_con_historial(
                    ["--telegram-simular"], ruta, noticia
                )

            self.assertEqual(codigo, 0)
            registrar.assert_not_called()
            guardar.assert_not_called()
            self.assertEqual(leer_bytes(ruta), antes)


if __name__ == "__main__":
    unittest.main()
