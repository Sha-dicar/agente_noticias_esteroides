"""Tests de la sección lanzamientos (sin red: la descarga es falsa)."""

import unittest
from datetime import datetime, timezone

from secciones import lanzamientos


AHORA = datetime(2026, 12, 22, 6, 17, tzinfo=timezone.utc)


def lanzamiento(nombre, net, estado="Go", probabilidad=None, cohete=None, mision=None,
                lugar="Guiana Space Centre, French Guiana", precision="MIN"):
    """Un lanzamiento con la forma de Launch Library 2 (mode=normal), recortado."""
    return {
        "name": nombre,
        "net": net,
        "status": {"abbrev": estado},
        "net_precision": {"abbrev": precision},
        "probability": probabilidad,
        "rocket": {"configuration": {"full_name": cohete}} if cohete else None,
        "mission": {"name": mision} if mision else None,
        "pad": {"name": "ELA-4", "location": {"name": lugar}},
    }


DATOS = {
    "count": 4,
    "results": [
        lanzamiento("Electron | LOX'd & Loaded", "2026-12-23T01:45:00Z",
                    lugar="Rocket Lab Launch Complex 1, Mahia Peninsula, New Zealand"),
        lanzamiento("Ariane 62 | Metop-SG B1", "2026-12-23T00:36:00Z", probabilidad=90,
                    cohete="Ariane 62", mision="Metop-SG B1"),
        lanzamiento("Long March 2C | Unknown Payload", "2026-12-21T14:25:00Z",
                    estado="Success"),                                   # ya despegó
        lanzamiento("Vega-C | IRIDE 1", "2026-12-26T09:44:25Z", estado="TBC"),  # > 48 h
    ],
}


def contexto(datos=None, fallo=None):
    return {"hoy": AHORA.date(), "ahora": AHORA, "momento": "manana", "opciones": {},
            "descargar_json": lambda url: (None, fallo) if fallo else (datos, None)}


def hora_local(texto_iso):
    fecha = datetime.fromisoformat(texto_iso.replace("Z", "+00:00"))
    return fecha.astimezone().strftime("%H:%M")


class TestLanzamientos(unittest.TestCase):
    def test_caso_normal(self):
        resultado = lanzamientos.generar(contexto(DATOS))
        texto = resultado["texto"]
        self.assertEqual(resultado["avisos"], [])
        self.assertIn("<b>Ariane 62</b> · Metop-SG B1", texto)
        self.assertIn("Guiana Space Centre, French Guiana", texto)
        self.assertIn("90 % de buen tiempo", texto)
        self.assertIn("✅ confirmado", texto)
        self.assertIn(hora_local("2026-12-23T00:36:00Z"), texto)
        # Ordenados por hora: Ariane (00:36 UTC) antes que Electron (01:45 UTC).
        self.assertLess(texto.index("Ariane"), texto.index("Electron"))
        self.assertNotIn("Long March", texto)
        self.assertNotIn("Vega", texto)

    def test_sin_lanzamientos_en_48h(self):
        lejos = {"results": [lanzamiento("Vega-C | IRIDE 1", "2027-01-26T09:44:25Z")]}
        self.assertIsNone(lanzamientos.generar(contexto(lejos)))
        self.assertIsNone(lanzamientos.generar(contexto({"results": []})))

    def test_red_caida_y_limite(self):
        resultado = lanzamientos.generar(contexto(fallo="timeout"))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["Launch Library: timeout"])
        resultado = lanzamientos.generar(contexto(fallo="HTTP 429"))
        self.assertIn("límite de peticiones", resultado["avisos"][0])

    def test_datos_mal_formados(self):
        raros = {"results": [None, 3, {"net": "mañana"}, {"name": None, "net": None},
                             {"net": "2026-12-22T10:00:00Z", "probability": "alta",
                              "status": "Go", "rocket": [], "pad": "aquí"}]}
        texto = lanzamientos.generar(contexto(raros))["texto"]
        # El último tiene fecha válida: sale con valores por defecto.
        self.assertIn("Cohete sin nombre", texto)
        self.assertNotIn("buen tiempo", texto)
        resultado = lanzamientos.generar(contexto(["no", "es", "un", "dict"]))
        self.assertIn("formato inesperado", resultado["avisos"][0])

    def test_escapa_html(self):
        datos = {"results": [lanzamiento("<script> | a&b", "2026-12-22T10:00:00Z",
                                         lugar="<Pad>")]}
        texto = lanzamientos.generar(contexto(datos))["texto"]
        self.assertIn("&lt;script&gt;", texto)
        self.assertIn("a&amp;b", texto)
        self.assertIn("&lt;Pad&gt;", texto)
        self.assertNotIn("<script>", texto)

    def test_precision_de_dia_sin_hora(self):
        datos = {"results": [lanzamiento("Starship | Vuelo", "2026-12-23T12:00:00Z",
                                         precision="DAY", estado="TBD")]}
        texto = lanzamientos.generar(contexto(datos))["texto"]
        self.assertIn("🕐 mañana", texto)
        self.assertNotIn(" a las ", texto)
        self.assertIn("fecha provisional", texto)


class TestRobustez(unittest.TestCase):
    """La sección nunca debe lanzar excepciones, venga lo que venga."""

    RAROS = [None, [], {}, "", "x", 5, 3.5, True, float("nan"), float("inf"), ["a"], {"a": 1}]

    def test_campos_de_tipos_inesperados(self):
        for raro in self.RAROS:
            with self.subTest(raro=raro):
                resultado = lanzamientos.generar(contexto({"results": raro}))
                self.assertTrue(resultado is None or isinstance(resultado, dict))
                datos = {"results": [{"net": "2026-12-20T12:00:00Z", "name": raro,
                                      "rocket": raro, "mission": raro, "pad": raro,
                                      "status": raro, "probability": raro,
                                      "net_precision": raro}]}
                resultado = lanzamientos.generar(contexto(datos))
                self.assertTrue(resultado is None or isinstance(resultado, dict))
                if resultado and resultado.get("texto"):
                    # Un diccionario mal colocado no debe salir como "{'a': 1}".
                    self.assertNotIn("{", resultado["texto"])
                    self.assertNotIn("nan", resultado["texto"])


if __name__ == "__main__":
    unittest.main()
