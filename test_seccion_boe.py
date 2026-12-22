"""Tests de la sección boe (sin red).

La API del BOE exige la cabecera Accept, así que la sección usa su propia
función de descarga (`descargar_json_boe`) en vez de ctx["descargar_json"].
Por eso aquí se sustituye esa función con unittest.mock.

Ejecutar: .venv/Scripts/python -B -m unittest test_seccion_boe -q
"""

import http.client
import io
import json
import unittest
import urllib.error
from datetime import date, datetime
from unittest import mock

from secciones import boe


LUNES = date(2026, 12, 21)


def item(titulo, ident="BOE-A-2026-1"):
    return {"identificador": ident, "titulo": titulo,
            "url_html": f"https://www.boe.es/diario_boe/txt.php?id={ident}"}


def sumario(secciones):
    """Imita la estructura real: data → sumario → diario → seccion → ..."""
    return {"status": {"code": "200", "text": "ok"},
            "data": {"sumario": {"metadatos": {"publicacion": "BOE"},
                                 "diario": [{"numero": "315", "seccion": secciones}]}}}


# Basado en títulos reales del BOE de diciembre de 2026.
SUMARIO_NORMAL = sumario([
    {"codigo": "1", "nombre": "I. Disposiciones generales", "departamento": [
        {"codigo": "1", "nombre": "MINISTERIO DE HACIENDA", "epigrafe": [
            {"nombre": "Impuestos", "item": item(  # objeto suelto, no lista
                "Orden HAC/1366/2026, de 11 de diciembre, sobre delegación de la "
                "gestión censal del Impuesto sobre Actividades Económicas.", "BOE-A-1")},
        ]},
    ]},
    {"codigo": "3", "nombre": "III. Otras disposiciones", "departamento": [
        {"codigo": "2", "nombre": "MINISTERIO DE VIVIENDA", "epigrafe": [
            {"nombre": "Convenios", "item": [
                item("Resolución de 9 de diciembre de 2026, de la Dirección General de "
                     "Vivienda y Suelo, por la que se publica el Convenio para el Plan "
                     "Estatal de Vivienda 2026-2030.", "BOE-A-2"),
                item("Resolución de la Dirección General de Vivienda, por la que se "
                     "publica un convenio de carreteras.", "BOE-A-3"),
                item("Resolución por la que se convocan BECAS de formación <script>.", "BOE-A-4"),
            ]},
        ]},
    ]},
    # Sección IV (juzgados): se ignora aunque coincida la palabra.
    {"codigo": "4", "nombre": "IV. Administración de Justicia", "departamento": [
        {"codigo": "3", "nombre": "JUZGADOS", "item": [item("Edicto sobre ayudas", "BOE-B-1")]},
    ]},
])


def contexto(opciones=None, hoy=LUNES):
    return {
        "hoy": hoy,
        "ahora": datetime(hoy.year, hoy.month, hoy.day, 7, 17),
        "momento": "manana",
        "descargar_json": lambda url: (None, "no debe usarse"),
        "descargar_texto": lambda url: (None, "no debe usarse"),
        "opciones": opciones or {},
    }


def generar_con(respuesta, opciones=None, hoy=LUNES):
    """Ejecuta la sección sustituyendo la descarga por `respuesta`."""
    with mock.patch.object(boe, "descargar_json_boe", return_value=respuesta) as falsa:
        resultado = boe.generar(contexto(opciones, hoy))
    return resultado, falsa


class TestBoe(unittest.TestCase):
    def test_caso_normal(self):
        resultado, falsa = generar_con((SUMARIO_NORMAL, None))
        texto = resultado["texto"]
        self.assertIn("sumario/20261221", falsa.call_args[0][0])
        self.assertIn("<b>impuesto</b>", texto)
        self.assertIn('href="https://www.boe.es/diario_boe/txt.php?id=BOE-A-1"', texto)
        self.assertIn("Plan Estatal de Vivienda", texto)
        # "Vivienda" solo en el nombre del organismo: no cuenta.
        self.assertNotIn("carreteras", texto)
        # Las mayúsculas y tildes no impiden la coincidencia.
        self.assertIn("<b>becas</b>", texto)
        # La sección IV se ignora.
        self.assertNotIn("Edicto", texto)
        self.assertEqual(resultado["avisos"], [])

    def test_titulo_corto_quita_el_organismo(self):
        titulo = ("Resolución de 9 de diciembre de 2026, de la Dirección General de "
                  "Vivienda y Suelo, por la que se publica el Convenio.")
        self.assertEqual(boe.titulo_corto(titulo),
                         "Resolución de 9 de diciembre de 2026: se publica el Convenio.")
        self.assertEqual(boe.titulo_corto("Orden sobre ayudas."), "Orden sobre ayudas.")

    def test_escapado_html(self):
        texto = generar_con((SUMARIO_NORMAL, None))[0]["texto"]
        self.assertIn("&lt;script&gt;", texto)
        self.assertNotIn("<script>", texto)

    def test_palabras_de_opciones_y_limite(self):
        muchos = sumario([{"codigo": "3", "departamento": [{"epigrafe": [{"item": [
            item(f"Orden sobre ayudas número {n}", f"BOE-A-{n}") for n in range(8)
        ]}]}]}])
        resultado, _ = generar_con((muchos, None), {"palabras": ["Ayudas"]})
        texto = resultado["texto"]
        self.assertEqual(texto.count("• "), boe.MAXIMO_RESULTADOS)
        self.assertIn("y 3 más", texto)
        self.assertIn("https://www.boe.es/boe/dias/2026/12/21/", texto)

    def test_sin_coincidencias(self):
        resultado, _ = generar_con((SUMARIO_NORMAL, None), {"palabras": ["astronautas"]})
        self.assertIsNone(resultado)

    def test_domingo_no_descarga(self):
        resultado, falsa = generar_con((SUMARIO_NORMAL, None), hoy=date(2026, 12, 20))
        self.assertIsNone(resultado)
        falsa.assert_not_called()

    def test_sin_boe_404(self):
        self.assertIsNone(generar_con((None, None))[0])

    def test_red_caida(self):
        resultado, _ = generar_con((None, "Error de conexión: timed out"))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["Error de conexión: timed out"])

    def test_datos_raros(self):
        for raro in ([], "x", {"data": None}, {"data": {"sumario": {"diario": "x"}}},
                     sumario([{"codigo": "3", "departamento": [{"epigrafe": [{"item": [{"titulo": 5}]}]}]}])):
            resultado, _ = generar_con((raro, None))
            self.assertIsNone(resultado["texto"], raro)
            self.assertIn("formato inesperado", resultado["avisos"][0])

    def test_descarga_pide_json_y_404_es_none(self):
        """La función propia envía Accept: application/json y trata el 404."""
        respuesta = mock.MagicMock()
        respuesta.read.return_value = json.dumps(SUMARIO_NORMAL).encode()
        respuesta.__enter__.return_value = respuesta
        with mock.patch("urllib.request.urlopen", return_value=respuesta) as abrir:
            datos, motivo = boe.descargar_json_boe("https://www.boe.es/x")
        peticion = abrir.call_args[0][0]
        self.assertEqual(peticion.get_header("Accept"), "application/json")
        self.assertEqual(abrir.call_args[1]["timeout"], 15)
        self.assertIsNone(motivo)
        self.assertIn("data", datos)

        error = urllib.error.HTTPError("u", 404, "Not Found", {}, io.BytesIO(b""))
        with mock.patch("urllib.request.urlopen", side_effect=error):
            self.assertEqual(boe.descargar_json_boe("https://www.boe.es/x"), (None, None))
        error = urllib.error.HTTPError("u", 500, "Error", {}, io.BytesIO(b""))
        with mock.patch("urllib.request.urlopen", side_effect=error):
            self.assertEqual(boe.descargar_json_boe("https://www.boe.es/x"), (None, "HTTP 500: Error"))


    def test_descarga_nunca_lanza(self):
        """Cortes a mitad de lectura, URLs raras, JSON anidadísimo o enorme."""
        def respuesta_con(datos=None, error=None):
            respuesta = mock.MagicMock()
            if error:
                respuesta.read.side_effect = error
            else:
                respuesta.read.side_effect = lambda n=-1: datos[:n]
            respuesta.__enter__.return_value = respuesta
            return respuesta

        casos = [
            mock.Mock(return_value=respuesta_con(error=http.client.IncompleteRead(b"ab"))),
            mock.Mock(side_effect=http.client.HTTPException("raro")),
            mock.Mock(side_effect=ValueError("url rara")),
            mock.Mock(side_effect=urllib.error.URLError(TimeoutError())),
            mock.Mock(side_effect=TimeoutError()),
            mock.Mock(return_value=respuesta_con(b"[" * 100000 + b"]" * 100000)),
            mock.Mock(return_value=respuesta_con(b"x" * (boe.LIMITE_BYTES + 10))),
            mock.Mock(return_value=respuesta_con(b"<html>no es json</html>")),
        ]
        for abrir in casos:
            with mock.patch("urllib.request.urlopen", abrir):
                datos, motivo = boe.descargar_json_boe("https://www.boe.es/x")
            self.assertIsNone(datos)
            self.assertTrue(motivo)

    def test_opciones_que_no_son_diccionario(self):
        for opciones in (None, 5, "x", {"palabras": 5}, {"palabras": {"a": 1}}):
            self.assertEqual(boe.palabras_validas(opciones), boe.PALABRAS_POR_DEFECTO)
        self.assertEqual(boe.palabras_validas({"palabras": "becas"}), ["becas"])

    def test_enlace_javascript_no_se_cuela(self):
        datos = sumario([{"codigo": "1", "departamento": [{"item": [
            {"titulo": "Orden por la que se convocan becas", "url_html": "javascript:alert(1)"},
        ]}]}])
        resultado, _ = generar_con((datos, None))
        self.assertNotIn("javascript", resultado["texto"])
        self.assertNotIn("<a ", resultado["texto"].split("\n")[1])

if __name__ == "__main__":
    unittest.main()
