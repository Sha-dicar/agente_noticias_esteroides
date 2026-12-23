"""Lo más votado ahora mismo en Hacker News.

Fuente: la API pública de Hacker News en Firebase
(https://github.com/HackerNews/API), gratuita y sin clave. Primero se pide
la lista de IDs de portada (topstories.json) y luego cada noticia por
separado (item/ID.json): son pocas peticiones pequeñas.

Opciones en config.json → secciones → hacker_news:
    "cantidad": 5    cuántas noticias mostrar (1 a 10)
"""

from secciones import comun


ID = "hacker_news"
TITULO = "🟧 Hacker News"
DESCRIPCION = "Top 5 de Hacker News con puntos y comentarios"
MOMENTOS = ("noche",)
ORDEN = 72

URL_PORTADA = "https://hacker-news.firebaseio.com/v0/topstories.json"
URL_ITEM = "https://hacker-news.firebaseio.com/v0/item/{}.json"
URL_HILO = "https://news.ycombinator.com/item?id={}"
CANTIDAD_POR_DEFECTO = 5
# Pedimos algunas de más por si alguna está borrada o no es una noticia.
MARGEN = 3
MAXIMO_TITULO = 120


def cantidad_pedida(opciones):
    """Lee "cantidad" de las opciones; si no vale, usa 5."""
    try:
        cantidad = int(opciones.get("cantidad", CANTIDAD_POR_DEFECTO))
    except (TypeError, ValueError, OverflowError):
        return CANTIDAD_POR_DEFECTO
    return max(1, min(10, cantidad))


def entero(valor):
    """Devuelve el valor si es un entero normal, o 0 (para puntos raros)."""
    if isinstance(valor, int) and not isinstance(valor, bool):
        return valor
    return 0


def linea_noticia(item):
    """Título con enlace, puntos y comentarios (con enlace al hilo).

    Devuelve None si el item no sirve (borrado, muerto o sin título).
    """
    if not isinstance(item, dict) or item.get("deleted") or item.get("dead"):
        return None
    # Las ofertas de empleo de Y Combinator ("X is hiring") también salen en
    # portada, pero no tienen puntos ni comentarios: no son noticias.
    if item.get("type") == "job":
        return None
    titulo = item.get("title")
    id_item = item.get("id")
    if not isinstance(titulo, str) or not titulo.strip():
        return None
    if not isinstance(id_item, int) or isinstance(id_item, bool):
        return None
    hilo = URL_HILO.format(id_item)
    # Las "Ask HN" no tienen url externa: entonces enlazamos al propio hilo.
    destino = comun.url_segura(item.get("url")) or hilo
    puntos = entero(item.get("score"))
    comentarios = entero(item.get("descendants"))
    # "1 comentario" en singular; el resto en plural ("0 comentarios").
    palabra = "comentario" if comentarios == 1 else "comentarios"
    return (
        f"• {comun.enlace(destino, comun.recortar(titulo, MAXIMO_TITULO))}\n"
        f"   ▲ {comun.numero(puntos)} · "
        f"{comun.enlace(hilo, f'💬 {comun.numero(comentarios)} {palabra}')}"
    )


def generar(ctx):
    """Las noticias de portada de Hacker News, en su orden."""
    opciones = ctx.get("opciones")
    if not isinstance(opciones, dict):  # config.json mal escrito
        opciones = {}
    cantidad = cantidad_pedida(opciones)
    ids, motivo = ctx["descargar_json"](URL_PORTADA)
    if motivo:
        return {"texto": None, "avisos": [f"portada: {motivo}"]}
    if not isinstance(ids, list):
        return {"texto": None, "avisos": ["portada: respuesta sin lista de noticias"]}

    lineas = []
    avisos = []
    for id_item in ids[: cantidad + MARGEN]:
        if len(lineas) >= cantidad:
            break
        if not isinstance(id_item, int) or isinstance(id_item, bool):
            continue
        item, motivo = ctx["descargar_json"](URL_ITEM.format(id_item))
        if motivo:
            avisos.append(f"noticia {id_item}: {motivo}")
            continue
        linea = linea_noticia(item)
        if linea:
            lineas.append(linea)

    if not lineas:
        avisos.append("no se pudo leer ninguna noticia")
        return {"texto": None, "avisos": avisos}
    return {"texto": "\n".join(lineas), "avisos": avisos}
