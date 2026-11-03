"""Utilidades de texto para los límites de Telegram.

Telegram mide el texto en unidades UTF-16, no en caracteres Python. Para no
enviar mensajes que el servidor pueda rechazar, este módulo cuenta el texto
visible después de interpretar las entidades HTML y antes de enviarlo.
"""

from html.parser import HTMLParser


LIMITE_TEXTO = 4096
LIMITE_CAPTION = 1024
LIMITE_AGRUPACION = 3800


class _LectorVisible(HTMLParser):
    """Recoge solo el texto visible, ignorando etiquetas y atributos."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.partes = []

    def handle_data(self, data):
        self.partes.append(data)


def unidades_utf16(texto):
    """Devuelve cuántas unidades UTF-16 ocupa un texto Python."""
    if not isinstance(texto, str) or not texto:
        return 0

    # utf-16-le no añade BOM y cada unidad ocupa exactamente dos bytes.
    return len(texto.encode("utf-16-le", errors="surrogatepass")) // 2


def longitud_visible_html(texto):
    """Cuenta unidades UTF-16 del texto visible de un fragmento HTML.

    Las etiquetas no cuentan. Las entidades sí se interpretan: `&amp;` cuenta
    como `&` y `&lt;` como `<`. Los emojis fuera del BMP cuentan como dos
    unidades, igual que en Telegram.
    """
    if not isinstance(texto, str) or not texto:
        return 0

    lector = _LectorVisible()
    try:
        lector.feed(texto)
        lector.close()
    except Exception:
        # Ante un HTML mal formado, contamos lo que se haya podido leer.
        pass

    return unidades_utf16("".join(lector.partes))
