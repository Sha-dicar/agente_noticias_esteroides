"""Tests de la sección proyecto_del_dia (sin red ni archivo real)."""

import unittest
from datetime import date, datetime

from secciones import comun, proyecto_del_dia


PROYECTOS = [
    {"nombre": "Cboard", "url": "https://github.com/cboard-org/cboard",
     "explicacion": "Ayuda a comunicarse a personas que no pueden hablar.", "donde": "Web",
     "categoria": "Accesibilidad", "para_que": "Comunicador con símbolos y voz",
     "idea": "Tablero con fotos familiares", "dificultad": "Baja"},
    {"nombre": "Pyxel", "url": "https://github.com/kitao/pyxel",
     "explicacion": "Juegos retro con Python.", "donde": "Código o terminal",
     "categoria": "Juegos", "para_que": "Crear juegos retro con Python",
     "idea": "Tu juego de estilo 8 bits", "dificultad": "Alta"},
]


def contexto(opciones=None, dia=date(2026, 12, 21)):
    return {
        "hoy": dia, "ahora": datetime(dia.year, dia.month, dia.day, 7, 17),
        "momento": "manana", "descargar_json": lambda url: (None, "no se usa"),
        "descargar_texto": lambda url: (None, "no se usa"), "opciones": opciones or {},
    }


def cargador(datos, motivo=None):
    """Sustituye a comun.cargar_estatico para no leer el archivo real."""
    return lambda nombre: (None, motivo) if motivo else (datos, None)


class PruebasProyectoDelDia(unittest.TestCase):
    def test_caso_normal(self):
        resultado = proyecto_del_dia.generar(contexto(), cargar=cargador(PROYECTOS))
        texto = resultado["texto"]
        self.assertTrue("Cboard" in texto or "Pyxel" in texto)
        self.assertIn('<a href="https://github.com/', texto)
        self.assertIn("💡 <b>Idea:</b>", texto)
        self.assertIn("Dificultad:", texto)
        self.assertIn("🎯", texto)
        self.assertEqual(resultado["avisos"], [])

    def test_misma_eleccion_todo_el_dia(self):
        uno = proyecto_del_dia.generar(contexto(), cargar=cargador(PROYECTOS))
        otro = proyecto_del_dia.generar(contexto(), cargar=cargador(PROYECTOS))
        self.assertEqual(uno["texto"], otro["texto"])

    def test_excluir_categorias(self):
        for dia in range(1, 20):
            ctx = contexto({"excluir_categorias": ["juegos"]}, date(2026, 12, dia))
            texto = proyecto_del_dia.generar(ctx, cargar=cargador(PROYECTOS))["texto"]
            self.assertIn("Cboard", texto)
            self.assertIn("🟢 Dificultad: baja", texto)

    def test_archivo_ilegible(self):
        resultado = proyecto_del_dia.generar(contexto(), cargar=cargador(None, "no se pudo leer"))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["no se pudo leer"])

    def test_datos_vacios_o_mal_formados(self):
        malos = [[], {}, None, "x", [None, 3, {"nombre": "Sin url"},
                                     {"nombre": "Otro sitio", "url": "https://gitlab.com/a/b"}]]
        for datos in malos:
            resultado = proyecto_del_dia.generar(contexto(), cargar=cargador(datos))
            self.assertIsNone(resultado["texto"], datos)
            self.assertTrue(resultado["avisos"])

    def test_escapa_html(self):
        malo = [{"nombre": "<b>X</b>", "url": "https://github.com/a/b",
                 "explicacion": "1 < 2 & 3", "categoria": "<i>", "idea": "<script>",
                 "dificultad": "Imposible"}]
        texto = proyecto_del_dia.generar(contexto(), cargar=cargador(malo))["texto"]
        self.assertIn("&lt;b&gt;X&lt;/b&gt;", texto)
        self.assertIn("1 &lt; 2 &amp; 3", texto)
        self.assertNotIn("<script>", texto)
        self.assertIn("⚪ Dificultad: imposible", texto)

    def test_archivo_real_es_valido(self):
        """El JSON de verdad se puede leer y tiene cientos de proyectos."""
        datos, motivo = comun.cargar_estatico(proyecto_del_dia.ARCHIVO)
        self.assertIsNone(motivo)
        self.assertGreater(len(proyecto_del_dia.proyectos_validos(datos, set())), 900)


    def test_no_propone_proyectos_no_compatibles(self):
        datos = [dict(PROYECTOS[0], donde="No compatible"), PROYECTOS[1]]
        for dia in range(1, 20):
            ctx = contexto(dia=date(2026, 12, dia))
            texto = proyecto_del_dia.generar(ctx, cargar=cargador(datos))["texto"]
            self.assertIn("Pyxel", texto)

    def test_opciones_que_no_son_diccionario(self):
        ctx = contexto()
        ctx["opciones"] = "Juegos"
        self.assertTrue(proyecto_del_dia.generar(ctx, cargar=cargador(PROYECTOS))["texto"])

    def test_todos_los_proyectos_reales_caben(self):
        """Cualquier proyecto del archivo real sale con HTML corto (< 1200)."""
        import telegram_texto
        datos, _ = comun.cargar_estatico(proyecto_del_dia.ARCHIVO)
        for proyecto in proyecto_del_dia.proyectos_validos(datos, set()):
            texto = proyecto_del_dia.presentar(proyecto)
            self.assertLess(telegram_texto.longitud_visible_html(texto), 1200, proyecto["nombre"])

if __name__ == "__main__":
    unittest.main()
