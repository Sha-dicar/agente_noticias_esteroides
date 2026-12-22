"""Pruebas de la sección lectura (sin red, con radares inventados)."""

import unittest
from datetime import datetime, timedelta, timezone

import motor_secciones
import telegram_texto
from secciones import lectura as seccion


AHORA = datetime(2026, 12, 21, 8, 0, tzinfo=timezone.utc)


def noticia(titulo, fuente="Diario Uno", fecha=None, descripcion="", **extra):
    datos = {"titulo": titulo, "enlace": "https://ejemplo.com/" + str(len(titulo)),
             "fuente": fuente, "categoria": "x", "fecha": fecha,
             "descripcion": descripcion, "imagen": None, "tipo": "noticias",
             "idioma": "es"}
    datos.update(extra)
    return datos


def ctx(radar):
    return {"hoy": AHORA.date(), "ahora": AHORA, "momento": "manana",
            "opciones": {}, "radar": radar, "registro": None, "seguidos": []}


def radar_normal():
    hace = lambda minutos: (AHORA - timedelta(minutes=minutos)).timestamp()
    return {"categorias": [
        {"id": "a", "titulo": "A", "omitidas": {}, "noticias": [
            noticia("Una noticia vieja", fecha=hace(300), descripcion="palabra " * 200),
            noticia("La más reciente de todas", fuente="Diario Dos", fecha=hace(12),
                    seguido="Mbappé"),
        ]},
        {"id": "b", "titulo": "B", "omitidas": {}, "noticias": [
            noticia("Otra sin fecha", fecha=None),
        ]},
        {"id": "c", "titulo": "C", "omitidas": {}, "noticias": []},
    ], "resumen": {}, "avisos": [], "dormidas": []}


class PruebasLectura(unittest.TestCase):
    def test_normal(self):
        texto = seccion.generar(ctx(radar_normal()))["texto"]
        self.assertIn("<b>3</b> noticias en <b>2</b> categorías", texto)
        # La descripción larga se cuenta solo hasta 400 caracteres (50 palabras
        # de 8 caracteres): 61 palabras / 200 → 1 min; + 3 × 2 min → 7 min.
        self.assertIn("≈ 1 min de boletín", texto)
        self.assertIn("≈ 7 min si abres todas", texto)
        self.assertIn("La más reciente de todas</a> (hace 12 min)", texto)
        self.assertIn("Fuente más activa: Diario Uno (2)", texto)
        self.assertIn("⭐ 1 de tus seguidos", texto)
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)

    def test_muchas_palabras(self):
        radar = {"categorias": [{"noticias": [
            noticia(f"Titular {i}", descripcion="palabra " * 60) for i in range(40)]}]}
        texto = seccion.generar(ctx(radar))["texto"]
        # 40 × 52 palabras = 2080 / 200 = 10,4 → 11 min; + 80 min → 1 h 31 min.
        self.assertIn("≈ 11 min de boletín", texto)
        self.assertIn("≈ 1 h 31 min si abres todas", texto)

    def test_duracion_en_horas(self):
        self.assertEqual(seccion.duracion(65), "1 h 05 min")
        self.assertEqual(seccion.duracion(0.2), "1 min")

    def test_sin_seguidos_ni_fechas(self):
        radar = {"categorias": [{"noticias": [noticia("Solo una")]}]}
        texto = seccion.generar(ctx(radar))["texto"]
        self.assertIn("<b>1</b> noticia en <b>1</b> categoría", texto)
        self.assertNotIn("⭐", texto)
        self.assertNotIn("Lo último", texto)

    def test_vacio_o_none(self):
        self.assertIsNone(seccion.generar(ctx(None)))
        self.assertIsNone(seccion.generar(ctx({})))
        self.assertIsNone(seccion.generar(ctx({"categorias": []})))

    def test_datos_raros_no_rompen(self):
        raro = {"categorias": [None, 4, {"noticias": [None, {"titulo": 5, "fecha": "ayer",
                                                       "fuente": ["x"], "enlace": 3}]}]}
        resultado = seccion.generar(ctx(raro))
        self.assertIn("<b>1</b> noticia", resultado["texto"])
        self.assertIsNone(seccion.generar(ctx("radar")))
        sin_ahora = ctx(radar_normal())
        sin_ahora["ahora"] = None
        self.assertIn("Lo último", seccion.generar(sin_ahora)["texto"])

    def test_fechas_no_finitas_o_ahora_absurdo_no_rompen(self):
        radar = {"categorias": [{"noticias": [
            noticia("Con NaN", fecha=float("nan")),
            noticia("Con infinito", fecha=float("inf")),
            noticia("Normal", fecha=(AHORA - timedelta(hours=3)).timestamp()),
        ]}]}
        texto = seccion.generar(ctx(radar))["texto"]
        self.assertIn("Normal</a> (hace 3 h)", texto)
        # Con una hora fuera de rango no se pone el "hace…", pero sale igual.
        raro = ctx(radar)
        raro["ahora"] = datetime(1, 1, 1)
        self.assertIn("Lo último", seccion.generar(raro)["texto"])

    def test_fuentes_empatadas(self):
        radar = {"categorias": [{"noticias": [
            noticia("Uno", "Medio A"), noticia("Dos", "Medio A"),
            noticia("Tres", "Medio B"), noticia("Cuatro", "Medio B"),
        ]}]}
        texto = seccion.generar(ctx(radar))["texto"]
        self.assertIn("📣 Empate: 2 fuentes con 2 noticias cada una", texto)
        self.assertNotIn("Fuente más activa", texto)
        # Todas con una sola noticia: la línea no aporta nada y no sale.
        radar = {"categorias": [{"noticias": [noticia("Uno", "A"), noticia("Dos", "B")]}]}
        self.assertNotIn("📣", seccion.generar(ctx(radar))["texto"])

    def test_escapa_html(self):
        radar = {"categorias": [{"noticias": [
            noticia("<b>Hola</b> & adiós", fuente="<i>Medio</i>", fecha=AHORA.timestamp()),
        ]}]}
        texto = seccion.generar(ctx(radar))["texto"]
        self.assertIn("&lt;b&gt;Hola&lt;/b&gt; &amp; adiós", texto)
        self.assertIn("&lt;i&gt;Medio&lt;/i&gt;", texto)

    def test_cumple_contrato_con_el_motor(self):
        resultados, avisos = motor_secciones.ejecutar([seccion], ctx(radar_normal()))
        self.assertEqual(avisos, [])
        self.assertEqual(resultados[0]["id"], "lectura")


if __name__ == "__main__":
    unittest.main()
