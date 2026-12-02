"""Pruebas estáticas del workflow de GitHub Actions."""

import unittest
from pathlib import Path


RUTA = (
    Path(__file__).resolve().parent
    / ".github"
    / "workflows"
    / "radar.yml"
)

CONDICION_ACTIVA = 'if [ "$VAR_PRODUCCION_ACTIVA" = "true" ]; then'


class TestWorkflow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.texto = RUTA.read_text(encoding="utf-8")
        cls.lineas = cls.texto.splitlines()

    def _bloque(self, nombre):
        """Devuelve el texto de un paso concreto del workflow."""
        marca = f"- name: {nombre}"
        inicio = self.texto.index(marca)
        resto = self.texto[inicio + 1:]
        siguiente = resto.find("\n      - name: ")
        if siguiente == -1:
            return self.texto[inicio:]
        return self.texto[inicio:inicio + 1 + siguiente]

    def test_limites_definidos_una_sola_vez(self):
        definicion = (
            'RADAR_LIMITES: "--max-categoria 10 --dias 2"'
        )

        self.assertEqual(self.texto.count(definicion), 1)

    def test_sin_limite_de_imagenes(self):
        # Se quiere foto en todas las noticias que la tengan; un --imagenes
        # en el workflow volvería a limitarlas sin que se note.
        self.assertNotIn("--imagenes", self.texto)

    def test_input_historial_manual_por_defecto_no(self):
        inicio = self.texto.index("      historial:\n")
        bloque = self.texto[inicio:self.texto.index("\n\npermissions:")]

        self.assertIn("default: no", bloque)
        self.assertIn("type: choice", bloque)
        self.assertIn("          - no", bloque)
        self.assertIn("          - si", bloque)

    def _tramo_schedule(self):
        modo = self._bloque("Determinar modo")
        inicio = modo.index(
            'if [ "${{ github.event_name }}" = "schedule" ]; then'
        )
        fin = modo.index("\n          else\n", inicio)
        return modo[inicio:fin]

    def _ramas_schedule(self):
        tramo = self._tramo_schedule()
        inicio_var = tramo.index(CONDICION_ACTIVA)
        fin_activa = tramo.index("\n            else\n", inicio_var)
        return tramo[inicio_var:fin_activa], tramo[fin_activa:]

    def test_determinar_modo_publica_historial(self):
        modo = self._bloque("Determinar modo")
        tramo = self._tramo_schedule()
        rama_activa, rama_inactiva = self._ramas_schedule()
        inicio_condicion = tramo.index(CONDICION_ACTIVA)

        self.assertLess(tramo.index("historial=no"), inicio_condicion)
        self.assertIn("historial=si", rama_activa)
        self.assertNotIn("historial=si", rama_inactiva)
        self.assertIn('modo="$INPUT_MODO"', modo)
        self.assertIn('historial="$INPUT_HISTORIAL"', modo)
        self.assertIn(
            'echo "historial=$historial" >> "$GITHUB_OUTPUT"',
            modo,
        )

    def test_schedule_con_produccion_activa_usa_historial(self):
        tramo = self._tramo_schedule()
        rama_activa, rama_inactiva = self._ramas_schedule()

        self.assertIn("historial=no", tramo)
        self.assertIn("modo=produccion", rama_activa)
        self.assertIn("historial=si", rama_activa)
        self.assertNotIn("modo=desactivado", rama_activa)
        self.assertNotIn("historial=si", rama_inactiva)
        self.assertNotIn("inputs.historial", tramo)

    def test_schedule_sin_produccion_activa_queda_desactivado(self):
        tramo = self._tramo_schedule()
        _, rama_inactiva = self._ramas_schedule()
        inicio_condicion = tramo.index(CONDICION_ACTIVA)

        self.assertLess(tramo.index("historial=no"), inicio_condicion)
        self.assertIn("modo=desactivado", rama_inactiva)
        self.assertNotIn("modo=produccion", rama_inactiva)
        self.assertNotIn("historial=si", rama_inactiva)

    def test_schedule_desactivado_no_ejecuta_pasos_remotos(self):
        tramo = self._tramo_schedule()
        _, rama_inactiva = self._ramas_schedule()
        condicion_historial = "steps.modo.outputs.historial == 'si'"

        self.assertIn("historial=no", tramo)
        self.assertIn("modo=desactivado", rama_inactiva)
        self.assertNotIn("historial=si", rama_inactiva)
        for nombre in (
            "Checkout de la rama historial",
            "Validar historial",
            "Guardar historial en la rama",
        ):
            bloque = self._bloque(nombre)
            self.assertIn(
                "steps.modo.outputs.modo == 'produccion'",
                bloque,
            )
            self.assertIn(condicion_historial, bloque)
        self.assertIn(
            "python -u noticias.py --telegram --sin-historial "
            "--no-guardar $RADAR_LIMITES",
            self._bloque("Envío real"),
        )

    def test_simulacion_usa_los_limites_sin_comillas(self):
        simulacion = self._bloque("Simulación")
        comandos = [
            linea
            for linea in simulacion.splitlines()
            if "noticias.py --telegram-simular" in linea
        ]

        self.assertEqual(len(comandos), 1)
        self.assertTrue(
            comandos[0].rstrip().endswith("$RADAR_LIMITES $RADAR_RESULTADOS")
        )
        self.assertNotIn('"$RADAR_LIMITES"', comandos[0])
        self.assertNotIn('"$RADAR_RESULTADOS"', comandos[0])
        self.assertIn("--sin-historial", comandos[0])
        self.assertIn("--no-guardar", comandos[0])

    def test_simulacion_no_envia_ni_usa_secretos(self):
        simulacion = self._bloque("Simulación")

        self.assertIn(
            "if: steps.modo.outputs.modo == 'simulacion'",
            simulacion,
        )
        self.assertNotIn("TELEGRAM_BOT_TOKEN", simulacion)
        self.assertNotIn("TELEGRAM_CHAT_ID", simulacion)
        self.assertNotIn("secrets.", simulacion)
        self.assertNotIn("noticias.py --telegram ", simulacion)

    def test_produccion_con_historial_usa_los_limites_sin_comillas(self):
        envio = self._bloque("Envío real")
        comandos = [
            linea
            for linea in envio.splitlines()
            if "noticias.py --telegram --historial" in linea
        ]

        self.assertEqual(len(comandos), 1)
        self.assertTrue(
            comandos[0].rstrip().endswith("$RADAR_LIMITES $RADAR_RESULTADOS")
        )
        self.assertNotIn('"$RADAR_LIMITES"', comandos[0])
        self.assertNotIn('"$RADAR_RESULTADOS"', comandos[0])

    def test_produccion_sin_historial_usa_comando_exacto(self):
        envio = self._bloque("Envío real")

        self.assertIn(
            'if [ "${{ steps.modo.outputs.historial }}" = "si" ]; then',
            envio,
        )
        self.assertIn(
            "python -u noticias.py --telegram --sin-historial "
            "--no-guardar $RADAR_LIMITES",
            envio,
        )
        self.assertTrue(
            any(
                linea.strip()
                == (
                    "python -u noticias.py --telegram --sin-historial "
                    "--no-guardar $RADAR_LIMITES $RADAR_RESULTADOS"
                )
                for linea in envio.splitlines()
            )
        )

    def test_produccion_con_historial_mantiene_comando_actual(self):
        envio = self._bloque("Envío real")

        self.assertIn(
            "python -u noticias.py --telegram --historial "
            '"$GITHUB_WORKSPACE/historial-repo/datos/historial.json" '
            "$RADAR_LIMITES",
            envio,
        )

    def test_envio_real_solo_en_produccion(self):
        envio = self._bloque("Envío real")

        self.assertIn(
            "if: steps.modo.outputs.modo == 'produccion'",
            envio,
        )
        self.assertIn("TELEGRAM_BOT_TOKEN", envio)
        self.assertIn("TELEGRAM_CHAT_ID", envio)

    def test_condiciones_de_historial_remoto(self):
        condicion = (
            "if: steps.modo.outputs.modo == 'produccion' "
            "&& steps.modo.outputs.historial == 'si'"
        )

        for nombre in (
            "Checkout de la rama historial",
            "Validar historial",
        ):
            self.assertIn(condicion, self._bloque(nombre))

        guardar = self._bloque("Guardar historial en la rama")
        self.assertIn(
            condicion + " && steps.radar.outcome == 'success'",
            guardar,
        )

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

    def _scripts(self):
        """Devuelve el texto de cada `run:` del workflow, paso a paso."""
        scripts = []
        for trozo in self.texto.split("\n      - name: ")[1:]:
            if "        run:" in trozo:
                scripts.append(trozo[trozo.index("        run:"):])
        return scripts

    def test_ningun_script_inserta_inputs_ni_vars_directamente(self):
        scripts = self._scripts()

        self.assertGreater(len(scripts), 0)
        for script in scripts:
            self.assertNotIn("${{ inputs.", script)
            self.assertNotIn("${{ vars.", script)

    def test_determinar_modo_recibe_los_valores_por_env(self):
        modo = self._bloque("Determinar modo")
        env = modo[modo.index("        env:"):modo.index("        run:")]

        self.assertIn("INPUT_MODO: ${{ inputs.modo }}", env)
        self.assertIn("INPUT_HISTORIAL: ${{ inputs.historial }}", env)
        self.assertIn(
            "VAR_PRODUCCION_ACTIVA: ${{ vars.RADAR_PRODUCCION_ACTIVA }}",
            env,
        )

    def test_variables_de_entorno_se_usan_entre_comillas(self):
        script = self._bloque("Determinar modo")
        script = script[script.index("        run:"):]

        for variable in (
            "INPUT_MODO",
            "INPUT_HISTORIAL",
            "VAR_PRODUCCION_ACTIVA",
        ):
            self.assertIn(f'"${variable}"', script)
            self.assertNotIn(f" ${variable} ", script)
            self.assertNotIn(f"={variable}", script)

    def test_rama_de_historial_sin_cambios(self):
        self.assertIn("ref: historial", self.texto)
        self.assertIn("path: historial-repo", self.texto)
        self.assertIn(
            "historial-repo/datos/historial.json",
            self.texto,
        )
        self.assertIn("git push origin HEAD:historial", self.texto)

    def test_input_resultados_manual_por_defecto_no(self):
        inicio = self.texto.index("      resultados:\n")
        bloque = self.texto[inicio:self.texto.index("\n\npermissions:")]

        self.assertIn("default: no", bloque)
        self.assertIn("type: choice", bloque)
        self.assertIn("          - si", bloque)

    def test_resultados_solo_en_la_ejecucion_de_la_manana(self):
        tramo = self._tramo_schedule()

        self.assertIn("resultados=no", tramo)
        self.assertIn('if [ "$EVENTO_CRON" = "17 7 * * *" ]; then', tramo)
        self.assertIn("resultados=si", tramo)
        # Las otras dos horas no se nombran: se quedan en "no".
        self.assertNotIn("17 15", tramo)
        self.assertNotIn("17 23", tramo)

    def test_resultados_manual_y_salida(self):
        modo = self._bloque("Determinar modo")

        self.assertIn("INPUT_RESULTADOS: ${{ inputs.resultados }}", modo)
        self.assertIn("EVENTO_CRON: ${{ github.event.schedule }}", modo)
        self.assertIn('resultados="$INPUT_RESULTADOS"', modo)
        self.assertIn(
            'echo "resultados=$resultados" >> "$GITHUB_OUTPUT"', modo
        )

    def test_simulacion_y_envio_reciben_el_argumento_de_resultados(self):
        expresion = (
            "RADAR_RESULTADOS: ${{ steps.modo.outputs.resultados == 'si' "
            "&& '--resultados' || '' }}"
        )
        for nombre in ("Simulación", "Envío real"):
            with self.subTest(paso=nombre):
                self.assertIn(expresion, self._bloque(nombre))


if __name__ == "__main__":
    unittest.main()
