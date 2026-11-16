"""Formato de mensajes HTML para Telegram a partir del radar.

Este módulo es puro: no imprime, no usa red, no lee archivos ni credenciales.
La función `hace_cuanto` se recibe como parámetro para reutilizar la lógica de
noticias.py sin duplicarla ni crear imports circulares.
"""

import html
import ipaddress
import re
import urllib.parse

import telegram_texto


LIMITE_MENSAJE = telegram_texto.LIMITE_AGRUPACION
LIMITE_TELEGRAM = telegram_texto.LIMITE_TEXTO
LIMITE_CAPTION = telegram_texto.LIMITE_CAPTION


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
    """Devuelve la URL de imagen si es HTTPS válida; si no, devuelve None."""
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

    if partes.scheme.lower() != "https":
        return None

    host = partes.hostname
    if not host:
        return None

    host = host.lower().rstrip(".")
    if not host or "." not in host:
        return None
    if host == "localhost" or host.endswith(".localhost"):
        return None

    try:
        ipaddress.ip_address(host)
    except ValueError:
        return url
    return None


def _cabecera_noticia(noticia, numero, hace_cuanto):
    """Devuelve el título enlazado y la línea de fuente y tiempo."""
    titulo = html.escape(
        str(noticia.get("titulo") or "(sin título)"), quote=False
    )
    enlace = _enlace_seguro(noticia.get("enlace"))
    if enlace:
        titulo = f'<a href="{html.escape(enlace, quote=True)}">{titulo}</a>'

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
):
    """Construye el bloque HTML de una noticia, con todo el texto escapado."""
    titulo, detalles = _cabecera_noticia(noticia, numero, hace_cuanto)

    lineas = [titulo]
    if detalles:
        lineas.append(f"<i>{detalles}</i>")

    if incluir_descripcion:
        descripcion = _recortar(
            noticia.get("descripcion") or "", max_descripcion
        )
        if descripcion:
            lineas.append(html.escape(descripcion, quote=False))

    return "\n".join(lineas)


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

    bloques = [
        _bloque_noticia(noticia, numero, max_descripcion, hace_cuanto)
        for numero, noticia in enumerate(noticias, start=1)
    ]

    partes = []
    actual = []
    longitud = telegram_texto.longitud_visible_html(encabezado) + 2

    for noticia, bloque in zip(noticias, bloques):
        extra = telegram_texto.longitud_visible_html(bloque)
        extra += 2 if actual else 0
        if actual and longitud + extra > LIMITE_MENSAJE:
            partes.append(actual)
            actual = [(noticia, bloque)]
            longitud = (
                telegram_texto.longitud_visible_html(encabezado)
                + 2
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
        if telegram_texto.longitud_visible_html(texto) > LIMITE_TELEGRAM:
            raise ValueError(
                "Una noticia de la categoría supera el límite de Telegram."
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

    for noticia, imagen in seleccionadas:
        caption_completo = encabezado + "\n" + _bloque_noticia(
            noticia, None, max_descripcion, hace_cuanto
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

        if telegram_texto.longitud_visible_html(
            caption_completo
        ) > LIMITE_TELEGRAM:
            raise ValueError(
                "Una noticia con foto supera el límite de Telegram."
            )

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


def _mensajes_categoria(
    categoria,
    max_descripcion,
    hace_cuanto,
    max_imagenes,
):
    """Convierte una categoría en mensajes de fotos y de texto."""
    if max_imagenes is not None and (
        isinstance(max_imagenes, bool) or max_imagenes < 0
    ):
        raise ValueError("El número de imágenes no puede ser negativo.")

    seleccionadas = []
    restantes = []

    for noticia in categoria["noticias"]:
        imagen = _imagen_segura(noticia.get("imagen"))
        if imagen and (
            max_imagenes is None or len(seleccionadas) < max_imagenes
        ):
            seleccionadas.append((noticia, imagen))
        else:
            restantes.append(noticia)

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
