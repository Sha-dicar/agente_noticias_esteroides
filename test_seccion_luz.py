"""Tests de la sección luz (sin red: la descarga se sustituye por datos falsos).

Ejecutar: .venv/Scripts/python -B -m unittest test_seccion_luz -q
"""

import unittest
from datetime import date, datetime

from secciones import luz


# Precios en €/MWh del 21/12/2026 tal como los dio la API real de REE.
PRECIOS_REALES = [
    174.87, 146.23, 143.3, 140.79, 143.85, 148.37, 149.17, 186.43,
    224.03, 223.03, 288.61, 250.0, 210.5, 190.2, 185.1, 200.3,
    230.4, 260.7, 285.9, 290.0, 298.0, 296.0, 260.0, 220.0,
]


def respuesta_ree(dia, precios, tipo="PVPC"):
    """Imita la forma de la respuesta real de apidatos.ree.es."""
    valores = [
        {"value": precio, "percentage": 0.5,
         "datetime": f"{dia.isoformat()}T{hora:02d}:00:00.000+01:00"}
        for hora, precio in enumerate(precios)
    ]
    return {
        "data": {"type": "Precios mercado peninsular en tiempo real", "id": "mer13"},
        "included": [
            {"type": tipo, "id": "1001", "attributes": {"title": tipo, "values": valores}},
            {"type": "Precio mercado spot", "id": "600",
             "attributes": {"values": [{"value": 1.0, "datetime": f"{dia}T00:00:00.000+01:00"}]}},
        ],
    }


def contexto(momento, respuesta=None, motivo=None):
    """ctx falso que guarda las URLs pedidas."""
    pedidas = []

    def descargar_json(url):
        pedidas.append(url)
        return respuesta, motivo

    ctx = {
        "hoy": date(2026, 12, 21),
        "ahora": datetime(2026, 12, 21, 7, 17),
        "momento": momento,
        "descargar_json": descargar_json,
        "descargar_texto": lambda url: (None, "no se usa"),
        "opciones": {},
    }
    return ctx, pedidas


class TestLuz(unittest.TestCase):
    def test_manana_precios_de_hoy(self):
        ctx, pedidas = contexto("manana", respuesta_ree(date(2026, 12, 21), PRECIOS_REALES))
        resultado = luz.generar(ctx)
        texto = resultado["texto"]
        self.assertIn("start_date=2026-12-21T00:00", pedidas[0])
        self.assertIn("Hoy, lunes 21 de diciembre", texto)
        # La hora más barata es las 3:00 (140,79 €/MWh = 0,141 €/kWh).
        self.assertIn("Más baratas: 3:00 (0,141), 2:00 (0,143), 4:00 (0,144)", texto)
        self.assertIn("Más caras: 20:00 (0,298), 21:00 (0,296)", texto)
        self.assertIn("Pon la lavadora a las 3:00", texto)
        # La hora más barata es de madrugada: se sugiere también una de día.
        self.assertIn("si la quieres de día", texto)
        self.assertEqual(resultado["avisos"], [])

    def test_noche_pide_mañana(self):
        manana = date(2026, 12, 22)
        ctx, pedidas = contexto("noche", respuesta_ree(manana, PRECIOS_REALES))
        resultado = luz.generar(ctx)
        self.assertIn("start_date=2026-12-22T00:00", pedidas[0])
        self.assertIn("Mañana, martes 22 de diciembre", resultado["texto"])

    def test_noche_sin_publicar(self):
        ctx, _ = contexto("noche", motivo="HTTP 502: Bad Gateway")
        resultado = luz.generar(ctx)
        self.assertIsNone(resultado["texto"])
        self.assertIn("aún no disponibles", resultado["avisos"][0])

    def test_red_caida(self):
        ctx, _ = contexto("manana", motivo="Timeout de 15 segundos.")
        resultado = luz.generar(ctx)
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["Timeout de 15 segundos."])

    def test_datos_vacios_o_raros(self):
        for raro in (None, {}, [], "texto", {"included": "no"},
                     respuesta_ree(date(2026, 12, 21), PRECIOS_REALES, tipo="Otro")):
            ctx, _ = contexto("manana", raro)
            resultado = luz.generar(ctx)
            self.assertIsNone(resultado["texto"], raro)
            self.assertTrue(resultado["avisos"])

    def test_valores_mal_formados_se_saltan(self):
        datos = respuesta_ree(date(2026, 12, 21), PRECIOS_REALES)
        valores = datos["included"][0]["attributes"]["values"]
        valores[0]["value"] = "<b>roto</b>"
        valores.append({"value": 1, "datetime": "<script>"})
        valores.append("no soy un diccionario")
        ctx, _ = contexto("manana", datos)
        texto = luz.generar(ctx)["texto"]
        # No aparece nada del texto externo raro: solo números formateados.
        self.assertNotIn("roto", texto)
        self.assertNotIn("<script>", texto)
        self.assertIn("Media del día", texto)

    def test_datos_incompletos(self):
        ctx, _ = contexto("manana", respuesta_ree(date(2026, 12, 21), PRECIOS_REALES[:5]))
        resultado = luz.generar(ctx)
        self.assertIsNone(resultado["texto"])
        self.assertIn("incompletos", resultado["avisos"][0])

    def test_contrato(self):
        self.assertEqual(luz.ID, "luz")
        self.assertEqual(luz.MOMENTOS, ("manana", "noche"))


    def test_cambio_de_hora_25_y_23_horas(self):
        """Los días del cambio de hora tienen 25 o 23 horas y no deben romper."""
        # Octubre: la hora 2:00 aparece dos veces (+02:00 y luego +01:00).
        octubre = date(2026, 10, 25)
        valores = []
        for hora, desfase in [(h, "+02:00") for h in range(3)] + [(h, "+01:00") for h in range(2, 24)]:
            valores.append({"value": 100.0 + hora, "datetime": f"2026-10-25T{hora:02d}:00:00.000{desfase}"})
        datos = respuesta_ree(octubre, [])
        datos["included"][0]["attributes"]["values"] = valores
        ctx, _ = contexto("manana", datos)
        ctx["hoy"] = octubre
        resultado = luz.generar(ctx)
        self.assertEqual(len(luz.precios_pvpc(datos, octubre)), 25)
        self.assertIn("Media del día", resultado["texto"])
        # Marzo: falta la hora 2:00 (23 horas).
        marzo = date(2026, 3, 29)
        precios = [100.0 + h for h in range(24)]
        datos = respuesta_ree(marzo, precios)
        datos["included"][0]["attributes"]["values"].pop(2)
        ctx, _ = contexto("manana", datos)
        ctx["hoy"] = marzo
        resultado = luz.generar(ctx)
        self.assertEqual(len(luz.precios_pvpc(datos, marzo)), 23)
        self.assertIn("Pon la lavadora a las 0:00", resultado["texto"])

    def test_values_que_no_es_lista_o_precios_nan(self):
        datos = respuesta_ree(date(2026, 12, 21), PRECIOS_REALES)
        datos["included"][0]["attributes"]["values"] = 5
        resultado = luz.generar(contexto("manana", datos)[0])
        self.assertIsNone(resultado["texto"])
        datos = respuesta_ree(date(2026, 12, 21), [float("nan")] * 24)
        resultado = luz.generar(contexto("manana", datos)[0])
        self.assertIsNone(resultado["texto"])
        self.assertIn("incompletos", resultado["avisos"][0])

if __name__ == "__main__":
    unittest.main()
