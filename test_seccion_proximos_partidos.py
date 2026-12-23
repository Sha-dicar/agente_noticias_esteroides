"""Tests de la sección proximos_partidos (sin red)."""

import unittest
from datetime import date, datetime

from secciones import proximos_partidos

HOY = date(2026, 12, 23)


def evento(fecha, local=(86, "Real Madrid"), visitante=(9, "Getafe"), liga="Spanish LALIGA", **extra):
    return {"date": fecha, "timeValid": True, "league": {"name": liga}, "competitions": [{
        "date": fecha, "competitors": [
            {"homeAway": "home", "team": {"id": str(local[0]), "displayName": local[1]}},
            {"homeAway": "away", "team": {"id": str(visitante[0]), "displayName": visitante[1]}},
        ]}], **extra}


def generar(eventos, motivo=None, **opciones):
    pedidas = []

    def descargar_json(url):
        pedidas.append(url)
        return ({"events": eventos} if isinstance(eventos, list) else eventos), motivo

    ctx = {"hoy": HOY, "ahora": datetime(2026, 12, 23, 7, 17),
           "descargar_json": descargar_json, "opciones": opciones}
    return proximos_partidos.generar(ctx), pedidas


class TestProximosPartidos(unittest.TestCase):
    def test_en_casa_y_fuera_por_orden_de_fecha(self):
        resultado, pedidas = generar([
            evento("2027-01-06T12:00Z", (5, "CE Europa"), (86, "Real Madrid"), "Spanish Copa del Rey"),
            evento("2027-01-03T12:00Z"),
        ])
        texto = resultado["texto"]
        self.assertIn("/teams/86/", pedidas[0])
        self.assertLess(texto.index("Getafe"), texto.index("CE Europa"))
        self.assertIn("🏠 <b>Getafe</b> · domingo 3 de enero", texto)
        self.assertIn("LaLiga <i>(en 11 días)</i>", texto)
        self.assertIn("✈️ <b>CE Europa</b>", texto)
        self.assertIn("Copa del Rey", texto)

    def test_hoy_y_manana(self):
        texto = generar([evento("2026-12-23T12:00Z"), evento("2026-12-24T12:00Z")])[0]["texto"]
        self.assertIn("(hoy)", texto)
        self.assertIn("(mañana)", texto)

    def test_hora_provisional_no_se_anuncia(self):
        texto = generar([evento("2027-01-17T12:00Z", timeValid=False)])[0]["texto"]
        self.assertIn("hora por fijar", texto)

    def test_ni_pasados_ni_demasiado_lejanos_ni_mas_de_los_pedidos(self):
        self.assertIsNone(generar([evento("2026-12-20T12:00Z"), evento("2027-03-01T12:00Z")])[0])
        muchos = [evento(f"2027-01-{d:02}T12:00Z") for d in range(1, 9)]
        self.assertEqual(generar(muchos)[0]["texto"].count("Getafe"), 4)
        self.assertEqual(generar(muchos, cuantos=2)[0]["texto"].count("Getafe"), 2)

    def test_datos_raros_no_rompen(self):
        raros = [None, 3, {}, {"competitions": []}, evento("ayer"), evento("2027-01-03"),
                 evento("2027-01-03T12:00Z", visitante=(9, "")), evento("2027-01-04T12:00Z", league=None)]
        texto = generar(raros)[0]["texto"]
        self.assertEqual(texto.count("Getafe"), 1)
        for datos in (None, [], {}, {"events": "x"}):
            self.assertIsNone(generar(datos)[0])

    def test_sin_red_avisa(self):
        self.assertEqual(generar(None, "timeout")[0]["avisos"], ["timeout"])

    def test_opciones_raras_y_nombre_escapado(self):
        resultado, pedidas = generar([evento("2027-01-03T12:00Z", visitante=(9, "<b>A&B"))],
                                     equipo="../x", cuantos=-1, nombre="<i>")
        self.assertIn("/teams/86/", pedidas[0])
        self.assertIn("&lt;b&gt;A&amp;B", resultado["texto"])
        self.assertIn("<b>&lt;i&gt;</b>", resultado["texto"])


if __name__ == "__main__":
    unittest.main()
