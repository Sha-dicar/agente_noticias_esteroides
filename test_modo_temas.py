"""Pruebas de obtener_noticias (modo temas) con mocks, sin red."""

import io
import sys
import time
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest import mock

import fuentes
import noticias


URL ="https://news.google.com/rss/search?q=tema"


def crear_entrada(titulo="Titular"):
    ahora = time.gmtime()
    return {
        "title": titulo,
        "link": "https://example.com/noticia",
        "published": "hoy",
        "published_parsed": ahora,
        "source": {"title": "Medio"},
        "summary": "Descripción breve.",
    }


def obtener(feed, motivo=None):
    """Llama a obtener_noticias con descargar_feed simulado."""
    salida = io.StringIO()
    with mock.patch(
        "noticias.fuentes.descargar_feed", return_value=(feed, motivo)
    ) as descargar, redirect_stdout(salida):
        resultado = noticias.obtener_noticias(URL, "mi tema")
    return resultado, salida.getvalue(), descargar


class TestObtenerNoticias(unittest.TestCase):
    def test_devuelve_las_entradas_del_feed(self):
        entradas = [crear_entrada("Uno"), crear_entrada("Dos")]
        feed = SimpleNamespace(entries=entradas, bozo=0)

        resultado, salida, descargar = obtener(feed)

        self.assertEqual(resultado, entradas)
        self.assertEqual(salida, "")
        descargar.assert_called_once_with(URL)

    def test_bozo_con_entradas_no_descarta_el_feed(self):
        entradas = [crear_entrada()]
        feed = SimpleNamespace(
            entries=entradas, bozo=1, bozo_exception=ValueError("mal formado")
        )

        resultado, salida, _ = obtener(feed)

        self.assertEqual(resultado, entradas)
        self.assertEqual(salida, "")

    def test_fallo_de_descarga_devuelve_lista_vacia_y_avisa(self):
        resultado, salida, _ = obtener(None, "HTTP 500: Server Error")

        self.assertEqual(resultado, [])
        self.assertIn("[mi tema]", salida)
        self.assertIn("HTTP 500: Server Error", salida)

    def test_feed_sin_entradas_informa_del_motivo(self):
        resultado, salida, _ = obtener(
            None, "el feed no contiene entradas utilizables."
        )

        self.assertEqual(resultado, [])
        self.assertIn("no contiene entradas utilizables", salida)

    def test_no_llama_directamente_a_feedparser(self):
        feed = SimpleNamespace(entries=[crear_entrada()], bozo=0)

        with mock.patch(
            "feedparser.parse",
            side_effect=AssertionError("No debe llamarse a feedparser."),
        ):
            resultado, _, _ = obtener(feed)

        self.assertEqual(len(resultado), 1)


class TestProcesarTema(unittest.TestCase):
    def test_muestra_las_noticias_recientes_con_bozo(self):
        feed = SimpleNamespace(
            entries=[crear_entrada("Titular reciente")],
            bozo=1,
            bozo_exception=ValueError("mal formado"),
        )
        salida = io.StringIO()

        with mock.patch(
            "noticias.fuentes.descargar_feed", return_value=(feed, None)
        ), redirect_stdout(salida):
            noticias.procesar_tema("mi tema", 7, 3, 300)

        texto = salida.getvalue()
        self.assertIn("=== Tema: mi tema ===", texto)
        self.assertIn("Titular reciente", texto)
        self.assertNotIn("No hay noticias", texto)

    def test_fallo_de_descarga_no_lanza_excepcion(self):
        salida = io.StringIO()

        with mock.patch(
            "noticias.fuentes.descargar_feed",
            return_value=(None, "Timeout de 15 segundos."),
        ), redirect_stdout(salida):
            noticias.procesar_tema("mi tema", 7, 3, 300)

        texto = salida.getvalue()
        self.assertIn("Timeout de 15 segundos.", texto)
        self.assertIn("No hay noticias de los últimos 7 días.", texto)


AHORA = 1_800_000_000
DIA = 86400


def fecha(hace_segundos):
    """Devuelve un struct_time UTC situado `hace_segundos` antes de AHORA."""
    return time.gmtime(AHORA - hace_segundos)


def entrada_google(titulo, hace_segundos=3600, **extra):
    entrada = {
        "title": titulo,
        "link": f"https://example.com/{titulo.lower().replace(' ', '-')}",
        "published": "fecha de prueba",
        "published_parsed": fecha(hace_segundos),
        "source": {"title": "Medio"},
        "summary": "",
    }
    entrada.update(extra)
    return entrada


def con_tiempo_fijo():
    return mock.patch("noticias.time.time", return_value=AHORA)


class TestConstruirUrl(unittest.TestCase):
    def test_codifica_espacios_tildes_y_ampersand(self):
        url = noticias.construir_url("Real Madrid & Barça")

        self.assertTrue(
            url.startswith("https://news.google.com/rss/search?q=")
        )
        self.assertIn("q=Real+Madrid+%26+Bar%C3%A7a&", url)

    def test_parametros_fijos(self):
        url = noticias.construir_url("tema")

        self.assertTrue(url.endswith("&hl=es&gl=ES&ceid=ES:es"))

    def test_el_tema_no_rompe_la_url(self):
        url = noticias.construir_url("a&b=c#d")

        self.assertNotIn("#", url)
        self.assertEqual(url.count("&hl="), 1)


class TestFiltrarPorFechaDelRadar(unittest.TestCase):
    """El radar filtra noticias normalizadas usando su campo "fecha"."""

    def filtrar(self, lista, dias=7):
        with con_tiempo_fijo():
            return noticias.filtrar_por_antigüedad(lista, dias)

    def test_conserva_lo_reciente_y_descarta_lo_antiguo(self):
        reciente = {"fecha": AHORA - DIA}
        antigua = {"fecha": AHORA - 10 * DIA}

        self.assertEqual(self.filtrar([reciente, antigua]), [reciente])

    def test_el_limite_exacto_se_conserva_y_un_segundo_antes_no(self):
        justo = {"fecha": AHORA - 7 * DIA}
        pasado = {"fecha": AHORA - 7 * DIA - 1}

        self.assertEqual(self.filtrar([justo, pasado]), [justo])

    def test_fecha_none_se_descarta(self):
        self.assertEqual(self.filtrar([{"fecha": None}]), [])

    def test_ignora_los_campos_crudos_de_feedparser(self):
        # Solo cuenta "fecha": una noticia normalizada ya no los lleva.
        noticia = {"fecha": None, "published_parsed": fecha(DIA)}

        self.assertEqual(self.filtrar([noticia]), [])

    def test_conserva_el_orden(self):
        lista = [
            {"titulo": "a", "fecha": AHORA - DIA},
            {"titulo": "b", "fecha": AHORA - 2 * DIA},
            {"titulo": "c", "fecha": AHORA - 3 * DIA},
        ]

        resultado = self.filtrar(lista)

        self.assertEqual([n["titulo"] for n in resultado], ["a", "b", "c"])

    def test_noticia_normalizada_no_lleva_fechas_crudas(self):
        entrada = {
            "title": "T",
            "link": "https://example.com/t",
            "published_parsed": fecha(DIA),
            "updated_parsed": fecha(DIA),
        }

        noticia = fuentes.normalizar_entrada(
            entrada, "F", "cat", "actualidad", "es", lambda texto: texto
        )

        self.assertNotIn("published_parsed", noticia)
        self.assertNotIn("updated_parsed", noticia)
        self.assertEqual(noticia["fecha"], AHORA - DIA)


class TestFiltrarPorAntiguedad(unittest.TestCase):
    """El modo temas filtra entradas crudas de feedparser con fecha_utc."""

    def filtrar(self, entradas, dias=7):
        with con_tiempo_fijo():
            return noticias.filtrar_por_antigüedad(
                entradas, dias, obtener_fecha=fuentes.fecha_utc
            )

    def test_conserva_lo_reciente_y_descarta_lo_antiguo(self):
        reciente = {"published_parsed": fecha(DIA)}
        antigua = {"published_parsed": fecha(10 * DIA)}

        self.assertEqual(self.filtrar([reciente, antigua]), [reciente])

    def test_el_limite_exacto_se_conserva_y_un_segundo_antes_no(self):
        justo = {"published_parsed": fecha(7 * DIA)}
        pasado = {"published_parsed": fecha(7 * DIA + 1)}

        self.assertEqual(self.filtrar([justo, pasado]), [justo])

    def test_usa_updated_si_no_hay_published(self):
        reciente = {"updated_parsed": fecha(DIA)}
        antigua = {"updated_parsed": fecha(30 * DIA)}

        self.assertEqual(self.filtrar([reciente, antigua]), [reciente])

    def test_published_tiene_prioridad_sobre_updated(self):
        entrada = {
            "published_parsed": fecha(30 * DIA),
            "updated_parsed": fecha(DIA),
        }

        self.assertEqual(self.filtrar([entrada]), [])

    def test_sin_fecha_se_omite(self):
        self.assertEqual(self.filtrar([{"title": "Sin fecha"}]), [])

    def test_la_fecha_se_interpreta_como_utc(self):
        # Una fecha de hace una hora debe conservarse sea cual sea la zona
        # horaria del sistema.
        entrada = {"published_parsed": fecha(3600)}

        self.assertEqual(self.filtrar([entrada], dias=1), [entrada])

    def test_conserva_el_orden(self):
        entradas = [
            {"title": "a", "published_parsed": fecha(DIA)},
            {"title": "b", "published_parsed": fecha(2 * DIA)},
            {"title": "c", "published_parsed": fecha(3 * DIA)},
        ]

        resultado = self.filtrar(entradas)

        self.assertEqual([e["title"] for e in resultado], ["a", "b", "c"])


class TestMostrarNoticias(unittest.TestCase):
    def mostrar(self, entradas, max_descripcion=400):
        salida = io.StringIO()
        with redirect_stdout(salida):
            noticias.mostrar_noticias(entradas, max_descripcion)
        return salida.getvalue()

    def test_muestra_todos_los_campos(self):
        entrada = entrada_google(
            "Titular &amp; más",
            summary="<p>Una descripción útil.</p>",
        )

        texto = self.mostrar([entrada])

        self.assertIn("1. Titular & más", texto)
        self.assertIn("Fuente: Medio", texto)
        self.assertIn("Fecha: fecha de prueba", texto)
        self.assertIn("Enlace: https://example.com/titular-&amp;-más", texto)
        self.assertIn("Descripción: Una descripción útil.", texto)

    def test_campos_ausentes_muestran_no_disponible(self):
        texto = self.mostrar([{}])

        self.assertIn("1. no disponible", texto)
        self.assertIn("Fuente: no disponible", texto)
        self.assertIn("Fecha: no disponible", texto)
        self.assertIn("Enlace: no disponible", texto)
        self.assertNotIn("Descripción:", texto)

    def test_usa_updated_si_no_hay_published(self):
        entrada = {"title": "T", "updated": "actualizada"}

        self.assertIn("Fecha: actualizada", self.mostrar([entrada]))

    def test_numera_las_noticias(self):
        texto = self.mostrar(
            [entrada_google("Primera"), entrada_google("Segunda")]
        )

        self.assertIn("1. Primera", texto)
        self.assertIn("2. Segunda", texto)

    def test_descripcion_que_repite_titulo_y_fuente_no_se_muestra(self):
        entrada = entrada_google("Titular", summary="Titular Medio")

        self.assertNotIn("Descripción:", self.mostrar([entrada]))

    def test_descripcion_larga_se_recorta(self):
        entrada = entrada_google("Titular", summary="palabra " * 100)

        texto = self.mostrar([entrada], max_descripcion=30)

        linea = [
            linea for linea in texto.splitlines() if "Descripción:" in linea
        ][0]
        self.assertTrue(linea.rstrip().endswith("…"))
        self.assertLess(len(linea), 80)


class TestProcesarTemaCompleto(unittest.TestCase):
    def procesar(self, entradas, dias=7, maximo=10, feed_ok=True):
        feed = SimpleNamespace(entries=entradas, bozo=0)
        salida = io.StringIO()
        with mock.patch(
            "noticias.fuentes.descargar_feed",
            return_value=(feed, None) if feed_ok else (None, "falla"),
        ), con_tiempo_fijo(), redirect_stdout(salida):
            noticias.procesar_tema("tema", dias, maximo, 300)
        return salida.getvalue()

    def test_max_recorta_despues_del_filtro_de_dias(self):
        entradas = [
            entrada_google("Antigua", 30 * DIA),
            entrada_google("Uno", 3600),
            entrada_google("Dos", 7200),
            entrada_google("Tres", 10800),
        ]

        texto = self.procesar(entradas, dias=7, maximo=2)

        self.assertIn("1. Uno", texto)
        self.assertIn("2. Dos", texto)
        self.assertNotIn("Tres", texto)
        self.assertNotIn("Antigua", texto)

    def test_conserva_el_orden_del_feed(self):
        entradas = [entrada_google("Zeta"), entrada_google("Alfa")]

        texto = self.procesar(entradas)

        self.assertLess(texto.index("1. Zeta"), texto.index("2. Alfa"))

    def test_sin_noticias_recientes_avisa_con_los_dias(self):
        texto = self.procesar([entrada_google("Vieja", 40 * DIA)], dias=5)

        self.assertIn("=== Tema: tema ===", texto)
        self.assertIn("No hay noticias de los últimos 5 días.", texto)

    def test_feed_fallido_no_lanza_excepcion(self):
        texto = self.procesar([], feed_ok=False)

        self.assertIn("No se pudo descargar el feed de noticias: falla", texto)
        self.assertIn("No hay noticias", texto)


class TestMainModoTemas(unittest.TestCase):
    def ejecutar(self, argumentos, respuestas):
        salida = io.StringIO()
        with mock.patch.object(
            sys, "argv", ["noticias.py"] + argumentos
        ), mock.patch(
            "noticias.fuentes.descargar_feed", side_effect=respuestas
        ) as descargar, mock.patch(
            "noticias.cargar_config"
        ) as cargar_config, mock.patch(
            "noticias.historial.cargar"
        ) as cargar_historial, mock.patch(
            "noticias.construir_radar"
        ) as construir_radar, con_tiempo_fijo(), redirect_stdout(salida):
            codigo = noticias.main()
        return {
            "codigo": codigo,
            "salida": salida.getvalue(),
            "descargar": descargar,
            "cargar_config": cargar_config,
            "cargar_historial": cargar_historial,
            "construir_radar": construir_radar,
        }

    def feed(self, *titulos):
        return (
            SimpleNamespace(
                entries=[entrada_google(titulo) for titulo in titulos],
                bozo=0,
            ),
            None,
        )

    def test_procesa_cada_tema_en_orden_y_devuelve_cero(self):
        contexto = self.ejecutar(
            ["tema uno", "tema dos"],
            [self.feed("Noticia uno"), self.feed("Noticia dos")],
        )

        salida = contexto["salida"]
        self.assertEqual(contexto["codigo"], 0)
        self.assertLess(
            salida.index("=== Tema: tema uno ==="),
            salida.index("=== Tema: tema dos ==="),
        )
        self.assertIn("Noticia uno", salida)
        self.assertIn("Noticia dos", salida)

    def test_construye_la_url_de_cada_tema(self):
        contexto = self.ejecutar(
            ["tema uno", "tema dos"], [self.feed("A"), self.feed("B")]
        )

        urls = [llamada.args[0] for llamada in contexto["descargar"].call_args_list]
        self.assertEqual(len(urls), 2)
        self.assertIn("q=tema+uno&", urls[0])
        self.assertIn("q=tema+dos&", urls[1])

    def test_no_usa_config_historial_ni_radar(self):
        contexto = self.ejecutar(["tema"], [self.feed("A")])

        contexto["cargar_config"].assert_not_called()
        contexto["cargar_historial"].assert_not_called()
        contexto["construir_radar"].assert_not_called()

    def test_respeta_max_y_dias(self):
        feed = (
            SimpleNamespace(
                entries=[
                    entrada_google("Uno", 3600),
                    entrada_google("Dos", 7200),
                    entrada_google("Vieja", 5 * DIA),
                ],
                bozo=0,
            ),
            None,
        )

        contexto = self.ejecutar(
            ["tema", "--max", "5", "--dias", "2"], [feed]
        )

        self.assertIn("Uno", contexto["salida"])
        self.assertIn("Dos", contexto["salida"])
        self.assertNotIn("Vieja", contexto["salida"])

        contexto = self.ejecutar(["tema", "--max", "1"], [feed])

        self.assertIn("Uno", contexto["salida"])
        self.assertNotIn("Dos", contexto["salida"])

    def test_un_tema_que_falla_no_impide_el_siguiente(self):
        contexto = self.ejecutar(
            ["malo", "bueno"],
            [(None, "HTTP 500: error"), self.feed("Noticia buena")],
        )

        self.assertEqual(contexto["codigo"], 0)
        self.assertIn("HTTP 500: error", contexto["salida"])
        self.assertIn("Noticia buena", contexto["salida"])

    def test_argumentos_invalidos_devuelven_uno_sin_descargar(self):
        for argumentos in (
            ["tema", "--max", "0"],
            ["tema", "--dias", "0"],
        ):
            with self.subTest(argumentos=argumentos):
                contexto = self.ejecutar(argumentos, [])

                self.assertEqual(contexto["codigo"], 1)
                contexto["descargar"].assert_not_called()


if __name__ == "__main__":
    unittest.main()
