"""Validación independiente de las novedades (todo menos la web), sin red."""

import copy
import io
import json
import os
import random
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from unittest import mock

import descripciones
import formato_telegram
import fuentes
import motor_secciones
import noticias
import telegram_envio
import telegram_texto
import turnos
from secciones import clima_espacial, ia_tendencias, mas_jugados, mercados, proximos_partidos

YOUTUBE = "https://www.youtube.com/watch?v=x"


class Etiquetas(HTMLParser):
    """Falla si una etiqueta no se cierra o se cierra en otro orden."""

    def __init__(self, texto):
        super().__init__()
        self.abiertas = []
        self.feed(texto)
        self.close()
        if self.abiertas:
            raise AssertionError(f"sin cerrar: {self.abiertas}")

    def handle_starttag(self, tag, attrs):
        self.abiertas.append(tag)

    def handle_endtag(self, tag):
        if not self.abiertas or self.abiertas.pop() != tag:
            raise AssertionError(f"mal cerrada: {tag}")


def noticia(titulo, **extra):
    return {"titulo": titulo, "enlace": "https://x.es/a", "fuente": "Medio",
            "fecha": None, "descripcion": "", "imagen": None, **extra}


class TestEnvioCompleto(unittest.TestCase):
    """noticias.main() con Telegram simulado a nivel de petición."""

    CHAT = "-1009876543210"
    TOKEN = "111:SECRETO"

    def ejecutar(self, *opciones, falla=lambda numero, metodo: False, porra=None):
        peticiones = []

        def peticion(metodo, datos, _credenciales, _timeout=15):
            peticiones.append((metodo, datos))
            if falla(len(peticiones), metodo):
                raise telegram_envio.ErrorTelegram("HTTP 500: Internal Server Error")
            return {"message_id": 500 + len(peticiones)}

        config = {"categorias": {"a": {"titulo": "Cat A", "fuentes": []}},
                  "portada": {"activa": True, "web": "https://a.b/c/"}}
        radar = {"categorias": [{"id": "a", "titulo": "Cat A", "noticias": [
                    noticia("Uno", imagen="https://x.es/f.jpg"), noticia("Dos")]}],
                 "resumen": {"fuentes_consultadas": 1, "con_error": 0},
                 "avisos": [], "dormidas": []}
        seccion = {"tipo": "texto", "categoria": "secciones", "noticias": [],
                   "texto": "<b>Sección</b>", "obligatoria": False}
        salida = io.StringIO()
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "config.json")
            with open(ruta, "w", encoding="utf-8") as archivo:
                json.dump(config, archivo)
            argv = ["noticias.py", "--telegram", "--sin-historial", "--config", ruta,
                    "--porra-archivo", os.path.join(carpeta, "porra.json"),
                    "--momento", "noche", *opciones]
            credenciales = {"TELEGRAM_BOT_TOKEN": self.TOKEN, "TELEGRAM_CHAT_ID": self.CHAT}
            with mock.patch.object(sys, "argv", argv), \
                 mock.patch("noticias.validar_config", return_value=config["categorias"]), \
                 mock.patch("noticias.construir_radar", return_value=radar), \
                 mock.patch("noticias.ejecutar_secciones", return_value=([], [seccion])), \
                 mock.patch("noticias.ejecutar_porra", side_effect=porra), \
                 mock.patch("noticias.telegram_envio.leer_credenciales",
                            return_value=credenciales), \
                 mock.patch("telegram_envio._peticion", side_effect=peticion), \
                 mock.patch("telegram_envio.time.sleep"), redirect_stdout(salida):
                codigo = noticias.main()
            # Lo mismo que hace el workflow: la salida va a radar.log.
            log = os.path.join(carpeta, "radar.log")
            with open(log, "w", encoding="utf-8") as archivo:
                archivo.write(salida.getvalue())
            enviados = turnos.contar_enviados(log)
        self.assertNotIn("9876543210", salida.getvalue())
        self.assertNotIn("SECRETO", salida.getvalue())
        return codigo, enviados, peticiones

    def test_si_falla_la_portada_suena_el_siguiente_y_no_se_edita(self):
        codigo, enviados, peticiones = self.ejecutar(falla=lambda n, _m: n == 1)
        self.assertEqual(codigo, 0)  # la portada no es obligatoria
        self.assertEqual(enviados, 3)
        self.assertFalse(peticiones[1][1]["disable_notification"])
        self.assertTrue(peticiones[2][1]["disable_notification"])
        self.assertNotIn("editMessageText", [m for m, _ in peticiones])

    def test_foto_rechazada_se_enlaza_a_su_texto_de_respaldo(self):
        _, _, peticiones = self.ejecutar(falla=lambda _n, m: m == "sendPhoto")
        # 1 portada, 2 foto rechazada, 3 texto de respaldo (id 503).
        self.assertEqual(peticiones[-1][0], "editMessageText")
        self.assertIn('/503">Cat A</a>', peticiones[-1][1]["text"])

    def test_si_no_sale_nada_el_turno_queda_para_reintentar(self):
        codigo, enviados, _ = self.ejecutar(falla=lambda *_: True)
        self.assertEqual((codigo, enviados), (1, 0))

    def test_una_porra_rota_no_cambia_el_recuento(self):
        codigo, enviados, peticiones = self.ejecutar("--porra", porra=RuntimeError("x"))
        self.assertEqual((codigo, enviados), (1, 4))
        self.assertEqual(peticiones[-1][0], "editMessageText")

    def test_solo_secciones_no_lleva_portada(self):
        codigo, enviados, peticiones = self.ejecutar("--solo-secciones")
        self.assertEqual((codigo, enviados), (0, 1))
        self.assertEqual([d["text"] for _, d in peticiones], ["<b>Sección</b>"])


class TestTurnosConFallosAlAzar(unittest.TestCase):
    def test_nunca_sale_dos_veces_el_mismo_turno(self):
        # Dos meses con ejecuciones retrasadas o descartadas y cierres de todo tipo.
        azar = random.Random(7)
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "turno.json")
            turnos.escribir(ruta, "2025-01-01-noche", "enviado", 1)
            entregados, intentos = [], {}
            ahora = datetime(2026, 1, 1, 5)
            while ahora < datetime(2026, 3, 1):
                momento, _ = turnos.reservar(ruta, ahora)
                if momento:
                    clave = turnos.leer(ruta)["turno"]
                    intentos[clave] = intentos.get(clave, 0) + 1
                    # El día de las secciones es el mismo que el del turno.
                    hoy = motor_secciones.crear_contexto(ahora=ahora, momento=momento)["hoy"]
                    self.assertEqual(clave, f"{hoy.isoformat()}-{momento}")
                    enviados = azar.choice([40, 1, 0, None])
                    turnos.cerrar(ruta, enviados)
                    if enviados != 0:
                        entregados.append(clave)
                ahora += timedelta(minutes=20 * azar.choice([1, 1, 1, 2, 9, 30]))
        self.assertGreater(len(entregados), 25)
        self.assertEqual(len(entregados), len(set(entregados)))
        self.assertLessEqual(max(intentos.values()), turnos.MAX_INTENTOS)


class TestFormatoAlAzar(unittest.TestCase):
    def test_nunca_se_parte_el_html_ni_se_pasan_los_limites(self):
        azar = random.Random(3)
        trozos = ["a", "ñ", "😀", "<b>", "&", "&amp;", '"', " ", "\n\n", "</blockquote>", "palabra "]
        limites = {"foto": telegram_texto.LIMITE_CAPTION}
        for _ in range(30):
            def texto(maximo):
                return "".join(azar.choices(trozos, k=azar.randint(0, maximo)))
            lista = [noticia(texto(azar.choice([10, 900])), descripcion=texto(azar.choice([60, 900])),
                             seguido=azar.random() < 0.3,
                             imagen=azar.choice([None, "https://x.es/f.jpg"]))
                     for _ in range(azar.randint(1, 5))]
            radar = {"categorias": [{"id": "a", "titulo": "A & <b>", "noticias": lista}],
                     "resumen": {"fuentes_consultadas": 1, "con_error": 0}}
            for mensaje in formato_telegram.formatear_radar(
                    radar, azar.choice([200, 400, 5000]), str):
                visible = mensaje.get("caption", mensaje["texto"])
                Etiquetas(visible)
                Etiquetas(mensaje["texto"])
                self.assertLessEqual(
                    telegram_texto.longitud_visible_html(visible),
                    limites.get(mensaje["tipo"], telegram_texto.LIMITE_TEXTO))
                self.assertLessEqual(telegram_texto.longitud_visible_html(mensaje["texto"]),
                                     telegram_texto.LIMITE_TEXTO)


class TestEstaContenido(unittest.TestCase):
    def test_igual_que_la_expresion_regular_de_antes(self):
        azar = random.Random(1)
        letras = "ab_ .ñ²\u0301٣Ⅷ-😀"
        for _ in range(6000):
            texto = "".join(azar.choices(letras, k=azar.randint(0, 4)))
            otro = "".join(azar.choices(letras, k=azar.randint(0, 12)))
            antes = texto == otro or re.search(
                r"(?<!\w)" + re.escape(texto) + r"(?!\w)", otro) is not None
            self.assertEqual(fuentes._esta_contenido(texto, otro), antes, (texto, otro))


class TestResumenDelVideo(unittest.TestCase):
    RAYA = "━" * 24

    def test_un_titular_de_publicidad_no_es_el_resumen(self):
        # Forma de un vídeo real de MoureDev (feed del 2026-12-23): el resumen y
        # un enlace van en el mismo párrafo, y lo que se acaba enseñando es el
        # titular de la publicidad.
        texto = ("Monta un equipo de agentes desde cero, paso a paso.\n"
                 f"📝 Apuntes en PDF: https://a.b/c\n\n{self.RAYA}\n"
                 f"🚀 ACADEMIA PRO - Mi campus de estudiantes\n{self.RAYA}\n"
                 "🤘 Aprende fundamentos → https://a.b/\n▸ Cursos y mentorías")
        self.assertNotIn("ACADEMIA PRO", descripciones.resumen_del_video(texto))

    def test_un_taco_con_asteriscos_no_corta_la_descripcion(self):
        texto = "El grito de p***** en el estadio y todo lo que pasó después del partido."
        self.assertIn("después del partido", descripciones.resumen_del_video(texto))


def yahoo(*cierres, desfase=3600, moneda="EUR"):
    """Respuesta de Yahoo con [(datetime UTC, precio), ...]."""
    return {"chart": {"result": [{
        "meta": {"currency": moneda, "gmtoffset": desfase},
        "timestamp": [int(c.replace(tzinfo=timezone.utc).timestamp()) for c, _ in cierres],
        "indicators": {"quote": [{"close": [p for _, p in cierres]}]}}]}}


class TestMercados(unittest.TestCase):
    def pie(self, hoy, ibex, bitcoin):
        texto = mercados.generar({
            "hoy": hoy,
            "opciones": {"valores": [["^IBEX", "IBEX"], ["BTC-EUR", "Bitcoin"]]},
            "descargar_json": lambda url: (bitcoin if "BTC" in url else ibex, None),
        })["texto"]
        return texto.splitlines()[-1]

    def test_en_festivo_no_se_fecha_la_bolsa_en_un_dia_que_no_abrio(self):
        # Navidad de 2026 (viernes): el IBEX cerró el 24; el bitcoin no descansa.
        pie = self.pie(
            date(2026, 12, 25),
            yahoo((datetime(2026, 12, 23, 8), 19000), (datetime(2026, 12, 24, 8), 19100)),
            yahoo((datetime(2026, 12, 24), 44000), (datetime(2026, 12, 25), 45000), desfase=0))
        self.assertNotIn("Datos del viernes 25", pie)

    def test_la_noche_retrasada_no_lleva_fecha_de_manana(self):
        # Turno de noche del 23 que sale a las 02:00 del 24: Yahoo ya abrió el
        # día 24 del bitcoin (UTC).
        pie = self.pie(
            date(2026, 12, 23),
            yahoo((datetime(2026, 12, 22, 8), 19000), (datetime(2026, 12, 23, 8), 19100)),
            yahoo((datetime(2026, 12, 23), 44000), (datetime(2026, 12, 24), 44010), desfase=0))
        self.assertNotIn("jueves 24", pie)


class TestClimaEspacial(unittest.TestCase):
    def test_solo_asteroides_de_las_proximas_48_horas(self):
        ahora = datetime(2026, 12, 24, 0, 30, tzinfo=timezone.utc)
        datos = {"fields": ["des", "cd", "dist", "h"],
                 "data": [["2026 AB", "2026-Dec-26 23:00", "0.001", "28"]]}
        ctx = {"ahora": ahora, "descargar_json": lambda url: (datos if "cad.api" in url else [], None)}
        self.assertIsNone(clima_espacial.generar(ctx))  # faltan 70 horas


class TestDatosRaros(unittest.TestCase):
    """Respuestas de API con trozos cambiados o borrados al azar."""

    PARTIDO = {"date": "2026-12-25T20:00Z", "league": {"name": "X"}, "competitions": [{
        "date": "2026-12-25T20:00Z", "competitors": [
            {"homeAway": "home", "team": {"id": "86", "displayName": "RM"}},
            {"homeAway": "away", "team": {"id": "1", "displayName": "<b>&"}}]}]}
    BASES = {
        mercados: [yahoo((datetime(2026, 12, 22, 8), 10), (datetime(2026, 12, 23, 8), 11))],
        proximos_partidos: [{"events": [PARTIDO]}],
        ia_tendencias: [[{"id": "a/<b>", "likes": 3, "downloads": 5, "pipeline_tag": "x"}],
                        [{"paper": {"id": "1", "title": "<t>", "upvotes": 4}}]],
        clima_espacial: [{"fields": ["des", "cd", "dist", "h"],
                          "data": [["<b>", "2026-Dec-25 23:00", "0.001", "28"]]},
                         [{"time_tag": "2026-12-24T03:00:00", "kp": 8.33}]],
        mas_jugados: [{"response": {"ranks": [{"rank": 1, "appid": 730, "last_week_rank": 2,
                                               "peak_in_game": 9}]}},
                      {"730": {"data": {"name": "<CS>"}}}],
    }
    RAROS = (None, [], {}, "x", "", 0, -1, True, float("nan"), float("inf"), [None], [{}], "9" * 400)

    def mutar(self, dato, azar):
        if azar.random() < 0.08:
            return copy.deepcopy(azar.choice(self.RAROS))
        if isinstance(dato, dict):
            return {k: self.mutar(v, azar) for k, v in dato.items() if azar.random() > 0.03}
        if isinstance(dato, list):
            return [self.mutar(v, azar) for v in dato]
        return dato

    def test_ni_excepciones_ni_html_roto(self):
        azar = random.Random(5)
        for modulo, bases in self.BASES.items():
            con_texto = 0
            for _ in range(150):
                resultado = modulo.generar({
                    "hoy": date(2026, 12, 24), "ahora": datetime(2026, 12, 24, 1, 30),
                    "momento": "noche", "opciones": {},
                    "descargar_json": lambda _u: (self.mutar(azar.choice(bases), azar), None)})
                self.assertTrue(motor_secciones._resultado_valido(resultado))
                if resultado and resultado["texto"]:
                    con_texto += 1
                    Etiquetas(resultado["texto"])
            self.assertGreater(con_texto, 0, modulo.ID)


if __name__ == "__main__":
    unittest.main()
