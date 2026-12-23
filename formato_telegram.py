"""Formato de mensajes HTML para Telegram a partir del radar.

Este módulo es puro: no imprime, no usa red, no lee archivos ni credenciales.
Solo reutiliza de fuentes.py la validación de URLs de imagen.
La función `hace_cuanto` se recibe como parámetro para reutilizar la lógica de
noticias.py sin duplicarla ni crear imports circulares.
"""

import html
import re
import urllib.parse

import fuentes
import telegram_texto


LIMITE_MENSAJE = telegram_texto.LIMITE_AGRUPACION
LIMITE_TELEGRAM = telegram_texto.LIMITE_TEXTO
LIMITE_CAPTION = telegram_texto.LIMITE_CAPTION

# Espacio reservado para el sufijo " (99/99)" cuando una categoría se reparte
# en varios mensajes de texto, para que el sufijo nunca rompa el límite.
MARGEN_PAGINACION = 10

# Una descripción más larga que esto se envía plegada: Telegram enseña tres
# líneas y el resto se abre al tocarla. Así el canal se recorre mucho antes.
LARGO_PLEGABLE = 200


def _recortar_utf16(texto, limite_utf16):
    """Recorta texto plano respetando unidades UTF-16 y añade '…' si recorta."""
    texto = _limpiar_parrafos(texto)
    if not texto or limite_utf16 <= 0:
        return ""
    if telegram_texto.unidades_utf16(texto) <= limite_utf16:
        return texto
    if limite_utf16 == 1:
        return "…"

    # Dejamos 1 unidad UTF-16 para el carácter '…' (está en el BMP).
    tope = limite_utf16 - 1
    usadas = 0
    indice_corte = 0
    ultimo_espacio = 0
    for indice, caracter in enumerate(texto):
        ancho = telegram_texto.unidades_utf16(caracter)
        if usadas + ancho > tope:
            break
        usadas += ancho
        indice_corte = indice + 1
        if caracter.isspace():
            ultimo_espacio = indice

    if ultimo_espacio > 0:
        return texto[:ultimo_espacio].rstrip() + "…"
    return texto[:indice_corte].rstrip() + "…"


def _limpiar_parrafos(texto):
    """Normaliza espacios sin perder la separación entre párrafos."""
    if not isinstance(texto, str) or not texto.strip():
        return ""

    parrafos = re.split(r"\n\s*\n", texto)
    limpios = []
    for parrafo in parrafos:
        limpio = " ".join(parrafo.split())
        if limpio:
            limpios.append(limpio)

    return "\n\n".join(limpios)


def _recortar(texto, limite):
    """Recorta en el último espacio antes del límite y añade '…'."""
    texto = _limpiar_parrafos(texto)
    if not texto or limite <= 0:
        return ""
    if len(texto) <= limite:
        return texto

    corte = texto.rfind(" ", 0, limite)
    if corte <= 0:
        corte = limite - 1
    return texto[:corte].rstrip() + "…"


def _enlace_seguro(url):
    """Devuelve la URL si es absoluta HTTP/HTTPS; si no, devuelve None."""
    if not isinstance(url, str):
        return None

    url = url.strip()
    if not url or "\\" in url:
        return None
    if any(
        caracter.isspace() or ord(caracter) < 32 or ord(caracter) == 127
        for caracter in url
    ):
        return None

    try:
        partes = urllib.parse.urlsplit(url)
        _ = partes.port
    except ValueError:
        return None

    if partes.scheme.lower() not in ("http", "https"):
        return None
    if not partes.hostname:
        return None

    return url


def _imagen_segura(url):
    """Devuelve la URL de imagen si es HTTPS válida; si no, devuelve None.

    La validación es la misma que usa el radar (fuentes.url_imagen_valida).
    """
    if fuentes.url_imagen_valida(url):
        return url.strip()
    return None


def _cabecera_noticia(noticia, numero, hace_cuanto, titulo_texto=None):
    """Devuelve el título enlazado y la línea de fuente y tiempo."""
    titulo_crudo = (
        str(noticia.get("titulo") or "(sin título)")
        if titulo_texto is None
        else titulo_texto
    )
    titulo = html.escape(titulo_crudo, quote=False)
    enlace = _enlace_seguro(noticia.get("enlace"))
    if enlace:
        titulo = f'<a href="{html.escape(enlace, quote=True)}">{titulo}</a>'

    # Noticias que mencionan a un jugador o equipo seguido (seguidos.py).
    if noticia.get("seguido"):
        titulo = f"⭐ {titulo}"

    if numero is not None:
        titulo = f"{numero}. {titulo}"

    fuente = html.escape(str(noticia.get("fuente") or ""), quote=False)
    try:
        tiempo = (
            hace_cuanto(noticia["fecha"])
            if noticia.get("fecha") is not None
            else "sin fecha"
        )
    except (KeyError, TypeError, ValueError):
        tiempo = "sin fecha"
    tiempo = html.escape(str(tiempo), quote=False)

    detalles = " · ".join(valor for valor in (fuente, tiempo) if valor)
    return titulo, detalles


def _bloque_noticia(
    noticia,
    numero,
    max_descripcion,
    hace_cuanto,
    incluir_descripcion=True,
    titulo_texto=None,
    descripcion_texto=None,
):
    """Construye el bloque HTML de una noticia, con todo el texto escapado."""
    titulo, detalles = _cabecera_noticia(
        noticia, numero, hace_cuanto, titulo_texto=titulo_texto
    )

    lineas = [titulo]
    if detalles:
        lineas.append(f"<i>{detalles}</i>")

    if incluir_descripcion:
        if descripcion_texto is None:
            descripcion = _recortar(
                noticia.get("descripcion") or "", max_descripcion
            )
        else:
            descripcion = descripcion_texto
        if descripcion:
            escapada = html.escape(descripcion, quote=False)
            if len(descripcion) > LARGO_PLEGABLE:
                escapada = f"<blockquote expandable>{escapada}</blockquote>"
            lineas.append(escapada)

    return "\n".join(lineas)


def _bloque_noticia_seguro(
    noticia, numero, max_descripcion, hace_cuanto, max_unidades
):
    """Construye el bloque de una noticia garantizando que quepa en Telegram.

    Si una sola noticia (con título o descripción desmesurados) supera el tope
    de Telegram, se recorta su descripción (y, en último extremo, el título)
    respetando unidades UTF-16 en lugar de cancelar el envío completo.
    """
    bloque = _bloque_noticia(noticia, numero, max_descripcion, hace_cuanto)
    if telegram_texto.longitud_visible_html(bloque) <= max_unidades:
        return bloque

    cabecera = _bloque_noticia(
        noticia,
        numero,
        max_descripcion,
        hace_cuanto,
        incluir_descripcion=False,
    )
    largo_cabecera = telegram_texto.longitud_visible_html(cabecera)
    # 1 unidad por el salto de línea entre la cabecera y la descripción.
    espacio_descripcion = max_unidades - largo_cabecera - 1
    if espacio_descripcion >= 20:
        descripcion = _recortar(
            noticia.get("descripcion") or "", max_descripcion
        )
        descripcion_recortada = _recortar_utf16(
            descripcion, espacio_descripcion
        )
        return _bloque_noticia(
            noticia,
            numero,
            max_descripcion,
            hace_cuanto,
            descripcion_texto=descripcion_recortada,
        )

    if largo_cabecera <= max_unidades:
        return cabecera

    # Caso extremo: ni el título solo cabe. Recortamos el título dejando sitio
    # al prefijo (número/estrella) y a la línea de fuente y tiempo.
    cabecera_vacia = _bloque_noticia(
        noticia,
        numero,
        max_descripcion,
        hace_cuanto,
        incluir_descripcion=False,
        titulo_texto="",
    )
    espacio_titulo = max_unidades - telegram_texto.longitud_visible_html(
        cabecera_vacia
    )
    titulo_original = str(noticia.get("titulo") or "(sin título)")
    titulo_recortado = _recortar_utf16(titulo_original, max(1, espacio_titulo))
    return _bloque_noticia(
        noticia,
        numero,
        max_descripcion,
        hace_cuanto,
        incluir_descripcion=False,
        titulo_texto=titulo_recortado,
    )


def _encabezado_categoria(categoria):
    """Devuelve el título de la categoría en negrita, con el texto escapado."""
    titulo = html.escape(categoria["titulo"], quote=False)
    return f"<b>{titulo}</b>"


def _mensaje_texto(categoria, noticias, texto):
    """Crea un mensaje de texto agrupado con sus noticias asociadas."""
    return {
        "tipo": "texto",
        "categoria": categoria["id"],
        "noticias": noticias,
        "texto": texto,
        "obligatoria": True,
    }


def _dividir_texto(categoria, noticias, max_descripcion, hace_cuanto):
    """Convierte noticias sin foto en uno o varios mensajes sin partirlas."""
    if not noticias:
        return []

    encabezado = _encabezado_categoria(categoria)
    # Reservamos espacio para " (indice/total)" y "\n\n" al calcular el tope
    # de cada noticia individual y al agrupar bloques.
    largo_encabezado = (
        telegram_texto.longitud_visible_html(encabezado) + MARGEN_PAGINACION + 2
    )
    max_bloque = max(1, LIMITE_TELEGRAM - largo_encabezado)

    bloques = [
        _bloque_noticia_seguro(
            noticia, numero, max_descripcion, hace_cuanto, max_bloque
        )
        for numero, noticia in enumerate(noticias, start=1)
    ]

    partes = []
    actual = []
    longitud = largo_encabezado

    for noticia, bloque in zip(noticias, bloques):
        extra = telegram_texto.longitud_visible_html(bloque)
        extra += 2 if actual else 0
        if actual and longitud + extra > LIMITE_MENSAJE:
            partes.append(actual)
            actual = [(noticia, bloque)]
            longitud = (
                largo_encabezado
                + telegram_texto.longitud_visible_html(bloque)
            )
        else:
            actual.append((noticia, bloque))
            longitud += extra

    if actual:
        partes.append(actual)

    mensajes = []
    total = len(partes)
    for indice, parte in enumerate(partes, start=1):
        if total == 1:
            cabecera = encabezado
        else:
            cabecera = f"{encabezado} ({indice}/{total})"

        texto = cabecera + "\n\n" + "\n\n".join(
            bloque for _, bloque in parte
        )
        mensajes.append(
            _mensaje_texto(
                categoria,
                [noticia for noticia, _ in parte],
                texto,
            )
        )

    return mensajes


def _mensaje_foto(categoria, noticia, imagen, caption, texto, obligatoria):
    """Crea un mensaje de foto con el texto completo para el fallback."""
    return {
        "tipo": "foto",
        "categoria": categoria["id"],
        "noticias": [noticia],
        "imagen": imagen,
        "caption": caption,
        "texto": texto,
        "obligatoria": obligatoria,
    }


def _mensaje_texto_individual(categoria, noticia, texto):
    """Crea el mensaje de texto completo de una noticia con foto."""
    return {
        "tipo": "texto_individual",
        "categoria": categoria["id"],
        "noticias": [noticia],
        "texto": texto,
        "obligatoria": True,
    }


def _mensajes_con_imagen(
    categoria,
    seleccionadas,
    max_descripcion,
    hace_cuanto,
):
    """Construye fotos y, si el caption no cabe, su texto completo aparte."""
    mensajes = []

    # El título de la categoría va en la primera línea de cada foto para que
    # en Telegram se vea dónde empieza cada categoría. Se cuenta dentro de los
    # límites, porque forma parte del texto visible.
    encabezado = _encabezado_categoria(categoria)
    largo_encabezado = telegram_texto.longitud_visible_html(encabezado) + 1
    max_bloque = max(1, LIMITE_TELEGRAM - largo_encabezado)

    for noticia, imagen in seleccionadas:
        caption_completo = encabezado + "\n" + _bloque_noticia_seguro(
            noticia, None, max_descripcion, hace_cuanto, max_bloque
        )
        caption_corto = encabezado + "\n" + _bloque_noticia(
            noticia,
            None,
            max_descripcion,
            hace_cuanto,
            incluir_descripcion=False,
        )

        if (
            telegram_texto.longitud_visible_html(caption_completo)
            <= LIMITE_CAPTION
        ):
            mensajes.append(
                _mensaje_foto(
                    categoria,
                    noticia,
                    imagen,
                    caption_completo,
                    caption_completo,
                    True,
                )
            )
            continue

        if (
            telegram_texto.longitud_visible_html(caption_corto)
            > LIMITE_CAPTION
        ):
            caption = ""
        else:
            caption = caption_corto

        # La foto es opcional: si falla, el texto completo sigue siendo
        # obligatorio y no se duplica el contenido.
        mensajes.append(
            _mensaje_foto(
                categoria,
                noticia,
                imagen,
                caption,
                caption_completo,
                False,
            )
        )
        mensajes.append(
            _mensaje_texto_individual(categoria, noticia, caption_completo)
        )

    return mensajes


def _mensajes_bloque_en_orden(
    categoria,
    elementos,
    max_descripcion,
    hace_cuanto,
):
    """Emite fotos y bloques de texto respetando el orden exacto de `elementos`.

    Cada elemento es (noticia, imagen_o_None). Se usa para las noticias
    marcadas con ⭐ cuando hay fotos normales detrás: así una noticia seguida
    sin imagen mantiene su prioridad delante de las demás.
    """
    mensajes = []
    texto_pendiente = []

    for noticia, imagen in elementos:
        if imagen:
            if texto_pendiente:
                mensajes.extend(
                    _dividir_texto(
                        categoria, texto_pendiente, max_descripcion, hace_cuanto
                    )
                )
                texto_pendiente = []
            mensajes.extend(
                _mensajes_con_imagen(
                    categoria, [(noticia, imagen)], max_descripcion, hace_cuanto
                )
            )
        else:
            texto_pendiente.append(noticia)

    if texto_pendiente:
        mensajes.extend(
            _dividir_texto(
                categoria, texto_pendiente, max_descripcion, hace_cuanto
            )
        )
    return mensajes


def _mensajes_categoria(
    categoria,
    max_descripcion,
    hace_cuanto,
    max_imagenes,
):
    """Convierte una categoría en mensajes de fotos y de texto.

    Las noticias marcadas con ⭐ (seguidos) conservan su prioridad delante de
    las normales aunque no traigan imagen, sin reducir el número total de fotos.
    """
    if max_imagenes is not None and (
        isinstance(max_imagenes, bool) or max_imagenes < 0
    ):
        raise ValueError("El número de imágenes no puede ser negativo.")

    # Asignamos fotos en orden de aparición (las ⭐ ya van primero), respetando
    # max_imagenes si está definido.
    asignadas = []
    fotos_usadas = 0
    for noticia in categoria["noticias"]:
        imagen = _imagen_segura(noticia.get("imagen"))
        if imagen and (max_imagenes is None or fotos_usadas < max_imagenes):
            asignadas.append((noticia, imagen))
            fotos_usadas += 1
        else:
            asignadas.append((noticia, None))

    destacadas = [par for par in asignadas if par[0].get("seguido")]
    normales = [par for par in asignadas if not par[0].get("seguido")]

    # Si hay noticias ⭐ sin foto y fotos normales detrás, emitimos primero el
    # bloque ⭐ en su orden exacto para que ninguna ⭐ quede enterrada al final.
    hay_destacada_sin_foto = any(imagen is None for _, imagen in destacadas)
    hay_foto_normal = any(imagen is not None for _, imagen in normales)

    if hay_destacada_sin_foto and hay_foto_normal:
        mensajes = _mensajes_bloque_en_orden(
            categoria, destacadas, max_descripcion, hace_cuanto
        )
        fotos_normales = [(n, img) for n, img in normales if img]
        texto_normal = [n for n, img in normales if not img]
        mensajes.extend(
            _mensajes_con_imagen(
                categoria, fotos_normales, max_descripcion, hace_cuanto
            )
        )
        mensajes.extend(
            _dividir_texto(
                categoria, texto_normal, max_descripcion, hace_cuanto
            )
        )
        return mensajes

    seleccionadas = [(n, img) for n, img in asignadas if img]
    restantes = [n for n, img in asignadas if not img]

    mensajes = _mensajes_con_imagen(
        categoria, seleccionadas, max_descripcion, hace_cuanto
    )
    mensajes.extend(
        _dividir_texto(categoria, restantes, max_descripcion, hace_cuanto)
    )
    return mensajes


def _mensaje_resumen(radar):
    """Construye el mensaje final con el resumen global."""
    resumen = radar["resumen"]
    lineas = [
        f"Fuentes consultadas: {resumen['fuentes_consultadas']}, "
        f"con error: {resumen['con_error']}."
    ]

    sin_novedades = [
        html.escape(categoria["titulo"], quote=False)
        for categoria in radar["categorias"]
        if not categoria["noticias"]
    ]
    if sin_novedades:
        lineas.append(
            "Categorías sin novedades: " + ", ".join(sin_novedades) + "."
        )
    else:
        lineas.append("Categorías sin novedades: ninguna.")

    return {
        "tipo": "resumen",
        "categoria": None,
        "noticias": [],
        "texto": "\n".join(lineas),
        "obligatoria": False,
    }


def formatear_radar(
    radar,
    max_descripcion,
    hace_cuanto,
    max_imagenes=None,
):
    """Devuelve una lista de mensajes para Telegram.

    `max_imagenes` es el máximo de fotos por categoría. None significa todas;
    0 desactiva las fotos. El resumen final lleva "categoria": None.
    """
    mensajes = []
    for categoria in radar["categorias"]:
        mensajes.extend(
            _mensajes_categoria(
                categoria,
                max_descripcion,
                hace_cuanto,
                max_imagenes,
            )
        )
    mensajes.append(_mensaje_resumen(radar))
    return mensajes
