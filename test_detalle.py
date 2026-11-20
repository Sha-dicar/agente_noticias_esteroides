"""Pruebas de --detalle: lista de noticias descartadas y con cuál coincidieron.

Sin red: descargar_feed, time y el historial están simulados.
"""

import io
import sys
import time
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest import mock

import formato_telegram
import historial
import noticias


AHORA = 1_800_000_000
HORA = 3600

RONALDINHO_BBC = "Ronaldinho makes comeback in Ravenna win"
RONALDINHO_SKY = (
    "Brazil legend Ronaldinho involved in STUNNING opener on Ravenna debut!"
)


def entrada(titulo, enlace, hace=HORA, **extra):
    datos = {
        "title": titulo,
        "link": enlace,
        "summary": "",
        "published_parsed": time.gmtime(AHORA - hace),
    }
    datos.update(extra)
    return datos


def feed(*entradas):
    return (SimpleNamespace(entries=list(entradas), bozo=0), None)


def fuente(nombre):
    return {
        "nombre": nombre,
        "url": f"https://feeds.example.com/{nombre.lower().replace(' ', '')}",
        "idioma": "es",
        "tipo": "actualidad",
    }


def categoria(titulo, *nombres, temas=None):
    datos = {"titulo": titulo, "fuentes": [fuente(n) for n in nombres]}
    if temas is not None:
        datos["temas"] = temas
    return datos


def construir(categorias, respuestas, detalle=True, registro=None, google=None):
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


def descartes(radar, indice=0):
    return radar["categorias"][indice]["descartes"]


def por_motivo(radar, motivo, indice=0):
    return [d for d in descartes(radar, indice) if d["motivo"] == motivo]


class TestSinDetalle(unittest.TestCase):
    def respuestas(self):
        return {
            "a": feed(
                entrada("Titular repetido", "https://a.com/1", HORA),
                entrada("Titular repetido", "https://a.com/2", 2 * HORA),
            ),
        }

    def test_sin_detalle_no_existe_la_clave(self):
        radar = construir(
            {"c": categoria("C", "A")}, self.respuestas(), detalle=False
        )

        self.assertNotIn("descartes", radar["categorias"][0])

    def test_el_radar_es_el_mismo_con_y_sin_detalle(self):
        categorias = {"c": categoria("C", "A")}

        sin = construir(categorias, self.respuestas(), detalle=False)
        con = construir(categorias, self.respuestas(), detalle=True)
        for categoria_radar in con["categorias"]:
            categoria_radar.pop("descartes")

        self.assertEqual(sin, con)

    def test_procesar_fuente_sin_detalle_no_devuelve_descartes(self):
        with mock.patch(
            "noticias.fuentes.descargar_feed",
            return_value=self.respuestas()["a"],
        ), mock.patch("noticias.time.time", return_value=AHORA):
            resultado = noticias.procesar_fuente(
                fuente("A"), "c", 7, 3, noticias.limpiar_descripcion, None
            )

        self.assertNotIn("descartes", resultado)


class TestDuplicadas(unittest.TestCase):
    def test_duplicada_dentro_de_una_fuente_por_enlace(self):
        respuestas = {
            "a": feed(
                entrada("Primero", "https://a.com/n", HORA),
                entrada("Segundo distinto", "https://a.com/n/?utm_x=1", 2 * HORA),
            )
        }

        radar = construir({"c": categoria("C", "A")}, respuestas)

        self.assertEqual(
            descartes(radar),
            [
                {
                    "motivo": "duplicada",
                    "titulo": "Segundo distinto",
                    "fuente": "A",
                    "coincide_titulo": "Primero",
                    "coincide_fuente": "A",
                    "coincide_categoria": "c",
                }
            ],
        )

    def test_duplicada_dentro_de_una_fuente_por_titulo(self):
        respuestas = {
            "a": feed(
                entrada("Mismo titular", "https://a.com/1", HORA),
                entrada("MISMO  titular", "https://a.com/2", 2 * HORA),
            )
        }

        radar = construir({"c": categoria("C", "A")}, respuestas)

        (descarte,) = por_motivo(radar, "duplicada")
        self.assertEqual(descarte["titulo"], "MISMO titular")
        self.assertEqual(descarte["coincide_titulo"], "Mismo titular")

    def test_duplicada_entre_fuentes_muestra_la_elegida(self):
        respuestas = {
            "a": feed(entrada("Mismo titular", "https://a.com/1", 2 * HORA)),
            "b": feed(entrada("mismo titular", "https://b.com/2", HORA)),
        }

        radar = construir({"c": categoria("C", "A", "B")}, respuestas)

        (descarte,) = por_motivo(radar, "duplicada")
        # Se elige primero la fuente con la noticia más reciente (B).
        self.assertEqual(descarte["fuente"], "A")
        self.assertEqual(descarte["coincide_fuente"], "B")
        self.assertEqual(descarte["coincide_titulo"], "mismo titular")

    def test_duplicada_frente_a_otra_categoria_conoce_la_pareja(self):
        respuestas = {
            "a": feed(entrada("Titular compartido", "https://a.com/1", HORA)),
            "b": feed(entrada("Titular compartido", "https://b.com/9", HORA)),
        }
        categorias = {
            "uno": categoria("Uno", "A"),
            "dos": categoria("Dos", "B"),
        }

        radar = construir(categorias, respuestas)

        self.assertEqual(descartes(radar, 0), [])
        (descarte,) = descartes(radar, 1)
        self.assertEqual(descarte["motivo"], "duplicada")
        self.assertEqual(descarte["coincide_titulo"], "Titular compartido")
        self.assertEqual(descarte["coincide_fuente"], "A")

    def test_con_conjuntos_la_pareja_es_desconocida_pero_no_falla(self):
        lista = [
            {
                "titulo": "Repetida",
                "enlace": "https://x.com/1",
                "fuente": "F",
                "fecha": AHORA - HORA,
            }
        ]
        registro_descartes = []

        elegidas, duplicadas, _ = noticias.repartir_por_turnos(
            [lista],
            5,
            set(),
            {"repetida"},
            descartes=registro_descartes,
        )

        self.assertEqual(elegidas, [])
        self.assertEqual(duplicadas, 1)
        self.assertEqual(registro_descartes[0]["coincide_titulo"], None)
        self.assertEqual(registro_descartes[0]["coincide_fuente"], None)


class TestMismaHistoria(unittest.TestCase):
    def respuestas(self):
        return {
            "bbc": feed(
                entrada(RONALDINHO_BBC, "https://www.bbc.co.uk/sport/a", 2 * HORA)
            ),
            "sky": feed(
                entrada(RONALDINHO_SKY, "https://www.skysports.com/b", HORA)
            ),
        }

    def test_misma_historia_entre_dos_fuentes(self):
        radar = construir(
            {"c": categoria("C", "BBC", "Sky")}, self.respuestas()
        )

        self.assertEqual(
            por_motivo(radar, "misma_historia"),
            [
                {
                    "motivo": "misma_historia",
                    "titulo": RONALDINHO_BBC,
                    "fuente": "BBC",
                    "coincide_titulo": RONALDINHO_SKY,
                    "coincide_fuente": "Sky",
                    "coincide_categoria": "c",
                }
            ],
        )

    def test_misma_historia_de_una_noticia_de_temas(self):
        categorias = {
            "c": categoria("C", "BBC", temas=["Ronaldinho"])
        }
        respuestas = {
            "bbc": feed(
                entrada(RONALDINHO_BBC, "https://www.bbc.co.uk/sport/a", 2 * HORA)
            )
        }
        google = feed(
            entrada(
                f"{RONALDINHO_SKY} - Sky Sports",
                "https://news.google.com/rss/articles/x",
                HORA,
                source={"title": "Sky Sports"},
            )
        )

        radar = construir(categorias, respuestas, google=google)

        (descarte,) = por_motivo(radar, "misma_historia")
        self.assertEqual(descarte["titulo"], RONALDINHO_SKY)
        self.assertEqual(descarte["fuente"], "Sky Sports")
        self.assertEqual(descarte["coincide_titulo"], RONALDINHO_BBC)
        self.assertEqual(descarte["coincide_fuente"], "BBC")

    def test_misma_historia_contra_el_historial(self):
        registro = historial.nuevo()
        registro["noticias"].append(
            {
                "clave_enlace": "https://www.bbc.co.uk/sport/a",
                "clave_titulo": "ronaldinho makes comeback in ravenna win",
                "titulo": RONALDINHO_BBC,
                "fuente": "BBC Sport futbol",
                "categoria": "c",
                "visto": "2027-01-15T07:00:00+00:00",
            }
        )
        respuestas = {
            "sky": feed(
                entrada(RONALDINHO_SKY, "https://www.skysports.com/b", HORA)
            )
        }

        radar = construir(
            {"c": categoria("C", "Sky")}, respuestas, registro=registro
        )

        (descarte,) = descartes(radar)
        self.assertEqual(descarte["motivo"], "historial")
        self.assertEqual(descarte["titulo"], RONALDINHO_SKY)
        self.assertEqual(descarte["coincide_titulo"], RONALDINHO_BBC)
        self.assertEqual(descarte["coincide_fuente"], "BBC Sport futbol")
        self.assertEqual(radar["categorias"][0]["noticias"], [])

    def test_una_vista_exacta_del_historial_no_se_lista(self):
        registro = historial.nuevo()
        historial.registrar(
            registro,
            {
                "titulo": "Ya vista",
                "enlace": "https://a.com/1",
                "fuente": "A",
                "categoria": "c",
            },
        )
        respuestas = {
            "a": feed(entrada("Ya vista", "https://a.com/1", HORA))
        }

        radar = construir(
            {"c": categoria("C", "A")}, respuestas, registro=registro
        )

        self.assertEqual(descartes(radar), [])
        self.assertEqual(radar["categorias"][0]["omitidas"]["ya_vistas"], 1)


class TestCoherenciaConLosTotales(unittest.TestCase):
    def test_los_descartes_coinciden_con_los_recuentos(self):
        respuestas = {
            "a": feed(
                entrada("Repetida dentro", "https://a.com/1", HORA),
                entrada("Repetida dentro", "https://a.com/2", 2 * HORA),
                entrada(RONALDINHO_BBC, "https://www.bbc.co.uk/x", 3 * HORA),
            ),
            "b": feed(
                entrada("Repetida dentro", "https://b.com/3", 4 * HORA),
                entrada(RONALDINHO_SKY, "https://www.skysports.com/y", HORA),
            ),
        }

        radar = construir({"c": categoria("C", "A", "B")}, respuestas)

        omitidas = radar["categorias"][0]["omitidas"]
        self.assertEqual(
            len(por_motivo(radar, "duplicada")), omitidas["duplicadas"]
        )
        self.assertEqual(
            len(por_motivo(radar, "misma_historia")), omitidas["misma_historia"]
        )
        self.assertGreater(omitidas["duplicadas"], 0)
        self.assertGreater(omitidas["misma_historia"], 0)

    def test_cada_descarte_tiene_todos_los_campos(self):
        respuestas = {
            "a": feed(
                entrada("Mismo", "https://a.com/1", HORA),
                entrada("Mismo", "https://a.com/2", 2 * HORA),
            )
        }

        radar = construir({"c": categoria("C", "A")}, respuestas)

        for descarte in descartes(radar):
            self.assertEqual(
                set(descarte),
                {
                    "motivo",
                    "titulo",
                    "fuente",
                    "coincide_titulo",
                    "coincide_fuente",
                    "coincide_categoria",
                },
            )


def categoria_radar(descartes_lista=None):
    datos = {
        "id": "futbol",
        "titulo": "Fútbol",
        "noticias": [],
        "omitidas": {
            "sin_fecha": 0,
            "excluidas": 0,
            "duplicadas": 1,
            "ya_vistas": 0,
            "contenido": 0,
            "misma_historia": 1,
        },
    }
    if descartes_lista is not None:
        datos["descartes"] = descartes_lista
    return datos


def radar_con(*categorias):
    return {
        "categorias": list(categorias),
        "resumen": {"fuentes_consultadas": 1, "con_error": 0},
        "avisos": [],
    }


DESCARTES = [
    {
        "motivo": "misma_historia",
        "titulo": RONALDINHO_SKY,
        "fuente": "Sky Sports futbol",
        "coincide_titulo": RONALDINHO_BBC,
        "coincide_fuente": "BBC Sport futbol",
    },
    {
        "motivo": "duplicada",
        "titulo": "Titular repetido",
        "fuente": "AS futbol",
        "coincide_titulo": None,
        "coincide_fuente": None,
    },
    {
        "motivo": "historial",
        "titulo": "Otra",
        "fuente": "Marca",
        "coincide_titulo": "Original",
        "coincide_fuente": "AS",
    },
]


def capturar(funcion, *argumentos):
    salida = io.StringIO()
    with redirect_stdout(salida):
        funcion(*argumentos)
    return salida.getvalue()


class TestPresentacion(unittest.TestCase):
    def test_sin_detalle_la_salida_no_cambia(self):
        sin_clave = radar_con(categoria_radar())
        con_lista_vacia = radar_con(categoria_radar([]))

        texto = capturar(noticias.mostrar_radar, sin_clave, 400)

        self.assertEqual(
            texto, capturar(noticias.mostrar_radar, con_lista_vacia, 400)
        )
        self.assertNotIn("Descartadas en detalle", texto)
        self.assertIn("Omitidas: 1 duplicada, 1 misma historia", texto)

    def test_el_detalle_va_tras_las_omitidas_de_cada_categoria(self):
        texto = capturar(
            noticias.mostrar_radar, radar_con(categoria_radar(DESCARTES)), 400
        )

        lineas = texto.splitlines()
        omitidas = lineas.index("Omitidas: 1 duplicada, 1 misma historia")
        self.assertEqual(lineas[omitidas + 1], "Descartadas en detalle:")
        self.assertEqual(
            lineas[omitidas + 2],
            f"  [misma historia] «{RONALDINHO_SKY}» (Sky Sports futbol)",
        )
        self.assertEqual(
            lineas[omitidas + 3],
            f"      ≈ «{RONALDINHO_BBC}» (BBC Sport futbol)",
        )

    def test_etiquetas_y_pareja_desconocida(self):
        texto = capturar(
            noticias.mostrar_radar, radar_con(categoria_radar(DESCARTES)), 400
        )

        self.assertIn("[duplicada] «Titular repetido» (AS futbol)", texto)
        self.assertIn("≈ (noticia ya mostrada en otra categoría)", texto)
        self.assertIn("[misma historia (historial)] «Otra» (Marca)", texto)
        self.assertIn("≈ «Original» (AS)", texto)

    def test_cada_categoria_tiene_su_bloque(self):
        otra = categoria_radar(DESCARTES[:1])
        otra["id"] = "datos"
        otra["titulo"] = "Datos"

        texto = capturar(
            noticias.mostrar_radar,
            radar_con(categoria_radar(DESCARTES[1:2]), otra),
            400,
        )

        self.assertEqual(texto.count("Descartadas en detalle:"), 2)
        self.assertLess(
            texto.index("[duplicada]"), texto.index("=== Datos ===")
        )

    def test_mostrar_descartes_para_los_modos_de_telegram(self):
        texto = capturar(
            noticias.mostrar_descartes, radar_con(categoria_radar(DESCARTES))
        )

        self.assertIn("Descartadas en detalle - Fútbol:", texto)
        self.assertIn(f"[misma historia] «{RONALDINHO_SKY}»", texto)

    def test_mostrar_descartes_sin_clave_o_vacio_no_imprime_nada(self):
        self.assertEqual(
            capturar(noticias.mostrar_descartes, radar_con(categoria_radar())),
            "",
        )
        self.assertEqual(
            capturar(noticias.mostrar_descartes, radar_con(categoria_radar([]))),
            "",
        )


class TestTelegramNoCambia(unittest.TestCase):
    def test_los_mensajes_son_identicos_con_y_sin_descartes(self):
        noticia = {
            "titulo": "Noticia",
            "enlace": "https://example.com/n",
            "fuente": "Fuente",
            "categoria": "futbol",
            "fecha": AHORA - HORA,
            "descripcion": "Una descripción breve.",
            "imagen": None,
        }
        sin = radar_con(categoria_radar())
        con = radar_con(categoria_radar(DESCARTES))
        sin["categorias"][0]["noticias"] = [noticia]
        con["categorias"][0]["noticias"] = [noticia]

        def formatear(radar):
            return formato_telegram.formatear_radar(
                radar, 400, lambda fecha: "hace 1 h", None
            )

        self.assertEqual(formatear(sin), formatear(con))
        self.assertNotIn(
            "Descartadas", " ".join(m.get("texto", "") for m in formatear(con))
        )


class TestOpcionDetalle(unittest.TestCase):
    def ejecutar(self, argumentos, radar):
        with mock.patch.object(
            sys, "argv", ["noticias.py"] + argumentos
        ), mock.patch(
            "noticias.cargar_config", return_value={"categorias": {}}
        ), mock.patch(
            "noticias.validar_config",
            return_value={"futbol": {"titulo": "Fútbol", "fuentes": []}},
        ), mock.patch(
            "noticias.historial.cargar", return_value=historial.nuevo()
        ), mock.patch(
            "noticias.construir_radar", return_value=radar
        ) as construir_radar, mock.patch(
            "noticias.telegram_envio.enviar_mensajes"
        ) as enviar:
            salida = io.StringIO()
            with redirect_stdout(salida):
                codigo = noticias.main()
        return codigo, salida.getvalue(), construir_radar, enviar

    def test_por_defecto_no_pide_detalle(self):
        _, _, construir_radar, _ = self.ejecutar(
            ["--no-guardar"], radar_con(categoria_radar())
        )

        self.assertIs(construir_radar.call_args.kwargs["detalle"], False)
        self.assertEqual(len(construir_radar.call_args.args), 5)

    def test_detalle_llega_a_construir_radar(self):
        _, _, construir_radar, _ = self.ejecutar(
            ["--no-guardar", "--detalle"], radar_con(categoria_radar())
        )

        self.assertIs(construir_radar.call_args.kwargs["detalle"], True)

    def test_modo_terminal_muestra_el_detalle_solo_con_detalle(self):
        radar = radar_con(categoria_radar(DESCARTES))

        _, con, _, _ = self.ejecutar(["--no-guardar", "--detalle"], radar)
        _, sin, _, _ = self.ejecutar(
            ["--no-guardar"], radar_con(categoria_radar())
        )

        self.assertIn("Descartadas en detalle:", con)
        self.assertNotIn("Descartadas en detalle", sin)

    def test_simulacion_de_telegram_muestra_el_detalle_y_no_envia(self):
        codigo, salida, _, enviar = self.ejecutar(
            ["--telegram-simular", "--no-guardar", "--detalle"],
            radar_con(categoria_radar(DESCARTES)),
        )

        self.assertEqual(codigo, 0)
        self.assertIn("Descartadas en detalle - Fútbol:", salida)
        enviar.assert_not_called()

    def test_los_mensajes_simulados_no_incluyen_el_detalle(self):
        _, salida, _, _ = self.ejecutar(
            ["--telegram-simular", "--no-guardar", "--detalle"],
            radar_con(categoria_radar(DESCARTES)),
        )

        mensajes = salida.split("--- Mensaje", 1)[1]
        self.assertNotIn("Descartadas", mensajes)
        self.assertNotIn("≈", mensajes)


if __name__ == "__main__":
    unittest.main()
