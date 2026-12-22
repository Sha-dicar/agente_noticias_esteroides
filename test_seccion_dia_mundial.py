"""Pruebas de la sección dia_mundial (sin red, con datos inventados)."""

import os
import tempfile
import unittest
from unittest import mock
from datetime import date, datetime

from secciones import comun
from secciones import dia_mundial as seccion


def ctx(hoy):
    return {"hoy": hoy, "ahora": datetime(hoy.year, hoy.month, hoy.day, 7, 17),
            "momento": "manana", "opciones": {}, "radar": None,
            "registro": None, "seguidos": []}


def cargador(datos, motivo=None):
    return lambda _nombre: (datos, motivo)


DATOS = {
    "fijos": {"12-21": ["Día Mundial del Baloncesto", "Día Mundial de la Meditación"]},
    "moviles": [
        {"nombre": "Día de la Madre en España", "mes": 5, "dia_semana": 6, "n": 1},
        {"nombre": "Último jueves de septiembre", "mes": 9, "dia_semana": 3, "n": -1},
    ],
}


class PruebasDiaMundial(unittest.TestCase):
    def test_normal_fijos(self):
        resultado = seccion.generar(ctx(date(2026, 12, 21)), cargar=cargador(DATOS))
        self.assertEqual(
            resultado["texto"],
            "• Día Mundial del Baloncesto\n• Día Mundial de la Meditación",
        )
        self.assertEqual(resultado["avisos"], [])

    def test_moviles(self):
        # 2026: el primer domingo de mayo es el día 3; el último jueves de septiembre, el 24.
        texto = seccion.generar(ctx(date(2026, 5, 3)), cargar=cargador(DATOS))["texto"]
        self.assertIn("Día de la Madre en España", texto)
        self.assertIsNone(seccion.generar(ctx(date(2026, 5, 10)), cargar=cargador(DATOS)))
        texto = seccion.generar(ctx(date(2026, 9, 24)), cargar=cargador(DATOS))["texto"]
        self.assertIn("Último jueves", texto)

    def test_fecha_regla(self):
        self.assertEqual(seccion.fecha_regla(2027, 5, 6, 1), date(2027, 5, 2))
        self.assertEqual(seccion.fecha_regla(2026, 11, 3, 4), date(2026, 11, 26))
        self.assertEqual(seccion.fecha_regla(2026, 1, 6, -1), date(2026, 1, 25))
        self.assertIsNone(seccion.fecha_regla(2026, 2, 0, 5))  # no hay quinto lunes

    def test_sin_nada_hoy(self):
        self.assertIsNone(seccion.generar(ctx(date(2026, 7, 1)), cargar=cargador(DATOS)))

    def test_archivo_que_falla(self):
        resultado = seccion.generar(ctx(date(2026, 12, 21)),
                                    cargar=cargador(None, "no se pudo leer"))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["no se pudo leer"])

    def test_datos_raros(self):
        datos = {"fijos": {"12-21": ["Bueno", 5, ""]},
                 "moviles": [{"nombre": "x", "mes": 13, "dia_semana": 0, "n": 1},
                             {"nombre": "y", "mes": True, "dia_semana": 0, "n": 1}, "z"]}
        resultado = seccion.generar(ctx(date(2026, 12, 21)), cargar=cargador(datos))
        self.assertEqual(resultado["texto"], "• Bueno")
        self.assertEqual(resultado["avisos"], ["5 entradas mal formadas en dia_mundial.json"])
        # Una lista en lugar de un diccionario no rompe nada.
        raro = seccion.generar(ctx(date(2026, 12, 21)), cargar=cargador([1, 2]))
        self.assertIsNone(raro["texto"])

    def test_escapado(self):
        datos = {"fijos": {"12-21": ["Día <b>R&D</b>"]}}
        texto = seccion.generar(ctx(date(2026, 12, 21)), cargar=cargador(datos))["texto"]
        self.assertEqual(texto, "• Día &lt;b&gt;R&amp;D&lt;/b&gt;")

    def test_archivo_real(self):
        datos, motivo = comun.cargar_estatico(seccion.ARCHIVO)
        self.assertIsNone(motivo)
        self.assertGreaterEqual(len(datos["fijos"]), 150)
        # Todas las claves son fechas MM-DD que existen.
        for clave in datos["fijos"]:
            mes, dia = (int(p) for p in clave.split("-"))
            date(2000, mes, dia)
        for regla in datos["moviles"]:
            self.assertIsNotNone(seccion.regla_valida(regla), regla)
        # Recorremos un año entero: nunca hay avisos de entradas rotas.
        dia = date(2027, 1, 1)
        while dia.year == 2027:
            resultado = seccion.generar(ctx(dia))
            if resultado is not None:
                self.assertEqual(resultado["avisos"], [])
            dia = date.fromordinal(dia.toordinal() + 1)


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
                resultado = seccion.generar(ctx(date(2026, 12, 21)))
        self.assertIsNone(resultado["texto"])
        self.assertIn("no se pudo leer", resultado["avisos"][0])

    def test_moviles_reales_varios_anios(self):
        # Fechas comprobadas a mano en el calendario de cada año.
        casos = [
            (date(2025, 5, 4), "Día de la Madre en España"),
            (date(2026, 5, 3), "Día de la Madre en España"),
            (date(2027, 5, 2), "Día de la Madre en España"),
            (date(2026, 1, 25), "Día Mundial contra la Lepra"),
            (date(2027, 1, 31), "Día Mundial contra la Lepra"),
            (date(2026, 3, 12), "Día Mundial del Riñón"),
            (date(2028, 3, 9), "Día Mundial del Riñón"),
            (date(2026, 11, 19), "Día Mundial de la Filosofía"),
            (date(2027, 11, 18), "Día Mundial de la Filosofía"),
            (date(2025, 11, 27), "Día de Acción de Gracias en Estados Unidos"),
            (date(2026, 11, 26), "Día de Acción de Gracias en Estados Unidos"),
            (date(2026, 9, 24), "Día Marítimo Mundial"),
        ]
        for dia, nombre in casos:
            resultado = seccion.generar(ctx(dia))
            self.assertIsNotNone(resultado, dia)
            self.assertIn(nombre, resultado["texto"], dia)
        # Y un día antes no sale.
        anterior = seccion.generar(ctx(date(2026, 5, 2)))
        self.assertTrue(anterior is None or "Madre" not in anterior["texto"])


if __name__ == "__main__":
    unittest.main()
