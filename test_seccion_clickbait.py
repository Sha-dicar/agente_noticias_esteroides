"""Pruebas de la sección clickbait (sin red, con radares inventados)."""

import unittest
from datetime import datetime

import motor_secciones
import telegram_texto
from secciones import clickbait as seccion


def noticia(titulo, fuente="Diario Uno"):
    return {"titulo": titulo, "enlace": "https://ejemplo.com/a", "fuente": fuente,
            "categoria": "x", "fecha": None, "descripcion": "", "imagen": None,
            "tipo": "noticias", "idioma": "es"}


def radar_con(noticias):
    return {"categorias": [{"id": "x", "titulo": "X", "omitidas": {},
                            "noticias": noticias}],
            "resumen": {}, "avisos": [], "dormidas": []}


def ctx(radar):
    return {"hoy": datetime(2026, 12, 21).date(), "ahora": datetime(2026, 12, 21, 23, 17),
            "momento": "noche", "opciones": {}, "radar": radar, "registro": None,
            "seguidos": []}


class PruebasPuntuar(unittest.TestCase):
    def test_reglas(self):
        self.assertEqual(seccion.puntuar("No creerás lo que pasó después"),
                         (6, ["frase gancho «no creerás»",
                              "frase gancho «lo que pasó después»"]))
        # Sin tildes también cuenta.
        self.assertEqual(seccion.puntuar("no creeras esto")[0], 3)
        self.assertEqual(seccion.puntuar("7 cosas que hacer en Madrid"), (2, ["titular-lista"]))
        self.assertEqual(seccion.puntuar("ÚLTIMA HORA en Madrid")[1], ["MAYÚSCULAS"])
        # Las siglas cortas no cuentan como mayúsculas.
        self.assertEqual(seccion.puntuar("La NBA y la UEFA"), (0, []))
        self.assertEqual(seccion.puntuar("¡Brutal!")[0], 2)
        self.assertEqual(seccion.puntuar("¿Qué pasa?"), (1, ["pregunta"]))
        self.assertEqual(seccion.puntuar("You won’t believe this")[0], 3)
        # "así es" solo como palabras completas.
        self.assertEqual(seccion.puntuar("Así es el nuevo móvil")[0], 2)
        self.assertEqual(seccion.puntuar("Casi estamos")[0], 0)
        self.assertEqual(seccion.puntuar(None), (0, []))

    def test_siglas_largas_no_son_gritar(self):
        # Antes bastaba una palabra de 5 letras en mayúsculas: NVIDIA, AEMET o
        # KOTOR sumaban 2 puntos y con un "?" ya salían como clickbait.
        for titular in ("¿Sube NVIDIA tras presentar la RTX 5090?",
                        "La AEMET avisa: ¿llegará la nieve a Madrid?",
                        "Star Wars: KOTOR, ¿remake por fin?",
                        "EN DIRECTO | Real Madrid - Barcelona",
                        "Acuerdo entre PP y PSOE para renovar el CGPJ"):
            self.assertLess(seccion.puntuar(titular)[0], seccion.UMBRAL, titular)
        self.assertTrue(seccion.grita_en_mayusculas("NO TE LO VAS A CREER"))
        self.assertFalse(seccion.grita_en_mayusculas("La OTAN y la UNESCO"))

    def test_titulares_reales_de_ejemplo(self):
        normales = [
            "El Real Madrid gana 3-1 al Sevilla con doblete de Mbappé",
            "Las 5 claves del acuerdo entre PP y PSOE para renovar el CGPJ",
            "Polémica en el Bernabéu por el penalti no pitado a Vinícius",
            "Así es el nuevo iPhone 18: todo lo que sabemos",
            "¿Qué pasa si no presento la declaración de la renta a tiempo?",
            "El IBEX 35 cierra con una subida del 1,2% impulsado por la banca",
        ]
        cebos = [
            "No creerás lo que ha hecho este jubilado con 2.000 euros",
            "El truco para ahorrar en la luz que nadie te cuenta",
            "10 cosas que no sabías de tu móvil y te sorprenderá conocer",
            "ÚLTIMA HORA: brutal accidente en la A-7, ¡tráfico cortado!",
            "Esto es lo que cobra un controlador aéreo en España",
        ]
        for titular in normales:
            self.assertLess(seccion.puntuar(titular)[0], seccion.UMBRAL, titular)
        for titular in cebos:
            self.assertGreaterEqual(seccion.puntuar(titular)[0], seccion.UMBRAL, titular)


class PruebasClickbait(unittest.TestCase):
    def test_normal_muestra_los_tres_mejores(self):
        radar = radar_con([
            noticia("El Gobierno aprueba los presupuestos"),
            noticia("No creerás lo que pasó después del partido", "Medio A"),
            noticia("¡Brutal! Así es el nuevo móvil", "Medio B"),
            noticia("Esto es lo que cobra un futbolista", "Medio C"),
            noticia("7 cosas que no sabías", "Medio D"),
            noticia("¿Llueve mañana?"),
        ])
        texto = seccion.generar(ctx(radar))["texto"]
        self.assertIn("1. <a href=\"https://ejemplo.com/a\">No creerás lo que pasó", texto)
        self.assertIn("🎣 6 pts", texto)
        self.assertIn("🎣 4 pts", texto)  # ¡Brutal! Así es: 2 + 1 + 1
        self.assertIn("Esto es lo que cobra", texto)
        self.assertNotIn("7 cosas", texto)  # 2 puntos, bajo el umbral
        self.assertNotIn("presupuestos", texto)
        self.assertIn("— <i>Medio A</i>", texto)
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)

    def test_ninguno_sobre_el_umbral_devuelve_none(self):
        radar = radar_con([noticia("El Gobierno aprueba los presupuestos"),
                           noticia("¿Llueve mañana?")])
        self.assertIsNone(seccion.generar(ctx(radar)))

    def test_vacio_o_none(self):
        self.assertIsNone(seccion.generar(ctx(None)))
        self.assertIsNone(seccion.generar(ctx({})))
        self.assertIsNone(seccion.generar(ctx(radar_con([]))))

    def test_datos_raros_no_rompen(self):
        raro = {"categorias": [None, 3, {"noticias": [None, {"titulo": 5},
                                                       {"titulo": "¡¡¡INCREÍBLE!!!",
                                                        "enlace": None, "fuente": 7}]}]}
        texto = seccion.generar(ctx(raro))["texto"]
        self.assertIn("1. ¡¡¡INCREÍBLE!!!", texto)
        self.assertIsNone(seccion.generar(ctx("radar")))

    def test_titular_repetido_cuenta_una_vez(self):
        radar = {"categorias": [{"noticias": [noticia("No creerás esto")]},
                                {"noticias": [noticia("No creerás esto")]}]}
        texto = seccion.generar(ctx(radar))["texto"]
        self.assertNotIn("2.", texto)

    def test_escapa_html(self):
        radar = radar_con([noticia("<b>No creerás</b> & <script>", "<i>M</i>")])
        texto = seccion.generar(ctx(radar))["texto"]
        self.assertIn("&lt;b&gt;No creerás&lt;/b&gt; &amp; &lt;script&gt;", texto)
        self.assertIn("&lt;i&gt;M&lt;/i&gt;", texto)

    def test_cumple_contrato_con_el_motor(self):
        radar = radar_con([noticia("No creerás esto")])
        resultados, avisos = motor_secciones.ejecutar([seccion], ctx(radar))
        self.assertEqual(avisos, [])
        self.assertEqual(resultados[0]["id"], "clickbait")


if __name__ == "__main__":
    unittest.main()
