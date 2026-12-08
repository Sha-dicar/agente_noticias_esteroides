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
import presentacion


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

    def test_ignora_anios_numeros_cortos_palabras_cortas_y_vacias(self):
        self.assertEqual(
            fuentes.palabras_clave(
                "2026 1999 123 4,5% Premier League Nations"
            ),
            set(),
        )

    def test_numeros_con_separador_de_millares_cuentan(self):
        for titulo in ("pierde 20.000 puntos", "pierde 20,000 puntos", "20000"):
            with self.subTest(titulo=titulo):
                self.assertIn("20000", fuentes.palabras_clave(titulo))

    def test_numeros_grandes_con_varios_separadores(self):
        self.assertEqual(
            fuentes.palabras_clave("sube a 1.286.000 euros"), {"1286000"}
        )

    def test_decimales_y_porcentajes_no_son_numeros_clave(self):
        self.assertEqual(
            fuentes.palabras_clave("sube un 4,5% y un 12.5"), set()
        )

    def test_el_minimo_de_digitos_es_cuatro(self):
        self.assertEqual(fuentes.palabras_clave("999 1000"), {"1000"})

    def test_un_anio_no_cuenta_pero_un_numero_largo_si(self):
        self.assertEqual(fuentes.palabras_clave("2027 20270"), {"20270"})

    def test_signos_de_puntuacion_no_pegan_palabras(self):
        self.assertEqual(
            fuentes.palabras_clave("Pattinson,Robert—Pattinson!"),
            {"pattinson", "robert"},
        )

    def test_entradas_no_texto(self):
        for valor in (None, 5, [], ""):
            with self.subTest(valor=valor):
                self.assertEqual(fuentes.palabras_clave(valor), set())

    def test_palabras_cortas_clave_cuentan(self):
        self.assertEqual(
            fuentes.palabras_clave("Lesión de Curry en la NBA ante Utah"),
            {"lesion", "curry", "nba"},
        )
        self.assertTrue(
            misma(
                "Curry sufre lesiones de tobillo en la NBA",
                "Lesión de Curry ante Utah en la NBA",
            )
        )

    def test_plurales_en_es_se_normalizan(self):
        self.assertEqual(
            fuentes.palabras_clave("lesiones millones campeones"),
            {"lesion", "millon", "campeon"},
        )
        self.assertTrue(
            misma(
                "Sony invierte 50 millones en su nueva consola PS5",
                "PS5 recibe un millón extra de unidades de Sony",
            )
        )

    def test_palabras_de_relleno_generico_no_emparejan_noticias_distintas(self):
        self.assertFalse(
            misma(
                "El Real Madrid logra una gran victoria en la temporada",
                "El entrenador del Real Madrid habla de la victoria",
            )
        )
        self.assertFalse(
            misma(
                "OpenAI lanza nuevo modelo para la empresa",
                "El sistema de modelo de OpenAI cambia de versión",
            )
        )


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
        self.assertEqual(noticias._medio("", "BBC Sport"), "bbc sport")
        self.assertEqual(
            noticias._medio(fuentes.SIN_ENLACE, "Fuente"), "fuente"
        )

    def test_en_google_news_el_medio_es_el_nombre_de_la_fuente(self):
        enlace = "https://news.google.com/rss/articles/CBMi123"

        self.assertEqual(noticias._medio(enlace, "El Confidencial"), "el confidencial")
        self.assertEqual(
            noticias._medio(enlace, "El Nacional.cat"), "el nacional.cat"
        )

    def test_el_nombre_se_compara_sin_mayusculas_ni_espacios_repetidos(self):
        enlace = "https://news.google.com/rss/articles/x"

        self.assertEqual(
            noticias._medio(enlace, "  El   CONFIDENCIAL "),
            noticias._medio(enlace, "El Confidencial"),
        )

    def test_google_news_sin_nombre_cae_al_host(self):
        enlace = "https://news.google.com/rss/articles/x"

        self.assertEqual(noticias._medio(enlace, ""), "news.google.com")
        self.assertEqual(noticias._medio(enlace, None), "news.google.com")

    def test_solo_el_host_exacto_de_google_news_usa_el_nombre(self):
        self.assertEqual(
            noticias._medio("https://news.google.com.example.org/x", "Medio"),
            "news.google.com.example.org",
        )
        self.assertEqual(
            noticias._medio("https://www.news.google.com/x", "Medio"),
            "medio",
        )

    def test_dos_noticias_de_google_news_de_medios_distintos_se_comparan(self):
        # Antes ambas tenían el host news.google.com y nunca se comparaban.
        enlace = "https://news.google.com/rss/articles/x"
        medio_a = noticias._medio(enlace, "El Confidencial")
        medio_b = noticias._medio(enlace, "El Nacional.cat")

        self.assertTrue(
            noticias.misma_historia(
                RONALDINHO_BBC, medio_a, RONALDINHO_SKY, medio_b
            )
        )

    def test_dos_noticias_de_google_news_del_mismo_medio_no_coinciden(self):
        enlace = "https://news.google.com/rss/articles/x"
        medio = noticias._medio(enlace, "MARCA")

        self.assertFalse(
            noticias.misma_historia(
                RONALDINHO_BBC, medio, RONALDINHO_SKY, medio
            )
        )

    def test_el_ejemplo_real_del_ibex(self):
        confidencial = (
            "Bolsa e Ibex 35 hoy, en directo | ... el Ibex pierde los 20.000 "
            "puntos"
        )
        nacional = (
            "El Ibex-35 pierde los 20.000 puntos con el mercado pendiente de "
            "Anthropic y Nvidia"
        )
        enlace = "https://news.google.com/rss/articles/x"

        self.assertTrue(
            noticias.misma_historia(
                confidencial,
                noticias._medio(enlace, "El Confidencial"),
                nacional,
                noticias._medio(enlace, "El Nacional.cat"),
            )
        )

    def test_un_numero_compartido_solo_no_basta(self):
        self.assertFalse(
            misma(
                "El Ibex pierde 20.000 puntos",
                "La temperatura alcanza 20.000 metros de altitud",
            )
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

    def test_tambien_cuenta_si_es_de_otra_categoria(self):
        # Antes solo se miraba la misma categoría; ahora cualquiera, con la
        # cobertura mínima (aquí 2 de 3 palabras: 0,67).
        entrada_vista = self.entrada_historial(
            RONALDINHO_BBC, "https://www.bbc.co.uk/a", categoria="otra"
        )

        self.assertTrue(self.comprobar(self.nueva(), [entrada_vista]))

    def test_otra_categoria_exige_cobertura_minima_en_el_historial(self):
        # Comparten "resumen" y "resultado", pero son una parte pequeña de
        # los titulares: en la misma categoría se agrupan y en otra no.
        vista = self.entrada_historial(
            "Albacete 1-0 Celta Fortuna: resumen, goles y resultado",
            "https://www.as.com/futbol/a",
            categoria="futbol",
        )
        nueva = noticia(
            "El resumen de la noche NBA: Highlights, resultados y estadísticas",
            "https://www.gigantes.com/nba/b",
            fuente="Gigantes",
            categoria="baloncesto",
        )

        self.assertFalse(self.comprobar(nueva, [vista]))

        vista["categoria"] = "baloncesto"
        self.assertTrue(self.comprobar(nueva, [vista]))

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


ENLACE_GOOGLE = "https://news.google.com/rss/articles/{}"
IBEX_CONFIDENCIAL = (
    "Bolsa e Ibex 35 hoy, en directo | El Ibex pierde los 20.000 puntos"
)
IBEX_NACIONAL = (
    "El Ibex-35 pierde los 20.000 puntos con el mercado pendiente de "
    "Anthropic y Nvidia"
)


def noticia_google(titulo, medio, identificador, hace=HORA):
    return noticia(
        titulo,
        ENLACE_GOOGLE.format(identificador),
        hace=hace,
        fuente=medio,
        categoria="actualidad",
    )


class TestGoogleNewsMismaHistoria(unittest.TestCase):
    def repartir(self, listas):
        return noticias.repartir_por_turnos(listas, 10, set(), set())

    def test_dos_noticias_de_google_news_de_medios_distintos(self):
        listas = [
            [noticia_google(IBEX_CONFIDENCIAL, "El Confidencial", "a", 2 * HORA)],
            [noticia_google(IBEX_NACIONAL, "El Nacional.cat", "b", HORA)],
        ]

        elegidas, duplicadas, historia = self.repartir(listas)

        self.assertEqual(len(elegidas), 1)
        self.assertEqual((duplicadas, historia), (0, 1))

    def test_dos_de_google_news_del_mismo_medio_se_conservan(self):
        listas = [
            [
                noticia_google(IBEX_CONFIDENCIAL, "El Confidencial", "a"),
                noticia_google(IBEX_NACIONAL, "El Confidencial", "b", 2 * HORA),
            ]
        ]

        elegidas, _, historia = self.repartir(listas)

        self.assertEqual(len(elegidas), 2)
        self.assertEqual(historia, 0)

    def test_una_de_google_news_y_una_de_un_feed_directo(self):
        directa = noticia(
            IBEX_NACIONAL,
            "https://www.elnacional.cat/es/economia/ibex",
            hace=HORA,
            fuente="El Nacional",
            categoria="actualidad",
        )
        google = noticia_google(IBEX_CONFIDENCIAL, "El Confidencial", "a", 2 * HORA)

        elegidas, _, historia = self.repartir([[directa], [google]])

        self.assertEqual(len(elegidas), 1)
        self.assertEqual(historia, 1)

    def test_el_radar_con_temas_descarta_la_segunda(self):
        categorias = {
            "actualidad": {
                "titulo": "Actualidad",
                "temas": ["Ibex 35"],
                "fuentes": [
                    {
                        "nombre": "Directa",
                        "url": "https://feeds.example.com/directa",
                        "idioma": "es",
                        "tipo": "actualidad",
                    }
                ],
            }
        }
        directa = {
            "title": "Otra noticia sin relacion alguna",
            "link": "https://example.com/otra",
            "summary": "",
            "published_parsed": time.gmtime(AHORA - 5 * HORA),
        }

        def entrada_g(titulo, medio, identificador, hace):
            return {
                "title": f"{titulo} - {medio}",
                "link": ENLACE_GOOGLE.format(identificador),
                "summary": "",
                "published_parsed": time.gmtime(AHORA - hace),
                "source": {"title": medio},
            }

        respuestas = {
            "directa": (SimpleNamespace(entries=[directa], bozo=0), None),
            "google": (
                SimpleNamespace(
                    entries=[
                        entrada_g(IBEX_CONFIDENCIAL, "El Confidencial", "a", HORA),
                        entrada_g(IBEX_NACIONAL, "El Nacional.cat", "b", 2 * HORA),
                    ],
                    bozo=0,
                ),
                None,
            ),
        }

        def descargar(url):
            clave = "google" if "news.google.com" in url else url.rsplit("/", 1)[1]
            return respuestas[clave]

        with mock.patch(
            "noticias.fuentes.descargar_feed", side_effect=descargar
        ), mock.patch("noticias.time.time", return_value=AHORA), mock.patch(
            "noticias.time.sleep"
        ):
            radar = noticias.construir_radar(categorias, 7, 3, 8, None)

        titulos_radar = [n["titulo"] for n in radar["categorias"][0]["noticias"]]
        self.assertEqual(len(titulos_radar), 2)
        self.assertIn(IBEX_CONFIDENCIAL, titulos_radar)
        self.assertNotIn(IBEX_NACIONAL, titulos_radar)
        self.assertEqual(
            radar["categorias"][0]["omitidas"]["misma_historia"], 1
        )


class TestHistorialConGoogleNews(unittest.TestCase):
    def entrada_historial(self, titulo, medio, horas=1):
        from datetime import datetime, timezone

        enlace = ENLACE_GOOGLE.format("x")
        visto = datetime.fromtimestamp(AHORA - horas * HORA, timezone.utc)
        return {
            "clave_enlace": fuentes.clave_enlace(enlace),
            "clave_titulo": fuentes.clave_titulo(titulo),
            "titulo": titulo,
            "fuente": medio,
            "categoria": "actualidad",
            "visto": visto.isoformat(),
        }

    def comprobar(self, noticia_nueva, entradas):
        registro = {"version": 1, "noticias": entradas}
        with mock.patch("noticias.time.time", return_value=AHORA):
            return noticias.historia_ya_entregada(noticia_nueva, registro)

    def test_misma_historia_de_otro_medio_ya_entregada(self):
        nueva = noticia_google(IBEX_NACIONAL, "El Nacional.cat", "b")
        vista = self.entrada_historial(IBEX_CONFIDENCIAL, "El Confidencial")

        self.assertTrue(self.comprobar(nueva, [vista]))

    def test_del_mismo_medio_no_cuenta(self):
        nueva = noticia_google(IBEX_NACIONAL, "El Confidencial", "b")
        vista = self.entrada_historial(IBEX_CONFIDENCIAL, "El Confidencial")

        self.assertFalse(self.comprobar(nueva, [vista]))

    def test_el_nombre_del_medio_se_compara_sin_mayusculas(self):
        nueva = noticia_google(IBEX_NACIONAL, "EL CONFIDENCIAL", "b")
        vista = self.entrada_historial(IBEX_CONFIDENCIAL, "El  Confidencial")

        self.assertFalse(self.comprobar(nueva, [vista]))

    def test_entrada_de_google_news_frente_a_noticia_de_feed_directo(self):
        nueva = noticia(
            IBEX_NACIONAL,
            "https://www.elnacional.cat/es/economia/ibex",
            fuente="El Nacional",
            categoria="actualidad",
        )
        vista = self.entrada_historial(IBEX_CONFIDENCIAL, "El Confidencial")

        self.assertTrue(self.comprobar(nueva, [vista]))

    def test_entrada_sin_enlace_usa_el_nombre_de_la_fuente(self):
        nueva = noticia_google(IBEX_NACIONAL, "El Nacional.cat", "b")
        vista = self.entrada_historial(IBEX_CONFIDENCIAL, "El Confidencial")
        vista["clave_enlace"] = None

        self.assertTrue(self.comprobar(nueva, [vista]))


JENSEN_ARS = "Jensen Huang allies build a 'war room' to get him back at Nvidia"
JENSEN_BBC = (
    "Nvidia dismisses 'Bring Jensen Back' campaign as Trump backs effort to "
    "reinstate ex CEO"
)
ALBACETE = "Albacete 1-0 Celta Fortuna: resumen, goles y resultado"
NBA_RESUMEN = "El resumen de la noche NBA: Highlights, resultados y estadísticas"


class TestCoberturaEntreCategorias(unittest.TestCase):
    def test_el_ejemplo_de_nvidia_supera_la_cobertura(self):
        self.assertTrue(
            noticias.misma_historia(
                JENSEN_ARS,
                "arstechnica.com",
                JENSEN_BBC,
                "bbc.co.uk",
                noticias.COBERTURA_MINIMA_ENTRE_CATEGORIAS,
            )
        )

    def test_el_vocabulario_generico_no_la_supera(self):
        self.assertTrue(
            noticias.misma_historia(ALBACETE, "as.com", NBA_RESUMEN, "gigantes.com")
        )
        self.assertFalse(
            noticias.misma_historia(
                ALBACETE,
                "as.com",
                NBA_RESUMEN,
                "gigantes.com",
                noticias.COBERTURA_MINIMA_ENTRE_CATEGORIAS,
            )
        )

    def test_la_cobertura_se_calcula_sobre_el_titular_con_menos_palabras(self):
        # 2 palabras comunes sobre un titular de 2: cobertura 1,0.
        self.assertTrue(
            noticias.misma_historia(
                "Jensen Nvidia",
                "a.com",
                JENSEN_BBC,
                "b.com",
                0.99,
            )
        )

    def test_sin_cobertura_minima_se_comporta_como_antes(self):
        self.assertEqual(
            noticias.misma_historia(ALBACETE, "a", NBA_RESUMEN, "b"),
            noticias.misma_historia(ALBACETE, "a", NBA_RESUMEN, "b", 0.0),
        )

    def test_la_cobertura_no_sustituye_al_minimo_de_palabras(self):
        self.assertFalse(
            noticias.misma_historia(
                "Nvidia", "a.com", "Nvidia sube", "b.com", 0.1
            )
        )

    def test_cobertura_segun_la_categoria(self):
        self.assertEqual(noticias._cobertura_para("a", "a"), 0.0)
        self.assertEqual(
            noticias._cobertura_para("a", "b"),
            noticias.COBERTURA_MINIMA_ENTRE_CATEGORIAS,
        )
        self.assertEqual(noticias._cobertura_para(None, None), 0.0)

    def test_noticias_de_distintas_categorias_usan_la_cobertura(self):
        ars = noticia(
            JENSEN_ARS,
            "https://arstechnica.com/ia",
            fuente="Ars Technica",
            categoria="ia",
        )
        bbc = noticia(
            JENSEN_BBC,
            "https://www.bbc.co.uk/business",
            fuente="BBC",
            categoria="actualidad",
        )
        albacete = noticia(
            ALBACETE, "https://www.as.com/a", fuente="AS", categoria="futbol"
        )
        nba = noticia(
            NBA_RESUMEN,
            "https://www.gigantes.com/b",
            fuente="Gigantes",
            categoria="baloncesto",
        )

        self.assertTrue(noticias._misma_historia_noticias(ars, bbc))
        self.assertFalse(noticias._misma_historia_noticias(albacete, nba))
        # En la misma categoría no se exige cobertura.
        nba["categoria"] = "futbol"
        self.assertTrue(noticias._misma_historia_noticias(albacete, nba))


def categoria_con(titulo, nombre, **extra):
    datos = {
        "titulo": titulo,
        "fuentes": [
            {
                "nombre": nombre,
                "url": f"https://feeds.example.com/{nombre.lower()}",
                "idioma": "es",
                "tipo": "actualidad",
            }
        ],
    }
    datos.update(extra)
    return datos


def entrada_feed(titulo, enlace, hace=HORA):
    return {
        "title": titulo,
        "link": enlace,
        "summary": "",
        "published_parsed": time.gmtime(AHORA - hace),
    }


def construir_categorias(categorias, respuestas, registro=None, detalle=False, google=None):
    def descargar(url):
        if url.startswith("https://news.google.com/"):
            return google
        return respuestas[url.rsplit("/", 1)[1]]

    with mock.patch(
        "noticias.fuentes.descargar_feed", side_effect=descargar
    ), mock.patch("noticias.time.time", return_value=AHORA), mock.patch(
        "noticias.time.sleep"
    ):
        return noticias.construir_radar(
            categorias, 7, 3, 8, registro, detalle=detalle
        )


def feed_de(*entradas):
    return (SimpleNamespace(entries=list(entradas), bozo=0), None)


class TestRadarEntreCategorias(unittest.TestCase):
    OTRA = "Haaland marca dos goles en la victoria noruega"

    def categorias(self):
        return {
            "ia": categoria_con("IA", "Ars"),
            "actualidad": categoria_con("Actualidad", "BBC"),
        }

    def respuestas(self, hace_ars=2 * HORA, hace_bbc=HORA):
        return {
            "ars": feed_de(
                entrada_feed(JENSEN_ARS, "https://arstechnica.com/ia", hace_ars)
            ),
            "bbc": feed_de(
                entrada_feed(JENSEN_BBC, "https://www.bbc.co.uk/business", hace_bbc),
                entrada_feed(self.OTRA, "https://www.bbc.co.uk/otra", 3 * HORA),
            ),
        }

    def titulos(self, radar, indice):
        return [n["titulo"] for n in radar["categorias"][indice]["noticias"]]

    def test_la_misma_historia_queda_en_la_primera_categoria(self):
        radar = construir_categorias(self.categorias(), self.respuestas())

        self.assertEqual(self.titulos(radar, 0), [JENSEN_ARS])
        self.assertEqual(self.titulos(radar, 1), [self.OTRA])
        self.assertEqual(radar["categorias"][0]["omitidas"]["misma_historia"], 0)
        self.assertEqual(radar["categorias"][1]["omitidas"]["misma_historia"], 1)

    def test_gana_la_primera_categoria_aunque_la_segunda_sea_mas_reciente(self):
        radar = construir_categorias(
            self.categorias(), self.respuestas(hace_ars=20 * HORA, hace_bbc=60)
        )

        self.assertEqual(self.titulos(radar, 0), [JENSEN_ARS])
        self.assertNotIn(JENSEN_BBC, self.titulos(radar, 1))

    def test_mas_de_48_horas_de_diferencia_no_cuenta(self):
        radar = construir_categorias(
            self.categorias(), self.respuestas(hace_ars=60 * HORA, hace_bbc=HORA)
        )

        self.assertIn(JENSEN_BBC, self.titulos(radar, 1))

    def test_el_mismo_medio_en_dos_categorias_no_cuenta(self):
        categorias = {
            "ia": categoria_con("IA", "Ars"),
            "actualidad": categoria_con("Actualidad", "Ars2"),
        }
        respuestas = {
            "ars": feed_de(
                entrada_feed(JENSEN_ARS, "https://arstechnica.com/a", 2 * HORA)
            ),
            "ars2": feed_de(
                entrada_feed(JENSEN_BBC, "https://arstechnica.com/b", HORA)
            ),
        }

        radar = construir_categorias(categorias, respuestas)

        self.assertEqual(self.titulos(radar, 1), [JENSEN_BBC])

    def test_una_tercera_categoria_tambien_se_compara(self):
        categorias = {
            "ia": categoria_con("IA", "Ars"),
            "actualidad": categoria_con("Actualidad", "BBC"),
            "mercados": categoria_con("Mercados", "Cinco"),
        }
        respuestas = self.respuestas()
        respuestas["cinco"] = feed_de(
            entrada_feed(
                "Jensen Huang y Nvidia: la junta resiste la presión", "https://cincodias.elpais.com/x", HORA
            ),
            entrada_feed("Revolut investigada por blanqueo", "https://cincodias.elpais.com/y", 2 * HORA),
        )

        radar = construir_categorias(categorias, respuestas)

        self.assertEqual(self.titulos(radar, 2), ["Revolut investigada por blanqueo"])
        self.assertEqual(radar["categorias"][2]["omitidas"]["misma_historia"], 1)

    def test_el_vocabulario_generico_entre_categorias_no_agrupa(self):
        categorias = {
            "futbol": categoria_con("Fútbol", "AS"),
            "baloncesto": categoria_con("Baloncesto", "Gigantes"),
        }
        respuestas = {
            "as": feed_de(entrada_feed(ALBACETE, "https://www.as.com/a", HORA)),
            "gigantes": feed_de(
                entrada_feed(NBA_RESUMEN, "https://www.gigantes.com/b", HORA)
            ),
        }

        radar = construir_categorias(categorias, respuestas)

        self.assertEqual(self.titulos(radar, 1), [NBA_RESUMEN])
        self.assertEqual(radar["categorias"][1]["omitidas"]["misma_historia"], 0)

    def test_un_titulo_identico_sigue_contando_como_duplicada(self):
        respuestas = self.respuestas()
        respuestas["bbc"] = feed_de(
            entrada_feed(JENSEN_ARS, "https://www.bbc.co.uk/x", HORA),
            entrada_feed(self.OTRA, "https://www.bbc.co.uk/otra", 3 * HORA),
        )

        radar = construir_categorias(self.categorias(), respuestas)

        omitidas = radar["categorias"][1]["omitidas"]
        self.assertEqual(omitidas["duplicadas"], 1)
        self.assertEqual(omitidas["misma_historia"], 0)

    def test_una_sola_categoria_no_cambia(self):
        categorias = {"ia": categoria_con("IA", "Ars")}

        radar = construir_categorias(categorias, self.respuestas())

        self.assertEqual(self.titulos(radar, 0), [JENSEN_ARS])
        self.assertEqual(radar["categorias"][0]["omitidas"]["misma_historia"], 0)

    def test_las_noticias_de_temas_se_comparan_con_categorias_anteriores(self):
        categorias = {
            "ia": categoria_con("IA", "Ars"),
            "actualidad": categoria_con("Actualidad", "BBC", temas=["Nvidia"]),
        }
        respuestas = self.respuestas()
        respuestas["bbc"] = feed_de(
            entrada_feed(self.OTRA, "https://www.bbc.co.uk/otra", 3 * HORA)
        )
        google = feed_de(
            {
                "title": f"{JENSEN_BBC} - Reuters",
                "link": "https://news.google.com/rss/articles/x",
                "summary": "",
                "published_parsed": time.gmtime(AHORA - HORA),
                "source": {"title": "Reuters"},
            },
            {
                "title": "Revolut investigada por blanqueo - AS",
                "link": "https://news.google.com/rss/articles/y",
                "summary": "",
                "published_parsed": time.gmtime(AHORA - 2 * HORA),
                "source": {"title": "AS"},
            },
        )

        radar = construir_categorias(categorias, respuestas, google=google)

        self.assertEqual(
            self.titulos(radar, 1),
            [self.OTRA, "Revolut investigada por blanqueo"],
        )
        self.assertEqual(radar["categorias"][1]["omitidas"]["misma_historia"], 1)


class TestDetalleEntreCategorias(unittest.TestCase):
    def radar(self):
        categorias = {
            "ia": categoria_con("IA", "Ars"),
            "actualidad": categoria_con("Actualidad", "BBC"),
        }
        respuestas = {
            "ars": feed_de(
                entrada_feed(JENSEN_ARS, "https://arstechnica.com/ia", 2 * HORA)
            ),
            "bbc": feed_de(
                entrada_feed(JENSEN_BBC, "https://www.bbc.co.uk/business", HORA)
            ),
        }
        return construir_categorias(categorias, respuestas, detalle=True)

    def test_el_descarte_indica_la_categoria_de_la_pareja(self):
        radar = self.radar()

        (descarte,) = radar["categorias"][1]["descartes"]
        self.assertEqual(descarte["motivo"], "misma_historia")
        self.assertEqual(descarte["titulo"], JENSEN_BBC)
        self.assertEqual(descarte["coincide_titulo"], JENSEN_ARS)
        self.assertEqual(descarte["coincide_categoria"], "ia")

    def test_la_salida_menciona_la_otra_categoria_solo_si_difiere(self):
        import io
        from contextlib import redirect_stdout

        salida = io.StringIO()
        with redirect_stdout(salida):
            noticias.mostrar_radar(self.radar(), 400)

        texto = salida.getvalue()
        self.assertIn(f"≈ «{JENSEN_ARS}» (Ars) [categoría: ia]", texto)

        lineas = presentacion._lineas_descartes(
            [
                {
                    "motivo": "misma_historia",
                    "titulo": "A",
                    "fuente": "F",
                    "coincide_titulo": "B",
                    "coincide_fuente": "G",
                    "coincide_categoria": "ia",
                }
            ],
            "ia",
        )
        self.assertNotIn("categoría", " ".join(lineas))

    def test_el_recuento_coincide_con_los_descartes(self):
        radar = self.radar()

        categoria = radar["categorias"][1]
        self.assertEqual(
            len([d for d in categoria["descartes"] if d["motivo"] == "misma_historia"]),
            categoria["omitidas"]["misma_historia"],
        )


class TestHistorialEntreCategorias(unittest.TestCase):
    def respuestas(self):
        return {
            "ars": feed_de(
                entrada_feed(JENSEN_ARS, "https://arstechnica.com/ia", 2 * HORA)
            ),
            "bbc": feed_de(
                entrada_feed(JENSEN_BBC, "https://www.bbc.co.uk/business", HORA)
            ),
        }

    def test_la_historia_entregada_en_otra_categoria_no_vuelve_a_salir(self):
        from datetime import datetime, timezone

        # Primera ejecución: solo IA entrega la historia.
        radar = construir_categorias(
            {"ia": categoria_con("IA", "Ars")}, self.respuestas()
        )
        entregada = radar["categorias"][0]["noticias"][0]
        registro = historial.nuevo()
        with mock.patch("historial.datetime") as reloj:
            reloj.now.return_value = datetime.fromtimestamp(AHORA, timezone.utc)
            historial.registrar(registro, entregada)

        # Segunda ejecución: la misma historia de otro medio, en otra categoría.
        radar = construir_categorias(
            {"actualidad": categoria_con("Actualidad", "BBC")},
            self.respuestas(),
            registro=registro,
        )

        categoria = radar["categorias"][0]
        self.assertNotIn(JENSEN_BBC, [n["titulo"] for n in categoria["noticias"]])
        self.assertEqual(categoria["omitidas"]["ya_vistas"], 1)

    def test_otra_categoria_con_vocabulario_generico_no_cuenta_en_el_historial(self):
        from datetime import datetime, timezone

        registro = historial.nuevo()
        with mock.patch("historial.datetime") as reloj:
            reloj.now.return_value = datetime.fromtimestamp(AHORA, timezone.utc)
            historial.registrar(
                registro,
                noticia(
                    ALBACETE,
                    "https://www.as.com/a",
                    fuente="AS",
                    categoria="futbol",
                ),
            )

        radar = construir_categorias(
            {"baloncesto": categoria_con("Baloncesto", "Gigantes")},
            {
                "gigantes": feed_de(
                    entrada_feed(NBA_RESUMEN, "https://www.gigantes.com/b", HORA)
                )
            },
            registro=registro,
        )

        self.assertEqual(len(radar["categorias"][0]["noticias"]), 1)


if __name__ == "__main__":
    unittest.main()
