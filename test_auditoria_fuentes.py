"""Auditoría de la descarga y limpieza de feeds (fuentes, descripciones, filtros).

Casos normales y límite que no estaban cubiertos. No hay red: se sustituye
urlopen por respuestas HTTP fabricadas en memoria.
"""

import gzip
import http.client
import io
import time
import unittest
import urllib.error
from unittest import mock

import deduplicacion
import descripciones
import filtros
import fuentes


URL = "https://blog.example.com/feed"


class _SocketFalso:
    """Lo mínimo que http.client necesita para leer una respuesta."""

    def __init__(self, contenido):
        self.contenido = contenido

    def makefile(self, *_args, **_kwargs):
        return io.BytesIO(self.contenido)


def respuesta_http(cuerpo, longitud=None):
    """Respuesta HTTP 200 auténtica de Python, con el Content-Length indicado."""
    longitud = len(cuerpo) if longitud is None else longitud
    cabecera = (
        f'HTTP/1.1 200 OK\r\nContent-Length: {longitud}\r\nETag: "v1"\r\n\r\n'
    ).encode()
    respuesta = http.client.HTTPResponse(_SocketFalso(cabecera + cuerpo))
    respuesta.begin()
    return respuesta


def item(titulo, numero=1):
    return (
        f"<item><title>{titulo}</title>"
        f"<link>https://blog.example.com/{numero}</link>"
        "<pubDate>Mon, 21 Dec 2026 10:00:00 GMT</pubDate></item>"
    )


def rss(*items):
    return (
        '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
        "<title>Blog</title>" + "".join(items) + "</channel></rss>"
    ).encode("utf-8")


def con_urlopen(**opciones):
    return mock.patch("fuentes.urllib.request.urlopen", **opciones)


class TestFallosDeRed(unittest.TestCase):
    """Cualquier fallo de red debe volver como motivo, nunca como excepción."""

    def test_cada_fallo_da_un_motivo_y_ningun_dato(self):
        casos = [
            (urllib.error.HTTPError(URL, 404, "Not Found", {}, None), 404, "HTTP 404"),
            (urllib.error.HTTPError(URL, 429, "Too Many", {}, None), 429, "HTTP 429"),
            (urllib.error.URLError(TimeoutError()), None, "Timeout"),
            (urllib.error.URLError("sin DNS"), None, "sin DNS"),
            (TimeoutError(), None, "Timeout"),
            (ConnectionResetError("cortada"), None, "cortada"),
            (http.client.InvalidURL("url rara"), None, "url rara"),
        ]
        for error, codigo_esperado, texto in casos:
            with self.subTest(error=repr(error)), con_urlopen(side_effect=error):
                datos, codigo, motivo = fuentes.descargar_datos(URL)
                self.assertIsNone(datos)
                self.assertEqual(codigo, codigo_esperado)
                self.assertIn(texto, motivo)

    def test_timeout_a_mitad_de_la_lectura(self):
        respuesta = respuesta_http(rss(item("Una")))
        respuesta.read = mock.Mock(side_effect=TimeoutError())
        with con_urlopen(return_value=respuesta):
            feed, motivo = fuentes.descargar_feed(URL)
        self.assertIsNone(feed)
        self.assertIn("Timeout", motivo)

    def test_304_sin_haberlo_pedido_es_un_error(self):
        # Si no enviamos ETag, un 304 no significa "ya lo tienes": sin datos
        # guardados, darlo por bueno ocultaría el fallo.
        error = urllib.error.HTTPError(URL, 304, "Not Modified", {}, None)
        with con_urlopen(side_effect=error):
            feed, motivo, meta = fuentes.descargar_feed_condicional(URL)
        self.assertIsNone(feed)
        self.assertIn("304", motivo)
        self.assertFalse(meta["sin_cambios"])

    def test_respuesta_completa_y_gzip_se_leen_igual(self):
        cuerpo = rss(item("Una"), item("Dos", 2))
        for datos in (cuerpo, gzip.compress(cuerpo)):
            with self.subTest(gzip=datos is not cuerpo), con_urlopen(
                return_value=respuesta_http(datos)
            ):
                feed, motivo = fuentes.descargar_feed(URL)
                self.assertIsNone(motivo)
                self.assertEqual([e.title for e in feed.entries], ["Una", "Dos"])

    def test_descarga_cortada_no_se_da_por_buena(self):
        # El servidor anuncia N bytes y la conexión se corta antes. Si se acepta
        # el trozo, además se guarda su ETag: la siguiente vez responde 304 y las
        # noticias que faltaban no se ven nunca.
        cuerpo = rss(item("Una"), item("Dos", 2), item("Tres", 3))
        trozo = cuerpo[: cuerpo.index(b"<title>Dos")]
        with con_urlopen(return_value=respuesta_http(trozo, len(cuerpo))):
            feed, motivo, _meta = fuentes.descargar_feed_condicional(URL)
        self.assertIsNotNone(motivo, "una descarga incompleta debe ser un fallo")
        self.assertIsNone(feed)


class TestAnalisisDelFeed(unittest.TestCase):
    def test_vacio_y_no_xml_dan_motivo(self):
        for datos in (b"", b"<html><body>Mantenimiento</body></html>", rss()):
            with self.subTest(datos=datos[:20]):
                feed, motivo = fuentes._analizar_feed_bytes(datos)
                self.assertIsNone(feed)
                self.assertTrue(motivo)

    def test_xml_cortado_con_entradas_sigue_siendo_valido(self):
        # Regla del proyecto: bozo solo invalida el feed si no hay entradas.
        datos = rss(item("Una"), item("Dos", 2))[:-20]
        feed, motivo = fuentes._analizar_feed_bytes(datos)
        self.assertIsNone(motivo)
        self.assertEqual(feed.entries[0].title, "Una")

    def test_un_emoji_mal_escapado_no_tira_todo_el_feed(self):
        # Algunos gestores escriben los emojis como dos entidades (la pareja
        # UTF-16). Una entrada así no puede dejar sin noticias a la fuente.
        for emoji in ("&#55357;&#56832;", "&#xD83D;&#xDE00;"):
            with self.subTest(emoji=emoji):
                datos = rss(item("Buena"), item(f"Gol {emoji} hoy", 2))
                feed, motivo = fuentes._analizar_feed_bytes(datos)
                self.assertIsNone(motivo)
                self.assertEqual(feed.entries[0].title, "Buena")


class TestLimpiarTexto(unittest.TestCase):
    def test_caso_normal(self):
        self.assertEqual(
            fuentes.limpiar_texto("<b>Hola</b> , mundo ( de verdad ) &amp; m&aacute;s"),
            "Hola, mundo (de verdad) & más",
        )

    def test_vacio_y_solo_etiquetas(self):
        for texto in (None, "", "<p></p>", "<!-- nada -->", "\u200b"):
            with self.subTest(texto=texto):
                self.assertEqual(fuentes.limpiar_texto(texto), "")

    def test_no_pega_un_nombre_que_empieza_por_punto(self):
        # Se quita el espacio antes de un signo de puntuación, pero en ".NET" el
        # punto es parte del nombre. Son titulares normales en IA y Datos.
        for texto in ("Microsoft lanza .NET 10", "Filtrado un archivo .env con claves"):
            with self.subTest(texto=texto):
                self.assertEqual(fuentes.limpiar_texto(texto), texto)


class TestHtmlConParrafos(unittest.TestCase):
    def test_br_y_bloques_autocerrados(self):
        self.assertEqual(
            fuentes.limpiar_texto_con_parrafos("Uno<br/>Dos<p/>Tres"),
            "Uno\nDos\n\nTres",
        )

    def test_autocerradas_dentro_de_script_no_cuentan(self):
        self.assertEqual(
            fuentes.limpiar_texto_con_parrafos(
                "Antes<style>p{}<br/></style><script>x('<br/>')</script> después"
            ),
            "Antes después",
        )

    def test_cierre_de_script_suelto_no_oculta_el_resto(self):
        self.assertEqual(
            fuentes.limpiar_texto_con_parrafos("</script>Texto visible"),
            "Texto visible",
        )

    def test_menor_que_suelto_se_conserva(self):
        self.assertEqual(
            fuentes.limpiar_texto_con_parrafos("El 3 < 5 y 7 > 2"), "El 3 < 5 y 7 > 2"
        )


class TestClavesYFechas(unittest.TestCase):
    def test_clave_enlace_ignora_seguimiento_fragmento_y_barra(self):
        self.assertEqual(
            fuentes.clave_enlace("HTTPS://Example.com/a/?utm_source=x&id=7&at_medium=RSS#c"),
            fuentes.clave_enlace("https://example.com/a?id=7"),
        )

    def test_clave_enlace_conserva_lo_que_distingue_dos_noticias(self):
        self.assertNotEqual(
            fuentes.clave_enlace("https://example.com/ver?id=1"),
            fuentes.clave_enlace("https://example.com/ver?id=2"),
        )

    def test_clave_enlace_sin_url_util(self):
        for url in (None, 5, "", "   ", fuentes.SIN_ENLACE, "http://[roto"):
            with self.subTest(url=url):
                self.assertIsNone(fuentes.clave_enlace(url))

    def test_fecha_en_utc_tambien_en_el_cambio_de_hora(self):
        # 25/10/2026 02:30 ocurre dos veces en Madrid: en UTC son dos instantes
        # distintos, separados una hora exacta.
        primera = {"published_parsed": time.struct_time((2026, 10, 25, 0, 30, 0, 6, 298, 0))}
        segunda = {"published_parsed": time.struct_time((2026, 10, 25, 1, 30, 0, 6, 298, 0))}
        self.assertEqual(fuentes.fecha_utc(segunda) - fuentes.fecha_utc(primera), 3600)

    def test_fecha_rota_usa_la_de_actualizacion(self):
        buena = time.gmtime(1_800_000_000)
        entrada = {"published_parsed": ("a", "b"), "updated_parsed": buena}
        self.assertEqual(fuentes.fecha_utc(entrada), 1_800_000_000)

    def test_titulo_con_solo_espacios_no_es_un_titulo(self):
        noticia = fuentes.normalizar_entrada(
            {"title": "&nbsp; "}, "Blog", "datos", "actualidad", "es",
            fuentes.limpiar_texto_con_parrafos,
        )
        self.assertEqual(noticia["titulo"], fuentes.SIN_TITULO)
        self.assertEqual(noticia["enlace"], fuentes.SIN_ENLACE)
        self.assertIsNone(fuentes.clave_titulo(noticia["titulo"]))

    def test_google_news_quita_solo_el_sufijo_del_medio(self):
        entrada = {"title": "Real Madrid - Betis - Marca", "source": {"title": "Marca"}}
        noticia = fuentes.normalizar_entrada_google_news(
            entrada, "futbol", "actualidad", "es", fuentes.limpiar_texto_con_parrafos
        )
        self.assertEqual(noticia["titulo"], "Real Madrid - Betis")
        self.assertEqual(noticia["fuente"], "Marca")


class TestDescripciones(unittest.TestCase):
    def test_coletillas_reales_se_quitan(self):
        for coletilla in ("Leer más", "Leer", "Seguir leyendo…", "Read more »"):
            with self.subTest(coletilla=coletilla):
                self.assertEqual(
                    descripciones.quitar_boilerplate(f"Texto útil. {coletilla}"),
                    "Texto útil.",
                )

    def test_no_corta_una_palabra_por_la_mitad(self):
        # "releer" y "volver más" contienen "leer" y "ver más" pero no son
        # coletillas: hoy queda "Un clásico que merece re".
        for texto in ("Un clásico que merece releer.", "El Betis no quiere volver más"):
            with self.subTest(texto=texto):
                self.assertEqual(descripciones.quitar_boilerplate(texto), texto)

    def test_no_quita_el_verbo_leer_de_una_frase(self):
        # Aquí "leer" es parte de la frase; quitarlo la deja sin terminar.
        for texto in ("Diez libros para leer", "Así aprende un niño a leer."):
            with self.subTest(texto=texto):
                self.assertEqual(descripciones.quitar_boilerplate(texto), texto)

    def test_leer_sin_punto_antes_se_quita(self):
        # Así acaban casi todas las descripciones de Marca y El Mundo.
        html = 'Luis Enrique recuerda a su hija Xana&nbsp;<a href="https://x.es">Leer</a>'
        texto = fuentes.limpiar_texto_con_parrafos(html)
        self.assertEqual(
            descripciones.quitar_boilerplate(texto),
            "Luis Enrique recuerda a su hija Xana",
        )

    def test_no_corta_frases_que_acaban_en_leer_o_ver_mas(self):
        for texto in ("Consejos para leer más", "Los fans quieren ver más."):
            with self.subTest(texto=texto):
                self.assertEqual(descripciones.quitar_boilerplate(texto), texto)

    def test_titulo_repetido_se_quita(self):
        self.assertEqual(
            descripciones.quitar_titulo_repetido(
                "Gana el Betis - Marca", "Gana el Betis. Marca. Crónica", "Marca"
            ),
            "Crónica",
        )

    def test_titulo_que_es_solo_el_principio_de_otra_palabra(self):
        # "Sora" no está repetido en "Soraya", ni "GPT-5" en "GPT-5.5".
        for titulo, descripcion in (
            ("Sora", "Soraya gana el premio"),
            ("GPT-5", "GPT-5.5 llega hoy"),
        ):
            with self.subTest(titulo=titulo):
                self.assertEqual(
                    descripciones.quitar_titulo_repetido(titulo, descripcion, "Blog"),
                    descripcion,
                )

    def test_medio_que_es_solo_el_principio_de_otra_palabra(self):
        # El medio es "Marca", pero lo que sigue al título es "Marcador".
        self.assertEqual(
            descripciones.quitar_titulo_repetido(
                "Derbi en Madrid", "Derbi en Madrid. Marcador final: 2-1", "Marca"
            ),
            "Marcador final: 2-1",
        )

    def test_enlace_roto_no_es_de_youtube(self):
        self.assertFalse(descripciones._es_enlace_de_youtube("http://[roto"))
        self.assertFalse(descripciones._es_enlace_de_youtube(None))


class TestFiltrosYMedios(unittest.TestCase):
    def test_noticia_sin_campos_no_se_descarta_ni_falla(self):
        for noticia in ({}, {"titulo": None, "enlace": None, "fuente": None}):
            with self.subTest(noticia=noticia):
                self.assertIsNone(filtros.motivo_descarte_contenido(noticia))
                self.assertFalse(filtros.esta_excluida(noticia, ["x"]))
                self.assertFalse(filtros.coincide_titulo_o_medio(noticia, ["x"]))

    def test_enlace_mal_formado_no_falla(self):
        noticia = {"titulo": "Normal", "enlace": "http://[roto", "categoria": "datos"}
        self.assertIsNone(filtros.motivo_descarte_contenido(noticia))

    def test_dominio_parecido_no_es_el_mismo(self):
        noticia = {"titulo": "Normal", "enlace": "https://noxataka.com/seleccion/x"}
        self.assertIsNone(filtros.motivo_descarte_contenido(noticia))

    def test_medio_con_valores_raros(self):
        self.assertEqual(deduplicacion._medio(None, "  El   País "), "el país")
        self.assertEqual(deduplicacion._medio("http://[roto", "Marca"), "marca")
        self.assertEqual(deduplicacion._medio("https://www.marca.com/a", "Otro"), "marca.com")

    def test_misma_historia_en_el_limite_de_48_horas(self):
        base = {"titulo": "Mbappé renueva contrato", "enlace": "https://a.es/1",
                "fuente": "A", "categoria": "futbol", "fecha": 1_800_000_000}
        otra = dict(base, enlace="https://b.es/1", fuente="B")
        justo = dict(otra, fecha=base["fecha"] - 48 * 3600)
        pasada = dict(otra, fecha=base["fecha"] - 48 * 3600 - 1)
        self.assertTrue(deduplicacion._misma_historia_noticias(base, justo))
        self.assertFalse(deduplicacion._misma_historia_noticias(base, pasada))


if __name__ == "__main__":
    unittest.main()
