"""Tests de la sección clasificacion (sin red: ctx falso con datos de ejemplo)."""

import datetime
import unittest

from secciones import clasificacion


def entrada(posicion, nombre, puntos, jugados=18, diferencia=0, corto=None):
    """Fila con la forma de la clasificación de ESPN (apis/v2)."""
    return {
        "team": {"displayName": nombre, "shortDisplayName": corto or nombre},
        "stats": [
            {"name": "gamesPlayed", "value": jugados},
            {"name": "pointDifferential", "value": diferencia},
            {"name": "points", "value": puntos},
            {"name": "rank", "value": posicion},
        ],
    }


def respuesta(filas):
    return {"children": [{"standings": {"entries": filas}}]}


# 20 equipos con el Real Madrid en 8.º puesto (fuera del top 5).
NOMBRES = [f"Equipo {n}" for n in range(1, 21)]
NOMBRES[7] = "Real Madrid"
LALIGA = respuesta(
    # Desordenadas a propósito: la sección debe ordenar por "rank".
    [entrada(i + 1, nombre, 60 - i * 2, diferencia=10 - i) for i, nombre in
     reversed(list(enumerate(NOMBRES)))]
)


def ctx_falso(respuestas, opciones=None):
    def descargar_json(url):
        for trozo, valor in respuestas.items():
            if trozo in url:
                return valor
        return None, "sin datos de prueba"

    hoy = datetime.date(2026, 12, 21)
    return {
        "hoy": hoy,
        "ahora": datetime.datetime.combine(hoy, datetime.time(7, 17)),
        "momento": "manana",
        "descargar_json": descargar_json,
        "descargar_texto": lambda url: (None, "no se usa"),
        "opciones": opciones or {},
        "seguidos": [],
    }


class ClasificacionTest(unittest.TestCase):
    def test_caso_normal(self):
        ctx = ctx_falso({"esp.1": (LALIGA, None), "eng.1": (LALIGA, None)})
        resultado = clasificacion.generar(ctx)
        texto = resultado["texto"]
        self.assertIn("<b>LaLiga</b>", texto)
        self.assertIn("<b>Premier League</b>", texto)
        bloque = texto.split("<b>Premier League</b>")[0]
        self.assertIn(" 1 Equipo 1        60 18  +10", bloque)
        self.assertIn(" 8 Real Madrid     46 18   +3 ⭐", bloque)
        self.assertIn("20 Equipo 20       22 18   -9", bloque)
        self.assertNotIn("Equipo 6 ", bloque)
        self.assertNotIn("Equipo 17", bloque)
        # Dos huecos: entre el 5.º y el Madrid, y entre el Madrid y el 18.º.
        self.assertEqual(bloque.count(" …"), 2)
        self.assertEqual(resultado["avisos"], [])

    def test_madrid_arriba_no_se_repite(self):
        filas = clasificacion.filas_resumidas(
            clasificacion.extraer_tabla(respuesta(
                [entrada(i + 1, "Real Madrid" if i == 1 else f"E{i}", 50 - i)
                 for i in range(20)])),
            ["Real Madrid"],
        )
        nombres = [f["nombre"] for f in filas if f]
        self.assertEqual(nombres.count("Real Madrid"), 1)
        self.assertEqual(len(nombres), 8)

    def test_equipos_extra_de_opciones(self):
        ctx = ctx_falso({"esp.1": (LALIGA, None), "eng.1": (None, "HTTP 500")},
                        opciones={"equipos": ["Equipo 12"]})
        texto = clasificacion.generar(ctx)["texto"]
        self.assertIn("Equipo 12 ", texto)
        self.assertIn("⭐", texto.split("Equipo 12")[1].split("\n")[0])

    def test_red_caida(self):
        resultado = clasificacion.generar(ctx_falso({}))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(len(resultado["avisos"]), 2)

    def test_datos_mal_formados(self):
        ctx = ctx_falso({
            "esp.1": ({"children": []}, None),
            "eng.1": (respuesta([None, {"team": "x"}, entrada(None, "Sin rank", 3)]), None),
        })
        resultado = clasificacion.generar(ctx)
        self.assertIsNone(resultado["texto"])
        self.assertTrue(all("vacía" in aviso for aviso in resultado["avisos"]))

    def test_escapa_html(self):
        datos = respuesta([entrada(1, "<i>Club</i> & Co", 10)])
        texto = clasificacion.generar(ctx_falso({"esp.1": (datos, None),
                                                 "eng.1": (datos, None)}))["texto"]
        self.assertIn("&lt;i&gt;Club&lt;/i&gt;", texto)
        self.assertNotIn("<i>Club", texto)

    def test_display_value_como_respaldo(self):
        fila = {"team": {"displayName": "X"},
                "stats": [{"name": "rank", "displayValue": "3"},
                          {"name": "points", "displayValue": "7"}]}
        tabla = clasificacion.extraer_tabla(respuesta([fila]))
        self.assertEqual((tabla[0]["posicion"], tabla[0]["pts"]), (3, 7))

    def test_tipos_inesperados_no_rompen(self):
        # json.loads acepta "Infinity": int(float("inf")) lanza OverflowError.
        infinito = entrada(1, "Infinito", 10)
        infinito["stats"][2]["value"] = float("inf")
        sin_lista = {"team": {"displayName": "Y"}, "stats": True}
        datos = respuesta([infinito, sin_lista, entrada(2, "Bueno", 5)])
        resultado = clasificacion.generar(ctx_falso({"esp.1": (datos, None),
                                                     "eng.1": (datos, None)},
                                                    opciones={"equipos": "Bueno"}))
        self.assertNotIn("Infinito", resultado["texto"])
        # "equipos" como texto suelto también vale (no se trocea por letras).
        self.assertIn("Bueno", resultado["texto"])
        self.assertIn("⭐", resultado["texto"])

    def test_pre_escapado_y_estrecho(self):
        datos = respuesta([entrada(1, "A<b>&\"'", 10)])
        texto = clasificacion.generar(ctx_falso({"esp.1": (datos, None),
                                                 "eng.1": (datos, None)}))["texto"]
        dentro = texto.split("<pre>")[1].split("</pre>")[0]
        self.assertNotIn("<", dentro)
        self.assertIn("A&lt;b&gt;&amp;", dentro)
        # Cabe en la pantalla de un móvil sin saltos de línea (~32 columnas).
        for linea in clasificacion.tabla_pre(clasificacion.filas_resumidas(
                clasificacion.extraer_tabla(LALIGA), ["Real Madrid"]), ["Real Madrid"]
        ).replace("<pre>", "").replace("</pre>", "").split("\n"):
            self.assertLessEqual(len(linea), 32)


if __name__ == "__main__":
    unittest.main()
