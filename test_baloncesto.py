"""Pruebas de baloncesto y selección (sin red: descargas simuladas)."""

import datetime
import io
import unittest
from contextlib import redirect_stdout
from unittest import mock

import baloncesto
import noticias
import resultados
import seguidos


DIA = datetime.date(2026, 11, 25)

# Con la forma de la API de la Euroliga (horas a mediodía UTC para que la
# fecha local no cambie en ninguna zona horaria razonable).
EUROLIGA = {
    "data": [
        {
            "gameCode": 101,
            "played": True,
            "utcDate": "2026-11-25T12:45:00Z",
            "local": {"club": {"abbreviatedName": "Real Madrid", "name": "Real Madrid"}, "score": 108},
            "road": {"club": {"abbreviatedName": "Zalgiris", "name": "Zalgiris Kaunas"}, "score": 93},
        },
        {
            "gameCode": 102,
            "played": False,
            "utcDate": "2026-12-22T12:30:00Z",
            "local": {"club": {"name": "Virtus Bologna"}, "score": 0},
            "road": {"club": {"abbreviatedName": "Real Madrid"}, "score": 0},
        },
        {"gameCode": 103, "played": True},
    ]
}


def evento_nba(id_, local, puntos_local, visitante, puntos_visitante, terminado=True,
               estado=None):
    tipo = {"completed": terminado}
    if estado is not None:
        tipo["state"] = estado
    return {
        "id": id_,
        "date": "2026-11-24T12:00Z",
        "status": {"type": tipo},
        "competitions": [
            {
                "competitors": [
                    {"homeAway": "home", "score": puntos_local, "team": {"displayName": local}},
                    {"homeAway": "away", "score": puntos_visitante, "team": {"displayName": visitante}},
                ]
            }
        ],
    }


MARCADOR_NBA = {
    "events": [
        evento_nba("1", "Golden State Warriors", "110", "Utah Jazz", "114"),
        evento_nba("2", "Philadelphia 76ers", "103", "Memphis Grizzlies", "97"),
        evento_nba("3", "Boston Celtics", "0", "Miami Heat", "0", terminado=False),
    ]
}

COLUMNAS = ["MIN", "PTS", "FG", "REB", "AST"]


def resumen(siglas, *filas):
    return {
        "boxscore": {
            "players": [
                {
                    "team": {"abbreviation": siglas},
                    "statistics": [
                        {
                            "names": COLUMNAS,
                            "athletes": [
                                {
                                    "athlete": {"displayName": nombre},
                                    "stats": stats,
                                    "didNotPlay": not stats,
                                }
                                for nombre, stats in filas
                            ],
                        }
                    ],
                }
            ]
        }
    }


RESUMENES = {
    "1": resumen("GS", ("Stephen Curry", ["34", "31", "10-20", "5", "6"])),
    "2": resumen(
        "PHI",
        ("LeBron James", ["38", "20", "8-15", "7", "7"]),
        ("Seth Curry", ["12", "9", "3-5", "1", "1"]),
        ("Santi Aldama", []),
    ),
}

SEGUIDOS, _ = seguidos.validar_seguidos(
    {
        "seguidos": {
            "jugadores": [
                {"nombre": "Stephen Curry", "buscar": ["Curry"]},
                {"nombre": "LeBron James"},
                {"nombre": "Santi Aldama"},
            ],
            "equipos": [{"nombre": "Golden State Warriors", "buscar": ["Warriors"]}],
        }
    }
)
JUGADORES = seguidos.nombres_de_tipo(SEGUIDOS, "jugador")
EQUIPOS = seguidos.nombres_de_tipo(SEGUIDOS, "equipo")


def descarga_falsa(respuestas):
    """Responde según un fragmento de la URL; lo demás, vacío."""
    llamadas = []

    def descargar(url):
        llamadas.append(url)
        for fragmento, respuesta in respuestas.items():
            if fragmento in url:
                return respuesta
        return {"events": []}, None

    descargar.llamadas = llamadas
    return descargar


class TestEuroliga(unittest.TestCase):
    def test_temporada(self):
        self.assertEqual(baloncesto.temporada_euroliga(datetime.date(2026, 12, 2)), 2026)
        self.assertEqual(baloncesto.temporada_euroliga(datetime.date(2027, 4, 15)), 2026)
        self.assertEqual(baloncesto.temporada_euroliga(datetime.date(2027, 8, 1)), 2027)

    def test_extrae_y_usa_el_nombre_corto(self):
        partidos = baloncesto.extraer_partidos_euroliga(EUROLIGA)

        self.assertEqual(len(partidos), 2)
        self.assertEqual(partidos[0]["visitante"], "Zalgiris")
        self.assertEqual(partidos[1]["local"], "Virtus Bologna")
        self.assertTrue(partidos[0]["terminado"])

    def test_resultado_del_dia(self):
        descargar = descarga_falsa({"euroleague": (EUROLIGA, None)})

        lineas, aviso = baloncesto.madrid_euroliga(DIA, descargar)

        self.assertEqual(lineas, ["Real Madrid 108-93 Zalgiris"])
        self.assertIsNone(aviso)
        self.assertIn("seasons/E2026/games?teamCode=MAD", descargar.llamadas[0])

    def test_fallo_es_un_aviso(self):
        lineas, aviso = baloncesto.madrid_euroliga(
            DIA, descarga_falsa({"euroleague": (None, "HTTP 503")})
        )

        self.assertEqual(lineas, [])
        self.assertEqual(aviso, "Euroliga: HTTP 503")

    def test_respuesta_rara(self):
        self.assertEqual(baloncesto.extraer_partidos_euroliga({"data": "x"}), [])
        self.assertEqual(baloncesto.extraer_partidos_euroliga([]), [])


class TestNba(unittest.TestCase):
    def _descargar(self):
        respuestas = {"scoreboard": (MARCADOR_NBA, None)}
        for id_, datos in RESUMENES.items():
            respuestas[f"summary?event={id_}"] = (datos, None)
        return descarga_falsa(respuestas)

    def test_equipos_y_jugadores_seguidos(self):
        descargar = self._descargar()

        lineas, avisos = baloncesto.noche_nba(DIA, JUGADORES, EQUIPOS, descargar, pausa=0)

        self.assertEqual(
            lineas,
            [
                "Golden State Warriors 110-114 Utah Jazz",
                "Stephen Curry (GS): 31 pts, 5 reb, 6 ast en 34 min",
                "LeBron James (PHI): 20 pts, 7 reb, 7 ast en 38 min",
                "Santi Aldama (PHI): no jugó",
            ],
        )
        self.assertEqual(avisos, [])
        # El partido sin terminar no se abre.
        self.assertFalse(any("event=3" in url for url in descargar.llamadas))
        self.assertIn("dates=20261125", descargar.llamadas[0])

    def test_el_apellido_solo_no_basta_para_las_estadisticas(self):
        lineas = baloncesto.lineas_jugadores(RESUMENES["2"], JUGADORES)

        self.assertFalse(any("Seth" in linea or "9 pts" in linea for linea in lineas))

    def test_sin_seguidos_no_pide_nada(self):
        descargar = self._descargar()

        self.assertEqual(baloncesto.noche_nba(DIA, [], [], descargar), ([], []))
        self.assertEqual(descargar.llamadas, [])

    def test_fallos_son_avisos(self):
        descargar = descarga_falsa(
            {"scoreboard": (MARCADOR_NBA, None), "summary": (None, "HTTP 500")}
        )

        lineas, avisos = baloncesto.noche_nba(DIA, JUGADORES, EQUIPOS, descargar, pausa=0)

        self.assertEqual(lineas, ["Golden State Warriors 110-114 Utah Jazz"])
        self.assertEqual(len(avisos), 2)
        self.assertTrue(avisos[0].startswith("NBA (Golden State Warriors): HTTP 500"))

        lineas, avisos = baloncesto.noche_nba(
            DIA, JUGADORES, EQUIPOS, descarga_falsa({"scoreboard": (None, "HTTP 404")})
        )
        self.assertEqual((lineas, avisos), ([], ["NBA: HTTP 404"]))

    def test_resumen_mal_formado(self):
        self.assertEqual(baloncesto.lineas_jugadores({}, JUGADORES), [])
        self.assertEqual(
            baloncesto.lineas_jugadores({"boxscore": {"players": [{"team": {}}]}}, JUGADORES),
            [],
        )

    def test_escapa_html(self):
        jugadores, _ = seguidos.validar_seguidos(
            {"seguidos": {"jugadores": [{"nombre": "A<B", "buscar": ["X & Y"]}]}}
        )
        datos = resumen("<T>", ("X & Y", ["1", "2", "0-1", "3", "4"]))

        self.assertEqual(
            baloncesto.lineas_jugadores(datos, jugadores),
            ["A&lt;B (&lt;T&gt;): 2 pts, 3 reb, 4 ast en 1 min"],
        )

    def test_partido_en_juego_muestra_marcador_y_estadisticas_de_seguidos(self):
        # Costa Oeste aún en juego a las 07:17: no debe perderse.
        marcador = {
            "events": [
                evento_nba(
                    "10",
                    "Golden State Warriors",
                    "98",
                    "LA Clippers",
                    "95",
                    terminado=False,
                    estado="in",
                ),
                evento_nba(
                    "11",
                    "Dallas Mavericks",
                    "0",
                    "OKC Thunder",
                    "0",
                    terminado=False,
                    estado="pre",
                ),
            ]
        }
        todos_seguidos, _ = seguidos.validar_seguidos(
            {
                "seguidos": {
                    "jugadores": [
                        {"nombre": "Stephen Curry", "buscar": ["Curry"]},
                        {"nombre": "Baba Miller"},
                        {"nombre": "Aday Mara", "buscar": ["Mara"]},
                        {"nombre": "Sergio de Larrea", "buscar": ["De Larrea"]},
                        {"nombre": "Hugo González"},
                    ],
                    "equipos": [
                        {"nombre": "Golden State Warriors", "buscar": ["Warriors"]}
                    ],
                }
            }
        )
        jugadores = seguidos.nombres_de_tipo(todos_seguidos, "jugador")
        equipos = seguidos.nombres_de_tipo(todos_seguidos, "equipo")
        resumen_vivo = resumen(
            "GS",
            ("Stephen Curry", ["29", "27", "9-17", "4", "5"]),
            ("Baba Miller", []),
            ("Hugo Gonzalez", ["12", "6", "2-5", "3", "1"]),
        )
        descargar = descarga_falsa(
            {
                "scoreboard": (marcador, None),
                "summary?event=10": (resumen_vivo, None),
            }
        )

        lineas, avisos = baloncesto.noche_nba(
            DIA, jugadores, equipos, descargar, pausa=0
        )

        self.assertEqual(avisos, [])
        self.assertEqual(
            lineas,
            [
                "Golden State Warriors 98-95 LA Clippers (en juego)",
                "Stephen Curry (GS): 27 pts, 4 reb, 5 ast en 29 min (en juego)",
                "Baba Miller (GS): sin minutos aún (en juego)",
                "Hugo González (GS): 6 pts, 3 reb, 1 ast en 12 min (en juego)",
            ],
        )
        # El partido aún sin empezar (state="pre") no se descarga.
        self.assertFalse(any("event=11" in url for url in descargar.llamadas))

    def test_cero_minutos_y_todo_a_cero_muestra_no_jugo(self):
        # ESPN a veces devuelve didNotPlay=False con 0 min, 0 pts, 0 reb, 0 ast.
        datos = resumen(
            "LAC",
            ("Santi Aldama", ["0", "0", "0-0", "0", "0"]),
            ("LeBron James", ["0", "2", "1-1", "0", "0"]),
        )

        self.assertEqual(
            baloncesto.lineas_jugadores(datos, JUGADORES),
            [
                "Santi Aldama (LAC): no jugó",
                "LeBron James (LAC): 2 pts, 0 reb, 0 ast en 0 min",
            ],
        )
        self.assertEqual(
            baloncesto.lineas_jugadores(datos, JUGADORES, en_juego=True)[0],
            "Santi Aldama (LAC): sin minutos aún (en juego)",
        )


class TestSeleccion(unittest.TestCase):
    CALENDARIO = {
        "events": [
            {
                "id": "401861175",
                "date": "2026-11-25T12:00Z",
                "competitions": [
                    {
                        "status": {"type": {"completed": True}},
                        "competitors": [
                            {"homeAway": "home", "team": {"displayName": "España"},
                             "score": {"value": 2.0, "displayValue": "2"}},
                            {"homeAway": "away", "team": {"displayName": "Inglaterra"},
                             "score": {"value": 3.0, "displayValue": "3"}},
                        ],
                    }
                ],
            }
        ]
    }

    def test_calendario_con_estado_dentro_de_la_competicion(self):
        bloque, aviso = resultados.resultado_seleccion(
            DIA, descarga_falsa({"teams/164": (self.CALENDARIO, None)})
        )

        self.assertIsNone(aviso)
        nombre, partidos = bloque
        self.assertEqual(nombre, "Selección española")
        self.assertEqual(resultados.linea_partido(partidos[0]), "España 2-3 Inglaterra")

    def test_sin_partido_ese_dia(self):
        otro_dia = DIA + datetime.timedelta(days=3)

        self.assertEqual(
            resultados.resultado_seleccion(
                otro_dia, descarga_falsa({"teams/164": (self.CALENDARIO, None)})
            ),
            (None, None),
        )

    def test_fallo_es_un_aviso(self):
        self.assertEqual(
            resultados.resultado_seleccion(
                DIA, descarga_falsa({"teams/164": (None, "HTTP 500")})
            ),
            (None, "Resultados de la selección: HTTP 500"),
        )


class TestMensajeDeResultados(unittest.TestCase):
    def test_bloques_extra_detras_del_futbol(self):
        texto = resultados.formatear_resultados(
            DIA,
            [("LaLiga", [{"local": "A", "visitante": "B", "goles_local": "1", "goles_visitante": "0"}])],
            [("Euroliga · Real Madrid", ["Real Madrid 108-93 Zalgiris"]), ("NBA", [])],
        )

        self.assertEqual(
            texto,
            "<b>Resultados del 25 nov</b>\n\n<b>LaLiga</b>\nA 1-0 B\n\n"
            "<b>Euroliga · Real Madrid</b>\nReal Madrid 108-93 Zalgiris",
        )

    def test_solo_baloncesto_tambien_da_mensaje(self):
        texto = resultados.formatear_resultados(DIA, [], [("NBA", ["x"])])

        self.assertEqual(texto, "<b>Resultados del 25 nov</b>\n\n<b>NBA</b>\nx")

    def test_sin_nada_no_hay_mensaje(self):
        self.assertIsNone(resultados.formatear_resultados(DIA, [], [("NBA", [])]))

    def test_noticias_junta_todo(self):
        respuestas = {
            "euroleague": (EUROLIGA, None),
            "teams/164": (TestSeleccion.CALENDARIO, None),
            "basketball/nba/scoreboard": (MARCADOR_NBA, None),
        }
        for id_, datos in RESUMENES.items():
            respuestas[f"summary?event={id_}"] = (datos, None)
        descargar = descarga_falsa(respuestas)

        with redirect_stdout(io.StringIO()), mock.patch("baloncesto.time.sleep"):
            texto = noticias.texto_resultados_de_ayer(
                DIA + datetime.timedelta(days=1), descargar, SEGUIDOS
            )

        self.assertLess(texto.index("Selección española"), texto.index("Euroliga"))
        self.assertLess(texto.index("Euroliga"), texto.index("NBA · tus jugadores"))
        self.assertIn("Stephen Curry (GS): 31 pts", texto)


if __name__ == "__main__":
    unittest.main()
