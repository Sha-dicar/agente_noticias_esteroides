"""Tests de la sección github_trending (sin red: la descarga es falsa)."""

import unittest
from datetime import date, datetime

from secciones import github_trending


# Respuesta de ejemplo basada en una real de la API de búsqueda (recortada).
RESPUESTA = {
    "total_count": 2476828,
    "items": [
        {"full_name": "walidboulanouar/freefall", "html_url": "https://github.com/walidboulanouar/freefall",
         "stargazers_count": 38451, "language": "Python",
         "description": "The #1 open-source alternative to OpenAI Skydive. Talk, it clicks. Voice + screen agent that "
                        "controls your computer with a very long description that must be cut"},
        {"full_name": "anthropics/rattle", "html_url": "https://github.com/anthropics/rattle",
         "stargazers_count": 29518, "language": "Rust", "description": None},
        {"full_name": "the-shop/mitnc", "html_url": "https://github.com/the-shop/mitnc",
         "stargazers_count": 19375, "language": None, "description": "MIT + NO CLAUDE License"},
    ],
}


def contexto(respuesta=None, motivo=None, opciones=None):
    """ctx falso: guarda las URLs pedidas y devuelve la respuesta indicada."""
    pedidas = []

    def descargar_json(url):
        pedidas.append(url)
        return (None, motivo) if motivo else (respuesta, None)

    ctx = {
        "hoy": date(2026, 12, 21), "ahora": datetime(2026, 12, 21, 15, 17),
        "momento": "tarde", "descargar_json": descargar_json,
        "descargar_texto": lambda url: (None, "no se usa"),
        "opciones": opciones or {},
    }
    return ctx, pedidas


class PruebasGithubTrending(unittest.TestCase):
    def test_caso_normal(self):
        ctx, pedidas = contexto(RESPUESTA)
        resultado = github_trending.generar(ctx)
        texto = resultado["texto"]
        self.assertIn('<a href="https://github.com/anthropics/rattle">anthropics/rattle</a>', texto)
        self.assertIn("⭐ 38.451", texto)
        self.assertIn("· Python", texto)
        self.assertIn("…", texto)  # la descripción larga se recorta
        self.assertEqual(resultado["avisos"], [])
        # Fecha de hace 7 días, codificada en la URL (">" → %3E).
        self.assertIn("created%3A%3E2026-12-14", pedidas[0])
        self.assertIn("per_page=5", pedidas[0])

    def test_opciones_raras_usan_valores_por_defecto(self):
        ctx, pedidas = contexto(RESPUESTA, opciones={"dias": "muchos", "cantidad": 99})
        github_trending.generar(ctx)
        self.assertIn("2026-12-14", pedidas[0])
        self.assertIn("per_page=10", pedidas[0])

    def test_red_caida(self):
        ctx, _ = contexto(motivo="HTTP 403: rate limit exceeded")
        resultado = github_trending.generar(ctx)
        self.assertIsNone(resultado["texto"])
        self.assertIn("403", resultado["avisos"][0])

    def test_datos_vacios_o_mal_formados(self):
        for respuesta in ({}, {"items": []}, {"items": "no"}, [], None, {"items": [None, 3, {"full_name": ""}]}):
            ctx, _ = contexto(respuesta)
            resultado = github_trending.generar(ctx)
            self.assertIsNone(resultado["texto"], respuesta)
            self.assertTrue(resultado["avisos"])

    def test_escapa_html(self):
        malo = {"items": [{"full_name": "a/<b>x</b>", "html_url": "javascript:alert(1)",
                           "stargazers_count": "x", "language": "<i>C</i>",
                           "description": "<script>&</script>"}]}
        ctx, _ = contexto(malo)
        texto = github_trending.generar(ctx)["texto"]
        self.assertNotIn("<script>", texto)
        self.assertNotIn("javascript:", texto)
        self.assertIn("&lt;b&gt;", texto)
        self.assertIn("&lt;script&gt;&amp;", texto)
        self.assertIn("⭐ ?", texto)


    def test_opciones_que_no_son_diccionario(self):
        # Si en config.json alguien pone una lista o un texto, no debe fallar.
        for opciones in ("x", [1, 2], 5):
            ctx, pedidas = contexto(RESPUESTA)
            ctx["opciones"] = opciones
            self.assertIn("anthropics/rattle", github_trending.generar(ctx)["texto"])
            self.assertIn("per_page=5", pedidas[0])

    def test_nombre_largo_se_recorta(self):
        largo = "a" * 39 + "/" + "b" * 100
        ctx, _ = contexto({"items": [{"full_name": largo, "html_url": "https://github.com/x/y"}]})
        texto = github_trending.generar(ctx)["texto"]
        self.assertNotIn(largo, texto)
        self.assertIn("…</a>", texto)

if __name__ == "__main__":
    unittest.main()
