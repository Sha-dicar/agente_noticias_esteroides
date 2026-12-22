"""Pruebas independientes de tres defensas del historial.

1. El script real del paso "Validar historial" de radar.yml: se extrae del
   YAML y se ejecuta contra carpetas temporales.
2. historial.cargar() ante contenido tan anidado que provoca RecursionError.
3. Los límites de días y de entregas de secciones/salud_fuentes.py.

No usan la red ni la carpeta datos/ del proyecto. Las fechas se calculan a
partir de hoy para que las pruebas no caduquen.

Ejecutar desde la raíz del proyecto:
    python -m unittest test_validacion_independiente
"""

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import historial
from secciones import salud_fuentes


RAIZ = Path(historial.__file__).resolve().parent
WORKFLOW = RAIZ / ".github" / "workflows" / "radar.yml"

# JSON válido en apariencia, pero tan anidado que Python no puede leerlo.
MUY_ANIDADO = "[" * 200_000


def hace(**tiempo):
    """Fecha ISO en UTC de hace el tiempo indicado: hace(days=3)."""
    return (datetime.now(timezone.utc) - timedelta(**tiempo)).isoformat()


def linea(titulo="Un titular", visto=None):
    """Una línea del historial tal y como la escribe el radar."""
    return json.dumps(
        {
            "clave_enlace": "https://medio.example/" + titulo.replace(" ", "-"),
            "clave_titulo": titulo.lower(),
            "titulo": titulo,
            "fuente": "Medio",
            "categoria": "Ciencia",
            "visto": visto or hace(hours=1),
        },
        ensure_ascii=False,
    )


def script_del_paso(nombre):
    """Devuelve el bloque `run: |` de un paso, sin la sangría del YAML."""
    lineas = WORKFLOW.read_text(encoding="utf-8").splitlines()
    inicio = next(
        i for i, l in enumerate(lineas) if l.strip() == f"- name: {nombre}"
    )
    while lineas[inicio].strip() != "run: |":
        inicio += 1
    sangria_run = len(lineas[inicio]) - len(lineas[inicio].lstrip())

    # El bloque acaba en la primera línea con menos sangría que su contenido.
    bloque = []
    for texto in lineas[inicio + 1:]:
        if texto.strip() and len(texto) - len(texto.lstrip()) <= sangria_run:
            break
        bloque.append(texto)
    sangria = min(len(l) - len(l.lstrip()) for l in bloque if l.strip())
    return "\n".join(l[sangria:] for l in bloque).rstrip() + "\n"


def buscar_bash():
    """Ruta de un bash utilizable, o None.

    En Windows `bash` puede ser el de WSL, que no entiende las rutas de
    Windows: solo se acepta el de Git (su `uname` empieza por MINGW o MSYS).
    """
    candidatos = [shutil.which("bash")]
    if os.name == "nt":
        git = shutil.which("git")
        if git:
            for carpeta in Path(git).resolve().parents:
                candidatos.append(str(carpeta / "bin" / "bash.exe"))
    for candidato in candidatos:
        if not candidato or not os.path.isfile(candidato):
            continue
        try:
            prueba = subprocess.run(
                [candidato, "-c", "uname -s"], capture_output=True, timeout=20
            )
        except (OSError, subprocess.SubprocessError):
            continue
        sistema = prueba.stdout.decode("utf-8", errors="replace").strip()
        if prueba.returncode == 0 and (
            os.name != "nt" or sistema.startswith(("MINGW", "MSYS"))
        ):
            return candidato
    return None


class ValidarHistorial(unittest.TestCase):
    """Ejecuta el Python del paso "Validar historial" en una carpeta temporal."""

    @classmethod
    def setUpClass(cls):
        cls.paso = script_del_paso("Validar historial")
        encontrado = re.fullmatch(
            r"python - <<'PY'\n(.*\n)PY\n", cls.paso, re.DOTALL
        )
        if encontrado is None:
            raise AssertionError("El paso ya no es un único bloque python <<'PY'")
        cls.codigo = encontrado.group(1)

    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.trabajo = Path(temporal.name)
        self.datos = self.trabajo / "historial-repo" / "datos"
        self.meses = self.datos / "historial"
        self.meses.mkdir(parents=True)

        ahora = datetime.now(timezone.utc)
        self.limite = ahora - timedelta(days=historial.DIAS_HISTORIAL)
        self.mes_actual = ahora.strftime("%Y-%m")
        # El mes de hace 180 días aún se carga; el anterior ya no.
        self.mes_limite = self.limite.strftime("%Y-%m")
        self.mes_viejo = (
            self.limite.replace(day=1) - timedelta(days=1)
        ).strftime("%Y-%m")

    def escribir_mes(self, mes, contenido):
        if isinstance(contenido, str):
            contenido = contenido.encode("utf-8")
        (self.meses / f"{mes}.jsonl").write_bytes(contenido)

    def ejecutar(self, orden=None, entrada=None, **entorno):
        """Lanza la validación y devuelve (código, salida completa)."""
        proceso = subprocess.run(
            orden or [sys.executable, "-B", "-"],
            input=(entrada or self.codigo).encode("utf-8"),
            cwd=self.trabajo,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=60,
            # UTF-8 también en Windows, como en el runner de GitHub.
            env={**os.environ, "PYTHONUTF8": "1", **entorno},
        )
        # Los meses de setUp dejan de valer si justo ahora cambia el mes.
        limite = datetime.now(timezone.utc) - timedelta(
            days=historial.DIAS_HISTORIAL
        )
        if limite.strftime("%Y-%m") != self.mes_limite:
            self.skipTest("cambió el mes durante la prueba")
        return proceso.returncode, proceso.stdout.decode("utf-8", "replace")

    def acepta(self):
        codigo, salida = self.ejecutar()
        self.assertEqual(codigo, 0, salida)
        return salida

    def rechaza(self, motivo):
        """Debe parar con un motivo claro, no por un error de programación."""
        codigo, salida = self.ejecutar()
        self.assertEqual(codigo, 1, salida)
        self.assertNotIn("Traceback", salida)
        self.assertIn(motivo, salida)
        return salida

    # --- Qué tiene que existir ---

    def test_sin_carpeta_ni_json_antiguo_falla(self):
        self.meses.rmdir()
        self.rechaza("Falta el historial")
        self.datos.rmdir()
        self.rechaza("Falta el historial")

    def test_solo_el_json_antiguo_vacio_vale(self):
        # Es el estado inicial de la rama historial.
        self.meses.rmdir()
        (self.datos / "historial.json").write_text(
            '{"version": 1, "noticias": []}', encoding="utf-8"
        )
        self.acepta()

    def test_solo_la_carpeta_vale(self):
        self.acepta()  # carpeta vacía: todavía no hay ningún mes
        self.escribir_mes(self.mes_actual, linea() + "\n")
        self.assertIn("(1 noticias, 0 ilegibles)", self.acepta())

    def test_json_antiguo_estropeado_falla_aunque_la_carpeta_este_bien(self):
        self.escribir_mes(self.mes_actual, linea() + "\n")
        for contenido in ("", "{mal", "[]", '{"noticias": 3}', "{}"):
            with self.subTest(contenido):
                (self.datos / "historial.json").write_text(
                    contenido, encoding="utf-8"
                )
                self.rechaza("El historial no")

    # --- Líneas buenas y malas de un mes reciente ---

    def test_una_linea_mala_entre_buenas_solo_avisa(self):
        malas = {
            "a medio escribir": b'{"titulo": "cort',
            "no es UTF-8": b"\xff\xfe\x00",
            "lista": b"[1, 2]",
            "texto con la palabra visto": b'"visto"',
            "null": b"null",
            "sin fecha": b'{"titulo": "x"}',
            "fecha nula": b'{"visto": null}',
            "fecha numerica": b'{"visto": 20261222}',
            "fecha ilegible": b'{"visto": "ayer"}',
            "muy anidada": MUY_ANIDADO.encode(),
        }
        for nombre, mala in malas.items():
            with self.subTest(nombre):
                buena = linea("Ñandú 🦤").encode("utf-8")
                self.escribir_mes(
                    self.mes_actual, b"\n".join([buena, mala, buena, b""])
                )
                self.assertIn("(2 noticias, 1 ilegibles)", self.acepta())

    def test_un_mes_reciente_sin_ninguna_linea_buena_falla(self):
        contenidos = {
            "vacio": b"",
            "solo saltos de linea": b"\n\r\n  \n",
            "objeto sin campos": b"{}\n",
            "fecha ilegible": b'{"visto": "ayer"}\n',
            "roto": b'{"rota\n{"rota\n',
            "ceros": b"\0" * 64,
            "muy anidado": MUY_ANIDADO.encode(),
        }
        for nombre, contenido in contenidos.items():
            with self.subTest(nombre):
                self.escribir_mes(self.mes_actual, contenido)
                salida = self.rechaza("El historial no es válido")
                self.assertIn(f"{self.mes_actual}.jsonl", salida)

    def test_un_mes_bueno_no_tapa_a_otro_vacio(self):
        self.escribir_mes(self.mes_actual, linea() + "\n")
        self.escribir_mes(self.mes_limite, "")
        self.rechaza(f"{self.mes_limite}.jsonl")

    def test_vale_sin_salto_final_y_con_saltos_de_windows(self):
        for contenido in (linea(), linea() + "\r\n" + linea() + "\r\n"):
            with self.subTest(contenido[-2:]):
                self.escribir_mes(self.mes_actual, contenido)
                self.assertIn(" 0 ilegibles)", self.acepta())

    # --- Qué archivos se miran ---

    def test_limite_de_180_dias(self):
        self.escribir_mes(self.mes_actual, linea() + "\n")
        self.escribir_mes(self.mes_viejo, "todo roto\n")
        self.assertNotIn(self.mes_viejo, self.acepta())
        self.escribir_mes(self.mes_limite, "todo roto\n")
        self.rechaza(f"{self.mes_limite}.jsonl")

    def test_los_dias_y_la_ruta_son_los_del_radar(self):
        dias = re.findall(r"timedelta\(days=(\d+)\)", self.codigo)
        self.assertEqual(dias, [str(historial.DIAS_HISTORIAL)])
        texto = WORKFLOW.read_text(encoding="utf-8")
        ruta = re.search(r'--historial "\$GITHUB_WORKSPACE/([^"]+)"', texto)
        self.assertIn(f'Path("{ruta.group(1)}")', self.codigo)

    def test_los_archivos_ajenos_no_bloquean(self):
        # El radar solo lee AAAA-MM.jsonl: lo demás no puede parar el envío.
        self.escribir_mes(self.mes_actual, linea() + "\n")
        for nombre in (
            "notas.jsonl",
            f"{self.mes_actual} (copia).jsonl",
            f"{self.mes_actual}-01.jsonl",
            f"{self.mes_actual}.jsonl.tmp",
            "LEEME.txt",
        ):
            (self.meses / nombre).write_text("esto no es JSON", encoding="utf-8")
        self.acepta()

    # --- Porra ---

    def test_porra(self):
        self.escribir_mes(self.mes_actual, linea() + "\n")
        porra = self.datos / "porra.json"
        porra.write_text('{"pendientes": []}', encoding="utf-8")
        self.assertIn("Porra válida", self.acepta())
        for contenido in ("", "{mal", "[]", "{}", '{"pendientes": 3}'):
            with self.subTest(contenido):
                porra.write_text(contenido, encoding="utf-8")
                self.rechaza("El estado de la porra no")

    # --- El paso completo, con su heredoc, como lo lanza GitHub ---

    def test_el_paso_completo_en_bash(self):
        bash = buscar_bash()
        if bash is None:
            self.skipTest("no hay un bash utilizable")
        # `python` pasa a ser el intérprete de las pruebas; el resto del
        # script es, letra por letra, el del workflow.
        guion = self.trabajo / "paso.sh"
        guion.write_bytes(
            ('python() { "$PYTHON_DE_PRUEBA" "$@"; }\n' + self.paso).encode("utf-8")
        )
        orden = [bash, "--noprofile", "--norc", "-eo", "pipefail", "paso.sh"]
        interprete = Path(sys.executable).as_posix()
        for contenido, esperado in ((linea() + "\n", 0), ("", 1)):
            with self.subTest(codigo=esperado):
                self.escribir_mes(self.mes_actual, contenido)
                codigo, salida = self.ejecutar(
                    orden, PYTHON_DE_PRUEBA=interprete
                )
                self.assertEqual(codigo, esperado, salida)
                self.assertIn(f"{self.mes_actual}.jsonl", salida)
                self.assertNotIn("Traceback", salida)


class ContenidoMuyAnidado(unittest.TestCase):
    """historial.cargar() avisa y sigue: no pierde las noticias buenas."""

    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.carpeta = Path(temporal.name) / "historial"
        self.carpeta.mkdir()
        self.antiguo = Path(temporal.name) / "historial.json"

    def escribir(self, dias, *lineas):
        """Escribe líneas en el mes que corresponde a hace `dias` días."""
        mes = hace(days=dias)[:7]
        with open(self.carpeta / f"{mes}.jsonl", "ab") as archivo:
            archivo.write(("\n".join(lineas) + "\n").encode("utf-8"))

    def cargar(self):
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            registro = historial.cargar(str(self.carpeta))
        titulos = sorted(e["titulo"] for e in registro["noticias"])
        return titulos, salida.getvalue()

    def test_en_una_linea_de_un_mes(self):
        self.escribir(
            1,
            linea("Antes", hace(days=1)),
            MUY_ANIDADO,
            linea("Despues", hace(days=1)),
        )
        self.escribir(60, linea("Otro mes", hace(days=60)))
        titulos, salida = self.cargar()
        self.assertEqual(titulos, ["Antes", "Despues", "Otro mes"])
        self.assertIn("Aviso: 1 líneas ilegibles", salida)

    def test_en_el_json_antiguo(self):
        self.antiguo.write_text(MUY_ANIDADO, encoding="utf-8")
        self.escribir(1, linea("Una", hace(days=1)), linea("Dos", hace(days=1)))
        titulos, salida = self.cargar()
        self.assertEqual(titulos, ["Dos", "Una"])
        self.assertIn("Aviso: no se pudo leer el historial antiguo", salida)
        # Solo se lee: el archivo estropeado sigue como estaba.
        self.assertEqual(self.antiguo.read_text(encoding="utf-8"), MUY_ANIDADO)


class LimitesDeSaludFuentes(unittest.TestCase):
    """Avisa de lo habitual que calla: 3 entregas, de 14 a 90 días."""

    AHORA = datetime.now(timezone.utc)

    def calladas(self, *antiguedades, radar=None, enlace="https://m.example/a"):
        """¿Avisa de una fuente con entregas de hace estas duraciones?"""
        registro = {
            "version": 1,
            "noticias": [
                {
                    "clave_enlace": enlace,
                    "fuente": "Medio",
                    "categoria": "Ciencia",
                    "visto": (self.AHORA - antiguedad).isoformat(),
                }
                for antiguedad in antiguedades
            ],
        }
        resultado = salud_fuentes.generar(
            {"ahora": self.AHORA, "radar": radar or {}, "registro": registro}
        )
        return resultado is not None and "🔇 <b>Medio</b>" in resultado["texto"]

    def test_silencio_de_13_y_14_dias(self):
        dia, hora = timedelta(days=1), timedelta(hours=1)
        viejas = (30 * dia, 31 * dia)
        self.assertFalse(self.calladas(13 * dia, *viejas))
        self.assertFalse(self.calladas(14 * dia - hora, *viejas))
        self.assertTrue(self.calladas(14 * dia, *viejas))

    def test_silencio_de_90_y_91_dias(self):
        dia, hora = timedelta(days=1), timedelta(hours=1)
        self.assertTrue(self.calladas(*[90 * dia] * 3))
        self.assertTrue(self.calladas(*[91 * dia - hora] * 3))
        self.assertFalse(self.calladas(*[91 * dia] * 3))
        # Ni siquiera si fue muy habitual: probablemente ya no está en config.
        self.assertFalse(self.calladas(*[(120 + n) * dia for n in range(40)]))

    def test_minimo_de_tres_entregas_en_90_dias(self):
        dia = timedelta(days=1)
        self.assertFalse(self.calladas(20 * dia, 21 * dia))
        self.assertTrue(self.calladas(20 * dia, 21 * dia, 90 * dia))
        # Las de hace más de 90 días no ayudan a llegar al mínimo.
        self.assertFalse(
            self.calladas(20 * dia, 21 * dia, *[(91 + n) * dia for n in range(9)])
        )

    def test_no_avisa_si_publica_hoy_o_viene_de_google_news(self):
        entregas = [timedelta(days=n) for n in (20, 21, 22)]
        self.assertTrue(self.calladas(*entregas))
        hoy = {"categorias": [{"noticias": [{"fuente": "Medio"}]}]}
        self.assertFalse(self.calladas(*entregas, radar=hoy))
        self.assertFalse(
            self.calladas(*entregas, enlace="https://news.google.com/rss/a")
        )


if __name__ == "__main__":
    unittest.main()
