"""Pruebas de los filtros opcionales por fuente del modo radar."""

import unittest

import noticias


FUENTE = {
    "nombre": "Fuente de prueba",
    "url": "https://example.com/feed",
    "idioma": "es",
    "tipo": "actualidad",
}

NOTICIA = {
    "titulo": "Real Madrid gana el partido",
    "enlace": "https://example.com/noticias/real-madrid",
}


def fuente_con(**cambios):
    """Devuelve una copia de FUENTE con los campos indicados cambiados."""
    fuente = dict(FUENTE)
    fuente.update(cambios)
    return fuente


class TestEstaExcluida(unittest.TestCase):
    def test_coincide_en_enlace(self):
        noticia = {
            "titulo": "Otra noticia distinta",
            "enlace": "https://example.com/real-madrid",
        }

        self.assertTrue(noticias.esta_excluida(noticia, ["real-madrid"]))

    def test_coincide_en_titulo(self):
        noticia = {
            "titulo": "Real Madrid gana el partido",
            "enlace": "https://example.com/otra",
        }

        self.assertTrue(noticias.esta_excluida(noticia, ["real madrid"]))

    def test_no_distingue_mayusculas(self):
        noticia = {
            "titulo": "ÚLTIMA HORA: Mbappé marca",
            "enlace": "https://example.com/otra",
        }

        self.assertTrue(noticias.esta_excluida(noticia, ["mbappé"]))

    def test_sin_coincidencia(self):
        self.assertFalse(noticias.esta_excluida(NOTICIA, ["baloncesto"]))

    def test_lista_vacia(self):
        self.assertFalse(noticias.esta_excluida(NOTICIA, []))

    def test_campo_ausente(self):
        self.assertFalse(noticias.esta_excluida(NOTICIA, None))


class TestValidarFuenteMax(unittest.TestCase):
    def test_rechaza_cero(self):
        problema = noticias.validar_fuente(fuente_con(max=0))

        self.assertIsNotNone(problema)
        self.assertIn(FUENTE["nombre"], problema)
        self.assertIn("max", problema)

    def test_rechaza_negativo(self):
        problema = noticias.validar_fuente(fuente_con(max=-2))

        self.assertIsNotNone(problema)
        self.assertIn(FUENTE["nombre"], problema)
        self.assertIn("max", problema)

    def test_rechaza_texto(self):
        problema = noticias.validar_fuente(fuente_con(max="3"))

        self.assertIsNotNone(problema)
        self.assertIn(FUENTE["nombre"], problema)
        self.assertIn("max", problema)

    def test_rechaza_true(self):
        problema = noticias.validar_fuente(fuente_con(max=True))

        self.assertIsNotNone(problema)
        self.assertIn(FUENTE["nombre"], problema)
        self.assertIn("max", problema)

    def test_rechaza_false(self):
        problema = noticias.validar_fuente(fuente_con(max=False))

        self.assertIsNotNone(problema)
        self.assertIn(FUENTE["nombre"], problema)
        self.assertIn("max", problema)

    def test_acepta_entero_positivo(self):
        self.assertIsNone(noticias.validar_fuente(fuente_con(max=2)))


class TestValidarFuenteExcluir(unittest.TestCase):
    def test_rechaza_si_no_es_lista(self):
        problema = noticias.validar_fuente(
            fuente_con(excluir="real madrid")
        )

        self.assertIsNotNone(problema)
        self.assertIn(FUENTE["nombre"], problema)
        self.assertIn("excluir", problema)

    def test_rechaza_textos_vacios(self):
        problema = noticias.validar_fuente(fuente_con(excluir=["ok", "  "]))

        self.assertIsNotNone(problema)
        self.assertIn(FUENTE["nombre"], problema)
        self.assertIn("excluir", problema)

    def test_rechaza_elementos_que_no_son_texto(self):
        problema = noticias.validar_fuente(fuente_con(excluir=["ok", 3]))

        self.assertIsNotNone(problema)
        self.assertIn(FUENTE["nombre"], problema)
        self.assertIn("excluir", problema)

    def test_acepta_campo_ausente(self):
        self.assertIsNone(noticias.validar_fuente(FUENTE))

    def test_acepta_lista_vacia(self):
        self.assertIsNone(noticias.validar_fuente(fuente_con(excluir=[])))


if __name__ == "__main__":
    unittest.main()
