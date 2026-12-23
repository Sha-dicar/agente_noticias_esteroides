"""Auditoría de la porra: casos normales y límite (sin red ni Telegram).

Las fechas salen del calendario real: el lunes 7 de diciembre de 2026 empieza
la semana ISO 2026-W50 y el domingo 6 pertenece a la 2026-W49.
"""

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
import telegram_texto


DOMINGO = datetime.date(2026, 12, 6)
LUNES = datetime.date(2026, 12, 7)
MARTES = datetime.date(2026, 12, 8)


def evento(id_, fecha, local, goles_local, visitante, goles_visitante,
           terminado=True, state=None):
    """Un partido con la forma de ESPN."""
    tipo = {"completed": terminado}
    if state:
        tipo["state"] = state
    return {
        "id": id_,
        "date": fecha,
        "status": {"type": tipo},
        "competitions": [
            {
                "competitors": [
                    {"homeAway": "home", "score": goles_local,
                     "team": {"displayName": local}},
                    {"homeAway": "away", "score": goles_visitante,
                     "team": {"displayName": visitante}},
                ]
            }
        ],
    }


def descarga(por_fragmentos=None):
    """Descarga falsa: responde si TODOS los fragmentos están en la URL."""
    por_fragmentos = por_fragmentos or {}
    urls = []

    def descargar(url):
        urls.append(url)
        for fragmentos, respuesta in por_fragmentos.items():
            if all(fragmento in url for fragmento in fragmentos):
                return respuesta
        return {"events": [], "data": []}, None

    descargar.urls = urls
    return descargar


def votos(*cantidades):
    return {"options": [{"text": "x", "voter_count": n} for n in cantidades]}


def pendiente(id_="espn-1", message_id=10, fecha=DOMINGO, local="Arsenal",
              visitante="Chelsea", liga="eng.1", tematica="premier"):
    return {
        "message_id": message_id,
        "id": id_,
        "tematica": tematica,
        "tipo_deporte": "futbol",
        "liga": liga,
        "competicion": "Premier League",
        "semana": porra.semana_iso(fecha),
        "fecha_utc": f"{fecha.isoformat()}T12:00:00Z",
        "fecha_local": fecha.isoformat(),
        "local": local,
        "visitante": visitante,
        "opciones": [f"Gana {local}", "Empate", f"Gana {visitante}"],
    }


def partido_nuevo(id_="espn-9", local="Arsenal", visitante="Chelsea"):
    """Un partido ya preparado para abrir su encuesta."""
    return {
        "id": id_, "local": local, "visitante": visitante, "liga": "eng.1",
        "competicion": "Premier League", "tematica": "premier",
        "tipo_deporte": "futbol",
        "fecha": datetime.datetime(2026, 12, 9, 12, tzinfo=datetime.timezone.utc),
    }


def estado_con(*pendientes):
    estado = porra.estado_vacio()
    estado["temporada"] = "2026-27"
    estado["pendientes"] = list(pendientes)
    return estado


def cerrar_uno(goles_local, goles_visitante, respuesta_telegram, estado=None,
               local="Arsenal", visitante="Chelsea"):
    """Cierra el lunes un partido del domingo y devuelve (estado, cerrados, avisos)."""
    estado = estado or estado_con()
    estado["pendientes"] = [pendiente(local=local, visitante=visitante)]
    datos = {"events": [evento("1", "2026-12-06T12:00Z", local, goles_local,
                               visitante, goles_visitante)]}
    cerrados, avisos = porra.cerrar_pendientes(
        estado, LUNES, lambda _id: respuesta_telegram,
        descarga({("eng.1", "20261206"): (datos, None)}),
    )
    return estado, cerrados, avisos


class TestCargarYGuardar(unittest.TestCase):
    def _cargar(self, contenido):
        """Escribe `contenido` en una carpeta temporal y lo carga."""
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "porra.json")
            with open(ruta, "w", encoding="utf-8") as archivo:
                json.dump(contenido, archivo)
            estado, aviso = porra.cargar(ruta)
            return estado, aviso, os.listdir(carpeta)

    def test_sin_archivo_empieza_de_cero_sin_aviso(self):
        # La primera ejecución es normal, no un problema que avisar.
        with tempfile.TemporaryDirectory() as carpeta:
            estado, aviso = porra.cargar(os.path.join(carpeta, "no_existe.json"))
        self.assertEqual(estado, porra.estado_vacio())
        self.assertIsNone(aviso)

    def test_json_valido_con_otra_forma_guarda_copia(self):
        # JSON correcto pero que no es una porra: no se debe perder sin rastro.
        for contenido in ([], {"version": 2}, {"pendientes": None}, "hola"):
            with self.subTest(contenido=contenido):
                estado, aviso, archivos = self._cargar(contenido)
                self.assertEqual(estado, porra.estado_vacio())
                self.assertIn("no tiene el formato esperado", aviso)
                self.assertTrue(archivos[0].startswith("porra.corrupto-"))

    def test_sanea_contadores_y_pendientes_raros(self):
        estado, aviso, _ = self._cargar({
            "version": 2,
            "temporada": "2026-27",
            "acumulado": {
                "global": {"aciertos": -3, "fallos": "2", "no_votados": True,
                           "racha_actual": 4, "mejor_racha": 1},
                "por_tematica": {"premier": None},
            },
            "semana_actual": {"semana": "2026-W50", "resultados": [None, {"estado": "fallo"}]},
            "cerradas_ids": ["espn-1", None, 7],
            "pendientes": [None, "texto", {"id": ""},
                           {"id": 5, "liga": "eng.1", "tematica": "inventada"}],
        })
        self.assertIsNone(aviso)
        total = estado["acumulado"]["global"]
        self.assertEqual((total["aciertos"], total["fallos"], total["no_votados"]), (0, 0, 0))
        # La mejor racha nunca puede ser menor que la actual.
        self.assertEqual(total["mejor_racha"], 4)
        self.assertEqual(estado["semana_actual"]["resultados"], [{"estado": "fallo"}])
        self.assertEqual(estado["cerradas_ids"], ["espn-1", "7"])
        self.assertEqual([p["id"] for p in estado["pendientes"]], ["5"])
        self.assertEqual(estado["pendientes"][0]["tematica"], "resto")

    def test_migracion_v1_deduce_la_tematica_por_la_liga(self):
        estado, _, _ = self._cargar({
            "aciertos": 5, "jugadas": 3,
            "pendientes": [{"id": "a", "liga": "euroliga", "local": "X", "visitante": "Y"},
                           {"id": "b", "liga": "eng.1", "local": "X", "visitante": "Y"}],
        })
        self.assertEqual([p["tematica"] for p in estado["pendientes"]], ["euroliga", "premier"])
        self.assertEqual([len(p["opciones"]) for p in estado["pendientes"]], [2, 3])
        # Más aciertos que jugadas es imposible: los fallos no salen negativos.
        self.assertEqual(estado["acumulado"]["global"]["fallos"], 0)

    def test_guardar_y_cargar_devuelve_lo_mismo(self):
        estado = estado_con(pendiente(local="Atlético ⚽", visitante="Málaga"))
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "nueva", "porra.json")
            self.assertTrue(porra.guardar(estado, ruta))
            leido, aviso = porra.cargar(ruta)
        self.assertIsNone(aviso)
        self.assertEqual(leido, estado)

    def test_si_falla_el_guardado_queda_el_original_y_ningun_temporal(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "porra.json")
            original = estado_con(pendiente())
            porra.guardar(original, ruta)
            with redirect_stdout(io.StringIO()) as salida, mock.patch(
                "porra.os.replace", side_effect=OSError("disco lleno")
            ):
                self.assertFalse(porra.guardar(porra.estado_vacio(), ruta))
            self.assertEqual(os.listdir(carpeta), ["porra.json"])
            self.assertEqual(porra.cargar(ruta)[0], original)
        self.assertIn("disco lleno", salida.getvalue())


class TestCalendario(unittest.TestCase):
    def test_semana_que_cruza_el_anio(self):
        # El 1 de enero de 2027 sigue en la última semana de 2026.
        nochevieja = datetime.date(2026, 12, 31)
        anio_nuevo = datetime.date(2027, 1, 1)
        self.assertEqual(porra.semana_iso(nochevieja), "2026-W53")
        self.assertEqual(porra.semana_iso(anio_nuevo), "2026-W53")
        self.assertEqual(porra.semana_iso(datetime.date(2027, 1, 4)), "2027-W01")
        self.assertEqual(porra.temporada(nochevieja), porra.temporada(anio_nuevo))
        # Si ya se abrió el lunes 28, el 1 de enero no se vuelve a abrir.
        estado = {"ultima_semana_abierta": "2026-W53"}
        self.assertFalse(porra.debe_abrir_semana(estado, anio_nuevo))
        self.assertTrue(porra.debe_abrir_semana(estado, anio_nuevo, forzar=True))

    def test_cabecera_de_la_semana_que_cruza_el_anio(self):
        cabecera = porra.formatear_cabecera_apertura([partido_nuevo()], datetime.date(2027, 1, 1))
        self.assertIn("Semana 53 (28 dic–3 ene)", cabecera)
        self.assertIn("Premier League: 1 partido", cabecera)
        self.assertIsNone(porra.formatear_cabecera_apertura([], LUNES))

    def test_se_pide_cada_dia_una_vez_en_29_de_febrero_y_cambio_de_hora(self):
        # El lunes 28-feb-2028 abre una semana bisiesta; el domingo 25-oct-2026
        # tiene 25 horas. En ambos casos: 8 días seguidos (domingo a domingo).
        for lunes, dia_clave in ((datetime.date(2028, 2, 28), "20280229"),
                                 (datetime.date(2026, 10, 19), "20261025")):
            with self.subTest(lunes=lunes):
                descargar = descarga()
                porra.partidos_de_la_semana(lunes, descargar)
                premier = [u for u in descargar.urls if "/eng.1/" in u]
                self.assertEqual(len(premier), 8)
                self.assertEqual(len(set(premier)), 8)
                self.assertEqual(sum(dia_clave in u for u in premier), 1)


class TestApertura(unittest.TestCase):
    def test_no_entran_partidos_empezados_ni_suspendidos(self):
        eventos = {"events": [
            evento("1", "2026-12-08T12:00Z", "A", "0", "B", "0", False, "pre"),
            evento("2", "2026-12-08T12:00Z", "C", "1", "D", "0", False, "in"),
            evento("3", "2026-12-08T12:00Z", "E", "0", "F", "0", False, "post"),
        ]}
        partidos, avisos = porra.partidos_de_la_semana(
            LUNES, descarga({("eng.1", "20261208"): (eventos, None)})
        )
        self.assertEqual([p["id"] for p in partidos], ["espn-1"])
        self.assertEqual(avisos, [])

    def test_no_abre_un_partido_de_euroliga_que_ya_ha_empezado(self):
        # MEMORY.md: se abren los programados "excluyendo empezados". La API de
        # la Euroliga solo dice played=False, también durante el partido, así
        # que hay que mirar la hora. Pasa al lanzar la porra a mano de noche.
        ahora = datetime.datetime.now(datetime.timezone.utc)
        empezado = ahora - datetime.timedelta(hours=1)
        datos = {"data": [{
            "gameCode": 1, "played": False,
            "utcDate": empezado.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "local": {"club": {"abbreviatedName": "Real Madrid"}, "score": 40},
            "road": {"club": {"abbreviatedName": "Efes"}, "score": 38},
        }]}
        partidos, _ = porra.partidos_de_la_semana(
            ahora.astimezone().date(), descarga({("euroleague",): (datos, None)})
        )
        self.assertEqual(partidos, [])

    def test_un_envio_fallido_no_impide_los_demas_ni_se_registra(self):
        # Si se registrara, el rescate del día siguiente no lo reintentaría.
        estado = estado_con()
        enviar = mock.Mock(side_effect=[
            telegram_envio.ErrorTelegram("HTTP 500"), {}, {"message_id": 3},
        ])
        avisos = porra.abrir_encuestas(
            estado, [partido_nuevo("espn-1"), partido_nuevo("espn-2"), partido_nuevo("espn-3")],
            enviar, LUNES,
        )
        self.assertEqual(len(avisos), 2)
        self.assertEqual([p["id"] for p in estado["pendientes"]], ["espn-3"])

    def test_mismo_partido_repetido_en_la_lista_abre_una_sola_encuesta(self):
        enviar = mock.Mock(return_value={"message_id": 1})
        porra.abrir_encuestas(estado_con(), [partido_nuevo(), partido_nuevo()], enviar, LUNES)
        enviar.assert_called_once()

    def test_la_encuesta_es_texto_plano_sin_entidades_html(self):
        # sendPoll no interpreta HTML: "&amp;" se vería tal cual en el móvil.
        partido = partido_nuevo(local="Brighton & Hove")
        self.assertIn("Brighton & Hove", porra.pregunta(partido))
        self.assertEqual(porra.opciones(partido)[0], "Gana Brighton & Hove")


class TestCierre(unittest.TestCase):
    def test_empate_y_victoria_se_puntuan(self):
        for goles, voto, esperado in ((("1", "1"), (0, 1, 0), "acierto"),
                                      (("2", "1"), (0, 1, 0), "fallo"),
                                      (("0", "3"), (0, 0, 1), "acierto")):
            with self.subTest(goles=goles, voto=voto):
                _, cerrados, avisos = cerrar_uno(*goles, votos(*voto))
                self.assertEqual(cerrados[0]["estado"], esperado)
                self.assertEqual(avisos, [])

    def test_sin_votos_no_es_fallo_ni_rompe_la_racha(self):
        for respuesta in (votos(0, 0, 0), {"options": []}, {}, None):
            with self.subTest(respuesta=respuesta):
                estado = estado_con()
                estado["acumulado"]["global"].update(racha_actual=3, mejor_racha=3)
                estado, cerrados, _ = cerrar_uno("1", "0", respuesta, estado)
                total = estado["acumulado"]["global"]
                self.assertEqual(cerrados[0]["estado"], "no_votado")
                self.assertIn("no votaste", cerrados[0]["linea"])
                self.assertEqual((total["fallos"], total["no_votados"]), (0, 1))
                self.assertEqual(total["racha_actual"], 3)

    def test_un_fallo_corta_la_racha_pero_conserva_la_mejor(self):
        estado = estado_con()
        for voto in (votos(1, 0, 0), votos(1, 0, 0), votos(0, 0, 1), votos(1, 0, 0)):
            cerrar_uno("1", "0", voto, estado)
        total = estado["acumulado"]["global"]
        self.assertEqual((total["aciertos"], total["fallos"]), (3, 1))
        self.assertEqual((total["racha_actual"], total["mejor_racha"]), (1, 2))

    def test_cerrar_dos_veces_no_puntua_doble(self):
        estado, _, _ = cerrar_uno("1", "0", votos(1, 0, 0))
        cerrar = mock.Mock()
        cerrados, avisos = porra.cerrar_pendientes(estado, LUNES, cerrar, descarga())
        self.assertEqual((cerrados, avisos), ([], []))
        self.assertEqual(estado["acumulado"]["global"]["aciertos"], 1)
        cerrar.assert_not_called()

    def test_partido_suspendido_espera_sin_cerrar_la_encuesta(self):
        # ESPN: state "post" con completed=False. El 1-0 no es un resultado.
        estado = estado_con(pendiente())
        datos = {"events": [evento("1", "2026-12-06T12:00Z", "Arsenal", "1", "Chelsea", "0",
                                   False, "post")]}
        cerrar = mock.Mock()
        cerrados, _ = porra.cerrar_pendientes(
            estado, LUNES, cerrar, descarga({("eng.1", "20261206"): (datos, None)})
        )
        self.assertEqual(cerrados, [])
        self.assertEqual(len(estado["pendientes"]), 1)
        cerrar.assert_not_called()

    def test_aplazado_que_sale_en_las_dos_fechas_usa_el_terminado(self):
        # Sin jugar en su fecha original y terminado en la nueva.
        sin_jugar = evento("1", "2026-12-06T12:00Z", "Arsenal", "0", "Chelsea", "0", False, "post")
        jugado = evento("1", "2026-12-07T12:00Z", "Arsenal", "2", "Chelsea", "1")
        partidos, error = porra._partidos_espn(
            "eng.1", [datetime.date(2026, 12, 6), datetime.date(2026, 12, 7)],
            descarga({("eng.1", "20261206"): ({"events": [sin_jugar]}, None),
                      ("eng.1", "20261207"): ({"events": [jugado]}, None)}))
        self.assertIsNone(error)
        self.assertEqual([(p["terminado"], p["goles_local"]) for p in partidos], [(True, "2")])

    def test_aplazado_se_cierra_aunque_un_dia_no_se_ejecutara_la_porra(self):
        # Domingo -> se juega el martes 8. Falla la ejecución del miércoles y
        # la siguiente es el jueves 10. MEMORY.md promete conservar y
        # reintentar hasta 7 días: el resultado del día 8 debe encontrarse.
        estado = estado_con(pendiente())
        datos = {"events": [evento("1", "2026-12-08T20:00Z", "Arsenal", "2", "Chelsea", "1")]}
        cerrados, _ = porra.cerrar_pendientes(
            estado, datetime.date(2026, 12, 10), lambda _id: votos(1, 0, 0),
            descarga({("eng.1", "20261208"): (datos, None)}),
        )
        self.assertEqual([c["estado"] for c in cerrados], ["acierto"])

    def test_pendiente_sin_fecha_se_descarta_y_el_resto_sigue(self):
        malo = pendiente("espn-malo")
        malo["fecha_local"] = "ayer"
        datos = {"events": [evento("1", "2026-12-06T12:00Z", "Arsenal", "1", "Chelsea", "0")]}
        estado = estado_con(malo, pendiente())
        cerrados, avisos = porra.cerrar_pendientes(
            estado, LUNES, lambda _id: votos(1, 0, 0),
            descarga({("eng.1", "20261206"): (datos, None)}),
        )
        self.assertEqual([c["id"] for c in cerrados], ["espn-1"])
        self.assertIn("sin fecha válida", avisos[0])

    def test_errores_de_telegram_definitivos_y_transitorios(self):
        # Textos reales de la Bot API: solo los definitivos descartan el voto.
        casos = (
            ("HTTP 400: Bad Request: poll has already been closed", 0),
            ("HTTP 400: Bad Request: message with poll to stop not found", 0),
            ("Timeout al conectar con Telegram.", 1),
            ("HTTP 502: no se pudo leer la descripción de Telegram.", 1),
        )
        datos = {"events": [evento("1", "2026-12-06T12:00Z", "Arsenal", "1", "Chelsea", "0")]}
        for texto, quedan in casos:
            with self.subTest(texto=texto):
                estado = estado_con(pendiente())
                cerrados, avisos = porra.cerrar_pendientes(
                    estado, LUNES,
                    mock.Mock(side_effect=telegram_envio.ErrorTelegram(texto)),
                    descarga({("eng.1", "20261206"): (datos, None)}),
                )
                self.assertEqual(cerrados, [])
                self.assertEqual(len(estado["pendientes"]), quedan)
                self.assertEqual(len(avisos), 1)

    def test_limite_exacto_de_siete_dias(self):
        # "Hasta 7 días": el séptimo aún espera, el octavo se descarta.
        for dias, quedan in ((7, 1), (8, 0)):
            with self.subTest(dias=dias):
                estado = estado_con(pendiente())
                porra.cerrar_pendientes(
                    estado, DOMINGO + datetime.timedelta(days=dias), mock.Mock(),
                    descarga({("eng.1",): (None, "HTTP 500")}),
                )
                self.assertEqual(len(estado["pendientes"]), quedan)

    def test_escapa_los_nombres_en_el_mensaje_html(self):
        _, cerrados, _ = cerrar_uno("1", "0", votos(1, 0, 0), local="A & <B>")
        self.assertIn("A &amp; &lt;B&gt; 1-0", cerrados[0]["linea"])
        self.assertIn("Gana A &amp; &lt;B&gt; ✅", cerrados[0]["linea"])


class TestMensajes(unittest.TestCase):
    def test_sin_nada_que_contar_no_hay_mensajes(self):
        self.assertIsNone(porra.formatear_resumen_diario([], porra.estado_vacio()))
        self.assertIsNone(porra.formatear_balance_semanal(None, porra.estado_vacio()))
        self.assertIsNone(
            porra.formatear_balance_semanal({"resultados": []}, porra.estado_vacio())
        )

    def test_balance_solo_con_no_votados_no_divide_por_cero(self):
        semana = {"semana": "2026-W53", "resultados": [
            {"tematica": "premier", "estado": "no_votado"}]}
        texto = porra.formatear_balance_semanal(semana, porra.estado_vacio())
        self.assertIn("Semana 53", texto)
        self.assertIn("0 ✅ · 0 ❌ (-) · 1 sin votar", texto)

    def test_una_jornada_grande_cabe_en_un_mensaje_de_telegram(self):
        # 18 de Champions + 10 de Premier + 2 del Madrid con nombres largos.
        linea = ("Borussia Mönchengladbach 2-1 Paris Saint-Germain · "
                 "Gana Borussia Mönchengladbach ✅")
        cerrados = [{"tematica": "resto", "estado": "acierto", "linea": linea}] * 30
        semana = {"semana": "2026-W50", "resultados": cerrados}
        texto = porra.formatear_balance_semanal(semana, estado_con(), cerrados)
        self.assertLessEqual(telegram_texto.longitud_visible_html(texto),
                             telegram_texto.LIMITE_TEXTO)

    def test_simulacion_cuenta_cierres_balance_y_aperturas(self):
        estado = estado_con(pendiente())
        estado["semana_actual"] = {"semana": "2026-W49", "resultados": [{"estado": "fallo"}]}
        texto = porra.texto_simulacion(estado, [partido_nuevo("espn-1"), partido_nuevo()], LUNES)
        self.assertIn("Se cerraría [Premier League]: Arsenal – Chelsea", texto)
        self.assertIn("Balance Semanal de 2026-W49 (1 partidos)", texto)
        # espn-1 ya tiene encuesta: solo se abriría la otra.
        self.assertIn("Apertura 2026-W50: 1 encuestas", texto)

    def test_simulacion_sin_nada_que_hacer(self):
        texto = porra.texto_simulacion(estado_con(), [], MARTES, toca_abrir=False)
        self.assertIn("Hoy no hay encuestas que cerrar", texto)


class TestEjecucionCompleta(unittest.TestCase):
    """noticias.ejecutar_porra con Telegram simulado y estado temporal."""

    DATOS = {
        ("eng.1", "20261206"): ({"events": [
            evento("1", "2026-12-06T12:00Z", "Arsenal", "1", "Chelsea", "0")]}, None),
    }

    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.carpeta = carpeta.name
        self.ruta = os.path.join(carpeta.name, "porra.json")

    def _ejecutar(self, hoy, datos, mensaje=None, telegram=True, no_guardar=False):
        """Ejecuta la porra; devuelve (ok, encuestas enviadas, textos enviados)."""
        argumentos = SimpleNamespace(
            porra_archivo=self.ruta, telegram=telegram, no_guardar=no_guardar,
            porra_forzar_apertura=False,
        )
        with redirect_stdout(io.StringIO()), mock.patch(
            "noticias.time.sleep"
        ), mock.patch(
            "noticias.telegram_envio.cerrar_encuesta", return_value=votos(1, 0, 0)
        ), mock.patch(
            "noticias.telegram_envio.enviar_mensaje", side_effect=mensaje
        ) as enviar_mensaje, mock.patch(
            "noticias.telegram_envio.enviar_encuesta", return_value={"message_id": 50}
        ) as enviar_encuesta:
            ok = noticias.ejecutar_porra(argumentos, {"x": 1}, hoy, descarga(datos))
        textos = [llamada.args[0] for llamada in enviar_mensaje.call_args_list]
        return ok, enviar_encuesta.call_count, textos

    def _guardar_semana_49(self):
        estado = estado_con(pendiente())
        estado["ultima_semana_abierta"] = "2026-W49"
        estado["semana_actual"] = {"semana": "2026-W49", "inicio": "2026-11-30",
                                   "fin": "2026-12-06", "resultados": []}
        porra.guardar(estado, self.ruta)

    def test_ejecutar_dos_veces_el_lunes_no_repite_nada(self):
        self._guardar_semana_49()
        datos = dict(self.DATOS)
        datos[("eng.1", "20261209")] = ({"events": [
            evento("2", "2026-12-09T12:00Z", "Everton", "0", "Fulham", "0", False, "pre")]}, None)

        ok, encuestas, _ = self._ejecutar(LUNES, datos)
        self.assertEqual((ok, encuestas), (True, 1))
        ok, encuestas, textos = self._ejecutar(LUNES, datos)

        self.assertEqual((ok, encuestas, textos), (True, 0, []))
        estado, _ = porra.cargar(self.ruta)
        self.assertEqual(estado["acumulado"]["global"]["aciertos"], 1)
        self.assertEqual(len(estado["pendientes"]), 1)

    def test_balance_fallido_no_pierde_los_resultados_del_lunes(self):
        # El lunes falla el envío del Balance de la W49 y se abre un partido
        # del propio lunes. El martes se cierra ese partido y sale el balance
        # atrasado. El partido es de la W50 y debe contar en su balance.
        self._guardar_semana_49()
        lunes_pre = evento("2", "2026-12-07T12:00Z", "Everton", "0", "Fulham", "0", False, "pre")
        datos_lunes = dict(self.DATOS)
        datos_lunes[("eng.1", "20261207")] = ({"events": [lunes_pre]}, None)
        self._ejecutar(LUNES, datos_lunes, mensaje=telegram_envio.ErrorTelegram("HTTP 502"))

        lunes_fin = evento("2", "2026-12-07T12:00Z", "Everton", "1", "Fulham", "0")
        _, _, textos = self._ejecutar(
            MARTES, {("eng.1", "20261207"): ({"events": [lunes_fin]}, None)}
        )

        self.assertIn("Balance de la Porra · Semana 49", textos[0])
        estado, _ = porra.cargar(self.ruta)
        self.assertEqual(estado["acumulado"]["global"]["aciertos"], 2)
        self.assertEqual(estado["semana_actual"]["semana"], "2026-W50")
        self.assertEqual([r["id"] for r in estado["semana_actual"]["resultados"]], ["espn-2"])

    def test_balance_fallido_dos_dias_no_pierde_resultados(self):
        self._guardar_semana_49()
        fallo = telegram_envio.ErrorTelegram("HTTP 502")
        lunes_pre = evento("2", "2026-12-07T12:00Z", "Everton", "0", "Fulham", "0", False, "pre")
        datos_lunes = dict(self.DATOS)
        datos_lunes[("eng.1", "20261207")] = ({"events": [lunes_pre]}, None)
        self._ejecutar(LUNES, datos_lunes, mensaje=fallo)
        lunes_fin = evento("2", "2026-12-07T12:00Z", "Everton", "1", "Fulham", "0")
        self._ejecutar(
            MARTES, {("eng.1", "20261207"): ({"events": [lunes_fin]}, None)}, mensaje=fallo)

        _, _, textos = self._ejecutar(MARTES + datetime.timedelta(days=1), {})

        self.assertIn("Balance de la Porra · Semana 49", textos[0])
        estado, _ = porra.cargar(self.ruta)
        self.assertEqual(estado["semana_actual"]["semana"], "2026-W50")
        self.assertEqual([r["id"] for r in estado["semana_actual"]["resultados"]], ["espn-2"])

    def test_si_no_se_puede_guardar_devuelve_false(self):
        # Así la ejecución se marca como fallida: hay encuestas sin apuntar.
        with mock.patch("noticias.porra.guardar", return_value=False):
            self.assertFalse(self._ejecutar(LUNES, {})[0])

    def test_no_guardar_no_toca_un_estado_corrupto(self):
        # MEMORY.md: "--no-guardar no escribe". Una simulación no debe mover el
        # archivo: la ejecución real empezaría de cero sin avisar de nada.
        with open(self.ruta, "w", encoding="utf-8") as archivo:
            archivo.write("{roto")
        self._ejecutar(LUNES, {}, telegram=False, no_guardar=True)
        self.assertEqual(os.listdir(self.carpeta), ["porra.json"])


if __name__ == "__main__":
    unittest.main()
