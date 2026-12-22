"""Pruebas de la sección cita_del_dia (sin red, con datos inventados)."""

import os
import tempfile
import unittest
from unittest import mock
from datetime import date, datetime

import telegram_texto
from secciones import cita_del_dia as seccion
from secciones import comun


HOY = date(2026, 12, 21)


def ctx(hoy=HOY):
    return {"hoy": hoy, "ahora": datetime(2026, 12, 21, 7, 17), "momento": "manana",
            "opciones": {}, "radar": None, "registro": None, "seguidos": []}


def cargador(datos, motivo=None):
    """Devuelve una función que imita a comun.cargar_estatico."""
    return lambda _nombre: (datos, motivo)


class PruebasCitaDelDia(unittest.TestCase):
    def test_normal(self):
        datos = {"citas": [{"texto": "Hoy es siempre todavía.", "autor": "Antonio Machado",
                            "obra": "Proverbios y cantares"}]}
        resultado = seccion.generar(ctx(), cargar=cargador(datos))
        self.assertEqual(
            resultado["texto"],
            "<blockquote>Hoy es siempre todavía.</blockquote>\n"
            "— <i>Antonio Machado</i>, Proverbios y cantares",
        )
        self.assertEqual(resultado["avisos"], [])

    def test_misma_cita_todo_el_dia(self):
        datos = {"citas": [{"texto": f"Cita {i}", "autor": "A"} for i in range(50)]}
        uno = seccion.generar(ctx(), cargar=cargador(datos))["texto"]
        dos = seccion.generar(ctx(), cargar=cargador(datos))["texto"]
        self.assertEqual(uno, dos)

    def test_archivo_que_no_se_puede_leer(self):
        resultado = seccion.generar(ctx(), cargar=cargador(None, "no se pudo leer"))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["no se pudo leer"])

    def test_datos_raros(self):
        datos = {"citas": [None, 3, {"texto": ""}, {"texto": "Sin autor"},
                           {"texto": "Vale", "autor": "  B  ", "obra": 7}]}
        resultado = seccion.generar(ctx(), cargar=cargador(datos))
        self.assertEqual(resultado["texto"], "<blockquote>Vale</blockquote>\n— <i>B</i>")
        vacio = seccion.generar(ctx(), cargar=cargador({"citas": "no es lista"}))
        self.assertIsNone(vacio["texto"])
        self.assertTrue(vacio["avisos"])

    def test_escapado(self):
        datos = [{"texto": "1 < 2 & <b>no</b>", "autor": "<script>", "obra": "A & B"}]
        texto = seccion.generar(ctx(), cargar=cargador(datos))["texto"]
        self.assertIn("1 &lt; 2 &amp; &lt;b&gt;no&lt;/b&gt;", texto)
        self.assertIn("<i>&lt;script&gt;</i>, A &amp; B", texto)

    def test_archivo_real(self):
        """El JSON del proyecto se lee bien y todas sus citas son válidas."""
        datos, motivo = comun.cargar_estatico(seccion.ARCHIVO)
        self.assertIsNone(motivo)
        validas = seccion.citas_validas(datos)
        self.assertGreaterEqual(len(validas), 100)
        self.assertEqual(len(validas), len(datos["citas"]))
        for dia in range(1, 32):
            texto = seccion.generar(ctx(date(2026, 1, dia)))["texto"]
            self.assertLess(telegram_texto.longitud_visible_html(texto), 1000)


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

    def test_archivo_real_sin_citas_dudosas(self):
        # Citas retiradas en la revisión por autoría o forma discutidas.
        datos, _motivo = comun.cargar_estatico(seccion.ARCHIVO)
        textos = " ".join(c["texto"] for c in datos["citas"])
        self.assertNotIn("Venceréis", textos)
        self.assertNotIn("padres de nuestro porvenir", textos)


if __name__ == "__main__":
    unittest.main()
