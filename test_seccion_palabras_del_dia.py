"""Pruebas de la sección palabras_del_dia (sin red, con radares inventados)."""

import unittest
from datetime import datetime, timedelta, timezone

import motor_secciones
import telegram_texto
from secciones import palabras_del_dia as seccion


ZONA = timezone(timedelta(hours=1))
AHORA = datetime(2026, 12, 21, 23, 17, tzinfo=ZONA)


def noticia(titulo, fuente="Diario Uno", categoria="actualidad"):
    return {"titulo": titulo, "enlace": "https://ejemplo.com/a", "fuente": fuente,
            "categoria": categoria, "fecha": None, "descripcion": "",
            "imagen": None, "tipo": "noticias", "idioma": "es"}


def radar_con(noticias):
    return {"categorias": [{"id": "actualidad", "titulo": "Actualidad",
                            "noticias": noticias, "omitidas": {}}],
            "resumen": {}, "avisos": [], "dormidas": []}


def ctx(radar=None, registro=None):
    return {"hoy": AHORA.date(), "ahora": AHORA, "momento": "noche",
            "opciones": {}, "radar": radar, "registro": registro, "seguidos": []}


RADAR_NORMAL = radar_con([
    noticia("Mbappé marca y el Madrid gana en Valencia"),
    noticia("Mbappé, lesionado: las pruebas confirman la lesión"),
    noticia("Valencia celebra la Navidad con Mbappé en la grada"),
    noticia("La Navidad dispara las compras en Valencia"),
    noticia("Trump anuncia aranceles y la bolsa cae"),
    noticia("Trump insiste en los aranceles"),
    noticia("Navidad tranquila en Bruselas | Mundo Deportivo", fuente="Mundo Deportivo"),
])


class PruebasPalabrasDelDia(unittest.TestCase):
    def test_normal_cuenta_y_pone_negrita(self):
        resultado = seccion.generar(ctx(RADAR_NORMAL))
        texto = resultado["texto"]
        # Mbappé, Valencia y Navidad salen 3 veces: son las tres primeras.
        self.assertIn("<b>Mbappé</b> ×3", texto)
        self.assertIn("<b>Navidad</b> ×3", texto)
        self.assertIn("<b>Valencia</b> ×3", texto)
        self.assertIn("aranceles ×2", texto)
        self.assertIn("Trump ×2", texto)
        # El nombre del medio no cuenta como palabra del día.
        self.assertNotIn("Deportivo", texto)
        self.assertEqual(resultado["avisos"], [])
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)

    def test_incluye_historial_ultimas_24_horas(self):
        ahora_utc = AHORA.astimezone(timezone.utc)
        reciente = (ahora_utc - timedelta(hours=3)).isoformat()
        viejo = (ahora_utc - timedelta(hours=30)).isoformat()
        registro = {"version": 1, "noticias": [
            {"titulo": "Groenlandia vota hoy", "fuente": "X", "visto": reciente},
            {"titulo": "Groenlandia, en el foco", "fuente": "X", "visto": reciente},
            {"titulo": "Groenlandia otra vez", "fuente": "X", "visto": viejo},
        ]}
        texto = seccion.generar(ctx(RADAR_NORMAL, registro))["texto"]
        self.assertIn("Groenlandia ×2", texto)

    def test_nombre_de_fuente_con_temas_no_tapa_palabras(self):
        # Antes se quitaban todas las palabras de los nombres de las fuentes y
        # "Madrid" no salía nunca por la fuente "Marca Real Madrid".
        radar = radar_con([
            noticia("El Madrid gana en Mestalla", fuente="Marca Real Madrid"),
            noticia("Mbappé salva al Madrid", fuente="El Mundo futbol"),
            noticia("El Madrid y Mbappé, líderes | Marca Real Madrid",
                    fuente="Marca Real Madrid"),
            noticia("Mbappé, el mejor del año en Mestalla"),
        ])
        texto = seccion.generar(ctx(radar))["texto"]
        self.assertIn("<b>Madrid</b> ×3", texto)
        self.assertIn("<b>Mbappé</b> ×3", texto)
        # El " | Marca Real Madrid" del final no suma palabras.
        self.assertNotIn("Marca", texto)
        self.assertEqual(seccion.quitar_medio("Navidad | Mundo Deportivo", "mundo deportivo"),
                         "Navidad")
        self.assertEqual(seccion.quitar_medio(7, "X"), "")

    def test_forma_de_palabra_con_guion(self):
        radar = radar_con([noticia("Derrota rock-bottom del Chelsea ante el Arsenal"),
                           noticia("Chelsea, rock-bottom otra vez; Arsenal líder"),
                           noticia("El Arsenal mira al Chelsea rock-bottom")])
        texto = seccion.generar(ctx(radar))["texto"]
        self.assertIn("<b>bottom</b> ×3", texto)
        self.assertNotIn("rock-bottom", texto)

    def test_vacio_o_none_devuelve_none(self):
        self.assertIsNone(seccion.generar(ctx(None, None)))
        self.assertIsNone(seccion.generar(ctx(radar_con([]), {"noticias": []})))
        self.assertIsNone(seccion.generar(ctx({}, {})))

    def test_pocas_palabras_repetidas_devuelve_none(self):
        radar = radar_con([noticia("Primera historia distinta"),
                           noticia("Segunda crónica diferente")])
        self.assertIsNone(seccion.generar(ctx(radar)))

    def test_datos_raros_no_rompen(self):
        raro = {"categorias": [None, 5, {"noticias": [None, {"titulo": None},
                                                       {"titulo": 7}]}]}
        registro = {"noticias": [None, {"visto": "ayer"}, {"titulo": "x"}, 3]}
        self.assertIsNone(seccion.generar(ctx(raro, registro)))
        self.assertIsNone(seccion.generar(ctx("radar", ["no"])))

    def test_escapa_html(self):
        radar = radar_con([noticia("<script>alerta</script> Navidad Bruselas"),
                           noticia("Navidad <b>Bruselas</b> otra"),
                           noticia("Navidad &amp; Bruselas también"),
                           noticia("Alerta <script>alerta</script>")])
        texto = seccion.generar(ctx(radar))["texto"]
        self.assertNotIn("<script>", texto)
        self.assertNotIn("<b>Bruselas</b> otra", texto)

    def test_cumple_contrato_con_el_motor(self):
        resultados, avisos = motor_secciones.ejecutar([seccion], ctx(RADAR_NORMAL))
        self.assertEqual(avisos, [])
        self.assertEqual(resultados[0]["id"], "palabras_del_dia")


if __name__ == "__main__":
    unittest.main()
