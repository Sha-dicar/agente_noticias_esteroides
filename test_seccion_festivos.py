"""Pruebas de la sección festivos (sin red: descargas falsas con datos de ejemplo)."""

import unittest
from datetime import date, datetime

import telegram_texto
from secciones import festivos as seccion


def festivo(fecha, nombre, regiones=None):
    """Entrada con la misma forma que devuelve Nager.Date."""
    return {"date": fecha, "localName": nombre, "name": nombre, "countryCode": "ES",
            "global": regiones is None, "counties": regiones, "types": ["Public"]}


AÑOS = {
    2026: [
        festivo("2026-12-08", "Inmaculada Concepción"),
        festivo("2026-12-25", "Navidad"),
        festivo("2026-12-26", "Sant Esteve", ["ES-CT"]),
    ],
    2027: [
        festivo("2027-01-01", "Año Nuevo"),
        festivo("2027-01-06", "Día de Reyes"),
        festivo("2027-03-19", "San José", ["ES-MD", "ES-VC"]),
        festivo("2027-03-25", "Jueves Santo", ["ES-MD", "ES-AN"]),
        festivo("2027-03-26", "Viernes Santo"),
        festivo("2027-05-01", "Fiesta del trabajo"),
        festivo("2027-05-02", "Fiesta de la Comunidad de Madrid", ["ES-MD"]),
    ],
}


def descargador(anios=AÑOS, fallos=()):
    """Imita ctx['descargar_json']: devuelve (datos, motivo) según el año de la URL."""
    pedidas = []

    def descargar(url):
        pedidas.append(url)
        anio = int(url.split("/")[-2])
        if anio in fallos:
            return None, "HTTP 503"
        return anios.get(anio, []), None

    descargar.pedidas = pedidas
    return descargar


def ctx(hoy, descargar=None, opciones=None):
    return {"hoy": hoy, "ahora": datetime(hoy.year, hoy.month, hoy.day, 7, 17),
            "momento": "manana", "opciones": opciones or {},
            "descargar_json": descargar or descargador(),
            "radar": None, "registro": None, "seguidos": []}


class PruebasFestivos(unittest.TestCase):
    def test_normal_diciembre_pide_dos_anios(self):
        descargar = descargador()
        resultado = seccion.generar(ctx(date(2026, 12, 21), descargar))
        texto = resultado["texto"]
        self.assertEqual(resultado["avisos"], [])
        self.assertEqual(len(descargar.pedidas), 2)
        self.assertIn("Comunidad de Madrid", texto)
        self.assertIn("<b>Viernes 25 de diciembre</b> (en 4 días): Navidad", texto)
        self.assertIn("3 días libres seguidos: del viernes 25 de diciembre al domingo 27", texto)
        self.assertIn("(en 11 días): Año Nuevo", texto)
        self.assertIn("Miércoles 6 de enero", texto)
        self.assertNotIn("San Esteban", texto)  # es de Cataluña, no de Madrid
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1000)

    def test_otra_comunidad(self):
        texto = seccion.generar(ctx(date(2026, 12, 21), opciones={"comunidad": "es-ct"}))["texto"]
        self.assertIn("Cataluña", texto)
        # Nager.Date lo da en catalán; la sección lo normaliza al castellano.
        self.assertIn("San Esteban (regional)", texto)
        # Navidad + San Esteban (sábado) + domingo: un solo bloque de 3 días.
        self.assertEqual(texto.count("del viernes 25 de diciembre"), 1)

    def test_comunidad_desconocida(self):
        resultado = seccion.generar(ctx(date(2026, 12, 21), opciones={"comunidad": "XX"}))
        self.assertIn("Comunidad de Madrid", resultado["texto"])
        self.assertEqual(len(resultado["avisos"]), 1)

    def test_puentes_y_semana_santa(self):
        texto = seccion.generar(ctx(date(2027, 3, 15)))["texto"]
        # San José 2027 es viernes: fin de semana largo.
        self.assertIn("del viernes 19 de marzo al domingo 21 de marzo", texto)
        # Jueves y Viernes Santo seguidos: 4 días, sin «posible puente».
        self.assertIn("4 días libres seguidos: del jueves 25 de marzo al domingo 28 de marzo", texto)
        self.assertNotIn("posible puente", texto)

    def test_posible_puente_y_fin_de_semana(self):
        anios = {2027: [festivo("2027-06-08", "Fiesta martes"),
                        festivo("2027-06-17", "Fiesta jueves"),
                        festivo("2027-06-19", "Fiesta sábado")]}
        texto = seccion.generar(ctx(date(2027, 6, 1), descargador(anios)))["texto"]
        self.assertIn("posible puente (con el lunes)", texto)
        self.assertIn("posible puente (con el viernes)", texto)
        self.assertIn("cae en fin de semana", texto)

    def test_hoy_y_manana(self):
        texto = seccion.generar(ctx(date(2027, 1, 5)))["texto"]
        self.assertIn("(mañana): Día de Reyes", texto)
        texto = seccion.generar(ctx(date(2027, 1, 6)))["texto"]
        self.assertIn("(hoy): Día de Reyes", texto)

    def test_sin_festivos_proximos(self):
        self.assertIsNone(seccion.generar(ctx(date(2027, 7, 1))))

    def test_red_caida(self):
        resultado = seccion.generar(ctx(date(2027, 3, 15), descargador(fallos=(2027,))))
        self.assertIsNone(resultado["texto"])
        self.assertEqual(resultado["avisos"], ["festivos de 2027: HTTP 503"])

    def test_red_caida_solo_el_anio_siguiente(self):
        resultado = seccion.generar(ctx(date(2026, 12, 21), descargador(fallos=(2027,))))
        self.assertIn("Navidad", resultado["texto"])
        self.assertEqual(resultado["avisos"], ["festivos de 2027: HTTP 503"])

    def test_datos_raros(self):
        anios = {2027: [None, "texto", {"date": "mañana", "global": True, "localName": "X"},
                        {"date": "2027-02-30", "global": True, "localName": "Imposible"},
                        {"date": "2027-03-02", "global": True},
                        {"date": "2027-03-03", "global": False, "counties": "ES-MD",
                         "localName": "Mal formado"},
                        festivo("2027-03-04", "Bueno")]}
        resultado = seccion.generar(ctx(date(2027, 3, 1), descargador(anios)))
        self.assertIn("Bueno", resultado["texto"])
        self.assertNotIn("Imposible", resultado["texto"])
        self.assertNotIn("Mal formado", resultado["texto"])
        dict_raro = seccion.generar(ctx(date(2027, 3, 1), lambda url: ({"no": "lista"}, None)))
        self.assertIsNone(dict_raro["texto"])
        self.assertTrue(dict_raro["avisos"])

    def test_escapado(self):
        anios = {2027: [festivo("2027-03-04", "Fiesta <b>R&D</b>")]}
        texto = seccion.generar(ctx(date(2027, 3, 1), descargador(anios)))["texto"]
        self.assertIn("Fiesta &lt;b&gt;R&amp;D&lt;/b&gt;", texto)
        self.assertNotIn("<b>R", texto)


    def test_nombres_normalizados_al_castellano(self):
        # Formas reales que devuelve Nager.Date en catalán, gallego o inglés.
        def entrada(fecha, local, ingles, regiones=None):
            datos = festivo(fecha, local, regiones)
            datos["name"] = ingles
            return datos
        anios = {2027: [
            entrada("2027-06-24", "Sant Joan", "St. John's Day", ["ES-CT"]),
            entrada("2027-06-25", "Feast of Saint Stephen", "St. Stephen's Day", ["ES-CT"]),
            entrada("2027-06-28", "Día das Letras Galegas", "Galician Literature Day", ["ES-CT"]),
            entrada("2027-06-29", "Diada Nacional de Catalunya", "National Day of Catalonia", ["ES-CT"]),
            entrada("2027-06-30", "", "Christmas Day"),
        ]}
        texto = seccion.generar(ctx(date(2027, 6, 20), descargador(anios),
                                    {"comunidad": "ES-CT"}))["texto"]
        self.assertIn("San Juan (regional)", texto)
        self.assertIn("San Esteban (regional)", texto)
        self.assertIn("Día de las Letras Gallegas (regional)", texto)
        self.assertIn("Diada Nacional de Cataluña (regional)", texto)
        self.assertIn("Navidad", texto)
        for extranjero in ("Sant Joan", "Feast", "Galegas", "Catalunya", "Christmas"):
            self.assertNotIn(extranjero, texto)

    def test_nombre_en_espanol(self):
        self.assertEqual(seccion.nombre_en_espanol(
            {"localName": "Fiesta del trabajo", "name": "Labour Day"}), "Fiesta del Trabajo")
        self.assertEqual(seccion.nombre_en_espanol(
            {"localName": "Corpus Christi", "name": "Corpus Christi"}), "Corpus Christi")
        self.assertEqual(seccion.nombre_en_espanol(
            {"localName": None, "name": "Good Friday"}), "Viernes Santo")
        self.assertIsNone(seccion.nombre_en_espanol({"localName": 5, "name": ["x"]}))

    def test_contexto_roto_no_lanza(self):
        for raro in (None, {}, {"hoy": date(2027, 1, 1)}, {"descargar_json": print}, 7):
            resultado = seccion.generar(raro)
            self.assertIsNone(resultado["texto"])
            self.assertTrue(resultado["avisos"])
        # Opciones que no son un diccionario: se ignoran y se usa Madrid.
        contexto = ctx(date(2026, 12, 21))
        contexto["opciones"] = ["ES-CT"]
        self.assertIn("Comunidad de Madrid", seccion.generar(contexto)["texto"])

    def test_tamano_maximo(self):
        # Peor caso: muchos festivos seguidos con nombres larguísimos.
        largo = "Festividad " + "muy " * 60 + "larga"
        anios = {2027: [festivo(f"2027-06-{d:02d}", f"{largo} {d}") for d in range(1, 22)]
                       + [festivo(f"2027-06-{d:02d}", f"Otra {largo} {d}") for d in range(1, 22)]}
        texto = seccion.generar(ctx(date(2027, 6, 1), descargador(anios)))["texto"]
        self.assertLess(telegram_texto.longitud_visible_html(texto), 1200)


if __name__ == "__main__":
    unittest.main()
