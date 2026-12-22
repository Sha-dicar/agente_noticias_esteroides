"""Pruebas de la sección hace_una_semana (sin red, con historiales inventados)."""

import unittest
from datetime import date, datetime, timedelta, timezone

import motor_secciones
import telegram_texto
from secciones import hace_una_semana as seccion


ZONA = timezone(timedelta(hours=1))
AHORA = datetime(2026, 12, 21, 15, 17, tzinfo=ZONA)


def entrada(titulo, visto_local, categoria="futbol", fuente="Marca",
            enlace="https://ejemplo.com/noticia"):
    return {"clave_enlace": enlace, "clave_titulo": str(titulo).lower(),
            "titulo": titulo, "fuente": fuente, "categoria": categoria,
            "visto": visto_local.astimezone(timezone.utc).isoformat()}


def ctx(registro, ahora=AHORA):
    return {"hoy": ahora.date() if ahora else None, "ahora": ahora, "momento": "tarde",
            "opciones": {}, "radar": None, "registro": registro, "seguidos": []}


# Hace 7 días = lunes 14 de diciembre (hora local).
HACE_7 = datetime(2026, 12, 14, 10, 0, tzinfo=ZONA)


def registro_normal():
    return {"version": 1, "noticias": [
        entrada("Fútbol uno", HACE_7, "futbol"),
        entrada("Fútbol dos", HACE_7 + timedelta(hours=1), "futbol"),
        entrada("Fútbol tres", HACE_7 + timedelta(hours=2), "futbol"),
        entrada("Tecnología uno", HACE_7 + timedelta(hours=3), "tecnologia", "Xataka"),
        entrada("Ciencia uno", HACE_7 + timedelta(hours=4), "ciencia", "SINC"),
        # 00:30 del día 14 en hora local = 23:30 UTC del día 13: sí cuenta.
        entrada("Madrugada local", datetime(2026, 12, 14, 0, 30, tzinfo=ZONA), "futbol"),
        # Otros días: no cuentan.
        entrada("De hace 6 días", HACE_7 + timedelta(days=1), "otra"),
        entrada("De hace 8 días", HACE_7 - timedelta(days=1), "otra"),
    ]}


class PruebasHaceUnaSemana(unittest.TestCase):
    def test_normal_categorias_distintas(self):
        texto = seccion.generar(ctx(registro_normal()))["texto"]
        self.assertIn("Algunas de las noticias que te llegaron el lunes 14 de diciembre:",
                      texto)
        lineas = [l for l in texto.split("\n") if l.startswith("•")]
        self.assertEqual(len(lineas), 3)
        self.assertIn("Tecnología uno", texto)
        self.assertIn("Ciencia uno", texto)
        self.assertEqual(sum("futbol" in l for l in lineas), 1)
        self.assertNotIn("hace 6 días", texto)
        self.assertNotIn("hace 8 días", texto)
        self.assertIn('<a href="https://ejemplo.com/noticia">', texto)
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)

    def test_determinista(self):
        self.assertEqual(seccion.generar(ctx(registro_normal())),
                         seccion.generar(ctx(registro_normal())))

    def test_completa_con_la_misma_categoria(self):
        registro = {"noticias": [entrada(f"Uno {i}", HACE_7 + timedelta(minutes=i))
                                 for i in range(5)]}
        texto = seccion.generar(ctx(registro))["texto"]
        self.assertEqual(texto.count("•"), 3)

    def test_menos_de_tres_sin_entre_otras(self):
        registro = {"noticias": [entrada("Única", HACE_7)]}
        texto = seccion.generar(ctx(registro))["texto"]
        self.assertIn("Esto te llegó el lunes 14 de diciembre:", texto)
        self.assertNotIn("Algunas", texto)

    def test_titulo_de_categoria_del_radar(self):
        registro = {"noticias": [entrada("Única", HACE_7)]}
        contexto = ctx(registro)
        contexto["radar"] = {"categorias": [{"id": "futbol", "titulo": "Fútbol"}]}
        self.assertIn("<i>Marca · Fútbol</i>", seccion.generar(contexto)["texto"])
        # Sin radar se deja el identificador.
        self.assertIn("<i>Marca · futbol</i>", seccion.generar(ctx(registro))["texto"])

    def test_fechas_fuera_de_rango_no_rompen(self):
        # En Windows, astimezone() de una fecha del año 1 lanza OSError.
        registro = registro_normal()
        registro["noticias"] += [
            {"titulo": "Año 1", "visto": "0001-01-01T00:00:00"},
            {"titulo": "Año 9999", "visto": "9999-12-31T23:59:59"},
            {"titulo": "Año 1 con zona", "visto": "0001-01-01T00:00:00+14:00"},
        ]
        texto = seccion.generar(ctx(registro))["texto"]
        self.assertEqual(texto.count("•"), 3)
        self.assertNotIn("Año", texto)
        # Con "ahora" sin zona se usa la del sistema (donde salta el OSError).
        sin_zona = seccion.generar(ctx(registro, ahora=datetime(2026, 12, 21, 15, 17)))
        self.assertNotIn("Año", sin_zona["texto"])
        hoy_absurdo = ctx(registro_normal())
        hoy_absurdo["hoy"] = date(1, 1, 3)
        self.assertIsNone(seccion.generar(hoy_absurdo))

    def test_vacio_o_none(self):
        self.assertIsNone(seccion.generar(ctx(None)))
        self.assertIsNone(seccion.generar(ctx({"noticias": []})))
        registro = {"noticias": [entrada("Otro día", HACE_7 + timedelta(days=2))]}
        self.assertIsNone(seccion.generar(ctx(registro)))

    def test_datos_raros_no_rompen(self):
        registro = {"noticias": [None, 3, {"visto": "x"}, {"titulo": "sin visto"},
                                 entrada(None, HACE_7), entrada(5, HACE_7)]}
        self.assertIsNone(seccion.generar(ctx(registro)))
        self.assertIsNone(seccion.generar(ctx("historial")))
        self.assertIsNone(seccion.generar(ctx(registro_normal(), ahora=None)))
        raro = ctx(registro_normal())
        raro["hoy"] = "hoy"
        self.assertIsNone(seccion.generar(raro))

    def test_enlace_no_valido_va_sin_enlace(self):
        registro = {"noticias": [
            entrada("Javascript", HACE_7, enlace="javascript:alert(1)"),
            entrada("Sin enlace", HACE_7, "b", enlace=None),
            entrada("Con comillas", HACE_7, "c", enlace='https://x.com/"a'),
        ]}
        texto = seccion.generar(ctx(registro))["texto"]
        self.assertNotIn("<a ", texto)
        self.assertIn("Javascript", texto)

    def test_escapa_html(self):
        registro = {"noticias": [entrada("<b>Hola</b> & co", HACE_7, "<i>c</i>", "<u>M</u>")]}
        texto = seccion.generar(ctx(registro))["texto"]
        self.assertIn("&lt;b&gt;Hola&lt;/b&gt; &amp; co", texto)
        self.assertIn("&lt;u&gt;M&lt;/u&gt; · &lt;i&gt;c&lt;/i&gt;", texto)

    def test_cumple_contrato_con_el_motor(self):
        resultados, avisos = motor_secciones.ejecutar([seccion], ctx(registro_normal()))
        self.assertEqual(avisos, [])
        self.assertEqual(resultados[0]["id"], "hace_una_semana")


if __name__ == "__main__":
    unittest.main()
