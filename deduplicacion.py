"""Deduplicación exacta y detección de la misma historia con titulares distintos.

Agrupa toda la lógica pura de comparación de noticias (por enlace/título y por
palabras distintivas entre medios distintos en una ventana de 48 h) y el índice
rápido sobre el historial local.
"""

import time
import urllib.parse
from datetime import datetime, timezone

import fuentes
import historial


# Dos noticias de medios distintos cuentan como "la misma historia" si sus
# titulares comparten al menos estas palabras distintivas (ver
# fuentes.palabras_clave) y se publicaron con menos de estas horas de
# diferencia. Es un método sencillo y deliberadamente generoso: puede agrupar
# noticias parecidas pero distintas, a cambio de no repetir sagas.
PALABRAS_MISMA_HISTORIA = 2
HORAS_MISMA_HISTORIA = 48

# Entre categorías distintas se exige además que las palabras compartidas sean
# al menos esta fracción de las palabras distintivas del titular que menos
# tiene. Evita agrupar, por ejemplo, fútbol y baloncesto por vocabulario
# genérico ("resumen", "resultado"). Dentro de una categoría no se exige.
COBERTURA_MINIMA_ENTRE_CATEGORIAS = 0.6

HOST_GOOGLE_NEWS = "news.google.com"


def _clave_repetida(clave, *conjuntos):
    """Indica si una clave real está en algún conjunto.

    Una clave None (enlace o título que es solo un marcador) nunca cuenta como
    repetida, para no tratar como iguales todas las noticias sin enlace.
    """
    return clave is not None and any(clave in conjunto for conjunto in conjuntos)


def _pareja_de(clave, *mapas):
    """Devuelve la noticia asociada a una clave en el primer diccionario que la
    tenga, o None (por ejemplo, si el mapa es un simple conjunto de claves)."""
    if clave is None:
        return None
    for mapa in mapas:
        if isinstance(mapa, dict) and clave in mapa:
            return mapa[clave]
    return None


def _descarte(motivo, noticia, pareja):
    """Describe una noticia descartada y con cuál coincidió (None si no se sabe).

    `pareja` es una noticia o cualquier diccionario con "titulo" y "fuente".
    """
    return {
        "motivo": motivo,
        "titulo": noticia["titulo"],
        "fuente": noticia["fuente"],
        "coincide_titulo": pareja.get("titulo") if pareja else None,
        "coincide_fuente": pareja.get("fuente") if pareja else None,
        "coincide_categoria": pareja.get("categoria") if pareja else None,
    }


def quitar_duplicadas(noticias, enlaces_vistos, titulos_vistos, descartes=None):
    """Quita duplicados por enlace o título, conservando el orden.

    No modifica los sets recibidos: solo marca como vistas las noticias que
    se van a mostrar. Dentro de la propia lista también se deduplica.

    Si se pasa la lista `descartes`, se añade a ella cada noticia quitada con
    la noticia con la que coincidió (solo para --detalle).
    """
    unicas = []
    enlaces_locales = {}
    titulos_locales = {}

    for noticia in noticias:
        enlace = fuentes.clave_enlace(noticia["enlace"])
        titulo = fuentes.clave_titulo(noticia["titulo"])

        if (
            _clave_repetida(enlace, enlaces_vistos, enlaces_locales)
            or _clave_repetida(titulo, titulos_vistos, titulos_locales)
        ):
            if descartes is not None:
                pareja = _pareja_de(
                    enlace, enlaces_locales, enlaces_vistos
                ) or _pareja_de(titulo, titulos_locales, titulos_vistos)
                descartes.append(_descarte("duplicada", noticia, pareja))
            continue

        if enlace is not None:
            enlaces_locales[enlace] = noticia
        if titulo is not None:
            titulos_locales[titulo] = noticia
        unicas.append(noticia)

    return unicas


def _medio(enlace, fuente):
    """Identifica el medio por el host del enlace (sin 'www.').

    Si no hay enlace usable, o si el host es el de Google News (donde todas las
    noticias comparten host), se usa el nombre de la fuente, que en las noticias
    de Google News es el medio real. El nombre se compara sin distinguir
    mayúsculas ni espacios repetidos.
    """
    # Un valor que no es texto (por ejemplo, en un historial corrupto) se trata
    # como si no hubiera enlace.
    if not isinstance(enlace, str):
        enlace = ""
    try:
        host = urllib.parse.urlsplit(enlace).hostname or ""
    except ValueError:
        host = ""
    host = host.lower()
    if host.startswith("www."):
        host = host[4:]

    if host and host != HOST_GOOGLE_NEWS:
        return host

    nombre = " ".join(str(fuente or "").split()).casefold()
    return nombre or host


def misma_historia(
    titulo_a, medio_a, titulo_b, medio_b, cobertura_minima=0.0
):
    """Indica si dos titulares de medios distintos cuentan la misma historia.

    Dos noticias del mismo medio nunca se consideran la misma historia: un
    medio puede publicar varias piezas sobre un mismo tema.

    Si se indica `cobertura_minima`, las palabras compartidas deben ser al
    menos esa fracción de las palabras distintivas del titular que menos tiene.
    """
    return _comparten_historia(
        fuentes.palabras_clave(titulo_a),
        medio_a,
        fuentes.palabras_clave(titulo_b),
        medio_b,
        cobertura_minima,
    )


def _comparten_historia(
    palabras_a, medio_a, palabras_b, medio_b, cobertura_minima=0.0
):
    """Igual que misma_historia, pero con las palabras ya calculadas."""
    if medio_a and medio_a == medio_b:
        return False

    comunes = palabras_a & palabras_b
    if len(comunes) < PALABRAS_MISMA_HISTORIA:
        return False

    if cobertura_minima:
        menor = min(len(palabras_a), len(palabras_b))
        return len(comunes) / menor >= cobertura_minima
    return True


def _cobertura_para(categoria_a, categoria_b):
    """Cobertura mínima que se exige según sean o no de la misma categoría."""
    if categoria_a == categoria_b:
        return 0.0
    return COBERTURA_MINIMA_ENTRE_CATEGORIAS


def _misma_historia_noticias(noticia, otra):
    """Compara dos noticias del radar: titular, medio y cercanía en el tiempo.

    Si son de categorías distintas, se aplica la cobertura mínima.
    """
    if abs(noticia["fecha"] - otra["fecha"]) > HORAS_MISMA_HISTORIA * 3600:
        return False
    return misma_historia(
        noticia["titulo"],
        _medio(noticia["enlace"], noticia["fuente"]),
        otra["titulo"],
        _medio(otra["enlace"], otra["fuente"]),
        _cobertura_para(noticia.get("categoria"), otra.get("categoria")),
    )


def _recientes_del_historial(registro, con_palabras=True, ahora=None):
    """Prepara las entradas del historial vistas en las últimas
    HORAS_MISMA_HISTORIA horas, en su orden, para compararlas.

    De cada una se guardan, ya calculados, su medio y (si `con_palabras`) sus
    palabras distintivas; sin ellas se calculan al comparar. Las entradas que no
    son diccionarios o que no tienen una fecha válida en "visto" se ignoran.
    """
    instante = time.time() if ahora is None else ahora
    limite = instante - HORAS_MISMA_HISTORIA * 3600
    recientes = []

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

        recientes.append(
            {
                "entrada": entrada,
                "palabras": (
                    fuentes.palabras_clave(entrada.get("titulo") or "")
                    if con_palabras
                    else None
                ),
                "medio": _medio(entrada.get("clave_enlace"), entrada.get("fuente")),
                "categoria": entrada.get("categoria"),
            }
        )

    return recientes


def preparar_indice_historial(registro, ahora=None):
    """Prepara, una sola vez por ejecución, lo necesario para comparar cada
    noticia con el historial sin recorrerlo entero cada vez.

    Devuelve los conjuntos de claves de enlace y título (para historial.
    esta_vista) y la lista de entradas recientes (para historia_ya_entregada).
    No modifica el registro ni su formato en disco.
    """
    indice = historial.crear_indice(registro)
    indice["recientes"] = _recientes_del_historial(registro, ahora=ahora)
    return indice


def _entrada_misma_historia(noticia, registro, indice=None, ahora=None):
    """Devuelve la entrada del historial que cuenta la misma historia, o None."""
    if not registro:
        return None

    if indice is not None:
        recientes = indice["recientes"]
    else:
        # Sin índice, las palabras de cada entrada se calculan al comparar.
        recientes = _recientes_del_historial(
            registro, con_palabras=False, ahora=ahora
        )

    palabras = fuentes.palabras_clave(noticia["titulo"])
    medio = _medio(noticia["enlace"], noticia["fuente"])
    categoria = noticia.get("categoria")

    for reciente in recientes:
        palabras_entrada = reciente["palabras"]
        if palabras_entrada is None:
            palabras_entrada = fuentes.palabras_clave(
                reciente["entrada"].get("titulo") or ""
            )
        if _comparten_historia(
            palabras,
            medio,
            palabras_entrada,
            reciente["medio"],
            _cobertura_para(categoria, reciente["categoria"]),
        ):
            return reciente["entrada"]

    return None


def historia_ya_entregada(noticia, registro, indice=None, ahora=None):
    """Indica si el historial ya contiene la misma historia, de cualquier
    categoría.

    Solo se miran las entradas vistas en las últimas HORAS_MISMA_HISTORIA horas.
    Sin esto, la noticia descartada por repetir la historia de otra volvería a
    salir en la ejecución siguiente, cuando la otra ya figura como vista. Si la
    entrada es de otra categoría se aplica la cobertura mínima.
    """
    return _entrada_misma_historia(noticia, registro, indice, ahora=ahora) is not None
