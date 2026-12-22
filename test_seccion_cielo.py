"""Tests de la sección cielo (sin red y deterministas: fechas fijas).

Los valores de referencia son conocidos (tablas astronómicas públicas):
- Luna llena 15-12-2024 09:02 UTC, luna nueva 30-12-2024 22:27 UTC,
  luna llena 13-01-2025 22:27 UTC, luna nueva 29-01-2025 12:36 UTC.
- Solsticio de verano 21-06-2025 02:42 UTC, solsticio de invierno
  21-12-2026 20:50 UTC.
- Madrid: 21 de diciembre, sale el Sol hacia las 08:33-08:34 y se pone hacia
  las 17:51-17:52 (hora de invierno); 21 de junio, hacia las 06:45 y 21:48
  (hora de verano).
"""

import unittest
from datetime import date, datetime, timezone

from secciones import cielo


def utc(*fecha):
    return datetime(*fecha, tzinfo=timezone.utc)


def minutos_entre(a, b):
    return abs((a - b).total_seconds()) / 60


class TestLuna(unittest.TestCase):
    def test_proximas_fases_conocidas(self):
        llena, nueva = cielo.proximas_fases(utc(2024, 12, 10))
        self.assertLess(minutos_entre(llena, utc(2024, 12, 15, 9, 2)), 60)
        self.assertLess(minutos_entre(nueva, utc(2024, 12, 30, 22, 27)), 60)
        llena, nueva = cielo.proximas_fases(utc(2025, 1, 20))
        self.assertLess(minutos_entre(nueva, utc(2025, 1, 29, 12, 36)), 60)
        llena, _ = cielo.proximas_fases(utc(2024, 12, 20))
        self.assertLess(minutos_entre(llena, utc(2025, 1, 13, 22, 27)), 60)

    def test_fase_e_iluminacion(self):
        llena = cielo.estado_luna(utc(2024, 12, 15, 9, 2))
        self.assertEqual(llena["emoji"], "🌕")
        self.assertGreater(llena["iluminacion"], 0.99)
        nueva = cielo.estado_luna(utc(2024, 12, 30, 22, 27))
        self.assertEqual(nueva["emoji"], "🌑")
        self.assertLess(nueva["iluminacion"], 0.01)
        # Una semana después de la luna nueva: cuarto creciente, ~50 %.
        cuarto = cielo.estado_luna(utc(2025, 1, 6, 23, 56))
        self.assertEqual(cuarto["nombre"], "Cuarto creciente")
        self.assertAlmostEqual(cuarto["iluminacion"], 0.5, delta=0.08)


class TestSol(unittest.TestCase):
    def test_madrid_invierno(self):
        salida, puesta, minutos = cielo.sol_del_dia(date(2026, 12, 21), 40.4168, -3.7038)
        self.assertLess(minutos_entre(cielo.a_madrid(salida), datetime(2026, 12, 21, 8, 33)), 3)
        self.assertLess(minutos_entre(cielo.a_madrid(puesta), datetime(2026, 12, 21, 17, 52)), 3)
        self.assertAlmostEqual(minutos, 9 * 60 + 18, delta=3)

    def test_madrid_verano(self):
        salida, puesta, minutos = cielo.sol_del_dia(date(2025, 6, 21), 40.4168, -3.7038)
        self.assertLess(minutos_entre(cielo.a_madrid(salida), datetime(2025, 6, 21, 6, 45)), 3)
        self.assertLess(minutos_entre(cielo.a_madrid(puesta), datetime(2025, 6, 21, 21, 48)), 3)

    def test_noche_polar(self):
        self.assertEqual(cielo.sol_del_dia(date(2026, 12, 21), 80.0, 15.0), (None, None, None))

    def test_cambio_de_hora(self):
        # 2025: horario de verano del 30 de marzo al 26 de octubre.
        self.assertEqual(cielo.desfase_madrid(utc(2025, 3, 30, 0, 59)), 1)
        self.assertEqual(cielo.desfase_madrid(utc(2025, 3, 30, 1, 0)), 2)
        self.assertEqual(cielo.desfase_madrid(utc(2025, 10, 26, 0, 59)), 2)
        self.assertEqual(cielo.desfase_madrid(utc(2025, 10, 26, 1, 0)), 1)


class TestEstaciones(unittest.TestCase):
    def test_solsticios_conocidos(self):
        verano = cielo.momento_estacion(2025, cielo.ESTACIONES[1][3])
        self.assertLess(minutos_entre(verano, utc(2025, 6, 21, 2, 42)), 30)
        invierno = cielo.momento_estacion(2026, cielo.ESTACIONES[3][3])
        self.assertLess(minutos_entre(invierno, utc(2026, 12, 21, 20, 50)), 30)

    def test_proxima_estacion_solo_si_esta_cerca(self):
        nombre, emoji, local = cielo.proxima_estacion(date(2026, 12, 10))
        self.assertEqual((nombre, emoji), ("Solsticio de invierno", "❄️"))
        self.assertEqual(local.date(), date(2026, 12, 21))
        self.assertIsNone(cielo.proxima_estacion(date(2026, 11, 1)))


class TestGenerar(unittest.TestCase):
    def contexto(self, ahora, opciones=None):
        return {"hoy": ahora.date(), "ahora": ahora, "momento": "noche",
                "opciones": opciones or {},
                # No debe usar la red: si lo intenta, el test falla.
                "descargar_json": self.fail, "descargar_texto": self.fail}

    def test_texto_completo(self):
        resultado = cielo.generar(self.contexto(datetime(2026, 12, 10, 23, 17)))
        texto = resultado["texto"]
        self.assertEqual(resultado["avisos"], [])
        self.assertIn("Madrid", texto)
        self.assertIn("Sol: salió a las 08:", texto)
        self.assertIn("respecto a ayer", texto)
        self.assertIn("Luna llena:", texto)
        self.assertIn("Luna nueva:", texto)
        self.assertIn("Solsticio de invierno: lunes 21 de diciembre (en 11 días)", texto)
        self.assertLess(len(texto), 1200)

    def test_opciones_raras_usan_madrid(self):
        texto = cielo.generar(self.contexto(datetime(2026, 6, 1, 23, 0),
                                            {"lat": "norte", "lon": None}))["texto"]
        self.assertIn("Madrid", texto)
        self.assertNotIn("Solsticio", texto)   # faltan 20 días: no se avisa

    def test_escapa_nombre_del_lugar(self):
        opciones = {"lugar": "<Sevilla & co>", "lat": 37.39, "lon": -5.99}
        texto = cielo.generar(self.contexto(datetime(2026, 3, 1, 23, 0), opciones))["texto"]
        self.assertIn("&lt;Sevilla &amp; co&gt;", texto)

    def test_textos_de_duracion(self):
        self.assertEqual(cielo.duracion(9 * 60 + 17.6), "9 h 18 min")
        self.assertEqual(cielo.diferencia(1 + 52 / 60), "+1 min 52 s")
        self.assertEqual(cielo.diferencia(-25 / 60), "−25 s")
        hoy = date(2026, 12, 21)
        self.assertEqual(cielo.cuando(datetime(2026, 12, 21, 21, 50), hoy), "hoy a las 21:50")
        self.assertEqual(cielo.cuando(datetime(2026, 12, 22, 2, 5), hoy), "mañana a las 02:05")
        self.assertEqual(cielo.cuando(datetime(2026, 12, 24, 2, 5), hoy),
                         "jueves 24 de diciembre (en 3 días)")


class TestRevision(unittest.TestCase):
    """Valores comprobados con timeanddate.com (Madrid, 2026) y la regla UE."""

    def test_fases_2026_contra_tabla_publicada(self):
        # Hora de Madrid publicada en timeanddate.com pasada a UTC. Se admite
        # hasta 15 minutos de error (el cálculo usa solo seis correcciones).
        nuevas = [utc(2026, 1, 18, 19, 51), utc(2026, 8, 12, 17, 36), utc(2026, 12, 9, 0, 51)]
        llenas = [utc(2026, 3, 3, 11, 37), utc(2026, 6, 29, 23, 56), utc(2026, 12, 24, 1, 28)]
        for esperada in nuevas:
            k = round((cielo.a_juliano(esperada) - 2451550.09766) / cielo.MES_SINODICO)
            calculada = cielo.desde_juliano(cielo.fase_exacta(k))
            self.assertLess(minutos_entre(calculada, esperada), 15)
        for esperada in llenas:
            k = round((cielo.a_juliano(esperada) - 2451550.09766) / cielo.MES_SINODICO - 0.5)
            calculada = cielo.desde_juliano(cielo.fase_exacta(k + 0.5))
            self.assertLess(minutos_entre(calculada, esperada), 15)

    def test_cambio_de_hora_ue_ultimos_domingos(self):
        esperados = {2024: (31, 27), 2025: (30, 26), 2026: (29, 25), 2027: (28, 31), 2028: (26, 29)}
        for anio, (marzo, octubre) in esperados.items():
            self.assertEqual(cielo.ultimo_domingo(anio, 3), date(anio, 3, marzo))
            self.assertEqual(cielo.ultimo_domingo(anio, 10), date(anio, 10, octubre))
        # El cambio es a la 01:00 UTC justa.
        self.assertEqual(cielo.desfase_madrid(utc(2026, 3, 29, 0, 59)), 1)
        self.assertEqual(cielo.desfase_madrid(utc(2026, 3, 29, 1, 0)), 2)
        self.assertEqual(cielo.desfase_madrid(utc(2026, 10, 25, 0, 59)), 2)
        self.assertEqual(cielo.desfase_madrid(utc(2026, 10, 25, 1, 0)), 1)

    def test_salida_y_puesta_en_madrid_cerca_de_los_cambios(self):
        # Los dos lados de cada cambio de hora: la salida salta casi una hora.
        lat, lon = 40.4168, -3.7038
        for dia, salida, puesta in ((date(2026, 3, 28), "07:04", "19:34"),
                                    (date(2026, 3, 30), "08:01", "20:36"),
                                    (date(2026, 10, 24), "08:35", "19:22"),
                                    (date(2026, 10, 26), "07:37", "18:19")):
            s, p, _m = cielo.sol_del_dia(dia, lat, lon)
            self.assertEqual(cielo.a_madrid(s).strftime("%H:%M"), salida)
            self.assertEqual(cielo.a_madrid(p).strftime("%H:%M"), puesta)

    def test_fechas_antes_de_1970_no_fallan_en_windows(self):
        self.assertEqual(cielo.desde_juliano(2440587.5 - 1).date(), date(1969, 12, 31))
        resultado = cielo.generar({"hoy": date(1950, 6, 1), "ahora": datetime(1950, 6, 1, 23),
                                   "momento": "noche", "opciones": {}})
        self.assertIn("Luna", resultado["texto"])

    def test_anio_fuera_de_rango_solo_avisa(self):
        resultado = cielo.generar({"hoy": date(9999, 12, 31), "ahora": datetime(9999, 12, 31, 23),
                                   "momento": "noche", "opciones": {}})
        self.assertIsNone(resultado["texto"])
        self.assertTrue(resultado["avisos"])

    def test_verbos_segun_la_hora(self):
        ctx = {"hoy": date(2026, 12, 22), "ahora": datetime(2026, 12, 22, 7, 0),
               "momento": "manana", "opciones": ["no es dict"]}
        self.assertIn("Sol: sale a las 08:34 y se pone a las 17:51", cielo.generar(ctx)["texto"])
        ctx["ahora"] = datetime(2026, 12, 22, 12, 0)
        self.assertIn("Sol: salió a las 08:34 y se pone a las 17:51", cielo.generar(ctx)["texto"])


if __name__ == "__main__":
    unittest.main()
