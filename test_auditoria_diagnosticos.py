"""Auditoría de comprobar_feeds.py y diagnostico_contenido.py (sin red)."""

import io
import os
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest import mock

import comprobar_feeds
import diagnostico_contenido as diagnostico


FUENTE = {"nombre": "Fuente", "url": "https://example.com/feed"}


def con_salida(funcion, *argumentos):
    """Llama a la función y devuelve (resultado, texto impreso)."""
    salida = io.StringIO()
    with redirect_stdout(salida):
        resultado = funcion(*argumentos)
    return resultado, salida.getvalue()


class ConArchivoTemporal(unittest.TestCase):
    def _archivo(self, contenido, codificacion="utf-8"):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        ruta = os.path.join(carpeta.name, "feeds.txt")
        with open(ruta, "w", encoding=codificacion) as archivo:
            archivo.write(contenido)
        return ruta


class TestLeerCandidatos(ConArchivoTemporal):
    def test_lee_validas_y_avisa_de_las_incompletas(self):
        ruta = self._archivo(
            "# comentario\n\n datos | SQLBI | https://a.es/f?x=1|2 \nsolo|dos\ndatos||https://b.es\n")
        candidatos, salida = con_salida(comprobar_feeds.leer_candidatos, ruta)
        # La URL puede llevar "|": solo separan los dos primeros.
        self.assertEqual(candidatos, [("datos", "SQLBI", "https://a.es/f?x=1|2")])
        self.assertIn("Línea 4 ignorada", salida)
        self.assertIn("Línea 5 ignorada", salida)

    def test_archivo_que_no_existe_o_no_se_puede_abrir(self):
        ruta = os.path.join(tempfile.gettempdir(), "no_existe_auditoria", "feeds.txt")
        candidatos, salida = con_salida(comprobar_feeds.leer_candidatos, ruta)
        self.assertIsNone(candidatos)
        self.assertIn("No se encontró", salida)
        with mock.patch("builtins.open", side_effect=PermissionError("denegado")):
            candidatos, salida = con_salida(comprobar_feeds.leer_candidatos, "x")
        self.assertIsNone(candidatos)
        self.assertIn("denegado", salida)

    def test_archivo_guardado_en_ansi_avisa_en_vez_de_romper(self):
        # Set-Content de PowerShell 5.1 guarda en ANSI (cp1252): la "ó" no es
        # UTF-8 válido. Un archivo ilegible es un aviso, no una traza.
        ruta = self._archivo("moviles|Xataka Móvil|https://a.es/f\n", "cp1252")
        candidatos, salida = con_salida(comprobar_feeds.leer_candidatos, ruta)
        self.assertIsNone(candidatos)
        self.assertIn("No se pudo leer", salida)


class TestCamposDelFeed(unittest.TestCase):
    def test_fecha_mas_reciente(self):
        vieja = {"published_parsed": time.struct_time((2026, 1, 1, 0, 0, 0, 3, 1, 0))}
        nueva = {"updated_parsed": time.struct_time((2028, 2, 29, 23, 5, 0, 1, 60, 0))}
        self.assertEqual(comprobar_feeds.fecha_mas_reciente([vieja, nueva]), "2028-02-29 23:05")
        # Una fecha ilegible no impide usar las demás.
        self.assertEqual(
            comprobar_feeds.fecha_mas_reciente([{"published_parsed": "ayer"}, vieja]),
            "2026-01-01 00:00")
        for entradas in ([], [{}], [{"published_parsed": None}]):
            self.assertEqual(comprobar_feeds.fecha_mas_reciente(entradas), "-")

    def test_campos_e_imagen(self):
        self.assertEqual(comprobar_feeds.campos_primera_entrada(None), "-")
        self.assertEqual(
            comprobar_feeds.campos_primera_entrada(
                {"summary": "x", "media_thumbnail": [{"url": "https://a.es/i.jpg"}]}),
            "summary, imagen 1a entrada: si")
        self.assertEqual(comprobar_feeds.campos_primera_entrada({"title": "x"}),
                         "-, imagen 1a entrada: no")

    def test_el_audio_de_un_podcast_no_es_una_imagen(self):
        # Los podcasts traen el MP3 en enclosures. El radar exige "image/...";
        # el diagnóstico no debe decir que hay imagen.
        entrada = {"enclosures": [{"href": "https://a.es/ep.mp3", "type": "audio/mpeg"}]}
        self.assertFalse(comprobar_feeds.tiene_imagen(entrada))

    def test_describir_bozo(self):
        describir = comprobar_feeds.describir_bozo
        self.assertEqual(describir(SimpleNamespace()), "sin detalle")
        self.assertEqual(describir(SimpleNamespace(bozo_exception=ValueError())), "ValueError")
        self.assertEqual(
            describir(SimpleNamespace(bozo_exception=ValueError("mal\n  cerrado"))),
            "ValueError: mal cerrado")


class TestComprobarFeed(unittest.TestCase):
    def _comprobar(self, datos=b"", **parche):
        with mock.patch("comprobar_feeds.fuentes.descargar_datos",
                        return_value=(datos, 200, None)):
            if parche:
                with mock.patch("comprobar_feeds.feedparser.parse", **parche):
                    return con_salida(comprobar_feeds.comprobar_feed, "c", "F", "https://a.es")
            return con_salida(comprobar_feeds.comprobar_feed, "c", "F", "https://a.es")

    def test_xml_defectuoso_con_entradas_es_ok_con_aviso(self):
        # feedparser recupera la entrada aunque falte cerrar el XML.
        grupo, salida = self._comprobar(
            b"<rss version='2.0'><channel><title>T</title><item><title>Uno</title></item>")
        self.assertEqual(grupo, "aviso")
        self.assertIn("1 entradas legibles", salida)

    def test_algo_que_no_es_un_feed_es_un_fallo(self):
        grupo, salida = self._comprobar(b"<html><body>Error & <b>mal</body>")
        self.assertEqual(grupo, "fallo")
        self.assertIn("Motivo:", salida)

    def test_excepcion_al_analizar_es_un_fallo(self):
        grupo, salida = self._comprobar(side_effect=RuntimeError("roto"))
        self.assertEqual(grupo, "fallo")
        self.assertIn("excepción al analizar el feed: roto", salida)


class TestMainComprobarFeeds(ConArchivoTemporal):
    def _main(self, ruta, **parche):
        with mock.patch("sys.argv", ["comprobar_feeds.py", "--archivo", ruta]), mock.patch(
            "comprobar_feeds.time.sleep"
        ) as dormir, mock.patch("comprobar_feeds.comprobar_feed", **parche) as comprobar:
            _, salida = con_salida(comprobar_feeds.main)
        return salida, comprobar, dormir

    def test_recorre_todos_aunque_uno_lance_una_excepcion(self):
        ruta = self._archivo("a|Uno|https://1.es\na|Dos|https://2.es\nb|Tres|https://3.es\n")
        salida, comprobar, dormir = self._main(
            ruta, side_effect=["ok", RuntimeError("sorpresa"), "aviso"])
        self.assertEqual(comprobar.call_count, 3)
        self.assertEqual(dormir.call_count, 2)  # Pausa entre feeds, no al empezar.
        self.assertIn("error inesperado: sorpresa", salida)
        self.assertIn("Resumen: 1 OK, 1 OK con aviso, 1 FALLO.", salida)
        self.assertIn("Con aviso: b/Tres.", salida)
        self.assertIn("Fallan: a/Dos.", salida)

    def test_todo_correcto(self):
        salida, _, _ = self._main(self._archivo("a|Uno|https://1.es\n"), return_value="ok")
        self.assertIn("Con aviso: ninguno.", salida)
        self.assertIn("Fallan: ninguno.", salida)

    def test_sin_candidatos_no_descarga_nada(self):
        salida, comprobar, _ = self._main(self._archivo("# vacío\n"))
        self.assertIn("no contiene feeds válidos", salida)
        comprobar.assert_not_called()


class TestLimpiezaDelDiagnostico(unittest.TestCase):
    def test_parrafos_saltos_y_etiquetas_ignoradas(self):
        limpio = diagnostico.limpiar_con_parrafos(
            "<p>Uno<br/>dos</p><script>var x;</script><p></p><p>Tres &amp; 4</p>")
        self.assertEqual(limpio, "Uno\ndos\n\nTres & 4")

    def test_textos_vacios(self):
        for texto in (None, "", "   ", 5, "<p> </p>"):
            with self.subTest(texto=texto):
                self.assertEqual(diagnostico.limpiar_con_parrafos(texto), "")

    def test_porcentaje_y_mediana_sin_datos(self):
        self.assertEqual(diagnostico.porcentaje(0, 0), "-")
        self.assertEqual(diagnostico.porcentaje(1, 3), "33.3%")
        self.assertEqual(diagnostico.formato_mediana(None), "-")


class TestCategoriaYMainDiagnostico(unittest.TestCase):
    CATEGORIA = {"titulo": "Datos", "fuentes": [
        {"nombre": "Buena", "url": "https://1.es"},
        {"nombre": "Caída", "url": "https://2.es"},
        {"nombre": "Rara", "url": "https://3.es"}]}

    def _feed(self):
        return SimpleNamespace(entries=[
            {"title": "Una", "summary": "x" * 250,
             "media_content": [{"url": "https://1.es/i.jpg", "type": "image/jpeg"}]},
            {"title": "Dos"}])

    def test_resume_la_categoria_aunque_fallen_fuentes(self):
        respuestas = [(self._feed(), None), (None, "HTTP 500"), RuntimeError("sorpresa")]
        with mock.patch.object(diagnostico.fuentes, "descargar_feed", side_effect=respuestas), \
                mock.patch.object(diagnostico.time, "sleep") as dormir:
            _, salida = con_salida(diagnostico.analizar_categoria, "datos", self.CATEGORIA)
        self.assertEqual(dormir.call_count, 2)
        self.assertIn("FALLO: HTTP 500", salida)
        self.assertIn("FALLO: error inesperado: sorpresa", salida)
        self.assertIn("fuentes: 3 (1 ok, 2 fallos); entradas: 2", salida)
        self.assertIn("con imagen de feed: 50.0%", salida)
        self.assertIn("sin imagen: 50.0%", salida)
        self.assertIn("descripciones vacías: 1", salida)
        self.assertIn(">200 con limpieza actual: 50.0%", salida)

    def test_categoria_sin_fuentes_o_sin_entradas(self):
        # Hay categorías que solo tienen temas (Google News), sin fuentes.
        _, salida = con_salida(
            diagnostico.analizar_categoria, "x", {"titulo": "Solo temas", "fuentes": []})
        self.assertIn("sin entradas para calcular porcentajes", salida)
        with mock.patch.object(diagnostico.fuentes, "descargar_feed",
                               return_value=(SimpleNamespace(entries=[]), None)):
            _, salida = con_salida(
                diagnostico.analizar_categoria, "x", {"titulo": "Vacía", "fuentes": [FUENTE]})
        self.assertIn("Descripción (mediana de caracteres): bruta -", salida)
        self.assertIn("sin entradas para calcular porcentajes", salida)

    def _main(self, *argumentos, datos=None, categorias=None):
        with mock.patch("sys.argv", ["diagnostico_contenido.py", *argumentos]), mock.patch.object(
            diagnostico.noticias, "cargar_config", return_value=datos
        ), mock.patch.object(
            diagnostico.noticias, "validar_config", return_value=categorias
        ), mock.patch.object(diagnostico, "analizar_categoria") as analizar:
            _, salida = con_salida(diagnostico.main)
        return salida, [llamada.args[0] for llamada in analizar.call_args_list]

    def test_main_analiza_todas_o_solo_la_pedida(self):
        categorias = {"a": {}, "b": {}}
        self.assertEqual(self._main(datos={}, categorias=categorias)[1], ["a", "b"])
        self.assertEqual(self._main("--categoria", "b", datos={}, categorias=categorias)[1], ["b"])

    def test_main_se_detiene_si_la_configuracion_o_la_categoria_no_valen(self):
        self.assertEqual(self._main(datos=None)[1], [])
        self.assertEqual(self._main(datos={}, categorias=None)[1], [])
        salida, analizadas = self._main("--categoria", "z", datos={}, categorias={"a": {}})
        self.assertIn("No existe la categoría 'z'", salida)
        self.assertEqual(analizadas, [])


if __name__ == "__main__":
    unittest.main()
