"""Agente personal de noticias: radar por categorías y búsqueda por temas."""

import argparse
import calendar
import html
import json
import re
import time
import urllib.parse
from datetime import datetime

import feedparser

import fuentes
import historial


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

    feedparser no lanza una excepción ante la mayoría de errores de red: los
    refleja en el atributo `bozo`. Por eso comprobamos tanto ese indicador
    como la lista de entradas antes de continuar. Los mensajes incluyen el
    tema para que, al consultar varios, se sepa cuál ha fallado.
    """
    try:
        feed = feedparser.parse(url)
    except Exception as error:
        # Evitamos que un fallo inesperado termine el programa con una traza.
        print(f"[{tema}] No se pudo descargar el feed de noticias: {error}")
        return []

    if getattr(feed, "bozo", False):
        print(f"[{tema}] No se pudo interpretar el feed de noticias.")
        return []

    return getattr(feed, "entries", [])


def limpiar_descripcion(texto):
    """Convierte el resumen HTML de Google News en texto legible.

    Interpretamos las entidades antes y después de quitar las etiquetas para
    que casos como `&lt;b&gt;` tampoco acaben mostrándose como etiquetas.
    """
    if not texto:
        return ""

    texto = html.unescape(texto)
    sin_etiquetas = re.sub(r"<[^>]+>", " ", texto)
    limpio = html.unescape(sin_etiquetas)
    return " ".join(limpio.split())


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


def mostrar_noticias(noticias):
    """Muestra los campos disponibles de cada noticia."""
    for indice, noticia in enumerate(noticias, start=1):
        # Usamos `get` y valores alternativos para no fallar si Google News
        # omite algún campo en una entrada concreta.
        titulo = noticia.get("title") or "no disponible"
        enlace = noticia.get("link") or "no disponible"
        fecha = noticia.get("published") or noticia.get("updated") or "no disponible"
        descripcion = limpiar_descripcion(noticia.get("summary")) or "no disponible"

        fuente = "no disponible"
        datos_fuente = noticia.get("source")
        if datos_fuente:
            fuente = datos_fuente.get("title") or "no disponible"

        print(f"{indice}. {titulo}")
        print(f"   Fuente: {fuente}")
        print(f"   Fecha: {fecha}")
        print(f"   Enlace: {enlace}")
        print(f"   Descripción: {descripcion}")
        print()


def procesar_tema(tema, dias, maximo):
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
    mostrar_noticias(noticias[:maximo])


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


def validar_fuente(fuente):
    """Devuelve None si la fuente es válida o un texto con el problema."""
    if not isinstance(fuente, dict):
        return "debe ser un objeto JSON"

    for campo in ("nombre", "url", "idioma", "tipo"):
        valor = fuente.get(campo)
        if not isinstance(valor, str) or not valor.strip():
            return f'debe tener "{campo}" como texto no vacío'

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
                print(
                    f"En '{ruta}', la fuente {indice} de la categoría "
                    f"'{categoria_id}' {problema}."
                )
                return None

    return categorias


def recortar(texto, limite=200):
    """Recorta un texto a unos `limite` caracteres."""
    texto = " ".join(texto.split())
    if len(texto) <= limite:
        return texto
    return texto[:limite].rstrip() + "..."


def elegir_plural(cantidad, singular, plural):
    """Devuelve la forma singular o plural según la cantidad."""
    return singular if cantidad == 1 else plural


def quitar_leer(texto):
    """Quita la palabra final 'Leer', típica de algunos resúmenes."""
    if texto == "Leer":
        return ""
    if texto.endswith(" Leer"):
        return texto[:-5].rstrip()
    return texto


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
            enlace in enlaces_vistos
            or enlace in enlaces_locales
            or titulo in titulos_vistos
            or titulo in titulos_locales
        ):
            continue

        enlaces_locales.add(enlace)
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
                enlace in enlaces_vistos
                or enlace in enlaces_elegidos
                or titulo in titulos_vistos
                or titulo in titulos_elegidos
            ):
                duplicadas += 1
                continue

            enlaces_elegidos.add(enlace)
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


def mostrar_noticia(noticia, numero):
    """Muestra una noticia normalizada del radar."""
    print(f"{numero}. {noticia['titulo']}")
    print(
        f"   {noticia['fuente']} · {hace_cuanto(noticia['fecha'])} · "
        f"{formatear_fecha(noticia['fecha'])}"
    )
    print(f"   {noticia['enlace']}")

    # Google News suele repetir el titular al principio del resumen.
    descripcion = quitar_leer(noticia["descripcion"])
    if descripcion and not descripcion.startswith(noticia["titulo"]):
        print(f"   {recortar(descripcion)}")
    print()


def procesar_fuente(fuente, categoria, dias, maximo, limpiar, registro):
    """Descarga una fuente y devuelve (noticias, sin_fecha, ya_vistas,
    duplicadas, motivo)."""
    feed, motivo = fuentes.descargar_feed(fuente["url"])
    if feed is None:
        return [], 0, 0, 0, motivo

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
    sin_fecha = sum(1 for noticia in noticias if noticia["fecha"] is None)

    noticias = filtrar_por_antigüedad(noticias, dias)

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

    return noticias[:maximo], sin_fecha, ya_vistas, duplicadas, None


def mostrar_radar(categorias, dias, max_fuente, max_categoria, registro):
    """Muestra las noticias recientes de cada categoría."""
    total_fuentes = 0
    total_errores = 0
    peticiones = 0
    enlaces_mostrados = set()
    titulos_mostrados = set()
    mostradas = []

    for categoria_id, categoria in categorias.items():
        print(f"=== {categoria['titulo']} ===")
        listas_fuente = []
        sin_fecha = 0
        ya_vistas = 0
        duplicadas = 0

        for fuente in categoria["fuentes"]:
            if peticiones:
                # Espaciamos las peticiones para no saturar los servidores.
                time.sleep(1)
            peticiones += 1
            total_fuentes += 1

            noticias, omitidas, vistas, internas, motivo = procesar_fuente(
                fuente,
                categoria_id,
                dias,
                max_fuente,
                limpiar_descripcion,
                registro,
            )
            if motivo:
                total_errores += 1
                print(f'Aviso: la fuente "{fuente["nombre"]}" falló: {motivo}')
                continue

            sin_fecha += omitidas
            ya_vistas += vistas
            duplicadas += internas
            listas_fuente.append(noticias)

        elegidas, entre_fuentes = repartir_por_turnos(
            listas_fuente, max_categoria, enlaces_mostrados, titulos_mostrados
        )
        duplicadas += entre_fuentes

        if elegidas:
            for numero, noticia in enumerate(elegidas, start=1):
                if numero > 1:
                    print("-" * 40)
                mostrar_noticia(noticia, numero)

            # Solo las noticias mostradas cuentan como vistas.
            for noticia in elegidas:
                enlaces_mostrados.add(fuentes.clave_enlace(noticia["enlace"]))
                titulos_mostrados.add(fuentes.clave_titulo(noticia["titulo"]))
            mostradas.extend(elegidas)
        else:
            print("Sin novedades en esta categoría.")
            print()

        print(
            f"{sin_fecha} "
            f"{elegir_plural(sin_fecha, 'noticia sin fecha omitida', 'noticias sin fecha omitidas')}"
        )
        print(
            f"{duplicadas} "
            f"{elegir_plural(duplicadas, 'duplicada omitida', 'duplicadas omitidas')}"
        )
        print(
            f"{ya_vistas} "
            f"{elegir_plural(ya_vistas, 'ya vista omitida', 'ya vistas omitidas')}"
        )
        print()

    if registro is not None:
        for noticia in mostradas:
            historial.registrar(registro, noticia)

    print(f"Fuentes consultadas: {total_fuentes}, con error: {total_errores}.")


def main():
    """Decide entre el modo temas (Google News) y el modo radar."""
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
    argumentos = parser.parse_args()

    if argumentos.maximo <= 0:
        print("El número máximo de noticias debe ser mayor que cero.")
        return
    if argumentos.dias <= 0:
        print("El número de días debe ser mayor que cero.")
        return
    if argumentos.max_fuente <= 0:
        print("El número máximo por fuente debe ser mayor que cero.")
        return
    if argumentos.max_categoria <= 0:
        print("El número máximo por categoría debe ser mayor que cero.")
        return

    # Con temas se mantiene el comportamiento original de Google News.
    if argumentos.temas:
        for tema in argumentos.temas:
            procesar_tema(tema, argumentos.dias, argumentos.maximo)
        return

    datos = cargar_config(argumentos.config)
    if datos is None:
        return

    categorias = validar_config(datos, argumentos.config)
    if categorias is None:
        return

    if argumentos.categoria:
        if argumentos.categoria not in categorias:
            print(
                f"No existe la categoría '{argumentos.categoria}' en "
                f"'{argumentos.config}'."
            )
            return
        categorias = {
            argumentos.categoria: categorias[argumentos.categoria]
        }

    if argumentos.sin_historial:
        registro = None
    else:
        registro = historial.cargar(argumentos.historial)

    try:
        mostrar_radar(
            categorias,
            argumentos.dias,
            argumentos.max_fuente,
            argumentos.max_categoria,
            registro,
        )
    except Exception as error:
        print(f"Error inesperado durante el radar: {error}")
        return

    if registro is not None and not argumentos.no_guardar:
        historial.guardar(registro, argumentos.historial)


if __name__ == "__main__":
    main()
