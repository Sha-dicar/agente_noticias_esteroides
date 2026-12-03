"""Pruebas de la porra (sin red ni Telegram: todo simulado)."""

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


HOY = datetime.date(2026, 12, 2)
AYER = HOY - datetime.timedelta(days=1)


def evento(id_, fecha, local, goles_local, visitante, goles_visitante, terminado):
    return {
        "id": id_,
        "date": fecha,
        "status": {"type": {"completed": terminado}},
        "competitions": [
            {
                "competitors": [
                    {"homeAway": "home", "score": goles_local, "team": {"displayName": local}},
                    {"homeAway": "away", "score": goles_visitante, "team": {"displayName": visitante}},
                ]
            }
        ],
    }


# Horas a mediodía UTC: la fecha local es la misma en cualquier zona razonable.
CHAMPIONS_HOY = {
    "events": [
        evento("c2", "2026-12-02T13:00Z", "Arsenal", "0", "Bayern", "0", False),
        evento("c1", "2026-12-02T12:00Z", "Real Madrid", "0", "PSV", "0", False),
        evento("c3", "2026-12-02T11:00Z", "Inter", "2", "Benfica", "0", True),
        evento("c4", "2026-12-03T12:00Z", "Mañana", "0", "Otro", "0", False),
    ]
}
LIGA_HOY = {
    "events": [
        evento("l1", "2026-12-02T12:30Z", "Getafe", "0", "Real Madrid", "0", False),
        evento("l2", "2026-12-02T12:30Z", "Sevilla", "0", "Betis", "0", False),
        # El mismo partido de Champions no se repite.
        evento("c1", "2026-12-02T12:00Z", "Real Madrid", "0", "PSV", "0", False),
    ]
}
CHAMPIONS_AYER = {
    "events": [
        evento("a1", "2026-12-01T12:00Z", "Real Madrid", "2", "PSV", "1", True),
        evento("a2", "2026-12-01T12:00Z", "Arsenal", "1", "Bayern", "1", True),
        evento("a3", "2026-12-01T12:00Z", "Inter", "0", "Benfica", "3", True),
        evento("a4", "2026-12-01T12:00Z", "Aplazado", "0", "Partido", "0", False),
    ]
}


def descarga_falsa(respuestas):
    """Responde según la liga y la fecha de la URL; lo demás, vacío."""
    llamadas = []

    def descargar(url):
        llamadas.append(url)
        for (liga, fecha), respuesta in respuestas.items():
            if f"/soccer/{liga}/" in url and f"dates={fecha}" in url:
                return respuesta
        return {"events": []}, None

    descargar.llamadas = llamadas
    return descargar


def pendiente(id_, message_id, local, visitante, fecha=AYER, liga="uefa.champions"):
    return {
        "message_id": message_id,
        "id": id_,
        "liga": liga,
        "competicion": "Champions League",
        "fecha": fecha.isoformat(),
        "local": local,
        "visitante": visitante,
    }


def encuesta(*votos):
    return {"options": [{"text": "x", "voter_count": n} for n in votos]}


class TestPartidosDeHoy(unittest.TestCase):
    def test_todos_los_de_champions_y_los_del_madrid_en_liga(self):
        descargar = descarga_falsa(
            {
                ("uefa.champions", "20261202"): (CHAMPIONS_HOY, None),
                ("esp.1", "20261202"): (LIGA_HOY, None),
            }
        )

        partidos, avisos = porra.partidos_de_hoy(HOY, descargar)

        self.assertEqual([p["id"] for p in partidos], ["c1", "c2", "l1"])
        self.assertEqual(partidos[0]["competicion"], "Champions League")
        self.assertEqual(partidos[2]["liga"], "esp.1")
        self.assertEqual(avisos, [])
        self.assertEqual(len(descargar.llamadas), 3)
        self.assertTrue(any("esp.copa_del_rey" in url for url in descargar.llamadas))

    def test_fallo_de_una_competicion_es_un_aviso(self):
        descargar = descarga_falsa({("esp.1", "20261202"): (None, "HTTP 500")})

        partidos, avisos = porra.partidos_de_hoy(HOY, descargar)

        self.assertEqual(partidos, [])
        self.assertEqual(avisos, ["Porra (LaLiga): HTTP 500"])


class TestTextos(unittest.TestCase):
    PARTIDO = {
        "local": "Real Madrid",
        "visitante": "PSV",
        "competicion": "Champions League",
        "fecha": datetime.datetime(2026, 12, 2, 12, 0, tzinfo=datetime.timezone.utc),
    }

    def test_pregunta_y_opciones(self):
        hora = self.PARTIDO["fecha"].astimezone().strftime("%H:%M")

        self.assertEqual(
            porra.pregunta(self.PARTIDO), f"Real Madrid – PSV · {hora} (Champions League)"
        )
        self.assertEqual(
            porra.opciones(self.PARTIDO), ["Gana Real Madrid", "Empate", "Gana PSV"]
        )

    def test_limites_de_telegram(self):
        largo = dict(self.PARTIDO, local="A" * 400)

        self.assertLessEqual(len(porra.pregunta(largo)), 300)
        self.assertLessEqual(len(porra.opciones(largo)[0]), 100)

    def test_ganador(self):
        self.assertEqual(porra.ganador({"goles_local": "2", "goles_visitante": "1"}), 0)
        self.assertEqual(porra.ganador({"goles_local": "1", "goles_visitante": "1"}), 1)
        self.assertEqual(porra.ganador({"goles_local": "0", "goles_visitante": "3"}), 2)
        self.assertIsNone(porra.ganador({"goles_local": "", "goles_visitante": "1"}))

    def test_temporada(self):
        self.assertEqual(porra.temporada(datetime.date(2026, 12, 2)), "2026-27")
        self.assertEqual(porra.temporada(datetime.date(2027, 5, 30)), "2026-27")
        self.assertEqual(porra.temporada(datetime.date(2027, 7, 1)), "2027-28")
        self.assertEqual(porra.temporada(datetime.date(2099, 8, 1)), "2099-00")


class TestCerrar(unittest.TestCase):
    def _estado(self, *pendientes, aciertos=3, jugadas=5):
        estado = porra.estado_vacio()
        estado.update(
            temporada="2026-27", aciertos=aciertos, jugadas=jugadas,
            pendientes=list(pendientes),
        )
        return estado

    def test_aciertos_fallos_y_sin_voto(self):
        estado = self._estado(
            pendiente("a1", 11, "Real Madrid", "PSV"),
            pendiente("a2", 12, "Arsenal", "Bayern"),
            pendiente("a3", 13, "Inter", "Benfica"),
            pendiente("c1", 14, "Real Madrid", "PSV", fecha=HOY),
        )
        votos = {11: encuesta(1, 0, 0), 12: encuesta(0, 0, 1), 13: encuesta(0, 0, 0)}
        cerradas = []

        def cerrar(message_id):
            cerradas.append(message_id)
            return votos[message_id]

        lineas, avisos = porra.cerrar_pendientes(
            estado, HOY, cerrar,
            descarga_falsa({("uefa.champions", "20261201"): (CHAMPIONS_AYER, None)}),
        )

        self.assertEqual(
            lineas,
            [
                "Real Madrid 2-1 PSV · Gana Real Madrid ✅",
                "Arsenal 1-1 Bayern · Gana Bayern ❌",
                "Inter 0-3 Benfica · no votaste",
            ],
        )
        self.assertEqual(avisos, [])
        self.assertEqual(cerradas, [11, 12, 13])
        self.assertEqual((estado["aciertos"], estado["jugadas"]), (4, 7))
        # La de hoy sigue abierta.
        self.assertEqual([p["id"] for p in estado["pendientes"]], ["c1"])

    def test_partido_sin_terminar_espera_y_luego_se_descarta(self):
        aplazado = pendiente("a4", 15, "Aplazado", "Partido")
        descargar = descarga_falsa({("uefa.champions", "20261201"): (CHAMPIONS_AYER, None)})
        cerrar = mock.Mock()

        estado = self._estado(aplazado)
        lineas, avisos = porra.cerrar_pendientes(estado, HOY, cerrar, descargar)
        self.assertEqual((lineas, avisos), ([], []))
        self.assertEqual(len(estado["pendientes"]), 1)

        mucho_despues = AYER + datetime.timedelta(days=porra.DIAS_MAXIMOS_PENDIENTE + 1)
        lineas, avisos = porra.cerrar_pendientes(estado, mucho_despues, cerrar, descargar)
        self.assertEqual(estado["pendientes"], [])
        self.assertIn("se descarta Aplazado – Partido", avisos[0])
        cerrar.assert_not_called()

    def test_error_al_cerrar_es_un_aviso_y_se_descarta(self):
        estado = self._estado(pendiente("a1", 11, "Real Madrid", "PSV"))

        def cerrar(_message_id):
            raise telegram_envio.ErrorTelegram("poll has already been closed")

        lineas, avisos = porra.cerrar_pendientes(
            estado, HOY, cerrar,
            descarga_falsa({("uefa.champions", "20261201"): (CHAMPIONS_AYER, None)}),
        )

        self.assertEqual(lineas, [])
        self.assertIn("already been closed", avisos[0])
        self.assertEqual(estado["pendientes"], [])
        self.assertEqual(estado["jugadas"], 5)

    def test_nueva_temporada_pone_el_acumulado_a_cero(self):
        estado = self._estado(aciertos=30, jugadas=50)
        estado["temporada"] = "2025-26"

        porra.cerrar_pendientes(estado, HOY, mock.Mock(), descarga_falsa({}))

        self.assertEqual(
            (estado["temporada"], estado["aciertos"], estado["jugadas"]), ("2026-27", 0, 0)
        )

    def test_votos_raros(self):
        self.assertIsNone(porra._voto({}))
        self.assertIsNone(porra._voto({"options": []}))
        self.assertEqual(porra._voto(encuesta(1, 3, 0)), 1)


class TestResumenYEncuestas(unittest.TestCase):
    def test_resumen(self):
        estado = porra.estado_vacio()
        estado.update(temporada="2026-27", aciertos=4, jugadas=7)

        self.assertEqual(
            porra.formatear_resumen(["A 1-0 B · Gana A ✅"], estado),
            "<b>🎯 Porra</b>\n\nA 1-0 B · Gana A ✅\n\nTemporada 2026-27: 4/7 aciertos",
        )
        self.assertIsNone(porra.formatear_resumen([], estado))

    def test_abrir_apunta_las_encuestas_y_no_repite(self):
        estado = porra.estado_vacio()
        estado["pendientes"].append(pendiente("c1", 1, "Real Madrid", "PSV", fecha=HOY))
        partidos = [
            {"id": "c1", "local": "Real Madrid", "visitante": "PSV", "liga": "uefa.champions",
             "competicion": "Champions League",
             "fecha": datetime.datetime(2026, 12, 2, 12, tzinfo=datetime.timezone.utc)},
            {"id": "l1", "local": "Getafe", "visitante": "Real Madrid", "liga": "esp.1",
             "competicion": "LaLiga",
             "fecha": datetime.datetime(2026, 12, 2, 12, tzinfo=datetime.timezone.utc)},
        ]
        enviadas = []

        def enviar(pregunta, opciones):
            enviadas.append((pregunta, opciones))
            return {"message_id": 99}

        avisos = porra.abrir_encuestas(estado, partidos, enviar, HOY)

        self.assertEqual(avisos, [])
        self.assertEqual(len(enviadas), 1)
        self.assertEqual(enviadas[0][1], ["Gana Getafe", "Empate", "Gana Real Madrid"])
        nueva = estado["pendientes"][-1]
        self.assertEqual(
            (nueva["message_id"], nueva["id"], nueva["liga"], nueva["fecha"]),
            (99, "l1", "esp.1", "2026-12-02"),
        )

    def test_fallo_al_enviar_es_un_aviso(self):
        estado = porra.estado_vacio()
        partido = {"id": "x", "local": "A", "visitante": "B", "liga": "l", "competicion": "C",
                   "fecha": datetime.datetime(2026, 12, 2, 12, tzinfo=datetime.timezone.utc)}

        def enviar(_pregunta, _opciones):
            raise telegram_envio.ErrorTelegram("Bad Request")

        avisos = porra.abrir_encuestas(estado, [partido], enviar, HOY)

        self.assertEqual(estado["pendientes"], [])
        self.assertIn("Bad Request", avisos[0])


class TestArchivo(unittest.TestCase):
    def test_guardar_y_cargar(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "datos", "porra.json")
            estado = porra.estado_vacio()
            estado["pendientes"].append(pendiente("a1", 1, "Real Madrid", "PSV"))

            self.assertTrue(porra.guardar(estado, ruta))
            cargado, aviso = porra.cargar(ruta)

        self.assertIsNone(aviso)
        self.assertEqual(cargado, estado)

    def test_sin_archivo_empieza_de_cero(self):
        with tempfile.TemporaryDirectory() as carpeta:
            self.assertEqual(
                porra.cargar(os.path.join(carpeta, "no.json")), (porra.estado_vacio(), None)
            )

    def test_archivo_roto_es_un_aviso(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "porra.json")
            for contenido in ("{roto", json.dumps([1, 2])):
                with self.subTest(contenido=contenido):
                    with open(ruta, "w", encoding="utf-8") as archivo:
                        archivo.write(contenido)
                    estado, aviso = porra.cargar(ruta)
                    self.assertEqual(estado, porra.estado_vacio())
                    self.assertIn("se empieza de cero", aviso)


class TestTelegram(unittest.TestCase):
    CREDENCIALES = {"TELEGRAM_BOT_TOKEN": "token-de-prueba", "TELEGRAM_CHAT_ID": "1"}

    def test_enviar_encuesta(self):
        with mock.patch("telegram_envio._peticion", return_value={"message_id": 5}) as peticion:
            mensaje = telegram_envio.enviar_encuesta("¿Quién gana?", ["A", "B"], self.CREDENCIALES)

        self.assertEqual(mensaje, {"message_id": 5})
        metodo, datos = peticion.call_args.args[:2]
        self.assertEqual(metodo, "sendPoll")
        self.assertEqual(datos["options"], [{"text": "A"}, {"text": "B"}])
        self.assertTrue(datos["disable_notification"])

    def test_encuesta_invalida(self):
        for pregunta, opciones in (("", ["A", "B"]), ("x" * 301, ["A", "B"]),
                                   ("ok", ["A"]), ("ok", ["A", "x" * 101])):
            with self.subTest(pregunta=pregunta[:5], opciones=len(opciones)):
                with self.assertRaises(telegram_envio.ErrorTelegram):
                    telegram_envio.enviar_encuesta(pregunta, opciones, self.CREDENCIALES)

    def test_cerrar_encuesta(self):
        with mock.patch("telegram_envio._peticion", return_value=encuesta(1, 0, 0)) as peticion:
            telegram_envio.cerrar_encuesta(7, self.CREDENCIALES)

        self.assertEqual(peticion.call_args.args[:2], ("stopPoll", {"message_id": 7}))


class TestEjecutarPorra(unittest.TestCase):
    def _argumentos(self, ruta, telegram, no_guardar=False):
        return SimpleNamespace(porra_archivo=ruta, telegram=telegram, no_guardar=no_guardar)

    def _descargar(self):
        return descarga_falsa(
            {
                ("uefa.champions", "20261202"): (CHAMPIONS_HOY, None),
                ("uefa.champions", "20261201"): (CHAMPIONS_AYER, None),
            }
        )

    def test_simulacion_no_toca_telegram_ni_el_archivo(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "porra.json")
            salida = io.StringIO()
            with redirect_stdout(salida), mock.patch(
                "noticias.telegram_envio._peticion"
            ) as peticion:
                ok = noticias.ejecutar_porra(
                    self._argumentos(ruta, telegram=False), None, HOY, self._descargar()
                )
            existe = os.path.exists(ruta)

        self.assertTrue(ok)
        self.assertFalse(existe)
        peticion.assert_not_called()
        self.assertIn("Porra (simulación", salida.getvalue())
        self.assertIn("Encuesta: Real Madrid – PSV", salida.getvalue())

    def test_envio_cierra_resume_abre_y_guarda(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "porra.json")
            estado = porra.estado_vacio()
            estado.update(temporada="2026-27", aciertos=1, jugadas=1)
            estado["pendientes"].append(pendiente("a1", 11, "Real Madrid", "PSV"))
            porra.guardar(estado, ruta)

            with redirect_stdout(io.StringIO()), mock.patch(
                "noticias.time.sleep"
            ), mock.patch(
                "noticias.telegram_envio.cerrar_encuesta", return_value=encuesta(1, 0, 0)
            ) as cerrar, mock.patch(
                "noticias.telegram_envio.enviar_mensaje"
            ) as enviar_mensaje, mock.patch(
                "noticias.telegram_envio.enviar_encuesta", return_value={"message_id": 50}
            ) as enviar_encuesta:
                ok = noticias.ejecutar_porra(
                    self._argumentos(ruta, telegram=True), {"x": 1}, HOY, self._descargar()
                )
            guardado, _ = porra.cargar(ruta)

        self.assertTrue(ok)
        cerrar.assert_called_once_with(11, {"x": 1})
        resumen = enviar_mensaje.call_args.args[0]
        self.assertIn("Real Madrid 2-1 PSV · Gana Real Madrid ✅", resumen)
        self.assertIn("Temporada 2026-27: 2/2 aciertos", resumen)
        # Champions de hoy: c1 y c2 (c3 ya terminó y c4 es mañana).
        self.assertEqual(enviar_encuesta.call_count, 2)
        self.assertEqual([p["id"] for p in guardado["pendientes"]], ["c1", "c2"])
        self.assertEqual((guardado["aciertos"], guardado["jugadas"]), (2, 2))

    def test_no_guardar_no_escribe(self):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "porra.json")
            with redirect_stdout(io.StringIO()), mock.patch("noticias.time.sleep"), mock.patch(
                "noticias.telegram_envio.enviar_encuesta", return_value={"message_id": 1}
            ):
                ok = noticias.ejecutar_porra(
                    self._argumentos(ruta, telegram=True, no_guardar=True), {}, HOY,
                    self._descargar(),
                )
            self.assertTrue(ok)
            self.assertFalse(os.path.exists(ruta))


if __name__ == "__main__":
    unittest.main()
