"""Auditoría de noticias.py y presentacion.py: main, radar, caché y porra.

Casos normales y límite que no estaban cubiertos. Sin red, sin Telegram y sin
escribir fuera de carpetas temporales.
"""

import datetime
import io
import json
import os
import tempfile
import time
import unittest
import urllib.error
from contextlib import redirect_stdout
from email.message import Message
from types import SimpleNamespace
from unittest import mock

import cache_feeds
import noticias
import porra
import presentacion


AHORA = 1_800_000_000
DIA = 86400
URL = "https://blog.example.com/feed"


def noticia(titulo="Titular", fecha=AHORA, **extra):
    datos = {
        "titulo": titulo, "enlace": "https://example.com/1", "fuente": "Blog",
        "categoria": "datos", "fecha": fecha, "descripcion": "Texto.",
        "imagen": None, "tipo": "actualidad", "idioma": "es",
    }
    datos.update(extra)
    return datos


def radar_con(*lista, con_error=0):
    return {
        "categorias": [{
            "id": "datos", "titulo": "Datos", "noticias": list(lista),
            "omitidas": {"sin_fecha": 0, "excluidas": 0, "duplicadas": 0, "ya_vistas": 0},
        }],
        "resumen": {"fuentes_consultadas": 1, "con_error": con_error},
        "avisos": [], "dormidas": [],
    }


def config_minima(**extra):
    datos = {"categorias": {"datos": {"titulo": "Datos", "fuentes": [
        {"nombre": "Blog", "url": URL, "idioma": "es", "tipo": "actualidad"}
    ]}}}
    datos.update(extra)
    return datos


class BaseMain(unittest.TestCase):
    """Ejecuta main() con una configuración, historial y caché temporales."""

    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.carpeta = temporal.name
        self.ruta_config = os.path.join(self.carpeta, "config.json")
        self.ruta_cache = os.path.join(self.carpeta, "cache.json")
        self.ruta_historial = os.path.join(self.carpeta, "historial")
        self.escribir_config(config_minima())
        # Red de seguridad: ninguna prueba puede salir a internet ni esperar.
        for objetivo in ("urllib.request.urlopen", "noticias.time.sleep"):
            parche = mock.patch(objetivo, side_effect=None)
            self.addCleanup(parche.stop)
            parche.start()

    def escribir_config(self, datos):
        with open(self.ruta_config, "w", encoding="utf-8") as archivo:
            json.dump(datos, archivo)

    def main(self, *argumentos, radar=None):
        argv = [
            "noticias.py", "--config", self.ruta_config,
            "--historial", self.ruta_historial, "--cache-feeds", self.ruta_cache,
            *argumentos,
        ]
        salida = io.StringIO()
        construir = mock.patch.object(noticias, "construir_radar")
        with mock.patch("sys.argv", argv), redirect_stdout(salida), construir as falso:
            if isinstance(radar, Exception):
                falso.side_effect = radar
            else:
                falso.return_value = radar or radar_con(noticia(fecha=time.time()))
            codigo = noticias.main()
        self.construir = falso
        return codigo, salida.getvalue()


class TestOpcionesInvalidas(BaseMain):
    def test_devuelven_uno_sin_descargar_nada(self):
        casos = [
            (["--telegram", "--telegram-simular"], "no se pueden usar juntos"),
            (["--max-fuente", "0"], "máximo por fuente"),
            (["--max-categoria", "-1"], "máximo por categoría"),
            (["--descripcion", "0"], "caracteres por descripción"),
            (["--categoria", "no_existe"], "No existe la categoría 'no_existe'"),
        ]
        for argumentos, texto in casos:
            with self.subTest(argumentos=argumentos):
                codigo, salida = self.main(*argumentos)
                self.assertEqual(codigo, 1)
                self.assertIn(texto, salida)
                self.construir.assert_not_called()

    def test_configuracion_mala_devuelve_uno(self):
        for datos in ([], {}, {"categorias": {}}, config_minima(seguidos="Curry")):
            with self.subTest(datos=datos):
                self.escribir_config(datos)
                codigo, salida = self.main()
                self.assertEqual(codigo, 1)
                self.assertIn(self.ruta_config, salida)
                self.construir.assert_not_called()

    def test_categoria_limita_el_radar(self):
        datos = config_minima()
        datos["categorias"]["ia"] = dict(datos["categorias"]["datos"], titulo="IA")
        self.escribir_config(datos)
        codigo, _ = self.main("--categoria", "ia", "--no-guardar")
        self.assertEqual(codigo, 0)
        self.assertEqual(list(self.construir.call_args.args[0]), ["ia"])


class TestCodigosYPersistencia(BaseMain):
    def test_error_inesperado_en_el_radar_devuelve_uno_y_no_guarda(self):
        codigo, salida = self.main(radar=RuntimeError("roto"))
        self.assertEqual(codigo, 1)
        self.assertIn("roto", salida)
        self.assertFalse(os.path.exists(self.ruta_historial))

    def test_todo_fallo_no_guarda_ni_abre_la_porra(self):
        with mock.patch.object(noticias, "ejecutar_porra") as ejecutar:
            codigo, _ = self.main("--porra", radar=radar_con(con_error=1))
        self.assertEqual(codigo, 1)
        ejecutar.assert_not_called()
        self.assertFalse(os.path.exists(self.ruta_historial))

    def test_en_terminal_se_guarda_lo_mostrado(self):
        codigo, salida = self.main()
        self.assertEqual(codigo, 0)
        self.assertIn("1. Titular", salida)
        guardado = noticias.historial.cargar(self.ruta_historial)
        self.assertEqual([n["titulo"] for n in guardado["noticias"]], ["Titular"])

    def test_estado_de_la_porra_sin_guardar_devuelve_uno(self):
        with mock.patch.object(noticias, "ejecutar_porra", return_value=False):
            codigo, salida = self.main("--porra")
        self.assertEqual(codigo, 1)
        self.assertIn("porra no se pudo guardar", salida)

    def test_simulacion_con_porra_rota_devuelve_uno(self):
        with mock.patch.object(noticias, "ejecutar_porra", side_effect=ValueError("x")):
            codigo, _ = self.main("--porra", "--telegram-simular")
        self.assertEqual(codigo, 1)

    def test_un_fallo_de_la_web_solo_es_un_aviso(self):
        web = os.path.join(self.carpeta, "web")
        for modo in ([], ["--telegram-simular"]):
            with self.subTest(modo=modo), mock.patch.object(
                noticias.web, "generar_sitio", side_effect=OSError("disco lleno")
            ):
                codigo, salida = self.main("--no-guardar", "--web", web, *modo)
                self.assertEqual(codigo, 0)
                self.assertIn("no se pudo generar la web (disco lleno)", salida)

    def test_solo_secciones_no_descarga_ni_guarda(self):
        with mock.patch.object(noticias, "ejecutar_secciones", return_value=([], [])) as secciones:
            codigo, _ = self.main("--solo-secciones")
        self.assertEqual(codigo, 0)
        self.construir.assert_not_called()
        # Sin lista de secciones se entiende "todas".
        self.assertEqual(secciones.call_args.args[0].secciones, "todas")
        self.assertFalse(os.path.exists(self.ruta_historial))


class TestSalidaDeMensajes(BaseMain):
    ENCUESTA = {"pregunta": "¿Capital?", "opciones": ["Roma", "París"],
                "correcta": 1, "explicacion": "Es Francia"}

    def test_simulacion_muestra_encuesta_foto_y_texto(self):
        mensajes = [
            {"tipo": "encuesta", "encuesta": self.ENCUESTA},
            {"tipo": "foto", "imagen": "https://example.com/a.jpg", "caption": "<b>Pie</b>"},
            {"tipo": "foto", "imagen": "https://example.com/b.jpg", "caption": ""},
            {"tipo": "texto", "texto": "Hola"},
        ]
        with mock.patch.object(
            noticias.formato_telegram, "formatear_radar", return_value=mensajes
        ):
            codigo, salida = self.main("--telegram-simular")
        self.assertEqual(codigo, 0)
        self.assertIn("▫️ Roma", salida)
        self.assertIn("✅ París", salida)
        self.assertIn("ℹ️ Es Francia", salida)
        self.assertIn("(foto, 3 unidades de caption)", salida)
        self.assertIn("(sin caption)", salida)
        self.assertIn("--- Mensaje 4/4 (texto, 4 unidades) ---\nHola", salida)

    def test_terminal_muestra_secciones_sin_revelar_la_respuesta(self):
        seccion = {"id": "quiz", "titulo": "Quiz", "texto": "<b>Quiz</b>",
                   "avisos": [], "encuestas": [self.ENCUESTA]}
        with mock.patch.object(
            noticias, "ejecutar_secciones", return_value=([seccion], [])
        ):
            codigo, salida = self.main("--secciones", "quiz", "--no-guardar")
        self.assertEqual(codigo, 0)
        self.assertIn("❓ ¿Capital?\n  - Roma\n  - París", salida)
        self.assertNotIn("✅", salida)

    def test_terminal_muestra_los_extras_como_texto_plano(self):
        with mock.patch.object(
            noticias, "texto_tendencias_de_hoy", return_value="<b>Tendencias</b>"
        ):
            codigo, salida = self.main("--tendencias", "--no-guardar")
        self.assertEqual(codigo, 0)
        self.assertIn("Tendencias", salida)
        self.assertNotIn("<b>", salida)


class _Respuesta(io.BytesIO):
    status = 200

    def __init__(self, cuerpo, etag):
        super().__init__(cuerpo)
        self.headers = {"ETag": etag}


def servidor_con_etag(cuerpo, etag='"v1"'):
    """Servidor normal: 304 si el cliente ya tiene esa versión; si no, 200."""

    def urlopen(peticion, timeout=15):
        if peticion.get_header("If-none-match") == etag:
            raise urllib.error.HTTPError(URL, 304, "Not Modified", Message(), None)
        return _Respuesta(cuerpo, etag)

    return urlopen


class TestCacheDelRadar(unittest.TestCase):
    def rss(self, *antiguedades):
        entradas = "".join(
            f"<item><title>Hace {dias} días</title>"
            f"<link>https://blog.example.com/{dias}</link><pubDate>"
            + time.strftime("%a, %d %b %Y %H:%M:%S GMT", time.gmtime(AHORA - dias * DIA))
            + "</pubDate></item>"
            for dias in antiguedades
        )
        return f'<rss version="2.0"><channel>{entradas}</channel></rss>'.encode()

    def construir(self, cuerpo, dias, cache):
        with mock.patch(
            "fuentes.urllib.request.urlopen", side_effect=servidor_con_etag(cuerpo)
        ), mock.patch("noticias.time.time", return_value=AHORA):
            radar = noticias.construir_radar(
                config_minima()["categorias"], dias, 3, 8,
                {"version": 1, "noticias": []}, usar_temas=False, cache_http=cache,
            )
        return [n["titulo"] for n in radar["categorias"][0]["noticias"]]

    def test_mismos_dias_y_feed_sin_cambios_no_repite(self):
        cache = cache_feeds.nueva()
        cuerpo = self.rss(1)
        self.assertEqual(self.construir(cuerpo, 2, cache), ["Hace 1 días"])
        self.assertEqual(self.construir(cuerpo, 2, cache), [])

    def test_ampliar_dias_recupera_lo_que_antes_quedo_fuera(self):
        # Con --dias 2 la noticia de hace 5 días no se mostró. Al pedir después
        # --dias 14 debe salir, aunque el feed no haya cambiado (HTTP 304).
        cache = cache_feeds.nueva()
        cuerpo = self.rss(1, 5)
        self.assertEqual(self.construir(cuerpo, 2, cache), ["Hace 1 días"])
        self.assertIn("Hace 5 días", self.construir(cuerpo, 14, cache))


class TestAyudasDelRadar(unittest.TestCase):
    def test_host_de_url(self):
        casos = {
            "https://WWW.Example.com:443/a": "example.com",
            "https://feeds.example.com/a": "feeds.example.com",
            "http://[roto": "", "": "", None: "",
        }
        for url, esperado in casos.items():
            with self.subTest(url=url):
                self.assertEqual(noticias._host_de_url(url), esperado)

    def test_reparto_sin_listas_o_con_maximo_cero(self):
        self.assertEqual(noticias.repartir_por_turnos([], 5, {}, {}), ([], 0, 0))
        self.assertEqual(noticias.repartir_por_turnos([[]], 5, {}, {}), ([], 0, 0))
        self.assertEqual(
            noticias.repartir_por_turnos([[noticia()]], 0, {}, {}), ([], 0, 0)
        )

    def test_mensaje_extra_sin_texto_no_cambia_nada(self):
        mensajes = [{"tipo": "resumen"}]
        for vacio in (None, ""):
            self.assertEqual(
                noticias.anadir_mensaje_resultados(mensajes, vacio), [{"tipo": "resumen"}]
            )


class TestPresentacion(unittest.TestCase):
    def test_recortar_en_los_limites(self):
        self.assertEqual(presentacion.recortar("hola mundo", 10), "hola mundo")
        self.assertEqual(presentacion.recortar("hola mundo", 9), "hola…")
        self.assertEqual(presentacion.recortar("", 5), "")
        for limite in range(1, 12):
            with self.subTest(limite=limite):
                texto = presentacion.recortar("palabra muy larga", limite)
                self.assertLessEqual(len(texto), limite)

    def test_hace_cuanto_en_los_cambios_de_unidad(self):
        casos = [(-30, "hace un momento"), (59, "hace un momento"), (60, "hace 1 min"),
                 (3599, "hace 59 min"), (3600, "hace 1 h"), (DIA - 1, "hace 23 h"),
                 (DIA, "hace 1 día"), (2 * DIA, "hace 2 días")]
        for segundos, esperado in casos:
            with self.subTest(segundos=segundos), mock.patch(
                "presentacion.time.time", return_value=AHORA
            ):
                self.assertEqual(presentacion.hace_cuanto(AHORA - segundos), esperado)

    def test_una_fecha_absurda_no_impide_ver_las_demas(self):
        # Un feed puede traer el año 9999 (evento "sin caducidad"). Es posterior
        # al límite de --dias, así que llega hasta aquí.
        radar = radar_con(
            noticia("Fecha rara", fecha=253_402_300_799), noticia("Noticia normal")
        )
        salida = io.StringIO()
        try:
            with redirect_stdout(salida):
                presentacion.mostrar_radar(radar, 400)
        except (OSError, ValueError, OverflowError) as error:
            self.fail(f"una sola fecha rara tumba todo el radar: {error!r}")
        self.assertIn("Noticia normal", salida.getvalue())


LUNES = datetime.date(2026, 12, 14)
MARTES = datetime.date(2026, 12, 15)


class TestEjecutarPorra(unittest.TestCase):
    """Semana del 14 de diciembre de 2026 (W51), con un partido el lunes."""

    PARTIDO = {
        "id": "espn-1", "local": "Leeds", "visitante": "Everton", "liga": "eng.1",
        "competicion": "Premier League", "tematica": "premier", "tipo_deporte": "futbol",
        "fecha": datetime.datetime(2026, 12, 14, 12, tzinfo=datetime.timezone.utc),
        "terminado": True, "goles_local": "2", "goles_visitante": "0",
    }

    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.ruta = os.path.join(temporal.name, "porra.json")
        estado = porra.estado_vacio()
        estado["temporada"] = "2026-27"
        estado["ultima_semana_abierta"] = "2026-W50"
        estado["semana_actual"] = {
            "semana": "2026-W50", "inicio": "2026-12-07", "fin": "2026-12-13",
            "resultados": [{"id": "viejo", "tematica": "resto", "estado": "acierto"}],
        }
        porra.guardar(estado, self.ruta)

    def ejecutar(self, hoy, enviar_mensaje=None, no_guardar=False):
        argumentos = SimpleNamespace(
            porra_archivo=self.ruta, porra_forzar_apertura=False,
            telegram=True, no_guardar=no_guardar,
        )
        voto = {"options": [{"voter_count": 1}, {"voter_count": 0}, {"voter_count": 0}]}
        salida = io.StringIO()
        with mock.patch.object(
            porra, "partidos_de_la_semana", return_value=([self.PARTIDO], [])
        ), mock.patch.object(
            porra, "_resultado_real", return_value=(self.PARTIDO, None)
        ), mock.patch(
            "noticias.telegram_envio.cerrar_encuesta", return_value=voto
        ), mock.patch(
            "noticias.telegram_envio.enviar_encuesta", return_value={"message_id": 7}
        ) as encuestas, mock.patch(
            "noticias.telegram_envio.enviar_mensaje", side_effect=enviar_mensaje
        ) as mensajes, mock.patch("noticias.time.sleep"), redirect_stdout(salida):
            correcto = noticias.ejecutar_porra(argumentos, {}, hoy)
        self.encuestas, self.mensajes = encuestas, mensajes
        self.salida = salida.getvalue()
        self.assertTrue(correcto)
        return porra.cargar(self.ruta)[0]

    @staticmethod
    def telegram_caido(*_args, **_kwargs):
        raise noticias.telegram_envio.ErrorTelegram("sin conexión")

    def test_no_guardar_no_toca_el_estado(self):
        antes = porra.cargar(self.ruta)[0]
        self.assertEqual(self.ejecutar(LUNES, no_guardar=True), antes)

    def test_si_falla_el_balance_se_conserva_para_manana(self):
        estado = self.ejecutar(LUNES, enviar_mensaje=self.telegram_caido)
        self.assertIn("no se pudo enviar el resumen", self.salida)
        self.assertIn("no se pudo enviar la cabecera semanal", self.salida)
        self.assertEqual(estado["semana_actual"]["semana"], "2026-W50")
        self.assertEqual(estado["ultima_semana_abierta"], "2026-W50")
        self.assertEqual(len(estado["pendientes"]), 1)

    def test_el_rescate_del_martes_no_pierde_el_partido_del_lunes(self):
        # El lunes falla el envío del balance. El martes se reintenta y a la vez
        # se cierra el partido del lunes, que ya es de la semana nueva: tiene que
        # contar en el balance de esa semana.
        self.ejecutar(LUNES, enviar_mensaje=self.telegram_caido)
        estado = self.ejecutar(MARTES)

        self.assertIn("Semana 50", self.mensajes.call_args_list[0].args[0])
        self.encuestas.assert_not_called()  # la encuesta ya estaba abierta
        self.assertEqual(estado["semana_actual"]["semana"], "2026-W51")
        self.assertEqual(estado["acumulado"]["global"]["aciertos"], 1)
        self.assertEqual(
            [r["id"] for r in estado["semana_actual"]["resultados"]], ["espn-1"]
        )


if __name__ == "__main__":
    unittest.main()
