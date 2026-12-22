"""Tests de la sección refran_del_dia (sin red, con datos inventados y el JSON real)."""

import re
import unittest
from datetime import date, datetime

import telegram_texto
from secciones import comun
from secciones import refran_del_dia as seccion


HOY = date(2026, 12, 22)
ETIQUETAS_PERMITIDAS = {"b", "i", "u", "s", "code", "pre", "a", "blockquote", "tg-spoiler"}


def ctx(hoy=HOY):
    return {"hoy": hoy, "ahora": datetime(2026, 12, 22, 23, 17), "momento": "noche",
            "opciones": {}, "radar": None, "registro": None, "seguidos": []}


def cargador(datos, motivo=None):
    """Imita a comun.cargar_estatico sin leer el disco."""
    return lambda _nombre: (datos, motivo)


def etiquetas(texto):
    return {e.lower() for e in re.findall(r"</?([a-zA-Z-]+)", texto)}


class TestRefranDelDia(unittest.TestCase):
    def test_normal(self):
        datos = {"refranes": [{"refran": "Más vale tarde que nunca.",
                               "significado": "Mejor con retraso que no hacerlo."}]}
        resultado = seccion.generar(ctx(), cargar=cargador(datos))
        self.assertEqual(
            resultado["texto"],
            "<blockquote><b>Más vale tarde que nunca.</b></blockquote>\n"
            "💡 <i>Mejor con retraso que no hacerlo.</i>",
        )
        self.assertEqual(resultado["avisos"], [])

    def test_mismo_refran_todo_el_dia_y_cambia_otro_dia(self):
        datos = {"refranes": [{"refran": f"Refrán {i}", "significado": "S"} for i in range(150)]}
        uno = seccion.generar(ctx(), cargar=cargador(datos))["texto"]
        dos = seccion.generar(ctx(), cargar=cargador(datos))["texto"]
        self.assertEqual(uno, dos)
        semana = {seccion.generar(ctx(date(2026, 12, d)), cargar=cargador(datos))["texto"]
                  for d in range(1, 15)}
        self.assertGreater(len(semana), 5)

    def test_archivo_que_no_se_puede_leer(self):
        resultado = seccion.generar(ctx(), cargar=cargador(None, "no se pudo leer"))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["no se pudo leer"])

    def test_datos_raros(self):
        datos = {"refranes": [None, 3, "x", {"refran": ""}, {"refran": "Sin significado"},
                              {"refran": 5, "significado": "x"},
                              {"refran": "  Vale  ", "significado": " Bien "}]}
        resultado = seccion.generar(ctx(), cargar=cargador(datos))
        self.assertEqual(resultado["texto"], "<blockquote><b>Vale</b></blockquote>\n💡 <i>Bien</i>")
        for raro in ({"refranes": "no"}, [], None, 5, {"otra": []}):
            with self.subTest(raro=raro):
                vacio = seccion.generar(ctx(), cargar=cargador(raro))
                self.assertIsNone(vacio["texto"])
                self.assertTrue(vacio["avisos"])

    def test_escapado(self):
        datos = [{"refran": "1 < 2 & <b>no</b>", "significado": "<script>x</script>"}]
        texto = seccion.generar(ctx(), cargar=cargador(datos))["texto"]
        self.assertIn("1 &lt; 2 &amp; &lt;b&gt;no&lt;/b&gt;", texto)
        self.assertIn("&lt;script&gt;", texto)

    def test_contexto_raro(self):
        datos = {"refranes": [{"refran": "A", "significado": "B"}]}
        for malo in (None, "hoy", 5, []):
            with self.subTest(malo=malo):
                resultado = seccion.generar({"hoy": malo}, cargar=cargador(datos))
                self.assertIsNone(resultado["texto"])
                self.assertTrue(resultado["avisos"])
        self.assertIsNone(seccion.generar("no es dict", cargar=cargador(datos))["texto"])
        con_datetime = seccion.generar({"hoy": datetime(2026, 12, 22, 9)}, cargar=cargador(datos))
        self.assertIn("<b>A</b>", con_datetime["texto"])


class TestArchivoReal(unittest.TestCase):
    """Comprueba el JSON de datos_estaticos/ que usa la sección de verdad."""

    def test_archivo_real(self):
        datos, motivo = comun.cargar_estatico(seccion.ARCHIVO)
        self.assertIsNone(motivo)
        refranes = seccion.refranes_validos(datos)
        self.assertEqual(len(refranes), len(datos["refranes"]), "hay entradas mal formadas")
        self.assertGreaterEqual(len(refranes), 140)
        textos = [r["refran"] for r in refranes]
        self.assertEqual(len(textos), len(set(textos)), "hay refranes repetidos")
        resultado = seccion.generar(ctx())
        texto = resultado["texto"]
        self.assertEqual(resultado["avisos"], [])
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)
        self.assertTrue(etiquetas(texto) <= ETIQUETAS_PERMITIDAS)
        for refran in refranes:
            self.assertLess(len(refran["refran"]), seccion.MAXIMO_REFRAN)
            self.assertLess(len(refran["significado"]), seccion.MAXIMO_SIGNIFICADO)

    def test_sin_casi_duplicados_y_bien_puntuados(self):
        # Repetidos aunque cambien tildes, mayúsculas o signos de puntuación.
        import re
        import unicodedata

        def normalizar(texto):
            sin_tildes = "".join(c for c in unicodedata.normalize("NFD", texto.lower())
                                 if unicodedata.category(c) != "Mn")
            return re.sub(r"[^a-z ]", "", sin_tildes).strip()

        datos, _motivo = comun.cargar_estatico(seccion.ARCHIVO)
        refranes = seccion.refranes_validos(datos)
        normalizados = [normalizar(r["refran"]) for r in refranes]
        self.assertEqual(len(normalizados), len(set(normalizados)))
        significados = [r["significado"] for r in refranes]
        self.assertEqual(len(significados), len(set(significados)))
        for entrada in refranes:
            with self.subTest(refran=entrada["refran"]):
                for campo in (entrada["refran"], entrada["significado"]):
                    self.assertTrue(campo[0].isupper(), campo)
                    self.assertTrue(campo.endswith("."), campo)
                    self.assertNotIn("  ", campo)
        # Forma correcta del refrán que estaba mal escrito ("Al que buen árbol…").
        textos = [r["refran"] for r in refranes]
        self.assertIn("Quien a buen árbol se arrima, buena sombra le cobija.", textos)


if __name__ == "__main__":
    unittest.main()
