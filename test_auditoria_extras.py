"""Auditoría de resultados, baloncesto, tendencias, efemérides y seguidos.

Sin red: todas las descargas son funciones falsas.
"""

import datetime
import json
import unittest
from unittest import mock

import baloncesto
import efemerides
import resultados
import seguidos
import tendencias


UTC = datetime.timezone.utc


def evento(id_="1", fecha="2026-12-06T12:00Z", local="Betis", goles_local="1",
           visitante="Getafe", goles_visitante="0", tipo=None):
    return {
        "id": id_,
        "date": fecha,
        "status": {"type": {"completed": True, "state": "post"} if tipo is None else tipo},
        "competitions": [{"competitors": [
            {"homeAway": "home", "score": goles_local, "team": {"displayName": local}},
            {"homeAway": "away", "score": goles_visitante, "team": {"displayName": visitante}},
        ]}],
    }


def validar(jugadores):
    lista, error = seguidos.validar_seguidos({"seguidos": {"jugadores": jugadores}})
    assert error is None, error
    return lista


class TestResultados(unittest.TestCase):
    def test_fecha_utc_en_todos_los_formatos(self):
        esperado = datetime.datetime(2028, 2, 29, 20, 0, tzinfo=UTC)
        for texto in ("2028-02-29T20:00Z", "2028-02-29T20:00:00Z", "2028-02-29T20:00:00.000Z",
                      "2028-02-29T21:00:00+01:00", " 2028-02-29T20:00 "):
            with self.subTest(texto=texto):
                self.assertEqual(resultados.fecha_utc(texto), esperado)

    def test_fecha_utc_imposible_es_none(self):
        # 2026 no es bisiesto; una fecha sin hora no sirve para un partido.
        for texto in (None, "", "TBD", 20261206, "2026-12-06", "2026-02-29T20:00Z"):
            with self.subTest(texto=texto):
                self.assertIsNone(resultados.fecha_utc(texto))

    def test_goles_en_los_dos_formatos_y_ausentes(self):
        for goles, esperado in (("2", "2"), ({"displayValue": "2"}, "2"), (None, ""), ({}, "")):
            with self.subTest(goles=goles):
                partido = resultados.extraer_partidos({"events": [evento(goles_local=goles)]})[0]
                self.assertEqual(partido["goles_local"], esperado)

    def test_estado_del_partido(self):
        # (tipo de ESPN, terminado, en_juego, programado)
        casos = (
            ({"completed": False, "state": "pre"}, (False, False, True)),
            ({"completed": False, "state": "in"}, (False, True, False)),
            # Suspendido o aplazado: ni terminado ni programado.
            ({"completed": False, "state": "post"}, (False, False, False)),
            ({"completed": True, "state": "post"}, (True, False, False)),
        )
        for tipo, esperado in casos:
            with self.subTest(tipo=tipo):
                p = resultados.extraer_partidos({"events": [evento(tipo=tipo)]})[0]
                self.assertEqual((p["terminado"], p["en_juego"], p["programado"]), esperado)

    def test_un_evento_con_estado_raro_no_tumba_a_los_demas(self):
        # Docstring: "los eventos con un formato inesperado se ignoran en vez
        # de romper el radar". El segundo evento es correcto y debe salir.
        for contenedor in ({"type": None}, {"type": "STATUS_FINAL"}):
            with self.subTest(status=contenedor):
                raro = evento("raro")
                raro["status"] = contenedor
                partidos = resultados.extraer_partidos({"events": [raro, evento("bueno")]})
                self.assertIn("bueno", [p["id"] for p in partidos])

    def test_uno_de_enero_pide_tambien_el_31_de_diciembre(self):
        urls = []
        resultados.resultados_del_dia(
            datetime.date(2027, 1, 1), lambda url: (urls.append(url) or {"events": []}, None)
        )
        self.assertIn("dates=20261231", urls[0])
        self.assertIn("dates=20270101", urls[1])

    def test_si_falla_un_dia_se_conservan_los_partidos_del_otro(self):
        def descargar(url):
            if "esp.1" in url and "20261206" in url:
                return {"events": [evento()]}, None
            return (None, "HTTP 500") if "esp.1" in url else ({"events": []}, None)

        bloques, avisos = resultados.resultados_del_dia(datetime.date(2026, 12, 6), descargar)
        self.assertEqual([nombre for nombre, _ in bloques], ["LaLiga"])
        self.assertEqual(avisos, ["Resultados de LaLiga: HTTP 500"])

    def test_texto_plano_deshace_el_escapado(self):
        self.assertEqual(resultados.texto_plano("<b>A &amp; B</b> 1-0"), "A & B 1-0")


class TestBaloncesto(unittest.TestCase):
    JUGADORES = validar([{"nombre": "Luka Dončić"}])

    def _resumen(self, fila=None, **cambios):
        tabla = {"names": ["MIN", "PTS", "REB", "AST"],
                 "athletes": [fila or {"athlete": {"displayName": "Luka Doncic"},
                                       "stats": ["36", "30", "9", "8"]}]}
        tabla.update(cambios)
        return {"boxscore": {"players": [
            {"team": {"abbreviation": "LAL"}, "statistics": [tabla]}]}}

    def test_estadisticas_aunque_cambie_el_orden_de_columnas(self):
        resumen = self._resumen(names=["PTS", "MIN", "AST", "REB"])
        resumen["boxscore"]["players"][0]["statistics"][0]["athletes"][0]["stats"] = [
            "30", "36", "8", "9"]
        self.assertEqual(baloncesto.lineas_jugadores(resumen, self.JUGADORES),
                         ["Luka Dončić (LAL): 30 pts, 9 reb, 8 ast en 36 min"])

    def test_sin_jugar(self):
        for fila in ({"athlete": {"displayName": "Luka Doncic"}, "didNotPlay": True},
                     {"athlete": {"displayName": "Luka Doncic"}, "stats": None}):
            with self.subTest(fila=fila):
                self.assertEqual(
                    baloncesto.lineas_jugadores(self._resumen(fila), self.JUGADORES),
                    ["Luka Dončić (LAL): no jugó"])

    def test_tabla_vacia_o_nula_no_lanza_excepciones(self):
        # "Cada fallo es un aviso y nunca detiene el radar": una tabla sin
        # rellenar no puede dejar sin boletín.
        for cambios in ({"athletes": []}, {"athletes": None}, {"names": None}):
            with self.subTest(cambios=cambios):
                self.assertIsInstance(
                    baloncesto.lineas_jugadores(self._resumen(**cambios), self.JUGADORES), list)

    def test_noche_de_fin_de_anio(self):
        self.assertEqual(baloncesto.dia_nba_de_la_noche(datetime.date(2027, 1, 1)),
                         datetime.date(2026, 12, 31))

    def test_partido_nba_aplazado_no_sale_ni_pide_estadisticas(self):
        aplazado = evento(tipo={"completed": False, "state": "post"}, local="Los Angeles Lakers")
        descargar = mock.Mock(return_value=({"events": [aplazado]}, None))
        lineas, avisos = baloncesto.noche_nba(
            datetime.date(2026, 12, 6), self.JUGADORES, [], descargar, pausa=0)
        self.assertEqual((lineas, avisos), ([], []))
        descargar.assert_called_once()

    def test_temporada_euroliga_cambia_en_agosto(self):
        self.assertEqual(baloncesto.temporada_euroliga(datetime.date(2027, 7, 31)), 2026)
        self.assertEqual(baloncesto.temporada_euroliga(datetime.date(2027, 8, 1)), 2027)

    def test_euroliga_con_equipos_o_marcador_nulos(self):
        def juego(codigo, **cambios):
            datos = {"gameCode": codigo, "played": True, "utcDate": "2026-12-06T12:00:00Z",
                     "local": {"club": {"name": "Real Madrid"}, "score": 80},
                     "road": {"club": {"name": "Efes"}, "score": None}}
            return {**datos, **cambios}

        partidos = baloncesto.extraer_partidos_euroliga({"data": [
            None, juego(1), juego(2, local=None), juego(3, road={"club": None}),
            juego(4, utcDate=None)]})
        self.assertEqual([p["id"] for p in partidos], ["1"])
        self.assertEqual(partidos[0]["goles_visitante"], "")


class TestTendencias(unittest.TestCase):
    def test_enlaces_no_validos_para_telegram(self):
        for enlace in (None, "", "javascript:alert(1)", "//sin-esquema.es", "https://",
                       "https://a.es:puerto/", "http://[::1", "https://a.es/con espacio"):
            with self.subTest(enlace=enlace):
                self.assertFalse(tendencias._enlace_valido(enlace))
        self.assertTrue(tendencias._enlace_valido("https://a.es/ruta?x=1&y=2"))

    def test_elegir_con_lista_vacia_y_busquedas_iguales_con_guion(self):
        self.assertEqual(tendencias.elegir_tendencias([]), [])
        lista = [{"busqueda": b, "trafico": t, "noticia": None}
                 for b, t in (("García-Page", 100), ("garcia page", 500), ("...", 900))]
        # Gana la de más tráfico y se ignora la que solo tiene puntuación.
        self.assertEqual([t["busqueda"] for t in tendencias.elegir_tendencias(lista)],
                         ["garcia page"])

    def test_escapa_las_comillas_del_enlace(self):
        texto = tendencias.formatear_tendencias([{
            "busqueda": "x", "trafico": 1000,
            "noticia": {"titulo": "T", "enlace": 'https://a.es/"b"&c', "medio": ""}}])
        self.assertIn('href="https://a.es/&quot;b&quot;&amp;c"', texto)
        self.assertIn("(1.000+ búsquedas)", texto)


class TestEfemerides(unittest.TestCase):
    BISIESTO = datetime.date(2028, 2, 29)

    def _evento(self, anio, texto="Se funda un club", descripcion="club de fútbol"):
        return {"year": anio, "text": texto, "pages": [{
            "title": "Un_club", "description": descripcion,
            "content_urls": {"desktop": {"page": "https://es.wikipedia.org/wiki/X"}}}]}

    def test_29_de_febrero(self):
        urls = []

        def descargar(url):
            urls.append(url)
            return json.dumps({"events": [self._evento(1928)]}).encode(), 200, None

        texto, aviso = efemerides.efemeride_de_hoy(self.BISIESTO, descargar)
        self.assertTrue(urls[0].endswith("/02/29"))
        self.assertIsNone(aviso)
        self.assertIn("29 feb", texto)
        self.assertIn("(hace 100 años)", texto)

    def test_el_anio_pasado_no_dice_hace_1_anos(self):
        efemeride = efemerides.extraer_efemerides({"events": [self._evento(2027)]})[0]
        self.assertNotIn("hace", efemerides.formatear_efemeride(efemeride, self.BISIESTO))

    def test_respuestas_raras_no_rompen(self):
        # JSON válido pero sin la forma esperada: ese día no hay efeméride.
        for datos in (None, [], {}, {"events": None},
                      {"events": [None, {"year": "1928", "text": "x", "pages": []},
                                  {"year": 1928, "text": None, "pages": None}]}):
            with self.subTest(datos=datos):
                respuesta = (json.dumps(datos).encode(), 200, None)
                self.assertEqual(
                    efemerides.efemeride_de_hoy(self.BISIESTO, lambda _url: respuesta),
                    (None, None))

    def test_articulo_sin_descripcion_o_sin_enlace_no_cuenta(self):
        sin_descripcion = self._evento(1928, descripcion=None)
        sin_enlace = self._evento(1928)
        sin_enlace["pages"][0]["content_urls"] = None
        self.assertEqual(
            efemerides.extraer_efemerides({"events": [sin_descripcion, sin_enlace]}), [])


class TestSeguidos(unittest.TestCase):
    def test_nombre_acabado_en_punto(self):
        # Hay jugadores con "Jr.": el nombre exacto tiene que coincidir.
        lista = validar([{"nombre": "Tim Hardaway Jr."}])
        self.assertEqual(
            seguidos.mencionado_en("Tim Hardaway Jr. anota 30 puntos", lista), "Tim Hardaway Jr.")

    def test_mencion_junto_a_signos_y_en_los_bordes(self):
        lista = validar([{"nombre": "Luka Dončić", "buscar": ["Doncic"]}])
        for titulo in ("DONČIĆ", "«Doncic», MVP", "Lakers: Luka  Doncic"):
            with self.subTest(titulo=titulo):
                self.assertEqual(seguidos.mencionado_en(titulo, lista), "Luka Dončić")
        for titulo in (None, "", "Doncics"):
            with self.subTest(titulo=titulo):
                self.assertIsNone(seguidos.mencionado_en(titulo, lista))

    def test_radar_vacio_o_noticia_sin_titulo(self):
        lista = validar([{"nombre": "Luka Dončić"}])
        self.assertEqual(seguidos.marcar_radar({}, lista), {})
        radar = {"categorias": [{"id": "nba", "noticias": [{}]}]}
        self.assertEqual(seguidos.marcar_radar(radar, lista)["categorias"][0]["noticias"], [{}])


if __name__ == "__main__":
    unittest.main()
