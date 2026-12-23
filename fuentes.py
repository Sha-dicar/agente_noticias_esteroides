"""Descarga de feeds RSS y normalización de sus entradas."""

import calendar
import html
import ipaddress
import re
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import zlib
from html.parser import HTMLParser

import feedparser


CABECERAS = {
    "User-Agent": "agente-noticias-personal/0.1 (uso personal, aprendizaje)"
}

# Tope de lectura de un feed (y de lo que resulte al descomprimirlo).
LIMITE_BYTES_FEED = 5 * 1024 * 1024
_LIMITE_TEXTO = f"{LIMITE_BYTES_FEED // (1024 * 1024)} MB"

# Umbral orientativo: no decide si una descripción es buena, solo si merece la
# pena comprobar otros campos del feed por si aportan contexto adicional.
UMBRAL_DESCRIPCION_CORTA = 160

# Para no añadir fragmentos sueltos ("Corto", "Leer", etc.) al fallback.
MINIMO_CARACTERES_FRAGMENTO = 20
MINIMO_PALABRAS_FRAGMENTO = 4

_RE_DIMENSION = re.compile(r"^\s*(\d+)")
RE_ESPACIOS = re.compile(r"[ \t\f\v]+")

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


def _texto_limite(limite_bytes):
    """Formatea un límite de bytes de forma legible (ej. '5 MB' o '3 MB')."""
    if limite_bytes > 0 and limite_bytes % (1024 * 1024) == 0:
        return f"{limite_bytes // (1024 * 1024)} MB"
    return f"{limite_bytes} bytes"


def _cabecera_respuesta(respuesta, nombre):
    """Lee una cabecera HTTP de la respuesta si existe, o devuelve None."""
    headers = getattr(respuesta, "headers", None)
    if headers is None or not hasattr(headers, "get"):
        return None
    valor = headers.get(nombre)
    if isinstance(valor, str) and valor.strip():
        return valor.strip()
    return None


def _descargar_http(url, limite_bytes=LIMITE_BYTES_FEED, cabeceras_extra=None):
    """Descarga una URL con soporte opcional de cabeceras condicionales.

    Devuelve (datos, codigo_http, motivo, meta), donde `meta` contiene
    `sin_cambios` (True ante HTTP 304), `etag` y `last_modified`.
    """
    limite = LIMITE_BYTES_FEED if limite_bytes is None else limite_bytes
    limite_texto = _texto_limite(limite)
    cabeceras = dict(CABECERAS)
    if cabeceras_extra:
        cabeceras.update(cabeceras_extra)

    codigo = None
    meta = {"sin_cambios": False, "etag": None, "last_modified": None}
    try:
        peticion = urllib.request.Request(url, headers=cabeceras)
        # Pasamos bytes a feedparser para usar nuestro timeout y cabecera.
        with urllib.request.urlopen(peticion, timeout=15) as respuesta:
            codigo = getattr(respuesta, "status", None)
            meta["etag"] = _cabecera_respuesta(respuesta, "ETag")
            meta["last_modified"] = _cabecera_respuesta(
                respuesta, "Last-Modified"
            )
            # Se lee un byte de más para saber si se supera el límite sin
            # traer a memoria el resto de la respuesta.
            datos = respuesta.read(limite + 1)
            # Bytes anunciados (Content-Length) que no han llegado: read() no
            # avisa si la conexión se corta a medias.
            pendientes = getattr(respuesta, "length", None)
    except urllib.error.HTTPError as error:
        if error.code == 304 and cabeceras_extra:
            meta["sin_cambios"] = True
            meta["etag"] = _cabecera_respuesta(error, "ETag")
            meta["last_modified"] = _cabecera_respuesta(
                error, "Last-Modified"
            )
            return None, 304, None, meta
        return None, error.code, f"HTTP {error.code}: {error.reason}", meta
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            return None, codigo, "Timeout de 15 segundos.", meta
        return None, codigo, f"Error de conexión: {error.reason}", meta
    except TimeoutError:
        return None, codigo, "Timeout de 15 segundos.", meta
    except OSError as error:
        return None, codigo, f"Error de red: {error}", meta
    except Exception as error:
        return None, codigo, f"Error inesperado al descargar: {error}", meta

    if len(datos) > limite:
        return None, codigo, f"La respuesta supera el límite de {limite_texto}.", meta

    if isinstance(pendientes, int) and pendientes > 0:
        return None, codigo, "Descarga incompleta: la conexión se cortó.", meta

    # Algunos servidores envían gzip sin que lo hayamos pedido.
    if datos[:2] == b"\x1f\x8b":
        try:
            # Se limita también lo descomprimido: un archivo pequeño podría
            # expandirse a cientos de MB.
            descompresor = zlib.decompressobj(wbits=31)
            descomprimidos = descompresor.decompress(datos, limite + 1)
            if len(descomprimidos) > limite:
                return None, codigo, (
                    "La respuesta descomprimida supera el límite de "
                    f"{limite_texto}."
                ), meta
            if not descompresor.eof:
                raise EOFError("el archivo gzip está incompleto")
            datos = descomprimidos
        except Exception as error:
            return None, codigo, (
                f"No se pudo descomprimir la respuesta gzip: {error}"
            ), meta

    return datos, codigo, None, meta


def descargar_datos(url, limite_bytes=LIMITE_BYTES_FEED):
    """Descarga una URL y devuelve sus bytes ya descomprimidos.

    Devuelve (datos, codigo_http, motivo): `motivo` es None si todo fue bien,
    y entonces `datos` son los bytes. La usan el radar (descargar_feed),
    comprobar_feeds.py y resultados.py, para compartir timeout, User-Agent,
    límite de tamaño y descompresión gzip acotada.
    """
    datos, codigo, motivo, _meta = _descargar_http(url, limite_bytes=limite_bytes)
    return datos, codigo, motivo


# Una o varias entidades numéricas seguidas: &#55357;&#56832; o &#xD83D;&#xDE00;
_RE_ENTIDADES_NUMERICAS = re.compile(rb"(?:&#(?:[xX][0-9a-fA-F]{1,6}|[0-9]{1,7});)+")


def _reparar_emojis_partidos(datos):
    """Une los emojis escritos como dos medias entidades (surrogates).

    Es un fallo de algunos generadores de RSS. No son caracteres válidos y
    feedparser lanza una excepción que dejaría la fuente entera sin noticias.
    """
    def reparar(coincidencia):
        codigos = [
            int(e[1:], 16) if e[:1] in b"xX" else int(e)
            for e in re.findall(rb"&#([xX]?[0-9a-fA-F]+);", coincidencia.group(0))
        ]
        if not any(0xD800 <= codigo <= 0xDFFF for codigo in codigos):
            return coincidencia.group(0)  # lo normal: no se toca nada
        if any(codigo > 0x10FFFF for codigo in codigos):
            return b"&#65533;"
        texto = "".join(map(chr, codigos)).encode("utf-16-le", "surrogatepass")
        # Las parejas se unen; una mitad suelta queda como "carácter ilegible".
        texto = texto.decode("utf-16-le", "replace")
        return "".join(f"&#{ord(letra)};" for letra in texto).encode("ascii")

    return _RE_ENTIDADES_NUMERICAS.sub(reparar, datos)


def _analizar_feed_bytes(datos):
    """Analiza bytes descargados con feedparser aplicando la regla de bozo."""
    try:
        feed = feedparser.parse(_reparar_emojis_partidos(datos))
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


def descargar_feed(url):
    """Descarga y analiza un feed.

    Devuelve (feed, None) si hay entradas utilizables o (None, motivo) si
    falla la red, la descarga o el análisis. bozo=1 con entradas es válido.
    """
    datos, _, motivo = descargar_datos(url)
    if motivo:
        return None, motivo
    return _analizar_feed_bytes(datos)


def descargar_feed_condicional(url, etag=None, last_modified=None):
    """Descarga y analiza un feed usando ETag / Last-Modified si se pasan.

    Devuelve (feed, motivo, meta). Ante HTTP 304 Not Modified devuelve
    (None, None, {"sin_cambios": True, ...}) sin descargar ni parsear el XML.
    """
    extras = {}
    if etag:
        extras["If-None-Match"] = etag
    if last_modified:
        extras["If-Modified-Since"] = last_modified

    datos, _, motivo, meta = _descargar_http(url, cabeceras_extra=extras or None)
    if meta["sin_cambios"]:
        return None, None, meta
    if motivo:
        return None, motivo, meta
    feed, motivo_parse = _analizar_feed_bytes(datos)
    return feed, motivo_parse, meta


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
    # El punto solo se pega a lo anterior si no empieza un nombre (".NET").
    texto = re.sub(r"\s+([,;:!?]|\.(?!\w))", r"\1", texto)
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
        if etiqueta in ETIQUETAS_IGNORADAS:
            self._ignorar += 1
            return
        if self._ignorar:
            return
        if etiqueta == "br":
            self.partes.append("\n")
        elif etiqueta in ETIQUETAS_BLOQUE:
            self.partes.append("\n\n")

    def handle_startendtag(self, etiqueta, atributos):
        if self._ignorar:
            return
        etiqueta = etiqueta.lower()
        if etiqueta == "br":
            self.partes.append("\n")
        elif etiqueta in ETIQUETAS_BLOQUE:
            self.partes.append("\n\n")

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


def _normalizar_parrafos(texto):
    """Colapsa espacios y conserva como máximo una línea en blanco."""
    if not texto:
        return ""

    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    texto = texto.replace("\xa0", " ")
    texto = re.sub(r"[\u200b-\u200d\ufeff\u00ad]", "", texto)
    texto = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", texto)

    lineas = [
        RE_ESPACIOS.sub(" ", linea).strip()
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


# Entidad HTML que ha sobrevivido a la primera decodificación, por ejemplo
# "&nbsp;" que llegó como "&amp;nbsp;".
_RE_ENTIDAD_RESIDUAL = re.compile(
    r"&(#\d+|#[xX][0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]*);"
)

# Estas tres no se decodifican en la segunda pasada: "&lt;" y "&gt;" deben
# seguir siendo texto (no etiquetas) y "&amp;" evita crear entidades nuevas.
_ENTIDADES_CONSERVADAS = {"lt", "gt", "amp"}


def _decodificar_entidad_residual(coincidencia):
    """Decodifica una entidad residual salvo lt, gt y amp."""
    if coincidencia.group(1) in _ENTIDADES_CONSERVADAS:
        return coincidencia.group(0)
    return html.unescape(coincidencia.group(0))


def limpiar_texto_con_parrafos(texto):
    """Convierte HTML en texto plano conservando párrafos útiles.

    Las entidades se decodifican en el análisis y, como algunos feeds (por
    ejemplo Marca) las escapan dos veces, en una segunda pasada se decodifican
    las que quedan en texto literal (como "&nbsp;"). Esa segunda pasada es
    única y no toca "&lt;", "&gt;" ni "&amp;": los símbolos < y > que llegan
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

    texto_plano = _RE_ENTIDAD_RESIDUAL.sub(
        _decodificar_entidad_residual, "".join(lector.partes)
    )
    return _normalizar_parrafos(texto_plano)


def _esta_contenido(texto, otro):
    """Comprueba si `texto` aparece completo y con límites de palabra en `otro`.

    Así no se descarta un candidato por aparecer dentro de otra palabra, como
    "Hola" dentro de "Alhola".
    """
    if texto == otro:
        return True

    # Se busca a mano y no con una expresión regular: compilar una con el
    # texto entero de un artículo costaba más que descargar todos los feeds.
    inicio = otro.find(texto)
    while inicio != -1:
        fin = inicio + len(texto)
        if not (inicio > 0 and _es_de_palabra(otro[inicio - 1])) and not (
            fin < len(otro) and _es_de_palabra(otro[fin])
        ):
            return True
        inicio = otro.find(texto, inicio + 1)
    return False


def _es_de_palabra(caracter):
    """Lo mismo que \\w: letra, número o guion bajo."""
    return caracter.isalnum() or caracter == "_"


def _candidatos_descripcion(entrada, limpiar):
    """Devuelve los textos limpios de summary, description y content."""
    candidatos = []
    for campo in ("summary", "description"):
        valor = entrada.get(campo)
        if isinstance(valor, str) and valor.strip():
            candidatos.append(valor)

    candidatos.extend(valores_contenido(entrada))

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
    if re.match(r"\.\d", resto):  # "GPT-5" no está repetido en "GPT-5.5"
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


def como_lista(valor):
    """Normaliza un campo de feedparser a una lista."""
    if isinstance(valor, list):
        return valor
    if isinstance(valor, dict):
        return [valor]
    return []


def es_elemento_imagen(elemento):
    """Indica si un elemento multimedia declara explícitamente una imagen."""
    if not isinstance(elemento, dict):
        return False

    tipo = str(elemento.get("type") or "").strip().lower()
    return tipo.startswith("image/")


def url_imagen_valida(url):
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


def dimension_pequena(valor):
    """Indica si width o height es un número menor o igual que 2."""
    if valor is None:
        return False

    coincidencia = _RE_DIMENSION.match(str(valor))
    if not coincidencia:
        return False
    return int(coincidencia.group(1)) <= 2


class _LectorImagenesHTML(HTMLParser):
    """Recoge las etiquetas img de un HTML y clasifica cada una.

    Las imágenes aceptadas van a `urls`; el resto se cuenta según el motivo
    del descarte, para que el diagnóstico use exactamente las mismas reglas
    que el radar.
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.urls = []
        self.descartadas_tamano = 0
        self.descartadas_url = 0
        self.descartadas_miniatura = 0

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

        url = datos.get("src")
        if not url_imagen_valida(url):
            self.descartadas_url += 1
            return

        url = url.strip()
        if _url_con_ancho_pequeno(url):
            self.descartadas_miniatura += 1
            return

        self.urls.append(url)


def _resultado_html_vacio():
    return {
        "aceptadas": [],
        "descartadas_tamano": 0,
        "descartadas_url": 0,
        "descartadas_miniatura": 0,
    }


def analizar_imagenes_html(texto):
    """Analiza las imágenes de un bloque de HTML.

    Devuelve las URLs aceptadas y cuántas se descartaron por tamaño
    (width/height), por URL inválida y por miniatura declarada en la URL.
    """
    resultado = _resultado_html_vacio()
    if not isinstance(texto, str) or not texto.strip():
        return resultado

    lector = _LectorImagenesHTML()
    try:
        lector.feed(texto)
        lector.close()
    except Exception:
        # Un HTML mal formado no debe interrumpir el resto de la noticia.
        pass

    resultado["aceptadas"] = lector.urls
    resultado["descartadas_tamano"] = lector.descartadas_tamano
    resultado["descartadas_url"] = lector.descartadas_url
    resultado["descartadas_miniatura"] = lector.descartadas_miniatura
    return resultado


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


def bloques_html(entrada):
    """Devuelve los textos HTML donde pueden aparecer etiquetas img."""
    bloques = []
    for campo in ("description", "summary"):
        valor = entrada.get(campo)
        if isinstance(valor, str) and valor.strip():
            bloques.append(valor)

    bloques.extend(valores_contenido(entrada))
    return bloques


def analizar_imagenes_bloques(entrada):
    """Analiza las imágenes HTML de una entrada, bloque a bloque."""
    resultado = _resultado_html_vacio()
    for bloque in bloques_html(entrada):
        parcial = analizar_imagenes_html(bloque)
        resultado["aceptadas"].extend(parcial["aceptadas"])
        for clave in (
            "descartadas_tamano",
            "descartadas_url",
            "descartadas_miniatura",
        ):
            resultado[clave] += parcial[clave]
    return resultado


def analizar_imagenes_campos(entrada):
    """Clasifica las imágenes de los campos multimedia del feed.

    Devuelve las URLs aceptadas de cada campo (sin quitar repetidas entre
    campos) y cuántas se descartaron por URL inválida o por miniatura.
    """
    resultado = {
        "media_thumbnail": [],
        "media_content": [],
        "enclosures": [],
        "urls_invalidas": 0,
        "miniaturas": 0,
    }

    def clasificar(campo, url):
        if not url_imagen_valida(url):
            resultado["urls_invalidas"] += 1
            return
        limpia = url.strip()
        if _url_con_ancho_pequeno(limpia):
            resultado["miniaturas"] += 1
            return
        resultado[campo].append(limpia)

    for elemento in como_lista(entrada.get("media_thumbnail")):
        if isinstance(elemento, dict):
            clasificar(
                "media_thumbnail", elemento.get("url") or elemento.get("href")
            )

    for elemento in como_lista(entrada.get("media_content")):
        if es_elemento_imagen(elemento):
            clasificar(
                "media_content", elemento.get("url") or elemento.get("href")
            )

    for elemento in como_lista(entrada.get("enclosures")):
        if es_elemento_imagen(elemento):
            clasificar(
                "enclosures", elemento.get("href") or elemento.get("url")
            )

    return resultado


# Una foto de menos de este ancho se ve mal en Telegram, así que no se usa.
ANCHO_MINIMO_FOTO = 400

# BBC indica el ancho en un segmento de la ruta: /standard/240/ o /ws/240/.
_RE_ANCHO_SEGMENTO = re.compile(r"/(?:standard|ws)/(\d+)/")

# WordPress cambia los emojis del texto por imágenes diminutas de esta carpeta
# (s.w.org/images/core/emoji/17.0.2/72x72/1f605.png): no son la foto de nada.
_CARPETA_EMOJIS_WORDPRESS = "/images/core/emoji/"

# Marca (_150x0.jpg) y WordPress, como NBAmaniacs (-300x169.jpg), indican las
# dimensiones al final del nombre del archivo; el primer número es el ancho.
_RE_ANCHO_SUFIJO = re.compile(
    r"[-_](\d+)x\d+\.(?:jpe?g|png|webp|gif)$", re.IGNORECASE
)


# Parámetros de la consulta que declaran el ancho como un entero (con o sin
# "px"): GitHub y Gravatar usan ?s=60, otros sitios ?w=300 o ?width=300.
_PARAMETROS_ANCHO = frozenset({"s", "size", "w", "width", "maxwidth"})

# Parámetros que declaran ancho y alto, como ?resize=395%2C112 (Jetpack, i0.wp.com)
# o ?fit=395,112; el primer número es el ancho.
_PARAMETROS_ANCHO_Y_ALTO = frozenset({"resize", "fit"})

_RE_ANCHO_ENTERO = re.compile(r"(\d+)(?:px)?", re.IGNORECASE)
_RE_ANCHO_Y_ALTO = re.compile(r"(\d+)[,x]\d+", re.IGNORECASE)


def _anchos_de_la_consulta(consulta):
    """Devuelve los anchos (> 0) que declaran los parámetros de la consulta.

    Los valores que no son un tamaño en píxeles (porcentajes, firmas, texto,
    vacíos) se ignoran: ante la duda no se rechaza nada.
    """
    anchos = []
    for nombre, valor in urllib.parse.parse_qsl(consulta):
        nombre = nombre.strip().lower()
        valor = valor.strip()

        if nombre in _PARAMETROS_ANCHO:
            coincidencia = _RE_ANCHO_ENTERO.fullmatch(valor)
        elif nombre in _PARAMETROS_ANCHO_Y_ALTO:
            coincidencia = _RE_ANCHO_Y_ALTO.fullmatch(valor)
        else:
            continue

        if coincidencia and int(coincidencia.group(1)) > 0:
            anchos.append(int(coincidencia.group(1)))
    return anchos


def _url_con_ancho_pequeno(url):
    """Indica si la URL declara un ancho menor que el mínimo.

    Se leen la ruta (segmentos de BBC y sufijos _NxM.jpg) y los parámetros de
    la consulta (?s=60, ?resize=395%2C112, ?w=300...). Basta con que cualquier
    ancho declarado sea menor que ANCHO_MINIMO_FOTO. Solo se lee el texto de la
    URL: no se hace ninguna petición de red, así que una miniatura sin pistas
    de tamaño en la URL no se detecta.
    """
    try:
        partes = urllib.parse.urlsplit(url.strip())
        ruta = partes.path
        consulta = partes.query
    except ValueError:
        return False

    if _CARPETA_EMOJIS_WORDPRESS in ruta:
        return True

    anchos = [int(ancho) for ancho in _RE_ANCHO_SEGMENTO.findall(ruta)]
    sufijo = _RE_ANCHO_SUFIJO.search(ruta)
    if sufijo:
        anchos.append(int(sufijo.group(1)))
    anchos.extend(_anchos_de_la_consulta(consulta))

    return any(ancho < ANCHO_MINIMO_FOTO for ancho in anchos)


def extraer_imagenes(entrada):
    """Devuelve las URLs de imagen únicas, en orden de prioridad.

    Primero se usan los campos multimedia del feed y después las etiquetas
    img del HTML. Dentro de cada grupo se conserva el orden de aparición. Se
    descartan las imágenes cuya URL indica un ancho pequeño.
    """
    urls = []
    if not isinstance(entrada, dict):
        return urls

    campos = analizar_imagenes_campos(entrada)
    candidatas = (
        campos["media_thumbnail"]
        + campos["media_content"]
        + campos["enclosures"]
        + analizar_imagenes_bloques(entrada)["aceptadas"]
    )

    vistas = set()
    for url in candidatas:
        if url not in vistas:
            vistas.add(url)
            urls.append(url)

    return urls


# Marcadores que se muestran cuando una entrada no trae título o enlace. No son
# datos reales, así que nunca deben usarse como clave para detectar duplicados.
SIN_TITULO = "(sin título)"
SIN_ENLACE = "(sin enlace)"


def normalizar_entrada(entrada, fuente, categoria, tipo, idioma, limpiar):
    """Convierte una entrada de feedparser en una noticia normalizada.

    La fecha de publicación queda solo como timestamp UTC en "fecha" (None si
    la entrada no trae una fecha válida).
    """
    imagenes = extraer_imagenes(entrada)
    titulo = (
        " ".join(html.unescape(entrada.get("title") or "").split())
        or SIN_TITULO
    )
    return {
        "titulo": titulo,
        "enlace": entrada.get("link") or SIN_ENLACE,
        "fuente": fuente,
        "categoria": categoria,
        "fecha": fecha_utc(entrada),
        "descripcion": descripcion_para_noticia(
            entrada, limpiar, titulo
        ),
        "imagen": imagenes[0] if imagenes else None,
        "tipo": tipo,
        "idioma": idioma,
    }


NOMBRE_GOOGLE_NEWS = "Google News"


def normalizar_entrada_google_news(entrada, categoria, tipo, idioma, limpiar):
    """Normaliza una entrada de Google News RSS.

    Google News añade " - Medio" al final del título, indica el medio real en
    el campo `source` y su descripción solo repite título y medio. Por eso:
    - la fuente es el medio real (o "Google News" si falta);
    - se quita del título el sufijo exacto " - Medio", para que una misma
      noticia coincida con la de un feed directo al comparar títulos;
    - la descripción queda vacía.
    """
    origen = entrada.get("source")
    medio = ""
    if isinstance(origen, dict):
        medio = " ".join(html.unescape(origen.get("title") or "").split())

    noticia = normalizar_entrada(
        entrada, medio or NOMBRE_GOOGLE_NEWS, categoria, tipo, idioma, limpiar
    )

    sufijo = f" - {medio}"
    if medio and noticia["titulo"].endswith(sufijo):
        titulo = noticia["titulo"][: -len(sufijo)].rstrip()
        if titulo:
            noticia["titulo"] = titulo

    noticia["descripcion"] = ""
    return noticia


def clave_enlace(url):
    """Clave de un enlace: minúsculas en esquema/host, sin fragmento,
    sin barra final ni parámetros de seguimiento.

    Devuelve None si no hay enlace real (vacío o el marcador SIN_ENLACE): así
    no se compara ni se guarda como clave de duplicado.
    """
    if not isinstance(url, str) or not url.strip() or url == SIN_ENLACE:
        return None

    try:
        partes = urllib.parse.urlsplit(url)
    except ValueError:
        # Una URL mal formada en un feed no debe interrumpir el radar.
        return None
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
    """Clave de un título: minúsculas y espacios colapsados.

    Devuelve None si no hay título real (vacío o el marcador SIN_TITULO).
    """
    if not titulo or titulo == SIN_TITULO:
        return None

    clave = " ".join(titulo.lower().split())
    return clave or None


# Una palabra del título solo cuenta para detectar "la misma historia" si tiene
# al menos esta longitud (ya sin la 's' final): así quedan fuera casi todas las
# palabras corrientes y se conservan nombres propios y términos concretos.
LONGITUD_MINIMA_PALABRA_CLAVE = 6

# Palabras largas pero poco informativas: conectores, términos de competición y
# vocabulario genérico de relleno que aparecen en historias distintas.
_PALABRAS_VACIAS = frozenset(
    {
        # español
        "aunque", "contra", "cuando", "despues", "donde", "durante",
        "mientras", "porque", "tambien",
        # relleno genérico (evita emparejar dos noticias distintas de un mismo club/empresa)
        "derrota", "empresa", "entrenador", "equipo", "estreno",
        "jugador", "modelo", "partido", "sistema", "temporada",
        "usuario", "version", "victoria",
        # inglés
        "against", "because", "before", "between", "during", "should",
        "through", "which", "would",
        # competiciones
        "champion", "league", "nation", "premier",
    }
)

# Entidades, jugadores y siglas clave de menos de 6 letras que sí identifican
# una historia en las categorías del radar (sin bajar el umbral general a 4-5).
_PALABRAS_CORTAS_CLAVE = frozenset(
    {
        "acb", "apple", "betis", "curry", "dax", "fifa", "gpt", "gta",
        "ibex", "inter", "llm", "luka", "messi", "milan", "musk", "nba",
        "ps5", "sony", "steam", "trump", "uefa", "var", "xbox",
    }
)

# Consonantes que en español forman plural añadiendo "-es" (lesiones -> lesion,
# jugadores -> jugador, millones -> millon, ciudades -> ciudad).
_CONSONANTES_PLURAL_ES = frozenset({"d", "j", "l", "n", "r", "z"})


# Los números también identifican una historia ("20.000 puntos", "1.286 euros"):
# cuentan si tienen al menos estos dígitos (sin separadores de millares) y no
# son un año.
DIGITOS_MINIMOS_NUMERO_CLAVE = 4
_RE_SEPARADOR_MILLARES = re.compile(r"(?<=\d)[.,](?=\d{3}(?!\d))")
_RE_ANIO = re.compile(r"(19|20)\d\d")


def palabras_clave(titulo):
    """Devuelve las palabras distintivas de un título, como conjunto.

    Se pasan a minúsculas y sin tildes, se queda solo con letras y números, se
    recortan plurales simples ('-es' tras consonante en español y '-s' final) y
    se descartan las palabras cortas (salvo _PALABRAS_CORTAS_CLAVE) y las de
    _PALABRAS_VACIAS. Los números se unen sin separador de millares
    ("20.000" -> "20000") y cuentan si tienen DIGITOS_MINIMOS_NUMERO_CLAVE o
    más dígitos y no son un año.
    """
    if not isinstance(titulo, str):
        return frozenset()

    texto = unicodedata.normalize("NFKD", titulo.lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = _RE_SEPARADOR_MILLARES.sub("", texto)

    palabras = set()
    for palabra in re.findall(r"[a-z0-9]+", texto):
        if palabra.isdigit():
            if (
                len(palabra) >= DIGITOS_MINIMOS_NUMERO_CLAVE
                and not _RE_ANIO.fullmatch(palabra)
            ):
                palabras.add(palabra)
            continue

        if palabra in _PALABRAS_CORTAS_CLAVE:
            palabras.add(palabra)
            continue

        if (
            len(palabra) >= 7
            and palabra.endswith("es")
            and palabra[-3] in _CONSONANTES_PLURAL_ES
        ):
            palabra = palabra[:-2]
        elif len(palabra) > 4 and palabra.endswith("s"):
            palabra = palabra[:-1]

        if (
            len(palabra) < LONGITUD_MINIMA_PALABRA_CLAVE
            or palabra in _PALABRAS_VACIAS
        ):
            continue
        palabras.add(palabra)
    return frozenset(palabras)
