"""Pruebas de la sección semana (sin red, con historiales inventados)."""

import unittest
from datetime import datetime, timedelta, timezone

import motor_secciones
import telegram_texto
from secciones import semana as seccion


ZONA = timezone(timedelta(hours=1))
# Domingo 20 de diciembre de 2026 a las 23:17, hora peninsular de invierno.
AHORA = datetime(2026, 12, 20, 23, 17, tzinfo=ZONA)


def entrada(titulo, horas_atras, categoria="futbol", fuente="Marca"):
    visto = AHORA.astimezone(timezone.utc) - timedelta(hours=horas_atras)
    return {"clave_enlace": "https://ejemplo.com/" + titulo, "clave_titulo": titulo.lower(),
            "titulo": titulo, "fuente": fuente, "categoria": categoria,
            "visto": visto.isoformat()}


def ctx(registro, ahora=AHORA):
    return {"hoy": ahora.date() if ahora else None, "ahora": ahora, "momento": "noche",
            "opciones": {}, "radar": None, "registro": registro, "seguidos": []}


def registro_normal():
    noticias = []
    # Esta semana: 4 de fútbol (3 el martes), 2 de tecnología.
    for horas in (122, 123, 124):  # martes 15 por la noche
        noticias.append(entrada(f"Mbappé y la Navidad {horas}", horas))
    noticias.append(entrada("Navidad Mbappé otra vez", 10))
    noticias.append(entrada("Nvidia presenta gráficas", 20, "tecnologia", "Xataka"))
    noticias.append(entrada("Gráficas Nvidia más caras", 30, "tecnologia", "Xataka"))
    # Semana anterior: Mbappé salió una vez.
    noticias.append(entrada("Mbappé vuelve", 24 * 9))
    # Fuera de las dos semanas: no cuenta.
    noticias.append(entrada("Navidad antigua", 24 * 20))
    return {"version": 1, "noticias": noticias}


class PruebasSemana(unittest.TestCase):
    def test_normal(self):
        texto = seccion.generar(ctx(registro_normal()))["texto"]
        self.assertIn("<b>6</b> noticias entregadas en 7 días (la semana anterior: 1)", texto)
        self.assertIn("▇▇▇▇▇▇▇▇▇▇ 4 futbol", texto)
        self.assertIn("▇▇▇▇▇ 2 tecnologia", texto)
        self.assertIn("📣 Marca 4 · Xataka 2", texto)
        # Navidad: 4 esta semana y 0 la anterior → +4; Mbappé: 4 − 1 = +3.
        self.assertIn("Navidad (+4)", texto)
        self.assertIn("Mbappé (+3)", texto)
        self.assertIn("Nvidia (+2)", texto)
        self.assertIn("Día con más noticias: martes 15 de diciembre (3)", texto)
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)

    def test_sin_registro_devuelve_none(self):
        self.assertIsNone(seccion.generar(ctx(None)))
        self.assertIsNone(seccion.generar(ctx({"version": 1, "noticias": []})))
        self.assertIsNone(seccion.generar(ctx({})))

    def test_solo_noticias_antiguas_devuelve_none(self):
        registro = {"noticias": [entrada("Vieja", 24 * 10)]}
        self.assertIsNone(seccion.generar(ctx(registro)))

    def test_datos_raros_no_rompen(self):
        registro = {"noticias": [None, 5, {"visto": "ayer"}, {"titulo": 3},
                                 {"visto": (AHORA - timedelta(hours=1)).isoformat(),
                                  "titulo": None, "fuente": ["x"], "categoria": 7}]}
        texto = seccion.generar(ctx(registro))["texto"]
        self.assertIn("<b>1</b> noticia entregada", texto)
        self.assertIn("sin categoría", texto)
        self.assertIsNone(seccion.generar(ctx("historial")))
        # Sin "ahora" usa la hora real: no debe romper.
        seccion.generar(ctx(registro_normal(), ahora=None))

    def test_nombre_de_fuente_con_temas_no_tapa_palabras(self):
        # Antes se quitaban todas las palabras de los nombres de las fuentes y
        # "Madrid" no podía subir por la fuente "Marca Real Madrid".
        registro = {"noticias": [
            entrada("El Madrid gana en Mestalla", 5, fuente="Marca Real Madrid"),
            entrada("Doblete de Mbappé con el Madrid", 6, fuente="El Mundo futbol"),
            entrada("El Madrid, líder | Marca Real Madrid", 7, fuente="Marca Real Madrid"),
        ]}
        texto = seccion.generar(ctx(registro))["texto"]
        self.assertIn("Madrid (+3)", texto)
        self.assertNotIn("Marca (+", texto)

    def test_titulo_de_categoria_y_palabras_con_guion(self):
        registro = {"noticias": [
            entrada("Victoria rock-bottom del Chelsea", 5),
            entrada("Otro partido rock-bottom", 6),
            entrada("Semana rock-bottom en Londres", 7),
        ]}
        contexto = ctx(registro)
        contexto["radar"] = {"categorias": [{"id": "futbol", "titulo": "Fútbol"}, None]}
        texto = seccion.generar(contexto)["texto"]
        self.assertIn("▇▇▇▇▇▇▇▇▇▇ 3 Fútbol", texto)
        # La clave es "bottom": no se enseña el trozo entero con el guion.
        self.assertIn("bottom (+3)", texto)
        self.assertNotIn("rock-bottom (+", texto)

    def test_fechas_fuera_de_rango_no_rompen(self):
        registro = registro_normal()
        registro["noticias"] += [{"titulo": "x", "visto": "0001-01-01T00:00:00"},
                                 {"titulo": "y", "visto": "9999-12-31T23:59:59"},
                                 {"titulo": "z", "visto": "0001-01-01T00:00:00+14:00"}]
        self.assertIn("<b>6</b>", seccion.generar(ctx(registro))["texto"])
        sin_zona = AHORA.replace(tzinfo=None)
        self.assertIsNotNone(seccion.generar(ctx(registro, ahora=sin_zona)))
        self.assertIsNone(seccion.generar(ctx(registro, ahora=datetime(1, 1, 1))))

    def test_visto_sin_zona_se_toma_como_utc(self):
        visto = (AHORA.astimezone(timezone.utc) - timedelta(hours=2)).replace(tzinfo=None)
        registro = {"noticias": [{"titulo": "x", "visto": visto.isoformat()}]}
        self.assertIn("<b>1</b>", seccion.generar(ctx(registro))["texto"])

    def test_escapa_html(self):
        registro = {"noticias": [
            entrada("<b>Alerta</b> Bruselas", 5, "<i>cat</i>", "<u>Medio</u>"),
            entrada("Bruselas <script>", 6, "<i>cat</i>", "<u>Medio</u>"),
        ]}
        texto = seccion.generar(ctx(registro))["texto"]
        self.assertIn("&lt;i&gt;cat&lt;/i&gt;", texto)
        self.assertIn("&lt;u&gt;Medio&lt;/u&gt;", texto)
        self.assertNotIn("<script>", texto)

    def test_muchas_categorias_se_agrupan(self):
        registro = {"noticias": [entrada(f"Titular {i}", i + 1, f"cat{i}") for i in range(9)]}
        texto = seccion.generar(ctx(registro))["texto"]
        self.assertIn("… y 3 en otras categorías", texto)

    def test_solo_los_domingos(self):
        self.assertEqual(seccion.DIAS_SEMANA, (6,))
        self.assertEqual(seccion.MOMENTOS, ("noche",))

    def test_cumple_contrato_con_el_motor(self):
        resultados, avisos = motor_secciones.ejecutar([seccion], ctx(registro_normal()))
        self.assertEqual(avisos, [])
        self.assertEqual(resultados[0]["id"], "semana")


if __name__ == "__main__":
    unittest.main()
