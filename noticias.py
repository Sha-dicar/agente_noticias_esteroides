"""Agente personal de noticias: radar por categorías y búsqueda por temas."""

import argparse
import calendar
import json
import re
import sys
import textwrap
import time
import urllib.parse
from datetime import datetime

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


def filtrar_por_antigüedad(noticias, dias):
    """Devuelve solo las noticias publicadas en los últimos `dias`.

    feedparser entrega la fecha como struct_time en UTC, por eso usamos
    calendar.timegm: time.mktime la interpretaría como hora local.
    """
    limite = time.time() - dias * 86400
    recientes = []
    for noticia in noticias:
        fecha = noticia.get("published_parsed") or noticia.get("updated_parsed")
        if not fecha:
            continue
        if calendar.timegm(fecha) >= limite:
            recientes.append(noticia)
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
            titulo, descripcion, fuente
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
    noticias = filtrar_por_antigüedad(noticias, dias)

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


def limpiar_descripcion_noticia(titulo, descripcion, fuente):
    """Quita coletillas y título repetido, dejando el texto listo para mostrar."""
    descripcion = quitar_boilerplate(descripcion)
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


def quitar_duplicadas(noticias, enlaces_vistos, titulos_vistos):
    """Quita duplicados por enlace o título, conservando el orden.

    No modifica los sets recibidos: solo marca como vistas las noticias que
    se van a mostrar. Dentro de la propia lista también se deduplica.
    """
    unicas = []
    enlaces_locales = set()
    titulos_locales = set()

    for noticia in noticias:
        enlace = fuentes.clave_enlace(noticia["enlace"])
        titulo = fuentes.clave_titulo(noticia["titulo"])

        if (
            _clave_repetida(enlace, enlaces_vistos, enlaces_locales)
            or _clave_repetida(titulo, titulos_vistos, titulos_locales)
        ):
            continue

        if enlace is not None:
            enlaces_locales.add(enlace)
        if titulo is not None:
            titulos_locales.add(titulo)
        unicas.append(noticia)

    return unicas


def repartir_por_turnos(listas_fuente, maximo, enlaces_vistos, titulos_vistos):
    """Elige noticias por turnos entre fuentes y devuelve (elegidas, duplicadas).

    Cada lista ya viene filtrada por fecha, ordenada, sin duplicados internos
    y recortada a --max-fuente. Las fuentes se ordenan por la fecha de su
    noticia más reciente.
    """
    listas = [lista for lista in listas_fuente if lista]
    listas.sort(key=lambda lista: lista[0]["fecha"], reverse=True)

    elegidas = []
    duplicadas = 0
    enlaces_elegidos = set()
    titulos_elegidos = set()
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
                continue

            if enlace is not None:
                enlaces_elegidos.add(enlace)
            if titulo is not None:
                titulos_elegidos.add(titulo)
            elegidas.append(noticia)
            if len(elegidas) >= maximo:
                break

        if not hubo_candidatas:
            break
        turno += 1

    elegidas.sort(key=lambda noticia: noticia["fecha"], reverse=True)
    return elegidas, duplicadas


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


# Estos filtros son deliberadamente específicos. No se aplican palabras
# genéricas como "precio", "comprar", "oferta" o "gratis": esas palabras
# aparecen en noticias tecnológicas, económicas y deportivas que sí queremos.
RE_QUIZ_DEPORTES = re.compile(
    r"(?i)\b(quiz|quizzes|trivia|cuestionario|cuestionarios|"
    r"concurso de preguntas|concursos de preguntas|brainteaser)\b"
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

    return None


# Una fuente que descarga bien pero cuya entrada más reciente supera estos
# días se considera "dormida" (por ejemplo, un feed congelado). Es solo un
# aviso: no cuenta como error.
DIAS_FUENTE_DORMIDA = 30


def procesar_fuente(
    fuente, categoria, dias, maximo, limpiar, registro, contadores=None
):
    """Descarga una fuente y devuelve (noticias, sin_fecha, excluidas,
    ya_vistas, duplicadas, motivo).

    Si se pasa `contadores`, se acumula en `contadores["contenido"]` el número
    de noticias descartadas por los filtros de contenido y, en
    `contadores["dormidas"]`, la fuente si su entrada más reciente supera
    DIAS_FUENTE_DORMIDA días. Así el retorno de la función no cambia y la
    integración sigue siendo sencilla.
    """
    feed, motivo = fuentes.descargar_feed(fuente["url"])
    if feed is None:
        return [], 0, 0, 0, 0, motivo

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
        )
    sin_fecha = sum(1 for noticia in noticias if noticia["fecha"] is None)

    # Se mira la entrada más reciente antes de filtrar por --dias, para saber
    # si la fuente sigue publicando. Sin ninguna fecha válida no se puede saber.
    fechas = [
        noticia["fecha"] for noticia in noticias if noticia["fecha"] is not None
    ]
    if contadores is not None and fechas:
        segundos = time.time() - max(fechas)
        if segundos > DIAS_FUENTE_DORMIDA * 86400:
            contadores.setdefault("dormidas", []).append(
                {"fuente": fuente["nombre"], "dias": int(segundos // 86400)}
            )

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
    if contadores is not None:
        contadores["contenido"] = contadores.get("contenido", 0) + (
            total_antes - len(noticias)
        )

    # Orden: contenido, excluidas, ya vistas, orden, duplicados y recorte.
    excluir = fuente.get("excluir")
    total_antes = len(noticias)
    noticias = [
        noticia for noticia in noticias if not esta_excluida(noticia, excluir)
    ]
    excluidas = total_antes - len(noticias)

    ya_vistas = 0
    if registro is not None:
        total_antes = len(noticias)
        noticias = [
            noticia
            for noticia in noticias
            if not historial.esta_vista(noticia, registro)
        ]
        ya_vistas = total_antes - len(noticias)

    noticias.sort(key=lambda noticia: noticia["fecha"], reverse=True)

    total_antes = len(noticias)
    noticias = quitar_duplicadas(noticias, set(), set())
    duplicadas = total_antes - len(noticias)

    # "max" de la fuente anula --max-fuente solo para esa fuente.
    maximo_fuente = fuente.get("max", maximo)

    return (
        noticias[:maximo_fuente],
        sin_fecha,
        excluidas,
        ya_vistas,
        duplicadas,
        None,
    )


def construir_radar(categorias, dias, max_fuente, max_categoria, registro):
    """Calcula el radar y devuelve los datos, sin imprimir ni guardar nada.

    El historial solo se consulta con esta_vista; no se modifica aquí. La
    descripción de cada noticia se devuelve ya limpia (sin coletillas, título
    repetido ni texto vacío): el recorte a --descripcion es responsabilidad de
    la presentación.
    """
    total_fuentes = 0
    total_errores = 0
    peticiones = 0
    enlaces_mostrados = set()
    titulos_mostrados = set()
    resultado = []
    avisos = []
    dormidas = []

    for categoria_id, categoria in categorias.items():
        listas_fuente = []
        sin_fecha = 0
        excluidas = 0
        ya_vistas = 0
        duplicadas = 0
        contadores_contenido = {"contenido": 0}

        for fuente in categoria["fuentes"]:
            if peticiones:
                # Espaciamos las peticiones para no saturar los servidores.
                time.sleep(1)
            peticiones += 1
            total_fuentes += 1

            (
                noticias,
                omitidas,
                excluidas_fuente,
                vistas,
                internas,
                motivo,
            ) = procesar_fuente(
                fuente,
                categoria_id,
                dias,
                max_fuente,
                limpiar_descripcion,
                registro,
                contadores_contenido,
            )
            if motivo:
                total_errores += 1
                avisos.append(
                    {
                        "categoria": categoria_id,
                        "fuente": fuente["nombre"],
                        "motivo": motivo,
                    }
                )
                continue

            sin_fecha += omitidas
            excluidas += excluidas_fuente
            ya_vistas += vistas
            duplicadas += internas
            listas_fuente.append(noticias)

        for dormida in contadores_contenido.get("dormidas", []):
            dormidas.append({"categoria": categoria_id, **dormida})

        limite_categoria = min(
            categoria.get("max", max_categoria), max_categoria
        )
        elegidas, entre_fuentes = repartir_por_turnos(
            listas_fuente,
            limite_categoria,
            enlaces_mostrados,
            titulos_mostrados,
        )
        duplicadas += entre_fuentes

        # Solo las noticias elegidas cuentan como vistas para las siguientes
        # categorías; los conjuntos viven en memoria durante esta ejecución.
        for noticia in elegidas:
            enlaces_mostrados.add(fuentes.clave_enlace(noticia["enlace"]))
            titulos_mostrados.add(fuentes.clave_titulo(noticia["titulo"]))

        resultado.append(
            {
                "id": categoria_id,
                "titulo": categoria["titulo"],
                "noticias": elegidas,
                "omitidas": {
                    "sin_fecha": sin_fecha,
                    "excluidas": excluidas,
                    "duplicadas": duplicadas,
                    "ya_vistas": ya_vistas,
                    "contenido": contadores_contenido["contenido"],
                },
            }
        )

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
        if ya_vistas:
            partes.append(
                f"{ya_vistas} "
                f"{elegir_plural(ya_vistas, 'ya vista', 'ya vistas')}"
            )
        if partes:
            print("Omitidas: " + ", ".join(partes))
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
        )
        if argumentos.telegram or argumentos.telegram_simular:
            mostrar_avisos(radar)
            mostrar_dormidas(radar)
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
