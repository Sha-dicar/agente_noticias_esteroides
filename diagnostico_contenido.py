"""Diagnóstico de solo lectura del contenido de los feeds configurados.

Esta herramienta no modifica config.json ni ningún otro archivo. Solo descarga
los feeds (no las imágenes ni las páginas web) y muestra por terminal qué
información traen: imágenes, campos de descripción y longitudes de texto.
"""

import argparse
import html
import statistics
import time
from html.parser import HTMLParser

import fuentes
import noticias


# Todo lo relacionado con imágenes y con la lectura de los campos del feed vive
# en fuentes.py, para que el diagnóstico use exactamente las mismas reglas que
# el radar. Estos nombres son referencias, no copias.
ETIQUETAS_BLOQUE = fuentes.ETIQUETAS_BLOQUE
ETIQUETAS_IGNORADAS = fuentes.ETIQUETAS_IGNORADAS
RE_ESPACIOS = fuentes.RE_ESPACIOS

url_https_valida = fuentes.url_imagen_valida
dimension_pequena = fuentes.dimension_pequena
como_lista = fuentes.como_lista
es_elemento_imagen = fuentes.es_elemento_imagen
valores_contenido = fuentes.valores_contenido
bloques_html = fuentes.bloques_html
imagenes_de_campos = fuentes.analizar_imagenes_campos
imagenes_html = fuentes.analizar_imagenes_html
analizar_html = fuentes.analizar_imagenes_bloques
imagenes_extraidas = fuentes.extraer_imagenes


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


def candidatos_descripcion(entrada):
    """Devuelve los campos simples y todos los valores de content."""
    simples = []
    for campo in ("description", "summary"):
        valor = entrada.get(campo)
        if isinstance(valor, str) and valor.strip():
            simples.append(valor)
    return simples, valores_contenido(entrada)


def limpiar_actual(titulo, texto, fuente, enlace=""):
    """Aplica la limpieza de HTML y la limpieza final del radar.

    Se usa para comparar los campos simples. La descripción real se obtiene
    con descripcion_actual(), que además reutiliza la selección del radar.
    """
    limpio = fuentes.limpiar_texto_con_parrafos(texto)
    return noticias.limpiar_descripcion_noticia(
        titulo, limpio, fuente, enlace
    ).strip()


def descripcion_actual(entrada, titulo, fuente):
    """Obtiene la descripción tal como la selecciona el radar."""
    limpia = fuentes.descripcion_para_noticia(
        entrada, noticias.limpiar_descripcion, titulo
    )
    enlace = entrada.get("link") or ""
    return noticias.limpiar_descripcion_noticia(
        titulo, limpia, fuente, enlace
    ).strip()


def limpiar_parrafos(titulo, texto, fuente, enlace=""):
    """Referencia independiente: conserva párrafos y aplica la limpieza final."""
    limpio = limpiar_con_parrafos(texto)
    return noticias.limpiar_descripcion_noticia(
        titulo, limpio, fuente, enlace
    ).strip()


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
    """Compara la descripción real con variantes de referencia."""
    titulo = " ".join(html.unescape(entrada.get("title") or "").split())
    titulo = titulo or "(sin título)"
    fuente = nombre_fuente
    enlace = entrada.get("link") or ""

    simples, contenidos = candidatos_descripcion(entrada)
    todos = simples + contenidos

    # La descripción real se delega en fuentes.descripcion_para_noticia (vía
    # descripcion_actual) y aplica la misma limpieza final del radar, incluida
    # la publicidad inicial de YouTube.
    texto_actual = descripcion_actual(entrada, titulo, fuente)
    _, texto_simples = mejor_candidato(
        simples, lambda texto: limpiar_actual(titulo, texto, fuente, enlace)
    )
    _, texto_parrafos = mejor_candidato(
        todos, lambda texto: limpiar_parrafos(titulo, texto, fuente, enlace)
    )
    bruto_mas_largo = max(todos, key=len, default="")

    return {
        "tiene_description": isinstance(entrada.get("description"), str)
        and bool(entrada.get("description").strip()),
        "tiene_summary": isinstance(entrada.get("summary"), str)
        and bool(entrada.get("summary").strip()),
        "tiene_content": bool(contenidos),
        "content_piezas": len(como_lista(entrada.get("content"))),
        "content_multiple": len(como_lista(entrada.get("content"))) > 1,
        "bruta": len(bruto_mas_largo),
        "actual": len(texto_actual),
        "simples": len(texto_simples),
        "parrafos": len(texto_parrafos),
        "vacia_actual": len(texto_actual) == 0,
        "bajo80_actual": len(texto_actual) < 80,
        "bajo160_actual": (
            len(texto_actual) < fuentes.UMBRAL_DESCRIPCION_CORTA
        ),
        "bajo200_actual": len(texto_actual) < 200,
        "sobre200_actual": len(texto_actual) > 200,
        "sobre200_parrafos": len(texto_parrafos) > 200,
    }


def analizar_entrada(entrada, nombre_fuente):
    """Analiza imágenes y descripción de una sola entrada."""
    imagenes = imagenes_de_campos(entrada)
    html_resultado = analizar_html(entrada)
    urls = imagenes_extraidas(entrada)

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

    return {
        "imagenes": imagenes,
        "html": html_resultado,
        "urls": urls,
        "clasificacion": clasificacion,
        "ejemplo": urls[0] if urls else None,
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
        "cortas": {},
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
        "miniaturas": 0,
    }
    clasificacion = {"feed": 0, "solo_html": 0, "sin_imagen": 0}
    longitudes = {
        "bruta": [],
        "actual": [],
        "simples": [],
        "parrafos": [],
    }
    sobre200 = {"actual": 0, "parrafos": 0}
    cortas = {"vacias": 0, "bajo80": 0, "bajo160": 0, "bajo200": 0}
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
        # Miniaturas descartadas por la URL, en el feed y en el HTML.
        imagenes["miniaturas"] += (
            datos["imagenes"]["miniaturas"]
            + datos["html"]["descartadas_miniatura"]
        )

        clasificacion[datos["clasificacion"]] += 1
        if ejemplo is None and datos["ejemplo"]:
            ejemplo = datos["ejemplo"]

        longitudes["bruta"].append(descripcion["bruta"])
        longitudes["actual"].append(descripcion["actual"])
        longitudes["simples"].append(descripcion["simples"])
        longitudes["parrafos"].append(descripcion["parrafos"])
        if descripcion["vacia_actual"]:
            cortas["vacias"] += 1
        if descripcion["bajo80_actual"]:
            cortas["bajo80"] += 1
        if descripcion["bajo160_actual"]:
            cortas["bajo160"] += 1
        if descripcion["bajo200_actual"]:
            cortas["bajo200"] += 1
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
        "cortas": cortas,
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
    cortas = resultado["cortas"]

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
        f"HTML por URL {imagenes['descartadas_url']}, "
        f"miniaturas por URL {imagenes['miniaturas']}"
    )
    print(
        "  Descripción (mediana de caracteres): "
        f"bruta {formato_mediana(longitudes['bruta'])}, "
        f"actual {formato_mediana(longitudes['actual'])}, "
        f"solo summary/description {formato_mediana(longitudes['simples'])}, "
        f"referencia con párrafos {formato_mediana(longitudes['parrafos'])}"
    )
    print(
        "  Descripciones: "
        f"vacías {cortas['vacias']}/{total}, "
        f"<80 {cortas['bajo80']}/{total}, "
        f"<{fuentes.UMBRAL_DESCRIPCION_CORTA} "
        f"{cortas['bajo160']}/{total}, "
        f"<200 {cortas['bajo200']}/{total}"
    )
    print(
        "  Textos >200: "
        f"actual {porcentaje(sobre200['actual'], total)}, "
        f"referencia con párrafos {porcentaje(sobre200['parrafos'], total)}"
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
        for campo in ("bruta", "actual", "simples", "parrafos")
    }
    print(
        "  mediana actual: "
        f"{formato_mediana(statistics.median(longitudes['actual']))}; "
        "mediana solo summary/description: "
        f"{formato_mediana(statistics.median(longitudes['simples']))}; "
        "mediana referencia con párrafos: "
        f"{formato_mediana(statistics.median(longitudes['parrafos']))}"
    )

    cortas = {
        clave: sum(resultado["cortas"][clave] for resultado in ok)
        for clave in ("vacias", "bajo80", "bajo160", "bajo200")
    }
    print(
        "  descripciones vacías: "
        f"{cortas['vacias']}; <80: {cortas['bajo80']}; "
        f"<{fuentes.UMBRAL_DESCRIPCION_CORTA}: {cortas['bajo160']}; "
        f"<200: {cortas['bajo200']}"
    )

    sobre200 = {
        clave: sum(resultado["sobre200"][clave] for resultado in ok)
        for clave in ("actual", "parrafos")
    }
    print(
        "  >200 con limpieza actual: "
        f"{porcentaje(sobre200['actual'], total)}; "
        "referencia con párrafos: "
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
