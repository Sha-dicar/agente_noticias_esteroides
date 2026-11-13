"""Descarga de feeds RSS y normalización de sus entradas."""

import calendar
import gzip
import html
import ipaddress
import re
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

import feedparser


CABECERAS = {
    "User-Agent": "agente-noticias-personal/0.1 (uso personal, aprendizaje)"
}

# Umbral orientativo: no decide si una descripción es buena, solo si merece la
# pena comprobar otros campos del feed por si aportan contexto adicional.
UMBRAL_DESCRIPCION_CORTA = 160

# Para no añadir fragmentos sueltos ("Corto", "Leer", etc.) al fallback.
MINIMO_CARACTERES_FRAGMENTO = 20
MINIMO_PALABRAS_FRAGMENTO = 4

_RE_DIMENSION = re.compile(r"^\s*(\d+)")
_RE_ESPACIOS = re.compile(r"[ \t\f\v]+")

_ETIQUETAS_BLOQUE = {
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

_ETIQUETAS_IGNORADAS = {"script", "style"}


def descargar_feed(url):
    """Descarga y analiza un feed.

    Devuelve (feed, None) si hay entradas utilizables o (None, motivo) si
    falla la red, la descarga o el análisis. bozo=1 con entradas es válido.
    """
    try:
        peticion = urllib.request.Request(url, headers=CABECERAS)
        # Pasamos bytes a feedparser para usar nuestro timeout y cabecera.
        with urllib.request.urlopen(peticion, timeout=15) as respuesta:
            datos = respuesta.read()
    except urllib.error.HTTPError as error:
        return None, f"HTTP {error.code}: {error.reason}"
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            return None, "Timeout de 15 segundos."
        return None, f"Error de conexión: {error.reason}"
    except TimeoutError:
        return None, "Timeout de 15 segundos."
    except OSError as error:
        return None, f"Error de red: {error}"
    except Exception as error:
        return None, f"Error inesperado al descargar: {error}"

    # Algunos servidores envían gzip sin que lo hayamos pedido.
    if datos[:2] == b"\x1f\x8b":
        try:
            datos = gzip.decompress(datos)
        except Exception as error:
            return None, f"No se pudo descomprimir la respuesta gzip: {error}"

    try:
        feed = feedparser.parse(datos)
    except Exception as error:
        return None, f"Error inesperado al analizar: {error}"

    entradas = getattr(feed, "entries", []) or []
    if not entradas:
        if getattr(feed, "bozo", False):
            error = getattr(feed, "bozo_exception", None)
            detalle = " ".join(str(error).split()) if error else "sin detalle"
            return None, f"XML inválido sin entradas ({detalle})."
        return None, "el feed no contiene entradas utilizables."

    return feed, None


def fecha_utc(entrada):
    """Devuelve la fecha de la entrada como timestamp UTC, o None.

    feedparser entrega las fechas como struct_time en UTC, por eso usamos
    calendar.timegm. Si la entrada no trae una fecha válida, no inventamos nada.
    """
    for campo in ("published_parsed", "updated_parsed"):
        fecha = entrada.get(campo)
        if not fecha:
            continue
        try:
            return calendar.timegm(fecha)
        except (TypeError, ValueError, OverflowError):
            continue
    return None


def limpiar_texto(texto):
    """Convierte HTML en texto plano legible."""
    if not texto:
        return ""

    texto = html.unescape(texto)
    texto = re.sub(r"<!--.*?-->", " ", texto, flags=re.DOTALL)
    texto = re.sub(
        r"<(script|style)\b[^>]*>.*?</\1\s*>",
        " ",
        texto,
        flags=re.DOTALL | re.IGNORECASE,
    )
    texto = re.sub(r"<[^>]+>", " ", texto)
    texto = html.unescape(texto)
    texto = re.sub(r"<[^>]+>", " ", texto)
    texto = re.sub(r"[\u200b-\u200d\ufeff\u00ad]", "", texto)
    texto = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", texto)
    texto = re.sub(r"\s+([,.;:!?])", r"\1", texto)
    texto = re.sub(r"([(\[])\s+", r"\1", texto)
    texto = re.sub(r"\s+([)\]])", r"\1", texto)
    return " ".join(texto.split())


class _LectorTextoHTML(HTMLParser):
    """Convierte HTML en texto conservando párrafos y saltos simples."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.partes = []
        self._ignorar = 0

    def handle_starttag(self, etiqueta, atributos):
        etiqueta = etiqueta.lower()
        if etiqueta in _ETIQUETAS_IGNORADAS:
            self._ignorar += 1
            return
        if self._ignorar:
            return
        if etiqueta == "br":
            self.partes.append("\n")
        elif etiqueta in _ETIQUETAS_BLOQUE:
            self.partes.append("\n\n")

    def handle_startendtag(self, etiqueta, atributos):
        if self._ignorar:
            return
        etiqueta = etiqueta.lower()
        if etiqueta == "br":
            self.partes.append("\n")
        elif etiqueta in _ETIQUETAS_BLOQUE:
            self.partes.append("\n\n")

    def handle_endtag(self, etiqueta):
        etiqueta = etiqueta.lower()
        if etiqueta in _ETIQUETAS_IGNORADAS:
            if self._ignorar:
                self._ignorar -= 1
            return
        if self._ignorar:
            return
        if etiqueta in _ETIQUETAS_BLOQUE:
            self.partes.append("\n\n")

    def handle_data(self, datos):
        if not self._ignorar and datos:
            self.partes.append(datos)


def _normalizar_parrafos(texto):
    """Colapsa espacios y conserva como máximo una línea en blanco."""
    if not texto:
        return ""

    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    texto = texto.replace("\xa0", " ")
    texto = re.sub(r"[\u200b-\u200d\ufeff\u00ad]", "", texto)
    texto = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", texto)

    lineas = [
        _RE_ESPACIOS.sub(" ", linea).strip()
        for linea in texto.split("\n")
    ]

    salida = []
    for linea in lineas:
        if linea:
            salida.append(linea)
        elif salida and salida[-1] != "":
            salida.append("")

    while salida and salida[-1] == "":
        salida.pop()

    return "\n".join(salida).strip()


def limpiar_texto_con_parrafos(texto):
    """Convierte HTML en texto plano conservando párrafos útiles.

    Las entidades se decodifican una sola vez. Los símbolos < y > que llegan
    escapados se conservan como texto y no se vuelven a interpretar como
    etiquetas HTML.
    """
    if not isinstance(texto, str) or not texto.strip():
        return ""

    lector = _LectorTextoHTML()
    try:
        lector.feed(texto)
        lector.close()
    except Exception:
        # Un HTML mal formado no debe impedir conservar el texto ya leído.
        pass

    return _normalizar_parrafos("".join(lector.partes))


def _esta_contenido(texto, otro):
    """Comprueba si `texto` aparece completo y con límites de palabra en `otro`.

    Así no se descarta un candidato por aparecer dentro de otra palabra, como
    "Hola" dentro de "Alhola".
    """
    if texto == otro:
        return True

    patron = r"(?<!\w)" + re.escape(texto) + r"(?!\w)"
    return re.search(patron, otro) is not None


def _candidatos_descripcion(entrada, limpiar):
    """Devuelve los textos limpios de summary, description y content."""
    candidatos = []
    for campo in ("summary", "description"):
        valor = entrada.get(campo)
        if isinstance(valor, str) and valor.strip():
            candidatos.append(valor)

    for elemento in _como_lista(entrada.get("content")):
        if not isinstance(elemento, dict):
            continue
        valor = elemento.get("value")
        if isinstance(valor, str) and valor.strip():
            candidatos.append(valor)

    limpios = []
    for bruto in candidatos:
        texto = limpiar(bruto)
        if texto and texto not in limpios:
            limpios.append(texto)
    return limpios


def _candidatos_utiles(limpios):
    """Quita candidatos contenidos dentro de otro candidato más largo."""
    # Solo descartamos cuando el texto completo está incluido en otro. No se
    # usan comparaciones difusas ni se modifican mayúsculas para comparar.
    return [
        texto
        for texto in limpios
        if not any(
            texto != otro and _esta_contenido(texto, otro)
            for otro in limpios
        )
    ]


def descripcion_mas_larga(entrada, limpiar):
    """Elige la descripción limpia más informativa entre los candidatos.

    Se revisan summary, description y todos los valores de content. Después
    de limpiar, se eliminan duplicados exactos y candidatos contenidos por
    otro más largo. No se concatenan campos distintos.
    """
    utiles = _candidatos_utiles(_candidatos_descripcion(entrada, limpiar))
    return max(utiles, key=len, default="")


def _quitar_titulo_simple(texto, titulo):
    """Quita un título repetido al principio, sin tocar el resto del texto.

    Es una comprobación sencilla para el fallback. La limpieza definitiva de
    la noticia sigue haciéndose en noticias.limpiar_descripcion_noticia().
    """
    if not titulo:
        return texto

    texto_plano = " ".join(texto.split())
    titulo_plano = " ".join(titulo.split())
    if not texto_plano or not titulo_plano:
        return texto
    if not texto_plano.casefold().startswith(titulo_plano.casefold()):
        return texto

    resto = texto_plano[len(titulo_plano):]
    if resto and resto[0] not in " \t\r\n-—:.,;|":
        return texto
    return resto.lstrip(" \t\r\n-—:.,;|")


def _fragmentos(texto):
    """Separa un texto en frases para no repetir fragmentos completos."""
    fragmentos = []
    for parrafo in re.split(r"\n\s*\n", texto):
        for frase in re.split(r"(?<=[.!?…])\s+", parrafo):
            frase = frase.strip()
            if frase:
                fragmentos.append(frase)
    return fragmentos


def _texto_ya_presente(texto, partes):
    """Comprueba si una frase ya está en el texto que llevamos."""
    texto_cmp = texto.casefold()
    for parte in partes:
        parte_cmp = parte.casefold()
        if _esta_contenido(texto_cmp, parte_cmp):
            return True
        if _esta_contenido(parte_cmp, texto_cmp):
            return True
    return False


def _fragmento_aporta(fragmento):
    """Evita añadir palabras sueltas o fragmentos sin contexto."""
    return (
        len(fragmento) >= MINIMO_CARACTERES_FRAGMENTO
        and len(fragmento.split()) >= MINIMO_PALABRAS_FRAGMENTO
    )


def _combinar_descripcion(candidatos, titulo):
    """Combina fragmentos nuevos de candidatos cortos, sin repetir texto."""
    if not candidatos:
        return ""

    seleccionada = max(candidatos, key=len)
    principal = _quitar_titulo_simple(seleccionada, titulo)
    partes = [principal] if principal else []

    for candidato in candidatos:
        if candidato == seleccionada:
            continue

        texto = _quitar_titulo_simple(candidato, titulo)
        if not texto:
            continue

        nuevos = []
        for fragmento in _fragmentos(texto):
            if not _fragmento_aporta(fragmento):
                continue
            if _texto_ya_presente(fragmento, partes + nuevos):
                continue
            nuevos.append(fragmento)

        if nuevos:
            partes.append(" ".join(nuevos))

    return "\n\n".join(partes)


def descripcion_para_noticia(entrada, limpiar, titulo=""):
    """Elige la descripción y la amplía solo si es corta y hay texto nuevo.

    Las descripciones que ya alcanzan el umbral se devuelven exactamente como
    están. Por debajo del umbral se intenta añadir información complementaria
    de summary, description o content. No se usan media_text ni metadatos.
    """
    utiles = _candidatos_utiles(_candidatos_descripcion(entrada, limpiar))
    if not utiles:
        return ""

    seleccionada = max(utiles, key=len)
    if len(seleccionada) >= UMBRAL_DESCRIPCION_CORTA:
        return seleccionada

    return _combinar_descripcion(utiles, titulo)


def _como_lista(valor):
    """Normaliza un campo de feedparser a una lista."""
    if isinstance(valor, list):
        return valor
    if isinstance(valor, dict):
        return [valor]
    return []


def _es_elemento_imagen(elemento):
    """Indica si un elemento multimedia declara explícitamente una imagen."""
    if not isinstance(elemento, dict):
        return False

    tipo = str(elemento.get("type") or "").strip().lower()
    return tipo.startswith("image/")


def _url_imagen_valida(url):
    """Acepta solo URLs HTTPS absolutas con un dominio identificable.

    No se comprueba si la URL existe: no se hace ninguna petición de red.
    """
    if not isinstance(url, str):
        return False

    url = url.strip()
    if not url or "\\" in url:
        return False

    # Los espacios y caracteres de control sin codificar indican una URL rota.
    if any(
        caracter.isspace() or ord(caracter) < 32 or ord(caracter) == 127
        for caracter in url
    ):
        return False

    try:
        partes = urllib.parse.urlsplit(url)
        _ = partes.port  # Fuerza la validación del puerto si está presente.
    except ValueError:
        return False

    if partes.scheme.lower() != "https":
        return False

    host = partes.hostname
    if not host:
        return False

    host = host.lower().rstrip(".")
    if not host or "." not in host:
        return False
    if host == "localhost" or host.endswith(".localhost"):
        return False

    try:
        ipaddress.ip_address(host)
    except ValueError:
        return True
    return False


def _dimension_pequena(valor):
    """Indica si width o height es un número menor o igual que 2."""
    if valor is None:
        return False

    coincidencia = _RE_DIMENSION.match(str(valor))
    if not coincidencia:
        return False
    return int(coincidencia.group(1)) <= 2


class _LectorImagenesHTML(HTMLParser):
    """Recoge únicamente el atributo src de las etiquetas img."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.urls = []

    def handle_starttag(self, etiqueta, atributos):
        self._procesar(etiqueta, atributos)

    def handle_startendtag(self, etiqueta, atributos):
        self._procesar(etiqueta, atributos)

    def _procesar(self, etiqueta, atributos):
        if etiqueta.lower() != "img":
            return

        datos = dict(atributos)
        if _dimension_pequena(datos.get("width")) or _dimension_pequena(
            datos.get("height")
        ):
            return

        url = datos.get("src")
        if _url_imagen_valida(url):
            self.urls.append(url.strip())


def _imagenes_html(texto):
    """Devuelve las imágenes válidas de un bloque HTML."""
    if not isinstance(texto, str) or not texto.strip():
        return []

    lector = _LectorImagenesHTML()
    try:
        lector.feed(texto)
        lector.close()
    except Exception:
        # Un HTML mal formado no debe interrumpir el resto de la noticia.
        pass
    return lector.urls


def _bloques_html(entrada):
    """Devuelve los textos HTML donde pueden aparecer etiquetas img."""
    bloques = []
    for campo in ("description", "summary"):
        valor = entrada.get(campo)
        if isinstance(valor, str) and valor.strip():
            bloques.append(valor)

    for elemento in _como_lista(entrada.get("content")):
        if not isinstance(elemento, dict):
            continue
        valor = elemento.get("value")
        if isinstance(valor, str) and valor.strip():
            bloques.append(valor)

    return bloques


def extraer_imagenes(entrada):
    """Devuelve las URLs de imagen únicas, en orden de prioridad.

    Primero se usan los campos multimedia del feed y después las etiquetas
    img del HTML. Dentro de cada grupo se conserva el orden de aparición.
    """
    urls = []
    vistas = set()

    if not isinstance(entrada, dict):
        return urls

    def agregar(url):
        if not _url_imagen_valida(url):
            return
        limpia = url.strip()
        if limpia in vistas:
            return
        vistas.add(limpia)
        urls.append(limpia)

    for elemento in _como_lista(entrada.get("media_thumbnail")):
        if isinstance(elemento, dict):
            agregar(elemento.get("url") or elemento.get("href"))

    for elemento in _como_lista(entrada.get("media_content")):
        if _es_elemento_imagen(elemento):
            agregar(elemento.get("url") or elemento.get("href"))

    for elemento in _como_lista(entrada.get("enclosures")):
        if _es_elemento_imagen(elemento):
            agregar(elemento.get("href") or elemento.get("url"))

    for bloque in _bloques_html(entrada):
        for url in _imagenes_html(bloque):
            agregar(url)

    return urls


def normalizar_entrada(entrada, fuente, categoria, tipo, idioma, limpiar):
    """Convierte una entrada de feedparser en una noticia normalizada.

    Guardamos también las fechas crudas de feedparser para poder reutilizar
    filtrar_por_antigüedad() de noticias.py sin modificarla.
    """
    imagenes = extraer_imagenes(entrada)
    titulo = (
        " ".join(html.unescape(entrada.get("title") or "").split())
        or "(sin título)"
    )
    return {
        "titulo": titulo,
        "enlace": entrada.get("link") or "(sin enlace)",
        "fuente": fuente,
        "categoria": categoria,
        "fecha": fecha_utc(entrada),
        "descripcion": descripcion_para_noticia(
            entrada, limpiar, titulo
        ),
        "imagen": imagenes[0] if imagenes else None,
        "tipo": tipo,
        "idioma": idioma,
        "published_parsed": entrada.get("published_parsed"),
        "updated_parsed": entrada.get("updated_parsed"),
    }


def clave_enlace(url):
    """Clave de un enlace: minúsculas en esquema/host, sin fragmento,
    sin barra final ni parámetros de seguimiento."""
    partes = urllib.parse.urlsplit(url)
    parametros = urllib.parse.parse_qsl(partes.query, keep_blank_values=True)

    limpios = []
    for nombre, valor in parametros:
        nombre_min = nombre.lower()
        if nombre_min.startswith("utm_"):
            continue
        if nombre_min in ("at_medium", "at_campaign"):
            continue
        limpios.append((nombre, valor))

    return urllib.parse.urlunsplit(
        (
            partes.scheme.lower(),
            partes.netloc.lower(),
            partes.path.rstrip("/"),
            urllib.parse.urlencode(limpios),
            "",
        )
    )


def clave_titulo(titulo):
    """Clave de un título: minúsculas y espacios colapsados."""
    return " ".join(titulo.lower().split())
