"""Pruebas de la sección avisos_meteo (sin red, con un feed inventado)."""

import unittest
from datetime import date, datetime, timedelta, timezone

import telegram_texto
from secciones import avisos_meteo as seccion


MADRID = timezone(timedelta(hours=1))  # hora de invierno, fija para los tests
HOY = date(2026, 12, 22)
AHORA = datetime(2026, 12, 22, 7, 17, tzinfo=MADRID)


def entrada(zona, evento, nivel, inicio, fin, tipo="Alert"):
    return f"""
  <entry>
    <cap:areaDesc>{zona}</cap:areaDesc>
    <cap:event>{evento}</cap:event>
    <cap:onset>{inicio}</cap:onset>
    <cap:expires>{fin}</cap:expires>
    <cap:severity>{nivel}</cap:severity>
    <cap:message_type>{tipo}</cap:message_type>
    <cap:status>Actual</cap:status>
    <title>Aviso</title>
  </entry>"""


def feed(*entradas):
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<feed xmlns="http://www.w3.org/2005/Atom" '
            'xmlns:cap="urn:oasis:names:tc:emergency:cap:1.2">'
            + "".join(entradas) + "</feed>")


FEED_NORMAL = feed(
    # Vigente hoy en Madrid (nieve naranja) y repetido como "Update".
    entrada("Sierra de Madrid", "Severe snow warning", "Severe",
            "2026-12-22T08:00:00+00:00", "2026-12-22T16:59:59+00:00"),
    entrada("Sierra de Madrid", "Severe snow warning", "Severe",
            "2026-12-22T08:00:00+00:00", "2026-12-22T16:59:59+00:00", "Update"),
    # Mañana en otra zona de Madrid (viento amarillo).
    entrada("Metropolitana y Henares", "Moderate wind warning", "Moderate",
            "2026-12-23T10:00:00+00:00", "2026-12-23T18:00:00+00:00"),
    # Ya caducado: no debe salir.
    entrada("Sierra de Madrid", "Moderate wind warning", "Moderate",
            "2026-12-20T17:00:00+00:00", "2026-12-21T01:59:59+00:00"),
    # Pasado mañana: fuera de la ventana hoy/mañana.
    entrada("Sierra de Madrid", "Extreme rain warning", "Extreme",
            "2026-12-24T10:00:00+00:00", "2026-12-24T18:00:00+00:00"),
    # Otra provincia: no es de las zonas por defecto.
    entrada("Litoral sur de Castellón", "Moderate wind warning", "Moderate",
            "2026-12-22T08:00:00+00:00", "2026-12-22T16:59:59+00:00"),
    # Cancelación: no se muestra.
    entrada("Sierra de Madrid", "Moderate fog warning", "Moderate",
            "2026-12-22T08:00:00+00:00", "2026-12-22T16:59:59+00:00", "Cancel"),
)


def ctx(texto=FEED_NORMAL, motivo=None, opciones=None, ahora=AHORA):
    def descargar_texto(url):
        return (None, motivo) if motivo else (texto, None)

    return {"hoy": ahora.date(), "ahora": ahora, "momento": "manana",
            "opciones": opciones or {}, "descargar_texto": descargar_texto,
            "descargar_json": None, "radar": None, "registro": None,
            "seguidos": []}


class PruebasAvisosMeteo(unittest.TestCase):
    def test_normal(self):
        resultado = seccion.generar(ctx())
        texto = resultado["texto"]
        self.assertEqual(resultado["avisos"], [])
        self.assertIn("🟠 <b>Sierra de Madrid</b>: nieve (naranja)", texto)
        self.assertIn("hoy 09:00 → hoy 17:59", texto)  # UTC+1
        self.assertIn("Metropolitana y Henares</b>: viento (amarillo)", texto)
        self.assertIn("mañana 11:00", texto)
        self.assertNotIn("Castellón", texto)
        self.assertNotIn("lluvia", texto)      # pasado mañana
        self.assertNotIn("niebla", texto)      # cancelado
        self.assertEqual(texto.count("nieve"), 1)  # Alert + Update = uno
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)

    def test_zonas_de_opciones(self):
        resultado = seccion.generar(ctx(opciones={"zonas": ["castellon"]}))
        self.assertIn("Litoral sur de Castellón", resultado["texto"])
        self.assertNotIn("Sierra de Madrid", resultado["texto"])

    def test_sin_avisos_devuelve_none(self):
        self.assertIsNone(seccion.generar(ctx(feed())))
        self.assertIsNone(seccion.generar(ctx(opciones={"zonas": ["Lugo"]})))

    def test_red_caida(self):
        resultado = seccion.generar(ctx(motivo="HTTP 503"))
        self.assertIsNone(resultado["texto"])
        self.assertIn("HTTP 503", resultado["avisos"][0])

    def test_datos_raros(self):
        for raro in ["", "esto no es XML", "<feed>", feed("<entry></entry>"),
                     feed(entrada("Sierra de Madrid", "x", "Minor", "a", "b")),
                     feed(entrada("Sierra de Madrid", "Moderate wind warning",
                                  "Moderate", "2026-12-22T08:00:00",
                                  "2026-12-22T16:00:00"))]:
            resultado = seccion.generar(ctx(raro))
            self.assertTrue(resultado is None or resultado["texto"] is None, raro)
        # Opciones con forma incorrecta: se usan las zonas por defecto.
        self.assertIsNotNone(seccion.generar(ctx(opciones={"zonas": 5})))
        # ahora sin zona horaria (como en noticias.py): no debe fallar.
        resultado = seccion.generar(ctx(ahora=datetime(2026, 12, 22, 7, 17)))
        self.assertTrue(resultado is None or "texto" in resultado)

    def test_fenomeno_desconocido_y_escapado(self):
        texto = feed(entrada("Sierra de Madrid &lt;b&gt;", "Moderate &lt;raro&gt; warning",
                             "Moderate", "2026-12-22T08:00:00+00:00",
                             "2026-12-22T16:59:59+00:00"))
        resultado = seccion.generar(ctx(texto))
        self.assertIn("Sierra de Madrid &lt;b&gt;", resultado["texto"])
        self.assertIn("&lt;raro&gt;", resultado["texto"])
        self.assertNotIn("<raro>", resultado["texto"])

    def test_contrato(self):
        self.assertEqual(seccion.ID, "avisos_meteo")
        self.assertEqual(seccion.MOMENTOS, ("manana", "noche"))
        self.assertEqual(seccion.ORDEN, 11)


class PruebasRevisionAvisosMeteo(unittest.TestCase):
    def test_zonas_reales_de_madrid(self):
        """Nombres comprobados en MeteoAlarm (EMMA_ID ES218, ES219 y ES220) y en
        los RSS de AEMET 722801-722803; 'Vegas del Guadiana' (Badajoz) no entra."""
        for zona in ("Sierra de Madrid", "Metropolitana y Henares", "Sur, Vegas y Oeste"):
            self.assertTrue(seccion.en_mis_zonas({"zona": zona}, seccion.ZONAS_POR_DEFECTO), zona)
        for zona in ("Vegas del Guadiana", "Costa - Litoral cántabro", "Sur de Ávila"):
            self.assertFalse(seccion.en_mis_zonas({"zona": zona}, seccion.ZONAS_POR_DEFECTO), zona)

    def test_fechas_absurdas_no_rompen(self):
        """Año 1 o 9999 en el feed, o `ahora`/`hoy` en los extremos del calendario."""
        texto = feed(entrada("Sierra de Madrid", "Moderate wind warning", "Moderate",
                             "0001-01-01T00:00:00+00:00", "9999-12-31T23:59:59+00:00"),
                     entrada("Sierra de Madrid", "Moderate snow warning", "Moderate",
                             "0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59-12:00"))
        resultado = seccion.generar(ctx(texto))
        self.assertIn("Sierra de Madrid", resultado["texto"])
        for ahora in (datetime(1969, 1, 1), datetime.min, datetime.max,
                      datetime.max.replace(tzinfo=timezone(timedelta(hours=14)))):
            contexto = ctx(texto)
            contexto["ahora"] = ahora
            resultado = seccion.generar(contexto)
            self.assertTrue(resultado is None or "texto" in resultado)
        for hoy in (date.min, date.max, datetime(2026, 12, 22, 7, 17)):
            contexto = ctx(texto)
            contexto["hoy"] = hoy
            resultado = seccion.generar(contexto)
            self.assertTrue(resultado is None or "texto" in resultado)

    def test_fenomenos_propios_de_aemet(self):
        self.assertEqual(seccion.nombre_fenomeno("Moderate galerna warning"), "galerna")
        self.assertEqual(seccion.nombre_fenomeno("Moderate low-temperature warning"), "frío")
        self.assertEqual(seccion.nombre_fenomeno("Severe coastalevent warning"),
                         "fenómenos costeros")


if __name__ == "__main__":
    unittest.main()
