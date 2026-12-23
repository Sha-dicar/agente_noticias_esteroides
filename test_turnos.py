"""Pruebas de turnos.py: cuándo toca enviar y cuándo no repetir (sin red)."""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from unittest import mock

import turnos


def a_las(hora, minuto=0, dia=23):
    return datetime(2026, 12, dia, hora, minuto)


class TestTurnoActual(unittest.TestCase):
    def test_bordes_de_cada_turno(self):
        casos = {
            a_las(7, 14): None,
            a_las(7, 15): "2026-12-23-manana",
            a_las(14, 59): "2026-12-23-manana",
            a_las(15, 15): "2026-12-23-tarde",
            a_las(23, 14): "2026-12-23-tarde",
            a_las(23, 15): "2026-12-23-noche",
            # Pasada la medianoche sigue siendo la noche del día anterior.
            a_las(0, 0, 24): "2026-12-23-noche",
            a_las(3, 59, 24): "2026-12-23-noche",
            a_las(4, 0, 24): None,
        }
        for ahora, esperado in casos.items():
            with self.subTest(ahora=ahora):
                self.assertEqual(turnos.turno_actual(ahora)[1], esperado)

    def test_la_noche_de_fin_de_ano_es_del_ano_anterior(self):
        momento, clave = turnos.turno_actual(datetime(2027, 1, 1, 0, 30))
        self.assertEqual((momento, clave), ("noche", "2026-12-31-noche"))


class TestEstado(unittest.TestCase):
    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.ruta = os.path.join(carpeta.name, "datos", "turno.json")
        self.log = os.path.join(carpeta.name, "radar.log")

    def _log(self, texto):
        with open(self.log, "w", encoding="utf-8") as archivo:
            archivo.write(texto)
        return self.log

    def test_un_dia_entero_envia_tres_veces(self):
        turnos.escribir(self.ruta, "2026-12-22-noche", "enviado", 1)
        enviados = []
        ahora = a_las(4, 7)
        while ahora < a_las(4, 0, 24):
            momento, _ = turnos.reservar(self.ruta, ahora)
            if momento:
                enviados.append((momento, ahora.strftime("%H:%M")))
                turnos.cerrar(self.ruta, 40)
            ahora += timedelta(minutes=20)
        self.assertEqual(enviados,
                         [("manana", "07:27"), ("tarde", "15:27"), ("noche", "23:27")])

    def test_una_ejecucion_muy_retrasada_envia_solo_el_turno_en_curso(self):
        turnos.escribir(self.ruta, "2026-12-22-noche", "enviado", 1)
        self.assertEqual(turnos.reservar(self.ruta, a_las(20, 58))[0], "tarde")

    def test_el_primer_uso_no_repite_el_turno_en_curso(self):
        self.assertEqual(turnos.reservar(self.ruta, a_las(22))[0], "")
        self.assertEqual(turnos.reservar(self.ruta, a_las(22, 20))[0], "")
        self.assertEqual(turnos.reservar(self.ruta, a_las(23, 27))[0], "noche")

    def test_un_estado_roto_se_trata_como_primer_uso(self):
        os.makedirs(os.path.dirname(self.ruta))
        for contenido in ("{roto", "[]", '{"turno": 3}', ""):
            with self.subTest(contenido=contenido):
                with open(self.ruta, "w", encoding="utf-8") as archivo:
                    archivo.write(contenido)
                self.assertEqual(turnos.reservar(self.ruta, a_las(16))[0], "")
                self.assertEqual(turnos.leer(self.ruta)["turno"], "2026-12-23-tarde")

    def test_un_turno_reservado_no_se_repite_aunque_se_cortara(self):
        turnos.escribir(self.ruta, "2026-12-22-noche", "enviado", 1)
        self.assertEqual(turnos.reservar(self.ruta, a_las(8))[0], "manana")
        self.assertEqual(turnos.reservar(self.ruta, a_las(8, 20))[0], "")

    def test_si_no_salio_nada_se_reintenta_tres_veces_como_mucho(self):
        turnos.escribir(self.ruta, "2026-12-22-noche", "enviado", 1)
        intentos = 0
        for minuto in range(0, 60, 10):
            if turnos.reservar(self.ruta, a_las(8, minuto))[0]:
                intentos += 1
                turnos.cerrar(self.ruta, 0)
        self.assertEqual(intentos, 3)
        # El turno siguiente empieza de cero.
        self.assertEqual(turnos.reservar(self.ruta, a_las(16))[0], "tarde")
        self.assertEqual(turnos.leer(self.ruta)["intentos"], 1)

    def test_fuera_de_turno_no_se_toca_el_estado(self):
        self.assertEqual(turnos.reservar(self.ruta, a_las(5))[0], "")
        self.assertFalse(os.path.exists(self.ruta))

    def test_intentos_raros_no_provocan_reintentos(self):
        os.makedirs(os.path.dirname(self.ruta))
        for intentos in (None, "1", True, 1.5):
            with self.subTest(intentos=intentos):
                with open(self.ruta, "w", encoding="utf-8") as archivo:
                    json.dump({"turno": "2026-12-23-tarde", "estado": "fallido",
                               "intentos": intentos}, archivo)
                self.assertEqual(turnos.reservar(self.ruta, a_las(16))[0], "")

    def test_cerrar_sin_reserva_no_cambia_nada(self):
        turnos.escribir(self.ruta, "2026-12-23-tarde", "enviado", 1)
        turnos.cerrar(self.ruta, 0)
        self.assertEqual(turnos.leer(self.ruta)["estado"], "enviado")

    def test_contar_enviados(self):
        self.assertEqual(turnos.contar_enviados(self.log), 0)  # no hay registro
        self.assertEqual(turnos.contar_enviados(self._log(
            "Mensaje 1/3 enviado\nMensaje 2/3 no enviado: Bad Request\n"
            "Mensaje 3/3 enviado\nResumen de la porra enviado\n")), 2)
        self.assertEqual(turnos.contar_enviados(self._log(
            "Mensaje 1/1 no enviado: chat not found\n")), 0)
        self.assertEqual(turnos.contar_enviados(self._log(
            "Todas las fuentes fallaron; no se enviará ni se guardará nada.\n")), 0)

    def test_un_envio_cortado_a_medias_no_se_reintenta(self):
        # El radar escribe "Mensaje 1/40 enviado" al terminar: si se corta en
        # medio no hay ninguna línea, aunque ya hubieran salido mensajes.
        turnos.escribir(self.ruta, "2026-12-23-tarde", "reservado", 1)
        for texto in ("Empieza el envío\n", "Aviso: x\nEmpieza el envío\nAviso: y\n",
                      "Empieza el envío\nError inesperado durante el radar: x\n"):
            with self.subTest(texto=texto):
                enviados = turnos.contar_enviados(self._log(texto))
                self.assertIsNone(enviados)
                turnos.cerrar(self.ruta, enviados)
                self.assertEqual(turnos.reservar(self.ruta, a_las(16))[0], "")

    def test_un_fallo_antes_de_enviar_si_se_reintenta(self):
        for texto in ("", "Aviso: fuente lenta\n", "Error inesperado durante el radar: x\n"):
            with self.subTest(texto=texto):
                turnos.escribir(self.ruta, "2026-12-23-tarde", "reservado", 1)
                turnos.cerrar(self.ruta, turnos.contar_enviados(self._log(texto)))
                self.assertEqual(turnos.reservar(self.ruta, a_las(16))[0], "tarde")

    def test_linea_de_comandos(self):
        turnos.escribir(self.ruta, "2020-01-01-noche", "enviado", 1)
        salida = self.log + ".out"
        with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": salida}), \
             mock.patch("turnos.datetime") as reloj, redirect_stdout(io.StringIO()):
            reloj.now.return_value = a_las(16)
            self.assertEqual(turnos.main(["reservar", self.ruta]), 0)
            self._log("Mensaje 1/1 enviado\n")
            self.assertEqual(turnos.main(["cerrar", self.ruta, self.log]), 0)
            self.assertEqual(turnos.main(["otra"]), 2)
        with open(salida, encoding="utf-8") as archivo:
            self.assertEqual(archivo.read(), "momento=tarde\n")
        self.assertEqual(turnos.leer(self.ruta),
                         {"turno": "2026-12-23-tarde", "estado": "enviado", "intentos": 1})


if __name__ == "__main__":
    unittest.main()
