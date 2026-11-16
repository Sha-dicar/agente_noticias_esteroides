"""Pruebas de la detección de noticias de la misma historia, sin red.

Los titulares de ejemplo salen de feeds reales (BBC, Sky, Xataka, etc.) y se
usan solo como casos de prueba del método de palabras distintivas.
"""

import io
import time
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest import mock

import fuentes
import historial
import noticias


AHORA = 1_800_000_000
HORA = 3600

RONALDINHO_BBC = "Ronaldinho makes comeback in Ravenna win"
RONALDINHO_SKY = (
    "Brazil legend Ronaldinho involved in STUNNING opener on Ravenna debut!"
)

BBC = "bbc.co.uk"
SKY = "skysports.com"
XATAKA = "xataka.com"


def misma(titulo_a, titulo_b, medio_a=BBC, medio_b=SKY):
    return noticias.misma_historia(titulo_a, medio_a, titulo_b, medio_b)


class TestPalabrasClave(unittest.TestCase):
    def test_minusculas_sin_tildes_y_solo_palabras_largas(self):
        self.assertEqual(
            fuentes.palabras_clave("Ronaldinho makes comeback in Ravenna win"),
            {"ronaldinho", "comeback", "ravenna"},
        )

    def test_quita_tildes_y_mayusculas(self):
        self.assertEqual(
            fuentes.palabras_clave("BERNABÉU Tenerife"),
            {"bernabeu", "tenerife"},
        )

    def test_recorta_la_s_final(self):
        self.assertEqual(
            fuentes.palabras_clave("Data centers"), {"center"}
        )

    def test_ignora_numeros_palabras_cortas_y_vacias(self):
        self.assertEqual(
            fuentes.palabras_clave("2026 1286000 Premier League Nations"), set()
        )

    def test_signos_de_puntuacion_no_pegan_palabras(self):
        self.assertEqual(
            fuentes.palabras_clave("Pattinson,Robert—Pattinson!"),
            {"pattinson", "robert"},
        )

    def test_entradas_no_texto(self):
        for valor in (None, 5, [], ""):
            with self.subTest(valor=valor):
                self.assertEqual(fuentes.palabras_clave(valor), set())


class TestMismaHistoria(unittest.TestCase):
    def test_ejemplo_ronaldinho(self):
        self.assertTrue(misma(RONALDINHO_BBC, RONALDINHO_SKY))

    def test_casos_reales_de_la_misma_historia(self):
        pares = (
            (
                "La justicia italiana interviene a Revolut por fallos en sus "
                "sistemas de prevención del blanqueo",
                "La justicia italiana interviene el banco digital Revolut "
                "por sospechas de blanqueo",
            ),
            (
                '"Es Pattinson, Robert Pattinson": el actor británico será '
                "el nuevo James Bond",
                "Meet the new James Bond: Robert Pattinson",
            ),
            (
                "Yolanda Díaz retira su candidatura a la OIT horas antes de "
                "una votación que tenía perdida",
                "Yolanda Díaz retira su candidatura a la dirección general "
                "de la OIT",
            ),
            (
                "Las imágenes del homenaje a Jesús de Miguel en el "
                "Tenerife-Ceuta",
                "Tenerife return to action after death of De Miguel",
            ),
        )
        for a, b in pares:
            with self.subTest(a=a[:40]):
                self.assertTrue(misma(a, b, XATAKA, BBC))

    def test_una_sola_palabra_en_comun_no_basta(self):
        self.assertFalse(
            misma("Ronaldinho es incombustible", RONALDINHO_BBC)
        )

    def test_palabras_de_competicion_no_cuentan(self):
        self.assertFalse(
            misma(
                "Haaland helps Norway to win over Wales in Nations League",
                "England latest: Tuchel addresses No 1 battle and Nations "
                "League ambitions",
            )
        )

    def test_el_mismo_medio_nunca_es_la_misma_historia(self):
        self.assertFalse(
            misma(RONALDINHO_BBC, RONALDINHO_SKY, medio_a=BBC, medio_b=BBC)
        )

    def test_medio_vacio_no_se_considera_igual_a_otro_vacio(self):
        self.assertTrue(misma(RONALDINHO_BBC, RONALDINHO_SKY, "", ""))

    def test_es_simetrica(self):
        self.assertEqual(
            misma(RONALDINHO_BBC, RONALDINHO_SKY),
            misma(RONALDINHO_SKY, RONALDINHO_BBC, SKY, BBC),
        )

    def test_medio_por_host_sin_www_y_con_respaldo_al_nombre(self):
        self.assertEqual(
            noticias._medio("https://www.bbc.co.uk/sport/x", "BBC Sport"),
            "bbc.co.uk",
        )
        self.assertEqual(noticias._medio("", "BBC Sport"), "BBC Sport")
        self.assertEqual(
            noticias._medio(fuentes.SIN_ENLACE, "Fuente"), "Fuente"
        )


def noticia(titulo, enlace, hace=HORA, fuente="Fuente", categoria="futbol"):
    return {
        "titulo": titulo,
        "enlace": enlace,
        "fuente": fuente,
        "categoria": categoria,
        "fecha": AHORA - hace,
        "descripcion": "",
    }


class TestRepartirConMismaHistoria(unittest.TestCase):
    def repartir(self, listas, maximo=10):
        with mock.patch("noticias.time.time", return_value=AHORA):
            return noticias.repartir_por_turnos(listas, maximo, set(), set())

    def test_deja_una_de_las_dos_noticias_de_la_misma_historia(self):
        listas = [
            [noticia(RONALDINHO_BBC, "https://www.bbc.co.uk/a", 2 * HORA)],
            [noticia(RONALDINHO_SKY, "https://www.skysports.com/b", HORA)],
        ]

        elegidas, duplicadas, historia = self.repartir(listas)

        self.assertEqual(len(elegidas), 1)
        self.assertEqual(duplicadas, 0)
        self.assertEqual(historia, 1)

    def test_se_queda_con_la_de_la_fuente_mas_reciente(self):
        listas = [
            [noticia(RONALDINHO_BBC, "https://www.bbc.co.uk/a", 5 * HORA)],
            [noticia(RONALDINHO_SKY, "https://www.skysports.com/b", HORA)],
        ]

        elegidas, _, _ = self.repartir(listas)

        self.assertEqual(elegidas[0]["titulo"], RONALDINHO_SKY)

    def test_una_noticia_distinta_se_conserva(self):
        listas = [
            [noticia(RONALDINHO_BBC, "https://www.bbc.co.uk/a", 2 * HORA)],
            [noticia(RONALDINHO_SKY, "https://www.skysports.com/b", HORA)],
            [
                noticia(
                    "Haaland scores twice in Norway victory",
                    "https://www.marca.com/c",
                    3 * HORA,
                )
            ],
        ]

        elegidas, _, historia = self.repartir(listas)

        self.assertEqual(len(elegidas), 2)
        self.assertEqual(historia, 1)

    def test_mas_de_48_horas_de_diferencia_no_es_la_misma_historia(self):
        listas = [
            [noticia(RONALDINHO_BBC, "https://www.bbc.co.uk/a", 60 * HORA)],
            [noticia(RONALDINHO_SKY, "https://www.skysports.com/b", HORA)],
        ]

        elegidas, _, historia = self.repartir(listas)

        self.assertEqual(len(elegidas), 2)
        self.assertEqual(historia, 0)

    def test_dos_noticias_del_mismo_medio_se_conservan(self):
        listas = [
            [
                noticia(RONALDINHO_BBC, "https://www.bbc.co.uk/a", HORA),
                noticia(
                    RONALDINHO_SKY, "https://www.bbc.co.uk/b", 2 * HORA
                ),
            ]
        ]

        elegidas, _, historia = self.repartir(listas)

        self.assertEqual(len(elegidas), 2)
        self.assertEqual(historia, 0)

    def test_una_saga_con_varias_fuentes_queda_en_una(self):
        titulos = (
            "Guerra interna por el control de Nvidia: la vuelta de Jensen "
            "Huang como CEO",
            '"Traigan a Jensen de vuelta": campaña a favor del regreso a '
            "Nvidia",
            "Trump backs return of ex-Nvidia boss after 'Bring Jensen Back' "
            "campaign",
            "Jensen Huang allies build a war room to get him back at Nvidia",
        )
        medios = ("xataka.com", "bbc.com", "bbc.co.uk", "arstechnica.com")
        listas = [
            [noticia(t, f"https://www.{m}/n", (i + 1) * HORA)]
            for i, (t, m) in enumerate(zip(titulos, medios))
        ]

        elegidas, _, historia = self.repartir(listas)

        self.assertEqual(len(elegidas), 1)
        self.assertEqual(historia, 3)

    def test_el_limite_de_la_categoria_sigue_aplicandose(self):
        titulos = (
            "Haaland scores twice in Norway victory",
            "Robertson breaks Scotland caps record",
            "Tuchel praises England defence",
            "Revolut investigated over laundering",
            "Pattinson confirmed as Bond",
        )
        listas = [
            [noticia(titulo, f"https://{i}.com/n", (i + 1) * HORA)]
            for i, titulo in enumerate(titulos)
        ]

        elegidas, _, historia = self.repartir(listas, maximo=3)

        self.assertEqual(len(elegidas), 3)
        self.assertEqual(historia, 0)


FUENTE_A = {
    "nombre": "BBC Sport futbol",
    "url": "https://feeds.example.com/a",
    "idioma": "en",
    "tipo": "actualidad",
}
FUENTE_B = {
    "nombre": "Sky Sports futbol",
    "url": "https://feeds.example.com/b",
    "idioma": "en",
    "tipo": "actualidad",
}


def entrada(titulo, enlace, hace=HORA):
    return {
        "title": titulo,
        "link": enlace,
        "summary": "",
        "published_parsed": time.gmtime(AHORA - hace),
    }


def feed(*entradas):
    return (SimpleNamespace(entries=list(entradas), bozo=0), None)


def construir(respuestas, registro=None):
    categorias = {
        "futbol": {"titulo": "Fútbol", "fuentes": [FUENTE_A, FUENTE_B]}
    }
    with mock.patch(
        "noticias.fuentes.descargar_feed",
        side_effect=lambda url: respuestas[url.rsplit("/", 1)[1]],
    ), mock.patch("noticias.time.time", return_value=AHORA), mock.patch(
        "noticias.time.sleep"
    ):
        return noticias.construir_radar(categorias, 7, 3, 8, registro)


class TestRadarConMismaHistoria(unittest.TestCase):
    def respuestas(self):
        return {
            "a": feed(
                entrada(
                    RONALDINHO_BBC, "https://www.bbc.co.uk/sport/a", 2 * HORA
                )
            ),
            "b": feed(
                entrada(
                    RONALDINHO_SKY, "https://www.skysports.com/b", HORA
                )
            ),
        }

    def test_el_radar_deja_una_y_lo_cuenta_aparte(self):
        radar = construir(self.respuestas())

        categoria = radar["categorias"][0]
        self.assertEqual(len(categoria["noticias"]), 1)
        self.assertEqual(categoria["omitidas"]["misma_historia"], 1)
        self.assertEqual(categoria["omitidas"]["duplicadas"], 0)
        self.assertEqual(radar["resumen"]["con_error"], 0)

    def test_la_salida_por_terminal_informa_de_la_misma_historia(self):
        radar = construir(self.respuestas())
        salida = io.StringIO()

        with redirect_stdout(salida):
            noticias.mostrar_radar(radar, 400)

        self.assertIn("1 misma historia", salida.getvalue())

    def test_historial_la_descartada_no_vuelve_a_salir(self):
        # Primera ejecución: sale una y se registra como entregada.
        radar = construir(self.respuestas())
        entregada = radar["categorias"][0]["noticias"][0]
        registro = historial.nuevo()
        with mock.patch(
            "historial.datetime"
        ) as reloj:
            from datetime import datetime, timezone

            reloj.now.return_value = datetime.fromtimestamp(
                AHORA, timezone.utc
            )
            historial.registrar(registro, entregada)

        # Segunda ejecución: la otra medio de la misma historia no debe salir.
        radar = construir(self.respuestas(), registro=registro)

        categoria = radar["categorias"][0]
        self.assertEqual(categoria["noticias"], [])
        self.assertEqual(categoria["omitidas"]["ya_vistas"], 2)

    def test_historial_sin_historia_parecida_no_afecta(self):
        registro = historial.nuevo()
        with mock.patch("historial.datetime") as reloj:
            from datetime import datetime, timezone

            reloj.now.return_value = datetime.fromtimestamp(
                AHORA, timezone.utc
            )
            historial.registrar(
                registro,
                noticia(
                    "Haaland scores twice in Norway victory",
                    "https://www.marca.com/x",
                    fuente="Marca",
                ),
            )

        radar = construir(self.respuestas(), registro=registro)

        self.assertEqual(len(radar["categorias"][0]["noticias"]), 1)


class TestHistoriaYaEntregada(unittest.TestCase):
    def entrada_historial(
        self, titulo, enlace, categoria="futbol", horas=1, fuente="Fuente"
    ):
        from datetime import datetime, timezone

        visto = datetime.fromtimestamp(AHORA - horas * HORA, timezone.utc)
        return {
            "clave_enlace": fuentes.clave_enlace(enlace),
            "clave_titulo": fuentes.clave_titulo(titulo),
            "titulo": titulo,
            "fuente": fuente,
            "categoria": categoria,
            "visto": visto.isoformat(),
        }

    def comprobar(self, noticia_nueva, entradas):
        registro = {"version": 1, "noticias": entradas}
        with mock.patch("noticias.time.time", return_value=AHORA):
            return noticias.historia_ya_entregada(noticia_nueva, registro)

    def nueva(self, **cambios):
        datos = noticia(
            RONALDINHO_SKY,
            "https://www.skysports.com/b",
            categoria="futbol",
        )
        datos.update(cambios)
        return datos

    def test_misma_historia_reciente_de_otro_medio(self):
        entrada_vista = self.entrada_historial(
            RONALDINHO_BBC, "https://www.bbc.co.uk/a"
        )

        self.assertTrue(self.comprobar(self.nueva(), [entrada_vista]))

    def test_no_cuenta_si_es_de_otra_categoria(self):
        entrada_vista = self.entrada_historial(
            RONALDINHO_BBC, "https://www.bbc.co.uk/a", categoria="otra"
        )

        self.assertFalse(self.comprobar(self.nueva(), [entrada_vista]))

    def test_no_cuenta_si_la_entrada_es_antigua(self):
        entrada_vista = self.entrada_historial(
            RONALDINHO_BBC, "https://www.bbc.co.uk/a", horas=72
        )

        self.assertFalse(self.comprobar(self.nueva(), [entrada_vista]))

    def test_no_cuenta_si_es_del_mismo_medio(self):
        entrada_vista = self.entrada_historial(
            RONALDINHO_BBC, "https://www.skysports.com/otra"
        )

        self.assertFalse(self.comprobar(self.nueva(), [entrada_vista]))

    def test_entradas_malformadas_se_ignoran(self):
        basura = [
            "texto",
            {},
            {"categoria": "futbol", "visto": "no es una fecha"},
            {"categoria": "futbol", "visto": None},
        ]

        self.assertFalse(self.comprobar(self.nueva(), basura))

    def test_historial_vacio_o_ausente(self):
        self.assertFalse(self.comprobar(self.nueva(), []))
        self.assertFalse(noticias.historia_ya_entregada(self.nueva(), None))


if __name__ == "__main__":
    unittest.main()
