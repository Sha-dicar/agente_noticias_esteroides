"""Tests de la sección versiones (sin red: la descarga es falsa)."""

import re
import sys
import unittest
from datetime import date, datetime

import telegram_texto
from secciones import versiones


HOY = date(2026, 12, 22)
ETIQUETAS_PERMITIDAS = {"b", "i", "u", "s", "code", "pre", "a", "blockquote", "tg-spoiler"}
# La versión de Python con la que se ejecutan los tests (la del .venv).
PROPIA = f"{sys.version_info.major}.{sys.version_info.minor}"

PYTHON = [
    {"cycle": "3.16", "releaseDate": "2027-10-01", "eol": "2032-10-31", "latest": "3.16.0"},  # futura
    {"cycle": "3.15", "releaseDate": "2026-10-09", "eol": "2031-10-31", "latest": "3.15.3",
     "latestReleaseDate": "2026-12-08", "lts": False},
    {"cycle": PROPIA, "releaseDate": "2023-10-02", "eol": "2028-10-31", "latest": PROPIA + ".16"},
    {"cycle": "3.10", "releaseDate": "2021-10-04", "eol": "2027-02-15", "latest": "3.10.22"},
    {"cycle": "3.9", "releaseDate": "2020-10-05", "eol": "2025-10-31", "latest": "3.9.25"},
]
NODE = [
    {"cycle": "27", "releaseDate": "2026-10-20", "eol": "2027-06-01", "latest": "27.1.0",
     "latestReleaseDate": "2026-12-01", "lts": False},
    {"cycle": "26", "releaseDate": "2026-04-22", "eol": "2029-04-30", "latest": "26.15.1",
     "lts": "2026-10-28"},
    {"cycle": "20", "releaseDate": "2023-04-18", "eol": "2026-12-30", "latest": "20.19.0", "lts": True},
]
ANDROID = [
    {"cycle": "17", "codename": "Cinnamon Bun", "releaseDate": "2026-06-16", "eol": False},
    {"cycle": "13", "codename": "Tiramisu", "releaseDate": "2022-08-15", "eol": "2026-02-02"},
]
RESPUESTAS = {"python": PYTHON, "nodejs": NODE, "android": ANDROID}


def contexto(respuestas=None, fallos=None, opciones=None, hoy=HOY):
    """ctx falso: devuelve la respuesta del producto de la URL o su fallo."""
    respuestas = RESPUESTAS if respuestas is None else respuestas
    fallos = fallos or {}
    pedidas = []

    def descargar_json(url):
        pedidas.append(url)
        producto = url.rsplit("/", 1)[-1].removesuffix(".json")
        if producto in fallos:
            return None, fallos[producto]
        return respuestas.get(producto), None

    ctx = {"hoy": hoy, "ahora": datetime(2026, 12, 23, 7, 17), "momento": "manana",
           "opciones": {} if opciones is None else opciones,
           "descargar_json": descargar_json, "descargar_texto": lambda url: (None, "no")}
    return ctx, pedidas


def etiquetas(texto):
    return {e.lower() for e in re.findall(r"</?([a-zA-Z-]+)", texto)}


class TestVersiones(unittest.TestCase):
    def test_caso_normal(self):
        ctx, pedidas = contexto()
        resultado = versiones.generar(ctx)
        texto = resultado["texto"]
        self.assertEqual(resultado["avisos"], [])
        self.assertEqual(len(pedidas), 3)
        # Última versión publicada (no la futura 3.16) con su fecha.
        self.assertIn("<code>3.15.3</code>", texto)
        self.assertIn("8 de diciembre", texto)
        self.assertNotIn("3.16", texto)
        # La versión de este proyecto y hasta cuándo tiene parches.
        self.assertIn(f"La de este proyecto ({PROPIA})", texto)
        self.assertIn("31 de octubre de 2028", texto)
        # Avisos de fin de soporte en los próximos 90 días (y no los pasados).
        self.assertIn("Python 3.10 pierde el soporte en 55 días", texto)
        self.assertIn("Node.js 20 pierde el soporte en 8 días", texto)
        self.assertNotIn("3.9", texto)
        self.assertNotIn("Ningún fin de soporte", texto)
        # Node.js: LTS recomendada distinta de la última.
        self.assertIn("LTS recomendada: <code>26.15.1</code>", texto)
        # Android no tiene "latest": se usa el ciclo y su nombre en clave.
        self.assertIn("17 «Cinnamon Bun»", texto)
        self.assertIn('href="https://endoflife.date/python"', texto)
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)
        self.assertTrue(etiquetas(texto) <= ETIQUETAS_PERMITIDAS)

    def test_sin_fines_cercanos(self):
        ctx, _ = contexto({"android": ANDROID}, opciones={"productos": ["android"]})
        texto = versiones.generar(ctx)["texto"]
        self.assertIn("Ningún fin de soporte en los próximos 90 días", texto)

    def test_fin_hoy(self):
        datos = {"python": [{"cycle": "3.8", "releaseDate": "2019-10-14", "eol": "2026-12-22",
                             "latest": "3.8.20"}]}
        ctx, _ = contexto(datos, opciones={"productos": ["python"]})
        self.assertIn("pierde el soporte hoy", versiones.generar(ctx)["texto"])

    def test_opciones_de_productos(self):
        ctx, pedidas = contexto(opciones={"productos": ["Python", "python", "../etc", 5, "nodejs"]})
        resultado = versiones.generar(ctx)
        self.assertEqual([u.rsplit("/", 1)[-1] for u in pedidas], ["python.json", "nodejs.json"])
        self.assertEqual(len(resultado["avisos"]), 2)
        ctx, pedidas = contexto(opciones={"productos": "python"})
        resultado = versiones.generar(ctx)
        self.assertEqual(len(pedidas), 3)
        self.assertIn("debe ser una lista", resultado["avisos"][0])
        ctx, pedidas = contexto(opciones={"productos": [f"p{i}" for i in range(9)]})
        versiones.generar(ctx)
        self.assertEqual(len(pedidas), versiones.MAXIMO_PRODUCTOS)

    def test_eol_true_y_false_en_la_version_del_proyecto(self):
        for eol, esperado in ((True, "ya no tiene soporte"),
                              (False, "con soporte, sin fecha de fin anunciada"),
                              ("2020-01-01", "ya no tiene soporte desde el 1 de enero de 2020")):
            with self.subTest(eol=eol):
                datos = {"python": [{"cycle": PROPIA, "releaseDate": "2023-10-02", "eol": eol,
                                     "latest": PROPIA + ".1"}]}
                ctx, _ = contexto(datos, opciones={"productos": ["python"]})
                texto = versiones.generar(ctx)["texto"]
                self.assertIn(f"La de este proyecto ({PROPIA})", texto)
                self.assertIn(esperado, texto)
        # Un "eol" basura no se interpreta como "con soporte".
        datos = {"python": [{"cycle": PROPIA, "releaseDate": "2023-10-02", "eol": "¿?",
                             "latest": PROPIA + ".1"}]}
        ctx, _ = contexto(datos, opciones={"productos": ["python"]})
        self.assertNotIn("La de este proyecto", versiones.generar(ctx)["texto"])

    def test_la_mas_reciente_es_lts(self):
        # Como en la respuesta real de diciembre de 2026: Node.js 26 es la
        # última y además LTS desde el 28 de octubre.
        datos = {"nodejs": NODE[1:]}
        ctx, _ = contexto(datos, opciones={"productos": ["nodejs"]})
        texto = versiones.generar(ctx)["texto"]
        self.assertIn("<code>26.15.1</code> · LTS", texto)
        self.assertNotIn("LTS recomendada", texto)

    def test_muchos_productos_largos_no_desbordan_el_mensaje(self):
        ciclos = [{"cycle": "C" * 50, "releaseDate": "2026-12-01", "eol": "2027-01-10",
                   "latest": "L" * 60, "latestReleaseDate": "2026-12-01"},
                  {"cycle": PROPIA, "releaseDate": "2025-01-01", "eol": "2027-01-15",
                   "latest": "X" * 60, "lts": True},
                  {"cycle": "B" * 50, "releaseDate": "2024-01-01", "eol": "2027-02-01", "latest": "Y" * 60}]
        productos = ["python", "nodejs", "android", "windows", "a" * 40]
        ctx, _ = contexto({p: ciclos for p in productos}, opciones={"productos": productos})
        resultado = versiones.generar(ctx)
        self.assertLess(telegram_texto.longitud_visible_html(resultado["texto"]), 1200 - 30)
        self.assertTrue(any("no cabe en el mensaje" in a for a in resultado["avisos"]))

    def test_red_caida(self):
        ctx, _ = contexto(fallos={"python": "timeout", "nodejs": "HTTP 404", "android": "HTTP 500"})
        resultado = versiones.generar(ctx)
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["python: timeout", "nodejs: HTTP 404", "android: HTTP 500"])

    def test_un_producto_caido(self):
        ctx, _ = contexto(fallos={"nodejs": "timeout"})
        resultado = versiones.generar(ctx)
        self.assertIn("Python", resultado["texto"])
        self.assertEqual(resultado["avisos"], ["nodejs: timeout"])

    def test_escapado(self):
        datos = {"python": [{"cycle": "<b>1</b>", "releaseDate": "2020-01-01", "eol": "2027-01-01",
                             "latest": "1 & <script>"}]}
        ctx, _ = contexto(datos, opciones={"productos": ["python"]})
        texto = versiones.generar(ctx)["texto"]
        self.assertIn("1 &amp; &lt;script&gt;", texto)
        self.assertIn("&lt;b&gt;1&lt;/b&gt;", texto)
        self.assertNotIn("<script>", texto)


class TestRobustez(unittest.TestCase):
    RAROS = [None, [], {}, "", "x", 0, -5, 3.5, True, False, float("nan"), float("inf"),
             "2026-99-99", "9999-12-31", "0001-01-01", ["a"], {"a": 1}]

    def test_campos_de_tipos_inesperados(self):
        for raro in self.RAROS:
            with self.subTest(raro=raro):
                for datos in (raro, [raro],
                              [{"cycle": raro, "releaseDate": raro, "eol": raro, "latest": raro,
                                "latestReleaseDate": raro, "lts": raro, "codename": raro}],
                              [{"cycle": "1", "releaseDate": "2020-01-01", "eol": raro,
                                "latest": raro, "latestReleaseDate": raro, "lts": raro}]):
                    ctx, _ = contexto({"python": datos}, opciones={"productos": ["python"]})
                    self.assertIsInstance(versiones.generar(ctx), dict)
                ctx, _ = contexto(opciones={"productos": raro})
                self.assertIsInstance(versiones.generar(ctx), dict)

    def test_contexto_raro(self):
        for hoy in (None, "hoy", datetime(2026, 12, 22, 9, 0)):
            with self.subTest(hoy=hoy):
                ctx, _ = contexto(hoy=hoy)
                self.assertIsNotNone(versiones.generar(ctx)["texto"])
        for opciones in ("texto", [1], 7, None):
            with self.subTest(opciones=opciones):
                ctx, _ = contexto()
                ctx["opciones"] = opciones
                self.assertIsNotNone(versiones.generar(ctx)["texto"])


if __name__ == "__main__":
    unittest.main()
