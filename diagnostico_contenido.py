"""Diagnóstico de solo lectura del contenido de los feeds configurados.

Esta herramienta no modifica config.json ni ningún otro archivo. Solo descarga
los feeds (no las imágenes ni las páginas web) y muestra por terminal qué
información traen: imágenes, campos de descripción y longitudes de texto.
"""

import argparse
import html
import ipaddress
import re
import statistics
import time
import urllib.parse
from html.parser import HTMLParser

import fuentes
import noticias


# Etiquetas HTML que separan bloques de texto. Al limpiar, las convertimos en
# saltos de línea para no perder la estructura de párrafos.
ETIQUETAS_BLOQUE = {
    "address",
    "article",
    "aside",
    "blockquote",
    "div",
    "footer",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "header",
    "li",
    "main",
    "nav",
    "ol",
    "p",
    "pre",
    "section",
    "table",
    "td",
    "th",
    "tr",
    "ul",
}

ETIQUETAS_IGNORADAS = {"script", "style"}
RE_ESPACIOS = re.compile(r"[ \t\f\v]+")
RE_DIMENSION = re.compile(r"^\s*(\d+)")


def porcentaje(parte, total):
    """Devuelve un porcentaje legible o '-' si no hay entradas."""
    if not total:
        return "-"
    return f"{100 * parte / total:.1f}%"


def formato_mediana(valor):
    """Redondea una mediana para mostrarla sin decimales."""
    if valor is None:
        return "-"
    return f"{valor:.0f}"


def url_https_valida(url):
    """Comprueba solo el formato: HTTPS y un dominio identificable.

    Es una regla práctica del diagnóstico, no una garantía de que la URL
    exista o sea accesible. No se descarga nada para comprobarlo.
    """
    if not isinstance(url, str) or not url.strip():
        return False

    try:
        partes = urllib.parse.urlsplit(url.strip())
    except ValueError:
        return False

    if partes.scheme.lower() != "https":
        return False

    host = partes.hostname
    if not host or "." not in host or host.lower() == "localhost":
        return False

    # Las direcciones IP literales no se consideran dominios identificables
    # para este diagnóstico.
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return True
    return False


def dimension_pequena(valor):
    """Indica si width o height es un número menor o igual que 2."""
    if valor is None:
        return False
    coincidencia = RE_DIMENSION.match(str(valor))
    if not coincidencia:
        return False
    return int(coincidencia.group(1)) <= 2


def como_lista(valor):
    """Normaliza un campo de feedparser a lista."""
    if isinstance(valor, list):
        return valor
    if isinstance(valor, dict):
        return [valor]
    return []


def es_elemento_imagen(elemento):
    """Comprueba que un elemento multimedia sea realmente una imagen.

    No basta con que exista media_content: YouTube, por ejemplo, puede usar
    ese campo para reproductores de vídeo.
    """
    if not isinstance(elemento, dict):
        return False

    tipo = str(elemento.get("type") or "").lower()
    medio = str(elemento.get("medium") or "").lower()
    return tipo.startswith("image/") or medio == "image"


def imagenes_de_campos(entrada):
    """Devuelve las URLs de imagen del feed, separadas por campo.

    media_content y enclosures se filtran por tipo de imagen. Las URLs
    inválidas se cuentan aparte para no confundirlas con imágenes utilizables.
    """
    resultado = {
        "media_thumbnail": [],
        "media_content": [],
        "enclosures": [],
        "urls_invalidas": 0,
    }

    for elemento in como_lista(entrada.get("media_thumbnail")):
        if not isinstance(elemento, dict):
            continue
        url = elemento.get("url") or elemento.get("href")
        if url_https_valida(url):
            resultado["media_thumbnail"].append(url)
        else:
            resultado["urls_invalidas"] += 1

    for elemento in como_lista(entrada.get("media_content")):
        if not es_elemento_imagen(elemento):
            continue
        url = elemento.get("url") or elemento.get("href")
        if url_https_valida(url):
            resultado["media_content"].append(url)
        else:
            resultado["urls_invalidas"] += 1

    for elemento in como_lista(entrada.get("enclosures")):
        if not es_elemento_imagen(elemento):
            continue
        url = elemento.get("href") or elemento.get("url")
        if url_https_valida(url):
            resultado["enclosures"].append(url)
        else:
            resultado["urls_invalidas"] += 1

    return resultado


class LectorImagenesHTML(HTMLParser):
    """Recoge las etiquetas img de un HTML y las clasifica."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.aceptadas = []
        self.descartadas_tamano = 0
        self.descartadas_url = 0

    def handle_starttag(self, etiqueta, atributos):
        self._procesar(etiqueta, atributos)

    def handle_startendtag(self, etiqueta, atributos):
        self._procesar(etiqueta, atributos)

    def _procesar(self, etiqueta, atributos):
        if etiqueta.lower() != "img":
            return

        datos = dict(atributos)
        if dimension_pequena(datos.get("width")) or dimension_pequena(
            datos.get("height")
        ):
            self.descartadas_tamano += 1
            return

        url = (datos.get("src") or "").strip()
        if url_https_valida(url):
            self.aceptadas.append(url)
        else:
            self.descartadas_url += 1


def imagenes_html(texto):
    """Analiza las imágenes de un bloque de HTML."""
    resultado = {
        "aceptadas": [],
        "descartadas_tamano": 0,
        "descartadas_url": 0,
    }
    if not isinstance(texto, str) or not texto.strip():
        return resultado

    lector = LectorImagenesHTML()
    try:
        lector.feed(texto)
        lector.close()
    except Exception:
        # Si un HTML está mal formado, nos quedamos con lo leído hasta ahora.
        pass

    resultado["aceptadas"] = lector.aceptadas
    resultado["descartadas_tamano"] = lector.descartadas_tamano
    resultado["descartadas_url"] = lector.descartadas_url
    return resultado


class LimpiadorParrafos(HTMLParser):
    """Limpieza experimental que conserva saltos entre bloques de HTML."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.partes = []
        self._ignorar = 0

    def handle_starttag(self, etiqueta, atributos):
        etiqueta = etiqueta.lower()
        if etiqueta in ETIQUETAS_IGNORADAS:
            self._ignorar += 1
            return
        if self._ignorar:
            return
        if etiqueta == "br":
            self.partes.append("\n")
        elif etiqueta in ETIQUETAS_BLOQUE:
            self.partes.append("\n")

    def handle_startendtag(self, etiqueta, atributos):
        if self._ignorar:
            return
        if etiqueta.lower() == "br":
            self.partes.append("\n")

    def handle_endtag(self, etiqueta):
        etiqueta = etiqueta.lower()
        if etiqueta in ETIQUETAS_IGNORADAS:
            if self._ignorar:
                self._ignorar -= 1
            return
        if self._ignorar:
            return
        if etiqueta in ETIQUETAS_BLOQUE:
            self.partes.append("\n\n")

    def handle_data(self, datos):
        if not self._ignorar and datos:
            self.partes.append(datos)


def limpiar_con_parrafos(texto):
    """Convierte HTML en texto conservando separación entre párrafos."""
    if not isinstance(texto, str) or not texto.strip():
        return ""

    limpiador = LimpiadorParrafos()
    try:
        limpiador.feed(texto)
        limpiador.close()
    except Exception:
        return ""

    lineas = [
        RE_ESPACIOS.sub(" ", linea).strip()
        for linea in "".join(limpiador.partes).splitlines()
    ]

    salida = []
    for linea in lineas:
        if linea:
            salida.append(linea)
        elif salida and salida[-1] != "":
            # Conservamos como máximo una línea en blanco entre párrafos.
            salida.append("")

    while salida and salida[-1] == "":
        salida.pop()

    return "\n".join(salida).strip()


def valores_contenido(entrada):
    """Devuelve los textos no vacíos de todos los elementos content."""
    valores = []
    for elemento in como_lista(entrada.get("content")):
        if not isinstance(elemento, dict):
            continue
        valor = elemento.get("value")
        if isinstance(valor, str) and valor.strip():
            valores.append(valor)
    return valores


def candidatos_descripcion(entrada):
    """Devuelve los campos simples y todos los valores de content."""
    simples = []
    for campo in ("description", "summary"):
        valor = entrada.get(campo)
        if isinstance(valor, str) and valor.strip():
            simples.append(valor)
    return simples, valores_contenido(entrada)


def limpiar_actual(titulo, texto, fuente):
    """Reproduce exactamente la limpieza usada hoy por el radar."""
    limpio = fuentes.limpiar_texto(texto)
    return noticias.limpiar_descripcion_noticia(titulo, limpio, fuente).strip()


def limpiar_parrafos(titulo, texto, fuente):
    """Variante experimental: conserva párrafos y aplica la limpieza final."""
    limpio = limpiar_con_parrafos(texto)
    return noticias.limpiar_descripcion_noticia(titulo, limpio, fuente).strip()


def mejor_candidato(candidatos, limpiar):
    """Elige el texto limpio más largo y conserva también su versión bruta."""
    mejor_bruto = ""
    mejor_texto = ""
    for bruto in candidatos:
        texto = limpiar(bruto)
        if len(texto) > len(mejor_texto):
            mejor_bruto = bruto
            mejor_texto = texto
    return mejor_bruto, mejor_texto


def analizar_descripcion(entrada, nombre_fuente):
    """Compara la limpieza actual, todos los content y la variante párrafos."""
    titulo = " ".join(html.unescape(entrada.get("title") or "").split())
    titulo = titulo or "(sin título)"
    fuente = nombre_fuente

    simples, contenidos = candidatos_descripcion(entrada)
    # La limpieza actual solo mira el primer elemento de content.
    actuales = simples + contenidos[:1]
    todos = simples + contenidos

    bruto_actual, texto_actual = mejor_candidato(
        actuales, lambda texto: limpiar_actual(titulo, texto, fuente)
    )
    _, texto_todos = mejor_candidato(
        todos, lambda texto: limpiar_actual(titulo, texto, fuente)
    )
    _, texto_parrafos = mejor_candidato(
        todos, lambda texto: limpiar_parrafos(titulo, texto, fuente)
    )

    return {
        "tiene_description": isinstance(entrada.get("description"), str)
        and bool(entrada.get("description").strip()),
        "tiene_summary": isinstance(entrada.get("summary"), str)
        and bool(entrada.get("summary").strip()),
        "tiene_content": bool(contenidos),
        "content_piezas": len(como_lista(entrada.get("content"))),
        "content_multiple": len(como_lista(entrada.get("content"))) > 1,
        "bruta": len(bruto_actual),
        "actual": len(texto_actual),
        "todos": len(texto_todos),
        "parrafos": len(texto_parrafos),
        "sobre200_actual": len(texto_actual) > 200,
        "sobre200_parrafos": len(texto_parrafos) > 200,
    }


def analizar_entrada(entrada, nombre_fuente):
    """Analiza imágenes y descripción de una sola entrada."""
    imagenes = imagenes_de_campos(entrada)
    html_bloques = []
    for campo in ("description", "summary"):
        valor = entrada.get(campo)
        if isinstance(valor, str) and valor.strip():
            html_bloques.append(valor)
    html_bloques.extend(valores_contenido(entrada))
    html_resultado = imagenes_html("\n".join(html_bloques))

    tiene_feed = bool(
        imagenes["media_thumbnail"]
        or imagenes["media_content"]
        or imagenes["enclosures"]
    )
    tiene_html = bool(html_resultado["aceptadas"])

    if tiene_feed:
        clasificacion = "feed"
    elif tiene_html:
        clasificacion = "solo_html"
    else:
        clasificacion = "sin_imagen"

    ejemplo = None
    for lista in (
        imagenes["media_content"],
        imagenes["media_thumbnail"],
        imagenes["enclosures"],
        html_resultado["aceptadas"],
    ):
        if lista:
            ejemplo = lista[0]
            break

    return {
        "imagenes": imagenes,
        "html": html_resultado,
        "clasificacion": clasificacion,
        "ejemplo": ejemplo,
        "descripcion": analizar_descripcion(entrada, nombre_fuente),
    }


def resultado_fallo(categoria, titulo_categoria, fuente, motivo):
    """Construye un resultado vacío para una fuente que no se pudo analizar."""
    return {
        "categoria": categoria,
        "titulo_categoria": titulo_categoria,
        "fuente": fuente["nombre"],
        "url": fuente["url"],
        "ok": False,
        "motivo": motivo,
        "entradas": 0,
        "campos": {},
        "imagenes": {},
        "clasificacion": {},
        "longitudes": {},
        "sobre200": {},
        "ejemplo": None,
    }


def analizar_fuente(categoria, titulo_categoria, fuente):
    """Descarga un feed y resume imágenes y descripciones de todas sus entradas."""
    feed, motivo = fuentes.descargar_feed(fuente["url"])
    if feed is None:
        return resultado_fallo(categoria, titulo_categoria, fuente, motivo)

    entradas = feed.entries
    campos = {
        "description": 0,
        "summary": 0,
        "content": 0,
        "content_multiple": 0,
    }
    imagenes = {
        "media_thumbnail": 0,
        "media_content": 0,
        "enclosures": 0,
        "html": 0,
        "descartadas_tamano": 0,
        "descartadas_url": 0,
        "urls_feed_invalidas": 0,
    }
    clasificacion = {"feed": 0, "solo_html": 0, "sin_imagen": 0}
    longitudes = {
        "bruta": [],
        "actual": [],
        "todos": [],
        "parrafos": [],
    }
    sobre200 = {"actual": 0, "parrafos": 0}
    ejemplo = None

    for entrada in entradas:
        datos = analizar_entrada(entrada, fuente["nombre"])
        descripcion = datos["descripcion"]

        if descripcion["tiene_description"]:
            campos["description"] += 1
        if descripcion["tiene_summary"]:
            campos["summary"] += 1
        if descripcion["tiene_content"]:
            campos["content"] += 1
        if descripcion["content_multiple"]:
            campos["content_multiple"] += 1

        if datos["imagenes"]["media_thumbnail"]:
            imagenes["media_thumbnail"] += 1
        if datos["imagenes"]["media_content"]:
            imagenes["media_content"] += 1
        if datos["imagenes"]["enclosures"]:
            imagenes["enclosures"] += 1
        if datos["html"]["aceptadas"]:
            imagenes["html"] += 1

        imagenes["descartadas_tamano"] += datos["html"]["descartadas_tamano"]
        imagenes["descartadas_url"] += datos["html"]["descartadas_url"]
        imagenes["urls_feed_invalidas"] += datos["imagenes"]["urls_invalidas"]

        clasificacion[datos["clasificacion"]] += 1
        if ejemplo is None and datos["ejemplo"]:
            ejemplo = datos["ejemplo"]

        longitudes["bruta"].append(descripcion["bruta"])
        longitudes["actual"].append(descripcion["actual"])
        longitudes["todos"].append(descripcion["todos"])
        longitudes["parrafos"].append(descripcion["parrafos"])
        if descripcion["sobre200_actual"]:
            sobre200["actual"] += 1
        if descripcion["sobre200_parrafos"]:
            sobre200["parrafos"] += 1

    return {
        "categoria": categoria,
        "titulo_categoria": titulo_categoria,
        "fuente": fuente["nombre"],
        "url": fuente["url"],
        "ok": True,
        "motivo": None,
        "entradas": len(entradas),
        "campos": campos,
        "imagenes": imagenes,
        "clasificacion": clasificacion,
        "longitudes": {
            campo: statistics.median(valores) if valores else None
            for campo, valores in longitudes.items()
        },
        "sobre200": sobre200,
        "ejemplo": ejemplo,
        "listas_longitudes": longitudes,
    }


def mostrar_fuente(resultado):
    """Imprime el bloque de diagnóstico de una fuente."""
    print(f"[{resultado['categoria']}] {resultado['fuente']}")
    print(f"  URL: {resultado['url']}")

    if not resultado["ok"]:
        print(f"  FALLO: {resultado['motivo']}")
        print()
        return

    total = resultado["entradas"]
    campos = resultado["campos"]
    imagenes = resultado["imagenes"]
    clasificacion = resultado["clasificacion"]
    longitudes = resultado["longitudes"]
    sobre200 = resultado["sobre200"]

    print(f"  Entradas: {total}")
    print(
        "  Campos: "
        f"description {campos['description']}/{total}, "
        f"summary {campos['summary']}/{total}, "
        f"content {campos['content']}/{total} "
        f"(>1 pieza: {campos['content_multiple']}/{total})"
    )
    print(
        "  Imágenes por campo: "
        f"media_thumbnail {imagenes['media_thumbnail']}/{total}, "
        f"media_content(img) {imagenes['media_content']}/{total}, "
        f"enclosures(img) {imagenes['enclosures']}/{total}, "
        f"HTML {imagenes['html']}/{total}"
    )
    print(
        "  Clasificación (cada entrada una vez): "
        f"feed {clasificacion['feed']}/{total}, "
        f"solo HTML {clasificacion['solo_html']}/{total}, "
        f"sin imagen {clasificacion['sin_imagen']}/{total}"
    )
    print(
        "  Descartadas: "
        f"URLs de feed inválidas {imagenes['urls_feed_invalidas']}, "
        f"HTML por tamaño {imagenes['descartadas_tamano']}, "
        f"HTML por URL {imagenes['descartadas_url']}"
    )
    print(
        "  Descripción (mediana de caracteres): "
        f"bruta {formato_mediana(longitudes['bruta'])}, "
        f"actual {formato_mediana(longitudes['actual'])}, "
        f"todos los content {formato_mediana(longitudes['todos'])}, "
        f"con párrafos {formato_mediana(longitudes['parrafos'])}"
    )
    print(
        "  Textos >200: "
        f"actual {porcentaje(sobre200['actual'], total)}, "
        f"con párrafos {porcentaje(sobre200['parrafos'], total)}"
    )
    print(f"  Ejemplo de imagen: {resultado['ejemplo'] or '-'}")
    print()


def mostrar_resumen_categoria(titulo, resultados):
    """Imprime el resumen agregado de una categoría."""
    ok = [resultado for resultado in resultados if resultado["ok"]]
    fallos = [resultado for resultado in resultados if not resultado["ok"]]
    total = sum(resultado["entradas"] for resultado in ok)

    print(f"Resumen de '{titulo}':")
    print(
        f"  fuentes: {len(resultados)} "
        f"({len(ok)} ok, {len(fallos)} fallos); entradas: {total}"
    )

    if not total:
        print("  sin entradas para calcular porcentajes.")
        print()
        return

    clasificacion = {
        clave: sum(resultado["clasificacion"][clave] for resultado in ok)
        for clave in ("feed", "solo_html", "sin_imagen")
    }
    print(
        "  con imagen de feed: "
        f"{porcentaje(clasificacion['feed'], total)}; "
        "solo imagen HTML: "
        f"{porcentaje(clasificacion['solo_html'], total)}; "
        "sin imagen: "
        f"{porcentaje(clasificacion['sin_imagen'], total)}"
    )

    longitudes = {
        campo: [
            valor
            for resultado in ok
            for valor in resultado["listas_longitudes"][campo]
        ]
        for campo in ("bruta", "actual", "todos", "parrafos")
    }
    print(
        "  mediana actual: "
        f"{formato_mediana(statistics.median(longitudes['actual']))}; "
        "mediana con párrafos: "
        f"{formato_mediana(statistics.median(longitudes['parrafos']))}"
    )

    sobre200 = {
        clave: sum(resultado["sobre200"][clave] for resultado in ok)
        for clave in ("actual", "parrafos")
    }
    print(
        "  >200 con limpieza actual: "
        f"{porcentaje(sobre200['actual'], total)}; "
        "con párrafos: "
        f"{porcentaje(sobre200['parrafos'], total)}"
    )
    print()


def analizar_categoria(categoria_id, categoria):
    """Analiza todas las fuentes de una categoría y muestra su resumen."""
    resultados = []
    for indice, fuente in enumerate(categoria["fuentes"]):
        if indice:
            # La misma pausa que usa el radar entre peticiones.
            time.sleep(1)
        try:
            resultado = analizar_fuente(
                categoria_id, categoria["titulo"], fuente
            )
        except Exception as error:
            # Una fuente con problemas no debe detener el diagnóstico.
            resultado = resultado_fallo(
                categoria_id,
                categoria["titulo"],
                fuente,
                f"error inesperado: {error}",
            )
        resultados.append(resultado)
        mostrar_fuente(resultado)

    mostrar_resumen_categoria(categoria["titulo"], resultados)


def main():
    """Lee los argumentos y analiza las fuentes configuradas."""
    parser = argparse.ArgumentParser(
        description=(
            "Diagnostica imágenes y descripciones de los feeds de config.json "
            "sin modificar archivos ni descargar imágenes o páginas."
        )
    )
    parser.add_argument(
        "--config",
        default="config.json",
        metavar="RUTA",
        help="archivo de configuración (por defecto: config.json)",
    )
    parser.add_argument(
        "--categoria",
        metavar="ID",
        help="analiza solo una categoría",
    )
    argumentos = parser.parse_args()

    datos = noticias.cargar_config(argumentos.config)
    if datos is None:
        return

    categorias = noticias.validar_config(datos, argumentos.config)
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

    print("DIAGNÓSTICO DE CONTENIDO (solo lectura)")
    print(
        "Nota: solo se valida el formato de las URLs (HTTPS y dominio "
        "identificable)."
    )
    print(
        "No se comprueba si son accesibles y no se descargan imágenes ni "
        "páginas web."
    )
    print()

    for categoria_id, categoria in categorias.items():
        analizar_categoria(categoria_id, categoria)


if __name__ == "__main__":
    main()
