"""Pruebas del historial local y de su reactivación."""

import io
import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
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


def entrada_de(titulo, dias=0):
    """Entrada de historial vista hace `dias` días."""
    visto = datetime.now(timezone.utc) - timedelta(days=dias)
    return {
        "clave_enlace": f"https://example.com/{titulo}",
        "clave_titulo": titulo,
        "titulo": titulo,
        "fuente": "Fuente",
        "categoria": "futbol",
        "visto": visto.isoformat(),
    }


def escribir_mes(carpeta, entradas):
    """Escribe cada entrada en el archivo de su mes."""
    os.makedirs(carpeta, exist_ok=True)
    for entrada in entradas:
        ruta = os.path.join(carpeta, entrada["visto"][:7] + ".jsonl")
        with open(ruta, "a", encoding="utf-8", newline="\n") as archivo:
            archivo.write(json.dumps(entrada, ensure_ascii=False) + "\n")


def titulos(registro):
    return [entrada["titulo"] for entrada in registro["noticias"]]


class TestGuardar(unittest.TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.carpeta = os.path.join(temporal.name, "datos", "historial")

    def _registro_con(self, *entradas):
        registro = historial.nuevo()
        registro["noticias"] = list(entradas)
        registro["nuevas"] = list(entradas)
        return registro

    def test_sin_noticias_nuevas_no_escribe_nada(self):
        self.assertTrue(historial.guardar(historial.nuevo(), self.carpeta))
        self.assertFalse(os.path.exists(self.carpeta))

    def test_anade_al_final_sin_tocar_lo_anterior(self):
        vieja = entrada_de("vieja")
        escribir_mes(self.carpeta, [vieja])
        ruta = os.path.join(self.carpeta, vieja["visto"][:7] + ".jsonl")
        antes = leer_bytes(ruta)

        nueva = dict(entrada_de("ñandú\u2028raro"), visto=vieja["visto"])
        self.assertTrue(
            historial.guardar(self._registro_con(nueva), self.carpeta)
        )

        self.assertTrue(leer_bytes(ruta).startswith(antes))
        self.assertEqual(
            titulos(historial.cargar(self.carpeta)), ["vieja", "ñandú\u2028raro"]
        )

    def test_reparte_por_mes(self):
        enero = dict(entrada_de("a"), visto="2026-01-31T23:59:00+00:00")
        febrero = dict(entrada_de("b"), visto="2026-02-01T00:01:00+00:00")

        self.assertTrue(
            historial.guardar(self._registro_con(enero, febrero), self.carpeta)
        )

        self.assertEqual(
            sorted(os.listdir(self.carpeta)), ["2026-01.jsonl", "2026-02.jsonl"]
        )

    def test_guardar_dos_veces_no_duplica(self):
        registro = historial.nuevo()
        historial.registrar(registro, crear_noticia())

        self.assertTrue(historial.guardar(registro, self.carpeta))
        self.assertTrue(historial.guardar(registro, self.carpeta))

        self.assertEqual(len(historial.cargar(self.carpeta)["noticias"]), 1)

    def test_los_meses_caducados_no_se_borran(self):
        vieja = entrada_de("vieja", dias=400)
        escribir_mes(self.carpeta, [vieja])
        registro = historial.cargar(self.carpeta)
        self.assertEqual(registro["noticias"], [])
        historial.registrar(registro, crear_noticia())

        self.assertTrue(historial.guardar(registro, self.carpeta))

        self.assertIn(vieja["visto"][:7] + ".jsonl", os.listdir(self.carpeta))
        self.assertEqual(len(os.listdir(self.carpeta)), 2)

    def test_ultima_linea_sin_terminar_no_estropea_la_nueva(self):
        nueva = entrada_de("nueva")
        os.makedirs(self.carpeta)
        ruta = os.path.join(self.carpeta, nueva["visto"][:7] + ".jsonl")
        with open(ruta, "wb") as archivo:
            archivo.write(b'{"titulo": "cort')

        self.assertTrue(
            historial.guardar(self._registro_con(nueva), self.carpeta)
        )

        with redirect_stdout(io.StringIO()):
            self.assertEqual(titulos(historial.cargar(self.carpeta)), ["nueva"])

    def test_un_caracter_invalido_no_impide_guardar(self):
        rara = entrada_de("medio emoji \ud83d")

        self.assertTrue(
            historial.guardar(self._registro_con(rara), self.carpeta)
        )

        self.assertEqual(
            titulos(historial.cargar(self.carpeta)), ["medio emoji ?"]
        )

    def test_devuelve_false_si_falla_os_replace(self):
        vieja = entrada_de("vieja")
        escribir_mes(self.carpeta, [vieja])
        ruta = os.path.join(self.carpeta, vieja["visto"][:7] + ".jsonl")
        antes = leer_bytes(ruta)
        nueva = dict(entrada_de("nueva"), visto=vieja["visto"])
        registro = self._registro_con(nueva)
        salida = io.StringIO()

        with mock.patch(
            "historial.os.replace",
            side_effect=OSError("fallo simulado"),
        ), redirect_stdout(salida):
            resultado = historial.guardar(registro, self.carpeta)

        self.assertFalse(resultado)
        self.assertIn("No se pudo guardar el historial", salida.getvalue())
        self.assertEqual(leer_bytes(ruta), antes)
        self.assertEqual(len(os.listdir(self.carpeta)), 1)  # sin .tmp
        self.assertEqual(registro["nuevas"], [nueva])  # sigue pendiente


class TestCargar(unittest.TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.carpeta = os.path.join(temporal.name, "historial")

    def test_sin_nada_devuelve_vacio_y_no_crea_la_carpeta(self):
        self.assertFalse(historial.existe(self.carpeta))
        self.assertEqual(historial.cargar(self.carpeta), historial.nuevo())
        self.assertFalse(os.path.exists(self.carpeta))

    def test_carga_180_dias(self):
        self.assertEqual(historial.DIAS_HISTORIAL, 180)
        escribir_mes(
            self.carpeta,
            [entrada_de("caducada", 181), entrada_de("limite", 179),
             entrada_de("hoy")],
        )

        self.assertEqual(
            titulos(historial.cargar(self.carpeta)), ["limite", "hoy"]
        )

    def test_no_abre_los_meses_caducados(self):
        escribir_mes(self.carpeta, [entrada_de("vieja", 400), entrada_de("hoy")])

        with mock.patch(
            "historial._leer_mes", wraps=historial._leer_mes
        ) as leer_mes:
            historial.cargar(self.carpeta)

        self.assertEqual(leer_mes.call_count, 1)

    def test_salta_lineas_ilegibles_y_avisa(self):
        buena = entrada_de("buena")
        escribir_mes(self.carpeta, [buena])
        ruta = os.path.join(self.carpeta, buena["visto"][:7] + ".jsonl")
        with open(ruta, "ab") as archivo:
            archivo.write(b"{roto\n\xff\xfe\n[1]\n\n")
        antes = leer_bytes(ruta)
        salida = io.StringIO()

        with redirect_stdout(salida):
            registro = historial.cargar(self.carpeta)

        self.assertEqual(titulos(registro), ["buena"])
        self.assertIn("3 líneas ilegibles", salida.getvalue())
        self.assertEqual(leer_bytes(ruta), antes)

    def test_ignora_otros_archivos_de_la_carpeta(self):
        escribir_mes(self.carpeta, [entrada_de("hoy")])
        for nombre in ("9999-99.jsonl.tmp", "notas.txt"):
            with open(os.path.join(self.carpeta, nombre), "w") as archivo:
                archivo.write("no es historial")
        salida = io.StringIO()

        with redirect_stdout(salida):
            registro = historial.cargar(self.carpeta)

        self.assertEqual(titulos(registro), ["hoy"])
        self.assertEqual(salida.getvalue(), "")

    def test_suma_el_json_antiguo_sin_modificarlo(self):
        antiguo = self.carpeta + ".json"
        with open(antiguo, "w", encoding="utf-8") as archivo:
            json.dump({"version": 1, "noticias": [entrada_de("antigua")]}, archivo)
        antes = leer_bytes(antiguo)
        escribir_mes(self.carpeta, [entrada_de("mensual")])

        # La ruta nueva y la antigua llevan al mismo sitio.
        for ruta in (self.carpeta, antiguo):
            with self.subTest(ruta=ruta):
                registro = historial.cargar(ruta)
                self.assertEqual(titulos(registro), ["antigua", "mensual"])

        historial.registrar(registro, crear_noticia())
        self.assertTrue(historial.guardar(registro, antiguo))
        self.assertEqual(leer_bytes(antiguo), antes)
        # Las antiguas no se copian a los meses: no salen dos veces.
        self.assertEqual(
            titulos(historial.cargar(self.carpeta)),
            ["antigua", "mensual", "Noticia nueva"],
        )

    def test_json_antiguo_corrupto_avisa_y_no_se_toca(self):
        antiguo = self.carpeta + ".json"
        for contenido in (b"{roto", b"[]", b"\xff"):
            with self.subTest(contenido=contenido):
                with open(antiguo, "wb") as archivo:
                    archivo.write(contenido)
                salida = io.StringIO()
                with redirect_stdout(salida):
                    registro = historial.cargar(self.carpeta)
                self.assertEqual(registro["noticias"], [])
                self.assertIn("Aviso:", salida.getvalue())
                self.assertEqual(leer_bytes(antiguo), contenido)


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
            ruta = os.path.join(carpeta, "historial")
            noticia = crear_noticia()
            registro = historial.nuevo()

            historial.registrar(registro, noticia)
            self.assertTrue(historial.guardar(registro, ruta))
            datos = historial.cargar(ruta)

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
            ruta = os.path.join(carpeta, "historial")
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
            self.assertEqual(len(primera["noticias"]), 1)

            historial.registrar(registro, primera["noticias"][0])
            self.assertTrue(historial.guardar(registro, ruta))

            segunda, _ = ejecutar()
            self.assertEqual(segunda["noticias"], [])
            self.assertEqual(segunda["ya_vistas"], 1)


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
