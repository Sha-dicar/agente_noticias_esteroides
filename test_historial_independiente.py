"""Pruebas independientes de historial.py, escritas a partir de los requisitos.

No usan la red ni la carpeta datos/ del proyecto: cada prueba trabaja en una
carpeta temporal propia. El reloj se fija en un instante conocido para poder
comprobar los límites (180 días, cambio de mes, cambio de año) con exactitud.

Ejecutar desde la raíz del proyecto:
    python -m unittest test_historial_independiente
"""

import builtins
import contextlib
import errno
import io
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import deduplicacion
import historial


UTC = timezone.utc
# Con este "ahora", hace 180 días era el 2026-06-23 a las 12:00 UTC.
AHORA = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)

open_real = builtins.open
replace_real = os.replace


def reloj(instante):
    """Sustituye el reloj de historial.py por uno parado en `instante`."""

    class RelojFijo(datetime):
        @classmethod
        def now(cls, tz=None):
            # Como el de verdad: sin zona devuelve la hora local, sin tzinfo.
            if tz is None:
                return instante.astimezone().replace(tzinfo=None)
            return instante.astimezone(tz)

    return mock.patch.object(historial, "datetime", RelojFijo)


def noticia(titulo="Un titular", enlace="https://medio.es/a", **extra):
    base = {
        "titulo": titulo,
        "enlace": enlace,
        "fuente": "Medio",
        "categoria": "Tecnología",
    }
    base.update(extra)
    return base


def entrada(titulo, visto):
    """Entrada tal y como queda escrita en el disco."""
    if isinstance(visto, datetime):
        visto = visto.isoformat()
    return {
        "clave_enlace": "https://medio.es/" + titulo.replace(" ", "-"),
        "clave_titulo": titulo.lower(),
        "titulo": titulo,
        "fuente": "Medio",
        "categoria": "Tecnología",
        "visto": visto,
    }


def linea(datos):
    return json.dumps(datos, ensure_ascii=False).encode("utf-8") + b"\n"


def titulos(registro):
    return [n["titulo"] for n in registro["noticias"]]


class Base(unittest.TestCase):
    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        self.raiz = temporal.name
        self.ruta = os.path.join(self.raiz, "sub", "historial")

    # --- utilidades -------------------------------------------------------
    def escribir(self, nombre, contenido):
        """Crea un archivo dentro de la carpeta del historial."""
        os.makedirs(self.ruta, exist_ok=True)
        with open_real(os.path.join(self.ruta, nombre), "wb") as archivo:
            archivo.write(contenido)

    def escribir_antiguo(self, contenido):
        os.makedirs(os.path.dirname(self.ruta), exist_ok=True)
        with open_real(self.ruta + ".json", "wb") as archivo:
            archivo.write(contenido)

    def leer(self, nombre):
        with open_real(os.path.join(self.ruta, nombre), "rb") as archivo:
            return archivo.read()

    def foto(self):
        """Todo lo que hay en el disco: {ruta relativa: (bytes, fecha)}."""
        resultado = {}
        for carpeta, subcarpetas, archivos in os.walk(self.raiz):
            for nombre in subcarpetas:
                ruta = os.path.join(carpeta, nombre)
                resultado[os.path.relpath(ruta, self.raiz)] = None
            for nombre in archivos:
                ruta = os.path.join(carpeta, nombre)
                with open_real(ruta, "rb") as archivo:
                    resultado[os.path.relpath(ruta, self.raiz)] = (
                        archivo.read(),
                        os.stat(ruta).st_mtime_ns,
                    )
        return resultado

    def cargar(self, ruta=None, ahora=AHORA):
        """Carga con el reloj parado; devuelve (registro, texto impreso)."""
        salida = io.StringIO()
        with reloj(ahora), contextlib.redirect_stdout(salida):
            registro = historial.cargar(ruta or self.ruta)
        return registro, salida.getvalue()

    def registrar(self, registro, *noticias, ahora=AHORA):
        with reloj(ahora):
            for una in noticias:
                historial.registrar(registro, una)

    def guardar(self, registro, ruta=None, ahora=AHORA):
        """Guarda; devuelve (resultado, texto impreso)."""
        salida = io.StringIO()
        with reloj(ahora), contextlib.redirect_stdout(salida):
            resultado = historial.guardar(registro, ruta or self.ruta)
        return resultado, salida.getvalue()


class FormatoEnDisco(Base):
    def test_una_noticia_json_por_linea_en_utf8(self):
        registro = historial.nuevo()
        self.registrar(
            registro,
            noticia("Año ñandú 🚀 «ok»", "https://m.es/1"),
            noticia('Con "comillas"\ny salto', "https://m.es/2"),
        )
        self.assertIs(self.guardar(registro)[0], True)

        self.assertEqual(os.listdir(self.ruta), ["2026-12.jsonl"])
        contenido = self.leer("2026-12.jsonl")
        self.assertNotIn(b"\r", contenido)
        self.assertTrue(contenido.endswith(b"\n"))
        lineas = contenido.decode("utf-8").split("\n")
        self.assertEqual(len(lineas), 3)  # dos noticias y el final vacío
        self.assertIn("Año ñandú 🚀", lineas[0])  # legible, no \u00f1
        datos = json.loads(lineas[0])
        self.assertEqual(datos["titulo"], "Año ñandú 🚀 «ok»")
        self.assertEqual(datos["fuente"], "Medio")
        self.assertEqual(datos["categoria"], "Tecnología")
        self.assertEqual(datetime.fromisoformat(datos["visto"]), AHORA)
        self.assertEqual(
            json.loads(lineas[1])["titulo"], 'Con "comillas"\ny salto'
        )

    def test_el_mes_es_el_de_utc_y_no_el_local(self):
        # 23:30 del 31 de diciembre en UTC-3 ya es 1 de enero en UTC, y
        # 00:30 del 1 de enero en UTC+2 todavía es 31 de diciembre en UTC.
        casos = [
            (datetime(2026, 12, 31, 23, 30, tzinfo=timezone(timedelta(hours=-3))),
             "2027-01.jsonl"),
            (datetime(2027, 1, 1, 0, 30, tzinfo=timezone(timedelta(hours=2))),
             "2026-12.jsonl"),
        ]
        for instante, archivo in casos:
            with self.subTest(archivo=archivo):
                registro = historial.nuevo()
                self.registrar(registro, noticia(), ahora=instante)
                ruta = os.path.join(self.raiz, archivo[:7])
                self.assertTrue(self.guardar(registro, ruta, instante)[0])
                self.assertEqual(os.listdir(ruta), [archivo])


class Cargar(Base):
    def test_valores_por_defecto(self):
        self.assertEqual(historial.DIAS_HISTORIAL, 180)
        self.assertEqual(
            historial.RUTA_POR_DEFECTO, os.path.join("datos", "historial")
        )

    def test_sin_nada_devuelve_vacio_y_no_crea_nada(self):
        registro, aviso = self.cargar()
        self.assertEqual(registro, {"version": 1, "noticias": []})
        self.assertEqual(aviso, "")
        self.assertEqual(self.foto(), {})

    def test_limite_exacto_de_180_dias(self):
        limite = AHORA - timedelta(days=180)
        self.escribir(
            "2026-06.jsonl",
            linea(entrada("caducada", limite - timedelta(seconds=1)))
            + linea(entrada("justa", limite))
            + linea(entrada("dentro", limite + timedelta(seconds=1))),
        )
        self.escribir("2026-09.jsonl", linea(entrada("media", "2026-09-10T00:00:00+00:00")))
        self.escribir("2026-12.jsonl", linea(entrada("reciente", AHORA)))
        registro, _ = self.cargar()
        self.assertEqual(titulos(registro), ["justa", "dentro", "media", "reciente"])
        self.assertEqual(set(registro), {"version", "noticias"})
        self.assertEqual(registro["version"], 1)

    def test_cargar_no_toca_el_disco(self):
        self.escribir("2025-01.jsonl", linea(entrada("vieja", "2025-01-01T00:00:00+00:00")))
        self.escribir("2026-12.jsonl", b"rota\n" + linea(entrada("a", AHORA))[:-1])
        self.escribir("2026-11.jsonl.tmp", b"resto")
        self.escribir_antiguo(b"{corrupto")
        antes = self.foto()
        self.cargar()
        self.assertEqual(self.foto(), antes)

    def test_no_abre_los_meses_caducados(self):
        for mes in ("2025-12", "2026-05", "2026-06", "2026-07", "2026-12"):
            self.escribir(mes + ".jsonl", linea(entrada(mes, AHORA)))
        abiertos = []

        def espia(ruta, *args, **kwargs):
            abiertos.append(os.path.basename(str(ruta)))
            return open_real(ruta, *args, **kwargs)

        with mock.patch("builtins.open", espia):
            registro, _ = self.cargar()
        meses = [nombre for nombre in abiertos if nombre.endswith(".jsonl")]
        self.assertEqual(
            sorted(meses), ["2026-06.jsonl", "2026-07.jsonl", "2026-12.jsonl"]
        )
        self.assertEqual(titulos(registro), ["2026-06", "2026-07", "2026-12"])

    def test_la_ventana_cruza_el_cambio_de_anio(self):
        self.escribir("2026-07.jsonl", linea(entrada("caducada", "2026-07-31T00:00:00+00:00")))
        self.escribir("2026-08.jsonl", linea(entrada("agosto", "2026-08-31T00:00:00+00:00")))
        self.escribir("2026-12.jsonl", linea(entrada("diciembre", "2026-12-31T00:00:00+00:00")))
        self.escribir("2027-02.jsonl", linea(entrada("febrero", "2027-02-10T00:00:00+00:00")))
        registro, _ = self.cargar(ahora=datetime(2027, 2, 10, 12, tzinfo=UTC))
        self.assertEqual(titulos(registro), ["agosto", "diciembre", "febrero"])

    def test_ignora_archivos_ajenos_sin_quejarse(self):
        ajena = linea(entrada("ajena", AHORA))
        for nombre in (
            "2026-12.json", "2026-12.jsonl.tmp", "2026-12.jsonl.bak",
            "2026-12-01.jsonl", "copia 2026-12.jsonl", "a2026-12.jsonl",
            "notas.jsonl", "9999.jsonl", "README.md",
        ):
            self.escribir(nombre, ajena)
        os.makedirs(os.path.join(self.ruta, "zz_carpeta"))
        self.escribir("2026-12.jsonl", linea(entrada("buena", AHORA)))
        registro, aviso = self.cargar()
        self.assertEqual(titulos(registro), ["buena"])
        self.assertEqual(aviso, "")

    def test_salta_con_aviso_las_lineas_ilegibles(self):
        self.escribir(
            "2026-12.jsonl",
            linea(entrada("una", AHORA))
            + b"<<<<<<< HEAD\n"           # conflicto de Git
            + b'{"titulo": "cort\n'       # línea a medias
            + b"\xff\xfe\x00mal\n"        # no es UTF-8
            + b'"solo un texto"\n[1]\nnull\n7\n'  # JSON que no es una noticia
            + b"\n   \n"                  # vacías: no son un error
            + linea(entrada("dos", AHORA)),
        )
        registro, aviso = self.cargar()
        self.assertEqual(titulos(registro), ["una", "dos"])
        self.assertIn("2026-12.jsonl", aviso)
        self.assertIn("7", aviso)  # cuántas se han saltado

    def test_lineas_vacias_o_crlf_no_dan_aviso(self):
        bruto = linea(entrada("una", AHORA)) + b"\n" + linea(entrada("dos", AHORA))
        self.escribir("2026-12.jsonl", bruto.replace(b"\n", b"\r\n"))
        registro, aviso = self.cargar()
        self.assertEqual(titulos(registro), ["una", "dos"])
        self.assertEqual(aviso, "")

    def test_descarta_entradas_con_fecha_ilegible(self):
        sin_fecha = entrada("sin fecha", AHORA)
        del sin_fecha["visto"]
        malas = [sin_fecha] + [
            entrada("mala", valor) for valor in ("ayer", "", None, 5, [], {})
        ]
        self.escribir(
            "2026-12.jsonl",
            b"".join(map(linea, malas)) + linea(entrada("buena", AHORA)),
        )
        self.assertEqual(titulos(self.cargar()[0]), ["buena"])

    def test_fechas_sin_zona_o_con_otra_zona(self):
        # Sin zona se entiende UTC; con zona se compara el instante real.
        self.escribir(
            "2026-06.jsonl",
            linea(entrada("sin zona dentro", "2026-06-23T12:00:01"))
            + linea(entrada("sin zona fuera", "2026-06-23T11:59:59"))
            + linea(entrada("otra zona dentro", "2026-06-23T10:00:01-02:00"))
            + linea(entrada("otra zona fuera", "2026-06-23T13:59:59+02:00")),
        )
        self.assertEqual(
            titulos(self.cargar()[0]), ["sin zona dentro", "otra zona dentro"]
        )

    def test_un_mes_que_no_se_puede_abrir_no_impide_leer_los_demas(self):
        self.escribir("2026-11.jsonl", linea(entrada("noviembre", AHORA)))
        os.makedirs(os.path.join(self.ruta, "2026-10.jsonl"))  # ¡una carpeta!
        registro, aviso = self.cargar()
        self.assertEqual(titulos(registro), ["noviembre"])
        self.assertIn("2026-10.jsonl", aviso)

    def test_la_carpeta_es_en_realidad_un_archivo(self):
        os.makedirs(os.path.dirname(self.ruta))
        with open_real(self.ruta, "wb") as archivo:
            archivo.write(b"no soy una carpeta")
        antes = self.foto()
        registro, aviso = self.cargar()
        self.assertEqual(registro["noticias"], [])
        self.assertIn("Aviso", aviso)
        self.registrar(registro, noticia())
        self.assertIs(self.guardar(registro)[0], False)
        self.assertEqual(self.foto(), antes)


class Guardar(Base):
    def test_anade_al_final_y_conserva_lo_anterior_byte_a_byte(self):
        # Contenido "raro" a propósito: nada de esto se puede reescribir.
        previo = (
            b'{"visto":"2026-12-01T00:00:00+00:00",   "titulo":"espacios"}\r\n'
            + b"linea rota\n\n\xff\xfe\n"
            + linea(entrada("con \u2028 dentro", AHORA))
        )
        self.escribir("2026-12.jsonl", previo)
        self.escribir("2026-11.jsonl", b"no se toca")
        antes = self.foto()
        registro, _ = self.cargar()
        self.assertIn("con \u2028 dentro", titulos(registro))
        self.registrar(registro, noticia("Nueva"))
        self.assertIs(self.guardar(registro)[0], True)

        contenido = self.leer("2026-12.jsonl")
        self.assertTrue(contenido.startswith(previo))
        anadido = contenido[len(previo):]
        self.assertEqual(anadido.count(b"\n"), 1)
        self.assertEqual(json.loads(anadido)["titulo"], "Nueva")
        noviembre = os.path.join("sub", "historial", "2026-11.jsonl")
        self.assertEqual(self.foto()[noviembre], antes[noviembre])

    def test_nunca_borra_meses_viejos(self):
        viejo = linea(entrada("vieja", "2020-01-01T00:00:00+00:00"))
        self.escribir("2020-01.jsonl", viejo)
        # Dentro del mes en curso también puede haber líneas caducadas.
        self.escribir("2026-12.jsonl", viejo)
        registro, _ = self.cargar()
        self.assertEqual(registro["noticias"], [])
        self.registrar(registro, noticia("Nueva"))
        self.assertTrue(self.guardar(registro)[0])
        self.assertEqual(self.leer("2020-01.jsonl"), viejo)
        self.assertTrue(self.leer("2026-12.jsonl").startswith(viejo))
        self.assertEqual(
            sorted(os.listdir(self.ruta)), ["2020-01.jsonl", "2026-12.jsonl"]
        )

    def test_guardar_dos_veces_no_duplica(self):
        registro = historial.nuevo()
        self.registrar(registro, noticia("Uno"))
        self.assertTrue(self.guardar(registro)[0])
        primera = self.leer("2026-12.jsonl")
        self.assertTrue(self.guardar(registro)[0])
        self.assertEqual(self.leer("2026-12.jsonl"), primera)
        # Y lo que se registre después sí se añade, una sola vez.
        self.registrar(registro, noticia("Dos"))
        self.assertTrue(self.guardar(registro)[0])
        self.assertEqual(titulos(self.cargar()[0]), ["Uno", "Dos"])

    def test_sin_nada_nuevo_no_escribe(self):
        self.escribir("2026-12.jsonl", linea(entrada("a", AHORA))[:-1])
        antes = self.foto()
        self.assertIs(self.guardar(self.cargar()[0])[0], True)
        self.assertEqual(self.foto(), antes)
        # Tampoco crea la carpeta si no existía.
        otra = os.path.join(self.raiz, "otra")
        self.assertIs(self.guardar(historial.nuevo(), otra)[0], True)
        self.assertFalse(os.path.exists(otra))

    def test_cruce_de_mes(self):
        registro = historial.nuevo()
        fin = datetime(2026, 12, 31, 23, 59, 59, tzinfo=UTC)
        inicio = datetime(2027, 1, 1, 0, 0, 1, tzinfo=UTC)
        self.registrar(registro, noticia("Vieja"), ahora=fin)
        self.registrar(registro, noticia("Nueva"), ahora=inicio)
        self.assertTrue(self.guardar(registro, ahora=inicio)[0])
        self.assertIn("Vieja", self.leer("2026-12.jsonl").decode())
        self.assertNotIn("Nueva", self.leer("2026-12.jsonl").decode())
        self.assertIn("Nueva", self.leer("2027-01.jsonl").decode())
        self.assertNotIn("Vieja", self.leer("2027-01.jsonl").decode())
        self.assertEqual(titulos(self.cargar(ahora=inicio)[0]), ["Vieja", "Nueva"])

    def test_repara_una_ultima_linea_sin_salto(self):
        sin_salto = linea(entrada("previa", AHORA))[:-1]
        for final, legibles in ((sin_salto, ["previa", "Nueva"]),
                                (b'{"titulo": "cort', ["Nueva"])):
            with self.subTest(final=final):
                self.escribir("2026-12.jsonl", final)
                registro, _ = self.cargar()
                self.registrar(registro, noticia("Nueva"))
                self.assertTrue(self.guardar(registro)[0])
                self.assertTrue(
                    self.leer("2026-12.jsonl").startswith(final + b'\n{"')
                )
                self.assertEqual(titulos(self.cargar()[0]), legibles)

    def test_un_archivo_vacio_no_gana_una_linea_en_blanco(self):
        self.escribir("2026-12.jsonl", b"")
        registro, _ = self.cargar()
        self.registrar(registro, noticia())
        self.assertTrue(self.guardar(registro)[0])
        self.assertTrue(self.leer("2026-12.jsonl").startswith(b"{"))


class FallosAlGuardar(Base):
    """Ante un OSError: False, sin .tmp, sin daños y se puede reintentar."""

    def comprobar_fallo_y_reintento(self, fallo):
        previo = linea(entrada("previa", AHORA))
        self.escribir("2026-12.jsonl", previo)
        antes = self.foto()
        registro, _ = self.cargar()
        self.registrar(registro, noticia("Nueva"))
        with fallo:
            resultado, aviso = self.guardar(registro)
        self.assertIs(resultado, False)
        self.assertNotEqual(aviso.strip(), "")
        self.assertEqual(self.foto(), antes)  # ni daños ni restos .tmp
        self.assertEqual(titulos(registro), ["previa", "Nueva"])
        self.assertIs(self.guardar(registro)[0], True)
        self.assertEqual(titulos(self.cargar()[0]), ["previa", "Nueva"])

    def test_falla_el_cambio_final(self):
        self.comprobar_fallo_y_reintento(
            mock.patch("os.replace", side_effect=PermissionError("bloqueado"))
        )

    def test_disco_lleno_a_media_escritura(self):
        def abrir(ruta, modo="r", *args, **kwargs):
            archivo = open_real(ruta, modo, *args, **kwargs)
            if not set(modo) & set("wax+"):
                return archivo
            escribir = archivo.write

            class Lleno:
                """Escribe la mitad y falla, como un disco sin espacio."""

                def __enter__(self):
                    return self

                def __exit__(self, *_):
                    archivo.close()

                def __getattr__(self, nombre):
                    return getattr(archivo, nombre)

                def write(self, datos):
                    escribir(datos[: len(datos) // 2])
                    raise OSError(errno.ENOSPC, "No queda espacio")

            return Lleno()

        self.comprobar_fallo_y_reintento(mock.patch("builtins.open", abrir))

    def test_no_se_puede_leer_el_mes_existente(self):
        # Si no se puede leer lo anterior, jamás se debe sustituir por lo nuevo.
        def abrir(ruta, *args, **kwargs):
            if str(ruta).endswith("2026-12.jsonl"):
                raise PermissionError(errno.EACCES, "bloqueado", ruta)
            return open_real(ruta, *args, **kwargs)

        self.comprobar_fallo_y_reintento(mock.patch("builtins.open", abrir))

    def test_no_se_puede_crear_la_carpeta(self):
        registro = historial.nuevo()
        self.registrar(registro, noticia("Nueva"))
        with mock.patch("os.makedirs", side_effect=PermissionError("no")):
            self.assertIs(self.guardar(registro)[0], False)
        self.assertEqual(self.foto(), {})
        self.assertTrue(self.guardar(registro)[0])
        self.assertEqual(titulos(self.cargar()[0]), ["Nueva"])

    def test_falla_solo_uno_de_los_dos_meses(self):
        fin = datetime(2026, 12, 31, 23, 59, tzinfo=UTC)
        inicio = datetime(2027, 1, 1, 0, 1, tzinfo=UTC)
        for roto in ("2027-01", "2026-12"):
            with self.subTest(roto=roto):
                self.ruta = os.path.join(self.raiz, "falla-" + roto)
                registro = historial.nuevo()
                self.registrar(registro, noticia("Dic"), ahora=fin)
                self.registrar(registro, noticia("Ene"), ahora=inicio)

                def replace(origen, destino):
                    if roto in os.path.basename(str(destino)):
                        raise PermissionError("bloqueado")
                    return replace_real(origen, destino)

                with mock.patch("os.replace", replace):
                    self.assertIs(self.guardar(registro, ahora=inicio)[0], False)
                    # Un segundo intento que también falla tampoco duplica.
                    self.assertIs(self.guardar(registro, ahora=inicio)[0], False)
                self.assertNotIn(roto + ".jsonl", os.listdir(self.ruta))
                self.assertFalse(
                    [n for n in os.listdir(self.ruta) if n.endswith(".tmp")]
                )
                self.assertIs(self.guardar(registro, ahora=inicio)[0], True)
                for mes, titulo in (("2026-12", "Dic"), ("2027-01", "Ene")):
                    lineas = self.leer(mes + ".jsonl").splitlines()
                    self.assertEqual(
                        [json.loads(una)["titulo"] for una in lineas], [titulo]
                    )

    @unittest.skipUnless(os.name == "nt", "el bloqueo de archivos es de Windows")
    def test_archivo_abierto_por_otro_programa(self):
        # Fallo real, sin simular: Windows no deja sustituir un archivo abierto.
        previo = linea(entrada("previa", AHORA))
        self.escribir("2026-12.jsonl", previo)
        registro, _ = self.cargar()
        self.registrar(registro, noticia("Nueva"))
        with open_real(os.path.join(self.ruta, "2026-12.jsonl"), "rb"):
            self.assertIs(self.guardar(registro)[0], False)
        self.assertEqual(os.listdir(self.ruta), ["2026-12.jsonl"])
        self.assertEqual(self.leer("2026-12.jsonl"), previo)
        self.assertTrue(self.guardar(registro)[0])
        self.assertEqual(titulos(self.cargar()[0]), ["previa", "Nueva"])


class CaracteresImposibles(Base):
    def test_surrogate_suelto_se_guarda_como_interrogacion(self):
        registro = historial.nuevo()
        self.registrar(
            registro,
            noticia("Antes", "https://m.es/1"),
            noticia("Cohete \ud83d roto", "https://m.es/2"),
            noticia("Después 🚀", "https://m.es/3"),
        )
        self.assertIs(self.guardar(registro)[0], True)
        self.leer("2026-12.jsonl").decode("utf-8")  # no debe lanzar
        recargado, aviso = self.cargar()
        self.assertEqual(aviso, "")
        self.assertEqual(
            titulos(recargado), ["Antes", "Cohete ? roto", "Después 🚀"]
        )
        # Por enlace se sigue reconociendo.
        self.assertTrue(
            historial.esta_vista(
                noticia("Cohete \ud83d roto", "https://m.es/2"), recargado
            )
        )


class ArchivoAntiguo(Base):
    def antiguo(self, *entradas):
        return json.dumps(
            {"version": 1, "noticias": list(entradas)}, ensure_ascii=False, indent=2
        ).encode("utf-8")

    def test_se_lee_junto_a_la_carpeta_y_nunca_se_modifica(self):
        bruto = self.antiguo(
            entrada("Año viejo", AHORA - timedelta(days=181)),
            entrada("Año nuevo", AHORA - timedelta(days=100)),
        )
        self.escribir_antiguo(bruto)
        clave = os.path.join("sub", "historial.json")
        antes = self.foto()[clave]
        registro, aviso = self.cargar()
        self.assertEqual(aviso, "")
        self.assertEqual(titulos(registro), ["Año nuevo"])

        self.registrar(registro, noticia("Hoy"))
        self.assertTrue(self.guardar(registro)[0])
        self.assertEqual(self.foto()[clave], antes)
        # Lo antiguo no se copia a la carpeta mensual: solo va lo nuevo.
        self.assertEqual(len(self.leer("2026-12.jsonl").splitlines()), 1)
        self.assertEqual(titulos(self.cargar()[0]), ["Año nuevo", "Hoy"])

    def test_la_ruta_con_json_equivale_a_la_carpeta(self):
        self.escribir_antiguo(self.antiguo(entrada("Antigua", AHORA)))
        registro, _ = self.cargar(self.ruta + ".json")
        self.assertEqual(titulos(registro), ["Antigua"])
        self.registrar(registro, noticia("Hoy"))
        self.assertTrue(self.guardar(registro, self.ruta + ".json")[0])
        self.assertEqual(os.listdir(self.ruta), ["2026-12.jsonl"])
        for ruta in (self.ruta, self.ruta + ".json", self.ruta + "/"):
            with self.subTest(ruta=ruta):
                self.assertEqual(titulos(self.cargar(ruta)[0]), ["Antigua", "Hoy"])

    def test_existe(self):
        rutas = (self.ruta, self.ruta + ".json")
        self.assertEqual([historial.existe(r) for r in rutas], [False, False])
        self.escribir_antiguo(self.antiguo())
        self.assertEqual([historial.existe(r) for r in rutas], [True, True])
        os.remove(self.ruta + ".json")
        os.makedirs(self.ruta)
        self.assertEqual([historial.existe(r) for r in rutas], [True, True])

    def test_corrupto_avisa_sin_excepcion_y_no_se_toca(self):
        self.escribir("2026-12.jsonl", linea(entrada("mensual", AHORA)))
        for bruto in (
            b"", b"{a medias", b"\xff\xfe\x00", b"[]", b"null", b"3",
            b'{"version": 1}', b'{"noticias": {"a": 1}}', b'{"noticias": null}',
        ):
            with self.subTest(bruto=bruto):
                self.escribir_antiguo(bruto)
                antes = self.foto()
                registro, aviso = self.cargar()
                self.assertEqual(titulos(registro), ["mensual"])
                self.assertIn("historial.json", aviso)
                self.registrar(registro, noticia("Nueva"))
                self.assertEqual(self.foto(), antes)

    def test_entradas_raras_dentro_del_antiguo(self):
        self.escribir_antiguo(
            self.antiguo("texto", None, 3, {}, entrada("buena", AHORA))
        )
        self.assertEqual(titulos(self.cargar()[0]), ["buena"])


class Reconocer(Base):
    def setUp(self):
        super().setUp()
        registro = historial.nuevo()
        self.registrar(
            registro,
            noticia("Lanzan un COHETE   nuevo", "https://WWW.Medio.es/n/1/?utm_source=x"),
            noticia("Sin enlace real", ""),
            noticia("", "https://medio.es/sin-titulo"),
        )
        self.assertTrue(self.guardar(registro)[0])
        self.registro, _ = self.cargar()

    def vista(self, titulo, enlace):
        """Comprueba con índice y sin él: tienen que coincidir."""
        una = noticia(titulo, enlace)
        sin_indice = historial.esta_vista(una, self.registro)
        con_indice = historial.esta_vista(
            una, self.registro, historial.crear_indice(self.registro)
        )
        self.assertIs(sin_indice, con_indice)
        return con_indice

    def test_por_enlace(self):
        self.assertTrue(self.vista("Otro titular", "https://www.medio.es/n/1#fin"))
        self.assertTrue(self.vista("Otro", "https://medio.es/sin-titulo"))

    def test_por_titulo(self):
        self.assertTrue(self.vista("lanzan un cohete nuevo", "https://otro.es/9"))

    def test_lo_no_visto(self):
        self.assertFalse(self.vista("Otra cosa", "https://www.medio.es/n/2"))
        # No tener enlace o título no hace iguales a dos noticias.
        self.assertFalse(self.vista("Otra cosa", ""))
        self.assertFalse(self.vista("", "https://medio.es/otra"))

    def test_registrada_y_aun_sin_guardar_tambien_cuenta(self):
        self.registrar(self.registro, noticia("Recién salida", "https://m.es/z"))
        self.assertTrue(self.vista("Recién salida", ""))

    def test_indice_de_deduplicacion(self):
        ahora = AHORA.timestamp()
        indice = deduplicacion.preparar_indice_historial(self.registro, ahora=ahora)
        self.assertIn("lanzan un cohete nuevo", indice["titulos"])
        self.assertIn("https://www.medio.es/n/1", indice["enlaces"])
        self.assertNotIn(None, indice["titulos"] | indice["enlaces"])
        self.assertEqual(len(indice["recientes"]), 3)
        self.assertTrue(
            historial.esta_vista(
                noticia("lanzan un cohete nuevo", ""), self.registro, indice
            )
        )
        # Pasadas 48 horas ya no cuenta como "misma historia".
        despues = deduplicacion.preparar_indice_historial(
            self.registro, ahora=ahora + 49 * 3600
        )
        self.assertEqual(despues["recientes"], [])

    def test_misma_historia_de_otro_medio_tras_recargar(self):
        registro = historial.nuevo()
        self.registrar(
            registro,
            noticia("Terremoto en Indonesia deja heridos", "https://uno.es/1"),
        )
        self.guardar(registro)
        registro, _ = self.cargar()
        ahora = AHORA.timestamp()
        indice = deduplicacion.preparar_indice_historial(registro, ahora=ahora)
        otra = noticia("Un terremoto sacude Indonesia", "https://dos.es/7", fuente="Dos")
        ajena = noticia("Receta de croquetas caseras", "https://dos.es/8", fuente="Dos")
        self.assertTrue(
            deduplicacion.historia_ya_entregada(otra, registro, indice, ahora=ahora)
        )
        self.assertFalse(
            deduplicacion.historia_ya_entregada(ajena, registro, indice, ahora=ahora)
        )


if __name__ == "__main__":
    unittest.main()
