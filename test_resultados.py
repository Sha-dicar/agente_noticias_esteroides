"""Pruebas de los resultados de fútbol (sin red: descargas simuladas)."""

import datetime
import gzip
import io
import json
import unittest
from contextlib import redirect_stdout
from unittest import mock

import noticias
import resultados
import telegram_texto


def evento(id_, fecha, local, goles_local, visitante, goles_visitante,
           terminado=True):
    """Crea un evento con la forma del marcador de ESPN."""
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


DIA = datetime.date(2026, 11, 24)

# Las horas son a mediodía UTC para que la fecha local sea la misma en
# cualquier zona horaria razonable del equipo que ejecute las pruebas.
CHAMPIONS = {
    "events": [
        evento("2", "2026-11-24T12:30Z", "Arsenal", "1", "Borussia Dortmund", "1"),
        evento("1", "2026-11-24T12:00Z", "Real Madrid", "5", "PSV Eindhoven", "1"),
        evento("3", "2026-11-24T13:00Z", "Como", "0", "AEK", "0", terminado=False),
        evento("4", "2026-11-23T12:00Z", "Ayer", "2", "Fuera", "0"),
    ]
}


def descarga_falsa(respuestas):
    """Devuelve una función de descarga que responde según la liga."""
    llamadas = []

    def descargar(url):
        llamadas.append(url)
        for liga, respuesta in respuestas.items():
            if f"/soccer/{liga}/" in url:
                return respuesta
        return {"events": []}, None

    descargar.llamadas = llamadas
    return descargar


class TestExtraerPartidos(unittest.TestCase):
    def test_convierte_los_eventos(self):
        partidos = resultados.extraer_partidos(CHAMPIONS)

        self.assertEqual(len(partidos), 4)
        primero = partidos[0]
        self.assertEqual(primero["local"], "Arsenal")
        self.assertEqual(primero["goles_local"], "1")
        self.assertEqual(primero["visitante"], "Borussia Dortmund")
        self.assertTrue(primero["terminado"])
        self.assertEqual(
            primero["fecha"],
            datetime.datetime(2026, 11, 24, 12, 30, tzinfo=datetime.timezone.utc),
        )

    def test_acepta_hora_con_segundos(self):
        datos = {"events": [evento("9", "2026-11-24T12:00:00Z", "A", "1", "B", "0")]}
        self.assertEqual(len(resultados.extraer_partidos(datos)), 1)

    def test_ignora_eventos_mal_formados(self):
        roto = evento("8", "2026-11-24T12:00Z", "A", "1", "B", "0")
        del roto["competitions"]
        sin_fecha = evento("7", "no es fecha", "A", "1", "B", "0")
        datos = {"events": [roto, sin_fecha, "texto", None]}

        self.assertEqual(resultados.extraer_partidos(datos), [])

    def test_respuesta_sin_eventos(self):
        self.assertEqual(resultados.extraer_partidos({}), [])
        self.assertEqual(resultados.extraer_partidos([]), [])
        self.assertEqual(resultados.extraer_partidos({"events": "x"}), [])


class TestTerminadosDelDia(unittest.TestCase):
    def test_solo_terminados_del_dia_ordenados_por_hora(self):
        partidos = resultados.extraer_partidos(CHAMPIONS)
        elegidos = resultados.terminados_del_dia(partidos, DIA)

        self.assertEqual(
            [p["local"] for p in elegidos], ["Real Madrid", "Arsenal"]
        )

    def test_quita_repetidos_por_id(self):
        # Se piden dos fechas a ESPN y un partido puede salir en las dos.
        partidos = resultados.extraer_partidos(CHAMPIONS) * 2
        elegidos = resultados.terminados_del_dia(partidos, DIA)

        self.assertEqual(len(elegidos), 2)


class TestResultadosDelDia(unittest.TestCase):
    def test_pide_el_dia_y_el_anterior_de_cada_competicion(self):
        descargar = descarga_falsa({"uefa.champions": (CHAMPIONS, None)})
        resultados.resultados_del_dia(DIA, descargar)

        self.assertEqual(len(descargar.llamadas), 6)
        for liga in ("esp.1", "eng.1", "uefa.champions"):
            for fecha in ("20261123", "20261124"):
                url = resultados.URL_MARCADOR.format(liga=liga, fecha=fecha)
                self.assertIn(url, descargar.llamadas)

    def test_solo_aparecen_las_competiciones_con_partidos(self):
        descargar = descarga_falsa({"uefa.champions": (CHAMPIONS, None)})
        bloques, avisos = resultados.resultados_del_dia(DIA, descargar)

        self.assertEqual([nombre for nombre, _ in bloques], ["Champions League"])
        self.assertEqual(avisos, [])

    def test_un_fallo_es_un_aviso_y_no_detiene_las_demas(self):
        descargar = descarga_falsa(
            {
                "esp.1": (None, "HTTP 500"),
                "uefa.champions": (CHAMPIONS, None),
            }
        )
        bloques, avisos = resultados.resultados_del_dia(DIA, descargar)

        self.assertEqual(avisos, ["Resultados de LaLiga: HTTP 500"])
        self.assertEqual([nombre for nombre, _ in bloques], ["Champions League"])


class TestFormato(unittest.TestCase):
    def test_sin_partidos_no_hay_mensaje(self):
        self.assertIsNone(resultados.formatear_resultados(DIA, []))

    def test_mensaje_con_titulo_competicion_y_marcador(self):
        partidos = resultados.terminados_del_dia(
            resultados.extraer_partidos(CHAMPIONS), DIA
        )
        texto = resultados.formatear_resultados(
            DIA, [("Champions League", partidos)]
        )

        self.assertEqual(
            texto,
            "<b>Resultados del 24 nov</b>\n"
            "\n"
            "<b>Champions League</b>\n"
            "Real Madrid 5-1 PSV Eindhoven\n"
            "Arsenal 1-1 Borussia Dortmund",
        )

    def test_escapa_html_en_los_nombres(self):
        partido = {
            "local": "Brighton & Hove Albion",
            "visitante": "<Equipo>",
            "goles_local": "2",
            "goles_visitante": "0",
        }
        texto = resultados.formatear_resultados(DIA, [("Premier League", [partido])])

        self.assertIn("Brighton &amp; Hove Albion 2-0 &lt;Equipo&gt;", texto)
        self.assertEqual(
            resultados.texto_plano(texto).splitlines()[-1],
            "Brighton & Hove Albion 2-0 <Equipo>",
        )

    def test_una_jornada_completa_cabe_en_un_mensaje(self):
        # 10 de LaLiga, 10 de Premier y 18 de Champions con nombres largos.
        partido = {
            "local": "Nombre de equipo bastante largo",
            "visitante": "Otro nombre de equipo largo",
            "goles_local": "10",
            "goles_visitante": "10",
        }
        bloques = [
            ("LaLiga", [partido] * 10),
            ("Premier League", [partido] * 10),
            ("Champions League", [partido] * 18),
        ]
        texto = resultados.formatear_resultados(DIA, bloques)

        self.assertLessEqual(
            telegram_texto.longitud_visible_html(texto),
            telegram_texto.LIMITE_TEXTO,
        )


class TestDescargarJson(unittest.TestCase):
    def _respuesta(self, contenido):
        respuesta = mock.MagicMock()
        respuesta.read.return_value = contenido
        respuesta.__enter__.return_value = respuesta
        return respuesta

    def test_descomprime_gzip(self):
        contenido = gzip.compress(json.dumps({"events": []}).encode())
        with mock.patch(
            "urllib.request.urlopen", return_value=self._respuesta(contenido)
        ):
            datos, error = resultados.descargar_json("https://example.com")

        self.assertIsNone(error)
        self.assertEqual(datos, {"events": []})

    def test_json_invalido_es_un_error(self):
        with mock.patch(
            "urllib.request.urlopen", return_value=self._respuesta(b"<html>")
        ):
            datos, error = resultados.descargar_json("https://example.com")

        self.assertIsNone(datos)
        self.assertIn("JSON inválido", error)

    def test_fallo_de_red_es_un_error(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("sin red")):
            datos, error = resultados.descargar_json("https://example.com")

        self.assertIsNone(datos)
        self.assertIn("sin red", error)

    def test_respuesta_demasiado_grande(self):
        grande = b" " * (resultados.LIMITE_BYTES + 1)
        with mock.patch(
            "urllib.request.urlopen", return_value=self._respuesta(grande)
        ):
            datos, error = resultados.descargar_json("https://example.com")

        self.assertIsNone(datos)
        self.assertIn("supera el límite de 3 MB", error)

    def test_gzip_que_supera_el_limite_al_descomprimir_se_rechaza(self):
        comprimido = gzip.compress(b" " * (resultados.LIMITE_BYTES + 100))
        self.assertLess(len(comprimido), resultados.LIMITE_BYTES)
        with mock.patch(
            "urllib.request.urlopen", return_value=self._respuesta(comprimido)
        ):
            datos, error = resultados.descargar_json("https://example.com")

        self.assertIsNone(datos)
        self.assertIn("descomprimida supera el límite de 3 MB", error)


class TestIntegracionRadar(unittest.TestCase):
    def test_texto_de_ayer_usa_el_dia_anterior(self):
        descargar = descarga_falsa({"uefa.champions": (CHAMPIONS, None)})
        hoy = datetime.date(2026, 11, 25)

        texto = noticias.texto_resultados_de_ayer(hoy, descargar)

        self.assertTrue(texto.startswith("<b>Resultados del 24 nov</b>"))

    def test_los_avisos_se_muestran(self):
        descargar = descarga_falsa({"eng.1": (None, "HTTP 403")})
        salida = io.StringIO()
        with redirect_stdout(salida):
            texto = noticias.texto_resultados_de_ayer(
                datetime.date(2026, 11, 25), descargar
            )

        self.assertIsNone(texto)
        self.assertIn("Aviso: Resultados de Premier League: HTTP 403", salida.getvalue())

    def test_el_mensaje_va_antes_del_resumen_y_no_es_obligatorio(self):
        mensajes = [
            {"tipo": "texto", "noticias": [{"titulo": "x"}]},
            {"tipo": "resumen", "noticias": []},
        ]
        noticias.anadir_mensaje_resultados(mensajes, "<b>Resultados</b>")

        self.assertEqual(
            [m["tipo"] for m in mensajes], ["texto", "texto", "resumen"]
        )
        self.assertEqual(mensajes[1]["categoria"], "resultados")
        self.assertEqual(mensajes[1]["noticias"], [])
        self.assertFalse(mensajes[1]["obligatoria"])

    def test_sin_texto_no_se_anade_nada(self):
        mensajes = [{"tipo": "resumen", "noticias": []}]
        noticias.anadir_mensaje_resultados(mensajes, None)

        self.assertEqual(len(mensajes), 1)

    def test_el_mensaje_de_resultados_no_registra_noticias(self):
        import telegram_envio

        mensajes = [{"tipo": "resumen", "noticias": [], "obligatoria": False}]
        noticias.anadir_mensaje_resultados(mensajes, "<b>Resultados</b>")
        envios = [
            {"ok": True, "tipo": m["tipo"], "obligatoria": m["obligatoria"]}
            for m in mensajes
        ]

        self.assertEqual(
            telegram_envio.noticias_entregadas(mensajes, envios), []
        )


if __name__ == "__main__":
    unittest.main()
