"""Recorrido completo de construir_radar con dos categorías.

Solo se simulan la descarga de feeds (descargar_feed) y la pausa entre
peticiones. El resto es el código real: normalización, filtros, historial en
memoria, orden, duplicados y reparto por turnos. No hay red.
"""

import time
import unittest
from types import SimpleNamespace
from unittest import mock

import historial
import noticias


AHORA = 1_800_000_000
HORA = 3600
DIA = 86400


def entrada(titulo, enlace, hace=HORA, **extra):
    """Crea una entrada de feedparser publicada `hace` segundos antes de AHORA."""
    datos = {"title": titulo, "link": enlace, "summary": ""}
    if hace is not None:
        datos["published_parsed"] = time.gmtime(AHORA - hace)
    datos.update(extra)
    return datos


def feed(*entradas):
    return (SimpleNamespace(entries=list(entradas), bozo=0), None)


def fuente(nombre, **extra):
    datos = {
        "nombre": nombre,
        "url": f"https://feeds.example.com/{nombre.lower()}",
        "idioma": "es",
        "tipo": "actualidad",
    }
    datos.update(extra)
    return datos


def categoria(titulo, *fuentes, **extra):
    datos = {"titulo": titulo, "fuentes": list(fuentes)}
    datos.update(extra)
    return datos


def construir(
    categorias,
    respuestas,
    dias=7,
    max_fuente=3,
    max_categoria=8,
    registro=None,
):
    """Ejecuta construir_radar con feeds simulados indicados por nombre."""

    def descargar(url):
        nombre = url.rsplit("/", 1)[1]
        return respuestas[nombre]

    with mock.patch(
        "noticias.fuentes.descargar_feed", side_effect=descargar
    ) as descargar_feed, mock.patch(
        "noticias.time.time", return_value=AHORA
    ), mock.patch("noticias.time.sleep") as dormir:
        radar = noticias.construir_radar(
            categorias, dias, max_fuente, max_categoria, registro
        )
    return radar, descargar_feed, dormir


def titulos(radar, indice):
    return [n["titulo"] for n in radar["categorias"][indice]["noticias"]]


class TestEstructura(unittest.TestCase):
    def setUp(self):
        self.categorias = {
            "datos": categoria("Datos", fuente("A"), fuente("B")),
            "ia": categoria("Inteligencia artificial", fuente("C")),
        }
        self.respuestas = {
            "a": feed(entrada("Noticia A", "https://example.com/a", 2 * HORA)),
            "b": feed(entrada("Noticia B", "https://example.com/b", 3 * HORA)),
            "c": feed(entrada("Noticia C", "https://example.com/c", HORA)),
        }

    def test_categorias_en_el_orden_de_la_configuracion(self):
        radar, _, _ = construir(self.categorias, self.respuestas)

        self.assertEqual(
            [(c["id"], c["titulo"]) for c in radar["categorias"]],
            [("datos", "Datos"), ("ia", "Inteligencia artificial")],
        )

    def test_cada_categoria_recibe_sus_noticias(self):
        radar, _, _ = construir(self.categorias, self.respuestas)

        self.assertEqual(titulos(radar, 0), ["Noticia A", "Noticia B"])
        self.assertEqual(titulos(radar, 1), ["Noticia C"])
        for categoria_radar in radar["categorias"]:
            for noticia in categoria_radar["noticias"]:
                self.assertEqual(noticia["categoria"], categoria_radar["id"])

    def test_resumen_sin_errores_ni_avisos(self):
        radar, _, _ = construir(self.categorias, self.respuestas)

        self.assertEqual(
            radar["resumen"], {"fuentes_consultadas": 3, "con_error": 0}
        )
        self.assertEqual(radar["avisos"], [])
        self.assertEqual(radar["dormidas"], [])

    def test_pausa_entre_peticiones(self):
        _, descargar_feed, dormir = construir(self.categorias, self.respuestas)

        self.assertEqual(descargar_feed.call_count, 3)
        self.assertEqual(dormir.call_count, 2)

    def test_reparto_por_turnos_entre_fuentes_de_una_categoria(self):
        categorias = {"datos": categoria("Datos", fuente("A"), fuente("B"))}
        respuestas = {
            "a": feed(
                entrada("A1", "https://example.com/a1", 1 * HORA),
                entrada("A2", "https://example.com/a2", 2 * HORA),
            ),
            "b": feed(entrada("B1", "https://example.com/b1", 90 * 60)),
        }

        radar, _, _ = construir(categorias, respuestas)

        self.assertEqual(titulos(radar, 0), ["A1", "B1", "A2"])

    def test_max_fuente_y_max_de_la_fuente(self):
        categorias = {
            "datos": categoria(
                "Datos", fuente("A"), fuente("B", max=1)
            )
        }
        respuestas = {
            "a": feed(
                *[
                    entrada(f"A{i}", f"https://example.com/a{i}", i * HORA)
                    for i in range(1, 5)
                ]
            ),
            "b": feed(
                *[
                    entrada(f"B{i}", f"https://example.com/b{i}", i * HORA)
                    for i in range(1, 5)
                ]
            ),
        }

        radar, _, _ = construir(categorias, respuestas, max_fuente=2)

        resultado = titulos(radar, 0)
        self.assertEqual(len([t for t in resultado if t.startswith("A")]), 2)
        self.assertEqual(len([t for t in resultado if t.startswith("B")]), 1)


class TestDeduplicacionEntreCategorias(unittest.TestCase):
    def test_mismo_enlace_solo_sale_en_la_primera_categoria(self):
        categorias = {
            "datos": categoria("Datos", fuente("A")),
            "ia": categoria("IA", fuente("C")),
        }
        respuestas = {
            "a": feed(
                entrada(
                    "Noticia compartida",
                    "https://example.com/compartida?utm_source=feed",
                    2 * HORA,
                )
            ),
            # Mismo enlace con host en mayúsculas, barra final y otro título.
            "c": feed(
                entrada(
                    "Titular distinto",
                    "HTTPS://EXAMPLE.COM/compartida/",
                    HORA,
                ),
                entrada("Solo en IA", "https://example.com/solo-ia", 3 * HORA),
            ),
        }

        radar, _, _ = construir(categorias, respuestas)

        self.assertEqual(titulos(radar, 0), ["Noticia compartida"])
        self.assertEqual(titulos(radar, 1), ["Solo en IA"])
        self.assertEqual(radar["categorias"][0]["omitidas"]["duplicadas"], 0)
        self.assertEqual(radar["categorias"][1]["omitidas"]["duplicadas"], 1)

    def test_mismo_titulo_con_otro_enlace_solo_sale_en_la_primera(self):
        categorias = {
            "datos": categoria("Datos", fuente("A")),
            "ia": categoria("IA", fuente("C")),
        }
        respuestas = {
            "a": feed(
                entrada("Titular repetido", "https://example.com/uno", HORA)
            ),
            "c": feed(
                entrada(
                    "TITULAR   repetido", "https://otro.example.com/dos", HORA
                )
            ),
        }

        radar, _, _ = construir(categorias, respuestas)

        self.assertEqual(titulos(radar, 0), ["Titular repetido"])
        self.assertEqual(titulos(radar, 1), [])
        self.assertEqual(radar["categorias"][1]["omitidas"]["duplicadas"], 1)

    def test_gana_la_primera_categoria_aunque_la_segunda_sea_mas_reciente(self):
        categorias = {
            "datos": categoria("Datos", fuente("A")),
            "ia": categoria("IA", fuente("C")),
        }
        respuestas = {
            "a": feed(
                entrada("Original", "https://example.com/n", 5 * DIA // 2)
            ),
            "c": feed(entrada("Original", "https://example.com/n", HORA)),
        }

        radar, _, _ = construir(categorias, respuestas)

        self.assertEqual(titulos(radar, 0), ["Original"])
        self.assertEqual(titulos(radar, 1), [])

    def test_noticia_no_elegida_en_una_categoria_puede_salir_en_la_siguiente(
        self,
    ):
        # La categoría "datos" solo admite una noticia, así que la segunda
        # (A2) queda fuera y no cuenta como vista para la categoría siguiente.
        categorias = {
            "datos": categoria("Datos", fuente("A"), max=1),
            "ia": categoria("IA", fuente("C")),
        }
        respuestas = {
            "a": feed(
                entrada("A1", "https://example.com/a1", 1 * HORA),
                entrada("A2", "https://example.com/a2", 2 * HORA),
            ),
            "c": feed(entrada("A2", "https://example.com/a2", 2 * HORA)),
        }

        radar, _, _ = construir(categorias, respuestas)

        self.assertEqual(titulos(radar, 0), ["A1"])
        self.assertEqual(titulos(radar, 1), ["A2"])
        self.assertEqual(radar["categorias"][1]["omitidas"]["duplicadas"], 0)

    def test_duplicados_entre_fuentes_de_la_misma_categoria(self):
        categorias = {"datos": categoria("Datos", fuente("A"), fuente("B"))}
        respuestas = {
            "a": feed(entrada("Igual", "https://example.com/igual", HORA)),
            "b": feed(
                entrada("Igual", "https://example.com/igual/", 2 * HORA)
            ),
        }

        radar, _, _ = construir(categorias, respuestas)

        self.assertEqual(titulos(radar, 0), ["Igual"])
        self.assertEqual(radar["categorias"][0]["omitidas"]["duplicadas"], 1)

    def test_duplicados_dentro_de_una_misma_fuente(self):
        categorias = {"datos": categoria("Datos", fuente("A"))}
        respuestas = {
            "a": feed(
                entrada("Uno", "https://example.com/uno", HORA),
                entrada("Uno otra vez", "https://example.com/uno?utm_x=1", 2 * HORA),
            )
        }

        radar, _, _ = construir(categorias, respuestas)

        self.assertEqual(titulos(radar, 0), ["Uno"])
        self.assertEqual(radar["categorias"][0]["omitidas"]["duplicadas"], 1)

    def test_noticias_sin_enlace_con_titulos_distintos_no_se_confunden(self):
        categorias = {
            "datos": categoria("Datos", fuente("A")),
            "ia": categoria("IA", fuente("C")),
        }
        respuestas = {
            "a": feed(entrada("Sin enlace uno", "", HORA)),
            "c": feed(entrada("Sin enlace dos", "", HORA)),
        }

        radar, _, _ = construir(categorias, respuestas)

        self.assertEqual(titulos(radar, 0), ["Sin enlace uno"])
        self.assertEqual(titulos(radar, 1), ["Sin enlace dos"])


class TestOmitidasPorCategoria(unittest.TestCase):
    def test_cada_motivo_se_cuenta_en_su_contador(self):
        categorias = {
            "datos": categoria("Datos", fuente("E", excluir=["/video/"]))
        }
        respuestas = {
            "e": feed(
                entrada("Normal", "https://example.com/normal", HORA),
                entrada("Sin fecha", "https://example.com/sin-fecha", None),
                entrada("Un vídeo", "https://example.com/video/uno", HORA),
                entrada(
                    "Comentario",
                    "https://simonwillison.net/2026/Nov/1/hn-123/",
                    HORA,
                ),
                entrada("Vista", "https://example.com/vista", HORA),
                entrada("Antigua", "https://example.com/antigua", 30 * DIA),
                entrada(
                    "Normal repetida",
                    "https://example.com/normal?utm_source=x",
                    2 * HORA,
                ),
            )
        }
        registro = historial.nuevo()
        historial.registrar(
            registro,
            {
                "titulo": "Vista",
                "enlace": "https://example.com/vista",
                "fuente": "E",
                "categoria": "datos",
            },
        )

        radar, _, _ = construir(categorias, respuestas, registro=registro)

        self.assertEqual(titulos(radar, 0), ["Normal"])
        self.assertEqual(
            radar["categorias"][0]["omitidas"],
            {
                "sin_fecha": 1,
                "excluidas": 1,
                "duplicadas": 1,
                "ya_vistas": 1,
                "contenido": 1,
                "misma_historia": 0,
            },
        )

    def test_el_registro_no_se_modifica(self):
        categorias = {"datos": categoria("Datos", fuente("A"))}
        respuestas = {
            "a": feed(entrada("Nueva", "https://example.com/nueva", HORA))
        }
        registro = historial.nuevo()

        radar, _, _ = construir(categorias, respuestas, registro=registro)

        self.assertEqual(titulos(radar, 0), ["Nueva"])
        self.assertEqual(registro["noticias"], [])

    def test_sin_registro_no_se_filtra_por_historial(self):
        categorias = {"datos": categoria("Datos", fuente("A"))}
        respuestas = {
            "a": feed(entrada("Vista", "https://example.com/vista", HORA))
        }

        radar, _, _ = construir(categorias, respuestas, registro=None)

        self.assertEqual(titulos(radar, 0), ["Vista"])
        self.assertEqual(radar["categorias"][0]["omitidas"]["ya_vistas"], 0)

    def test_dias_deja_fuera_lo_antiguo_sin_contarlo(self):
        categorias = {"datos": categoria("Datos", fuente("A"))}
        respuestas = {
            "a": feed(
                entrada("Reciente", "https://example.com/r", HORA),
                entrada("Vieja", "https://example.com/v", 3 * DIA),
            )
        }

        radar, _, _ = construir(categorias, respuestas, dias=2)

        self.assertEqual(titulos(radar, 0), ["Reciente"])
        self.assertEqual(
            sum(radar["categorias"][0]["omitidas"].values()), 0
        )


class TestFuentesQueFallan(unittest.TestCase):
    def test_una_fuente_caida_no_detiene_el_radar(self):
        categorias = {
            "datos": categoria("Datos", fuente("A"), fuente("B")),
            "ia": categoria("IA", fuente("C")),
        }
        respuestas = {
            "a": (None, "HTTP 500: error interno"),
            "b": feed(entrada("Noticia B", "https://example.com/b", HORA)),
            "c": feed(entrada("Noticia C", "https://example.com/c", HORA)),
        }

        radar, _, _ = construir(categorias, respuestas)

        self.assertEqual(titulos(radar, 0), ["Noticia B"])
        self.assertEqual(titulos(radar, 1), ["Noticia C"])
        self.assertEqual(
            radar["avisos"],
            [
                {
                    "categoria": "datos",
                    "fuente": "A",
                    "motivo": "HTTP 500: error interno",
                }
            ],
        )
        self.assertEqual(
            radar["resumen"], {"fuentes_consultadas": 3, "con_error": 1}
        )

    def test_categoria_con_todas_sus_fuentes_caidas_queda_vacia(self):
        categorias = {
            "datos": categoria("Datos", fuente("A")),
            "ia": categoria("IA", fuente("C")),
        }
        respuestas = {
            "a": (None, "Timeout de 15 segundos."),
            "c": feed(entrada("Noticia C", "https://example.com/c", HORA)),
        }

        radar, _, _ = construir(categorias, respuestas)

        self.assertEqual(titulos(radar, 0), [])
        self.assertEqual(titulos(radar, 1), ["Noticia C"])
        self.assertEqual(radar["resumen"]["con_error"], 1)

    def test_fuente_dormida_no_cuenta_como_error(self):
        categorias = {
            "datos": categoria("Datos", fuente("A")),
            "ia": categoria("IA", fuente("C")),
        }
        respuestas = {
            "a": feed(entrada("Vieja", "https://example.com/v", 90 * DIA)),
            "c": feed(entrada("Viva", "https://example.com/c", HORA)),
        }

        radar, _, _ = construir(categorias, respuestas)

        self.assertEqual(
            radar["dormidas"],
            [{"categoria": "datos", "fuente": "A", "dias": 90}],
        )
        self.assertEqual(radar["avisos"], [])
        self.assertEqual(radar["resumen"]["con_error"], 0)


class TestConcurrenciaPorHost(unittest.TestCase):
    def test_google_news_empieza_antes_aunque_vaya_el_ultimo(self):
        # Sus pausas marcan lo que tarda el radar: si espera a tener hilo
        # libre, todo termina más tarde.
        categorias = {
            "uno": categoria("Uno", *(
                fuente(f"F{i}", url=f"https://f{i}.example.com/feed") for i in range(4)
            )),
            "dos": categoria("Dos", fuente("G", url="https://g.example.com/feed"),
                             temas=["Python"]),
        }
        hosts = []

        def lote(host, *resto, **extra):
            hosts.append(host)
            return original(host, *resto, **extra)

        original = noticias._procesar_lote_host
        with mock.patch("noticias.fuentes.descargar_feed", return_value=feed()), \
             mock.patch("noticias._procesar_lote_host", lote), \
             mock.patch("noticias.time.sleep"):
            noticias.construir_radar(categorias, 7, 3, 2, None)
        self.assertEqual(hosts[0], noticias.HOST_GOOGLE_NEWS)
        self.assertEqual(len(hosts), 6)

    def test_hosts_distintos_no_esperan_pausa_entre_si(self):
        categorias = {
            "uno": categoria(
                "Uno",
                fuente("A", url="https://alpha.example.com/feed"),
                fuente("B", url="https://beta.example.com/feed"),
            ),
            "dos": categoria(
                "Dos",
                fuente("C", url="https://gamma.example.com/feed"),
            ),
        }
        respuestas = {
            "https://alpha.example.com/feed": feed(
                entrada("Noticia A", "https://alpha.example.com/1", HORA)
            ),
            "https://beta.example.com/feed": feed(
                entrada("Noticia B", "https://beta.example.com/1", 2 * HORA)
            ),
            "https://gamma.example.com/feed": feed(
                entrada("Noticia C", "https://gamma.example.com/1", HORA)
            ),
        }

        with mock.patch(
            "noticias.fuentes.descargar_feed",
            side_effect=lambda url: respuestas[url],
        ), mock.patch("noticias.time.time", return_value=AHORA), mock.patch(
            "noticias.time.sleep"
        ) as dormir:
            radar = noticias.construir_radar(categorias, 7, 3, 8, None)

        dormir.assert_not_called()
        self.assertEqual(titulos(radar, 0), ["Noticia A", "Noticia B"])
        self.assertEqual(titulos(radar, 1), ["Noticia C"])

    def test_google_news_usa_su_pausa_propia_entre_categorias(self):
        categorias = {
            "uno": categoria(
                "Uno",
                fuente("A", url="https://alpha.example.com/feed"),
                temas=["Power BI"],
            ),
            "dos": categoria(
                "Dos",
                fuente("B", url="https://beta.example.com/feed"),
                temas=["Python"],
            ),
        }

        def descargar(url):
            if "news.google.com" in url:
                return feed(
                    entrada("Tema - Medio", "https://news.google.com/rss/articles/1", HORA)
                )
            return feed(entrada("Directa", f"{url}/n", HORA))

        with mock.patch(
            "noticias.fuentes.descargar_feed", side_effect=descargar
        ), mock.patch("noticias.time.time", return_value=AHORA), mock.patch(
            "noticias.time.sleep"
        ) as dormir:
            noticias.construir_radar(categorias, 7, 3, 8, None)

        dormir.assert_called_once_with(noticias.PAUSA_GOOGLE_NEWS)

    def test_orden_final_y_deduplicacion_se_conservan_con_respuestas_desordenadas(self):
        # La categoría "primera" tarda más en responder que "segunda", pero
        # debe seguir ganando la deduplicación y aparecer primero en avisos.
        categorias = {
            "primera": categoria(
                "Primera",
                fuente("Lenta", url="https://lenta.example.com/feed"),
                fuente("Fallo1", url="https://fallo1.example.com/feed"),
            ),
            "segunda": categoria(
                "Segunda",
                fuente("Rapida", url="https://rapida.example.com/feed"),
                fuente("Fallo2", url="https://fallo2.example.com/feed"),
            ),
        }
        duplicada = entrada("Misma noticia", "https://example.com/comun", HORA)
        dormir_real = time.sleep

        def descargar(url):
            if "lenta.example.com" in url:
                dormir_real(0.05)
                return feed(duplicada)
            if "rapida.example.com" in url:
                return feed(
                    duplicada,
                    entrada("Solo segunda", "https://example.com/2", 2 * HORA),
                )
            return (None, "HTTP 500")

        with mock.patch(
            "noticias.fuentes.descargar_feed", side_effect=descargar
        ), mock.patch("noticias.time.time", return_value=AHORA):
            radar = noticias.construir_radar(categorias, 7, 3, 8, None)

        self.assertEqual(titulos(radar, 0), ["Misma noticia"])
        self.assertEqual(titulos(radar, 1), ["Solo segunda"])
        self.assertEqual(
            [a["fuente"] for a in radar["avisos"]], ["Fallo1", "Fallo2"]
        )


if __name__ == "__main__":
    unittest.main()
