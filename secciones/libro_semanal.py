"""Libro libre de la semana: un clásico en español del Proyecto Gutenberg.

Fuente: Gutendex (https://gutendex.com), una API gratuita y sin clave con el
catálogo del Proyecto Gutenberg. Pedimos los libros en español más populares
y elegimos uno de los 32 primeros según el número de semana ISO, así cada
semana sale uno distinto y durante la semana se repite el mismo.
Todos los libros de Gutenberg son de dominio público y se pueden leer gratis.
"""

import re
from datetime import date

from secciones import comun


ID = "libro_semanal"
TITULO = "📚 El libro libre de la semana"
DESCRIPCION = "Un clásico en español de dominio público (Proyecto Gutenberg)"
MOMENTOS = ("manana",)
DIAS_SEMANA = (5,)  # sábado: hay más tiempo para empezar un libro
ORDEN = 86

URL = "https://gutendex.com/books/?languages=es&sort=popular"
FICHA = "https://www.gutenberg.org/ebooks/{id}"
CANDIDATOS = 32
MAXIMO_TITULO = 150
MAXIMO_AUTORES = 3
MAXIMO_TEXTO_AUTORES = 200


def nombre_natural(nombre):
    """'Cervantes Saavedra, Miguel de' → 'Miguel de Cervantes Saavedra'.

    Gutenberg guarda los autores como "Apellidos, Nombre". También quitamos
    los paréntesis con el nombre completo, como en "Hugo, Victor (Victor Marie)".
    """
    nombre = re.sub(r"\s*\([^)]*\)", "", str(nombre or "")).strip()
    partes = [p.strip() for p in nombre.split(",") if p.strip()]
    if len(partes) >= 2:
        # Lo que venga tras la segunda coma (p. ej. "Jr.") se queda al final.
        return " ".join([partes[1], partes[0]] + partes[2:])
    return partes[0] if partes else ""


def texto_autores(autores):
    """Autores con nombre natural y años de vida si se conocen."""
    textos = []
    for autor in autores if isinstance(autores, list) else []:
        if not isinstance(autor, dict):
            continue
        nombre = nombre_natural(autor.get("name"))
        if not nombre:
            continue
        nacio, murio = autor.get("birth_year"), autor.get("death_year")
        if _es_anio(nacio) and _es_anio(murio):
            nombre += f" ({_anio_legible(nacio)}–{_anio_legible(murio)})"
        textos.append(nombre)
    if not textos:
        return "Autor desconocido"
    return comun.recortar(", ".join(textos[:MAXIMO_AUTORES]), MAXIMO_TEXTO_AUTORES)


def _es_anio(valor):
    """Un año es un entero de verdad (True/False también son int en Python)."""
    return isinstance(valor, int) and not isinstance(valor, bool)


def _anio_legible(anio):
    """Gutenberg usa años negativos para antes de Cristo: -428 → '428 a. C.'."""
    return f"{-anio} a. C." if anio < 0 else str(anio)


def libros_validos(datos):
    """Los libros de la respuesta que tienen id numérico y título."""
    resultados = datos.get("results") if isinstance(datos, dict) else None
    if not isinstance(resultados, list):
        return []
    validos = []
    for libro in resultados[:CANDIDATOS]:
        if not isinstance(libro, dict):
            continue
        identificador = libro.get("id")
        titulo = libro.get("title")
        if isinstance(identificador, bool) or not isinstance(identificador, int):
            continue
        if not isinstance(titulo, str) or not titulo.strip():
            continue
        validos.append(libro)
    return validos


def formatear(libro):
    """Devuelve (texto, imagen_o_None) del libro elegido."""
    titulo = comun.recortar(libro["title"], MAXIMO_TITULO)
    autores = texto_autores(libro.get("authors"))
    formatos = libro.get("formats") if isinstance(libro.get("formats"), dict) else {}
    lineas = [
        f"📖 <b>{comun.escapar(titulo)}</b>",
        f"✍️ {comun.escapar(autores)}",
    ]
    descargas = libro.get("download_count")
    if isinstance(descargas, int) and not isinstance(descargas, bool) and descargas > 0:
        lineas.append(f"⬇️ {comun.numero(descargas)} descargas en Gutenberg")
    enlaces = [comun.enlace(FICHA.format(id=libro["id"]), "Ficha y descargas")]
    # La versión HTML se puede leer directamente en el navegador del móvil.
    if comun.url_segura(formatos.get("text/html")):
        enlaces.append(comun.enlace(formatos["text/html"], "Leer online"))
    lineas.append("🔗 " + " · ".join(enlaces))
    portada = comun.url_segura(formatos.get("image/jpeg"))
    imagen = portada if portada and portada.startswith("https://") else None
    return "\n".join(lineas), imagen


def generar(ctx):
    """Un libro por semana; si Gutendex falla, la sección no sale."""
    # El contrato pide no lanzar nunca excepciones: si el contexto viene mal,
    # devolvemos un aviso en vez de romper.
    hoy = ctx.get("hoy") if isinstance(ctx, dict) else None
    descargar = ctx.get("descargar_json") if isinstance(ctx, dict) else None
    if not isinstance(hoy, date) or not callable(descargar):
        return {"texto": None, "avisos": ["el contexto no trae 'hoy' o 'descargar_json'"]}
    datos, motivo = descargar(URL)
    if motivo:
        return {"texto": None, "avisos": [f"Gutendex: {motivo}"]}
    libros = libros_validos(datos)
    if not libros:
        return {"texto": None, "avisos": ["Gutendex: respuesta sin libros válidos"]}
    semana = hoy.isocalendar()[1]
    libro = libros[semana % len(libros)]
    texto, imagen = formatear(libro)
    resultado = {"texto": texto, "avisos": []}
    if imagen:
        resultado["imagen"] = imagen
    return resultado
