"""Tu ración de hoy: cuánto hay que leer en este boletín.

No usa la red. Resume el radar en cuatro o cinco líneas: cuántas noticias y
categorías trae, cuánto se tarda en leerlo, cuál es la noticia más reciente,
qué fuente ha publicado más y cuántas noticias son de tus seguidos (⭐).
"""

import math
from collections import Counter
from datetime import datetime

from secciones import comun


ID = "lectura"
TITULO = "⏱️ Tu ración de hoy"
DESCRIPCION = "Cuántas noticias trae el boletín y cuánto se tarda en leerlas"
MOMENTOS = ("manana", "tarde", "noche")
ORDEN = 3

# Velocidad de lectura media de un adulto en pantalla.
PALABRAS_POR_MINUTO = 200
# Abrir un artículo y leerlo por encima lleva al menos un par de minutos.
MINUTOS_POR_ARTICULO = 2
MAXIMO_TITULAR = 90
# El boletín recorta cada descripción a 400 caracteres (valor por defecto de
# --descripcion, que no llega a las secciones). Contamos solo esa parte: si
# no, una descripción con el artículo entero inflaría el tiempo de lectura.
MAXIMO_DESCRIPCION = 400


def recoger(radar):
    """Devuelve (noticias, número de categorías con noticias) del radar."""
    if not isinstance(radar, dict):
        return [], 0
    noticias = []
    categorias = 0
    for categoria in radar.get("categorias") or []:
        if not isinstance(categoria, dict):
            continue
        propias = [n for n in categoria.get("noticias") or [] if isinstance(n, dict)]
        if propias:
            categorias += 1
            noticias.extend(propias)
    return noticias, categorias


def contar_palabras(texto):
    """Número de palabras de un texto (0 si no es texto)."""
    return len(texto.split()) if isinstance(texto, str) else 0


def duracion(minutos):
    """'7 min' o '1 h 05 min'."""
    minutos = max(1, math.ceil(minutos))
    if minutos < 60:
        return f"{minutos} min"
    return f"{minutos // 60} h {minutos % 60:02d} min"


def hace_cuanto(segundos):
    """'hace 5 min', 'hace 3 h' o 'hace 2 días' (texto corto)."""
    minutos = max(0, int(segundos // 60))
    if minutos < 60:
        return f"hace {minutos} min"
    if minutos < 48 * 60:
        return f"hace {minutos // 60} h"
    return f"hace {minutos // (24 * 60)} días"


def fecha_numerica(noticia):
    """La fecha (timestamp UTC) de la noticia como número, o None."""
    fecha = noticia.get("fecha")
    if isinstance(fecha, bool) or not isinstance(fecha, (int, float)):
        return None
    # NaN o infinito no son fechas (y romperían las cuentas de hace_cuanto).
    if not math.isfinite(fecha):
        return None
    return fecha


def linea_mas_reciente(noticias, ahora):
    """'🆕 Lo último: <titular> (hace 12 min)', o None si nadie tiene fecha."""
    con_fecha = [n for n in noticias if fecha_numerica(n) is not None]
    if not con_fecha:
        return None
    reciente = max(con_fecha, key=fecha_numerica)
    titular = comun.recortar(reciente.get("titulo") or "(sin título)", MAXIMO_TITULAR)
    linea = f"🆕 Lo último: {comun.enlace(reciente.get('enlace'), titular)}"
    if isinstance(ahora, datetime):
        try:
            # timestamp() vale con o sin zona (sin zona = hora local).
            segundos = ahora.timestamp() - fecha_numerica(reciente)
        except (OverflowError, OSError, ValueError):
            return linea  # hora absurda en ctx["ahora"]: sin el "hace…"
        linea += f" ({hace_cuanto(segundos)})"
    return linea


def generar(ctx):
    """Resumen breve del boletín, o None si el radar no trae noticias."""
    noticias, categorias = recoger(ctx.get("radar"))
    if not noticias:
        return None

    palabras = 0
    for noticia in noticias:
        descripcion = noticia.get("descripcion")
        if isinstance(descripcion, str):
            descripcion = descripcion[:MAXIMO_DESCRIPCION]
        palabras += contar_palabras(noticia.get("titulo")) + contar_palabras(descripcion)
    minutos_boletin = palabras / PALABRAS_POR_MINUTO
    minutos_todo = minutos_boletin + MINUTOS_POR_ARTICULO * len(noticias)

    plural = "noticia" if len(noticias) == 1 else "noticias"
    plural_cat = "categoría" if categorias == 1 else "categorías"
    lineas = [
        f"📰 <b>{len(noticias)}</b> {plural} en <b>{categorias}</b> {plural_cat}",
        f"⏱️ ≈ {duracion(minutos_boletin)} de boletín · "
        f"≈ {duracion(minutos_todo)} si abres todas",
    ]
    reciente = linea_mas_reciente(noticias, ctx.get("ahora"))
    if reciente:
        lineas.append(reciente)

    fuentes_radar = Counter(n.get("fuente") for n in noticias
                            if isinstance(n.get("fuente"), str) and n.get("fuente").strip())
    if fuentes_radar:
        ordenadas = sorted(fuentes_radar.items(), key=lambda p: (-p[1], p[0]))
        fuente, veces = ordenadas[0]
        empatadas = sum(1 for _, v in ordenadas if v == veces)
        if empatadas == 1:
            lineas.append(f"📣 Fuente más activa: {comun.escapar(fuente)} ({veces})")
        elif veces > 1:
            # El radar limita las noticias por fuente (--max-fuente), así que
            # los empates son normales: elegir una "ganadora" sería engañoso.
            lineas.append(f"📣 Empate: {empatadas} fuentes con {veces} noticias cada una")

    seguidas = sum(1 for n in noticias if n.get("seguido"))
    if seguidas:
        lineas.append(f"⭐ {seguidas} de tus seguidos")
    return {"texto": "\n".join(lineas), "avisos": []}
