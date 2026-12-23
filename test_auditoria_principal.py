"""El programa principal de punta a punta, con el radar y Telegram simulados."""

import io
import sys
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

import noticias


def radar_con_una_noticia():
    noticia = {
        "titulo": "Titular", "enlace": "https://e.com/a", "fuente": "F",
        "categoria": "c", "fecha": time.time() - 60, "descripcion": "",
        "imagen": None, "tipo": "actualidad", "idioma": "es",
    }
    return {
        "categorias": [{"id": "c", "titulo": "C", "noticias": [noticia], "omitidas": {}}],
        "resumen": {"fuentes_consultadas": 1, "con_error": 0},
        "avisos": [], "dormidas": [],
    }


class TestPrograma(unittest.TestCase):
    def ejecutar(self, *opciones, **sustitutos):
        """Ejecuta main() sin red; devuelve (código, salida, mensajes enviados)."""
        enviados = []

        def enviar(mensajes, credenciales):
            enviados.extend(mensajes)
            return [{"ok": True, "error": None, "obligatoria": True} for _ in mensajes]

        salida = io.StringIO()
        with mock.patch.object(sys, "argv", ["noticias.py", "--sin-historial", *opciones]), \
             mock.patch.multiple(
                 noticias, construir_radar=mock.Mock(return_value=radar_con_una_noticia()),
                 **sustitutos), \
             mock.patch("noticias.telegram_envio.leer_credenciales", return_value={}), \
             mock.patch("noticias.telegram_envio.enviar_mensajes", side_effect=enviar), \
             redirect_stdout(salida):
            codigo = noticias.main()
        return codigo, salida.getvalue(), enviados

    def test_un_extra_roto_no_impide_enviar_las_noticias(self):
        # Resultados, tendencias y efeméride son un añadido: si una web cambia
        # de formato, ese día deben salir igualmente las noticias.
        for opcion, funcion in (
            ("--resultados", "texto_resultados_de_ayer"),
            ("--tendencias", "texto_tendencias_de_hoy"),
            ("--efemeride", "texto_efemeride_de_hoy"),
            ("--secciones=todas", "ejecutar_secciones"),
        ):
            with self.subTest(opcion):
                codigo, salida, enviados = self.ejecutar(
                    "--telegram", "--no-guardar", opcion,
                    **{funcion: mock.Mock(side_effect=AttributeError("formato nuevo"))})
                self.assertEqual(codigo, 0)
                self.assertIn("Titular", "".join(m["texto"] for m in enviados))
                self.assertIn("formato nuevo", salida)

    def test_los_extras_que_van_bien_se_envian(self):
        codigo, _, enviados = self.ejecutar(
            "--telegram", "--no-guardar", "--resultados", "--tendencias",
            texto_resultados_de_ayer=mock.Mock(return_value="GOLES"),
            texto_tendencias_de_hoy=mock.Mock(return_value="MODA"))
        self.assertEqual(codigo, 0)
        textos = [m["texto"] for m in enviados]
        self.assertLess(textos.index("GOLES"), textos.index("MODA"))

    def test_sin_poder_guardar_no_se_abren_encuestas_reales(self):
        # Quedarían huérfanas en el canal: nadie las cerraría ni contaría.
        for opcion in ("--no-guardar", "--solo-secciones"):
            with self.subTest(opcion):
                porra = mock.Mock(return_value=True)
                codigo, salida, _ = self.ejecutar(
                    "--telegram", "--porra", opcion, ejecutar_porra=porra,
                    ejecutar_secciones=mock.Mock(return_value=([], [])))
                porra.assert_not_called()
                self.assertEqual(codigo, 0)
                self.assertIn("orra", salida)

    def test_la_porra_simulada_si_se_muestra_sin_guardar(self):
        porra = mock.Mock(return_value=True)
        self.ejecutar("--telegram-simular", "--no-guardar", "--porra", ejecutar_porra=porra)
        porra.assert_called_once()


if __name__ == "__main__":
    unittest.main()
