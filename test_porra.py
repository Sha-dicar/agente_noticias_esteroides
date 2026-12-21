"""Pruebas de la porra semanal (3 temáticas diferenciadas, sin red ni Telegram)."""

import datetime
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest import mock

import noticias
import porra
import telegram_envio


# Lunes 7 de diciembre de 2026 (semana ISO 2026-W50: 7 al 13 dic).
LUNES = datetime.date(2026, 12, 7)
MARTES = datetime.date(2026, 12, 8)
DOMINGO_ANTERIOR = datetime.date(2026, 12, 6)  # 2026-W49


def evento_espn(id_, fecha, local, goles_local, visitante, goles_visitante, terminado):
    return {
        "id": id_,
        "date": fecha,
        "status": {"type": {"completed": terminado}},
        "competitions": [
            {
                "competitors": [
                    {
                        "homeAway": "home",
                        "score": goles_local,
                        "team": {"displayName": local},
                    },
                    {
                        "homeAway": "away",
                        "score": goles_visitante,
                        "team": {"displayName": visitante},
                    },
                ]
            }
        ],
    }


def juego_euroliga(code, fecha, local, pts_local, visitante, pts_visitante, jugado):
    return {
        "gameCode": code,
        "played": jugado,
        "utcDate": fecha,
        "local": {"club": {"abbreviatedName": local}, "score": pts_local},
        "road": {"club": {"abbreviatedName": visitante}, "score": pts_visitante},
    }


EUROLIGA_SEMANA = {
    "data": [
        juego_euroliga(101, "2026-12-08T12:00:00Z", "Real Madrid", 0, "Fenerbahce", 0, False),
        juego_euroliga(102, "2026-12-10T12:00:00Z", "Panathinaikos", 0, "Real Madrid", 0, False),
        # Semana siguiente: no debe entrar en W50.
        juego_euroliga(103, "2026-12-17T12:00:00Z", "Real Madrid", 0, "Efes", 0, False),
        # Ya jugado el domingo anterior: no entra en apertura, sirve para cierre.
        juego_euroliga(99, "2026-12-06T12:00:00Z", "Real Madrid", 92, "Zalgiris", 84, True),
    ]
}

PREMIER_SEMANA = {
    "events": [
        evento_espn("p1", "2026-12-12T12:00Z", "Arsenal", "0", "Chelsea", "0", False),
        evento_espn("p2", "2026-12-13T12:00Z", "Liverpool", "0", "Everton", "0", False),
        # Partido de la semana siguiente: fuera de W50.
        evento_espn("p3", "2026-12-19T12:00Z", "Brighton", "0", "Fulham", "0", False),
    ]
}

CHAMPIONS_SEMANA = {
    "events": [
        evento_espn("c1", "2026-12-09T12:00Z", "Real Madrid", "0", "PSG", "0", False),
        evento_espn("c2", "2026-12-09T13:00Z", "Inter", "0", "Bayern", "0", False),
        evento_espn("c3", "2026-12-07T11:00Z", "Terminado", "2", "Ya", "0", True),
    ]
}

LIGA_SEMANA = {
    "events": [
        evento_espn("l1", "2026-12-12T13:00Z", "Getafe", "0", "Real Madrid", "0", False),
        # Partido sin el Real Madrid: en LaLiga no entra.
        evento_espn("l2", "2026-12-12T13:00Z", "Sevilla", "0", "Betis", "0", False),
        # Mismo id que Champions: no se repite.
        evento_espn("c1", "2026-12-09T12:00Z", "Real Madrid", "0", "PSG", "0", False),
    ]
}

DOMINGO_PREMIER = {
    "events": [
        evento_espn("dp1", "2026-12-06T12:00Z", "Arsenal", "2", "Tottenham", "1", True),
        evento_espn("dp2", "2026-12-06T13:00Z", "Chelsea", "1", "Man City", "1", True),
    ]
}

DOMINGO_CHAMPIONS = {
    "events": [
        evento_espn("dc1", "2026-12-06T12:00Z", "Real Madrid", "3", "Milan", "0", True),
        evento_espn("dc2", "2026-12-06T12:00Z", "Aplazado", "0", "Partido", "0", False),
        evento_espn("dc3", "2026-12-06T12:00Z", "SinGoles", "", "Raro", "", True),
    ]
}


def descarga_falsa(respuestas):
    """Responde buscando fragmentos en la URL; guarda todas las llamadas."""
    llamadas = []

    def descargar(url):
        llamadas.append(url)
        for clave, respuesta in respuestas.items():
            if isinstance(clave, tuple):
                if all(parte in url for parte in clave):
                    return respuesta
            elif clave in url:
                return respuesta
        return {"events": []}, None

    descargar.llamadas = llamadas
    return descargar


def encuesta(*votos):
    return {"options": [{"text": "x", "voter_count": n} for n in votos]}


def pendiente_v2(
    id_,
    message_id,
    local,
    visitante,
    tematica="resto",
    fecha=DOMINGO_ANTERIOR,
    liga="uefa.champions",
    tipo_deporte="futbol",
    competicion="Champions League",
):
    return {
        "message_id": message_id,
        "id": id_,
        "tematica": tematica,
        "tipo_deporte": tipo_deporte,
        "liga": liga,
        "competicion": competicion,
        "semana": porra.semana_iso(fecha),
        "fecha_utc": f"{fecha.isoformat()}T12:00:00Z",
        "fecha_local": fecha.isoformat(),
        "local": local,
        "visitante": visitante,
        "opciones": porra.opciones(
            {"local": local, "visitante": visitante, "tipo_deporte": tipo_deporte}
        ),
    }


class TestPartidosDeLaSemana(unittest.TestCase):
    def test_recoge_euroliga_premier_y_resto_en_orden_dia_a_dia_en_espn(self):
        descargar = descarga_falsa(
            {
                "euroleague": (EUROLIGA_SEMANA, None),
                "/soccer/eng.1/": (PREMIER_SEMANA, None),
                "/soccer/uefa.champions/": (CHAMPIONS_SEMANA, None),
                "/soccer/esp.1/": (LIGA_SEMANA, None),
            }
        )

        partidos, avisos = porra.partidos_de_la_semana(LUNES, descargar)

        self.assertEqual(avisos, [])
        self.assertEqual(
            [(p["tematica"], p["id"]) for p in partidos],
            [
                ("euroliga", "euro-101"),
                ("euroliga", "euro-102"),
                ("premier", "espn-p1"),
                ("premier", "espn-p2"),
                ("resto", "espn-c1"),
                ("resto", "espn-c2"),
                ("resto", "espn-l1"),
            ],
        )
        # ESPN no admite rangos (HTTP 400): una petición por día, del 6 (hoy - 1)
        # al 13 de diciembre (domingo), en cada una de las 4 competiciones.
        urls_espn = [u for u in descargar.llamadas if "site.api.espn.com" in u]
        self.assertEqual(len(urls_espn), 4 * 8)
        for url in urls_espn:
            self.assertNotRegex(url, r"dates=\d{8}-")
        urls_premier = [u for u in urls_espn if "/soccer/eng.1/" in u]
        self.assertIn("dates=20261206&", urls_premier[0])
        self.assertIn("dates=20261213&", urls_premier[-1])
        self.assertEqual(partidos[0]["tipo_deporte"], "baloncesto")
        self.assertEqual(partidos[2]["tipo_deporte"], "futbol")

    def test_fallo_de_una_competicion_es_aviso_y_siguen_las_demas(self):
        descargar = descarga_falsa(
            {
                "euroleague": (None, "HTTP 503"),
                "/soccer/eng.1/": (PREMIER_SEMANA, None),
            }
        )

        partidos, avisos = porra.partidos_de_la_semana(LUNES, descargar)

        self.assertEqual([p["id"] for p in partidos], ["espn-p1", "espn-p2"])
        self.assertEqual(avisos, ["Porra (Euroliga): HTTP 503"])

    def test_descarta_suspendidos_tbd_y_acepta_real_madrid_cf(self):
        suspendido = evento_espn("s1", "2026-12-09T18:00Z", "Arsenal", "0", "Chelsea", "0", False)
        suspendido["status"]["type"]["state"] = "post"
        tbd = evento_espn("t1", "2026-12-09T20:00Z", "TBD", "0", "TBD", "0", False)
        madrid_cf = evento_espn("m1", "2026-12-12T20:00Z", "Real Madrid CF", "0", "Getafe", "0", False)
        descargar = descarga_falsa(
            {
                "euroleague": ({"data": []}, None),
                ("/soccer/eng.1/", "dates=20261209"): ({"events": [suspendido]}, None),
                ("/soccer/uefa.champions/", "dates=20261209"): ({"events": [tbd]}, None),
                ("/soccer/esp.1/", "dates=20261212"): ({"events": [madrid_cf]}, None),
            }
        )

        partidos, avisos = porra.partidos_de_la_semana(LUNES, descargar)

        self.assertEqual(avisos, [])
        self.assertEqual([p["id"] for p in partidos], ["espn-m1"])


class TestTextosYLimites(unittest.TestCase):
    def test_pregunta_y_opciones_futbol_y_baloncesto(self):
        p_euro = {
            "local": "Real Madrid",
            "visitante": "Fenerbahce",
            "competicion": "Euroliga",
            "tematica": "euroliga",
            "tipo_deporte": "baloncesto",
            "fecha": datetime.datetime(2026, 12, 8, 12, 0, tzinfo=datetime.timezone.utc),
        }
        p_premier = {
            "local": "Arsenal",
            "visitante": "Chelsea",
            "competicion": "Premier League",
            "tematica": "premier",
            "tipo_deporte": "futbol",
            "fecha": datetime.datetime(2026, 12, 12, 12, 0, tzinfo=datetime.timezone.utc),
        }

        self.assertEqual(
            porra.opciones(p_euro), ["Gana Real Madrid", "Gana Fenerbahce"]
        )
        self.assertEqual(
            porra.opciones(p_premier), ["Gana Arsenal", "Empate", "Gana Chelsea"]
        )
        self.assertTrue(porra.pregunta(p_euro).startswith("🏀 Mar "))
        self.assertIn("(Euroliga)", porra.pregunta(p_euro))
        self.assertTrue(porra.pregunta(p_premier).startswith("🏴󠁧󠁢󠁥󠁮󠁧󠁿 Sáb "))

    def test_limites_utf16_con_emojis(self):
        import telegram_texto

        largo = {
            "local": "😀" * 200,
            "visitante": "B",
            "competicion": "Euroliga",
            "tematica": "euroliga",
            "tipo_deporte": "baloncesto",
            "fecha": datetime.datetime(2026, 12, 8, 12, 0, tzinfo=datetime.timezone.utc),
        }

        self.assertLessEqual(
            telegram_texto.unidades_utf16(porra.pregunta(largo)), 300
        )
        self.assertLessEqual(
            telegram_texto.unidades_utf16(porra.opciones(largo)[0]), 100
        )

    def test_ganador_futbol_y_baloncesto(self):
        self.assertEqual(porra.ganador({"goles_local": "2", "goles_visitante": "1"}, "futbol"), 0)
        self.assertEqual(porra.ganador({"goles_local": "1", "goles_visitante": "1"}, "futbol"), 1)
        self.assertEqual(porra.ganador({"goles_local": "0", "goles_visitante": "3"}, "futbol"), 2)
        self.assertEqual(porra.ganador({"goles_local": "92", "goles_visitante": "84"}, "baloncesto"), 0)
        self.assertEqual(porra.ganador({"goles_local": "80", "goles_visitante": "85"}, "baloncesto"), 1)
        self.assertIsNone(porra.ganador({"goles_local": "80", "goles_visitante": "80"}, "baloncesto"))
        self.assertIsNone(porra.ganador({"goles_local": "", "goles_visitante": "1"}, "futbol"))

    def test_temporada_y_semana_iso(self):
        self.assertEqual(porra.temporada(datetime.date(2026, 12, 7)), "2026-27")
        self.assertEqual(porra.temporada(datetime.date(2027, 5, 30)), "2026-27")
        self.assertEqual(porra.temporada(datetime.date(2027, 7, 1)), "2027-28")
        self.assertEqual(porra.semana_iso(LUNES), "2026-W50")
        self.assertEqual(porra.rango_semana(MARTES), (LUNES, datetime.date(2026, 12, 13)))


class TestCerrarYMetricasDiferenciadas(unittest.TestCase):
    def test_conteo_diferenciado_en_las_3_tematicas_y_cache_de_descargas(self):
        estado = porra.estado_vacio()
        estado["temporada"] = "2026-27"
        estado["pendientes"] = [
            pendiente_v2(
                "euro-99", 10, "Real Madrid", "Zalgiris",
                tematica="euroliga", liga="euroliga",
                tipo_deporte="baloncesto", competicion="Euroliga",
            ),
            pendiente_v2(
                "espn-dp1", 11, "Arsenal", "Tottenham",
                tematica="premier", liga="eng.1", competicion="Premier League",
            ),
            pendiente_v2(
                "espn-dp2", 12, "Chelsea", "Man City",
                tematica="premier", liga="eng.1", competicion="Premier League",
            ),
            pendiente_v2(
                "espn-dc1", 13, "Real Madrid", "Milan",
                tematica="resto", liga="uefa.champions", competicion="Champions League",
            ),
            # Partido de hoy: debe seguir abierto.
            pendiente_v2(
                "espn-c1", 14, "Real Madrid", "PSG",
                tematica="resto", fecha=LUNES, liga="uefa.champions",
            ),
        ]
        # Euroliga: acierto (opción 0 = Gana Madrid)
        # Premier 1: acierto (0 = Gana Arsenal); Premier 2: fallo (0 en vez de 1)
        # Resto: sin votar (0 votos) -> no rompe racha ni suma fallo
        votos = {
            10: encuesta(1, 0),
            11: encuesta(1, 0, 0),
            12: encuesta(1, 0, 0),
            13: encuesta(0, 0, 0),
        }
        descargar = descarga_falsa(
            {
                "euroleague": (EUROLIGA_SEMANA, None),
                "/soccer/eng.1/": (DOMINGO_PREMIER, None),
                "/soccer/uefa.champions/": (DOMINGO_CHAMPIONS, None),
            }
        )

        cerrados, avisos = porra.cerrar_pendientes(
            estado, LUNES, lambda mid: votos[mid], descargar
        )

        self.assertEqual(avisos, [])
        self.assertEqual(len(cerrados), 4)
        self.assertEqual([p["id"] for p in estado["pendientes"]], ["espn-c1"])
        # Caché: eng.1 se pide una vez por día (sábado y domingo) aunque había
        # 2 partidos de Premier ese domingo.
        urls_premier = [u for u in descargar.llamadas if "/soccer/eng.1/" in u]
        self.assertEqual(len(urls_premier), 2)
        self.assertIn("dates=20261205&", urls_premier[0])
        self.assertIn("dates=20261206&", urls_premier[1])

        # Métricas diferenciadas por temática:
        euro = estado["acumulado"]["por_tematica"]["euroliga"]
        prem = estado["acumulado"]["por_tematica"]["premier"]
        resto = estado["acumulado"]["por_tematica"]["resto"]
        glob = estado["acumulado"]["global"]

        self.assertEqual((euro["aciertos"], euro["fallos"], euro["racha_actual"]), (1, 0, 1))
        self.assertEqual((prem["aciertos"], prem["fallos"], prem["racha_actual"], prem["mejor_racha"]), (1, 1, 0, 1))
        self.assertEqual((resto["aciertos"], resto["fallos"], resto["no_votados"]), (0, 0, 1))
        self.assertEqual((glob["aciertos"], glob["fallos"], glob["no_votados"], glob["mejor_racha"]), (2, 1, 1, 2))
        self.assertIn("euro-99", estado["cerradas_ids"])

    def test_error_transitorio_en_stopPoll_conserva_la_encuesta(self):
        estado = porra.estado_vacio()
        estado["temporada"] = "2026-27"
        estado["pendientes"] = [pendiente_v2("espn-dc1", 13, "Real Madrid", "Milan")]
        descargar = descarga_falsa({"/soccer/uefa.champions/": (DOMINGO_CHAMPIONS, None)})

        def fallo_red(_mid):
            raise telegram_envio.ErrorTelegram("Timeout al conectar con Telegram.")

        cerrados, avisos = porra.cerrar_pendientes(estado, LUNES, fallo_red, descargar)

        self.assertEqual(cerrados, [])
        self.assertEqual(len(estado["pendientes"]), 1)
        self.assertIn("Timeout", avisos[0])

    def test_error_definitivo_en_stopPoll_descarta_la_encuesta(self):
        estado = porra.estado_vacio()
        estado["temporada"] = "2026-27"
        estado["pendientes"] = [pendiente_v2("espn-dc1", 13, "Real Madrid", "Milan")]
        descargar = descarga_falsa({"/soccer/uefa.champions/": (DOMINGO_CHAMPIONS, None)})

        def ya_cerrada(_mid):
            raise telegram_envio.ErrorTelegram("HTTP 400: Bad Request: poll has already been closed")

        cerrados, avisos = porra.cerrar_pendientes(estado, LUNES, ya_cerrada, descargar)

        self.assertEqual(cerrados, [])
        self.assertEqual(estado["pendientes"], [])
        self.assertIn("espn-dc1", estado["cerradas_ids"])
        self.assertIn("already been closed", avisos[0])

    def test_marcador_ilegible_no_cierra_encuesta_ni_dice_no_votaste(self):
        estado = porra.estado_vacio()
        estado["temporada"] = "2026-27"
        estado["pendientes"] = [pendiente_v2("espn-dc3", 15, "SinGoles", "Raro")]
        descargar = descarga_falsa({"/soccer/uefa.champions/": (DOMINGO_CHAMPIONS, None)})
        cerrar = mock.Mock()

        cerrados, avisos = porra.cerrar_pendientes(estado, LUNES, cerrar, descargar)

        self.assertEqual(cerrados, [])
        cerrar.assert_not_called()
        self.assertEqual(len(estado["pendientes"]), 1)
        self.assertIn("marcador no disponible", avisos[0])

    def test_partido_aplazado_espera_7_dias_y_luego_se_descarta(self):
        estado = porra.estado_vacio()
        estado["temporada"] = "2026-27"
        estado["pendientes"] = [pendiente_v2("espn-dc2", 16, "Aplazado", "Partido")]
        descargar = descarga_falsa({"/soccer/uefa.champions/": (DOMINGO_CHAMPIONS, None)})
        cerrar = mock.Mock()

        porra.cerrar_pendientes(estado, LUNES, cerrar, descargar)
        self.assertEqual(len(estado["pendientes"]), 1)

        tarde = DOMINGO_ANTERIOR + datetime.timedelta(days=porra.DIAS_MAXIMOS_PENDIENTE + 1)
        _, avisos = porra.cerrar_pendientes(estado, tarde, cerrar, descargar)
        self.assertEqual(estado["pendientes"], [])
        self.assertIn("se descarta Aplazado – Partido", avisos[0])
        cerrar.assert_not_called()

    def test_nueva_temporada_reinicia_acumulado_de_las_3_tematicas(self):
        estado = porra.estado_vacio()
        estado["temporada"] = "2025-26"
        estado["acumulado"]["global"]["aciertos"] = 20
        estado["acumulado"]["por_tematica"]["euroliga"]["aciertos"] = 8
        estado["cerradas_ids"] = ["euro-101", "espn-1"]

        porra.cerrar_pendientes(estado, LUNES, mock.Mock(), descarga_falsa({}))

        self.assertEqual(estado["temporada"], "2026-27")
        self.assertEqual(estado["acumulado"]["global"]["aciertos"], 0)
        self.assertEqual(estado["acumulado"]["por_tematica"]["euroliga"]["aciertos"], 0)
        self.assertEqual(estado["cerradas_ids"], [])

    def test_partido_aplazado_jugado_dias_despues_se_cierra_y_puntua(self):
        estado = porra.estado_vacio()
        estado["temporada"] = "2026-27"
        estado["pendientes"] = [
            pendiente_v2("espn-apl", 20, "Real Madrid", "Valencia", fecha=DOMINGO_ANTERIOR, liga="esp.1")
        ]
        miercoles = datetime.date(2026, 12, 9)
        jugado_martes = {
            "events": [
                evento_espn("apl", "2026-12-08T20:00Z", "Real Madrid", "2", "Valencia", "1", True)
            ]
        }
        descargar = descarga_falsa({("/soccer/esp.1/", "dates=20261208"): (jugado_martes, None)})

        cerrados, avisos = porra.cerrar_pendientes(
            estado, miercoles, lambda _mid: encuesta(1, 0, 0), descargar
        )

        self.assertEqual(avisos, [])
        self.assertEqual(len(cerrados), 1)
        self.assertEqual(cerrados[0]["estado"], "acierto")
        self.assertEqual(estado["pendientes"], [])


class TestFormatosYBalance(unittest.TestCase):
    def test_balance_semanal_muestra_las_3_tematicas_por_separado(self):
        estado = porra.estado_vacio()
        estado["temporada"] = "2026-27"
        estado["acumulado"]["por_tematica"]["euroliga"].update(
            aciertos=4, fallos=1, racha_actual=3, mejor_racha=3
        )
        estado["acumulado"]["por_tematica"]["premier"].update(
            aciertos=6, fallos=4, no_votados=1, racha_actual=1, mejor_racha=2
        )
        estado["acumulado"]["por_tematica"]["resto"].update(
            aciertos=5, fallos=5, racha_actual=0, mejor_racha=4
        )
        estado["acumulado"]["global"].update(
            aciertos=15, fallos=10, no_votados=1, racha_actual=2, mejor_racha=5
        )
        semana = {
            "semana": "2026-W49",
            "resultados": [
                {"tematica": "euroliga", "estado": "acierto"},
                {"tematica": "premier", "estado": "acierto"},
                {"tematica": "premier", "estado": "fallo"},
                {"tematica": "resto", "estado": "no_votado"},
            ],
        }

        texto = porra.formatear_balance_semanal(semana, estado)

        self.assertIn("Balance de la Porra · Semana 49", texto)
        self.assertIn("🏀 <b>Euroliga:</b> 1 ✅ · 0 ❌ (100 %)", texto)
        self.assertIn("🏴󠁧󠁢󠁥󠁮󠁧󠁿 <b>Premier League:</b> 1 ✅ · 1 ❌ (50 %)", texto)
        self.assertIn("⚽ <b>Resto:</b> 0 ✅ · 0 ❌ (-) · 1 sin votar", texto)
        self.assertIn("Acumulado temporada 2026-27", texto)
        self.assertIn("🏀 <b>Euroliga:</b> 4 ✅ · 1 ❌ (80 %) · 🔥 racha 3 (mejor 3)", texto)
        self.assertIn("<b>Total temporada:</b> 15 ✅ · 10 ❌ (60 %) · 1 sin votar", texto)

    def test_cabecera_apertura_cuenta_por_tematica(self):
        partidos = [
            {"tematica": "euroliga"},
            {"tematica": "premier"},
            {"tematica": "premier"},
            {"tematica": "resto"},
        ]

        texto = porra.formatear_cabecera_apertura(partidos, LUNES)

        self.assertIn("Semana 50 (7–13 dic)", texto)
        self.assertIn("🏀 Euroliga (Real Madrid): 1 partido", texto)
        self.assertIn("🏴󠁧󠁢󠁥󠁮󠁧󠁿 Premier League: 2 partidos", texto)
        self.assertIn("⚽ Resto: 1 partido", texto)


class TestMigracionYPersistencia(unittest.TestCase):
    def test_migra_v1_a_v2_conservando_acumulado_y_pendientes(self):
        v1 = {
            "version": 1,
            "temporada": "2026-27",
            "aciertos": 7,
            "jugadas": 10,
            "pendientes": [
                {
                    "message_id": 42,
                    "id": "dc1",
                    "liga": "uefa.champions",
                    "competicion": "Champions League",
                    "fecha": "2026-12-06",
                    "local": "Real Madrid",
                    "visitante": "Milan",
                }
            ],
        }
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "porra.json")
            with open(ruta, "w", encoding="utf-8") as archivo:
                json.dump(v1, archivo)

            estado, aviso = porra.cargar(ruta)

        self.assertIsNone(aviso)
        self.assertEqual(estado["version"], 2)
        self.assertEqual(estado["acumulado"]["global"]["aciertos"], 7)
        self.assertEqual(estado["acumulado"]["global"]["fallos"], 3)
        self.assertEqual(estado["acumulado"]["por_tematica"]["resto"]["aciertos"], 7)
        self.assertEqual(estado["acumulado"]["por_tematica"]["resto"]["fallos"], 3)
        self.assertEqual(estado["acumulado"]["por_tematica"]["euroliga"]["aciertos"], 0)
        self.assertEqual(estado["acumulado"]["por_tematica"]["premier"]["aciertos"], 0)
        self.assertEqual(estado["pendientes"][0]["tematica"], "resto")
        self.assertEqual(estado["pendientes"][0]["fecha_local"], "2026-12-06")

    def test_archivo_corrupto_crea_respaldo_y_empieza_de_cero(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "porra.json")
            with open(ruta, "w", encoding="utf-8") as archivo:
                archivo.write("{roto")

            estado, aviso = porra.cargar(ruta)
            archivos = os.listdir(carpeta)

        self.assertEqual(estado, porra.estado_vacio())
        self.assertIn("se empieza de cero", aviso)
        self.assertTrue(any(nombre.startswith("porra.corrupto-") for nombre in archivos))

    def test_abrir_encuestas_no_repite_pendientes_ni_cerradas(self):
        estado = porra.estado_vacio()
        estado["pendientes"].append(pendiente_v2("euro-101", 1, "Real Madrid", "Fenerbahce", tematica="euroliga", tipo_deporte="baloncesto"))
        estado["cerradas_ids"].append("espn-p1")
        partidos = [
            {
                "id": "euro-101", "local": "Real Madrid", "visitante": "Fenerbahce",
                "liga": "euroliga", "competicion": "Euroliga", "tematica": "euroliga",
                "tipo_deporte": "baloncesto",
                "fecha": datetime.datetime(2026, 12, 8, 12, tzinfo=datetime.timezone.utc),
            },
            {
                "id": "espn-p1", "local": "Arsenal", "visitante": "Chelsea",
                "liga": "eng.1", "competicion": "Premier League", "tematica": "premier",
                "tipo_deporte": "futbol",
                "fecha": datetime.datetime(2026, 12, 12, 12, tzinfo=datetime.timezone.utc),
            },
            {
                "id": "espn-p2", "local": "Liverpool", "visitante": "Everton",
                "liga": "eng.1", "competicion": "Premier League", "tematica": "premier",
                "tipo_deporte": "futbol",
                "fecha": datetime.datetime(2026, 12, 13, 12, tzinfo=datetime.timezone.utc),
            },
        ]
        enviadas = []

        avisos = porra.abrir_encuestas(
            estado, partidos, lambda p, o: (enviadas.append((p, o)) or {"message_id": 77}), LUNES
        )

        self.assertEqual(avisos, [])
        self.assertEqual(len(enviadas), 1)
        self.assertIn("Liverpool", enviadas[0][0])


class TestTelegramEncuestas(unittest.TestCase):
    CREDENCIALES = {"TELEGRAM_BOT_TOKEN": "token-de-prueba", "TELEGRAM_CHAT_ID": "1"}

    def test_enviar_y_cerrar_encuesta(self):
        with mock.patch("telegram_envio._peticion", return_value={"message_id": 5}) as peticion:
            mensaje = telegram_envio.enviar_encuesta("¿Quién gana?", ["A", "B"], self.CREDENCIALES)
        self.assertEqual(mensaje, {"message_id": 5})
        self.assertEqual(peticion.call_args.args[0], "sendPoll")

        with mock.patch("telegram_envio._peticion", return_value=encuesta(1, 0)) as peticion:
            telegram_envio.cerrar_encuesta(7, self.CREDENCIALES)
        self.assertEqual(peticion.call_args.args[:2], ("stopPoll", {"message_id": 7}))

    def test_encuesta_invalida_incluyendo_utf16(self):
        for pregunta, opciones in (
            ("", ["A", "B"]),
            ("x" * 301, ["A", "B"]),
            # 151 emojis fuera del BMP = 302 unidades UTF-16 > 300.
            ("😀" * 151, ["A", "B"]),
            ("ok", ["A"]),
            ("ok", ["A", "😀" * 51]),
        ):
            with self.subTest(pregunta=pregunta[:5], opciones=len(opciones)):
                with self.assertRaises(telegram_envio.ErrorTelegram):
                    telegram_envio.enviar_encuesta(pregunta, opciones, self.CREDENCIALES)


class TestEjecutarPorraSemanal(unittest.TestCase):
    def _argumentos(self, ruta, telegram, no_guardar=False, forzar=False):
        return SimpleNamespace(
            porra_archivo=ruta,
            telegram=telegram,
            no_guardar=no_guardar,
            porra_forzar_apertura=forzar,
        )

    def _descargar_semana(self):
        return descarga_falsa(
            {
                "euroleague": (EUROLIGA_SEMANA, None),
                ("/soccer/eng.1/", "dates=20261212"): (PREMIER_SEMANA, None),
                ("/soccer/eng.1/", "dates=20261206"): (DOMINGO_PREMIER, None),
                ("/soccer/uefa.champions/", "dates=20261209"): (CHAMPIONS_SEMANA, None),
                ("/soccer/uefa.champions/", "dates=20261206"): (DOMINGO_CHAMPIONS, None),
                ("/soccer/esp.1/", "dates=20261212"): (LIGA_SEMANA, None),
            }
        )

    def test_lunes_cierra_domingo_envia_balance_y_abre_las_3_tematicas(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "porra.json")
            estado = porra.estado_vacio()
            estado["temporada"] = "2026-27"
            estado["ultima_semana_abierta"] = "2026-W49"
            estado["semana_actual"] = {
                "semana": "2026-W49",
                "inicio": "2026-11-30",
                "fin": "2026-12-06",
                "resultados": [],
            }
            estado["pendientes"] = [
                pendiente_v2(
                    "euro-99", 10, "Real Madrid", "Zalgiris",
                    tematica="euroliga", liga="euroliga",
                    tipo_deporte="baloncesto", competicion="Euroliga",
                ),
                pendiente_v2(
                    "espn-dp1", 11, "Arsenal", "Tottenham",
                    tematica="premier", liga="eng.1", competicion="Premier League",
                ),
            ]
            porra.guardar(estado, ruta)

            votos = {10: encuesta(1, 0), 11: encuesta(0, 1, 0)}
            contador = iter(range(100, 200))

            with redirect_stdout(io.StringIO()), mock.patch(
                "noticias.time.sleep"
            ), mock.patch(
                "noticias.telegram_envio.cerrar_encuesta",
                side_effect=lambda mid, _c: votos[mid],
            ), mock.patch(
                "noticias.telegram_envio.enviar_mensaje"
            ) as enviar_mensaje, mock.patch(
                "noticias.telegram_envio.enviar_encuesta",
                side_effect=lambda _p, _o, _c: {"message_id": next(contador)},
            ) as enviar_encuesta:
                ok = noticias.ejecutar_porra(
                    self._argumentos(ruta, telegram=True),
                    {"x": 1},
                    LUNES,
                    self._descargar_semana(),
                )
            guardado, _ = porra.cargar(ruta)

        self.assertTrue(ok)
        # 2 mensajes de texto: Balance Semanal W49 + Cabecera apertura W50.
        self.assertEqual(enviar_mensaje.call_count, 2)
        balance = enviar_mensaje.call_args_list[0].args[0]
        cabecera = enviar_mensaje.call_args_list[1].args[0]
        self.assertIn("Balance de la Porra · Semana 49", balance)
        self.assertIn("🏀 <b>Euroliga:</b> 1 ✅ · 0 ❌ (100 %)", balance)
        self.assertIn("🏴󠁧󠁢󠁥󠁮󠁧󠁿 <b>Premier League:</b> 0 ✅ · 1 ❌ (0 %)", balance)
        self.assertIn("Porra semanal · Semana 50", cabecera)

        # 7 encuestas abiertas: 2 Euroliga + 2 Premier + 3 Resto (c1, c2, l1).
        self.assertEqual(enviar_encuesta.call_count, 7)
        self.assertEqual(guardado["ultima_semana_abierta"], "2026-W50")
        self.assertEqual(len(guardado["pendientes"]), 7)
        self.assertEqual(guardado["semana_actual"]["semana"], "2026-W50")
        self.assertEqual(guardado["semana_actual"]["resultados"], [])

    def test_martes_con_semana_abierta_solo_cierra_y_no_reabre(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "porra.json")
            estado = porra.estado_vacio()
            estado["temporada"] = "2026-27"
            estado["ultima_semana_abierta"] = "2026-W50"
            estado["semana_actual"] = {
                "semana": "2026-W50",
                "inicio": "2026-12-07",
                "fin": "2026-12-13",
                "resultados": [],
            }
            estado["pendientes"] = [
                pendiente_v2("espn-dc1", 13, "Real Madrid", "Milan", fecha=LUNES)
            ]
            porra.guardar(estado, ruta)

            descargar = descarga_falsa(
                {
                    "/soccer/uefa.champions/": (
                        {
                            "events": [
                                evento_espn(
                                    "dc1", "2026-12-07T12:00Z", "Real Madrid", "2", "Milan", "0", True
                                )
                            ]
                        },
                        None,
                    )
                }
            )
            with redirect_stdout(io.StringIO()), mock.patch(
                "noticias.telegram_envio.cerrar_encuesta",
                return_value=encuesta(1, 0, 0),
            ), mock.patch(
                "noticias.telegram_envio.enviar_mensaje"
            ) as enviar_mensaje, mock.patch(
                "noticias.telegram_envio.enviar_encuesta"
            ) as enviar_encuesta:
                ok = noticias.ejecutar_porra(
                    self._argumentos(ruta, telegram=True),
                    {"x": 1},
                    MARTES,
                    descargar,
                )

        self.assertTrue(ok)
        enviar_encuesta.assert_not_called()
        enviar_mensaje.assert_called_once()
        self.assertIn("Resultados de ayer", enviar_mensaje.call_args.args[0])

    def test_rescate_martes_si_lunes_fallo_una_liga_sin_duplicar(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "porra.json")
            contador = iter(range(100, 200))

            # El lunes falla Premier League -> abre Euroliga y Resto, pero no
            # marca W50 como completa.
            descargar_lunes = descarga_falsa(
                {
                    "euroleague": (EUROLIGA_SEMANA, None),
                    "/soccer/eng.1/": (None, "HTTP 500"),
                    "/soccer/uefa.champions/": (CHAMPIONS_SEMANA, None),
                    "/soccer/esp.1/": (LIGA_SEMANA, None),
                }
            )
            with redirect_stdout(io.StringIO()), mock.patch(
                "noticias.time.sleep"
            ), mock.patch(
                "noticias.telegram_envio.enviar_mensaje"
            ), mock.patch(
                "noticias.telegram_envio.enviar_encuesta",
                side_effect=lambda _p, _o, _c: {"message_id": next(contador)},
            ) as enviar_lunes:
                noticias.ejecutar_porra(
                    self._argumentos(ruta, telegram=True), {"x": 1}, LUNES, descargar_lunes
                )
            tras_lunes, _ = porra.cargar(ruta)
            self.assertEqual(enviar_lunes.call_count, 5)  # 2 Euro + 3 Resto
            self.assertIsNone(tras_lunes["ultima_semana_abierta"])

            # El martes Premier ya funciona: rescata solo los 2 de Premier.
            descargar_martes = descarga_falsa(
                {
                    "euroleague": (EUROLIGA_SEMANA, None),
                    "/soccer/eng.1/": (PREMIER_SEMANA, None),
                    "/soccer/uefa.champions/": (CHAMPIONS_SEMANA, None),
                    "/soccer/esp.1/": (LIGA_SEMANA, None),
                }
            )
            with redirect_stdout(io.StringIO()), mock.patch(
                "noticias.time.sleep"
            ), mock.patch(
                "noticias.telegram_envio.enviar_mensaje"
            ), mock.patch(
                "noticias.telegram_envio.enviar_encuesta",
                side_effect=lambda _p, _o, _c: {"message_id": next(contador)},
            ) as enviar_martes:
                noticias.ejecutar_porra(
                    self._argumentos(ruta, telegram=True),
                    {"x": 1},
                    MARTES,
                    descargar_martes,
                )
            tras_martes, _ = porra.cargar(ruta)

        self.assertEqual(enviar_martes.call_count, 2)  # Solo p1 y p2
        self.assertEqual(tras_martes["ultima_semana_abierta"], "2026-W50")
        self.assertEqual(len(tras_martes["pendientes"]), 7)

    def test_simulacion_y_no_guardar_no_tocan_telegram_ni_disco(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "porra.json")
            salida = io.StringIO()
            with redirect_stdout(salida), mock.patch(
                "noticias.telegram_envio._peticion"
            ) as peticion:
                ok = noticias.ejecutar_porra(
                    self._argumentos(ruta, telegram=False),
                    None,
                    LUNES,
                    self._descargar_semana(),
                )
            self.assertTrue(ok)
            self.assertFalse(os.path.exists(ruta))
            peticion.assert_not_called()
            texto = salida.getvalue()
            self.assertIn("Porra semanal (simulación", texto)
            self.assertIn("🏀 Euroliga (2):", texto)
            self.assertIn("🏴󠁧󠁢󠁥󠁮󠁧󠁿 Premier League (2):", texto)
            self.assertIn("⚽ Resto (3):", texto)


if __name__ == "__main__":
    unittest.main()
