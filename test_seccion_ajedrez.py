"""Tests de la sección ajedrez (sin red: ctx falso con datos de ejemplo)."""

import datetime
import unittest
import urllib.parse

import telegram_texto
from secciones import ajedrez, comun


# Basado en la respuesta real de https://lichess.org/api/puzzle/daily (21/12/2026).
DIARIO = {
    "game": {"id": "WcA13kAD", "perf": {"key": "rapid", "name": "Rapid"},
             "pgn": "d4 d5 Bf4 Nf6"},
    "puzzle": {
        "id": "zEkxA",
        "rating": 2022,
        "plays": 36387,
        "solution": ["c1c5", "a5c7", "c5c6", "c7c6", "b2c2", "c6c2", "b1c2"],
        "themes": ["middlegame", "advantage", "veryLong", "pin", "fork"],
        "fen": "2kr3r/pp2Qp2/2b2P2/q1p4p/8/4P3/PR2B3/1KR5 w - - 1 1",
        "lastMove": "g2c6",
        "initialPly": 59,
    },
}


def ctx_falso(respuesta):
    hoy = datetime.date(2026, 12, 21)
    return {
        "hoy": hoy,
        "ahora": datetime.datetime.combine(hoy, datetime.time(15, 17)),
        "momento": "tarde",
        "descargar_json": lambda url: respuesta,
        "descargar_texto": lambda url: (None, "no se usa"),
        "opciones": {},
        "seguidos": [],
    }


def copia(**cambios):
    """DIARIO con cambios en "puzzle" (sin tocar el original)."""
    datos = {"game": dict(DIARIO["game"]), "puzzle": dict(DIARIO["puzzle"])}
    datos["puzzle"].update(cambios)
    return datos


class AjedrezTest(unittest.TestCase):
    def test_caso_normal(self):
        resultado = ajedrez.generar(ctx_falso((DIARIO, None)))
        texto = resultado["texto"]
        self.assertIn("dificultad 2022", texto)
        self.assertIn("<i>medio juego, ventaja, muy largo, clavada</i>", texto)
        self.assertNotIn("ataque doble", texto)  # máximo 4 temas
        self.assertIn("Juegan las <b>blancas</b>", texto)
        self.assertIn("partida rápida", texto)
        self.assertIn('<a href="https://lichess.org/training/zEkxA">', texto)
        self.assertIn("<tg-spoiler>c1-c5, a5-c7, c5-c6, c7-c6, b2-c2, c6-c2, b1-c2"
                      "</tg-spoiler>", texto)
        self.assertEqual(resultado["avisos"], [])
        # La imagen lleva el FEN codificado, el color y la última jugada.
        imagen = urllib.parse.urlsplit(resultado["imagen"])
        parametros = urllib.parse.parse_qs(imagen.query)
        self.assertEqual(imagen.netloc, "lichess1.org")
        self.assertEqual(parametros["fen"], [DIARIO["puzzle"]["fen"]])
        self.assertEqual(parametros["color"], ["white"])
        self.assertEqual(parametros["lastMove"], ["g2c6"])
        self.assertNotIn(" ", resultado["imagen"])

    def test_cabe_en_un_caption(self):
        # Se mide como lo hace el motor: título en negrita + texto visible.
        # Caso difícil: solución larguísima y temas con nombres largos.
        datos = copia(solution=["e7e8q", "a1a2"] * 15,
                      themes=["queensideAttack", "discoveredAttack", "capturingDefender",
                              "kingsideAttack"])
        for respuesta in (DIARIO, datos):
            texto = ajedrez.generar(ctx_falso((respuesta, None)))["texto"]
            bloque = f"<b>{comun.escapar(ajedrez.TITULO)}</b>\n{texto}"
            self.assertLessEqual(telegram_texto.longitud_visible_html(bloque),
                                 telegram_texto.LIMITE_CAPTION)

    def test_imagen_valida_para_el_motor(self):
        # El FEN lleva espacios y barras: deben ir codificados (%20, %2F) para
        # que comun.url_segura acepte la URL y el motor no descarte la foto.
        imagen = ajedrez.generar(ctx_falso((DIARIO, None)))["imagen"]
        self.assertEqual(comun.url_segura(imagen), imagen)
        self.assertIn("%20w%20", imagen)
        self.assertIn("%2F", imagen)

    def test_spoiler_bien_formado(self):
        texto = ajedrez.generar(ctx_falso((DIARIO, None)))["texto"]
        self.assertEqual(texto.count("<tg-spoiler>"), 1)
        self.assertEqual(texto.count("</tg-spoiler>"), 1)
        self.assertLess(texto.index("<tg-spoiler>"), texto.index("</tg-spoiler>"))
        # La solución (y solo ella) va dentro del spoiler.
        dentro = texto.split("<tg-spoiler>")[1].split("</tg-spoiler>")[0]
        self.assertNotIn("<", dentro)
        self.assertNotIn("c1-c5", texto.split("<tg-spoiler>")[0])

    def test_tipos_inesperados_no_rompen(self):
        datos = copia(rating=True, themes="mate", lastMove=["g2c6"])
        datos["game"] = {"perf": {"key": ["rapid"]}}
        resultado = ajedrez.generar(ctx_falso((datos, None)))
        self.assertNotIn("dificultad", resultado["texto"])
        self.assertNotIn("partida", resultado["texto"])
        self.assertNotIn("lastMove", resultado["imagen"])

    def test_juegan_negras_y_tablero_girado(self):
        datos = copia(fen="2kr3r/pp2Qp2/2b2P2/q1p4p/8/4P3/PR2B3/1KR5 b - - 1 1")
        resultado = ajedrez.generar(ctx_falso((datos, None)))
        self.assertIn("Juegan las <b>negras</b>", resultado["texto"])
        self.assertIn("color=black", resultado["imagen"])

    def test_sin_fen_sale_sin_imagen(self):
        datos = copia(fen=None, initialPly=60)
        resultado = ajedrez.generar(ctx_falso((datos, None)))
        self.assertNotIn("imagen", resultado)
        # Sin FEN, el turno se deduce de initialPly (61 medias jugadas → negras).
        self.assertIn("Juegan las <b>negras</b>", resultado["texto"])
        self.assertIn("sin FEN", resultado["avisos"][0])

    def test_red_caida(self):
        resultado = ajedrez.generar(ctx_falso((None, "HTTP 429")))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["Lichess: HTTP 429"])

    def test_datos_mal_formados(self):
        for datos in ([], {}, {"puzzle": "x"}, copia(id="../malo"),
                      copia(solution=["c1c5", "<b>"]), copia(solution=[])):
            resultado = ajedrez.generar(ctx_falso((datos, None)))
            self.assertIsNone(resultado["texto"], datos)
            self.assertTrue(resultado["avisos"])
        # Un FEN con caracteres raros no se usa para la imagen.
        self.assertIsNone(ajedrez.url_tablero({"fen": "<script> w - - 0 1"}, "blancas"))

    def test_escapa_html(self):
        datos = copia(themes=["<b>raro</b>", "pin"])
        texto = ajedrez.generar(ctx_falso((datos, None)))["texto"]
        self.assertIn("&lt;b&gt;raro&lt;/b&gt;, clavada", texto)
        self.assertNotIn("<b>raro", texto)


if __name__ == "__main__":
    unittest.main()
