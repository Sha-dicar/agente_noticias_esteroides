"""Tests de la sección estado_servicios (sin red: la descarga es falsa)."""

import unittest
from datetime import date, datetime

from secciones import estado_servicios


def estado(indicador, descripcion="All Systems Operational"):
    """JSON con la forma real de /api/v2/status.json de Statuspage."""
    return {"page": {"id": "x", "name": "X"},
            "status": {"indicator": indicador, "description": descripcion}}


def contexto(respuestas):
    """`respuestas` es nombre del servicio → JSON, o un str con el motivo del fallo."""
    paginas = {pagina: nombre for nombre, pagina in estado_servicios.SERVICIOS}

    def descargar_json(url):
        nombre = paginas[url.replace("/api/v2/status.json", "")]
        respuesta = respuestas.get(nombre, estado("none"))
        if isinstance(respuesta, str):
            return None, respuesta
        return respuesta, None

    return {
        "hoy": date(2026, 12, 21), "ahora": datetime(2026, 12, 21, 7, 17),
        "momento": "manana", "descargar_json": descargar_json,
        "descargar_texto": lambda url: (None, "no se usa"), "opciones": {},
    }


class PruebasEstadoServicios(unittest.TestCase):
    def test_todo_operativo_una_linea(self):
        resultado = estado_servicios.generar(contexto({}))
        self.assertEqual(resultado["texto"], "✅ Todo operativo (6 servicios)")
        self.assertEqual(resultado["avisos"], [])

    def test_con_incidencia(self):
        resultado = estado_servicios.generar(contexto({
            "Cloudflare": estado("minor", "Partially Degraded Service"),
            "OpenAI": estado("critical", "Major Outage"),
        }))
        texto = resultado["texto"]
        self.assertIn('🟡 <b><a href="https://www.cloudflarestatus.com">Cloudflare</a></b>', texto)
        self.assertIn("incidencia menor", texto)
        self.assertIn("Partially Degraded Service", texto)
        self.assertIn("🔴", texto)
        self.assertIn("✅ Sin problemas: GitHub, Anthropic, Discord, Reddit", texto)
        self.assertNotIn("Todo operativo", texto)

    def test_red_caida_parcial(self):
        resultado = estado_servicios.generar(contexto({"Reddit": "HTTP 403: Forbidden"}))
        self.assertIn("Todo operativo (5 servicios)", resultado["texto"])
        self.assertIn("❔ Sin respuesta: Reddit", resultado["texto"])
        self.assertEqual(resultado["avisos"], ["Reddit: HTTP 403: Forbidden"])

    def test_red_caida_total(self):
        todos = {nombre: "Error de conexión" for nombre, _ in estado_servicios.SERVICIOS}
        resultado = estado_servicios.generar(contexto(todos))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(len(resultado["avisos"]), 6)

    def test_datos_mal_formados(self):
        raros = {"GitHub": None, "Cloudflare": [], "OpenAI": {"status": "ok"},
                 "Anthropic": {"status": {"indicator": 3}}, "Discord": {},
                 "Reddit": estado("none")}
        resultado = estado_servicios.generar(contexto(raros))
        self.assertIn("Todo operativo (1 servicio)", resultado["texto"])
        self.assertEqual(len(resultado["avisos"]), 5)

    def test_indicador_desconocido_y_escapado(self):
        resultado = estado_servicios.generar(contexto({
            "GitHub": estado("<raro>", "<b>Caído</b> & roto"),
        }))
        texto = resultado["texto"]
        self.assertIn("⚠️", texto)
        self.assertIn("&lt;raro&gt;", texto)
        self.assertIn("&lt;b&gt;Caído&lt;/b&gt; &amp; roto", texto)
        self.assertNotIn("<b>Caído", texto)


    def test_indicador_vacio_o_enorme(self):
        resultado = estado_servicios.generar(contexto({
            "GitHub": estado("", "x"),
            "Discord": estado("<b>raro</b>" * 100, "y"),
        }))
        texto = resultado["texto"]
        # Un indicador vacío no es un estado: cuenta como "sin respuesta".
        self.assertIn("❔ Sin respuesta: GitHub", texto)
        # Uno desconocido y enorme se recorta.
        self.assertIn("⚠️", texto)
        self.assertLess(len(texto), 400)

if __name__ == "__main__":
    unittest.main()
