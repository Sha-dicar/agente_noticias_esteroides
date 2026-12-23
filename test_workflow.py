"""Pruebas del workflow de GitHub Actions (estáticas, salvo TestValidarHistorial)."""

import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
from datetime import datetime, timezone
from pathlib import Path

import historial


RUTA = (
    Path(__file__).resolve().parent
    / ".github"
    / "workflows"
    / "radar.yml"
)

CONDICION_ACTIVA = 'if [ "$VAR_PRODUCCION_ACTIVA" = "true" ]; then'

# Argumentos con los que terminan los comandos del radar. Cada mensaje extra
# añade su variable (vacía cuando no toca) y va sin comillas para que, vacía,
# no se pase ningún argumento.
VARIABLES_EXTRA = (
    "$RADAR_RESULTADOS",
    "$RADAR_TENDENCIAS",
    "$RADAR_EFEMERIDE",
)
# Sin historial no se pasa la porra: no habría dónde guardar sus encuestas.
# Las secciones del boletín y su momento van siempre al final.
FINAL_SECCIONES = " $RADAR_SECCIONES $RADAR_MOMENTO --web publico"
FINAL_SIN_PORRA = "$RADAR_LIMITES " + " ".join(VARIABLES_EXTRA) + FINAL_SECCIONES
FINAL_COMANDO = (
    "$RADAR_LIMITES " + " ".join(VARIABLES_EXTRA) + " $RADAR_PORRA" + FINAL_SECCIONES
)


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
            comandos[0].rstrip().endswith(FINAL_COMANDO)
        )
        for variable in ("$RADAR_LIMITES", "$RADAR_PORRA") + VARIABLES_EXTRA:
            self.assertNotIn(f'"{variable}"', comandos[0])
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
            comandos[0].rstrip().endswith(FINAL_COMANDO)
        )
        for variable in ("$RADAR_LIMITES", "$RADAR_PORRA") + VARIABLES_EXTRA:
            self.assertNotIn(f'"{variable}"', comandos[0])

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
                    "--no-guardar " + FINAL_SIN_PORRA
                )
                for linea in envio.splitlines()
            )
        )

    def test_produccion_con_historial_mantiene_comando_actual(self):
        envio = self._bloque("Envío real")

        self.assertIn(
            "python -u noticias.py --telegram --historial "
            '"$GITHUB_WORKSPACE/historial-repo/datos/historial" '
            '--porra-archivo "$GITHUB_WORKSPACE/historial-repo/datos/porra.json" '
            '--cache-feeds "$GITHUB_WORKSPACE/historial-repo/datos/cache_feeds.json" '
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

    def test_se_intenta_cada_20_minutos_y_decide_turnos_py(self):
        # GitHub retrasa horas las ejecuciones: con un solo intento por turno,
        # el boletín de las 07:17 llegó a salir a las 14:59.
        self.assertIn("cron: '7,27,47 * * * *'", self.texto)
        self.assertEqual(self.texto.count("- cron:"), 1)
        self.assertIn("turnos.py reservar historial-repo/datos/turno.json", self.texto)
        # Los dos trabajos miran la hora de Madrid, no la UTC de GitHub.
        self.assertEqual(self.texto.count("TZ: Europe/Madrid"), 2)

    def test_el_turno_se_sube_antes_de_enviar(self):
        turno = self.texto[self.texto.index("\n  turno:\n"):self.texto.index("\n  radar:\n")]
        self.assertLess(turno.index("turnos.py reservar"), turno.index("git push"))
        self.assertIn("set -euo pipefail", turno)
        self.assertIn("vars.RADAR_PRODUCCION_ACTIVA == 'true'", turno)
        self.assertNotIn("TELEGRAM", turno)
        radar = self.texto[self.texto.index("\n  radar:\n"):]
        self.assertIn("needs: turno", radar)
        # Si la reserva no se pudo subir, no se envía nada.
        self.assertIn("github.event_name != 'schedule' || "
                      "(needs.turno.result == 'success' && "
                      "needs.turno.outputs.momento != '')", radar)

    def test_en_las_manuales_tambien_se_publica_la_web(self):
        # Ahí el trabajo "turno" se omite; sin !cancelled() GitHub omitiría
        # también los que dependen de él.
        web = self.texto[self.texto.index("\n  web:\n"):]
        self.assertIn("!cancelled() && needs.radar.result == 'success'", web)

    def test_el_turno_se_cierra_antes_de_guardar_el_historial(self):
        cerrar = self._bloque("Cerrar el turno")
        self.assertIn("always() && github.event_name == 'schedule'", cerrar)
        self.assertIn('turnos.py cerrar historial-repo/datos/turno.json "$RUNNER_TEMP/radar.log"',
                      cerrar)
        self.assertLess(self.texto.index("- name: Cerrar el turno"),
                        self.texto.index("- name: Guardar historial en la rama"))
        self.assertIn("git add -f datos/turno.json",
                      self._bloque("Guardar historial en la rama"))
        self.assertIn("steps.radar.outcome != 'success'",
                      self._bloque("Liberar el turno si no se llegó a enviar"))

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
            "historial-repo/datos/historial",
            self.texto,
        )
        self.assertIn("git push origin HEAD:historial", self.texto)

    def test_input_resultados_manual_por_defecto_no(self):
        inicio = self.texto.index("      resultados:\n")
        bloque = self.texto[inicio:self.texto.index("\n\npermissions:")]

        self.assertIn("default: no", bloque)
        self.assertIn("type: choice", bloque)
        self.assertIn("          - si", bloque)

    def _condicion_previa(self, linea_buscada):
        """Devuelve la línea anterior a `linea_buscada` en el tramo programado."""
        lineas = [linea.strip() for linea in self._tramo_schedule().splitlines()]
        self.assertEqual(lineas.count(linea_buscada), 1)
        return lineas[lineas.index(linea_buscada) - 1]

    def test_resultados_solo_en_la_ejecucion_de_la_manana(self):
        tramo = self._tramo_schedule()

        self.assertIn("resultados=no", tramo)
        self.assertEqual(
            self._condicion_previa("resultados=si"),
            'if [ "$TURNO" = "manana" ]; then',
        )
        # La de la tarde no se nombra: va sin resultados ni tendencias.
        self.assertNotIn("tarde", tramo)

    def test_tendencias_solo_en_la_ejecucion_de_la_noche(self):
        tramo = self._tramo_schedule()

        self.assertIn("tendencias=no", tramo)
        self.assertEqual(
            self._condicion_previa("tendencias=si"),
            'if [ "$TURNO" = "noche" ]; then',
        )

    def test_input_tendencias_manual_por_defecto_no(self):
        inicio = self.texto.index("      tendencias:\n")
        bloque = self.texto[inicio:self.texto.index("\n\npermissions:")]

        self.assertIn("default: no", bloque)
        self.assertIn("type: choice", bloque)
        self.assertIn("          - si", bloque)

    def test_tendencias_manual_y_salida(self):
        modo = self._bloque("Determinar modo")

        self.assertIn("INPUT_TENDENCIAS: ${{ inputs.tendencias }}", modo)
        self.assertIn('tendencias="$INPUT_TENDENCIAS"', modo)
        self.assertIn(
            'echo "tendencias=$tendencias" >> "$GITHUB_OUTPUT"', modo
        )

    def test_simulacion_y_envio_reciben_el_argumento_de_tendencias(self):
        expresion = (
            "RADAR_TENDENCIAS: ${{ steps.modo.outputs.tendencias == 'si' "
            "&& '--tendencias' || '' }}"
        )
        for nombre in ("Simulación", "Envío real"):
            with self.subTest(paso=nombre):
                self.assertIn(expresion, self._bloque(nombre))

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


    def test_efemeride_solo_en_la_ejecucion_de_la_manana(self):
        tramo = self._tramo_schedule()

        self.assertIn("efemeride=no", tramo)
        self.assertEqual(
            self._condicion_previa("efemeride=si"),
            'if [ "$TURNO" = "manana" ]; then',
        )

    def test_input_efemeride_manual_por_defecto_no(self):
        inicio = self.texto.index("      efemeride:\n")
        bloque = self.texto[inicio:self.texto.index("\n\npermissions:")]

        self.assertIn("default: no", bloque)
        self.assertIn("type: choice", bloque)
        self.assertIn("          - si", bloque)

    def test_efemeride_manual_y_salida(self):
        modo = self._bloque("Determinar modo")

        self.assertIn("INPUT_EFEMERIDE: ${{ inputs.efemeride }}", modo)
        self.assertIn('efemeride="$INPUT_EFEMERIDE"', modo)
        self.assertIn(
            'echo "efemeride=$efemeride" >> "$GITHUB_OUTPUT"', modo
        )

    def test_simulacion_y_envio_reciben_el_argumento_de_efemeride(self):
        expresion = (
            "RADAR_EFEMERIDE: ${{ steps.modo.outputs.efemeride == 'si' "
            "&& '--efemeride' || '' }}"
        )
        for nombre in ("Simulación", "Envío real"):
            with self.subTest(paso=nombre):
                self.assertIn(expresion, self._bloque(nombre))


    def test_porra_solo_en_la_ejecucion_de_la_manana(self):
        tramo = self._tramo_schedule()

        self.assertIn("porra=no", tramo)
        self.assertEqual(
            self._condicion_previa("porra=si"),
            'if [ "$TURNO" = "manana" ]; then',
        )

    def test_input_porra_manual_por_defecto_no(self):
        inicio = self.texto.index("      porra:\n")
        bloque = self.texto[inicio:self.texto.index("\n\npermissions:")]

        self.assertIn("default: no", bloque)
        self.assertIn("          - si", bloque)

    def test_porra_manual_y_salida(self):
        modo = self._bloque("Determinar modo")

        self.assertIn("INPUT_PORRA: ${{ inputs.porra }}", modo)
        self.assertIn('porra="$INPUT_PORRA"', modo)
        self.assertIn('echo "porra=$porra" >> "$GITHUB_OUTPUT"', modo)

    def test_simulacion_y_envio_reciben_el_argumento_de_porra(self):
        expresion = (
            "RADAR_PORRA: ${{ steps.modo.outputs.porra == 'si' "
            "&& '--porra' || '' }}"
        )
        for nombre in ("Simulación", "Envío real"):
            with self.subTest(paso=nombre):
                self.assertIn(expresion, self._bloque(nombre))

    def test_sin_historial_no_se_abre_la_porra(self):
        envio = self._bloque("Envío real")
        sin_historial = [
            linea for linea in envio.splitlines() if "--sin-historial" in linea
        ]

        self.assertEqual(len(sin_historial), 1)
        self.assertNotIn("$RADAR_PORRA", sin_historial[0])

    def test_el_estado_de_la_porra_se_guarda_en_la_rama(self):
        guardar = self._bloque("Guardar historial en la rama")

        self.assertIn("if [ -f datos/porra.json ]; then", guardar)
        self.assertIn("git add -f datos/porra.json", guardar)

    def test_la_carpeta_del_historial_se_guarda_en_la_rama(self):
        guardar = self._bloque("Guardar historial en la rama")

        self.assertIn("if [ -d datos/historial ]; then", guardar)
        self.assertIn("git add -f datos/historial\n", guardar)

    def test_la_cache_de_feeds_se_guarda_en_la_rama(self):
        guardar = self._bloque("Guardar historial en la rama")

        self.assertIn("if [ -f datos/cache_feeds.json ]; then", guardar)
        self.assertIn("git add -f datos/cache_feeds.json", guardar)

    def test_checkout_historial_usa_fetch_depth_uno(self):
        checkout = self._bloque("Checkout de la rama historial")

        self.assertIn("fetch-depth: 1", checkout)
        self.assertNotIn("fetch-depth: 0", checkout)

    def test_determinar_modo_imprime_y_publica_cron(self):
        modo = self._bloque("Determinar modo")

        self.assertIn('echo "cron=$EVENTO_CRON" >> "$GITHUB_OUTPUT"', modo)
        self.assertIn('echo "Cron: ${EVENTO_CRON:-manual}"', modo)

    def test_validar_historial_valida_porra_si_existe(self):
        validar = self._bloque("Validar historial")

        self.assertIn('Path("historial-repo/datos/porra.json")', validar)
        self.assertIn("if ruta_porra.is_file():", validar)

    def test_resumen_incluye_cron_extras_y_detalle_del_log(self):
        resumen = self._bloque("Resumen")

        self.assertIn("steps.modo.outputs.cron", resumen)
        self.assertIn("Extras: resultados=", resumen)
        self.assertIn("radar.log", resumen)
        self.assertIn("Mensajes enviados:", resumen)
        self.assertIn("for item in fallidos[:15]:", resumen)
        self.assertIn("Fuentes con error:", resumen)

    def test_secciones_auto_con_momento_del_turno(self):
        tramo = self._tramo_schedule()
        self.assertIn("secciones=auto", tramo)
        self.assertIn('momento="$TURNO"', tramo)
        self.assertIn("TURNO: ${{ needs.turno.outputs.momento }}",
                      self._bloque("Determinar modo"))

    def test_web_se_publica_sin_romper_el_envio(self):
        self.assertIn("uses: actions/upload-pages-artifact@v4", self.texto)
        self.assertIn("uses: actions/deploy-pages@v4", self.texto)
        subir = self._bloque("Subir la web como artefacto de Pages")
        self.assertIn("continue-on-error: true", subir)
        # Pages solo se usa si el usuario lo activa (necesita repo público o plan de pago).
        self.assertIn("vars.RADAR_WEB_ACTIVA == 'true'", subir)
        self.assertIn("needs.radar.outputs.web == 'si'", self.texto)

    def test_secciones_y_momento_validados(self):
        modo = self._bloque("Determinar modo")
        self.assertIn('INPUT_SECCIONES: ${{ inputs.secciones }}', modo)
        self.assertIn('case "$secciones" in auto|todas) ;; *) secciones=no ;; esac', modo)
        self.assertIn('case "$momento" in manana|tarde|noche) ;; *) momento=auto ;; esac', modo)
        self.assertNotIn("${{ inputs.secciones }}\n", modo.split("run:")[1])


class TestValidarHistorial(unittest.TestCase):
    """Ejecuta de verdad el script de Python del paso "Validar historial"."""

    def setUp(self):
        texto = RUTA.read_text(encoding="utf-8")
        bloque = texto[texto.index("- name: Validar historial"):]
        inicio = bloque.index("<<'PY'\n") + len("<<'PY'\n")
        fin = bloque.index("\n          PY\n")
        self.script = textwrap.dedent(bloque[inicio:fin])

        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.raiz = Path(temporal.name)
        self.datos = self.raiz / "historial-repo" / "datos"
        self.datos.mkdir(parents=True)

    def _validar(self):
        proceso = subprocess.run(
            [sys.executable, "-X", "utf8", "-c", self.script],
            cwd=self.raiz, capture_output=True, text=True, encoding="utf-8",
        )
        return proceso.returncode, proceso.stdout + proceso.stderr

    def _mes(self, contenido, nombre=None):
        # Por defecto, el mes actual: los de hace más de 180 días no se miran.
        nombre = nombre or datetime.now(timezone.utc).strftime("%Y-%m")
        (self.datos / "historial").mkdir(exist_ok=True)
        (self.datos / "historial" / f"{nombre}.jsonl").write_bytes(contenido)

    def test_un_mes_caducado_y_roto_no_bloquea_el_envio(self):
        self._mes(b"{roto\n", nombre="2020-01")
        self._mes(b'{"visto": "2026-12-01T00:00:00+00:00"}\n')
        codigo, salida = self._validar()
        self.assertEqual(codigo, 0, salida)

    def test_los_180_dias_coinciden_con_historial_py(self):
        self.assertIn(f"timedelta(days={historial.DIAS_HISTORIAL})", self.script)

    def test_falla_si_no_hay_historial(self):
        codigo, salida = self._validar()
        self.assertEqual(codigo, 1)
        self.assertIn("Falta el historial", salida)

    def test_acepta_el_json_antiguo_vacio_de_la_rama_actual(self):
        (self.datos / "historial.json").write_text(
            json.dumps({"version": 1, "noticias": []}), encoding="utf-8"
        )
        self.assertEqual(self._validar()[0], 0)

    def test_acepta_meses_aunque_haya_una_linea_rota(self):
        self._mes(b'{"visto": "2026-12-01T00:00:00+00:00"}\n{roto\n')
        codigo, salida = self._validar()
        self.assertEqual(codigo, 0, salida)
        self.assertIn("1 noticias, 1 ilegibles", salida)

    def test_falla_si_un_mes_no_tiene_ninguna_linea_buena(self):
        self._mes(b"{roto\n\xff\n")
        codigo, salida = self._validar()
        self.assertEqual(codigo, 1)
        self.assertIn("no es válido", salida)


if __name__ == "__main__":
    unittest.main()
