"""Artículos recientes de inteligencia artificial en arXiv.

Fuente: la API de arXiv (https://info.arxiv.org/help/api/), gratuita y sin
clave. Devuelve un feed Atom que leemos con feedparser. arXiv pide no hacer
más de una petición cada 3 segundos: aquí hacemos una sola por ejecución.

Criterio para elegir 3 de los 30 más recientes (sencillo a propósito):
1. Se puntúa cada artículo por cuántas "palabras de interés" aparecen en su
   título (sin distinguir mayúsculas; "agent" también cuenta "agents").
2. Primero van los que más palabras tienen; a igualdad, el más reciente.
3. Si no hay suficientes con alguna palabra, se completa con los más
   recientes, para que la sección nunca salga vacía por culpa del filtro.

Opciones en config.json → secciones → arxiv:
    "palabras": ["agent", "reasoning", ...]   palabras de interés
    "cantidad": 3                              cuántos artículos (1 a 5)
"""

import io

import feedparser

from secciones import comun


ID = "arxiv"
TITULO = "📄 Novedades de IA en arXiv"
DESCRIPCION = "3 artículos recientes de IA en arXiv según palabras de interés"
MOMENTOS = ("tarde",)
ORDEN = 74

URL = (
    "https://export.arxiv.org/api/query?"
    "search_query=cat:cs.AI+OR+cat:cs.CL+OR+cat:cs.LG"
    "&sortBy=submittedDate&sortOrder=descending&max_results=30"
)
PALABRAS_POR_DEFECTO = ("agent", "reasoning", "benchmark", "llm", "spanish")
CANTIDAD_POR_DEFECTO = 3
MAXIMO_TITULO = 140
MAXIMO_RESUMEN = 160


def palabras_de_interes(opciones):
    """Lista de palabras en minúsculas; si las opciones no valen, las de serie."""
    palabras = opciones.get("palabras")
    if isinstance(palabras, list):
        limpias = [p.strip().lower() for p in palabras if isinstance(p, str) and p.strip()]
        if limpias:
            return limpias
    return list(PALABRAS_POR_DEFECTO)


def cantidad_pedida(opciones):
    """Lee "cantidad"; si no es un número razonable, usa 3."""
    try:
        cantidad = int(opciones.get("cantidad", CANTIDAD_POR_DEFECTO))
    except (TypeError, ValueError, OverflowError):
        return CANTIDAD_POR_DEFECTO
    return max(1, min(5, cantidad))


def leer_articulos(texto):
    """Convierte el Atom de arXiv en una lista de diccionarios sencillos.

    Se queda solo con lo que usamos (título, enlace, resumen) y descarta las
    entradas incompletas. El orden del feed (más reciente primero) se mantiene.
    """
    if not isinstance(texto, str) or not texto.strip():
        return []
    try:
        # Le damos el texto como un "archivo" en memoria (BytesIO) y no como
        # cadena: si feedparser recibe una cadena que parece una URL o una
        # ruta, ¡la descarga o abre ese archivo! Así solo lee lo descargado.
        feed = feedparser.parse(io.BytesIO(texto.encode("utf-8")))
    except Exception:  # feedparser casi nunca falla, pero por si acaso
        return []
    articulos = []
    for entrada in getattr(feed, "entries", []) or []:
        titulo = " ".join(str(entrada.get("title") or "").split())
        enlace = entrada.get("link") or entrada.get("id")
        if not titulo or not comun.url_segura(enlace):
            continue
        # Cuando la consulta falla, arXiv devuelve una entrada falsa titulada
        # "Error" con un enlace a arxiv.org/api/errors: no es un artículo.
        identificador = str(entrada.get("id") or "")
        if "/api/errors" in identificador or "/api/errors" in enlace:
            continue
        articulos.append({
            "titulo": titulo,
            "enlace": enlace,
            "resumen": " ".join(str(entrada.get("summary") or "").split()),
        })
    return articulos


def coincidencias(titulo, palabras):
    """Palabras de interés que aparecen en el título."""
    titulo = titulo.lower()
    return [p for p in palabras if p in titulo]


def elegir(articulos, palabras, cantidad):
    """Aplica el criterio explicado arriba y devuelve (artículo, palabras)."""
    puntuados = []
    for posicion, articulo in enumerate(articulos):
        encontradas = coincidencias(articulo["titulo"], palabras)
        puntuados.append((len(encontradas), posicion, articulo, encontradas))
    # Más coincidencias primero; a igualdad, menor posición (= más reciente).
    puntuados.sort(key=lambda t: (-t[0], t[1]))
    con_interes = [(a, e) for n, _p, a, e in puntuados if n > 0]
    elegidos = con_interes[:cantidad]
    if len(elegidos) < cantidad:
        ya = {id(a) for a, _e in elegidos}
        for articulo in articulos:
            if len(elegidos) >= cantidad:
                break
            if id(articulo) not in ya:
                elegidos.append((articulo, []))
    return elegidos


def primera_frase(resumen):
    """Primera frase del resumen, para dar una idea en una línea."""
    frase = resumen.split(". ")[0]
    return comun.recortar(frase, MAXIMO_RESUMEN)


def bloque_articulo(articulo, encontradas):
    """Título con enlace y una línea del resumen."""
    titulo = comun.recortar(articulo["titulo"], MAXIMO_TITULO)
    texto = f"• <b>{comun.enlace(articulo['enlace'], titulo)}</b>"
    if encontradas:
        texto += f" <i>({comun.escapar(', '.join(encontradas))})</i>"
    if articulo["resumen"]:
        texto += f"\n   {comun.escapar(primera_frase(articulo['resumen']))}"
    return texto


def generar(ctx):
    """Tres artículos recientes de IA, priorizando las palabras de interés."""
    opciones = ctx.get("opciones")
    if not isinstance(opciones, dict):  # config.json mal escrito
        opciones = {}
    texto, motivo = ctx["descargar_texto"](URL)
    if motivo:
        return {"texto": None, "avisos": [f"arXiv: {motivo}"]}
    articulos = leer_articulos(texto)
    if not articulos:
        return {"texto": None, "avisos": ["arXiv: el feed no trae artículos utilizables"]}

    elegidos = elegir(articulos, palabras_de_interes(opciones), cantidad_pedida(opciones))
    bloques = [bloque_articulo(a, e) for a, e in elegidos]
    return {"texto": "\n".join(bloques), "avisos": []}
