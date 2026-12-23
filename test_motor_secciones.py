"""Tests del motor de secciones, de la sección del tiempo y del quiz."""

import types
import unittest
from datetime import date, datetime
from unittest import mock

import motor_secciones
import telegram_envio
import telegram_texto
from secciones import comun, tiempo


def seccion_falsa(id_, momentos=("manana",), orden=50, dias=None, generar=None):
    """Crea un módulo de sección mínimo para probar el motor."""
    modulo = types.SimpleNamespace(
        ID=id_,
        TITULO=f"Título {id_}",
        DESCRIPCION=f"Descripción {id_}",
        MOMENTOS=momentos,
        ORDEN=orden,
        DIAS_SEMANA=dias,
    )
    modulo.generar = generar or (lambda ctx: {"texto": f"cuerpo {id_}"})
    return modulo


class TestMomento(unittest.TestCase):
    def test_franjas(self):
        self.assertEqual(motor_secciones.momento_de(datetime(2026, 1, 1, 7, 17)), "manana")
        self.assertEqual(motor_secciones.momento_de(datetime(2026, 1, 1, 15, 17)), "tarde")
        self.assertEqual(motor_secciones.momento_de(datetime(2026, 1, 1, 23, 17)), "noche")


class TestNocheRetrasada(unittest.TestCase):
    def test_noche_pasada_la_medianoche_es_del_dia_anterior(self):
        ctx = motor_secciones.crear_contexto(ahora=datetime(2026, 12, 21, 0, 40), momento="noche")
        self.assertEqual(ctx["hoy"], date(2026, 12, 20))  # sigue siendo domingo

    def test_noche_normal_y_manana_temprano(self):
        ctx = motor_secciones.crear_contexto(ahora=datetime(2026, 12, 20, 23, 17), momento="noche")
        self.assertEqual(ctx["hoy"], date(2026, 12, 20))
        ctx = motor_secciones.crear_contexto(ahora=datetime(2026, 12, 21, 0, 40), momento="manana")
        self.assertEqual(ctx["hoy"], date(2026, 12, 21))


class TestDescubrir(unittest.TestCase):
    def test_descubre_tiempo_y_no_comun(self):
        disponibles, problemas = motor_secciones.descubrir()
        self.assertIn("tiempo", disponibles)
        self.assertNotIn("comun", disponibles)
        self.assertEqual(problemas, [])

    def test_orden_por_orden_e_id(self):
        disponibles, _ = motor_secciones.descubrir()
        ordenes = [(getattr(m, "ORDEN", 100), m.ID) for m in disponibles.values()]
        self.assertEqual(ordenes, sorted(ordenes))


class TestSeleccionar(unittest.TestCase):
    def setUp(self):
        self.disponibles = {
            "a": seccion_falsa("a", ("manana",), 1),
            "b": seccion_falsa("b", ("noche",), 2),
            "c": seccion_falsa("c", ("manana",), 3, dias=(0,)),
        }

    def test_auto_por_momento_y_dia(self):
        lunes = date(2026, 12, 21)
        martes = date(2026, 12, 22)
        elegidas, _ = motor_secciones.seleccionar(self.disponibles, "auto", "manana", lunes)
        self.assertEqual([m.ID for m in elegidas], ["a", "c"])
        elegidas, _ = motor_secciones.seleccionar(self.disponibles, "auto", "manana", martes)
        self.assertEqual([m.ID for m in elegidas], ["a"])

    def test_todas_y_lista(self):
        elegidas, _ = motor_secciones.seleccionar(self.disponibles, "todas", "tarde", date.today())
        self.assertEqual(len(elegidas), 3)
        elegidas, problemas = motor_secciones.seleccionar(
            self.disponibles, "b, a ,zzz", "tarde", date.today()
        )
        self.assertEqual([m.ID for m in elegidas], ["a", "b"])
        self.assertEqual(problemas, ["no existe la sección 'zzz'"])

    def test_desactivadas(self):
        lunes = date(2026, 12, 21)
        elegidas, _ = motor_secciones.seleccionar(self.disponibles, "auto", "manana", lunes, ["a"])
        self.assertEqual([m.ID for m in elegidas], ["c"])
        elegidas, _ = motor_secciones.seleccionar(self.disponibles, "todas", "manana", lunes, ["a"])
        self.assertEqual([m.ID for m in elegidas], ["b", "c"])
        # Por su ID se puede seguir pidiendo.
        elegidas, _ = motor_secciones.seleccionar(self.disponibles, "a", "manana", lunes, ["a"])
        self.assertEqual([m.ID for m in elegidas], ["a"])

    def test_desactivadas_de_config(self):
        self.assertEqual(
            motor_secciones.desactivadas_de_config({"secciones": {"desactivadas": ["x", 3, " y "]}}),
            ["x", "y"],
        )
        self.assertEqual(motor_secciones.desactivadas_de_config({"secciones": {"desactivadas": "x"}}), [])
        self.assertEqual(motor_secciones.desactivadas_de_config({}), [])

    def test_vacio(self):
        self.assertEqual(motor_secciones.seleccionar(self.disponibles, "", "manana", date.today()), ([], []))


class TestEjecutar(unittest.TestCase):
    def ctx(self, **opciones):
        return motor_secciones.crear_contexto(
            ahora=datetime(2026, 12, 21, 7, 17),
            opciones=opciones,
            descargar_json=lambda url: (None, "sin red"),
            descargar_texto=lambda url: (None, "sin red"),
        )

    def test_aisla_errores_y_formas_incorrectas(self):
        def rota(ctx):
            raise ValueError("boom")

        modulos = [
            seccion_falsa("buena"),
            seccion_falsa("rota", generar=rota),
            seccion_falsa("rara", generar=lambda ctx: "texto suelto"),
            seccion_falsa("vacia", generar=lambda ctx: None),
            seccion_falsa("aviso", generar=lambda ctx: {"texto": None, "avisos": ["caída"]}),
        ]
        resultados, avisos = motor_secciones.ejecutar(modulos, self.ctx())
        self.assertEqual([r["id"] for r in resultados], ["buena"])
        self.assertTrue(any("rota: error inesperado" in a for a in avisos))
        self.assertTrue(any("rara: devolvió" in a for a in avisos))
        self.assertIn("aviso: caída", avisos)

    def test_pasa_las_opciones_de_cada_seccion(self):
        vistas = {}

        def generar(ctx):
            vistas.update(ctx["opciones"])
            return {"texto": "ok"}

        motor_secciones.ejecutar([seccion_falsa("x", generar=generar)], self.ctx(x={"k": 1}))
        self.assertEqual(vistas, {"k": 1})

    def test_opciones_que_no_son_diccionario_se_ignoran(self):
        vistas = []

        def generar(ctx):
            vistas.append(ctx["opciones"])
            return {"texto": "ok"}

        resultados, avisos = motor_secciones.ejecutar(
            [seccion_falsa("x", generar=generar)], self.ctx(x="texto")
        )
        self.assertEqual(vistas, [{}])
        self.assertEqual(len(resultados), 1)
        self.assertTrue(any("no son un diccionario" in a for a in avisos))

    def test_imagen_insegura_se_descarta(self):
        modulo = seccion_falsa("foto", generar=lambda ctx: {"texto": "t", "imagen": "javascript:alert(1)"})
        resultados, _ = motor_secciones.ejecutar([modulo], self.ctx())
        self.assertIsNone(resultados[0]["imagen"])


class TestMensajes(unittest.TestCase):
    def resultado(self, id_, texto, imagen=None, encuestas=None):
        return {"id": id_, "titulo": f"T {id_}", "texto": texto, "imagen": imagen,
                "encuestas": encuestas or [], "segundos": 0}

    def test_agrupa_en_boletines_sin_pasar_limite(self):
        largo = "x" * 1500
        resultados = [self.resultado(str(i), largo) for i in range(5)]
        mensajes = motor_secciones.a_mensajes(resultados)
        self.assertGreater(len(mensajes), 1)
        for mensaje in mensajes:
            self.assertLessEqual(
                telegram_texto.longitud_visible_html(mensaje["texto"]),
                motor_secciones.LIMITE_BOLETIN,
            )
            self.assertFalse(mensaje["obligatoria"])

    def test_foto_y_quiz_al_final(self):
        quiz = {"pregunta": "¿?", "opciones": ["a", "b"], "correcta": 1}
        mensajes = motor_secciones.a_mensajes([
            self.resultado("t", "texto"),
            self.resultado("f", "foto", imagen="https://x.org/a.jpg"),
            self.resultado("q", "quiz", encuestas=[quiz]),
        ])
        tipos = [m["tipo"] for m in mensajes]
        self.assertEqual(tipos, ["texto", "foto", "texto", "encuesta"])
        self.assertEqual(mensajes[1]["imagen"], "https://x.org/a.jpg")
        self.assertEqual(mensajes[-1]["encuesta"], quiz)

    def test_foto_con_texto_largo_lleva_caption_corto(self):
        mensajes = motor_secciones.a_mensajes([
            self.resultado("f", "y" * 1500, imagen="https://x.org/a.jpg"),
        ])
        self.assertEqual([m["tipo"] for m in mensajes], ["foto", "texto"])
        self.assertLessEqual(telegram_texto.longitud_visible_html(mensajes[0]["caption"]), 1024)

    def test_seccion_enorme_se_recorta(self):
        mensajes = motor_secciones.a_mensajes([self.resultado("g", "<b>z</b> " * 3000)])
        self.assertLessEqual(
            telegram_texto.longitud_visible_html(mensajes[0]["texto"]),
            motor_secciones.LIMITE_SECCION,
        )

    def test_titulo_escapado(self):
        mensajes = motor_secciones.a_mensajes([
            {"id": "x", "titulo": "<script>", "texto": "a", "imagen": None, "encuestas": []}
        ])
        self.assertIn("&lt;script&gt;", mensajes[0]["texto"])


class TestComun(unittest.TestCase):
    def test_url_segura_y_enlace(self):
        self.assertIsNone(comun.url_segura("javascript:alert(1)"))
        self.assertIsNone(comun.url_segura('https://a.com/"x'))
        self.assertEqual(comun.url_segura(" https://a.com/x "), "https://a.com/x")
        self.assertEqual(comun.enlace("ftp://a", "<b>"), "&lt;b&gt;")
        self.assertIn('href="https://a.com/?a=1&amp;b=2"', comun.enlace("https://a.com/?a=1&b=2", "x"))

    def test_elegir_del_dia_es_estable(self):
        dia = date(2026, 12, 21)
        lista = list(range(100))
        self.assertEqual(comun.elegir_del_dia(lista, dia, "s"), comun.elegir_del_dia(lista, dia, "s"))
        self.assertIsNone(comun.elegir_del_dia([], dia))

    def test_numero_y_recortar(self):
        self.assertEqual(comun.numero(1234567.891, 1), "1.234.567,9")
        self.assertEqual(comun.numero("x"), "?")
        self.assertEqual(comun.recortar("uno dos tres cuatro", 10), "uno dos…")
        self.assertEqual(comun.fecha_legible(date(2026, 12, 21)), "lunes 21 de diciembre")


RESPUESTA_TIEMPO = {
    "daily": {
        "weather_code": [61, 0],
        "temperature_2m_max": [12.4, 18.6],
        "temperature_2m_min": [1.2, 5.0],
        "precipitation_probability_max": [80, 0],
        "uv_index_max": [2.0, 8.0],
        "wind_speed_10m_max": [20, 10],
    }
}


class TestTiempo(unittest.TestCase):
    def ctx(self, momento="manana", respuesta=RESPUESTA_TIEMPO, motivo=None, opciones=None):
        return {
            "hoy": date(2026, 12, 21),
            "momento": momento,
            "opciones": opciones or {},
            "descargar_json": lambda url: (None, motivo) if motivo else (respuesta, None),
        }

    def test_hoy_con_consejos(self):
        texto = tiempo.generar(self.ctx())["texto"]
        self.assertIn("Hoy, lunes 21 de diciembre", texto)
        self.assertIn("lluvia débil, 1° / 12°", texto)
        self.assertIn("paraguas", texto)
        self.assertIn("abrígate", texto)

    def test_noche_da_manana(self):
        texto = tiempo.generar(self.ctx("noche"))["texto"]
        self.assertIn("Mañana, martes 22 de diciembre", texto)
        self.assertIn("despejado", texto)
        self.assertIn("UV alto", texto)

    def test_red_caida(self):
        resultado = tiempo.generar(self.ctx(motivo="timeout"))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["Madrid: timeout"])

    def test_datos_raros(self):
        resultado = tiempo.generar(self.ctx(respuesta={"daily": {"weather_code": [1]}}))
        self.assertIsNone(resultado["texto"])

    def test_ciudades_validas_y_escapado(self):
        opciones = {"ciudades": [{"nombre": "<Lugo>", "lat": 43, "lon": -7.5}, {"nombre": "mal"}]}
        ciudades = tiempo.ciudades_validas(opciones)
        self.assertEqual(len(ciudades), 1)
        texto = tiempo.generar(self.ctx(opciones=opciones))["texto"]
        self.assertIn("&lt;Lugo&gt;", texto)
        self.assertEqual(tiempo.ciudades_validas({}), tiempo.CIUDADES_POR_DEFECTO)


class TestQuizTelegram(unittest.TestCase):
    CRED = {"TELEGRAM_BOT_TOKEN": "token-de-prueba", "TELEGRAM_CHAT_ID": "1"}

    def test_quiz_envia_type_y_correcta(self):
        with mock.patch.object(telegram_envio, "_peticion", return_value={}) as peticion:
            telegram_envio.enviar_encuesta("¿2+2?", ["3", "4"], self.CRED, correcta=1, explicacion="Fácil")
        datos = peticion.call_args[0][1]
        self.assertEqual(datos["type"], "quiz")
        # Lista desde la Bot API 9.6 (antes era el número "correct_option_id").
        self.assertEqual(datos["correct_option_ids"], [1])
        self.assertEqual(datos["explanation"], "Fácil")

    def test_quiz_correcta_invalida(self):
        for correcta in (2, -1, True, "1"):
            with self.assertRaises(telegram_envio.ErrorTelegram):
                telegram_envio.enviar_encuesta("¿?", ["a", "b"], self.CRED, correcta=correcta)

    def test_enviar_mensajes_con_encuesta(self):
        mensaje = {"tipo": "encuesta", "categoria": "secciones", "noticias": [], "texto": "¿?",
                   "obligatoria": False,
                   "encuesta": {"pregunta": "¿?", "opciones": ["a", "b"], "correcta": 0}}
        with mock.patch.object(telegram_envio, "_peticion", return_value={}) as peticion:
            resultados = telegram_envio.enviar_mensajes([mensaje], self.CRED, pausa=0)
        self.assertTrue(resultados[0]["ok"])
        self.assertEqual(resultados[0]["metodo"], "sendPoll")
        self.assertEqual(peticion.call_args[0][0], "sendPoll")

    def test_fallo_de_encuesta_no_es_obligatorio(self):
        mensaje = {"tipo": "encuesta", "obligatoria": False,
                   "encuesta": {"pregunta": "", "opciones": ["a"]}}
        resultados = telegram_envio.enviar_mensajes([mensaje], self.CRED, pausa=0)
        self.assertFalse(resultados[0]["ok"])
        self.assertFalse(resultados[0]["obligatoria"])


if __name__ == "__main__":
    unittest.main()
