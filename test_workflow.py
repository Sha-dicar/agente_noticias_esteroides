"""Pruebas estáticas del workflow de GitHub Actions."""

import unittest
from pathlib import Path


RUTA = (
    Path(__file__).resolve().parent
    / ".github"
    / "workflows"
    / "radar.yml"
)


class TestWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.texto = RUTA.read_text(encoding="utf-8")
        cls.lineas = cls.texto.splitlines()

    def test_limites_definidos_una_sola_vez(self):
        definicion = (
            'RADAR_LIMITES: "--max-categoria 10 --imagenes 2 --dias 2"'
        )

        self.assertEqual(self.texto.count(definicion), 1)

    def test_simulacion_usa_los_limites_sin_comillas(self):
        comandos = [
            linea
            for linea in self.lineas
            if "noticias.py --telegram-simular" in linea
        ]

        self.assertEqual(len(comandos), 1)
        self.assertTrue(comandos[0].rstrip().endswith("$RADAR_LIMITES"))
        self.assertNotIn('"$RADAR_LIMITES"', comandos[0])
        self.assertIn("--sin-historial", comandos[0])
        self.assertIn("--no-guardar", comandos[0])

    def test_produccion_usa_los_limites_sin_comillas(self):
        comandos = [
            linea
            for linea in self.lineas
            if "noticias.py --telegram --historial" in linea
        ]

        self.assertEqual(len(comandos), 1)
        self.assertTrue(comandos[0].rstrip().endswith("$RADAR_LIMITES"))
        self.assertNotIn('"$RADAR_LIMITES"', comandos[0])

    def test_horarios_y_zona_horaria_sin_cambios(self):
        for cron in ("17 7 * * *", "17 15 * * *", "17 23 * * *"):
            self.assertIn(f"cron: '{cron}'", self.texto)

        self.assertEqual(
            self.texto.count("timezone: 'Europe/Madrid'"),
            3,
        )

    def test_permisos_y_concurrencia_sin_cambios(self):
        self.assertIn("permissions:\n  contents: write", self.texto)
        self.assertIn("group: radar-noticias", self.texto)
        self.assertIn("cancel-in-progress: false", self.texto)

    def test_secretos_y_activacion_sin_cambios(self):
        self.assertIn("TELEGRAM_BOT_TOKEN", self.texto)
        self.assertIn("TELEGRAM_CHAT_ID", self.texto)
        self.assertIn("vars.RADAR_PRODUCCION_ACTIVA", self.texto)

    def test_rama_de_historial_sin_cambios(self):
        self.assertIn("ref: historial", self.texto)
        self.assertIn("path: historial-repo", self.texto)
        self.assertIn(
            "historial-repo/datos/historial.json",
            self.texto,
        )
        self.assertIn("git push origin HEAD:historial", self.texto)


if __name__ == "__main__":
    unittest.main()
