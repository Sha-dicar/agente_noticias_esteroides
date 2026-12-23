"""Pruebas de la sección salud_fuentes (sin red, con datos inventados)."""

import unittest
from datetime import datetime, timedelta, timezone

import motor_secciones
import telegram_texto
from secciones import salud_fuentes as seccion


AHORA = datetime(2026, 12, 21, 7, 17, tzinfo=timezone(timedelta(hours=1)))


def entrada(fuente, dias_atras, categoria="tecnologia"):
    visto = AHORA.astimezone(timezone.utc) - timedelta(days=dias_atras)
    return {"clave_enlace": None, "clave_titulo": None, "titulo": "t",
            "fuente": fuente, "categoria": categoria, "visto": visto.isoformat()}


def radar(avisos=(), dormidas=(), noticias=()):
    return {"categorias": [{"id": "x", "titulo": "X", "omitidas": {},
                            "noticias": list(noticias)}],
            "resumen": {}, "avisos": list(avisos), "dormidas": list(dormidas)}


def ctx(radar_=None, registro=None):
    return {"hoy": AHORA.date(), "ahora": AHORA, "momento": "manana",
            "opciones": {}, "radar": radar_, "registro": registro, "seguidos": []}


class PruebasSaludFuentes(unittest.TestCase):
    def test_normal_tres_senales(self):
        r = radar(
            avisos=[{"categoria": "futbol", "fuente": "Sky", "motivo": "HTTP 404"},
                    {"categoria": "otra", "fuente": "Sky", "motivo": "HTTP 404"}],
            dormidas=[{"categoria": "datos", "fuente": "Blog Viejo", "dias": 95}],
            noticias=[{"titulo": "a", "fuente": "Activa"}],
        )
        registro = {"version": 1, "noticias": [
            entrada("Callada", 20), entrada("Callada", 25), entrada("Callada", 30),
            # Entregó hace poco: está bien.
            entrada("Viva", 1), entrada("Viva", 20), entrada("Viva", 30),
            # Solo 2 entregas: no era habitual, no se avisa.
            entrada("Esporádica", 20), entrada("Esporádica", 40),
            # Publica hoy en el radar aunque en el historial lleve tiempo.
            entrada("Activa", 20), entrada("Activa", 21), entrada("Activa", 22),
            # Ya avisada como error: no se repite.
            entrada("Sky", 20), entrada("Sky", 21), entrada("Sky", 22),
        ]}
        texto = seccion.generar(ctx(r, registro))["texto"]
        self.assertEqual(texto.count("Sky"), 1)
        self.assertIn("❌ <b>Sky</b> (futbol): HTTP 404", texto)
        self.assertIn("💤 <b>Blog Viejo</b> (datos): 95 días sin publicar", texto)
        self.assertIn("🔇 <b>Callada</b> (tecnologia): última noticia hace 20 días", texto)
        for nombre in ("Viva", "Esporádica", "Activa"):
            self.assertNotIn(nombre, texto)
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)

    def test_todo_bien_devuelve_none(self):
        registro = {"noticias": [entrada("Viva", 1)] * 3}
        self.assertIsNone(seccion.generar(ctx(radar(), registro)))

    def test_vacio_o_none(self):
        self.assertIsNone(seccion.generar(ctx(None, None)))
        self.assertIsNone(seccion.generar(ctx({}, {})))

    def test_solo_historial_sin_radar(self):
        registro = {"noticias": [entrada("Callada", d) for d in (15, 16, 17)]}
        texto = seccion.generar(ctx(None, registro))["texto"]
        self.assertIn("Callada", texto)

    def test_fuente_callada_hace_meses_deja_de_avisar(self):
        # El historial recuerda 180 días, pero a los 90 ya no se insiste:
        # suele ser una fuente que se quitó de config.json.
        for dias, avisa in ((90, True), (91, False)):
            with self.subTest(dias=dias):
                registro = {"noticias": [entrada("Vieja", dias)] * 3}
                resultado = seccion.generar(ctx(registro=registro))
                self.assertEqual(resultado is not None, avisa)

    def test_las_entregas_antiguas_no_cuentan_para_el_minimo(self):
        # Tres entregas en 150 días: nunca fue una fuente habitual.
        registro = {"noticias": [entrada("Lenta", d) for d in (20, 80, 150)]}
        self.assertIsNone(seccion.generar(ctx(registro=registro)))

    def test_medios_de_google_news_no_se_avisan(self):
        # Un medio que llegaba por Google News no es un feed nuestro: si deja
        # de salir no hay nada que revisar con comprobar_feeds.py.
        google = []
        for dias in (20, 21, 22):
            noticia = entrada("Infobae", dias, "futbol")
            noticia["clave_enlace"] = f"https://news.google.com/rss/articles/abc{dias}"
            google.append(noticia)
        registro = {"noticias": google + [entrada("Callada", d) for d in (15, 16, 17)]}
        texto = seccion.generar(ctx(None, registro))["texto"]
        self.assertIn("Callada", texto)
        self.assertNotIn("Infobae", texto)
        self.assertFalse(seccion.es_de_google_news({"clave_enlace": "http://[malo"}))

    def test_ahora_raro_usa_el_reloj(self):
        # Aquí la sección usa el reloj de verdad, así que las fechas también
        # deben partir de él. Con las de AHORA, el test caducaba a los 90 días
        # (DIAS_OLVIDO) y el workflow habría dejado de enviar el boletín.
        reloj = datetime.now(timezone.utc)
        registro = {"noticias": [
            dict(entrada("Callada", 0), visto=(reloj - timedelta(days=d)).isoformat())
            for d in (15, 16, 17)
        ]}
        for raro in (None, "ayer", datetime(1, 1, 1)):
            contexto = ctx(None, registro)
            contexto["ahora"] = raro
            self.assertIn("Callada", seccion.generar(contexto)["texto"])

    def test_muchas_se_acotan(self):
        avisos = [{"fuente": f"F{i}", "motivo": "timeout"} for i in range(10)]
        texto = seccion.generar(ctx(radar(avisos=avisos)))["texto"]
        self.assertIn("… y 4 más", texto)
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)

    def test_datos_raros_no_rompen(self):
        r = {"avisos": [None, 3, {"fuente": None}, {"fuente": "X", "motivo": 5}],
             "dormidas": "no", "categorias": [None, {"noticias": [None, 4]}]}
        registro = {"noticias": [None, {"fuente": "Y"}, {"fuente": "Y", "visto": "x"}]}
        texto = seccion.generar(ctx(r, registro))["texto"]
        self.assertIn("❌ <b>X</b>: error", texto)
        r2 = {"dormidas": [{"fuente": "Z", "dias": "mucho"}]}
        self.assertIn("sin publicar hace tiempo", seccion.generar(ctx(r2))["texto"])
        self.assertIsNone(seccion.generar(ctx("radar", "registro")))

    def test_escapa_html(self):
        r = radar(avisos=[{"categoria": "<i>c</i>", "fuente": "<b>F</b>",
                           "motivo": "<script>x</script>"}])
        texto = seccion.generar(ctx(r))["texto"]
        self.assertIn("&lt;b&gt;F&lt;/b&gt;", texto)
        self.assertIn("&lt;script&gt;", texto)
        self.assertNotIn("<script>", texto)

    def test_solo_lunes_por_la_manana(self):
        self.assertEqual(seccion.DIAS_SEMANA, (0,))
        self.assertEqual(seccion.MOMENTOS, ("manana",))

    def test_cumple_contrato_con_el_motor(self):
        r = radar(avisos=[{"fuente": "F", "motivo": "x"}])
        resultados, avisos = motor_secciones.ejecutar([seccion], ctx(r))
        self.assertEqual(avisos, [])
        self.assertEqual(resultados[0]["id"], "salud_fuentes")


if __name__ == "__main__":
    unittest.main()
