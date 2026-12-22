"""Tests de la sección terremotos (sin red: la descarga es falsa)."""

import unittest
from datetime import datetime, timezone

from secciones import terremotos


AHORA = datetime(2026, 12, 21, 22, 0, tzinfo=timezone.utc)


def ms(*fecha):
    """Milisegundos desde 1970 de una fecha UTC (formato del USGS)."""
    return int(datetime(*fecha, tzinfo=timezone.utc).timestamp() * 1000)


def sismo(mag, lugar, momento_ms, url="https://earthquake.usgs.gov/e/1", alerta=None):
    """Un elemento GeoJSON como los del USGS (basado en una respuesta real)."""
    return {
        "type": "Feature",
        "properties": {"mag": mag, "place": lugar, "time": momento_ms,
                       "url": url, "alert": alerta},
        "geometry": {"type": "Point", "coordinates": [-174.8, 52.1, 35.0]},
    }


USGS = {
    "type": "FeatureCollection",
    "features": [
        sismo(5.5, "54 km W of Atka, Alaska", ms(2026, 12, 21, 20, 47)),
        sismo(6.3, "Izu Islands, Japan region", ms(2026, 12, 21, 10, 0), alerta="orange"),
        sismo(5.1, "Fiji region", ms(2026, 12, 21, 12, 0)),               # pequeño
        sismo(6.0, "Chile", ms(2026, 12, 20, 12, 0)),                     # > 24 h
    ],
}


def item_ign(mag, lugar, fecha, lat, lon):
    """Un <item> del RSS del IGN con el mismo formato que el real."""
    return f"""
    <item>
      <title>-Info.terremoto: {fecha}</title>
      <link>http://www.ign.es/web/ign/portal/sis-catalogo-terremotos/-/catalogo-terremotos/detailTerremoto?evid=es1</link>
      <description>Se ha producido un terremoto de magnitud {mag} en {lugar} en la fecha {fecha} en la siguiente localización: {lat},{lon}</description>
      <geo:lat>{lat}</geo:lat>
      <geo:long>{lon}</geo:long>
    </item>"""


IGN = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss xmlns:geo="http://www.w3.org/2003/01/geo/wgs84_pos#" version="2.0"><channel>
<title>GeoRSS Sismología IGN</title>
{item_ign("3.2", "GOLFO DE CÁDIZ", "21/12/2026 18:35:50", 36.42, -7.89)}
{item_ign("2.7", "SE BAB TAZA.MAC", "21/12/2026 1:23:16", 34.98, -5.04)}
{item_ign("3.3", "NW CHLEF.ARG", "21/12/2026 8:23:59", 36.19, 1.23)}
{item_ign("3.0", "SW QUILLAN.FRA", "21/12/2026 9:13:14", 42.67, 2.03)}
{item_ign("1.9", "NE GRANADA", "21/12/2026 10:00:00", 37.2, -3.6)}
{item_ign("3.5", "CANTÁBRICO", "19/12/2026 10:00:00", 43.9, -7.8)}
</channel></rss>"""


def contexto(json_usgs=None, texto_ign=None, fallo_usgs=None, fallo_ign=None):
    """ctx falso: devuelve los datos de ejemplo o el fallo indicado."""
    def descargar_json(url):
        return (None, fallo_usgs) if fallo_usgs else (json_usgs, None)

    def descargar_texto(url):
        return (None, fallo_ign) if fallo_ign else (texto_ign, None)

    return {"hoy": AHORA.date(), "ahora": AHORA, "momento": "noche", "opciones": {},
            "descargar_json": descargar_json, "descargar_texto": descargar_texto}


def hora(*fecha):
    """Hora local esperada (depende de la zona del equipo, como la sección)."""
    return datetime(*fecha, tzinfo=timezone.utc).astimezone().strftime("%H:%M")


class TestTerremotos(unittest.TestCase):
    def test_caso_normal(self):
        resultado = terremotos.generar(contexto(USGS, IGN))
        texto = resultado["texto"]
        self.assertEqual(resultado["avisos"], [])
        # Mundo: solo los >= 5,5 de las últimas 24 h, el más fuerte primero.
        self.assertIn("M 6,3", texto)
        self.assertIn("a 54 km al O de Atka, Alaska", texto)
        self.assertLess(texto.index("M 6,3"), texto.index("M 5,5"))
        self.assertNotIn("Fiji", texto)
        self.assertNotIn("Chile", texto)
        self.assertIn("🟠 alerta naranja", texto)
        self.assertIn(hora(2026, 12, 21, 20, 47), texto)
        # España: zona correcta, magnitud >= 2,5 y últimas 24 h.
        self.assertIn("Golfo de Cádiz", texto)
        self.assertIn("SE Bab Taza (Marruecos)", texto)
        self.assertNotIn("Chlef", texto)
        self.assertNotIn("Quillan", texto)
        self.assertNotIn("Granada", texto)
        self.assertNotIn("Cantábrico", texto)
        self.assertIn(hora(2026, 12, 21, 18, 35), texto)

    def test_sin_terremotos_devuelve_none(self):
        vacio = {"type": "FeatureCollection", "features": []}
        canal_vacio = '<rss version="2.0"><channel></channel></rss>'
        self.assertIsNone(terremotos.generar(contexto(vacio, canal_vacio)))

    def test_red_caida(self):
        resultado = terremotos.generar(contexto(fallo_usgs="timeout", fallo_ign="HTTP 503"))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(len(resultado["avisos"]), 2)
        self.assertIn("USGS: timeout", resultado["avisos"])

    def test_una_fuente_caida_sigue_con_la_otra(self):
        resultado = terremotos.generar(contexto(USGS, fallo_ign="HTTP 503"))
        self.assertIn("Atka", resultado["texto"])
        self.assertEqual(resultado["avisos"], ["IGN: HTTP 503"])

    def test_datos_mal_formados(self):
        raro = {"features": [None, "x", {"properties": {"mag": "mucho"}},
                             {"properties": {"mag": 7, "time": None}}]}
        resultado = terremotos.generar(contexto(raro, "esto no es XML <"))
        self.assertIsNone(resultado["texto"])
        self.assertTrue(any("XML inválido" in a for a in resultado["avisos"]))
        resultado = terremotos.generar(contexto(["lista"], ""))
        self.assertIn("USGS: respuesta con formato inesperado", resultado["avisos"])

    def test_escapa_html(self):
        malo = {"features": [sismo(6.0, "<b>Isla</b> & Co", ms(2026, 12, 21, 20, 0),
                                   url='javascript:alert(1)')]}
        texto = terremotos.generar(contexto(malo, "<rss><channel/></rss>"))["texto"]
        self.assertIn("&lt;b&gt;Isla&lt;/b&gt; &amp; Co", texto)
        self.assertNotIn("javascript", texto)

    def test_lugares(self):
        self.assertEqual(terremotos.lugar_ign("SW CABO DE SAN VICENTE"), "SO Cabo de San Vicente")
        self.assertEqual(terremotos.lugar_ign("W FRONTERA.IHI"), "O Frontera (El Hierro)")
        self.assertEqual(terremotos.lugar_usgs("10 km NNW of Lima, Peru"), "a 10 km al NNO de Lima, Peru")


class TestRobustez(unittest.TestCase):
    """La sección nunca debe lanzar excepciones, venga lo que venga."""

    RAROS = [None, [], {}, "", "x", 5, 3.5, True, float("nan"), float("inf"), ["a"], {"a": 1}]

    def test_campos_de_tipos_inesperados(self):
        for raro in self.RAROS:
            with self.subTest(raro=raro):
                for datos in ({"features": raro},
                              {"features": [{"properties": raro, "geometry": raro}]},
                              {"features": [{"properties": {"mag": 6, "time": raro, "place": raro},
                                             "geometry": {"coordinates": raro}}]}):
                    resultado = terremotos.generar(contexto(datos, ""))
                    self.assertTrue(resultado is None or isinstance(resultado, dict))
                # El RSS del IGN puede llegar como algo que no es texto.
                resultado = terremotos.generar(contexto({}, raro))
                self.assertTrue(resultado is None or isinstance(resultado, dict))

    def test_magnitud_nan_y_fechas_absurdas(self):
        datos = {"features": [
            {"properties": {"mag": float("nan"), "time": ms(2026, 12, 20, 12, 0)}},
            {"properties": {"mag": 6.0, "time": 1e20}},      # año imposible
            {"properties": {"mag": 6.0, "time": -1e15}},     # antes de 1970
        ]}
        self.assertIsNone(terremotos.generar(contexto(datos, "<rss/>")))

    def test_marca_los_de_ayer(self):
        # Mediodía UTC en horario de invierno de Madrid: el día local es el mismo.
        hoy = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc).astimezone().date()
        momento = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
        self.assertTrue(terremotos.hora_local(momento, hoy).startswith("ayer "))
        self.assertNotIn("ayer", terremotos.hora_local(momento, momento.astimezone().date()))

    def test_opciones_que_no_son_diccionario(self):
        ctx = contexto({"features": []}, "<rss/>")
        ctx["opciones"] = ["no", "vale"]
        self.assertIsNone(terremotos.generar(ctx))


if __name__ == "__main__":
    unittest.main()
