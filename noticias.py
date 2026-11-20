"""Agente personal de noticias: radar por categorías y búsqueda por temas."""

import argparse
import json
import re
import sys
import textwrap
import time
import urllib.parse
from datetime import datetime, timezone

import formato_telegram
import fuentes
import historial
import telegram_envio
import telegram_texto


def construir_url(tema):
    """Codifica el tema y construye la URL de búsqueda de Google News.

    quote_plus transforma espacios y caracteres especiales para que el tema
    pueda viajar de forma segura dentro de la URL del feed.
    """
    tema_codificado = urllib.parse.quote_plus(tema)
    return (
        "https://news.google.com/rss/search?"
        f"q={tema_codificado}&hl=es&gl=ES&ceid=ES:es"
    )


# Temas del radar: cada categoría con "temas" añade una fuente más (Google News
# RSS con todos sus temas unidos por OR). Sus noticias no ocupan huecos de los
# feeds directos: se añaden aparte, hasta "temas_max" por categoría.
TEMAS_MAX_POR_DEFECTO = 2
CANDIDATAS_TEMAS = 10
NOMBRE_FUENTE_TEMAS = "Google News (temas)"

# Orden de las noticias de temas: "relevancia" conserva el del feed de Google
# News y "fecha" las ordena por fecha, de la más reciente a la más antigua.
ORDENES_TEMAS = ("relevancia", "fecha")
ORDEN_TEMAS_POR_DEFECTO = "relevancia"

# Si Google News responde 429 (demasiadas peticiones), se espera esto y se
# reintenta una sola vez; si vuelve a fallar, es un aviso como cualquier fuente.
ESPERA_REINTENTO_429 = 10


def _motivo_es_limite_de_peticiones(motivo):
    """Indica si el motivo de fallo de una fuente es un HTTP 429."""
    return isinstance(motivo, str) and motivo.startswith("HTTP 429")


def construir_consulta_temas(temas):
    """Une los temas con OR y entre comillas: "Real Madrid" OR "LaLiga"."""
    consultas = []
    for tema in temas:
        limpio = " ".join(tema.replace('"', " ").split())
        if limpio:
            consultas.append(f'"{limpio}"')
    return " OR ".join(consultas)


def fuente_de_temas(categoria):
    """Devuelve la fuente de Google News de una categoría, o None sin temas."""
    consulta = construir_consulta_temas(categoria.get("temas") or [])
    if not consulta:
        return None

    return {
        "nombre": NOMBRE_FUENTE_TEMAS,
        "url": construir_url(consulta),
        "idioma": "es",
        "tipo": "actualidad",
        # Se piden más candidatas de las que se mostrarán: algunas serán
        # duplicados de los feeds directos y se descartarán después.
        "max": CANDIDATAS_TEMAS,
        "google_news": True,
        # Textos que descartan una noticia si aparecen en su título o en el
        # nombre de su medio (ver coincide_titulo_o_medio, más abajo).
        "temas_excluir": list(categoria.get("temas_excluir") or []),
        # Google News devuelve el feed en su propio orden de relevancia: por
        # defecto se conserva en lugar de reordenar por fecha, que favorecía
        # notas recién publicadas y poco relevantes.
        "conservar_orden": (
            categoria.get("temas_orden", ORDEN_TEMAS_POR_DEFECTO)
            != "fecha"
        ),
    }


def obtener_noticias(url, tema):
    """Descarga el feed y devuelve todas las noticias disponibles.

    Reutiliza fuentes.descargar_feed, igual que el radar: así se aplican el
    timeout, el User-Agent propio y la regla del proyecto de que `bozo` solo
    invalida el feed si hay un error de red o no hay entradas. Los mensajes
    incluyen el tema para saber cuál ha fallado al consultar varios.
    """
    feed, motivo = fuentes.descargar_feed(url)
    if feed is None:
        print(f"[{tema}] No se pudo descargar el feed de noticias: {motivo}")
        return []

    return feed.entries


def limpiar_descripcion(texto):
    """Limpia el HTML de una descripción conservando sus párrafos."""
    return fuentes.limpiar_texto_con_parrafos(texto)


def filtrar_por_antigüedad(elementos, dias, obtener_fecha=None):
    """Devuelve solo los elementos publicados en los últimos `dias`.

    Por defecto se leen noticias normalizadas del radar, cuya "fecha" es un
    timestamp UTC (o None si no tiene fecha válida; esas se descartan). El modo
    temas trabaja con entradas crudas de feedparser y pasa `obtener_fecha`
    (fuentes.fecha_utc) para calcular ese timestamp.
    """
    if obtener_fecha is None:
        obtener_fecha = lambda noticia: noticia["fecha"]

    limite = time.time() - dias * 86400
    recientes = []
    for elemento in elementos:
        fecha = obtener_fecha(elemento)
        if fecha is not None and fecha >= limite:
            recientes.append(elemento)
    return recientes


def mostrar_noticias(noticias, max_descripcion):
    """Muestra los campos disponibles de cada noticia."""
    for indice, noticia in enumerate(noticias, start=1):
        # Usamos `get` y valores alternativos para no fallar si Google News
        # omite algún campo en una entrada concreta.
        titulo = fuentes.limpiar_texto(
            noticia.get("title") or "no disponible"
        )
        enlace = noticia.get("link") or "no disponible"
        fecha = noticia.get("published") or noticia.get("updated") or "no disponible"

        fuente = "no disponible"
        datos_fuente = noticia.get("source")
        if datos_fuente:
            fuente = datos_fuente.get("title") or "no disponible"
        fuente = fuentes.limpiar_texto(fuente)

        descripcion = fuentes.descripcion_mas_larga(
            noticia, limpiar_descripcion
        )
        descripcion = limpiar_descripcion_noticia(
            titulo, descripcion, fuente, noticia.get("link") or ""
        )
        descripcion = recortar(descripcion, max_descripcion)

        print(f"{indice}. {titulo}")
        print(f"   Fuente: {fuente}")
        print(f"   Fecha: {fecha}")
        print(f"   Enlace: {enlace}")
        if descripcion:
            mostrar_descripcion(f"Descripción: {descripcion}")
        print()


def procesar_tema(tema, dias, maximo, max_descripcion):
    """Consulta un tema y muestra su cabecera y sus noticias."""
    print(f"=== Tema: {tema} ===")

    url = construir_url(tema)
    noticias = obtener_noticias(url, tema)
    noticias = filtrar_por_antigüedad(
        noticias, dias, obtener_fecha=fuentes.fecha_utc
    )

    if not noticias:
        print(f"[{tema}] No hay noticias de los últimos {dias} días.")
        print()
        return

    # El máximo es por tema y se aplica después del filtro por antigüedad.
    mostrar_noticias(noticias[:maximo], max_descripcion)


def cargar_config(ruta):
    """Lee el JSON de configuración; devuelve el objeto o None si falla."""
    try:
        with open(ruta, encoding="utf-8") as archivo:
            datos = json.load(archivo)
    except FileNotFoundError:
        print(f"No se encontró el archivo de configuración '{ruta}'.")
        return None
    except json.JSONDecodeError as error:
        print(f"El archivo de configuración '{ruta}' no es un JSON válido: {error}.")
        return None
    except OSError as error:
        print(f"No se pudo leer el archivo de configuración '{ruta}': {error}")
        return None

    if not isinstance(datos, dict):
        print(f"El archivo de configuración '{ruta}' debe ser un objeto JSON.")
        return None

    return datos


# Tipos de fuente que acepta la configuración.
TIPOS_FUENTE = ("actualidad", "analisis", "novedades", "aprender")


def validar_fuente(fuente):
    """Devuelve None si la fuente es válida o un texto con el problema."""
    if not isinstance(fuente, dict):
        return "debe ser un objeto JSON"

    for campo in ("nombre", "url", "idioma", "tipo"):
        valor = fuente.get(campo)
        if not isinstance(valor, str) or not valor.strip():
            return f'debe tener "{campo}" como texto no vacío'

    nombre = fuente["nombre"]

    # Solo se comprueba el prefijo: es una validación sencilla, no una
    # comprobación completa de la URL.
    if not fuente["url"].strip().lower().startswith(("http://", "https://")):
        return (
            f'en la fuente "{nombre}", "url" debe empezar por http:// '
            "o https://"
        )

    if fuente["tipo"] not in TIPOS_FUENTE:
        return (
            f'en la fuente "{nombre}", "tipo" debe ser uno de: '
            + ", ".join(TIPOS_FUENTE)
        )

    # "max" es opcional. bool es subclase de int en Python, así que hay que
    # rechazarlo de forma explícita antes de comprobar el tipo entero.
    if "max" in fuente:
        maximo = fuente["max"]
        if (
            isinstance(maximo, bool)
            or not isinstance(maximo, int)
            or maximo <= 0
        ):
            return (
                f'en la fuente "{nombre}", "max" debe ser un entero '
                "mayor que cero"
            )

    # "excluir" es opcional; si existe, debe ser una lista de textos no vacíos.
    # Una lista vacía es válida y no excluye nada.
    if "excluir" in fuente:
        textos = fuente["excluir"]
        if not isinstance(textos, list) or any(
            not isinstance(texto, str) or not texto.strip()
            for texto in textos
        ):
            return (
                f'en la fuente "{nombre}", "excluir" debe ser una lista '
                "de textos no vacíos"
            )

    return None


def validar_config(datos, ruta):
    """Valida el formato nuevo y devuelve el diccionario de categorías."""
    categorias = datos.get("categorias")
    if not isinstance(categorias, dict) or not categorias:
        print(
            f"El archivo de configuración '{ruta}' debe contener un objeto "
            'no vacío en "categorias".'
        )
        return None

    for categoria_id, categoria in categorias.items():
        if not isinstance(categoria, dict):
            print(
                f"En '{ruta}', la categoría '{categoria_id}' debe ser un "
                "objeto JSON."
            )
            return None

        titulo = categoria.get("titulo")
        if not isinstance(titulo, str) or not titulo.strip():
            print(
                f"En '{ruta}', la categoría '{categoria_id}' debe tener "
                '"titulo" como texto no vacío.'
            )
            return None

        if "max" in categoria:
            maximo = categoria["max"]
            if (
                isinstance(maximo, bool)
                or not isinstance(maximo, int)
                or maximo <= 0
            ):
                print(
                    f"En '{ruta}', la categoría '{categoria_id}' debe tener "
                    '"max" como un entero mayor que cero.'
                )
                return None

        # "temas_excluir" es opcional y se valida igual que "excluir" de las
        # fuentes: una lista (puede ser vacía) de textos no vacíos.
        if "temas_excluir" in categoria:
            textos = categoria["temas_excluir"]
            if not isinstance(textos, list) or any(
                not isinstance(texto, str) or not texto.strip()
                for texto in textos
            ):
                print(
                    f"En '{ruta}', la categoría '{categoria_id}' debe tener "
                    '"temas_excluir" como una lista de textos no vacíos.'
                )
                return None

        if "temas_orden" in categoria:
            if categoria["temas_orden"] not in ORDENES_TEMAS:
                print(
                    f"En '{ruta}', la categoría '{categoria_id}' debe tener "
                    '"temas_orden" como "relevancia" o "fecha".'
                )
                return None

        if "temas_max" in categoria:
            maximo_temas = categoria["temas_max"]
            if (
                isinstance(maximo_temas, bool)
                or not isinstance(maximo_temas, int)
                or maximo_temas <= 0
            ):
                print(
                    f"En '{ruta}', la categoría '{categoria_id}' debe tener "
                    '"temas_max" como un entero mayor que cero.'
                )
                return None

        temas = categoria.get("temas")
        if temas is not None and (
            not isinstance(temas, list)
            or any(
                not isinstance(tema, str) or not tema.strip() for tema in temas
            )
        ):
            print(
                f"En '{ruta}', \"temas\" de la categoría '{categoria_id}' "
                "debe ser una lista de textos no vacíos."
            )
            return None

        lista_fuentes = categoria.get("fuentes")
        if not isinstance(lista_fuentes, list) or not lista_fuentes:
            print(
                f"En '{ruta}', la categoría '{categoria_id}' debe tener una "
                'lista no vacía en "fuentes".'
            )
            return None

        for indice, fuente in enumerate(lista_fuentes, start=1):
            problema = validar_fuente(fuente)
            if problema:
                # Si ya conocemos el nombre, lo usamos para que el mensaje
                # identifique la fuente aunque no sea la primera de la lista.
                nombre = fuente.get("nombre") if isinstance(fuente, dict) else None
                if isinstance(nombre, str) and nombre.strip():
                    print(
                        f"En '{ruta}', categoría '{categoria_id}': "
                        f"{problema}."
                    )
                else:
                    print(
                        f"En '{ruta}', la fuente {indice} de la categoría "
                        f"'{categoria_id}' {problema}."
                    )
                return None

    return categorias


def recortar(texto, limite):
    """Recorta en el último espacio antes del límite y añade '…'."""
    texto = " ".join(texto.split())
    if len(texto) <= limite:
        return texto

    corte = texto.rfind(" ", 0, limite)
    if corte <= 0:
        corte = limite - 1
    return texto[:corte].rstrip() + "…"


def elegir_plural(cantidad, singular, plural):
    """Devuelve la forma singular o plural según la cantidad."""
    return singular if cantidad == 1 else plural


COLETILLAS = re.compile(
    r"(?i)\s*(leer más|leer la noticia|leer|seguir leyendo|ver más|"
    r"read more|continue reading)\s*[.!…»›→]*\s*$"
)


# Estos patrones son deliberadamente específicos y se anclan al inicio o al
# final del texto. No se usan palabras genéricas que podrían aparecer en
# noticias legítimas.

# Noahpinion: la descripción empieza con "Photo by Nombre on Unsplash".
RE_CREDITO_FOTO = re.compile(
    r"^\s*Photo by [^\n]{1,80}? on Unsplash\b[\s.,;:|\-–—]*"
)

# Simon Willison: la última línea es "Tags: palabra, palabra…". Cada etiqueta
# tiene como mucho tres palabras, para no confundirla con una frase normal.
_ETIQUETA = r"[\w+#/-]+(?: [\w+#/-]+){0,2}"
RE_TAGS_FINAL = re.compile(
    r"(?:^|\n)[ \t]*Tags:[ \t]*" + _ETIQUETA + r"(?:,[ \t]*" + _ETIQUETA
    + r")*[ \t]*(?:…|\.\.\.)?[ \t]*$"
)

# Gigantes del Basket: líneas de enlace interno que empiezan por "Más: ".
RE_LINEA_MAS = re.compile(r"(?m)^[ \t]*Más: .*(?:\n|$)")


def quitar_boilerplate(texto):
    """Quita créditos, etiquetas, enlaces internos y coletillas habituales."""
    texto = RE_CREDITO_FOTO.sub("", texto)
    texto = RE_LINEA_MAS.sub("", texto)
    texto = RE_TAGS_FINAL.sub("", texto)
    # Al quitar líneas sueltas pueden quedar varias líneas en blanco seguidas.
    texto = re.sub(r"\n{3,}", "\n\n", texto).strip()
    return COLETILLAS.sub("", texto).rstrip()


# YouTube: las descripciones suelen empezar con párrafos de publicidad que
# llevan enlaces o hablan de un cupón. Una URL es http://, https:// o www.
RE_URL_EN_TEXTO = re.compile(r"(?i)\b(?:https?://|www\.)\S+")
RE_CUPON = re.compile(r"(?i)\bcup[oó]n(?:es)?\b")


def _es_enlace_de_youtube(enlace):
    """Indica si el enlace es de youtube.com o de uno de sus subdominios."""
    try:
        host = urllib.parse.urlsplit(enlace or "").hostname or ""
    except ValueError:
        return False
    host = host.lower()
    return host == "youtube.com" or host.endswith(".youtube.com")


def quitar_publicidad_inicial_youtube(descripcion):
    """Quita los párrafos iniciales con una URL o la palabra "cupón".

    Se quita desde el principio hasta el primer párrafo que no los tenga; los
    párrafos posteriores no se tocan, aunque lleven URLs. Si todos coinciden,
    devuelve una descripción vacía.
    """
    parrafos = descripcion.strip().split("\n\n")
    primero_util = 0
    while primero_util < len(parrafos) and (
        RE_URL_EN_TEXTO.search(parrafos[primero_util])
        or RE_CUPON.search(parrafos[primero_util])
    ):
        primero_util += 1
    return "\n\n".join(parrafos[primero_util:]).strip()


def quitar_titulo_repetido(titulo, descripcion, fuente):
    """Quita el título inicial de la descripción y deja el resto útil."""
    titulo_cmp = " ".join(titulo.split())

    if fuente:
        fuente_cmp = fuente.strip()
        for separador in (" - ", " | "):
            sufijo = separador + fuente_cmp
            if titulo_cmp.lower().endswith(sufijo.lower()):
                titulo_cmp = titulo_cmp[: -len(sufijo)].rstrip()
                break

    # Simon Willison: "Release: " seguido del título. Solo se quita el prefijo
    # cuando lo que sigue es exactamente el título de la noticia.
    prefijo_release = "Release: "
    descripcion = descripcion.lstrip()
    if (
        titulo_cmp
        and descripcion.startswith(prefijo_release)
        and descripcion[len(prefijo_release):]
        .lower()
        .startswith(titulo_cmp.lower())
    ):
        descripcion = descripcion[len(prefijo_release):]

    if (
        not titulo_cmp
        or not descripcion.lower().startswith(titulo_cmp.lower())
    ):
        return descripcion.strip()

    resto = descripcion[len(titulo_cmp):].lstrip(" \t\r\n-–—:.,;|")
    if fuente:
        fuente_cmp = fuente.strip()
        if resto[:len(fuente_cmp)].lower() == fuente_cmp.lower():
            resto = resto[len(fuente_cmp):].lstrip(" \t\r\n-–—:.,;|")

    return resto.strip()


def limpiar_descripcion_noticia(titulo, descripcion, fuente, enlace=""):
    """Quita coletillas y título repetido, dejando el texto listo para mostrar.

    Si el `enlace` es de youtube.com, quita además la publicidad inicial.
    """
    descripcion = quitar_boilerplate(descripcion)
    if _es_enlace_de_youtube(enlace):
        descripcion = quitar_publicidad_inicial_youtube(descripcion)
    return quitar_titulo_repetido(titulo, descripcion, fuente)


def mostrar_descripcion(texto):
    """Muestra un texto ajustado a 100 columnas con sangría de 3 espacios."""
    print(
        textwrap.fill(
            texto,
            width=100,
            initial_indent="   ",
            subsequent_indent="   ",
        )
    )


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


def _recientes_del_historial(registro, con_palabras=True):
    """Prepara las entradas del historial vistas en las últimas
    HORAS_MISMA_HISTORIA horas, en su orden, para compararlas.

    De cada una se guardan, ya calculados, su medio y (si `con_palabras`) sus
    palabras distintivas; sin ellas se calculan al comparar. Las entradas que no
    son diccionarios o que no tienen una fecha válida en "visto" se ignoran.
    """
    limite = time.time() - HORAS_MISMA_HISTORIA * 3600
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


def preparar_indice_historial(registro):
    """Prepara, una sola vez por ejecución, lo necesario para comparar cada
    noticia con el historial sin recorrerlo entero cada vez.

    Devuelve los conjuntos de claves de enlace y título (para historial.
    esta_vista) y la lista de entradas recientes (para historia_ya_entregada).
    No modifica el registro ni su formato en disco.
    """
    indice = historial.crear_indice(registro)
    indice["recientes"] = _recientes_del_historial(registro)
    return indice


def historia_ya_entregada(noticia, registro, indice=None):
    """Indica si el historial ya contiene la misma historia, de cualquier
    categoría.

    Solo se miran las entradas vistas en las últimas HORAS_MISMA_HISTORIA horas.
    Sin esto, la noticia descartada por repetir la historia de otra volvería a
    salir en la ejecución siguiente, cuando la otra ya figura como vista. Si la
    entrada es de otra categoría se aplica la cobertura mínima.

    `indice` es el resultado de preparar_indice_historial; sin él se prepara
    en cada llamada, con el mismo resultado pero más despacio.
    """
    return _entrada_misma_historia(noticia, registro, indice) is not None


def _entrada_misma_historia(noticia, registro, indice=None):
    """Devuelve la entrada del historial que cuenta la misma historia, o None."""
    if not registro:
        return None

    if indice is not None:
        recientes = indice["recientes"]
    else:
        # Sin índice, las palabras de cada entrada se calculan al comparar.
        recientes = _recientes_del_historial(registro, con_palabras=False)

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


def repartir_por_turnos(
    listas_fuente,
    maximo,
    enlaces_vistos,
    titulos_vistos,
    previas=None,
    descartes=None,
    ordenar=True,
):
    """Elige noticias por turnos entre fuentes.

    Devuelve (elegidas, duplicadas, misma_historia): las noticias elegidas, las
    descartadas por repetir enlace o título y las descartadas por contar la
    misma historia que otra ya elegida de la categoría.

    Cada lista ya viene filtrada por fecha, ordenada, sin duplicados internos
    y recortada a --max-fuente. Las fuentes se ordenan por la fecha de su
    noticia más reciente.

    `previas` son noticias ya elegidas antes en la misma categoría (por
    ejemplo, las de los feeds directos cuando se reparten las de los temas):
    no se devuelven ni cuentan para `maximo`, pero sí se comparan para no
    repetirlas.

    `enlaces_vistos` y `titulos_vistos` pueden ser conjuntos de claves o
    diccionarios clave -> noticia; con diccionarios, el detalle sabe con qué
    noticia ya mostrada coincidió una duplicada. Si se pasa la lista
    `descartes`, se añade a ella cada noticia descartada (solo para --detalle).

    Por defecto las elegidas se devuelven ordenadas por fecha; con
    `ordenar=False` se conserva el orden en que se eligieron (el de cada lista).
    """
    listas = [lista for lista in listas_fuente if lista]
    listas.sort(key=lambda lista: lista[0]["fecha"], reverse=True)

    previas = list(previas or [])
    elegidas = []
    duplicadas = 0
    misma_historia_repetida = 0
    enlaces_elegidos = {}
    titulos_elegidos = {}
    for previa in previas:
        clave_e = fuentes.clave_enlace(previa["enlace"])
        clave_t = fuentes.clave_titulo(previa["titulo"])
        if clave_e is not None:
            enlaces_elegidos[clave_e] = previa
        if clave_t is not None:
            titulos_elegidos[clave_t] = previa
    turno = 0

    while len(elegidas) < maximo:
        hubo_candidatas = False
        for lista in listas:
            if turno >= len(lista):
                continue
            hubo_candidatas = True
            noticia = lista[turno]
            enlace = fuentes.clave_enlace(noticia["enlace"])
            titulo = fuentes.clave_titulo(noticia["titulo"])

            if (
                _clave_repetida(enlace, enlaces_vistos, enlaces_elegidos)
                or _clave_repetida(titulo, titulos_vistos, titulos_elegidos)
            ):
                duplicadas += 1
                if descartes is not None:
                    pareja = _pareja_de(
                        enlace, enlaces_elegidos, enlaces_vistos
                    ) or _pareja_de(titulo, titulos_elegidos, titulos_vistos)
                    descartes.append(_descarte("duplicada", noticia, pareja))
                continue

            coincidente = next(
                (
                    otra
                    for otra in previas + elegidas
                    if _misma_historia_noticias(noticia, otra)
                ),
                None,
            )
            if coincidente is not None:
                misma_historia_repetida += 1
                if descartes is not None:
                    descartes.append(
                        _descarte("misma_historia", noticia, coincidente)
                    )
                continue

            if enlace is not None:
                enlaces_elegidos[enlace] = noticia
            if titulo is not None:
                titulos_elegidos[titulo] = noticia
            elegidas.append(noticia)
            if len(elegidas) >= maximo:
                break

        if not hubo_candidatas:
            break
        turno += 1

    if ordenar:
        elegidas.sort(key=lambda noticia: noticia["fecha"], reverse=True)
    return elegidas, duplicadas, misma_historia_repetida


def hace_cuanto(fecha):
    """Devuelve un texto relativo como 'hace 3 h' para una fecha UTC."""
    segundos = max(0, int(time.time() - fecha))
    if segundos < 60:
        return "hace un momento"

    minutos = segundos // 60
    if minutos < 60:
        return f"hace {minutos} min"

    horas = minutos // 60
    if horas < 24:
        return f"hace {horas} h"

    dias = horas // 24
    if dias == 1:
        return "hace 1 día"
    return f"hace {dias} días"


def formatear_fecha(fecha):
    """Convierte un timestamp UTC a la hora local del sistema."""
    return datetime.fromtimestamp(fecha).strftime("%Y-%m-%d %H:%M")


def mostrar_noticia(noticia, numero, max_descripcion):
    """Muestra una noticia normalizada del radar."""
    titulo = fuentes.limpiar_texto(noticia["titulo"])
    print(f"{numero}. {titulo}")
    print(
        f"   {noticia['fuente']} · {hace_cuanto(noticia['fecha'])} · "
        f"{formatear_fecha(noticia['fecha'])}"
    )
    print(f"   {noticia['enlace']}")

    descripcion = recortar(noticia["descripcion"], max_descripcion)
    if descripcion:
        mostrar_descripcion(descripcion)
    print()


def esta_excluida(noticia, excluir):
    """Devuelve True si algún texto aparece en el título o en el enlace.

    La comparación no distingue mayúsculas. Una lista vacía o ausente no
    excluye nada. Es una función pura: solo lee sus argumentos.
    """
    if not excluir:
        return False

    titulo = (noticia.get("titulo") or "").lower()
    enlace = (noticia.get("enlace") or "").lower()
    for texto in excluir:
        patron = texto.lower()
        if patron in titulo or patron in enlace:
            return True
    return False


def coincide_titulo_o_medio(noticia, textos):
    """Devuelve True si algún texto aparece en el título o en el medio.

    El medio es el nombre de la fuente (en las noticias de Google News, el
    medio real). La comparación no distingue mayúsculas, pero sí tildes. Una
    lista vacía o ausente no excluye nada.
    """
    if not textos:
        return False

    titulo = (noticia.get("titulo") or "").lower()
    medio = (noticia.get("fuente") or "").lower()
    for texto in textos:
        patron = texto.lower()
        if patron in titulo or patron in medio:
            return True
    return False


# Estos filtros son deliberadamente específicos. No se aplican palabras
# genéricas como "precio", "comprar", "oferta" o "gratis": esas palabras
# aparecen en noticias tecnológicas, económicas y deportivas que sí queremos.
RE_QUIZ_DEPORTES = re.compile(
    r"(?i)\b(quiz|quizzes|trivia|cuestionario|cuestionarios|"
    r"concurso de preguntas|concursos de preguntas|brainteaser)\b"
)

# Videojuegos: guías que se publican con forma de noticia. Se miran solo al
# principio del título. "Cómo" y "Dónde" solo cuentan si les sigue una palabra
# en minúscula (un verbo: "Cómo conseguir…", "Dónde está…"); con un nombre
# propio es un reportaje ("Cómo Nintendo forjó…"). "Todos los…" solo cuenta con
# logros, trofeos, coleccionables o secretos: "Todos los anuncios del Indie
# World" es una noticia. Esta expresión distingue mayúsculas a propósito.
RE_GUIA_VIDEOJUEGOS = re.compile(
    r"^\s*[CcDd](?:[oó]mo|[oó]nde)\s+[a-záéíóúüñ]"
    r"|(?i:^\s*gu[ií]as?\b|^\s*trucos?\b"
    r"|^\s*tod[oa]s l[oa]s (?:logros|trofeos|coleccionables|secretos)\b)"
)

# Tiendas: "rebaja" o "descuento" junto a una tienda es un chollo; junto al
# fabricante ("Sony rebaja el precio de PS5") es una noticia de la industria.
# GAME (la cadena de tiendas) solo en mayúsculas, para no confundirla con
# "Game Pass".
_TIENDAS = (
    r"(?:(?i:amazon|mediamarkt|ps store|playstation store|nintendo eshop|eshop"
    r"|steam|microsoft store|xbox store|el corte ingl[eé]s|carrefour|fnac"
    r"|aliexpress|instant gaming)|\bGAME\b)"
)

# Videojuegos: ofertas. Solo expresiones propias de chollos; "rebaja" o
# "descuento" a secas no bastan.
RE_OFERTA_VIDEOJUEGOS = re.compile(
    r"(?i:\ben oferta\b|\bofertas?\b|\bchollo|\bprecios? m[ií]nimos?\b"
    r"|\brebajad[oa]s\b|\blas rebajas\b|\brebajas de\b"
    r"|\b(?:black friday|prime day|cyber monday|days of play)\b"
    r"|\bmenos de \d[\d.,]* ?euros?\b|\bpor menos de\b.*\beuros?\b"
    r"|\d+ ?% de descuento|\bhasta (?:un |el )?\d+ ?%|\bll[eé]vate\b"
    r"|\bprecio reducido\b)"
    rf"|{_TIENDAS}.*(?i:\brebaj|\bdescuent)"
    rf"|(?i:\brebaj|\bdescuent)\w*.*{_TIENDAS}"
)

# En Gigantes el patrón de URL es la señal principal. Este título solo se usa
# como respaldo para promociones muy concretas de libros, regalos o sorteos.
# No incluye "suscripción" a propósito para no descartar noticias legítimas.
RE_PROMO_GIGANTES = re.compile(
    r"(?i)\b(gratis|gratuito|gratuita)\b.*\b(libro|promoci[oó]n|regalo|sorteo)\b"
)


def _host_y_ruta(url):
    """Devuelve (host, ruta) en minúsculas o ("", "") si la URL no es válida."""
    try:
        partes = urllib.parse.urlsplit(url)
    except ValueError:
        return "", ""

    host = (partes.hostname or "").lower().rstrip(".")
    return host, partes.path.lower()


def _es_dominio(host, dominio):
    """Indica si el host es el dominio indicado o un subdominio suyo."""
    return host == dominio or host.endswith("." + dominio)


def motivo_descarte_contenido(noticia):
    """Devuelve el motivo para descartar una noticia, o None si se mantiene.

    Se usan solo el título, el enlace y la categoría. No se analizan las
    descripciones porque contienen textos de patrocinio, avisos de producto y
    ofertas que no deben afectar a la selección.
    """
    host, ruta = _host_y_ruta(noticia.get("enlace") or "")
    titulo = noticia.get("titulo") or ""
    categoria = noticia.get("categoria") or ""

    # Comentarios personales de Hacker News publicados por Simon Willison.
    if _es_dominio(host, "simonwillison.net") and re.search(
        r"/hn-\d+/?$", ruta
    ):
        return "hacker_news"

    # Secciones comerciales identificadas por su URL estable.
    if _es_dominio(host, "xataka.com") and ruta.startswith("/seleccion/"):
        return "comercial"
    if _es_dominio(host, "marca.com") and ruta.startswith(
        "/regalos-promociones/"
    ):
        return "comercial"
    if _es_dominio(host, "gigantes.com"):
        if "gratis-suscripcion" in ruta or RE_PROMO_GIGANTES.search(titulo):
            return "comercial"

    # Los quizzes deportivos se detectan solo por el título y la categoría.
    if categoria in ("futbol", "baloncesto") and RE_QUIZ_DEPORTES.search(
        titulo
    ):
        return "quiz"

    # En videojuegos se busca la noticia de la industria: fuera guías y ofertas.
    if categoria == "videojuegos":
        if RE_GUIA_VIDEOJUEGOS.search(titulo):
            return "guia"
        if RE_OFERTA_VIDEOJUEGOS.search(titulo):
            return "oferta"

    return None


# Una fuente que descarga bien pero cuya entrada más reciente supera estos
# días se considera "dormida" (por ejemplo, un feed congelado). Es solo un
# aviso: no cuenta como error.
DIAS_FUENTE_DORMIDA = 60


def procesar_fuente(
    fuente,
    categoria,
    dias,
    maximo,
    limpiar,
    registro,
    detalle=False,
    indice=None,
):
    """Descarga una fuente y devuelve un diccionario con el resultado.

    Claves:
    - "noticias": las noticias elegidas de la fuente, ya recortadas.
    - "sin_fecha", "excluidas", "ya_vistas", "duplicadas" y "contenido":
      cuántas se omitieron por cada motivo ("contenido" son las descartadas
      por los filtros de contenido).
    - "dormida": None, o {"fuente", "dias"} si la entrada más reciente supera
      DIAS_FUENTE_DORMIDA días.
    - "motivo": None si la fuente se procesó bien, o el texto del fallo.
    - "descartes": solo con `detalle=True`; lista de noticias descartadas por
      duplicadas o por contar la misma historia que una del historial, cada
      una con la noticia con la que coincidió.

    `indice` es el resultado de preparar_indice_historial(registro); si hay
    historial y no se pasa, se prepara aquí. construir_radar lo prepara una
    sola vez y lo comparte entre todas las fuentes.
    """
    resultado = {
        "noticias": [],
        "sin_fecha": 0,
        "excluidas": 0,
        "ya_vistas": 0,
        "duplicadas": 0,
        "contenido": 0,
        "dormida": None,
        "motivo": None,
    }

    descartes = [] if detalle else None
    if detalle:
        resultado["descartes"] = descartes

    feed, motivo = fuentes.descargar_feed(fuente["url"])
    if feed is None:
        resultado["motivo"] = motivo
        return resultado

    if fuente.get("google_news"):
        noticias = [
            fuentes.normalizar_entrada_google_news(
                entrada, categoria, fuente["tipo"], fuente["idioma"], limpiar
            )
            for entrada in feed.entries
        ]
    else:
        noticias = [
            fuentes.normalizar_entrada(
                entrada,
                fuente["nombre"],
                categoria,
                fuente["tipo"],
                fuente["idioma"],
                limpiar,
            )
            for entrada in feed.entries
        ]
    for noticia in noticias:
        noticia["descripcion"] = limpiar_descripcion_noticia(
            fuentes.limpiar_texto(noticia["titulo"]),
            noticia["descripcion"],
            noticia["fuente"],
            noticia["enlace"],
        )
    resultado["sin_fecha"] = sum(
        1 for noticia in noticias if noticia["fecha"] is None
    )

    # Se mira la entrada más reciente antes de filtrar por --dias, para saber
    # si la fuente sigue publicando. Sin ninguna fecha válida no se puede saber.
    fechas = [
        noticia["fecha"] for noticia in noticias if noticia["fecha"] is not None
    ]
    if fechas:
        segundos = time.time() - max(fechas)
        if segundos > DIAS_FUENTE_DORMIDA * 86400:
            resultado["dormida"] = {
                "fuente": fuente["nombre"],
                "dias": int(segundos // 86400),
            }

    noticias = filtrar_por_antigüedad(noticias, dias)

    # Los filtros editoriales se aplican antes de los topes por fuente y del
    # historial: una noticia descartada no debe consumir un hueco ni marcarse
    # como vista.
    total_antes = len(noticias)
    noticias = [
        noticia
        for noticia in noticias
        if motivo_descarte_contenido(noticia) is None
    ]
    resultado["contenido"] = total_antes - len(noticias)

    # Orden: contenido, excluidas, ya vistas, orden, duplicados y recorte.
    excluir = fuente.get("excluir")
    temas_excluir = fuente.get("temas_excluir")
    total_antes = len(noticias)
    noticias = [
        noticia
        for noticia in noticias
        if not esta_excluida(noticia, excluir)
        and not coincide_titulo_o_medio(noticia, temas_excluir)
    ]
    resultado["excluidas"] = total_antes - len(noticias)

    if registro is not None:
        if indice is None:
            indice = preparar_indice_historial(registro)
        total_antes = len(noticias)
        pendientes = []
        for noticia in noticias:
            if historial.esta_vista(noticia, registro, indice):
                continue
            entrada = _entrada_misma_historia(noticia, registro, indice)
            if entrada is not None:
                if descartes is not None:
                    descartes.append(_descarte("historial", noticia, entrada))
                continue
            pendientes.append(noticia)
        noticias = pendientes
        resultado["ya_vistas"] = total_antes - len(noticias)

    # Los feeds directos se ordenan por fecha; la fuente de temas puede
    # conservar el orden de relevancia de Google News.
    if not fuente.get("conservar_orden"):
        noticias.sort(key=lambda noticia: noticia["fecha"], reverse=True)

    total_antes = len(noticias)
    noticias = quitar_duplicadas(noticias, set(), set(), descartes)
    resultado["duplicadas"] = total_antes - len(noticias)

    # "max" de la fuente anula --max-fuente solo para esa fuente.
    maximo_fuente = fuente.get("max", maximo)
    resultado["noticias"] = noticias[:maximo_fuente]
    return resultado


def construir_radar(
    categorias,
    dias,
    max_fuente,
    max_categoria,
    registro,
    usar_temas=True,
    detalle=False,
):
    """Calcula el radar y devuelve los datos, sin imprimir ni guardar nada.

    El historial solo se consulta con esta_vista; no se modifica aquí. La
    descripción de cada noticia se devuelve ya limpia (sin coletillas, título
    repetido ni texto vacío): el recorte a --descripcion es responsabilidad de
    la presentación.

    Si `usar_temas` es True, cada categoría con "temas" consulta además Google
    News. Esas noticias se añaden al final de la categoría, sin quitar huecos a
    los feeds directos: hasta "temas_max" extra (por defecto
    TEMAS_MAX_POR_DEFECTO), y solo si no repiten una noticia ya elegida.

    Con `detalle=True`, cada categoría incluye además "descartes": las noticias
    descartadas por duplicadas o por contar la misma historia, con la noticia
    con la que coincidieron. Sin `detalle`, esa clave no existe.
    """
    total_fuentes = 0
    total_errores = 0
    peticiones = 0
    # Diccionarios clave -> noticia (se usan como conjuntos de claves); así el
    # detalle sabe con qué noticia ya mostrada coincidió una duplicada.
    enlaces_mostrados = {}
    titulos_mostrados = {}
    # Noticias ya elegidas en categorías anteriores de esta ejecución: se
    # comparan para no repetir la misma historia entre categorías.
    elegidas_anteriores = []
    resultado = []
    avisos = []
    dormidas = []
    # Se prepara una sola vez por ejecución y se comparte entre las fuentes,
    # en lugar de recorrer el historial entero por cada noticia candidata.
    indice = None
    if registro is not None:
        indice = preparar_indice_historial(registro)

    for categoria_id, categoria in categorias.items():
        listas_fuente = []
        sin_fecha = 0
        excluidas = 0
        ya_vistas = 0
        duplicadas = 0
        contenido = 0
        descartes_categoria = []
        # None desactiva la recogida de descartes (comportamiento normal).
        descartes_entre_fuentes = descartes_categoria if detalle else None

        for fuente in categoria["fuentes"]:
            if peticiones:
                # Espaciamos las peticiones para no saturar los servidores.
                time.sleep(1)
            peticiones += 1
            total_fuentes += 1

            datos = procesar_fuente(
                fuente,
                categoria_id,
                dias,
                max_fuente,
                limpiar_descripcion,
                registro,
                detalle=detalle,
                indice=indice,
            )
            if datos["motivo"]:
                total_errores += 1
                avisos.append(
                    {
                        "categoria": categoria_id,
                        "fuente": fuente["nombre"],
                        "motivo": datos["motivo"],
                    }
                )
                continue

            sin_fecha += datos["sin_fecha"]
            excluidas += datos["excluidas"]
            ya_vistas += datos["ya_vistas"]
            duplicadas += datos["duplicadas"]
            contenido += datos["contenido"]
            listas_fuente.append(datos["noticias"])
            descartes_categoria.extend(datos.get("descartes", []))
            if datos["dormida"]:
                dormidas.append(
                    {"categoria": categoria_id, **datos["dormida"]}
                )

        limite_categoria = min(
            categoria.get("max", max_categoria), max_categoria
        )
        elegidas, entre_fuentes, misma_historia_repetida = repartir_por_turnos(
            listas_fuente,
            limite_categoria,
            enlaces_mostrados,
            titulos_mostrados,
            previas=elegidas_anteriores,
            descartes=descartes_entre_fuentes,
        )
        duplicadas += entre_fuentes

        fuente_temas = fuente_de_temas(categoria) if usar_temas else None
        if fuente_temas is not None:
            if peticiones:
                time.sleep(1)
            peticiones += 1
            total_fuentes += 1

            datos = procesar_fuente(
                fuente_temas,
                categoria_id,
                dias,
                max_fuente,
                limpiar_descripcion,
                registro,
                detalle=detalle,
                indice=indice,
            )
            if _motivo_es_limite_de_peticiones(datos["motivo"]):
                # Un único reintento tras una pausa; no cuenta como otra fuente.
                time.sleep(ESPERA_REINTENTO_429)
                datos = procesar_fuente(
                    fuente_temas,
                    categoria_id,
                    dias,
                    max_fuente,
                    limpiar_descripcion,
                    registro,
                    detalle=detalle,
                    indice=indice,
                )
            if datos["motivo"]:
                total_errores += 1
                avisos.append(
                    {
                        "categoria": categoria_id,
                        "fuente": fuente_temas["nombre"],
                        "motivo": datos["motivo"],
                    }
                )
            else:
                sin_fecha += datos["sin_fecha"]
                excluidas += datos["excluidas"]
                ya_vistas += datos["ya_vistas"]
                duplicadas += datos["duplicadas"]
                contenido += datos["contenido"]
                descartes_categoria.extend(datos.get("descartes", []))

                # Las de los temas se reparten aparte y después de las
                # directas, comparándolas con ellas para no repetir.
                extras, entre_temas, historia_temas = repartir_por_turnos(
                    [datos["noticias"]],
                    categoria.get("temas_max", TEMAS_MAX_POR_DEFECTO),
                    enlaces_mostrados,
                    titulos_mostrados,
                    previas=elegidas_anteriores + elegidas,
                    descartes=descartes_entre_fuentes,
                    ordenar=not fuente_temas["conservar_orden"],
                )
                duplicadas += entre_temas
                misma_historia_repetida += historia_temas
                elegidas = elegidas + extras

        # Solo las noticias elegidas cuentan como vistas para las siguientes
        # categorías; los conjuntos viven en memoria durante esta ejecución.
        for noticia in elegidas:
            clave_enlace = fuentes.clave_enlace(noticia["enlace"])
            clave_titulo = fuentes.clave_titulo(noticia["titulo"])
            if clave_enlace is not None:
                enlaces_mostrados[clave_enlace] = noticia
            if clave_titulo is not None:
                titulos_mostrados[clave_titulo] = noticia
        elegidas_anteriores.extend(elegidas)

        datos_categoria = {
            "id": categoria_id,
            "titulo": categoria["titulo"],
            "noticias": elegidas,
            "omitidas": {
                "sin_fecha": sin_fecha,
                "excluidas": excluidas,
                "duplicadas": duplicadas,
                "ya_vistas": ya_vistas,
                "contenido": contenido,
                "misma_historia": misma_historia_repetida,
            },
        }
        if detalle:
            datos_categoria["descartes"] = descartes_categoria
        resultado.append(datos_categoria)

    return {
        "categorias": resultado,
        "resumen": {
            "fuentes_consultadas": total_fuentes,
            "con_error": total_errores,
        },
        "avisos": avisos,
        # Fuentes que descargan bien pero no publican hace tiempo. No son
        # errores: no cuentan en "con_error" ni cambian el código de salida.
        "dormidas": dormidas,
    }


def normalizar_motivo(motivo, limite=200):
    """Deja el motivo en una sola línea, sin URLs y con longitud limitada."""
    texto = " ".join(str(motivo or "").split())
    texto = re.sub(r"https?://\S+", "[url omitida]", texto)
    return texto[:limite]


def mostrar_avisos(radar):
    """Muestra las fuentes fallidas sin incluir URL ni datos sensibles."""
    avisos = radar.get("avisos") or []
    if not avisos:
        return

    print("Fuentes con error:")
    for aviso in avisos:
        categoria = aviso.get("categoria") or "sin categoría"
        fuente = aviso.get("fuente") or "sin nombre"
        motivo = normalizar_motivo(aviso.get("motivo")) or "sin detalle"
        print(f"- {categoria} / {fuente}: {motivo}")


def mostrar_dormidas(radar):
    """Muestra las fuentes dormidas; no imprime nada si no hay ninguna."""
    dormidas = radar.get("dormidas") or []
    if not dormidas:
        return

    print(f"Fuentes sin publicar hace más de {DIAS_FUENTE_DORMIDA} días:")
    for dormida in dormidas:
        categoria = dormida.get("categoria") or "sin categoría"
        fuente = dormida.get("fuente") or "sin nombre"
        dias = dormida.get("dias")
        print(f"- {categoria} / {fuente}: última entrada hace {dias} días.")


ETIQUETAS_DESCARTE = {
    "misma_historia": "misma historia",
    "historial": "misma historia (historial)",
    "duplicada": "duplicada",
}


def _lineas_descartes(descartes, categoria_id=None):
    """Da formato a los descartes de una categoría, uno por pareja de líneas.

    Si la noticia con la que coincidió es de otra categoría, se indica cuál.
    """
    lineas = []
    for descarte in descartes:
        etiqueta = ETIQUETAS_DESCARTE.get(descarte["motivo"], descarte["motivo"])
        lineas.append(
            f"  [{etiqueta}] «{descarte['titulo']}» ({descarte['fuente']})"
        )
        if descarte.get("coincide_titulo"):
            otra_categoria = descarte.get("coincide_categoria")
            nota = (
                f" [categoría: {otra_categoria}]"
                if otra_categoria and otra_categoria != categoria_id
                else ""
            )
            lineas.append(
                f"      ≈ «{descarte['coincide_titulo']}» "
                f"({descarte.get('coincide_fuente') or 'sin fuente'}){nota}"
            )
        else:
            lineas.append("      ≈ (noticia ya mostrada en otra categoría)")
    return lineas


def mostrar_descartes(radar):
    """Imprime el detalle de descartes de todas las categorías (--detalle).

    Se usa en los modos de Telegram, que no pasan por mostrar_radar. No imprime
    nada si el radar no incluye "descartes". No afecta a los mensajes.
    """
    for categoria in radar["categorias"]:
        descartes = categoria.get("descartes")
        if not descartes:
            continue
        print(f"Descartadas en detalle - {categoria['titulo']}:")
        for linea in _lineas_descartes(descartes, categoria["id"]):
            print(linea)
        print()


def mostrar_radar(radar, max_descripcion):
    """Imprime el radar calculado y el resumen de descartes."""
    for categoria in radar["categorias"]:
        print(f"=== {categoria['titulo']} ===")

        # Los avisos van tras la cabecera de su categoría, igual que cuando
        # se imprimían durante la descarga de cada fuente.
        for aviso in radar["avisos"]:
            if aviso["categoria"] == categoria["id"]:
                print(
                    f'Aviso: la fuente "{aviso["fuente"]}" falló: '
                    f'{aviso["motivo"]}'
                )

        if categoria["noticias"]:
            for numero, noticia in enumerate(categoria["noticias"], start=1):
                if numero > 1:
                    print("-" * 40)
                mostrar_noticia(noticia, numero, max_descripcion)
        else:
            print("Sin novedades en esta categoría.")
            print()

        partes = []
        sin_fecha = categoria["omitidas"]["sin_fecha"]
        excluidas = categoria["omitidas"]["excluidas"]
        duplicadas = categoria["omitidas"]["duplicadas"]
        ya_vistas = categoria["omitidas"]["ya_vistas"]
        contenido = categoria["omitidas"].get("contenido", 0)
        misma_historia_repetida = categoria["omitidas"].get("misma_historia", 0)
        if sin_fecha:
            partes.append(f"{sin_fecha} sin fecha")
        if contenido:
            texto_contenido = elegir_plural(
                contenido,
                "descartada por contenido",
                "descartadas por contenido",
            )
            partes.append(f"{contenido} {texto_contenido}")
        if excluidas:
            partes.append(
                f"{excluidas} "
                f"{elegir_plural(excluidas, 'excluida', 'excluidas')}"
            )
        if duplicadas:
            partes.append(
                f"{duplicadas} "
                f"{elegir_plural(duplicadas, 'duplicada', 'duplicadas')}"
            )
        if misma_historia_repetida:
            partes.append(f"{misma_historia_repetida} misma historia")
        if ya_vistas:
            partes.append(
                f"{ya_vistas} "
                f"{elegir_plural(ya_vistas, 'ya vista', 'ya vistas')}"
            )
        if partes:
            print("Omitidas: " + ", ".join(partes))
        if categoria.get("descartes"):
            print("Descartadas en detalle:")
            for linea in _lineas_descartes(
                categoria["descartes"], categoria["id"]
            ):
                print(linea)
        print()

    print(
        f"Fuentes consultadas: {radar['resumen']['fuentes_consultadas']}, "
        f"con error: {radar['resumen']['con_error']}."
    )


def _todas_las_fuentes_fallaron(radar):
    """Indica si se consultaron fuentes y todas terminaron con error."""
    resumen = radar["resumen"]
    return (
        resumen["fuentes_consultadas"] > 0
        and resumen["con_error"] == resumen["fuentes_consultadas"]
    )


def _hay_fallos_obligatorios(resultados):
    """Indica si algún mensaje obligatorio de Telegram falló."""
    return any(
        resultado.get("obligatoria", True) and not resultado.get("ok")
        for resultado in resultados
    )


def main():
    """Decide entre el modo temas y el modo radar.

    Devuelve 0 si la ejecución termina correctamente y 1 si hay un error
    controlado que debe hacer fallar al workflow.
    """
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    parser = argparse.ArgumentParser(
        description=(
            "Muestra noticias de Google News RSS por temas o, sin temas, "
            "las de las categorías de config.json."
        )
    )
    parser.add_argument(
        "temas",
        nargs="*",
        help="tema o temas a buscar; si se omiten, se ejecuta el modo radar",
    )
    parser.add_argument(
        "--config",
        dest="config",
        default="config.json",
        metavar="RUTA",
        help="archivo de configuración de categorías (por defecto: config.json)",
    )
    parser.add_argument(
        "--max",
        dest="maximo",
        type=int,
        default=10,
        metavar="N",
        help="máximo de noticias por tema (por defecto: 10)",
    )
    parser.add_argument(
        "--dias",
        dest="dias",
        type=int,
        default=7,
        metavar="N",
        help="solo muestra noticias de los últimos N días (por defecto: 7)",
    )
    parser.add_argument(
        "--categoria",
        dest="categoria",
        metavar="ID",
        help="limita el radar a una categoría (solo modo radar)",
    )
    parser.add_argument(
        "--max-fuente",
        dest="max_fuente",
        type=int,
        default=3,
        metavar="N",
        help="máximo de noticias por fuente en el radar (por defecto: 3)",
    )
    parser.add_argument(
        "--max-categoria",
        dest="max_categoria",
        type=int,
        default=8,
        metavar="N",
        help="máximo de noticias por categoría en el radar (por defecto: 8)",
    )
    parser.add_argument(
        "--descripcion",
        dest="descripcion",
        type=int,
        default=400,
        metavar="N",
        help="máximo de caracteres por descripción (por defecto: 400)",
    )
    parser.add_argument(
        "--imagenes",
        dest="imagenes",
        type=int,
        default=None,
        metavar="N",
        help=(
            "máximo de noticias con foto por categoría en Telegram "
            "(por defecto: todas; 0 desactiva las fotos)"
        ),
    )
    parser.add_argument(
        "--historial",
        dest="historial",
        default=historial.RUTA_POR_DEFECTO,
        metavar="RUTA",
        help=(
            "archivo de historial del radar "
            "(por defecto: datos/historial.json)"
        ),
    )
    parser.add_argument(
        "--sin-historial",
        dest="sin_historial",
        action="store_true",
        help="ignora el historial y no lo guarda (solo modo radar)",
    )
    parser.add_argument(
        "--sin-temas",
        dest="sin_temas",
        action="store_true",
        help=(
            "no consulta Google News con los temas de cada categoría "
            "(solo modo radar)"
        ),
    )
    parser.add_argument(
        "--detalle",
        dest="detalle",
        action="store_true",
        help=(
            "lista las noticias descartadas por duplicadas y por misma "
            "historia, con la noticia con la que coincidieron (solo modo radar)"
        ),
    )
    parser.add_argument(
        "--no-guardar",
        dest="no_guardar",
        action="store_true",
        help="filtra con el historial pero no lo guarda (solo modo radar)",
    )
    parser.add_argument(
        "--telegram",
        dest="telegram",
        action="store_true",
        help=(
            "envía el radar por Telegram (solo modo radar; requiere "
            "credenciales locales o variables de entorno)"
        ),
    )
    parser.add_argument(
        "--telegram-simular",
        dest="telegram_simular",
        action="store_true",
        help=(
            "muestra el radar formateado para Telegram sin enviarlo "
            "(solo modo radar)"
        ),
    )
    argumentos = parser.parse_args()

    if argumentos.telegram and argumentos.telegram_simular:
        print("--telegram y --telegram-simular no se pueden usar juntos.")
        return 1

    if argumentos.maximo <= 0:
        print("El número máximo de noticias debe ser mayor que cero.")
        return 1
    if argumentos.dias <= 0:
        print("El número de días debe ser mayor que cero.")
        return 1
    if argumentos.max_fuente <= 0:
        print("El número máximo por fuente debe ser mayor que cero.")
        return 1
    if argumentos.max_categoria <= 0:
        print("El número máximo por categoría debe ser mayor que cero.")
        return 1
    if argumentos.descripcion <= 0:
        print("El número de caracteres por descripción debe ser mayor que cero.")
        return 1
    if argumentos.imagenes is not None and argumentos.imagenes < 0:
        print("El número de imágenes por categoría no puede ser negativo.")
        return 1

    # Con temas se mantiene el comportamiento original de Google News.
    if argumentos.temas:
        for tema in argumentos.temas:
            procesar_tema(
                tema, argumentos.dias, argumentos.maximo, argumentos.descripcion
            )
        return 0

    datos = cargar_config(argumentos.config)
    if datos is None:
        return 1

    categorias = validar_config(datos, argumentos.config)
    if categorias is None:
        return 1

    if argumentos.categoria:
        if argumentos.categoria not in categorias:
            print(
                f"No existe la categoría '{argumentos.categoria}' en "
                f"'{argumentos.config}'."
            )
            return 1
        categorias = {
            argumentos.categoria: categorias[argumentos.categoria]
        }

    credenciales = None
    if argumentos.telegram:
        try:
            credenciales = telegram_envio.leer_credenciales()
        except telegram_envio.ErrorTelegram as error:
            print(
                error.args[0]
                if error.args
                else "No se pudieron leer las credenciales de Telegram."
            )
            return 1

    if argumentos.sin_historial:
        registro = None
    else:
        registro = historial.cargar(argumentos.historial)

    noticias_entregadas = None
    resultados = []
    try:
        radar = construir_radar(
            categorias,
            argumentos.dias,
            argumentos.max_fuente,
            argumentos.max_categoria,
            registro,
            usar_temas=not argumentos.sin_temas,
            detalle=argumentos.detalle,
        )
        if argumentos.telegram or argumentos.telegram_simular:
            mostrar_avisos(radar)
            mostrar_dormidas(radar)
            mostrar_descartes(radar)
        if _todas_las_fuentes_fallaron(radar):
            print(
                "Todas las fuentes fallaron; no se enviará ni se guardará nada."
            )
            return 1
        if argumentos.telegram:
            mensajes = formato_telegram.formatear_radar(
                radar,
                argumentos.descripcion,
                hace_cuanto,
                argumentos.imagenes,
            )
            resultados = telegram_envio.enviar_mensajes(
                mensajes, credenciales
            )
            for numero, resultado in enumerate(resultados, start=1):
                if resultado["ok"]:
                    print(f"Mensaje {numero}/{len(resultados)} enviado")
                else:
                    print(
                        f"Mensaje {numero}/{len(resultados)} no enviado: "
                        f"{resultado['error']}"
                    )
            noticias_entregadas = telegram_envio.noticias_entregadas(
                mensajes, resultados
            )
        elif argumentos.telegram_simular:
            mensajes = formato_telegram.formatear_radar(
                radar,
                argumentos.descripcion,
                hace_cuanto,
                argumentos.imagenes,
            )
            for numero, mensaje in enumerate(mensajes, start=1):
                tipo = mensaje.get("tipo", "texto")
                if tipo == "foto":
                    caption = mensaje.get("caption") or ""
                    longitud = telegram_texto.longitud_visible_html(caption)
                    print(
                        f"--- Mensaje {numero}/{len(mensajes)} "
                        f"(foto, {longitud} unidades de caption) ---"
                    )
                    print(f"Imagen: {mensaje.get('imagen')}")
                    if caption:
                        print(caption)
                    else:
                        print("(sin caption)")
                else:
                    texto = mensaje.get("texto") or ""
                    longitud = telegram_texto.longitud_visible_html(texto)
                    print(
                        f"--- Mensaje {numero}/{len(mensajes)} "
                        f"({tipo}, {longitud} unidades) ---"
                    )
                    print(texto)
                print()
        else:
            mostrar_radar(radar, argumentos.descripcion)
            mostrar_dormidas(radar)
    except Exception as error:
        print(f"Error inesperado durante el radar: {error}")
        return 1

    # La simulación no registra ni guarda el historial.
    if argumentos.telegram_simular:
        return 0

    # Por Telegram solo se registran las noticias cuyos mensajes obligatorios
    # se entregaron todos. Si no se entregó ninguna, no hay nada que guardar.
    if argumentos.telegram:
        noticias_para_registrar = noticias_entregadas or []
    else:
        noticias_para_registrar = [
            noticia
            for categoria in radar["categorias"]
            for noticia in categoria["noticias"]
        ]

    # Sin noticias nuevas no se escribe el historial: así se conserva intacto.
    guardado_correcto = True
    if (
        noticias_para_registrar
        and registro is not None
        and not argumentos.no_guardar
    ):
        for noticia in noticias_para_registrar:
            historial.registrar(registro, noticia)
        guardado_correcto = historial.guardar(
            registro, argumentos.historial
        )
        if not guardado_correcto:
            print(
                "El historial no se pudo guardar; "
                "la ejecución se marcará como fallida."
            )

    if argumentos.telegram and _hay_fallos_obligatorios(resultados):
        return 1
    if not guardado_correcto:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
