"""Pruebas de la efeméride del día (sin red: descargas simuladas)."""

import datetime
import io
import json
import unittest
from contextlib import redirect_stdout

import efemerides
import noticias


def pagina(titulo, descripcion):
    """Artículo con la forma del servicio de efemérides de Wikipedia."""
    return {
        "title": titulo,
        "description": descripcion,
        "content_urls": {
            "desktop": {"page": f"https://es.wikipedia.org/wiki/{titulo}"}
        },
    }


def evento(anio, texto, *paginas):
    return {"year": anio, "text": texto, "pages": list(paginas)}


# Muestra basada en los acontecimientos reales del 2 de diciembre.
RESPUESTA = {
    "events": [
        evento(
            2006,
            "en Japón se lanza la consola Wii de Nintendo.",
            pagina("Wii", "videoconsola producida por Nintendo"),
        ),
        evento(
            2007,
            "en Argentina, el Club Atlético Lanús se consagra campeón.",
            pagina("Club_Atlético_Lanús", "club deportivo de Lanús, Argentina"),
        ),
        evento(
            1965,
            "en el estadio Pedro Marrero se gradúan 764 maestros.",
            pagina("Fidel_Castro", "político y revolucionario cubano"),
        ),
        evento(
            2010,
            "la FIFA otorga la Copa Mundial de Fútbol de 2018XI edición]] a Rusia",
            pagina("FIFA", "organización internacional de fútbol"),
        ),
        evento(
            1971,
            "en Marte aterriza la sonda soviética Mars 3.",
            pagina("Unión_Soviética", "antiguo país"),
            pagina("Marte_(planeta)", "cuarto planeta del Sistema Solar"),
        ),
    ]
}

DIA = datetime.date(2026, 12, 2)


def descarga(datos=None, motivo=None):
    llamadas = []

    def descargar(url):
        llamadas.append(url)
        return datos, (None if motivo else 200), motivo

    descargar.llamadas = llamadas
    return descargar


class TestTema(unittest.TestCase):
    def test_deporte_y_tecnologia(self):
        self.assertEqual(efemerides.tema_de("club de fútbol chileno"), "deporte")
        self.assertEqual(efemerides.tema_de("Baloncestista español"), "deporte")
        self.assertEqual(
            efemerides.tema_de("videoconsola producida por Nintendo"), "tecnologia"
        )
        self.assertEqual(
            efemerides.tema_de("orbitador del transbordador espacial de la NASA"),
            "tecnologia",
        )

    def test_descripciones_que_no_son_de_esos_temas(self):
        for descripcion in (
            "político y revolucionario cubano",
            "universidad pública de investigación espacial",
            "grupo editorial Planeta",
            "proteína quinasa humana",
            "cultivo de pineapple en Hawái",
            "antigua ciudad de Manasa",
            "transbordador hundido en el mar Báltico",
            "",
            None,
        ):
            with self.subTest(descripcion=descripcion):
                self.assertIsNone(efemerides.tema_de(descripcion))


class TestExtraer(unittest.TestCase):
    def test_clasifica_por_la_descripcion_de_los_articulos(self):
        lista = efemerides.extraer_efemerides(RESPUESTA)

        self.assertEqual([e["anio"] for e in lista], [2006, 2007, 1971])
        self.assertEqual(lista[0]["tema"], "tecnologia")
        self.assertEqual(lista[1]["tema"], "deporte")

    def test_usa_el_primer_articulo_que_coincide(self):
        marte = efemerides.extraer_efemerides(RESPUESTA)[2]

        self.assertEqual(marte["articulo"], "Marte (planeta)")
        self.assertEqual(
            marte["enlace"], "https://es.wikipedia.org/wiki/Marte_(planeta)"
        )

    def test_descarta_textos_con_restos_de_formato(self):
        lista = efemerides.extraer_efemerides(RESPUESTA)

        self.assertNotIn(2010, [e["anio"] for e in lista])

    def test_ignora_datos_mal_formados(self):
        respuesta = {
            "events": [
                "texto suelto",
                {"year": "2006", "text": "x", "pages": []},
                {"year": 2006, "text": "", "pages": []},
                {"year": 2006, "text": "sin páginas"},
                evento(2006, "sin enlace", {"description": "videojuego"}),
                evento(2006, "enlace raro", {
                    "description": "videojuego",
                    "content_urls": {"desktop": {"page": "javascript:x"}},
                }),
            ]
        }

        self.assertEqual(efemerides.extraer_efemerides(respuesta), [])
        self.assertEqual(efemerides.extraer_efemerides({}), [])
        self.assertEqual(efemerides.extraer_efemerides([]), [])


class TestElegir(unittest.TestCase):
    def test_misma_fecha_misma_efemeride(self):
        lista = efemerides.extraer_efemerides(RESPUESTA)

        primera = efemerides.elegir_efemeride(lista, DIA)
        segunda = efemerides.elegir_efemeride(lista, DIA)

        self.assertIs(primera, segunda)

    def test_prefiere_las_del_real_madrid(self):
        lista = efemerides.extraer_efemerides(RESPUESTA) + efemerides.extraer_efemerides(
            {
                "events": [
                    evento(
                        2002,
                        "en Japón, el Real Madrid conquista su tercera Copa Intercontinental.",
                        pagina("Real_Madrid_Club_de_Fútbol", "club de fútbol de Madrid"),
                    )
                ]
            }
        )

        for dia in (DIA, DIA + datetime.timedelta(days=1)):
            with self.subTest(dia=dia):
                self.assertEqual(efemerides.elegir_efemeride(lista, dia)["anio"], 2002)

    def test_sin_efemerides_no_elige(self):
        self.assertIsNone(efemerides.elegir_efemeride([], DIA))


class TestFormato(unittest.TestCase):
    def test_mensaje(self):
        texto = efemerides.formatear_efemeride(
            {
                "anio": 2006,
                "texto": "en Japón se lanza la consola Wii de Nintendo.",
                "tema": "tecnologia",
                "articulo": "Wii",
                "enlace": "https://es.wikipedia.org/wiki/Wii",
            },
            DIA,
        )

        self.assertEqual(
            texto,
            "<b>📅 Tal día como hoy</b> · 2 dic\n"
            "\n"
            "💻 <b>2006</b> (hace 20 años): en Japón se lanza la consola Wii "
            "de Nintendo.\n"
            '<a href="https://es.wikipedia.org/wiki/Wii">Wii en Wikipedia</a>',
        )

    def test_deporte_lleva_balon_y_escapa_html(self):
        texto = efemerides.formatear_efemeride(
            {
                "anio": 2025,
                "texto": "A & B <ganan>",
                "tema": "deporte",
                "articulo": "A & B",
                "enlace": 'https://es.wikipedia.org/wiki/A?x="1"&y=2',
            },
            DIA,
        )

        # Hace solo un año: no se añade "(hace 1 años)".
        self.assertIn("⚽ <b>2025</b>: A &amp; B &lt;ganan&gt;", texto)
        self.assertIn('href="https://es.wikipedia.org/wiki/A?x=&quot;1&quot;&amp;y=2"', texto)
        self.assertIn(">A &amp; B en Wikipedia</a>", texto)

    def test_sin_efemeride_no_hay_mensaje(self):
        self.assertIsNone(efemerides.formatear_efemeride(None, DIA))

    def test_anio_antes_de_cristo_muestra_ac(self):
        texto = efemerides.formatear_efemeride(
            {
                "anio": -776,
                "texto": "primeros Juegos Olímpicos antiguos.",
                "tema": "deporte",
                "articulo": "Juegos Olímpicos en la Antigüedad",
                "enlace": "https://es.wikipedia.org/wiki/Juegos",
            },
            DIA,
        )

        self.assertIn("⚽ <b>776 a. C.</b> (hace 2801 años):", texto)


class TestEfemerideDeHoy(unittest.TestCase):
    def test_pide_el_mes_y_el_dia_con_dos_cifras(self):
        descargar = descarga(json.dumps(RESPUESTA).encode("utf-8"))

        texto, aviso = efemerides.efemeride_de_hoy(datetime.date(2026, 5, 3), descargar)

        self.assertEqual(
            descargar.llamadas,
            ["https://es.wikipedia.org/api/rest_v1/feed/onthisday/events/05/03"],
        )
        self.assertIsNone(aviso)
        self.assertTrue(texto.startswith("<b>📅 Tal día como hoy</b> · 3 may"))

    def test_fallo_de_descarga_es_un_aviso(self):
        texto, aviso = efemerides.efemeride_de_hoy(DIA, descarga(motivo="HTTP 503"))

        self.assertIsNone(texto)
        self.assertEqual(aviso, "Efemérides de Wikipedia: HTTP 503")

    def test_json_invalido_es_un_aviso(self):
        texto, aviso = efemerides.efemeride_de_hoy(DIA, descarga(b"<html>"))

        self.assertIsNone(texto)
        self.assertTrue(aviso.startswith("Efemérides de Wikipedia: JSON inválido"))

    def test_dia_sin_deporte_ni_tecnologia_no_es_un_fallo(self):
        datos = json.dumps({"events": [RESPUESTA["events"][2]]}).encode("utf-8")

        self.assertEqual(efemerides.efemeride_de_hoy(DIA, descarga(datos)), (None, None))


class TestIntegracionRadar(unittest.TestCase):
    def test_texto_de_hoy_muestra_el_aviso(self):
        salida = io.StringIO()
        with redirect_stdout(salida):
            texto = noticias.texto_efemeride_de_hoy(DIA, descarga(motivo="HTTP 500"))

        self.assertIsNone(texto)
        self.assertIn("Aviso: Efemérides de Wikipedia: HTTP 500", salida.getvalue())

    def test_texto_de_hoy_con_datos(self):
        descargar = descarga(json.dumps(RESPUESTA).encode("utf-8"))

        texto = noticias.texto_efemeride_de_hoy(DIA, descargar)

        self.assertTrue(texto.startswith("<b>📅 Tal día como hoy</b> · 2 dic"))


if __name__ == "__main__":
    unittest.main()
