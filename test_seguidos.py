"""Pruebas de la lista de seguidos y de la etiqueta ⭐."""

import io
import unittest
from contextlib import redirect_stdout

import formato_telegram
import noticias
import presentacion
import seguidos


DATOS = {
    "seguidos": {
        "jugadores": [
            {"nombre": "Luka Dončić", "buscar": ["Doncic"]},
            {"nombre": "Stephen Curry", "buscar": ["Curry"]},
        ],
        "equipos": [{"nombre": "Golden State Warriors", "buscar": ["Warriors"]}],
    }
}
LISTA, _ = seguidos.validar_seguidos(DATOS)


def noticia(titulo):
    return {
        "titulo": titulo,
        "enlace": f"https://ejemplo.es/{abs(hash(titulo))}",
        "fuente": "Medio",
        "categoria": "nba",
        "fecha": 1000,
        "descripcion": "",
        "imagen": None,
    }


class TestValidar(unittest.TestCase):
    def test_claves_normalizadas_y_tipos(self):
        self.assertEqual(
            LISTA,
            [
                {"nombre": "Luka Dončić", "tipo": "jugador", "claves": ["luka doncic", "doncic"]},
                {"nombre": "Stephen Curry", "tipo": "jugador", "claves": ["stephen curry", "curry"]},
                {
                    "nombre": "Golden State Warriors",
                    "tipo": "equipo",
                    "claves": ["golden state warriors", "warriors"],
                },
            ],
        )

    def test_es_opcional(self):
        self.assertEqual(seguidos.validar_seguidos({"categorias": {}}), ([], None))

    def test_errores(self):
        for malo in (
            {"seguidos": []},
            {"seguidos": {"jugadores": {}}},
            {"seguidos": {"jugadores": [{"nombre": ""}]}},
            {"seguidos": {"jugadores": ["Curry"]}},
            {"seguidos": {"equipos": [{"nombre": "X", "buscar": "Y"}]}},
            {"seguidos": {"equipos": [{"nombre": "X", "buscar": [" "]}]}},
        ):
            with self.subTest(malo=malo):
                lista, problema = seguidos.validar_seguidos(malo)
                self.assertIsNone(lista)
                self.assertIsInstance(problema, str)


class TestMencion(unittest.TestCase):
    def test_sin_tildes_ni_mayusculas(self):
        self.assertEqual(
            seguidos.mencionado_en("Exhibición de DONCIC ante los Celtics", LISTA),
            "Luka Dončić",
        )
        self.assertEqual(
            seguidos.mencionado_en("Luka Dončić, MVP del mes", LISTA), "Luka Dončić"
        )

    def test_palabra_completa(self):
        self.assertIsNone(seguidos.mencionado_en("Los Currys de la tienda", LISTA))
        self.assertEqual(
            seguidos.mencionado_en("Los Warriors ganan en Utah", LISTA),
            "Golden State Warriors",
        )

    def test_sin_mencion(self):
        self.assertIsNone(seguidos.mencionado_en("El Real Madrid gana", LISTA))
        self.assertIsNone(seguidos.mencionado_en(None, LISTA))


class TestMarcarRadar(unittest.TestCase):
    def test_marca_y_pone_primero_conservando_el_orden(self):
        radar = {
            "categorias": [
                {
                    "noticias": [
                        noticia("Uno"),
                        noticia("Curry anota 40"),
                        noticia("Dos"),
                        noticia("Doncic y los Lakers"),
                    ]
                }
            ]
        }

        seguidos.marcar_radar(radar, LISTA)

        lista = radar["categorias"][0]["noticias"]
        self.assertEqual(
            [n["titulo"] for n in lista],
            ["Curry anota 40", "Doncic y los Lakers", "Uno", "Dos"],
        )
        self.assertEqual(lista[0]["seguido"], "Stephen Curry")
        self.assertNotIn("seguido", lista[2])

    def test_sin_seguidos_no_cambia_nada(self):
        radar = {"categorias": [{"noticias": [noticia("Curry anota 40")]}]}

        seguidos.marcar_radar(radar, [])

        self.assertNotIn("seguido", radar["categorias"][0]["noticias"][0])

    def test_solo_marca_categorias_deportivas(self):
        radar = {
            "categorias": [
                {
                    "id": "videojuegos",
                    "noticias": [noticia("Dynasty Warriors llega en 2027")],
                },
                {
                    "id": "sorpresa",
                    "noticias": [noticia("La ciencia detrás del curry")],
                },
                {
                    "id": "nba",
                    "noticias": [noticia("Curry lidera a los Warriors")],
                },
            ]
        }

        seguidos.marcar_radar(radar, LISTA)

        self.assertNotIn("seguido", radar["categorias"][0]["noticias"][0])
        self.assertNotIn("seguido", radar["categorias"][1]["noticias"][0])
        self.assertEqual(
            radar["categorias"][2]["noticias"][0]["seguido"], "Stephen Curry"
        )


class TestEstrella(unittest.TestCase):
    def test_telegram(self):
        marcada = noticia("Curry anota 40")
        marcada["seguido"] = "Stephen Curry"

        titulo, _ = formato_telegram._cabecera_noticia(marcada, 1, lambda _: "hace 1 h")

        self.assertTrue(titulo.startswith("1. ⭐ <a href="))

    def test_telegram_sin_marca(self):
        titulo, _ = formato_telegram._cabecera_noticia(noticia("Otra"), 1, lambda _: "x")

        self.assertNotIn("⭐", titulo)

    def test_terminal(self):
        marcada = noticia("Curry anota 40")
        marcada["seguido"] = "Stephen Curry"
        salida = io.StringIO()

        with redirect_stdout(salida):
            presentacion.mostrar_noticia(marcada, 2, 100)

        self.assertTrue(salida.getvalue().startswith("2. ⭐ Curry anota 40"))


class TestCategoriaSoloTemas(unittest.TestCase):
    def _config(self, fuentes, temas=None):
        categoria = {"titulo": "NBA", "fuentes": fuentes}
        if temas is not None:
            categoria["temas"] = temas
        return {"categorias": {"nba": categoria}}

    def test_sin_fuentes_pero_con_temas_es_valida(self):
        with redirect_stdout(io.StringIO()):
            categorias = noticias.validar_config(self._config([], ["Luka Doncic"]), "c.json")

        self.assertIn("nba", categorias)

    def test_sin_fuentes_ni_temas_no_es_valida(self):
        for config in (self._config([]), self._config([], [])):
            with self.subTest(config=config):
                salida = io.StringIO()
                with redirect_stdout(salida):
                    self.assertIsNone(noticias.validar_config(config, "c.json"))
                self.assertIn('"fuentes"', salida.getvalue())


if __name__ == "__main__":
    unittest.main()
