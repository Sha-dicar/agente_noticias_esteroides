"""Pruebas de las tendencias de Google Trends (sin red: descargas simuladas)."""

import io
import unittest
from contextlib import redirect_stdout
from unittest import mock

import noticias
import telegram_envio
import telegram_texto
import tendencias
from test_noticias_telegram import crear_noticia, crear_radar, ejecutar_main


def noticia_xml(titulo, url, medio):
    return (
        "<ht:news_item>"
        f"<ht:news_item_title>{titulo}</ht:news_item_title>"
        "<ht:news_item_snippet/>"
        f"<ht:news_item_url>{url}</ht:news_item_url>"
        f"<ht:news_item_source>{medio}</ht:news_item_source>"
        "</ht:news_item>"
    )


def item_xml(busqueda, trafico, *noticias_xml):
    trafico_xml = (
        f"<ht:approx_traffic>{trafico}</ht:approx_traffic>"
        if trafico is not None
        else ""
    )
    return (
        "<item>"
        f"<title>{busqueda}</title>"
        f"{trafico_xml}"
        "<description/>"
        "<link>https://trends.google.com/trending/rss?geo=ES</link>"
        "<pubDate>Wed, 2 Dec 2026 11:40:00 -0800</pubDate>"
        f"{''.join(noticias_xml)}"
        "</item>"
    )


def feed_xml(*items):
    """RSS con la misma estructura que el de Google Trends (dic. 2026)."""
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<rss xmlns:atom="http://www.w3.org/2005/Atom" '
        'xmlns:ht="https://trends.google.com/trending/rss" version="2.0">'
        "<channel><title>Daily Search Trends</title>"
        f"{''.join(items)}"
        "</channel></rss>"
    ).encode("utf-8")


FEED_REAL = feed_xml(
    item_xml(
        "zamora valladolid",
        "200+",
        noticia_xml("Con ambición y humildad", "https://www.realvalladolid.es/a", "Real Valladolid CF"),
    ),
    item_xml(
        "barcelona - atlético madrid",
        "20000+",
        noticia_xml(
            "Barcelona - Atlético de Madrid, en vivo",
            "https://elpais.com/deportes/futbol/directo.html",
            "EL PAÍS",
        ),
        noticia_xml(
            "El once del Barça, con un cambio previsto",
            "https://www.mundodeportivo.com/once.html",
            "Mundo Deportivo",
        ),
    ),
    item_xml(
        "anfiteatro romano",
        "2000+",
        noticia_xml("200 cuerpos exhumados", "https://cadenaser.com/x", "Cadena SER"),
    ),
)


def descarga(datos=None, motivo=None):
    """Simula fuentes.descargar_datos: (datos, código HTTP, motivo)."""
    llamadas = []

    def descargar(url):
        llamadas.append(url)
        return datos, (None if motivo else 200), motivo

    descargar.llamadas = llamadas
    return descargar


class TestTraficoNumerico(unittest.TestCase):
    def test_formatos(self):
        self.assertEqual(tendencias.trafico_numerico("20000+"), 20000)
        self.assertEqual(tendencias.trafico_numerico("1,000+"), 1000)
        self.assertEqual(tendencias.trafico_numerico("200+"), 200)

    def test_sin_cifras_es_none(self):
        self.assertIsNone(tendencias.trafico_numerico(""))
        self.assertIsNone(tendencias.trafico_numerico("mucho"))
        self.assertIsNone(tendencias.trafico_numerico(None))


class TestExtraerTendencias(unittest.TestCase):
    def test_extrae_busqueda_trafico_y_primera_noticia(self):
        lista = tendencias.extraer_tendencias(FEED_REAL)

        self.assertEqual(len(lista), 3)
        barca = lista[1]
        self.assertEqual(barca["busqueda"], "barcelona - atlético madrid")
        self.assertEqual(barca["trafico"], 20000)
        # La primera noticia, no la última (feedparser se quedaba con esa).
        self.assertEqual(
            barca["noticia"],
            {
                "titulo": "Barcelona - Atlético de Madrid, en vivo",
                "enlace": "https://elpais.com/deportes/futbol/directo.html",
                "medio": "EL PAÍS",
            },
        )

    def test_salta_noticias_con_enlace_no_valido(self):
        datos = feed_xml(
            item_xml(
                "tema",
                "500+",
                noticia_xml("Mala", "javascript:alert(1)", "X"),
                noticia_xml("Sin servidor", "https://", "X"),
                noticia_xml("Con espacio", "https://ejemplo.es/mala ruta", "X"),
                noticia_xml("Puerto roto", "https://ejemplo.es:abc/x", "X"),
                noticia_xml("Buena &amp;quot;ok&amp;quot;", "https://ejemplo.es/buena", "Medio"),
            )
        )

        lista = tendencias.extraer_tendencias(datos)

        self.assertEqual(lista[0]["noticia"]["titulo"], 'Buena "ok"')

    def test_tendencia_sin_noticias_ni_trafico(self):
        lista = tendencias.extraer_tendencias(feed_xml(item_xml("sola", None)))

        self.assertEqual(
            lista, [{"busqueda": "sola", "trafico": None, "noticia": None}]
        )

    def test_ignora_entradas_sin_busqueda(self):
        datos = feed_xml(item_xml("", "100+"), item_xml("buena", "100+"))

        lista = tendencias.extraer_tendencias(datos)

        self.assertEqual([t["busqueda"] for t in lista], ["buena"])

    def test_xml_roto_lanza_parse_error(self):
        with self.assertRaises(tendencias.ET.ParseError):
            tendencias.extraer_tendencias(b"<rss><channel>")


class TestElegirTendencias(unittest.TestCase):
    def test_ordena_por_trafico_y_corta_en_el_maximo(self):
        lista = [
            {"busqueda": f"t{n}", "trafico": n * 100, "noticia": None}
            for n in range(1, 9)
        ]

        elegidas = tendencias.elegir_tendencias(lista)

        self.assertEqual(
            [t["busqueda"] for t in elegidas], ["t8", "t7", "t6", "t5", "t4"]
        )

    def test_trafico_ilegible_va_al_final_y_empate_respeta_el_orden(self):
        lista = [
            {"busqueda": "sin dato", "trafico": None, "noticia": None},
            {"busqueda": "a", "trafico": 500, "noticia": None},
            {"busqueda": "b", "trafico": 500, "noticia": None},
        ]

        elegidas = tendencias.elegir_tendencias(lista)

        self.assertEqual([t["busqueda"] for t in elegidas], ["a", "b", "sin dato"])

    def test_no_repite_la_misma_busqueda(self):
        lista = [
            {"busqueda": "NBA", "trafico": 900, "noticia": None},
            {"busqueda": "nba", "trafico": 800, "noticia": None},
            {"busqueda": "emiliano garcía-page", "trafico": 1000, "noticia": None},
            {"busqueda": "emiliano garcia page", "trafico": 500, "noticia": None},
        ]

        elegidas = tendencias.elegir_tendencias(lista)
        self.assertEqual(
            [t["busqueda"] for t in elegidas],
            ["emiliano garcía-page", "NBA"],
        )


class TestFormato(unittest.TestCase):
    def test_sin_tendencias_no_hay_mensaje(self):
        self.assertIsNone(tendencias.formatear_tendencias([]))

    def test_mensaje_completo(self):
        lista = tendencias.elegir_tendencias(
            tendencias.extraer_tendencias(FEED_REAL)
        )

        texto = tendencias.formatear_tendencias(lista)

        self.assertEqual(
            texto,
            "<b>🔎 De qué habla España hoy</b>\n"
            "\n"
            "1. <b>barcelona - atlético madrid</b> (20.000+ búsquedas)\n"
            '<a href="https://elpais.com/deportes/futbol/directo.html">'
            "Barcelona - Atlético de Madrid, en vivo</a> · EL PAÍS\n"
            "\n"
            "2. <b>anfiteatro romano</b> (2.000+ búsquedas)\n"
            '<a href="https://cadenaser.com/x">200 cuerpos exhumados</a>'
            " · Cadena SER\n"
            "\n"
            "3. <b>zamora valladolid</b> (200+ búsquedas)\n"
            '<a href="https://www.realvalladolid.es/a">Con ambición y '
            "humildad</a> · Real Valladolid CF",
        )

    def test_sin_trafico_ni_noticia_solo_la_busqueda(self):
        texto = tendencias.formatear_tendencias(
            [{"busqueda": "sola", "trafico": None, "noticia": None}]
        )

        self.assertTrue(texto.endswith("\n\n1. <b>sola</b>"))

    def test_escapa_html(self):
        texto = tendencias.formatear_tendencias(
            [
                {
                    "busqueda": "<b>x</b> & y",
                    "trafico": 100,
                    "noticia": {
                        "titulo": "A < B",
                        "enlace": 'https://e.es/?a=1&b="2"',
                        "medio": "M & M",
                    },
                }
            ]
        )

        self.assertIn("<b>&lt;b&gt;x&lt;/b&gt; &amp; y</b>", texto)
        self.assertIn('href="https://e.es/?a=1&amp;b=&quot;2&quot;"', texto)
        self.assertIn(">A &lt; B</a> · M &amp; M", texto)

    def test_recorta_titulos_largos(self):
        texto = tendencias.formatear_tendencias(
            [
                {
                    "busqueda": "x",
                    "trafico": 100,
                    "noticia": {
                        "titulo": "palabra " * 100,
                        "enlace": "https://e.es/",
                        "medio": "",
                    },
                }
            ]
        )

        titulo = texto.split('">')[1].split("</a>")[0]
        self.assertEqual(len(titulo), tendencias.MAXIMO_TITULO)
        self.assertTrue(titulo.endswith("…"))
        # Sin medio no se pone el separador.
        self.assertTrue(texto.endswith("</a>"))

    def test_cinco_tendencias_largas_caben_en_un_mensaje(self):
        lista = [
            {
                "busqueda": "búsqueda bastante larga " * 3,
                "trafico": 2000000,
                "noticia": {
                    "titulo": "título " * 60,
                    "enlace": "https://www.ejemplo.es/" + "a" * 150,
                    "medio": "Un medio con nombre largo",
                },
            }
            for _ in range(tendencias.MAXIMO_TENDENCIAS)
        ]

        texto = tendencias.formatear_tendencias(lista)

        self.assertLessEqual(
            telegram_texto.longitud_visible_html(texto),
            telegram_texto.LIMITE_TEXTO,
        )


class TestTendenciasDeHoy(unittest.TestCase):
    def test_descarga_la_url_de_espana(self):
        descargar = descarga(FEED_REAL)

        texto, aviso = tendencias.tendencias_de_hoy(descargar)

        self.assertEqual(
            descargar.llamadas, ["https://trends.google.com/trending/rss?geo=ES"]
        )
        self.assertIsNone(aviso)
        self.assertTrue(texto.startswith("<b>🔎 De qué habla España hoy</b>"))

    def test_fallo_de_descarga_es_un_aviso(self):
        texto, aviso = tendencias.tendencias_de_hoy(
            descarga(motivo="HTTP 429: Too Many Requests")
        )

        self.assertIsNone(texto)
        self.assertEqual(
            aviso, "Tendencias de Google: HTTP 429: Too Many Requests"
        )

    def test_xml_roto_es_un_aviso(self):
        texto, aviso = tendencias.tendencias_de_hoy(descarga(b"<html>no"))

        self.assertIsNone(texto)
        self.assertTrue(aviso.startswith("Tendencias de Google: XML inválido"))

    def test_feed_vacio_es_un_aviso(self):
        texto, aviso = tendencias.tendencias_de_hoy(descarga(feed_xml()))

        self.assertIsNone(texto)
        self.assertEqual(aviso, "Tendencias de Google: el feed no trae tendencias")


class TestIntegracionRadar(unittest.TestCase):
    def test_texto_de_hoy_muestra_el_aviso(self):
        salida = io.StringIO()
        with redirect_stdout(salida):
            texto = noticias.texto_tendencias_de_hoy(descarga(motivo="HTTP 500"))

        self.assertIsNone(texto)
        self.assertIn("Aviso: Tendencias de Google: HTTP 500", salida.getvalue())

    def test_el_mensaje_va_antes_del_resumen_y_no_es_obligatorio(self):
        mensajes = [
            {"tipo": "texto", "noticias": [{"titulo": "x"}]},
            {"tipo": "resumen", "noticias": []},
        ]
        noticias.anadir_mensaje_resultados(mensajes, "<b>R</b>")
        noticias.anadir_mensaje_resultados(mensajes, "<b>T</b>", "tendencias")

        self.assertEqual(
            [m.get("categoria") for m in mensajes],
            [None, "resultados", "tendencias", None],
        )
        self.assertFalse(mensajes[2]["obligatoria"])
        self.assertEqual(mensajes[2]["noticias"], [])

    def test_el_mensaje_de_tendencias_no_registra_noticias(self):
        mensajes = [{"tipo": "resumen", "noticias": [], "obligatoria": False}]
        noticias.anadir_mensaje_resultados(mensajes, "<b>T</b>", "tendencias")
        envios = [
            {"ok": True, "tipo": m["tipo"], "obligatoria": m["obligatoria"]}
            for m in mensajes
        ]

        self.assertEqual(
            telegram_envio.noticias_entregadas(mensajes, envios), []
        )

    def _simular(self, argumentos):
        radar = crear_radar([crear_noticia("Primera")])
        mensajes = [
            {
                "tipo": "resumen",
                "categoria": None,
                "noticias": [],
                "texto": "Resumen",
                "obligatoria": False,
            }
        ]
        with mock.patch(
            "noticias.tendencias.tendencias_de_hoy",
            return_value=("<b>🔎 De qué habla España hoy</b>", None),
        ) as tendencias_de_hoy:
            contexto = ejecutar_main(
                argumentos, radar, mensajes, [], devolver_contexto=True
            )
        return contexto, tendencias_de_hoy

    def test_main_con_tendencias_las_anade_en_la_simulacion(self):
        contexto, tendencias_de_hoy = self._simular(
            ["--telegram-simular", "--no-guardar", "--tendencias"]
        )

        self.assertEqual(contexto["codigo"], 0)
        tendencias_de_hoy.assert_called_once()
        self.assertIn("De qué habla España hoy", contexto["salida"])
        self.assertLess(
            contexto["salida"].index("De qué habla España hoy"),
            contexto["salida"].index("Resumen"),
        )

    def test_main_sin_la_opcion_no_las_pide(self):
        contexto, tendencias_de_hoy = self._simular(
            ["--telegram-simular", "--no-guardar"]
        )

        self.assertEqual(contexto["codigo"], 0)
        tendencias_de_hoy.assert_not_called()
        self.assertNotIn("De qué habla España hoy", contexto["salida"])


if __name__ == "__main__":
    unittest.main()
