"""Pruebas de la sección palabra_del_dia (sin red, con datos inventados)."""

import os
import tempfile
import unittest
from unittest import mock
from datetime import date, datetime

import telegram_texto
from secciones import comun
from secciones import palabra_del_dia as seccion


HOY = date(2026, 12, 21)


def ctx(hoy=HOY):
    return {"hoy": hoy, "ahora": datetime(hoy.year, hoy.month, hoy.day, 15, 17),
            "momento": "tarde", "opciones": {}, "radar": None,
            "registro": None, "seguidos": []}


def cargador(datos, motivo=None):
    return lambda _nombre: (datos, motivo)


ARREBOL = {"palabra": "arrebol", "categoria": "sustantivo masculino",
           "definicion": "Color rojizo de las nubes.", "ejemplo": "Qué arrebol hoy."}


class PruebasPalabraDelDia(unittest.TestCase):
    def test_normal(self):
        resultado = seccion.generar(ctx(), cargar=cargador({"palabras": [ARREBOL]}))
        self.assertEqual(
            resultado["texto"],
            "<b>arrebol</b> <i>(sustantivo masculino)</i>\n"
            "Color rojizo de las nubes.\n"
            "💬 <i>«Qué arrebol hoy.»</i>",
        )
        self.assertEqual(resultado["avisos"], [])

    def test_archivo_que_falla(self):
        resultado = seccion.generar(ctx(), cargar=cargador(None, "no se pudo leer"))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["no se pudo leer"])

    def test_datos_raros(self):
        datos = {"palabras": [None, {"palabra": "sola"}, dict(ARREBOL, ejemplo=3), ARREBOL]}
        texto = seccion.generar(ctx(), cargar=cargador(datos))["texto"]
        self.assertIn("<b>arrebol</b>", texto)
        vacio = seccion.generar(ctx(), cargar=cargador({"palabras": {}}))
        self.assertIsNone(vacio["texto"])
        self.assertTrue(vacio["avisos"])

    def test_escapado(self):
        raro = {"palabra": "<i>x</i>", "categoria": "a & b",
                "definicion": "1 < 2", "ejemplo": "«<script>»"}
        texto = seccion.generar(ctx(), cargar=cargador([raro]))["texto"]
        self.assertIn("<b>&lt;i&gt;x&lt;/i&gt;</b> <i>(a &amp; b)</i>", texto)
        self.assertIn("1 &lt; 2", texto)
        self.assertNotIn("<script>", texto)

    def test_archivo_real(self):
        datos, motivo = comun.cargar_estatico(seccion.ARCHIVO)
        self.assertIsNone(motivo)
        validas = seccion.palabras_validas(datos)
        self.assertGreaterEqual(len(validas), 150)
        self.assertEqual(len(validas), len(datos["palabras"]))
        nombres = [p["palabra"] for p in validas]
        self.assertEqual(len(nombres), len(set(nombres)), "hay palabras repetidas")
        uno = seccion.generar(ctx())["texto"]
        self.assertEqual(uno, seccion.generar(ctx())["texto"])  # fija en el día
        self.assertLess(telegram_texto.longitud_visible_html(uno), 1000)


    def test_contexto_roto_no_lanza(self):
        # El contrato pide no lanzar nunca: con un ctx raro devuelve un aviso.
        for raro in (None, {}, {"hoy": "2026-12-22"}, ["hoy"], 5):
            resultado = seccion.generar(raro)
            self.assertIsNone(resultado["texto"])
            self.assertTrue(resultado["avisos"])

    def test_json_estatico_corrupto(self):
        # Un JSON roto en datos_estaticos/ produce un aviso, no una excepción.
        with tempfile.TemporaryDirectory() as carpeta:
            with open(os.path.join(carpeta, seccion.ARCHIVO), "w", encoding="utf-8") as f:
                f.write('{"roto": [1, 2')
            with mock.patch.object(comun, "CARPETA_ESTATICOS", carpeta):
                resultado = seccion.generar(ctx())
        self.assertIsNone(resultado["texto"])
        self.assertIn("no se pudo leer", resultado["avisos"][0])


if __name__ == "__main__":
    unittest.main()
