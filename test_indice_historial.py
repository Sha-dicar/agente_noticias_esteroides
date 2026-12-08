"""Pruebas del índice del historial, que se prepara una vez por ejecución.

El índice no debe cambiar ningún resultado: se compara con implementaciones de
referencia que recorren el historial entero, como se hacía antes.
"""

import copy
import json
import random
import time
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

import fuentes
import historial
import noticias


AHORA = 1_800_000_000
HORA = 3600


def esta_vista_referencia(noticia, registro):
    """Comportamiento anterior: recorre todo el historial."""
    enlace = fuentes.clave_enlace(noticia["enlace"])
    titulo = fuentes.clave_titulo(noticia["titulo"])
    for entrada in registro["noticias"]:
        if not isinstance(entrada, dict):
            continue
        if (enlace is not None and entrada.get("clave_enlace") == enlace) or (
            titulo is not None and entrada.get("clave_titulo") == titulo
        ):
            return True
    return False


def entrada_misma_historia_referencia(noticia, registro):
    """Comportamiento anterior: interpreta la fecha de cada entrada cada vez."""
    limite = AHORA - noticias.HORAS_MISMA_HISTORIA * 3600
    medio = noticias._medio(noticia["enlace"], noticia["fuente"])
    for entrada in registro["noticias"]:
        if not isinstance(entrada, dict):
            continue
        try:
            visto = datetime.fromisoformat(entrada["visto"])
            if visto.tzinfo is None:
                visto = visto.replace(tzinfo=timezone.utc)
            if visto.timestamp() < limite:
                continue
        except (KeyError, TypeError, ValueError):
            continue
        if noticias.misma_historia(
            noticia["titulo"],
            medio,
            entrada.get("titulo") or "",
            noticias._medio(entrada.get("clave_enlace"), entrada.get("fuente")),
            noticias._cobertura_para(
                noticia.get("categoria"), entrada.get("categoria")
            ),
        ):
            return entrada
    return None


VOCABULARIO = [
    "nvidia", "madrid", "euroliga", "starship", "revolut", "pattinson",
    "jensen", "barcelona", "premier", "inteligencia", "artificial", "bolsa",
    "mercado", "partido", "victoria", "derrota", "entrenador", "fichaje",
    "lesion", "gobierno", "salario", "huelga", "tesla", "apple", "google",
    "ibex", "puntos", "campeon", "liga", "gol",
]
CATEGORIAS = ["ia", "actualidad", "futbol", "baloncesto"]


def titulo_aleatorio(azar):
    return " ".join(azar.sample(VOCABULARIO, azar.randint(2, 6)))


def fecha_visto(azar, indice):
    """Fechas válidas (recientes y antiguas) y algunas inválidas o ausentes."""
    tipo = azar.random()
    base = datetime.fromtimestamp(AHORA, timezone.utc)
    if tipo < 0.55:
        return (base - timedelta(hours=azar.randint(0, 47))).isoformat()
    if tipo < 0.80:
        return (base - timedelta(hours=azar.randint(49, 90 * 24))).isoformat()
    if tipo < 0.85:
        return (base - timedelta(hours=3)).replace(tzinfo=None).isoformat()
    if tipo < 0.90:
        return "no es una fecha"
    if tipo < 0.95:
        return None
    return indice


def crear_registro(azar, entradas=200):
    registro = historial.nuevo()
    for i in range(entradas):
        titulo = titulo_aleatorio(azar)
        entrada = {
            "clave_enlace": fuentes.clave_enlace(
                f"https://medio{i % 12}.example.com/n/{i}"
            ),
            "clave_titulo": fuentes.clave_titulo(titulo),
            "titulo": titulo,
            "fuente": f"Fuente {i % 12}",
            "categoria": azar.choice(CATEGORIAS),
            "visto": fecha_visto(azar, i),
        }
        if i % 25 == 0:
            entrada["clave_enlace"] = None
        if i % 31 == 0:
            entrada["clave_titulo"] = None
        if i % 37 == 0:
            del entrada["visto"]
        if i % 41 == 0:
            entrada["clave_enlace"] = ["no", "es", "texto"]
        if i % 43 == 0:
            entrada.pop("titulo")
        registro["noticias"].append(entrada)
    registro["noticias"].extend([None, "texto", 5, ["lista"]])
    return registro


def crear_candidatas(azar, registro, cantidad=200):
    candidatas = []
    entradas = [e for e in registro["noticias"] if isinstance(e, dict)]
    for i in range(cantidad):
        modo = azar.random()
        if modo < 0.15 and entradas:
            origen = azar.choice(entradas)
            enlace = origen.get("clave_enlace")
            enlace = enlace if isinstance(enlace, str) else f"https://nuevo{i}.com/x"
            titulo = f"{titulo_aleatorio(azar)} {i}"
        elif modo < 0.30 and entradas:
            origen = azar.choice(entradas)
            titulo = origen.get("titulo") or titulo_aleatorio(azar)
            enlace = f"https://nuevo{i}.example.org/y"
        else:
            titulo = titulo_aleatorio(azar)
            enlace = f"https://medio{azar.randint(0, 20)}.example.com/c/{i}"
        candidatas.append(
            {
                "titulo": titulo,
                "enlace": enlace,
                "fuente": f"Fuente {azar.randint(0, 20)}",
                "categoria": azar.choice(CATEGORIAS),
                "fecha": AHORA - azar.randint(0, 40) * HORA,
            }
        )
    return candidatas


class ListaQueCuentaIteraciones(list):
    """Lista que cuenta cuántas veces se recorre."""

    def __init__(self, *args):
        super().__init__(*args)
        self.recorridos = 0

    def __iter__(self):
        self.recorridos += 1
        return super().__iter__()


class TestCrearIndice(unittest.TestCase):
    def test_conjuntos_de_claves(self):
        registro = {
            "version": 1,
            "noticias": [
                {"clave_enlace": "https://a.com/1", "clave_titulo": "uno"},
                {"clave_enlace": "https://b.com/2", "clave_titulo": "dos"},
            ],
        }

        indice = historial.crear_indice(registro)

        self.assertEqual(
            indice["enlaces"], {"https://a.com/1", "https://b.com/2"}
        )
        self.assertEqual(indice["titulos"], {"uno", "dos"})

    def test_ignora_entradas_y_claves_inutiles(self):
        registro = {
            "version": 1,
            "noticias": [
                None,
                "texto",
                5,
                {},
                {"clave_enlace": None, "clave_titulo": None},
                {"clave_enlace": ["lista"], "clave_titulo": 3},
                {"clave_enlace": "https://a.com/1"},
                {"clave_titulo": "uno"},
            ],
        }

        indice = historial.crear_indice(registro)

        self.assertEqual(indice["enlaces"], {"https://a.com/1"})
        self.assertEqual(indice["titulos"], {"uno"})

    def test_historial_vacio(self):
        indice = historial.crear_indice(historial.nuevo())

        self.assertEqual(indice, {"enlaces": set(), "titulos": set()})

    def test_no_modifica_el_registro(self):
        registro = crear_registro(random.Random(1), 50)
        copia = copy.deepcopy(registro)

        historial.crear_indice(registro)
        with mock.patch("noticias.time.time", return_value=AHORA):
            noticias.preparar_indice_historial(registro)

        self.assertEqual(registro, copia)
        self.assertEqual(
            json.dumps(registro, sort_keys=True),
            json.dumps(copia, sort_keys=True),
        )


class TestEquivalencia(unittest.TestCase):
    def setUp(self):
        parche = mock.patch("noticias.time.time", return_value=AHORA)
        parche.start()
        self.addCleanup(parche.stop)

    def comparar(self, semilla):
        azar = random.Random(semilla)
        registro = crear_registro(azar)
        candidatas = crear_candidatas(azar, registro)
        indice = noticias.preparar_indice_historial(registro)

        vistas = historias = 0
        for candidata in candidatas:
            esperada_vista = esta_vista_referencia(candidata, registro)
            esperada_historia = entrada_misma_historia_referencia(
                candidata, registro
            )

            self.assertEqual(
                historial.esta_vista(candidata, registro, indice),
                esperada_vista,
            )
            self.assertEqual(
                historial.esta_vista(candidata, registro), esperada_vista
            )
            # Misma entrada (no solo "alguna"): conserva el orden del historial.
            self.assertIs(
                noticias._entrada_misma_historia(candidata, registro, indice),
                esperada_historia,
            )
            self.assertIs(
                noticias._entrada_misma_historia(candidata, registro),
                esperada_historia,
            )
            self.assertEqual(
                noticias.historia_ya_entregada(candidata, registro, indice),
                esperada_historia is not None,
            )
            vistas += esperada_vista
            historias += esperada_historia is not None
        return vistas, historias

    def test_mismos_resultados_con_historiales_aleatorios(self):
        total_vistas = total_historias = 0
        for semilla in range(3):
            with self.subTest(semilla=semilla):
                vistas, historias = self.comparar(semilla)
                total_vistas += vistas
                total_historias += historias

        # Que la prueba no sea vacía: hay coincidencias de los dos tipos.
        self.assertGreater(total_vistas, 20)
        self.assertGreater(total_historias, 20)

    def test_historial_vacio(self):
        registro = historial.nuevo()
        indice = noticias.preparar_indice_historial(registro)
        noticia = {
            "titulo": "Nvidia Jensen",
            "enlace": "https://a.com/1",
            "fuente": "A",
            "categoria": "ia",
            "fecha": AHORA,
        }

        self.assertFalse(historial.esta_vista(noticia, registro, indice))
        self.assertFalse(noticias.historia_ya_entregada(noticia, registro, indice))
        self.assertEqual(indice["recientes"], [])

    def test_registro_ausente_no_coincide(self):
        noticia = {
            "titulo": "Nvidia Jensen",
            "enlace": "https://a.com/1",
            "fuente": "A",
            "fecha": AHORA,
        }

        self.assertFalse(noticias.historia_ya_entregada(noticia, None))
        self.assertIsNone(noticias._entrada_misma_historia(noticia, {}))


class TestNoRecorreElHistorial(unittest.TestCase):
    def setUp(self):
        parche = mock.patch("noticias.time.time", return_value=AHORA)
        parche.start()
        self.addCleanup(parche.stop)

    def registro_con_contador(self, entradas=200):
        azar = random.Random(7)
        registro = crear_registro(azar, entradas)
        registro["noticias"] = ListaQueCuentaIteraciones(registro["noticias"])
        candidatas = crear_candidatas(azar, registro, 100)
        # Crear las candidatas también recorre la lista: se vuelve a cero.
        registro["noticias"].recorridos = 0
        return registro, candidatas

    def test_con_indice_no_se_recorre_el_historial_por_candidata(self):
        registro, candidatas = self.registro_con_contador()
        indice = noticias.preparar_indice_historial(registro)
        recorridos_al_preparar = registro["noticias"].recorridos

        for candidata in candidatas:
            historial.esta_vista(candidata, registro, indice)
            noticias._entrada_misma_historia(candidata, registro, indice)

        self.assertEqual(registro["noticias"].recorridos, recorridos_al_preparar)

    def test_sin_indice_si_se_recorre_en_cada_llamada(self):
        registro, candidatas = self.registro_con_contador(50)

        for candidata in candidatas[:10]:
            historial.esta_vista(candidata, registro)

        self.assertGreaterEqual(registro["noticias"].recorridos, 10)

    def test_preparar_el_indice_recorre_el_historial_dos_veces_en_total(self):
        registro, _ = self.registro_con_contador()

        noticias.preparar_indice_historial(registro)

        # Una para las claves y otra para las entradas recientes.
        self.assertEqual(registro["noticias"].recorridos, 2)

    def test_la_fecha_se_interpreta_una_vez_por_entrada_y_ejecucion(self):
        registro, candidatas = self.registro_con_contador()
        # Las entradas sin "visto" no llegan a interpretarse.
        con_visto = [
            e
            for e in registro["noticias"]
            if isinstance(e, dict) and "visto" in e
        ]
        registro["noticias"].recorridos = 0
        real = datetime.fromisoformat

        with mock.patch(
            "deduplicacion.datetime", wraps=datetime
        ) as falso_datetime:
            falso_datetime.fromisoformat = mock.Mock(side_effect=real)
            indice = noticias.preparar_indice_historial(registro)
            interpretaciones = falso_datetime.fromisoformat.call_count
            for candidata in candidatas:
                noticias._entrada_misma_historia(candidata, registro, indice)

        self.assertEqual(interpretaciones, len(con_visto))
        self.assertEqual(
            falso_datetime.fromisoformat.call_count, interpretaciones
        )

    def test_las_palabras_de_las_entradas_se_calculan_una_vez(self):
        registro, candidatas = self.registro_con_contador()
        indice = noticias.preparar_indice_historial(registro)
        recientes = len(indice["recientes"])
        self.assertGreater(recientes, 10)
        original = fuentes.palabras_clave

        with mock.patch(
            "noticias.fuentes.palabras_clave", side_effect=original
        ) as contador:
            for candidata in candidatas:
                noticias._entrada_misma_historia(candidata, registro, indice)

        # Solo las de cada candidata: una llamada por candidata, no una por
        # candidata y entrada.
        self.assertEqual(contador.call_count, len(candidatas))

    def test_las_entradas_recientes_llevan_sus_datos_ya_calculados(self):
        registro = historial.nuevo()
        registro["noticias"].append(
            {
                "clave_enlace": "https://www.bbc.co.uk/a",
                "clave_titulo": "x",
                "titulo": "Jensen Huang vuelve a Nvidia",
                "fuente": "BBC",
                "categoria": "ia",
                "visto": datetime.fromtimestamp(
                    AHORA - HORA, timezone.utc
                ).isoformat(),
            }
        )

        (reciente,) = noticias.preparar_indice_historial(registro)["recientes"]

        self.assertIs(reciente["entrada"], registro["noticias"][0])
        self.assertEqual(
            reciente["palabras"], fuentes.palabras_clave("Jensen Huang vuelve a Nvidia")
        )
        self.assertEqual(reciente["medio"], "bbc.co.uk")
        self.assertEqual(reciente["categoria"], "ia")

    def test_solo_entran_las_entradas_de_las_ultimas_48_horas(self):
        registro = historial.nuevo()
        for horas in (1, 47, 49, 500):
            registro["noticias"].append(
                {
                    "titulo": f"T{horas}",
                    "visto": datetime.fromtimestamp(
                        AHORA - horas * HORA, timezone.utc
                    ).isoformat(),
                }
            )

        recientes = noticias.preparar_indice_historial(registro)["recientes"]

        self.assertEqual(
            [r["entrada"]["titulo"] for r in recientes], ["T1", "T47"]
        )


FUENTE = {
    "nombre": "Fuente",
    "url": "https://feeds.example.com/fuente",
    "idioma": "es",
    "tipo": "actualidad",
}


def entrada_feed(titulo, enlace, hace=HORA):
    return {
        "title": titulo,
        "link": enlace,
        "summary": "",
        "published_parsed": time.gmtime(AHORA - hace),
    }


class TestEnElRadar(unittest.TestCase):
    def registro(self):
        registro = historial.nuevo()
        registro["noticias"].extend(
            [
                {
                    "clave_enlace": fuentes.clave_enlace("https://a.com/vista"),
                    "clave_titulo": "ya vista exacta",
                    "titulo": "Ya vista exacta",
                    "fuente": "A",
                    "categoria": "cat",
                    "visto": datetime.fromtimestamp(
                        AHORA - HORA, timezone.utc
                    ).isoformat(),
                },
                {
                    "clave_enlace": fuentes.clave_enlace(
                        "https://www.bbc.co.uk/jensen"
                    ),
                    "clave_titulo": "jensen huang vuelve a nvidia",
                    "titulo": "Jensen Huang vuelve a Nvidia",
                    "fuente": "BBC",
                    "categoria": "cat",
                    "visto": datetime.fromtimestamp(
                        AHORA - 2 * HORA, timezone.utc
                    ).isoformat(),
                },
            ]
        )
        return registro

    def feed(self):
        return (
            SimpleNamespace(
                entries=[
                    entrada_feed("Ya vista exacta", "https://a.com/vista"),
                    entrada_feed(
                        "Nvidia repone a Jensen Huang como consejero",
                        "https://www.skysports.com/x",
                    ),
                    entrada_feed(
                        "Una noticia completamente distinta del Ibex",
                        "https://b.com/nueva",
                    ),
                ],
                bozo=0,
            ),
            None,
        )

    def procesar(self, indice=None):
        with mock.patch(
            "noticias.fuentes.descargar_feed", return_value=self.feed()
        ), mock.patch("noticias.time.time", return_value=AHORA):
            return noticias.procesar_fuente(
                FUENTE,
                "cat",
                7,
                5,
                noticias.limpiar_descripcion,
                self.registro(),
                indice=indice,
            )

    def test_procesar_fuente_con_y_sin_indice_da_lo_mismo(self):
        registro = self.registro()
        with mock.patch("noticias.time.time", return_value=AHORA):
            indice = noticias.preparar_indice_historial(registro)

        sin = self.procesar()
        con = self.procesar(indice=indice)

        self.assertEqual(sin, con)
        self.assertEqual(sin["ya_vistas"], 2)
        self.assertEqual(
            [n["titulo"] for n in sin["noticias"]],
            ["Una noticia completamente distinta del Ibex"],
        )

    def test_construir_radar_prepara_el_indice_una_sola_vez(self):
        categorias = {
            "uno": {"titulo": "Uno", "fuentes": [dict(FUENTE, nombre="A")]},
            "dos": {
                "titulo": "Dos",
                "fuentes": [
                    dict(FUENTE, nombre="B"),
                    dict(FUENTE, nombre="C"),
                ],
            },
        }

        with mock.patch(
            "noticias.fuentes.descargar_feed", return_value=self.feed()
        ), mock.patch(
            "noticias.time.time", return_value=AHORA
        ), mock.patch("noticias.time.sleep"), mock.patch(
            "noticias.preparar_indice_historial",
            wraps=noticias.preparar_indice_historial,
        ) as preparar:
            radar = noticias.construir_radar(
                categorias, 7, 3, 8, self.registro()
            )

        self.assertEqual(preparar.call_count, 1)
        self.assertEqual(radar["resumen"]["fuentes_consultadas"], 3)

    def test_sin_historial_no_se_prepara_ningun_indice(self):
        categorias = {
            "uno": {"titulo": "Uno", "fuentes": [dict(FUENTE, nombre="A")]}
        }

        with mock.patch(
            "noticias.fuentes.descargar_feed", return_value=self.feed()
        ), mock.patch(
            "noticias.time.time", return_value=AHORA
        ), mock.patch("noticias.time.sleep"), mock.patch(
            "noticias.preparar_indice_historial"
        ) as preparar:
            radar = noticias.construir_radar(categorias, 7, 3, 8, None)

        preparar.assert_not_called()
        self.assertEqual(len(radar["categorias"][0]["noticias"]), 3)

    def test_el_radar_es_el_mismo_con_el_indice_que_recorriendo(self):
        categorias = {
            "cat": {"titulo": "Cat", "fuentes": [dict(FUENTE, nombre="A")]}
        }

        def construir():
            with mock.patch(
                "noticias.fuentes.descargar_feed", return_value=self.feed()
            ), mock.patch(
                "noticias.time.time", return_value=AHORA
            ), mock.patch("noticias.time.sleep"):
                return noticias.construir_radar(
                    categorias, 7, 3, 8, self.registro(), detalle=True
                )

        con_indice = construir()
        # Referencia: obligamos a que cada comprobación recorra el historial.
        original = noticias.preparar_indice_historial
        with mock.patch(
            "noticias.preparar_indice_historial", return_value=None
        ):
            sin_indice = construir()

        self.assertIsNot(original, None)
        self.assertEqual(con_indice, sin_indice)

    def test_el_formato_del_historial_no_cambia(self):
        registro = self.registro()
        antes = json.dumps(registro, sort_keys=True)
        categorias = {
            "cat": {"titulo": "Cat", "fuentes": [dict(FUENTE, nombre="A")]}
        }

        with mock.patch(
            "noticias.fuentes.descargar_feed", return_value=self.feed()
        ), mock.patch(
            "noticias.time.time", return_value=AHORA
        ), mock.patch("noticias.time.sleep"):
            noticias.construir_radar(categorias, 7, 3, 8, registro)

        self.assertEqual(json.dumps(registro, sort_keys=True), antes)


if __name__ == "__main__":
    unittest.main()
