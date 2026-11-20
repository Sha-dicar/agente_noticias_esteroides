"""Pruebas de los temas de cada categoría como fuente de Google News.

Sin red: descargar_feed y time están simulados.
"""

import io
import sys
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


def entrada(titulo, enlace, hace=HORA, **extra):
    datos = {
        "title": titulo,
        "link": enlace,
        "summary": f"{titulo} Medio",
        "published_parsed": time.gmtime(AHORA - hace),
    }
    datos.update(extra)
    return datos


def entrada_google(titulo, medio, hace=HORA, identificador="x"):
    """Entrada con el formato de Google News: sufijo, source y enlace propio."""
    return entrada(
        f"{titulo} - {medio}",
        f"https://news.google.com/rss/articles/{identificador}",
        hace,
        source={"title": medio, "href": f"https://{medio.lower()}.com"},
    )


def feed(*entradas):
    return (SimpleNamespace(entries=list(entradas), bozo=0), None)


def fuente(nombre):
    return {
        "nombre": nombre,
        "url": f"https://feeds.example.com/{nombre.lower()}",
        "idioma": "es",
        "tipo": "actualidad",
    }


def categoria(*nombres, temas=None, **extra):
    datos = {"titulo": "Categoría", "fuentes": [fuente(n) for n in nombres]}
    if temas is not None:
        datos["temas"] = temas
    datos.update(extra)
    return datos


def construir(
    categorias,
    directas,
    google=None,
    usar_temas=True,
    max_categoria=8,
    registro=None,
):
    """Ejecuta construir_radar. `google` es la respuesta de Google News."""
    peticiones = []
    # Si `google` es una lista, cada petición a Google News toma la siguiente.
    secuencia = iter(google) if isinstance(google, list) else None

    def descargar(url):
        peticiones.append(url)
        if url.startswith("https://news.google.com/"):
            return next(secuencia) if secuencia is not None else google
        return directas[url.rsplit("/", 1)[1]]

    with mock.patch(
        "noticias.fuentes.descargar_feed", side_effect=descargar
    ), mock.patch("noticias.time.time", return_value=AHORA), mock.patch(
        "noticias.time.sleep"
    ) as dormir:
        radar = noticias.construir_radar(
            categorias, 7, 3, max_categoria, registro, usar_temas=usar_temas
        )
    construir.dormir = dormir
    return radar, peticiones


def titulos(radar, indice=0):
    return [n["titulo"] for n in radar["categorias"][indice]["noticias"]]


class TestConsultaDeTemas(unittest.TestCase):
    def test_une_con_or_y_entrecomilla(self):
        self.assertEqual(
            noticias.construir_consulta_temas(
                ["Real Madrid", "LaLiga", "Premier League"]
            ),
            '"Real Madrid" OR "LaLiga" OR "Premier League"',
        )

    def test_un_solo_tema(self):
        self.assertEqual(
            noticias.construir_consulta_temas(["Power BI"]), '"Power BI"'
        )

    def test_limpia_comillas_y_espacios_y_salta_los_vacios(self):
        self.assertEqual(
            noticias.construir_consulta_temas(
                ['  Real   "Madrid" ', "   ", '""']
            ),
            '"Real Madrid"',
        )

    def test_sin_temas_la_consulta_es_vacia(self):
        self.assertEqual(noticias.construir_consulta_temas([]), "")


class TestFuenteDeTemas(unittest.TestCase):
    def test_sin_temas_no_hay_fuente(self):
        for cat in ({}, {"temas": []}, {"temas": None}, {"temas": ["  "]}):
            with self.subTest(cat=cat):
                self.assertIsNone(noticias.fuente_de_temas(cat))

    def test_url_de_google_news_con_la_consulta(self):
        fuente_temas = noticias.fuente_de_temas(
            {"temas": ["Real Madrid", "LaLiga"]}
        )

        self.assertEqual(
            fuente_temas["url"],
            noticias.construir_url('"Real Madrid" OR "LaLiga"'),
        )
        self.assertTrue(
            fuente_temas["url"].startswith("https://news.google.com/rss/search")
        )
        self.assertIn("%22Real+Madrid%22+OR+%22LaLiga%22", fuente_temas["url"])

    def test_campos_de_la_fuente_sintetica(self):
        fuente_temas = noticias.fuente_de_temas({"temas": ["IA"]})

        self.assertEqual(fuente_temas["nombre"], noticias.NOMBRE_FUENTE_TEMAS)
        self.assertEqual(fuente_temas["tipo"], "actualidad")
        self.assertEqual(fuente_temas["idioma"], "es")
        self.assertEqual(fuente_temas["max"], noticias.CANDIDATAS_TEMAS)
        self.assertTrue(fuente_temas["google_news"])
        # Pasa la misma validación que las fuentes de config.json.
        self.assertIsNone(noticias.validar_fuente(fuente_temas))


class TestNormalizarGoogleNews(unittest.TestCase):
    def normalizar(self, entrada_feed):
        return fuentes.normalizar_entrada_google_news(
            entrada_feed, "cat", "actualidad", "es", noticias.limpiar_descripcion
        )

    def test_quita_el_sufijo_del_medio_y_usa_el_medio_como_fuente(self):
        noticia = self.normalizar(
            entrada_google("El Madrid gana al Besiktas", "MARCA")
        )

        self.assertEqual(noticia["titulo"], "El Madrid gana al Besiktas")
        self.assertEqual(noticia["fuente"], "MARCA")

    def test_la_descripcion_queda_vacia(self):
        noticia = self.normalizar(entrada_google("Titular", "AS"))

        self.assertEqual(noticia["descripcion"], "")
        self.assertIsNone(noticia["imagen"])

    def test_el_enlace_es_el_de_google_news(self):
        noticia = self.normalizar(entrada_google("Titular", "AS", identificador="abc"))

        self.assertEqual(
            noticia["enlace"], "https://news.google.com/rss/articles/abc"
        )

    def test_sin_source_usa_google_news_y_conserva_el_titulo(self):
        noticia = self.normalizar(entrada("Titular - Otro", "https://g/x"))

        self.assertEqual(noticia["fuente"], "Google News")
        self.assertEqual(noticia["titulo"], "Titular - Otro")

    def test_solo_se_quita_el_sufijo_exacto(self):
        noticia = self.normalizar(
            entrada(
                "Madrid - Barça: previa - AS",
                "https://g/x",
                source={"title": "AS"},
            )
        )

        self.assertEqual(noticia["titulo"], "Madrid - Barça: previa")

    def test_titulo_que_no_acaba_en_el_medio_no_se_toca(self):
        noticia = self.normalizar(
            entrada("Titular sin sufijo", "https://g/x", source={"title": "AS"})
        )

        self.assertEqual(noticia["titulo"], "Titular sin sufijo")

    def test_si_el_titulo_fuera_solo_el_sufijo_se_conserva(self):
        noticia = self.normalizar(
            entrada(" - AS", "https://g/x", source={"title": "AS"})
        )

        self.assertTrue(noticia["titulo"])

    def test_entidades_html_en_el_medio(self):
        noticia = self.normalizar(
            entrada(
                "Titular - Prensa &amp; Co",
                "https://g/x",
                source={"title": "Prensa &amp; Co"},
            )
        )

        self.assertEqual(noticia["titulo"], "Titular")
        self.assertEqual(noticia["fuente"], "Prensa & Co")

    def test_conserva_la_fecha(self):
        noticia = self.normalizar(entrada_google("T", "AS", hace=2 * HORA))

        self.assertEqual(noticia["fecha"], AHORA - 2 * HORA)


class TestValidarTemasMax(unittest.TestCase):
    def validar(self, **extra):
        datos = {
            "categorias": {
                "cat": dict(
                    {
                        "titulo": "Categoría",
                        "temas": ["Tema"],
                        "fuentes": [fuente("A")],
                    },
                    **extra,
                )
            }
        }
        with redirect_stdout(io.StringIO()):
            return noticias.validar_config(datos, "config.json")

    def test_acepta_entero_positivo_y_ausencia(self):
        self.assertIsNotNone(self.validar(temas_max=3))
        self.assertIsNotNone(self.validar())

    def test_rechaza_valores_invalidos(self):
        for valor in (0, -1, "2", True, False, None, 1.5):
            with self.subTest(valor=valor):
                self.assertIsNone(self.validar(temas_max=valor))

    def test_el_mensaje_nombra_la_categoria_y_el_campo(self):
        datos = {
            "categorias": {
                "futbol": {
                    "titulo": "Fútbol",
                    "temas_max": 0,
                    "fuentes": [fuente("A")],
                }
            }
        }
        salida = io.StringIO()

        with redirect_stdout(salida):
            noticias.validar_config(datos, "config.json")

        self.assertIn("futbol", salida.getvalue())
        self.assertIn("temas_max", salida.getvalue())


def noticia_previa(titulo, enlace, fuente_nombre="Directa", hace=HORA):
    return {
        "titulo": titulo,
        "enlace": enlace,
        "fuente": fuente_nombre,
        "categoria": "cat",
        "fecha": AHORA - hace,
        "descripcion": "",
    }


class TestRepartirConPrevias(unittest.TestCase):
    def repartir(self, listas, maximo, previas):
        return noticias.repartir_por_turnos(
            listas, maximo, set(), set(), previas=previas
        )

    def test_las_previas_no_se_devuelven_ni_cuentan_para_el_maximo(self):
        previas = [
            noticia_previa("Haaland marca dos goles", "https://a.com/1"),
            noticia_previa("Robertson bate el récord", "https://b.com/2"),
        ]
        lista = [
            noticia_previa("Pattinson será Bond", "https://c.com/3"),
            noticia_previa("Revolut investigada", "https://d.com/4"),
            noticia_previa("Yolanda Díaz retira candidatura", "https://e.com/5"),
        ]

        elegidas, duplicadas, historia = self.repartir([lista], 2, previas)

        self.assertEqual(len(elegidas), 2)
        self.assertNotIn(previas[0], elegidas)
        self.assertEqual((duplicadas, historia), (0, 0))

    def test_una_noticia_igual_a_una_previa_es_duplicada(self):
        previas = [noticia_previa("Mismo titular", "https://a.com/1")]
        lista = [noticia_previa("Mismo titular", "https://news.google.com/x")]

        elegidas, duplicadas, historia = self.repartir([lista], 2, previas)

        self.assertEqual(elegidas, [])
        self.assertEqual(duplicadas, 1)

    def test_enlace_repetido_de_una_previa_es_duplicada(self):
        previas = [noticia_previa("Uno", "https://a.com/1")]
        lista = [noticia_previa("Otro distinto", "https://a.com/1/")]

        _, duplicadas, _ = self.repartir([lista], 2, previas)

        self.assertEqual(duplicadas, 1)

    def test_misma_historia_que_una_previa_se_cuenta_aparte(self):
        previas = [
            noticia_previa(
                "Ronaldinho makes comeback in Ravenna win",
                "https://www.bbc.co.uk/a",
            )
        ]
        lista = [
            noticia_previa(
                "Brazil legend Ronaldinho involved in opener on Ravenna debut",
                "https://news.google.com/rss/articles/x",
                "Sky",
            )
        ]

        elegidas, duplicadas, historia = self.repartir([lista], 2, previas)

        self.assertEqual(elegidas, [])
        self.assertEqual((duplicadas, historia), (0, 1))

    def test_sin_previas_se_comporta_como_antes(self):
        lista = [noticia_previa("Uno distinto", "https://a.com/1")]

        con = noticias.repartir_por_turnos([lista], 2, set(), set())
        sin = noticias.repartir_por_turnos([lista], 2, set(), set(), previas=[])

        self.assertEqual(con, sin)


class TestRadarConTemas(unittest.TestCase):
    def directas(self):
        return {
            "a": feed(
                entrada("Haaland marca dos goles", "https://a.com/1", HORA),
                entrada("Robertson bate el récord", "https://a.com/2", 2 * HORA),
                entrada("Tuchel elogia la defensa", "https://a.com/3", 3 * HORA),
            )
        }

    def google(self):
        return feed(
            entrada_google("Pattinson será el nuevo Bond", "Goal", HORA, "g1"),
            entrada_google("Revolut investigada por blanqueo", "MARCA", 2 * HORA, "g2"),
            entrada_google("Yolanda Díaz retira candidatura", "AS", 3 * HORA, "g3"),
        )

    def categorias(self, **extra):
        return {"cat": categoria("A", temas=["Real Madrid", "LaLiga"], **extra)}

    def test_los_extras_se_suman_al_limite_sin_quitar_huecos_a_los_directos(self):
        radar, _ = construir(
            self.categorias(max=3),
            self.directas(),
            self.google(),
            max_categoria=3,
        )

        resultado = titulos(radar)
        self.assertEqual(len(resultado), 5)
        # Los tres directos conservan todos sus huecos.
        self.assertEqual(
            resultado[:3],
            [
                "Haaland marca dos goles",
                "Robertson bate el récord",
                "Tuchel elogia la defensa",
            ],
        )

    def test_el_tope_por_defecto_es_dos_y_van_al_final(self):
        radar, _ = construir(self.categorias(), self.directas(), self.google())

        resultado = titulos(radar)
        self.assertEqual(
            resultado[3:],
            ["Pattinson será el nuevo Bond", "Revolut investigada por blanqueo"],
        )
        self.assertEqual(noticias.TEMAS_MAX_POR_DEFECTO, 2)

    def test_temas_max_de_la_categoria(self):
        radar, _ = construir(
            self.categorias(temas_max=1), self.directas(), self.google()
        )

        self.assertEqual(len(titulos(radar)), 4)

        radar, _ = construir(
            self.categorias(temas_max=3), self.directas(), self.google()
        )

        self.assertEqual(len(titulos(radar)), 6)

    def test_la_fuente_es_el_medio_y_no_hay_descripcion(self):
        radar, _ = construir(self.categorias(), self.directas(), self.google())

        extras = radar["categorias"][0]["noticias"][3:]
        self.assertEqual([n["fuente"] for n in extras], ["Goal", "MARCA"])
        self.assertTrue(all(n["descripcion"] == "" for n in extras))
        self.assertTrue(all(n["imagen"] is None for n in extras))

    def test_una_peticion_por_categoria_con_los_temas_unidos(self):
        _, peticiones = construir(
            self.categorias(), self.directas(), self.google()
        )

        google = [p for p in peticiones if p.startswith("https://news.google.com/")]
        self.assertEqual(len(peticiones), 2)
        self.assertEqual(
            google,
            [noticias.construir_url('"Real Madrid" OR "LaLiga"')],
        )

    def test_cuenta_como_fuente_consultada(self):
        radar, _ = construir(self.categorias(), self.directas(), self.google())

        self.assertEqual(
            radar["resumen"], {"fuentes_consultadas": 2, "con_error": 0}
        )

    def test_sin_temas_en_la_categoria_no_hay_peticion_extra(self):
        categorias = {"cat": categoria("A")}

        radar, peticiones = construir(categorias, self.directas(), self.google())

        self.assertEqual(len(peticiones), 1)
        self.assertEqual(len(titulos(radar)), 3)

    def test_usar_temas_false_no_consulta_google_news(self):
        radar, peticiones = construir(
            self.categorias(), self.directas(), self.google(), usar_temas=False
        )

        self.assertEqual(len(peticiones), 1)
        self.assertEqual(len(titulos(radar)), 3)
        self.assertEqual(radar["resumen"]["fuentes_consultadas"], 1)

    def test_si_google_news_falla_es_un_aviso_y_el_radar_sigue(self):
        radar, _ = construir(
            self.categorias(), self.directas(), (None, "HTTP 503: no disponible")
        )

        self.assertEqual(len(titulos(radar)), 3)
        self.assertEqual(radar["resumen"]["con_error"], 1)
        self.assertEqual(
            radar["avisos"],
            [
                {
                    "categoria": "cat",
                    "fuente": noticias.NOMBRE_FUENTE_TEMAS,
                    "motivo": "HTTP 503: no disponible",
                }
            ],
        )

    def test_un_429_se_reintenta_una_vez_y_se_recupera(self):
        radar, peticiones = construir(
            self.categorias(),
            self.directas(),
            [(None, "HTTP 429: Too Many Requests"), self.google()],
        )

        google = [p for p in peticiones if p.startswith("https://news.google.com/")]
        self.assertEqual(len(google), 2)
        self.assertEqual(len(titulos(radar)), 5)
        self.assertEqual(radar["avisos"], [])
        self.assertEqual(
            radar["resumen"], {"fuentes_consultadas": 2, "con_error": 0}
        )
        construir.dormir.assert_any_call(noticias.ESPERA_REINTENTO_429)

    def test_dos_429_seguidos_dan_un_aviso_y_no_hay_tercer_intento(self):
        error = (None, "HTTP 429: Too Many Requests")

        radar, peticiones = construir(
            self.categorias(), self.directas(), [error, error, self.google()]
        )

        google = [p for p in peticiones if p.startswith("https://news.google.com/")]
        self.assertEqual(len(google), 2)
        self.assertEqual(len(titulos(radar)), 3)
        self.assertEqual(radar["resumen"]["con_error"], 1)
        self.assertEqual(radar["resumen"]["fuentes_consultadas"], 2)
        self.assertEqual(len(radar["avisos"]), 1)
        self.assertIn("HTTP 429", radar["avisos"][0]["motivo"])

    def test_la_espera_solo_ocurre_cuando_hay_un_429(self):
        construir(
            self.categorias(), self.directas(), self.google()
        )
        self.assertNotIn(
            mock.call(noticias.ESPERA_REINTENTO_429),
            construir.dormir.call_args_list,
        )

    def test_otros_errores_no_se_reintentan(self):
        for motivo in ("HTTP 503: no disponible", "Timeout de 15 segundos."):
            with self.subTest(motivo=motivo):
                radar, peticiones = construir(
                    self.categorias(), self.directas(), [(None, motivo)]
                )

                google = [
                    p
                    for p in peticiones
                    if p.startswith("https://news.google.com/")
                ]
                self.assertEqual(len(google), 1)
                self.assertEqual(radar["resumen"]["con_error"], 1)
                self.assertNotIn(
                    mock.call(noticias.ESPERA_REINTENTO_429),
                    construir.dormir.call_args_list,
                )

    def test_un_429_de_un_feed_directo_no_se_reintenta(self):
        directas = {"a": (None, "HTTP 429: Too Many Requests")}

        radar, peticiones = construir(
            {"cat": categoria("A")}, directas, None
        )

        self.assertEqual(len(peticiones), 1)
        self.assertEqual(radar["resumen"]["con_error"], 1)

    def test_el_motivo_de_limite_se_reconoce(self):
        self.assertTrue(
            noticias._motivo_es_limite_de_peticiones("HTTP 429: Too Many Requests")
        )
        for motivo in (None, "", "HTTP 503: x", "Timeout", 429):
            with self.subTest(motivo=motivo):
                self.assertFalse(
                    noticias._motivo_es_limite_de_peticiones(motivo)
                )

    def test_duplicado_exacto_con_un_feed_directo(self):
        google = feed(
            entrada_google("Haaland marca dos goles", "MARCA", HORA, "g1"),
            entrada_google("Revolut investigada por blanqueo", "AS", 2 * HORA, "g2"),
        )

        radar, _ = construir(self.categorias(), self.directas(), google)

        resultado = titulos(radar)
        self.assertEqual(resultado.count("Haaland marca dos goles"), 1)
        self.assertIn("Revolut investigada por blanqueo", resultado)
        self.assertEqual(radar["categorias"][0]["omitidas"]["duplicadas"], 1)

    def test_misma_historia_que_un_feed_directo(self):
        directas = {
            "a": feed(
                entrada(
                    "Ronaldinho makes comeback in Ravenna win",
                    "https://www.bbc.co.uk/a",
                    2 * HORA,
                )
            )
        }
        google = feed(
            entrada_google(
                "Brazil legend Ronaldinho involved in opener on Ravenna debut",
                "Sky Sports",
                HORA,
                "g1",
            ),
            entrada_google("Pattinson será el nuevo Bond", "Goal", 2 * HORA, "g2"),
        )

        radar, _ = construir(self.categorias(), directas, google)

        self.assertEqual(len(titulos(radar)), 2)
        self.assertNotIn(
            "Brazil legend Ronaldinho involved in opener on Ravenna debut",
            titulos(radar),
        )
        self.assertEqual(
            radar["categorias"][0]["omitidas"]["misma_historia"], 1
        )

    def test_las_duplicadas_no_gastan_el_tope_de_extras(self):
        # Las dos primeras de Google repiten feeds directos: las dos extra que
        # se muestran son las siguientes válidas.
        google = feed(
            entrada_google("Haaland marca dos goles", "MARCA", HORA, "g1"),
            entrada_google("Robertson bate el récord", "AS", HORA, "g2"),
            entrada_google("Pattinson será el nuevo Bond", "Goal", 2 * HORA, "g3"),
            entrada_google("Revolut investigada por blanqueo", "El País", 2 * HORA, "g4"),
            entrada_google("Yolanda Díaz retira candidatura", "ABC", 3 * HORA, "g5"),
        )

        radar, _ = construir(self.categorias(), self.directas(), google)

        self.assertEqual(
            titulos(radar)[3:],
            ["Pattinson será el nuevo Bond", "Revolut investigada por blanqueo"],
        )

    def test_el_historial_evita_repetir_una_noticia_de_temas(self):
        radar, _ = construir(self.categorias(), self.directas(), self.google())
        entregada = radar["categorias"][0]["noticias"][3]
        registro = historial.nuevo()
        historial.registrar(registro, entregada)

        radar, _ = construir(
            self.categorias(), self.directas(), self.google(), registro=registro
        )

        self.assertNotIn(entregada["titulo"], titulos(radar))
        self.assertEqual(radar["categorias"][0]["omitidas"]["ya_vistas"], 1)

    def test_cada_categoria_con_temas_hace_su_propia_peticion(self):
        categorias = {
            "uno": categoria("A", temas=["Real Madrid"]),
            "dos": categoria("B", temas=["Power BI", "Fabric"]),
        }
        directas = {
            "a": feed(entrada("Haaland marca dos goles", "https://a.com/1")),
            "b": feed(entrada("Tuchel elogia la defensa", "https://b.com/1")),
        }

        _, peticiones = construir(categorias, directas, self.google())

        google = [p for p in peticiones if p.startswith("https://news.google.com/")]
        self.assertEqual(len(google), 2)
        self.assertIn("%22Power+BI%22+OR+%22Fabric%22", google[1])


JORNADA = (
    "JORNADA BURSÁTIL-La inquietud por la inteligencia artificial castiga a "
    "Wall Street"
)


class TestValidarTemasExcluir(unittest.TestCase):
    def validar(self, **extra):
        datos = {
            "categorias": {
                "cat": dict(
                    {
                        "titulo": "Categoría",
                        "temas": ["Tema"],
                        "fuentes": [fuente("A")],
                    },
                    **extra,
                )
            }
        }
        salida = io.StringIO()
        with redirect_stdout(salida):
            resultado = noticias.validar_config(datos, "config.json")
        return resultado, salida.getvalue()

    def test_acepta_lista_de_textos_lista_vacia_y_ausencia(self):
        for extra in (
            {"temas_excluir": ["marca usa", "jornada bursátil"]},
            {"temas_excluir": []},
            {},
        ):
            with self.subTest(extra=extra):
                self.assertIsNotNone(self.validar(**extra)[0])

    def test_rechaza_valores_invalidos(self):
        for valor in (
            "marca usa",
            "",
            None,
            5,
            True,
            {"a": "b"},
            [""],
            ["ok", "   "],
            ["ok", 3],
            [None],
            [["anidada"]],
        ):
            with self.subTest(valor=valor):
                self.assertIsNone(self.validar(temas_excluir=valor)[0])

    def test_el_mensaje_nombra_la_categoria_y_el_campo(self):
        _, mensaje = self.validar(temas_excluir="marca usa")

        self.assertIn("cat", mensaje)
        self.assertIn("temas_excluir", mensaje)
        self.assertIn("lista de textos no vacíos", mensaje)

    def test_es_independiente_de_excluir_de_las_fuentes(self):
        self.assertIsNotNone(
            self.validar(temas_excluir=["x"], temas_max=1)[0]
        )


class TestCoincideTituloOMedio(unittest.TestCase):
    NOTICIA = {"titulo": JORNADA, "fuente": "marca usa"}

    def test_por_titulo_y_por_medio(self):
        self.assertTrue(
            noticias.coincide_titulo_o_medio(self.NOTICIA, ["jornada bursátil"])
        )
        self.assertTrue(
            noticias.coincide_titulo_o_medio(self.NOTICIA, ["marca usa"])
        )

    def test_no_distingue_mayusculas(self):
        self.assertTrue(
            noticias.coincide_titulo_o_medio(self.NOTICIA, ["JORNADA BURSÁTIL"])
        )
        self.assertTrue(
            noticias.coincide_titulo_o_medio(self.NOTICIA, ["Marca USA"])
        )

    def test_si_distingue_tildes(self):
        self.assertFalse(
            noticias.coincide_titulo_o_medio(self.NOTICIA, ["jornada bursatil"])
        )

    def test_basta_un_texto_de_la_lista(self):
        self.assertTrue(
            noticias.coincide_titulo_o_medio(
                self.NOTICIA, ["no aparece", "wall street"]
            )
        )

    def test_sin_coincidencia_lista_vacia_o_ausente(self):
        self.assertFalse(
            noticias.coincide_titulo_o_medio(self.NOTICIA, ["fútbol"])
        )
        self.assertFalse(noticias.coincide_titulo_o_medio(self.NOTICIA, []))
        self.assertFalse(noticias.coincide_titulo_o_medio(self.NOTICIA, None))

    def test_es_una_subcadena(self):
        self.assertTrue(
            noticias.coincide_titulo_o_medio(
                {"titulo": "Musa del fútbol", "fuente": "AS"}, ["usa"]
            )
        )

    def test_campos_ausentes_no_fallan(self):
        self.assertFalse(noticias.coincide_titulo_o_medio({}, ["x"]))
        self.assertFalse(
            noticias.coincide_titulo_o_medio(
                {"titulo": None, "fuente": None}, ["x"]
            )
        )


class TestTemasExcluirEnElRadar(unittest.TestCase):
    def directas(self):
        return {
            "a": feed(
                entrada("Haaland marca dos goles", "https://a.com/1", HORA),
            )
        }

    def google(self):
        return feed(
            entrada_google(JORNADA, "Cinco Días", HORA, "g1"),
            entrada_google(
                "Ben Wallace compra una propiedad de lujo", "marca usa", HORA, "g2"
            ),
            entrada_google("Pattinson será el nuevo Bond", "Goal", 2 * HORA, "g3"),
            entrada_google("Revolut investigada por blanqueo", "MARCA", 2 * HORA, "g4"),
            entrada_google("Yolanda Díaz retira candidatura", "AS", 3 * HORA, "g5"),
        )

    def categorias(self, **extra):
        return {"cat": categoria("A", temas=["Real Madrid"], **extra)}

    def test_sin_el_campo_no_se_excluye_nada(self):
        radar, _ = construir(self.categorias(), self.directas(), self.google())

        self.assertEqual(
            titulos(radar)[1:],
            [JORNADA, "Ben Wallace compra una propiedad de lujo"],
        )

    def test_excluye_por_titulo_y_por_medio(self):
        radar, _ = construir(
            self.categorias(temas_excluir=["jornada bursátil", "marca usa"]),
            self.directas(),
            self.google(),
        )

        resultado = titulos(radar)
        self.assertNotIn(JORNADA, resultado)
        self.assertNotIn("Ben Wallace compra una propiedad de lujo", resultado)
        self.assertEqual(
            resultado[1:],
            ["Pattinson será el nuevo Bond", "Revolut investigada por blanqueo"],
        )

    def test_no_distingue_mayusculas_en_el_radar(self):
        radar, _ = construir(
            self.categorias(temas_excluir=["JORNADA BURSÁTIL", "MARCA USA"]),
            self.directas(),
            self.google(),
        )

        self.assertNotIn(JORNADA, titulos(radar))
        self.assertEqual(len(titulos(radar)), 3)

    def test_se_cuentan_en_excluidas_y_no_en_otros_contadores(self):
        radar, _ = construir(
            self.categorias(temas_excluir=["jornada bursátil", "marca usa"]),
            self.directas(),
            self.google(),
        )

        omitidas = radar["categorias"][0]["omitidas"]
        self.assertEqual(omitidas["excluidas"], 2)
        for otro in ("sin_fecha", "duplicadas", "ya_vistas", "contenido", "misma_historia"):
            self.assertEqual(omitidas[otro], 0)

    def test_las_excluidas_no_gastan_el_tope_de_extras(self):
        radar, _ = construir(
            self.categorias(temas_excluir=["jornada bursátil", "marca usa"]),
            self.directas(),
            self.google(),
        )

        # Las dos primeras de Google se excluyen: salen las dos siguientes.
        self.assertEqual(len(titulos(radar)), 3)

    def test_no_afecta_a_las_noticias_de_feeds_directos(self):
        directas = {
            "a": feed(
                entrada("Marca usa y jornada bursátil en directo", "https://a.com/1", HORA),
            )
        }

        radar, _ = construir(
            self.categorias(temas_excluir=["jornada bursátil", "marca usa"]),
            directas,
            self.google(),
        )

        self.assertIn(
            "Marca usa y jornada bursátil en directo", titulos(radar)
        )
        self.assertEqual(radar["categorias"][0]["omitidas"]["excluidas"], 2)

    def test_lista_vacia_equivale_a_no_tener_el_campo(self):
        con_vacia, _ = construir(
            self.categorias(temas_excluir=[]), self.directas(), self.google()
        )
        sin_campo, _ = construir(
            self.categorias(), self.directas(), self.google()
        )

        self.assertEqual(titulos(con_vacia), titulos(sin_campo))
        self.assertEqual(
            con_vacia["categorias"][0]["omitidas"],
            sin_campo["categorias"][0]["omitidas"],
        )

    def test_solo_afecta_a_la_categoria_que_lo_define(self):
        categorias = {
            "uno": categoria("A", temas=["Real Madrid"], temas_excluir=["marca usa"]),
            "dos": categoria("B", temas=["Power BI"]),
        }
        directas = {
            "a": feed(entrada("Haaland marca dos goles", "https://a.com/1")),
            "b": feed(entrada("Tuchel elogia la defensa", "https://b.com/1")),
        }
        google = feed(
            entrada_google("Ben Wallace compra una propiedad", "marca usa", HORA, "g1")
        )

        radar, _ = construir(categorias, directas, google)

        self.assertNotIn(
            "Ben Wallace compra una propiedad", titulos(radar, 0)
        )
        self.assertEqual(radar["categorias"][0]["omitidas"]["excluidas"], 1)

    def test_la_fuente_de_temas_lleva_los_textos_y_sigue_siendo_valida(self):
        fuente_temas = noticias.fuente_de_temas(
            {"temas": ["IA"], "temas_excluir": ["marca usa"]}
        )

        self.assertEqual(fuente_temas["temas_excluir"], ["marca usa"])
        self.assertIsNone(noticias.validar_fuente(fuente_temas))
        self.assertEqual(
            noticias.fuente_de_temas({"temas": ["IA"]})["temas_excluir"], []
        )

    def test_los_textos_no_se_comparten_entre_llamadas(self):
        categoria_config = {"temas": ["IA"], "temas_excluir": ["a"]}

        fuente_temas = noticias.fuente_de_temas(categoria_config)
        fuente_temas["temas_excluir"].append("b")

        self.assertEqual(categoria_config["temas_excluir"], ["a"])


PATTINSON = "Pattinson será el nuevo Bond"
REVOLUT = "Revolut investigada por blanqueo"
YOLANDA = "Yolanda Díaz retira candidatura"
TUCHEL = "Tuchel elogia la defensa inglesa"
HAALAND = "Haaland marca dos goles"


def google_desordenado():
    """Feed en el orden de Google: las fechas no van de más a menos reciente."""
    return feed(
        entrada_google(PATTINSON, "Goal", 10 * HORA, "g1"),
        entrada_google(REVOLUT, "MARCA", HORA // 2, "g2"),
        entrada_google(YOLANDA, "AS", 5 * HORA, "g3"),
        entrada_google(TUCHEL, "Sky Sports", HORA, "g4"),
    )


class TestOrdenDeLosTemas(unittest.TestCase):
    def directas(self):
        return {
            "a": feed(entrada(HAALAND, "https://a.com/1", 2 * HORA)),
        }

    def categorias(self, **extra):
        return {"cat": categoria("A", temas=["NBA"], **extra)}

    def extras(self, **extra):
        radar, _ = construir(
            self.categorias(**extra), self.directas(), google_desordenado()
        )
        return titulos(radar)[1:]

    def test_por_defecto_se_conserva_el_orden_de_google(self):
        self.assertEqual(
            self.extras(temas_max=3), [PATTINSON, REVOLUT, YOLANDA]
        )

    def test_temas_max_corta_por_posicion_y_no_por_fecha(self):
        self.assertEqual(self.extras(temas_max=2), [PATTINSON, REVOLUT])

    def test_relevancia_explicita_equivale_al_valor_por_defecto(self):
        self.assertEqual(
            self.extras(temas_max=3, temas_orden="relevancia"),
            self.extras(temas_max=3),
        )

    def test_temas_orden_fecha_vuelve_a_ordenar_por_fecha(self):
        self.assertEqual(
            self.extras(temas_max=3, temas_orden="fecha"),
            [REVOLUT, TUCHEL, YOLANDA],
        )

    def test_fecha_y_relevancia_eligen_distinto_con_el_mismo_feed(self):
        self.assertNotEqual(
            self.extras(temas_max=2), self.extras(temas_max=2, temas_orden="fecha")
        )

    def test_los_feeds_directos_siguen_ordenados_por_fecha(self):
        directas = {
            "a": feed(
                entrada("Antigua directa de otra fuente", "https://a.com/1", 9 * HORA),
                entrada("Reciente directa de otra fuente", "https://a.com/2", HORA),
            )
        }

        radar, _ = construir(
            self.categorias(), directas, google_desordenado()
        )

        self.assertEqual(
            titulos(radar)[:2],
            [
                "Reciente directa de otra fuente",
                "Antigua directa de otra fuente",
            ],
        )

    def test_los_extras_van_siempre_despues_de_los_directos(self):
        directas = {
            "a": feed(entrada(HAALAND, "https://a.com/1", 20 * HORA))
        }

        radar, _ = construir(
            self.categorias(temas_max=1), directas, google_desordenado()
        )

        self.assertEqual(titulos(radar), [HAALAND, PATTINSON])

    def test_el_filtro_de_dias_se_aplica_conservando_el_orden(self):
        google = feed(
            entrada_google(PATTINSON, "Goal", 30 * 24 * HORA, "g1"),
            entrada_google(REVOLUT, "MARCA", 3 * HORA, "g2"),
            entrada_google(YOLANDA, "AS", HORA, "g3"),
        )

        radar, _ = construir(
            self.categorias(temas_max=2), self.directas(), google
        )

        self.assertEqual(titulos(radar)[1:], [REVOLUT, YOLANDA])

    def test_excluidas_y_duplicadas_se_saltan_sin_alterar_el_orden(self):
        google = feed(
            entrada_google(HAALAND, "MARCA", HORA, "g1"),
            entrada_google("Ben Wallace compra una finca", "marca usa", HORA, "g2"),
            entrada_google(PATTINSON, "Goal", 8 * HORA, "g3"),
            entrada_google(REVOLUT, "AS", HORA // 2, "g4"),
            entrada_google(YOLANDA, "ABC", 4 * HORA, "g5"),
        )

        radar, _ = construir(
            self.categorias(temas_max=2, temas_excluir=["marca usa"]),
            self.directas(),
            google,
        )

        self.assertEqual(titulos(radar)[1:], [PATTINSON, REVOLUT])
        omitidas = radar["categorias"][0]["omitidas"]
        self.assertEqual(omitidas["duplicadas"], 1)
        self.assertEqual(omitidas["excluidas"], 1)

    def test_las_noticias_sin_fecha_siguen_descartandose(self):
        sin_fecha = entrada_google("Sin fecha alguna", "Goal", 0, "g0")
        del sin_fecha["published_parsed"]
        google = feed(sin_fecha, entrada_google(REVOLUT, "MARCA", HORA, "g2"))

        radar, _ = construir(
            self.categorias(temas_max=2), self.directas(), google
        )

        self.assertEqual(titulos(radar)[1:], [REVOLUT])
        self.assertEqual(radar["categorias"][0]["omitidas"]["sin_fecha"], 1)

    def test_la_fuente_de_temas_indica_si_conserva_el_orden(self):
        for categoria_config, esperado in (
            ({"temas": ["IA"]}, True),
            ({"temas": ["IA"], "temas_orden": "relevancia"}, True),
            ({"temas": ["IA"], "temas_orden": "fecha"}, False),
        ):
            with self.subTest(categoria=categoria_config):
                fuente_temas = noticias.fuente_de_temas(categoria_config)

                self.assertIs(fuente_temas["conservar_orden"], esperado)
                self.assertIsNone(noticias.validar_fuente(fuente_temas))

    def test_el_orden_por_defecto_es_relevancia(self):
        self.assertEqual(noticias.ORDEN_TEMAS_POR_DEFECTO, "relevancia")
        self.assertEqual(noticias.ORDENES_TEMAS, ("relevancia", "fecha"))


class TestOrdenEnLasFuncionesDeReparto(unittest.TestCase):
    def lista(self):
        return [
            noticia_previa("Antigua primera", "https://a.com/1", hace=9 * HORA),
            noticia_previa("Reciente segunda", "https://a.com/2", hace=HORA),
            noticia_previa("Media tercera", "https://a.com/3", hace=4 * HORA),
        ]

    def test_repartir_ordena_por_fecha_por_defecto(self):
        elegidas, _, _ = noticias.repartir_por_turnos(
            [self.lista()], 3, set(), set()
        )

        self.assertEqual(
            [n["titulo"] for n in elegidas],
            ["Reciente segunda", "Media tercera", "Antigua primera"],
        )

    def test_repartir_con_ordenar_false_conserva_el_orden_de_la_lista(self):
        elegidas, _, _ = noticias.repartir_por_turnos(
            [self.lista()], 3, set(), set(), ordenar=False
        )

        self.assertEqual(
            [n["titulo"] for n in elegidas],
            ["Antigua primera", "Reciente segunda", "Media tercera"],
        )

    def test_el_maximo_se_aplica_por_posicion_con_ordenar_false(self):
        elegidas, _, _ = noticias.repartir_por_turnos(
            [self.lista()], 2, set(), set(), ordenar=False
        )

        self.assertEqual(
            [n["titulo"] for n in elegidas],
            ["Antigua primera", "Reciente segunda"],
        )

    def test_procesar_fuente_conserva_o_reordena_segun_la_fuente(self):
        def procesar(**extra):
            fuente_prueba = {
                "nombre": "Google News (temas)",
                "url": "https://news.google.com/rss/search?q=x",
                "idioma": "es",
                "tipo": "actualidad",
                "google_news": True,
            }
            fuente_prueba.update(extra)
            with mock.patch(
                "noticias.fuentes.descargar_feed",
                return_value=google_desordenado(),
            ), mock.patch("noticias.time.time", return_value=AHORA):
                resultado = noticias.procesar_fuente(
                    fuente_prueba, "c", 7, 10, noticias.limpiar_descripcion, None
                )
            return [n["titulo"] for n in resultado["noticias"]]

        self.assertEqual(
            procesar(conservar_orden=True),
            [PATTINSON, REVOLUT, YOLANDA, TUCHEL],
        )
        self.assertEqual(
            procesar(conservar_orden=False),
            [REVOLUT, TUCHEL, YOLANDA, PATTINSON],
        )
        self.assertEqual(
            procesar(), [REVOLUT, TUCHEL, YOLANDA, PATTINSON]
        )


class TestValidarTemasOrden(unittest.TestCase):
    def validar(self, **extra):
        datos = {
            "categorias": {
                "cat": dict(
                    {
                        "titulo": "Categoría",
                        "temas": ["Tema"],
                        "fuentes": [fuente("A")],
                    },
                    **extra,
                )
            }
        }
        salida = io.StringIO()
        with redirect_stdout(salida):
            resultado = noticias.validar_config(datos, "config.json")
        return resultado, salida.getvalue()

    def test_acepta_relevancia_fecha_y_ausencia(self):
        for extra in (
            {"temas_orden": "relevancia"},
            {"temas_orden": "fecha"},
            {},
        ):
            with self.subTest(extra=extra):
                self.assertIsNotNone(self.validar(**extra)[0])

    def test_rechaza_otros_valores(self):
        for valor in ("Fecha", "RELEVANCIA", "", "recientes", None, 3, True, ["fecha"]):
            with self.subTest(valor=valor):
                self.assertIsNone(self.validar(temas_orden=valor)[0])

    def test_el_mensaje_nombra_la_categoria_y_los_valores(self):
        _, mensaje = self.validar(temas_orden="otro")

        self.assertIn("cat", mensaje)
        self.assertIn("temas_orden", mensaje)
        self.assertIn("relevancia", mensaje)
        self.assertIn("fecha", mensaje)


class TestOpcionSinTemas(unittest.TestCase):
    def ejecutar(self, argumentos):
        radar = {
            "categorias": [],
            "resumen": {"fuentes_consultadas": 1, "con_error": 0},
            "avisos": [],
        }
        with mock.patch.object(
            sys, "argv", ["noticias.py"] + argumentos
        ), mock.patch(
            "noticias.cargar_config", return_value={"categorias": {}}
        ), mock.patch(
            "noticias.validar_config",
            return_value={"cat": {"titulo": "Cat", "fuentes": []}},
        ), mock.patch(
            "noticias.historial.cargar", return_value=historial.nuevo()
        ), mock.patch(
            "noticias.construir_radar", return_value=radar
        ) as construir_radar, mock.patch(
            "noticias.mostrar_radar"
        ), redirect_stdout(io.StringIO()):
            codigo = noticias.main()
        return codigo, construir_radar

    def test_por_defecto_usa_los_temas(self):
        codigo, construir_radar = self.ejecutar(["--no-guardar"])

        self.assertEqual(codigo, 0)
        self.assertIs(construir_radar.call_args.kwargs["usar_temas"], True)

    def test_sin_temas_los_desactiva(self):
        codigo, construir_radar = self.ejecutar(["--no-guardar", "--sin-temas"])

        self.assertEqual(codigo, 0)
        self.assertIs(construir_radar.call_args.kwargs["usar_temas"], False)

    def test_los_argumentos_posicionales_no_cambian(self):
        _, construir_radar = self.ejecutar(["--no-guardar"])

        self.assertEqual(len(construir_radar.call_args.args), 5)


if __name__ == "__main__":
    unittest.main()
