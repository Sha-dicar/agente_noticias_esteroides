"""Casos normales y límite del motor de secciones, sus utilidades y config.json."""

import copy
import io
import json
import os
import tempfile
import threading
import types
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime
from unittest import mock

import configuracion
import fuentes
import motor_secciones
import telegram_texto
from secciones import boe, comun


def seccion(id_, resultado):
    return types.SimpleNamespace(
        ID=id_, TITULO=id_, DESCRIPCION=id_, MOMENTOS=("manana",),
        generar=lambda ctx: resultado)


class TestAislamiento(unittest.TestCase):
    """Una sección rota nunca tumba el boletín (contrato de secciones/__init__)."""

    def test_resultados_deformes_no_tumban_a_las_demas(self):
        deformes = [
            5, "texto", [], {"texto": 5}, {"encuestas": "no"},
            {"texto": "a", "avisos": 7},
            {"texto": "a", "encuestas": ["no es un diccionario"]},
            {"texto": "a", "encuestas": [None]},
            {"texto": "a", "imagen": "https://[roto"},
            {"texto": "a", "imagen": 9},
        ]
        for deforme in deformes:
            with self.subTest(repr(deforme)):
                resultados, _ = motor_secciones.ejecutar(
                    [seccion("mala", deforme), seccion("buena", {"texto": "sigo aquí"})],
                    motor_secciones.crear_contexto(datetime(2026, 12, 23, 7, 17)))
                mensajes = motor_secciones.a_mensajes(resultados)
                self.assertIn("sigo aquí", "".join(m["texto"] for m in mensajes))

    def test_un_aviso_suelto_no_se_parte_en_letras(self):
        _, avisos = motor_secciones.ejecutar(
            [seccion("x", {"avisos": "API caída"})],
            motor_secciones.crear_contexto(datetime(2026, 12, 23, 7, 17)))
        self.assertLessEqual(len(avisos), 1)

    def test_cada_seccion_recibe_su_propia_copia_del_contexto(self):
        vistos = []

        def generar(ctx):
            vistos.append("basura" in ctx)
            ctx["basura"] = 1

        modulos = [seccion("a", None), seccion("b", None)]
        for modulo in modulos:
            modulo.generar = generar
        motor_secciones.ejecutar(modulos, motor_secciones.crear_contexto())
        self.assertEqual(vistos, [False, False])


class TestALaVez(unittest.TestCase):
    def test_salen_en_su_orden_aunque_la_primera_sea_la_mas_lenta(self):
        # La primera espera a que la última haya empezado: si no fueran a la
        # vez, se agotaría la espera y devolvería None.
        empezada = threading.Event()

        def lenta(ctx):
            return {"texto": "lenta"} if empezada.wait(5) else None

        def rapida(ctx):
            empezada.set()
            return {"texto": "rápida", "avisos": ["uno"]}

        modulos = [types.SimpleNamespace(ID=i, TITULO=i, generar=g)
                   for i, g in (("a", lenta), ("b", rapida))]
        resultados, avisos = motor_secciones.ejecutar(modulos, {})
        self.assertEqual([r["texto"] for r in resultados], ["lenta", "rápida"])
        self.assertEqual(avisos, ["b: uno"])


class TestMensajes(unittest.TestCase):
    def resultado(self, texto):
        return {"id": "x", "titulo": "T", "texto": texto, "imagen": None, "encuestas": []}

    def test_sin_resultados_no_hay_mensajes(self):
        self.assertEqual(motor_secciones.a_mensajes([]), [])

    def test_seccion_enorme_de_emojis_cabe_en_telegram(self):
        # Un emoji ocupa 2 unidades UTF-16: recortar por caracteres no basta.
        for texto in ("😀" * 5000, "😀 " * 5000, "&lt;" * 5000):
            with self.subTest(texto[:4]):
                for mensaje in motor_secciones.a_mensajes([self.resultado(texto)]):
                    self.assertLessEqual(
                        telegram_texto.longitud_visible_html(mensaje["texto"]),
                        telegram_texto.LIMITE_TEXTO)

    def test_al_recortar_una_cabecera_con_un_parrafo_enorme_queda_texto(self):
        # Quedarse solo con la cabecera tiraba 3.000 caracteres útiles.
        recortado = motor_secciones._recortar_lineas(
            "Cabecera\n" + "palabra " * 600, 3300)
        self.assertTrue(recortado.startswith("Cabecera\npalabra"))
        self.assertGreater(len(recortado), 3000)
        self.assertLessEqual(telegram_texto.unidades_utf16(recortado), 3300)

    def test_al_recortar_nunca_se_pasa_del_maximo(self):
        for texto in ("😀" * 500, "a\n" + "😀" * 500, "a\n" * 500, "x" * 500, "ab\n\n" * 200):
            for maximo in (20, 101, 300):
                with self.subTest(texto=texto[:4], maximo=maximo):
                    recortado = motor_secciones._recortar_lineas(texto, maximo)
                    self.assertLessEqual(telegram_texto.unidades_utf16(recortado), maximo)

    def test_al_recortar_se_conservan_las_lineas(self):
        texto = "\n".join(f"• línea {i} " + "x" * 60 for i in range(100))
        mensaje, = motor_secciones.a_mensajes([self.resultado(texto)])
        self.assertGreater(mensaje["texto"].count("\n"), 30)


class TestMomentos(unittest.TestCase):
    def test_fronteras_exactas(self):
        casos = [(0, 0, "manana"), (11, 59, "manana"), (12, 0, "tarde"),
                 (19, 59, "tarde"), (20, 0, "noche"), (23, 59, "noche")]
        for hora, minuto, esperado in casos:
            with self.subTest(f"{hora}:{minuto}"):
                self.assertEqual(motor_secciones.momento_de(
                    datetime(2026, 12, 23, hora, minuto)), esperado)

    def test_noche_retrasada_en_ano_nuevo(self):
        # El boletín del 31 de diciembre que llega a las 00:20 sigue siendo de 2026.
        casos = [(5, 59, date(2026, 12, 31)), (6, 0, date(2027, 1, 1))]
        for hora, minuto, esperado in casos:
            ctx = motor_secciones.crear_contexto(
                datetime(2027, 1, 1, hora, minuto), momento="noche")
            self.assertEqual(ctx["hoy"], esperado)

    def test_seleccion_con_espacios_mayusculas_y_repetidas(self):
        disponibles = {"a": seccion("a", None), "b": seccion("b", None)}
        elegidas, problemas = motor_secciones.seleccionar(
            disponibles, " B , b,, nada ", "manana", date(2026, 12, 23))
        self.assertEqual([m.ID for m in elegidas], ["b"])
        self.assertEqual(len(problemas), 1)


class TestComun(unittest.TestCase):
    def test_enlaces_imposibles_devuelven_none_sin_excepcion(self):
        for url in ("https://[roto", "http://[::1", "https://", "javascript:alert(1)",
                    "ftp://a.com", "", "  ", None, 5, "https://a.com/x y"):
            with self.subTest(url):
                self.assertIsNone(comun.url_segura(url))
        self.assertEqual(comun.enlace("https://[roto", "A & B"), "A &amp; B")
        self.assertEqual(comun.enlace("https://a.com/?a=1&b=2", "<x>"),
                         '<a href="https://a.com/?a=1&amp;b=2">&lt;x&gt;</a>')

    def test_numero(self):
        casos = [((1234.5, 1), "1.234,5"), ((-1234567,), "-1.234.567"), ((0,), "0"),
                 (("12.5", 1), "12,5"), ((None,), "?"), (("abc",), "?"),
                 # -0,3 redondeado es 0: "-0" no significa nada para el lector.
                 ((-0.3,), "0"), ((-0.04, 1), "0,0"),
                 # JSON de Python acepta NaN e Infinity: no son cifras legibles.
                 ((float("nan"),), "?"), ((float("inf"),), "?")]
        for argumentos, esperado in casos:
            with self.subTest(argumentos):
                self.assertEqual(comun.numero(*argumentos), esperado)

    def test_recortar_respeta_el_maximo(self):
        self.assertEqual(comun.recortar("justo", 5), "justo")
        self.assertEqual(comun.recortar(None, 5), "")
        for texto in ("palabra larga " * 9, "x" * 90, "😀" * 90):
            corto = comun.recortar(texto, 20)
            self.assertLessEqual(len(corto), 20)
            self.assertTrue(corto.endswith("…"))

    def test_json_con_bom_y_json_roto(self):
        # Algunas APIs públicas antiguas anteponen un BOM al JSON.
        with mock.patch("fuentes.descargar_datos",
                        return_value=(b'\xef\xbb\xbf{"a": 1}', 200, None)):
            self.assertEqual(comun.descargar_json("https://x"), ({"a": 1}, None))
        for cuerpo in (b"", b"<html>", b"[" * 200000):
            with mock.patch("fuentes.descargar_datos", return_value=(cuerpo, 200, None)):
                datos, motivo = comun.descargar_json("https://x")
            self.assertIsNone(datos)
            self.assertTrue(motivo)

    def test_fallo_de_red_devuelve_el_motivo(self):
        with mock.patch("fuentes.descargar_datos", return_value=(None, 503, "HTTP 503")):
            self.assertEqual(comun.descargar_json("https://x"), (None, "HTTP 503"))


class TestPalabrasDelBoe(unittest.TestCase):
    def titulos(self, palabra, *titulos):
        lista = [{"titulo": t} for t in titulos]
        return [d["titulo"] for _, d in boe.coincidencias(lista, [palabra])]

    def test_la_palabra_debe_empezar_igual(self):
        # "proposiciones" contiene "oposiciones" pero no habla de eso.
        self.assertEqual(self.titulos(
            "oposiciones", "Se convocan oposiciones", "Apertura de proposiciones"),
            ["Se convocan oposiciones"])

    def test_el_singular_encuentra_el_plural_y_no_importan_las_tildes(self):
        self.assertEqual(len(self.titulos(
            "impuesto", "Los IMPUESTOS especiales", "«Impuesto» nuevo", "Nada")), 2)
        self.assertEqual(len(self.titulos("educacion", "Ley de Educación")), 1)


class TestImagenesDiminutas(unittest.TestCase):
    """Casos vistos en una simulación real del 2026-12-23."""

    def imagenes(self, url):
        return fuentes.extraer_imagenes({"summary": f'<img src="{url}">'})

    def test_un_emoji_de_wordpress_no_es_la_foto_de_la_noticia(self):
        # WordPress cambia los emojis del texto por imágenes de 72x72.
        self.assertEqual(self.imagenes(
            "https://s.w.org/images/core/emoji/17.0.2/72x72/1f605.png"), [])

    def test_una_carpeta_con_tamano_grande_o_sin_ancho_se_acepta(self):
        # En El Confidencial "0x900" significa "alto 900, ancho automático".
        for url in ("https://e.com/1600x900/foto.jpg", "https://e.com/400x300/foto.jpg",
                    "https://e.com/0x237:2272x1515/0x900/foto.jpg"):
            with self.subTest(url):
                self.assertEqual(self.imagenes(url), [url])


class TestConfiguracion(unittest.TestCase):
    def cargar(self, contenido):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "config.json")
            with open(ruta, "wb") as archivo:
                archivo.write(contenido)
            salida = io.StringIO()
            with redirect_stdout(salida):
                datos = configuracion.cargar_config(ruta)
        return datos, salida.getvalue()

    def test_normal_y_con_bom(self):
        # El Bloc de notas y PowerShell 5.1 pueden guardar UTF-8 con BOM.
        texto = '{"a": "ñ"}'
        self.assertEqual(self.cargar(texto.encode())[0], {"a": "ñ"})
        self.assertEqual(self.cargar(texto.encode("utf-8-sig"))[0], {"a": "ñ"})

    def test_ilegible_explica_el_problema_sin_excepcion(self):
        for contenido in (b"", b"{", b"[]", b"null", '{"a": "ñ"}'.encode("cp1252"),
                          '{"a": 1}'.encode("utf-16")):
            with self.subTest(contenido):
                datos, salida = self.cargar(contenido)
                self.assertIsNone(datos)
                self.assertIn("config.json", salida)

    def test_no_existe(self):
        with redirect_stdout(io.StringIO()) as salida:
            self.assertIsNone(configuracion.cargar_config("no/existe.json"))
        self.assertIn("No se encontró", salida.getvalue())

    def test_cada_campo_incorrecto_se_rechaza(self):
        fuente = {"nombre": "F", "url": "https://f.com", "idioma": "es", "tipo": "analisis"}
        buena = {"c": {"titulo": "C", "fuentes": [fuente]}}
        self.assertEqual(configuracion.validar_config({"categorias": buena}, "r"), buena)
        cambios = [("titulo", ""), ("titulo", 3), ("max", 0), ("max", True), ("max", 1.5),
                   ("temas", "texto"), ("temas", [""]), ("temas_max", 0),
                   ("temas_orden", "azar"), ("temas_orden", []), ("temas_excluir", [1]),
                   ("fuentes", []), ("fuentes", None), ("fuentes", [None]),
                   ("fuentes", [dict(fuente, max=False)]),
                   ("fuentes", [dict(fuente, excluir="x")])]
        for campo, valor in cambios:
            mala = copy.deepcopy(buena)
            mala["c"][campo] = valor
            with self.subTest(campo=campo, valor=valor), \
                 redirect_stdout(io.StringIO()) as salida:
                self.assertIsNone(configuracion.validar_config({"categorias": mala}, "r"))
                self.assertIn("'c'", salida.getvalue())
        for categorias in (None, {}, [], {"c": 3}):
            with self.subTest(categorias), redirect_stdout(io.StringIO()):
                self.assertIsNone(configuracion.validar_config({"categorias": categorias}, "r"))

    def test_sin_fuentes_pero_con_temas_es_valida(self):
        datos = {"c": {"titulo": "C", "fuentes": [], "temas": ["IA"]}}
        self.assertEqual(configuracion.validar_config({"categorias": datos}, "r"), datos)


if __name__ == "__main__":
    unittest.main()
