"""Pruebas de la sección bulos (sin red, con feeds RSS inventados)."""

import unittest
from datetime import date, datetime, timedelta, timezone

import telegram_texto
from secciones import bulos as seccion


AHORA = datetime(2026, 12, 22, 15, 17, tzinfo=timezone(timedelta(hours=1)))


def fecha_rss(horas_antes):
    """Fecha RFC 822 (la de los RSS) de hace `horas_antes` horas."""
    momento = (AHORA - timedelta(hours=horas_antes)).astimezone(timezone.utc)
    return momento.strftime("%a, %d %b %Y %H:%M:%S +0000")


def item(titulo, enlace, horas_antes, etiquetas=()):
    categorias = "".join(f"<category>{e}</category>" for e in etiquetas)
    return (f"<item><title>{titulo}</title><link>{enlace}</link>"
            f"<pubDate>{fecha_rss(horas_antes)}</pubDate>{categorias}</item>")


def rss(*items):
    return ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
            "<title>Feed</title>" + "".join(items) + "</channel></rss>")


MALDITA = rss(
    item("No, esta foto no es de hoy", "https://maldita.es/malditobulo/20261222/foto/", 2),
    item("Bulo sobre la DANA", "https://maldita.es/desinfo/20261222/dana/", 3),
    item("Otro bulo viral", "https://maldita.es/desinfo/20261222/otro/", 4),
    item("Así funciona el algoritmo", "https://maldita.es/malditateexplica/20261222/x/", 1),
    item("Bulo antiguo", "https://maldita.es/malditobulo/20261220/viejo/", 30),
)
EFE = rss(
    item("El vídeo de Trump está manipulado", "https://verifica.efe.com/trump/", 5,
         ["Política", "Verificaciones"]),
    item("Entrevista a una verificadora", "https://verifica.efe.com/entrevista/", 1,
         ["Entrevistas"]),
)


def ctx(feeds=None, fallos=None, opciones=None):
    feeds = feeds if feeds is not None else {"maldita": MALDITA, "efe": EFE}
    fallos = fallos or {}
    urls = {seccion.FUENTES[c]["url"]: c for c in seccion.FUENTES}

    def descargar_texto(url):
        clave = urls[url]
        if clave in fallos:
            return None, fallos[clave]
        return feeds.get(clave, rss()), None

    return {"hoy": AHORA.date(), "ahora": AHORA, "momento": "tarde",
            "opciones": opciones or {}, "descargar_texto": descargar_texto,
            "descargar_json": None, "radar": None, "registro": None, "seguidos": []}


class PruebasBulos(unittest.TestCase):
    def test_normal(self):
        resultado = seccion.generar(ctx())
        texto = resultado["texto"]
        self.assertEqual(resultado["avisos"], [])
        self.assertEqual(texto.count("• "), 4)
        # EFE entra aunque Maldita tenga más: se reparte por turnos.
        self.assertIn("El vídeo de Trump está manipulado", texto)
        self.assertIn("EFE Verifica · hace 5 h", texto)
        self.assertIn("Maldita.es · hace 2 h", texto)
        self.assertNotIn("algoritmo", texto)      # no es un desmentido
        self.assertNotIn("Entrevista", texto)     # sin etiqueta Verificaciones
        self.assertNotIn("Bulo antiguo", texto)   # más de 24 h
        # Ordenadas de la más reciente a la más antigua.
        self.assertLess(texto.index("hace 2 h"), texto.index("hace 5 h"))
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)

    def test_horas_de_opciones(self):
        texto = seccion.generar(ctx(opciones={"horas": 48, "fuentes": ["maldita"]}))["texto"]
        self.assertIn("Bulo antiguo", texto)
        self.assertNotIn("EFE", texto)

    def test_sin_recientes_devuelve_none(self):
        self.assertIsNone(seccion.generar(ctx({"maldita": rss(), "efe": rss()})))

    def test_red_caida(self):
        resultado = seccion.generar(ctx(fallos={"maldita": "HTTP 500", "efe": "timeout"}))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(len(resultado["avisos"]), 2)
        # Si falla solo uno, sale el otro con su aviso.
        resultado = seccion.generar(ctx(fallos={"efe": "timeout"}))
        self.assertIn("Maldita.es", resultado["texto"])
        self.assertEqual(resultado["avisos"], ["EFE Verifica: timeout"])

    def test_datos_raros(self):
        raros = ["", "no es xml", "<rss><channel><item></item></channel></rss>",
                 rss("<item><title>Sin enlace</title></item>"),
                 rss(item("Enlace malo", "javascript:alert(1)/desinfo/", 1))]
        for raro in raros:
            self.assertIsNone(seccion.generar(ctx({"maldita": raro, "efe": raro})), raro)
        # Opciones con forma incorrecta: valores por defecto.
        resultado = seccion.generar(ctx(opciones={"fuentes": "x", "horas": "mucho"}))
        self.assertEqual(resultado["texto"].count("• "), 4)
        self.assertEqual(seccion.fuentes_pedidas({"fuentes": ["NEWTRAL", "nada"]}),
                         ["newtral"])

    def test_duplicados_entre_feeds(self):
        repetido = rss(item("Bulo repetido", "https://maldita.es/desinfo/1/", 1))
        texto = seccion.generar(ctx({"maldita": repetido, "efe": rss(
            item("Bulo repetido", "https://verifica.efe.com/1/", 1, ["Verificaciones"]))}))["texto"]
        self.assertEqual(texto.count("Bulo repetido"), 1)

    def test_escapado(self):
        feeds = {"maldita": rss(item("No, &lt;b&gt;esto&lt;/b&gt; &amp; aquello",
                                     "https://maldita.es/desinfo/x/?a=1&amp;b=2", 1))}
        texto = seccion.generar(ctx(feeds))["texto"]
        self.assertIn("&lt;b&gt;esto&lt;/b&gt; &amp; aquello", texto)
        self.assertIn('href="https://maldita.es/desinfo/x/?a=1&amp;b=2"', texto)


class PruebasRevisionBulos(unittest.TestCase):
    def test_que_sabemos_no_es_un_desmentido(self):
        """Maldita mete en /desinfo/ explicativos sobre hechos reales."""
        feeds = {"maldita": rss(
            item("Qué sabemos del SMS de GLS Spain avisando de un ciberataque",
                 "https://maldita.es/desinfo/20261221/gls/", 1),
            item("No, esta imagen de Feijóo es un montaje",
                 "https://maldita.es/desinfo/20261221/montaje/", 2)),
            "efe": rss(item("¿Qué sabemos de los drones incautados?",
                            "https://verifica.efe.com/drones/", 1, ["Verificaciones"]))}
        texto = seccion.generar(ctx(feeds))["texto"]
        self.assertIn("montaje", texto)
        self.assertNotIn("sabemos", texto)

    def test_opciones_y_ahora_absurdos(self):
        for horas in (float("inf"), float("-inf"), float("nan"), 10 ** 40, [], None):
            self.assertEqual(seccion.horas_pedidas({"horas": horas}),
                             seccion.horas_pedidas({"horas": horas}))
        self.assertEqual(seccion.horas_pedidas({"horas": float("inf")}),
                         seccion.HORAS_POR_DEFECTO)
        # `ahora` anterior a 1970 (en Windows astimezone falla): no rompe.
        for ahora in (datetime(1969, 1, 1), datetime.min, datetime.max, "x"):
            contexto = ctx()
            contexto["ahora"] = ahora
            resultado = seccion.generar(contexto)
            self.assertTrue(resultado is None or "texto" in resultado)

    def test_fechas_absurdas_en_el_feed(self):
        feeds = {"maldita": rss(
            "<item><title>Año uno</title><link>https://maldita.es/desinfo/1/</link>"
            "<pubDate>Mon, 01 Jan 0001 00:00:00 +0000</pubDate></item>",
            "<item><title>Año 9999</title><link>https://maldita.es/desinfo/2/</link>"
            "<pubDate>Fri, 31 Dec 9999 23:59:59 +0000</pubDate></item>")}
        self.assertIsNone(seccion.generar(ctx(feeds)))

    def test_feedparser_recibe_bytes_y_no_abre_rutas(self):
        """Una respuesta que parece una ruta local no se abre como archivo."""
        from unittest import mock
        with mock.patch.object(seccion.feedparser, "parse",
                               wraps=seccion.feedparser.parse) as espia:
            self.assertEqual(seccion.leer_entradas(__file__, seccion.FUENTES["maldita"]), [])
        self.assertTrue(hasattr(espia.call_args.args[0], "read"))


if __name__ == "__main__":
    unittest.main()
