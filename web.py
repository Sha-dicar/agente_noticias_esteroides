"""Web estática del periódico personal (para GitHub Pages).

Convierte el radar de la ejecución actual, los resultados de las secciones y
el historial en estos archivos, que se pueden abrir sin servidor:

    index.html    portada del día (boletín + noticias por categoría)
    archivo.html  hemeroteca de los últimos 30 días (desde el historial)
    juego.html    minijuego "Adivina el medio"
    feed.xml      feed Atom con las noticias del radar (o del historial)
    datos.json    radar y secciones en JSON para reutilizarlos

y, desde web_extras.py, boletin.html (secciones + quiz interactivo),
estadisticas.html (gráficas SVG), semana.epub, manifest.webmanifest,
icono.svg (para instalar la web en el móvil) y palabra.html (juego diario,
definido en web_palabra.py).

Interfaz para noticias.py / el workflow:

    import web
    rutas = web.generar_sitio(
        carpeta,                     # carpeta de salida (se crea si no existe)
        radar,                       # dict de noticias.construir_radar (o vacío)
        resultados_secciones=None,   # lista de motor_secciones.ejecutar
        registro=None,               # historial {"version", "noticias"} o None
        ahora=None,                  # datetime local (por defecto, ahora)
    )
    # rutas: lista con las rutas escritas (las 5 de siempre + las extra)

Prueba en local (sin red; no modifica el historial, solo lo lee):

    python web.py --salida publico --historial datos/historial
    python web.py --salida publico --datos publico/datos.json

Seguridad: todo el texto de las noticias viene de fuera, así que se escapa
siempre con html.escape; solo se enlazan URLs http(s); el HTML de Telegram de
las secciones pasa por un saneador con lista blanca de etiquetas; los datos
JSON metidos en <script> escapan <, > y &; y la política CSP solo deja
ejecutar nuestros propios scripts (por su huella sha256). Solo usa la librería estándar (no
importa fuentes.py para no depender de feedparser) y no carga nada externo
salvo las imágenes de las noticias.
"""

import argparse
import base64
import hashlib
import html
import json
import math
import os
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

import web_palabra


# --- Constantes -------------------------------------------------------------

DIAS_ARCHIVO = 30          # días que muestra la hemeroteca
DIAS_MINIMOS_GRAFICA = 7   # con poco historial, la gráfica no baja de aquí
MAX_DESCRIPCION = 260      # caracteres de la descripción en la portada
MAX_FEED_HISTORIAL = 50    # entradas del feed cuando el radar viene vacío
MAX_JUEGO = 120            # titulares como máximo dentro del juego
NOMBRE_PERIODICO = "El Radar"
FECHA_MAXIMA = 4102444800  # 1 de enero de 2100 (UTC) como timestamp

DIAS_SEMANA = (
    "lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo",
)
MESES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
    "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)
NOMBRES_MOMENTO = {"manana": "mañana", "tarde": "tarde", "noche": "noche"}

# Etiquetas del HTML de Telegram que se conservan en la web. Cualquier otra
# se quita (su texto se mantiene, escapado).
ETIQUETAS_TELEGRAM = {
    "b", "i", "u", "s", "code", "pre", "a", "blockquote", "tg-spoiler",
}
# Etiquetas cuyo contenido no es texto legible: se descarta entero.
ETIQUETAS_SIN_TEXTO = {"script", "style"}

# Caracteres que XML 1.0 no admite: si llegaran al feed, sería inválido.
_NO_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff￾￿]")
# Tras "<" tiene que venir una letra, "/", "!" o "?": en "Inflación < 2 % y
# > 5 %" los signos son texto normal y no deben borrar lo que hay en medio.
_ETIQUETA = re.compile(r"<[a-zA-Z/!?][^>]*>")

ATOM = "http://www.w3.org/2005/Atom"
ID_FEED = "tag:radar-personal.invalid,2026:feed"


# --- Utilidades pequeñas ----------------------------------------------------

def url_segura(url):
    """Devuelve la URL si es http(s) y no trae caracteres raros; si no, None.

    Así un enlace `javascript:` o `data:` de un feed malicioso nunca llega
    a un href ni a un src.
    """
    if not isinstance(url, str):
        return None
    url = url.strip()
    if not url or any(c in url for c in ' "\'<>\\`\n\r\t'):
        return None
    try:
        partes = urllib.parse.urlsplit(url)
    except ValueError:
        return None
    if partes.scheme.lower() not in ("http", "https") or not partes.netloc:
        return None
    return url


def esc(texto):
    """Escapa texto para HTML (también comillas, vale para atributos)."""
    return html.escape(str(texto if texto is not None else ""), quote=True)


def texto_limpio(texto):
    """Quita etiquetas y entidades de un texto de feed y junta espacios."""
    texto = str(texto or "")
    texto = html.unescape(_ETIQUETA.sub(" ", texto))
    return " ".join(texto.split())


def recortar(texto, limite):
    """Recorta en el último espacio antes del límite y añade '…'.

    Es la misma idea que presentacion.recortar, copiada para no importar
    fuentes.py (y con él feedparser) desde la web.
    """
    texto = " ".join(str(texto or "").split())
    if len(texto) <= limite:
        return texto
    corte = texto.rfind(" ", 0, limite)
    if corte <= 0:
        corte = limite - 1
    return texto[:corte].rstrip(" ,.;:") + "…"


def json_para_script(datos):
    """JSON listo para meterlo dentro de <script> sin poder romperlo.

    No basta con escapar "</": un titular con "<!--<script>" deja al
    navegador en un modo especial en el que el </script> real ya no cierra
    el bloque y se "traga" el resto de la página. Por eso se cambian
    <, >, & y los separadores de línea U+2028/U+2029 por su forma \\uXXXX,
    que JSON.parse entiende igual pero el HTML no interpreta.
    """
    texto = json.dumps(datos, ensure_ascii=False)
    for caracter, codigo in (("<", "\\u003c"), (">", "\\u003e"),
                             ("&", "\\u0026"), (" ", "\\u2028"),
                             (" ", "\\u2029")):
        texto = texto.replace(caracter, codigo)
    return texto


def identificador(*partes):
    """Identificador corto y estable (para guardar en localStorage)."""
    texto = "|".join(str(p or "") for p in partes)
    # "replace" evita un error si el texto trae un carácter no válido.
    return hashlib.sha1(texto.encode("utf-8", "replace")).hexdigest()[:12]


def momento_de(ahora):
    """Mañana antes de las 12, tarde antes de las 20 y noche después.

    Es la misma regla que motor_secciones.momento_de (copiada para no
    importar el motor, que arrastra todas las secciones).
    """
    if ahora.hour < 12:
        return "manana"
    if ahora.hour < 20:
        return "tarde"
    return "noche"


def fecha_larga(dia, mayuscula=False):
    """'lunes 21 de diciembre de 2026' ('Lunes…' si mayuscula=True)."""
    texto = (
        f"{DIAS_SEMANA[dia.weekday()]} {dia.day} de {MESES[dia.month - 1]} "
        f"de {dia.year}"
    )
    return texto[0].upper() + texto[1:] if mayuscula else texto


def hace_cuanto(fecha, referencia):
    """Texto relativo ('hace 3 h') entre un timestamp y otro de referencia.

    Mismos textos que presentacion.hace_cuanto, pero con una hora de
    referencia fija: así la página generada es reproducible en los tests.
    En el navegador, un pequeño script lo recalcula con la hora real.
    """
    segundos = max(0, int(referencia - fecha))
    if segundos < 60:
        return "hace un momento"
    minutos = segundos // 60
    if minutos < 60:
        return f"hace {minutos} min"
    horas = minutos // 60
    if horas < 24:
        return f"hace {horas} h"
    dias = horas // 24
    return "hace 1 día" if dias == 1 else f"hace {dias} días"


def rfc3339(momento):
    """Fecha en formato RFC 3339 en UTC, por ejemplo 2026-12-21T07:17:00Z."""
    return momento.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def a_local(ahora):
    """Convierte `ahora` en un datetime local con zona horaria."""
    if ahora is None:
        return datetime.now().astimezone()
    if ahora.tzinfo is None:
        return ahora.astimezone()  # "naive": Python lo toma como hora local
    return ahora


def leer_fecha_iso(texto):
    """Lee una fecha ISO del historial ('visto'); None si no se entiende."""
    if not isinstance(texto, str):
        return None
    try:
        fecha = datetime.fromisoformat(texto.strip())
    except ValueError:
        return None
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=timezone.utc)
    return fecha


def numero_fecha(valor):
    """Timestamp numérico válido o None (el radar usa None si no hay fecha)."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    # NaN o infinito romperían int() y datetime; una fecha más allá del año
    # 2100 es un error del feed (y en Windows datetime no llega al año 3001).
    if not math.isfinite(valor) or valor <= 0 or valor >= FECHA_MAXIMA:
        return None
    return float(valor)


# --- Saneador del HTML de Telegram -------------------------------------------

class SaneadorTelegram(HTMLParser):
    """Deja pasar solo las etiquetas de Telegram; el resto se vuelve texto.

    - Todo el texto se escapa de nuevo con html.escape.
    - <a> solo conserva href si es http(s), y se le añade rel y target.
    - <tg-spoiler> se convierte en <span class="spoiler"> (se revela al
      pulsarlo, con CSS).
    - Los atributos de cualquier otra etiqueta se descartan.
    - Al terminar se cierran las etiquetas que quedaran abiertas.
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.partes = []
        # Pila de (etiqueta, cierre que hay que escribir). El cierre es ""
        # cuando la etiqueta abierta no se escribió (un <a> sin href válido).
        self.abiertas = []
        self.ignorando = 0  # >0 mientras estamos dentro de <script>/<style>

    def handle_starttag(self, etiqueta, atributos):
        if etiqueta in ETIQUETAS_SIN_TEXTO:
            self.ignorando += 1
            return
        if etiqueta not in ETIQUETAS_TELEGRAM:
            return
        if etiqueta == "a":
            href = url_segura(dict(atributos).get("href"))
            # Un enlace dentro de otro no es HTML válido: el de dentro se
            # queda como texto normal.
            ya_hay_enlace = any(cierre == "</a>" for _, cierre in self.abiertas)
            if href and not ya_hay_enlace:
                self.partes.append(
                    f'<a href="{esc(href)}" rel="noopener noreferrer" '
                    'target="_blank">'
                )
                self.abiertas.append(("a", "</a>"))
            else:
                self.abiertas.append(("a", ""))
            return
        if etiqueta == "tg-spoiler":
            self.partes.append('<span class="spoiler" tabindex="0" '
                               'title="Spoiler: pulsa para verlo">')
            self.abiertas.append(("tg-spoiler", "</span>"))
            return
        self.partes.append(f"<{etiqueta}>")
        self.abiertas.append((etiqueta, f"</{etiqueta}>"))

    def handle_startendtag(self, etiqueta, atributos):
        # <b/> y similares no tienen sentido aquí: se ignoran.
        return

    def handle_endtag(self, etiqueta):
        if etiqueta in ETIQUETAS_SIN_TEXTO:
            self.ignorando = max(0, self.ignorando - 1)
            return
        nombres = [nombre for nombre, _ in self.abiertas]
        if etiqueta not in nombres:
            return  # cierre sin apertura: se ignora
        # Cerramos también las que quedaron abiertas dentro (HTML mal anidado).
        while self.abiertas:
            nombre, cierre = self.abiertas.pop()
            self.partes.append(cierre)
            if nombre == etiqueta:
                break

    def handle_data(self, datos):
        if not self.ignorando:
            self.partes.append(html.escape(datos, quote=False))

    def resultado(self):
        """Cierra lo pendiente y devuelve el HTML limpio."""
        self.close()
        while self.abiertas:
            self.partes.append(self.abiertas.pop()[1])
        return "".join(self.partes)


def sanear_html_telegram(texto):
    """HTML de Telegram → HTML seguro para la web (lista blanca)."""
    saneador = SaneadorTelegram()
    saneador.feed(str(texto or ""))
    return saneador.resultado()


def texto_plano_telegram(texto):
    """Texto sin etiquetas de un HTML de Telegram (para datos.json)."""
    return html.unescape(_ETIQUETA.sub("", str(texto or ""))).strip()


# --- Preparación de los datos -----------------------------------------------

def noticia_web(noticia, categoria_id, categoria_titulo):
    """Normaliza una noticia del radar con solo los campos que usa la web."""
    titulo = texto_limpio(noticia.get("titulo")) or "(sin título)"
    return {
        "id": identificador(noticia.get("enlace"), titulo),
        "titulo": titulo,
        "enlace": url_segura(noticia.get("enlace")),
        "fuente": texto_limpio(noticia.get("fuente")) or "Fuente desconocida",
        "categoria": categoria_id,
        "categoria_titulo": categoria_titulo,
        "fecha": numero_fecha(noticia.get("fecha")),
        "descripcion": recortar(texto_limpio(noticia.get("descripcion")),
                                MAX_DESCRIPCION),
        "imagen": url_segura(noticia.get("imagen")),
        "seguido": bool(noticia.get("seguido")),
    }


def categorias_del_radar(radar):
    """Lista de categorías [{"id", "titulo", "noticias": [noticia_web]}]."""
    categorias = []
    if not isinstance(radar, dict):
        return categorias
    for categoria in radar.get("categorias") or []:
        if not isinstance(categoria, dict):
            continue
        cat_id = str(categoria.get("id") or "otras")
        titulo = texto_limpio(categoria.get("titulo")) or cat_id
        noticias = [
            noticia_web(n, cat_id, titulo)
            for n in categoria.get("noticias") or []
            if isinstance(n, dict)
        ]
        categorias.append({"id": cat_id, "titulo": titulo, "noticias": noticias})
    return categorias


def secciones_web(resultados_secciones):
    """Normaliza los resultados de motor_secciones.ejecutar."""
    secciones = []
    for resultado in resultados_secciones or []:
        if not isinstance(resultado, dict):
            continue
        encuestas = []
        for encuesta in resultado.get("encuestas") or []:
            if not isinstance(encuesta, dict):
                continue
            opciones = [texto_limpio(o) for o in encuesta.get("opciones") or []]
            correcta = encuesta.get("correcta")
            if not isinstance(correcta, int) or not 0 <= correcta < len(opciones):
                correcta = None
            encuestas.append({
                "pregunta": texto_limpio(encuesta.get("pregunta")),
                "opciones": opciones,
                "correcta": correcta,
                "explicacion": texto_limpio(encuesta.get("explicacion")),
            })
        secciones.append({
            "id": texto_limpio(resultado.get("id")) or "seccion",
            "titulo": texto_limpio(resultado.get("titulo")) or "Sección",
            # "texto" sigue siendo HTML de Telegram SIN sanear: quien lo use
            # debe sanearlo (la web lo hace con sanear_html_telegram).
            "texto": str(resultado.get("texto") or ""),
            "imagen": url_segura(resultado.get("imagen")),
            "encuestas": encuestas,
        })
    return secciones


def entradas_historial(registro, ahora_local, dias=DIAS_ARCHIVO, zona=None):
    """Entradas válidas del historial de los últimos `dias`, más nuevas antes.

    Cada una: {"titulo", "fuente", "categoria", "enlace", "visto" (datetime
    local)}. El enlace se reconstruye desde clave_enlace solo si es http(s).
    `zona` None es la del sistema, que aplica a cada fecha su horario de verano
    o de invierno (la de `ahora_local` es un desfase fijo: el de hoy).
    """
    if not isinstance(registro, dict):
        return []
    # Desde las 00:00 de hace `dias - 1` días: así coincide con la gráfica,
    # que tiene una barra por día natural (hoy incluido).
    inicio_hoy = ahora_local.replace(hour=0, minute=0, second=0, microsecond=0)
    limite = inicio_hoy - timedelta(days=dias - 1)
    entradas = []
    for entrada in registro.get("noticias") or []:
        if not isinstance(entrada, dict):
            continue
        visto = leer_fecha_iso(entrada.get("visto"))
        if visto is None:
            continue
        try:
            visto = visto.astimezone(zona)
        except (OverflowError, ValueError, OSError):
            continue  # fecha absurda (año 1, año 9999…): se ignora
        if visto < limite or visto > ahora_local + timedelta(days=1):
            continue
        titulo = texto_limpio(entrada.get("titulo"))
        if not titulo or titulo == "(sin título)":
            continue
        entradas.append({
            "titulo": titulo,
            "fuente": texto_limpio(entrada.get("fuente")) or "Fuente desconocida",
            "categoria": texto_limpio(entrada.get("categoria")) or "otras",
            "enlace": url_segura(entrada.get("clave_enlace")),
            "visto": visto,
        })
    entradas.sort(key=lambda e: e["visto"], reverse=True)
    return entradas


def titulo_de_categoria(cat_id, titulos):
    """Título bonito de una categoría: el del radar o el id arreglado."""
    return titulos.get(cat_id) or cat_id.replace("_", " ").capitalize()


def dias_de_grafica(primer_dia, hoy, maximo):
    """Días que debe pintar una gráfica: desde el primero con datos hasta hoy.

    Nunca más de `maximo` ni menos de DIAS_MINIMOS_GRAFICA. Así un historial
    de tres días no sale como tres barras perdidas en un hueco de noventa.
    """
    con_datos = (hoy - primer_dia).days + 1
    numero = min(maximo, max(DIAS_MINIMOS_GRAFICA, con_datos))
    return [hoy - timedelta(days=i) for i in range(numero - 1, -1, -1)]


# --- Plantillas comunes -----------------------------------------------------

FAVICON = "data:image/svg+xml," + urllib.parse.quote(
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'>"
    "<text y='.9em' font-size='90'>📰</text></svg>"
)

CSS = """
:root{
  --fondo:#f6f4ef; --papel:#fffdf8; --tinta:#1c1b19; --suave:#5d5a53;
  --linea:#e2ddd2; --acento:#b3261e; --acento-suave:#f6dedb; --chip:#ece8de;
  --sombra:0 1px 2px rgba(0,0,0,.06),0 4px 14px rgba(0,0,0,.05);
  --serif:Georgia,"Times New Roman",Cambria,serif;
  --sans:system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
  --bajo-barra:70px; color-scheme:light;
}
@media (prefers-color-scheme:dark){
  :root:not([data-tema="claro"]){
    --fondo:#121212; --papel:#1c1c1e; --tinta:#ecebe7; --suave:#a8a49b;
    --linea:#33322f; --acento:#ff6f61; --acento-suave:#3a2422; --chip:#2a2a2c;
    --sombra:0 1px 2px rgba(0,0,0,.4); color-scheme:dark;
  }
}
:root[data-tema="oscuro"]{
  --fondo:#121212; --papel:#1c1c1e; --tinta:#ecebe7; --suave:#a8a49b;
  --linea:#33322f; --acento:#ff6f61; --acento-suave:#3a2422; --chip:#2a2a2c;
  --sombra:0 1px 2px rgba(0,0,0,.4); color-scheme:dark;
}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--fondo);color:var(--tinta);font:16px/1.5 var(--sans)}
a{color:inherit}
a:hover{color:var(--acento)}
:focus-visible{outline:3px solid var(--acento);outline-offset:2px}
.envoltura{max-width:1180px;margin:0 auto;padding:0 16px}
.saltar{position:absolute;left:-999px}
.saltar:focus{left:8px;top:8px;background:var(--papel);padding:8px;z-index:10}
.barra{position:sticky;top:0;z-index:5;background:color-mix(in srgb,var(--fondo) 88%,transparent);
  backdrop-filter:blur(8px);border-bottom:1px solid var(--linea)}
.barra .envoltura{display:flex;align-items:center;gap:12px;min-height:52px;flex-wrap:wrap}
.marca{font:700 1.1rem var(--serif);text-decoration:none;margin-right:auto}
.nav{display:flex;gap:4px;flex-wrap:wrap}
.nav a{text-decoration:none;padding:6px 10px;border-radius:999px;font-size:.92rem;color:var(--suave)}
.nav a[aria-current="page"]{background:var(--tinta);color:var(--fondo)}
.boton{font:inherit;font-size:.9rem;border:1px solid var(--linea);background:var(--papel);
  color:var(--tinta);border-radius:999px;padding:6px 12px;cursor:pointer}
.boton:hover{border-color:var(--acento)}
/* En el móvil la barra no se queda fija arriba (ocuparía casi un quinto de
   la pantalla) y se compacta para caber en menos líneas. */
@media (max-width:600px){
  .barra{position:static}
  .barra .envoltura{gap:6px;padding-top:6px;padding-bottom:6px}
  .nav{order:3;width:100%;flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none}
  .nav a{padding:6px 9px;font-size:.85rem;white-space:nowrap}
  .boton{padding:5px 10px;font-size:.85rem}
}
.cabecera{text-align:center;padding:28px 0 18px;border-bottom:3px double var(--tinta);margin-bottom:18px}
.cabecera h1{font:700 clamp(2.2rem,7vw,4.2rem)/1 var(--serif);margin:0;letter-spacing:-.02em}
/* Solo la portada lleva el título gigante: en las demás empujaba el contenido. */
.cabecera:not(.principal){padding:20px 0 14px}
.cabecera:not(.principal) h1{font-size:clamp(1.7rem,5vw,2.6rem)}
.cabecera .fecha{margin:10px 0 0;color:var(--suave)}
.cabecera .edicion{display:inline-block;margin-top:8px;font-size:.85rem;padding:2px 10px;
  border:1px solid var(--linea);border-radius:999px}
.herramientas{display:flex;flex-direction:column;gap:10px;margin:0 0 18px;scroll-margin-top:var(--bajo-barra)}
.fila-herramientas{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.fila-herramientas .contador{margin-right:auto}
.cabecera .edicion a{color:var(--acento)}
.buscador{width:100%;font:inherit;padding:10px 14px;border:1px solid var(--linea);border-radius:12px;
  background:var(--papel);color:var(--tinta)}
.chips{display:flex;gap:6px;flex-wrap:wrap}
.chip{font:inherit;font-size:.85rem;border:1px solid transparent;background:var(--chip);color:var(--tinta);
  border-radius:999px;padding:4px 11px;cursor:pointer}
.chip[aria-pressed="true"]{background:var(--tinta);color:var(--fondo)}
.chip .n{opacity:.65;margin-left:4px}
/* En el móvil los filtros van en una sola línea que se desliza con el dedo:
   diez chips en cuatro filas empujaban las noticias fuera de la pantalla. */
@media (max-width:600px){
  .chips{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;margin:0 -16px;padding:2px 16px}
  .chip{white-space:nowrap;flex:none;padding:7px 13px}
}
.contador{color:var(--suave);font-size:.9rem;margin:0}
.bloque{margin:0 0 30px}
.bloque>h2{font:700 1.45rem var(--serif);margin:0 0 12px;padding-bottom:6px;border-bottom:1px solid var(--tinta);
  display:flex;align-items:baseline;gap:8px}
.bloque>h2 .n{font:400 .85rem var(--sans);color:var(--suave)}
.rejilla{display:grid;gap:16px;grid-template-columns:repeat(auto-fill,minmax(260px,1fr))}
/* Las secciones del boletín tienen alturas muy distintas: en columnas cada
   tarjeta ocupa solo lo suyo y no quedan huecos. */
.columnas{columns:3 300px;column-gap:16px}
.columnas .tarjeta{break-inside:avoid;margin:0 0 16px}
/* En la hemeroteca puede haber miles de titulares: el navegador no dibuja lo
   que queda lejos. En la portada no, porque los saltos caerían mal. */
.dia{content-visibility:auto;contain-intrinsic-size:auto 4000px}
.bloque{scroll-margin-top:var(--bajo-barra)}
.tarjeta{background:var(--papel);border:1px solid var(--linea);border-radius:14px;overflow:hidden;
  box-shadow:var(--sombra);display:flex;flex-direction:column}
.tarjeta .cuerpo{padding:14px 16px 16px;display:flex;flex-direction:column;gap:6px;flex:1}
.foto{aspect-ratio:16/9;background:var(--chip);overflow:hidden}
.foto img{width:100%;height:100%;object-fit:cover;display:block}
.foto a{display:block;height:100%}
.etiqueta{font-size:.72rem;letter-spacing:.06em;text-transform:uppercase;color:var(--acento);font-weight:700}
.noticia h3{font:700 1.12rem/1.3 var(--serif);margin:0}
/* Una dirección larguísima en un titular se parte en vez de salirse. */
.noticia h3,.desc,.pregunta,.lista .titular,.lectura li a{overflow-wrap:anywhere;min-width:0}
.noticia h3 a{text-decoration:none}
.meta{font-size:.82rem;color:var(--suave);margin:0}
.desc{margin:0;font-size:.93rem;color:var(--suave)}
.pie{margin-top:auto;padding-top:6px;display:flex;justify-content:flex-end;gap:6px}
.guardar,.compartir{font:inherit;font-size:.8rem;background:none;border:1px solid var(--linea);color:var(--suave);
  border-radius:999px;padding:4px 11px;cursor:pointer}
.guardar:hover,.compartir:hover{border-color:var(--acento);color:var(--acento)}
/* Leída: foto apagada y titular fino y gris. Bajar la opacidad del texto lo
   dejaba por debajo del contraste mínimo para leerlo bien. */
.noticia.leida .foto{opacity:.45}
.noticia.leida h3{color:var(--suave);font-weight:400}
.noticia.leida .etiqueta::after{content:" · leída";color:var(--suave)}
.noticia:focus-within{border-color:var(--acento)}
.arriba{position:fixed;right:16px;bottom:16px;z-index:6;width:44px;height:44px;border-radius:50%;
  border:1px solid var(--linea);background:var(--papel);color:var(--tinta);box-shadow:var(--sombra);
  font-size:1.2rem;cursor:pointer}
/* Sin teclado (móvil, tableta) los atajos no sirven de nada. */
@media (hover:none){#ver-atajos{display:none}}
.atajos{border:1px solid var(--linea);border-radius:14px;background:var(--papel);color:var(--tinta);
  max-width:360px;padding:18px 22px}
.atajos::backdrop{background:rgba(0,0,0,.45)}
.atajos h2{font:700 1.2rem var(--serif);margin:0 0 10px}
.atajos p{margin:0 0 8px}
.atajos kbd{display:inline-block;min-width:1.8em;text-align:center;margin-right:8px;border:1px solid var(--linea);
  border-radius:6px;background:var(--chip)}
.guardar[aria-pressed="true"]{background:var(--acento-suave);color:var(--acento);border-color:var(--acento)}
@media (min-width:760px){.rejilla .noticia.destacada{grid-column:span 2}
  .noticia.destacada h3{font-size:1.5rem}}
.seccion .texto{white-space:pre-line;font-size:.95rem;overflow-wrap:anywhere}
.seccion h3{font:700 1.1rem var(--serif);margin:0}
.seccion pre{white-space:pre-wrap;background:var(--chip);padding:8px;border-radius:8px}
.seccion blockquote{margin:6px 0;padding-left:10px;border-left:3px solid var(--linea)}
.spoiler{white-space:pre-wrap;background:var(--tinta);color:transparent;border-radius:4px;cursor:pointer}
.spoiler:hover,.spoiler:focus{background:transparent;color:inherit}
.encuesta{margin-top:8px;padding:10px;border:1px dashed var(--linea);border-radius:10px}
.encuesta p{margin:0 0 4px;font-weight:600}
.encuesta ol{margin:0 0 4px;padding-left:22px}
.lectura{background:var(--papel);border:1px solid var(--linea);border-radius:14px;padding:12px 16px;margin:0 0 22px}
.lectura h2{font:700 1.1rem var(--serif);margin:0 0 6px}
.lectura ul{list-style:none;margin:0;padding:0}
.lectura li{display:flex;gap:8px;align-items:baseline;padding:4px 0;border-top:1px solid var(--linea)}
.lectura li:first-child{border-top:0}
.lectura li a{flex:1}
.quitar{background:none;border:0;color:var(--suave);cursor:pointer;font:inherit}
.vacio{padding:24px;text-align:center;color:var(--suave);background:var(--papel);border-radius:14px;
  border:1px dashed var(--linea)}
.oculto{display:none!important}
.pie-pagina{color:var(--suave);font-size:.82rem;text-align:center;padding:24px 0 40px;border-top:1px solid var(--linea)}
.dia>h2{font:700 1.2rem var(--serif);margin:0 0 8px}
.lista{list-style:none;margin:0;padding:0;background:var(--papel);border:1px solid var(--linea);border-radius:14px}
.lista li{padding:10px 14px;border-top:1px solid var(--linea)}
.lista li:first-child{border-top:0}
.lista .titular{font:600 1rem/1.35 var(--serif)}
.grafica{display:flex;align-items:flex-end;gap:3px;height:120px;padding:8px;background:var(--papel);
  border:1px solid var(--linea);border-radius:14px}
.grafica .col{flex:1;display:flex;flex-direction:column;justify-content:flex-end;height:100%}
.grafica a.col:focus-visible .valor{opacity:1}
.grafica .valor{background:var(--acento);border-radius:3px 3px 0 0;min-height:1px;opacity:.85}
.grafica .col:hover .valor{opacity:1}
.ejes{display:flex;justify-content:space-between;color:var(--suave);font-size:.75rem;margin:4px 2px 18px}
.juego{max-width:680px;margin:0 auto}
.marcador{display:flex;gap:10px;justify-content:center;flex-wrap:wrap;margin:0 0 16px}
.marcador div{background:var(--papel);border:1px solid var(--linea);border-radius:12px;padding:8px 14px;
  text-align:center;min-width:92px}
.marcador b{display:block;font:700 1.5rem var(--serif)}
.pregunta{font:700 clamp(1.3rem,3.5vw,1.8rem)/1.3 var(--serif);margin:6px 0 16px}
/* minmax(0,1fr) y overflow-wrap: una opción larga sin espacios se parte en
   varias líneas en vez de salirse (y quedar recortada) de la tarjeta. */
.opciones{display:grid;gap:10px;grid-template-columns:minmax(0,1fr) minmax(0,1fr)}
@media (max-width:520px){.opciones{grid-template-columns:minmax(0,1fr)}}
.opcion{font:inherit;text-align:left;padding:12px 14px;border-radius:12px;border:2px solid var(--linea);
  background:var(--papel);color:var(--tinta);cursor:pointer;overflow-wrap:anywhere}
.opcion kbd{display:inline-block;min-width:1.6em;text-align:center;margin-right:8px;border:1px solid var(--linea);
  border-radius:6px;font-size:.8rem;color:var(--suave)}
.opcion:hover:not(:disabled){border-color:var(--tinta)}
.opcion.bien{border-color:#1e8e3e;background:color-mix(in srgb,#1e8e3e 15%,var(--papel))}
.opcion.mal{border-color:var(--acento);background:var(--acento-suave)}
.mensaje{min-height:3em;margin:14px 0;font-weight:600}
/* --- Estadísticas (gráficas SVG dibujadas en Python) --- */
.resumen{display:grid;gap:10px;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));margin:0 0 22px}
.resumen div{background:var(--papel);border:1px solid var(--linea);border-radius:12px;padding:10px 14px}
.resumen b{display:block;font:700 1.6rem var(--serif)}
.resumen span{font-size:.82rem;color:var(--suave)}
.panel{background:var(--papel);border:1px solid var(--linea);border-radius:14px;padding:14px 16px;margin:0 0 22px}
.panel h2{font:700 1.2rem var(--serif);margin:0 0 6px}
.svg-grafica{display:block;width:100%;height:auto;margin:8px 0;font-family:var(--sans)}
.svg-grafica text{fill:var(--suave);font-size:12px}
.svg-grafica .valor-texto{fill:var(--tinta);font-weight:600}
.svg-grafica .eje{stroke:var(--linea);stroke-width:1}
.svg-grafica .media{stroke:var(--tinta);stroke-width:1.5;stroke-dasharray:5 4}
.svg-grafica .barra,.svg-grafica .celda{fill:var(--acento)}
.svg-grafica .celda-vacia{fill:var(--chip)}
.svg-grafica .barra:hover,.svg-grafica .celda:hover{fill:var(--tinta)}
/* En el móvil el SVG se encoge y su texto también: se agranda un poco. */
.svg-barras{max-width:640px}
@media (max-width:600px){#svg-dias text{font-size:24px}#svg-calor text{font-size:16px}
  .svg-barras text{font-size:21px}}
.datos summary{cursor:pointer;color:var(--suave);font-size:.9rem}
.tabla-scroll{overflow-x:auto}
.tabla{border-collapse:collapse;font-size:.85rem;margin-top:8px;min-width:100%}
.tabla caption{text-align:left;color:var(--suave);padding:4px 0}
.tabla th,.tabla td{border-bottom:1px solid var(--linea);padding:4px 8px;text-align:left;white-space:nowrap}
.tabla .num{text-align:right;font-variant-numeric:tabular-nums}
.nube{list-style:none;margin:0;padding:0;display:flex;flex-wrap:wrap;gap:4px 16px;align-items:baseline}
/* Una "palabra" larguísima (una URL pegada en un titular) no debe
   ensanchar la página entera en el móvil. */
.nube li{font-family:var(--serif);line-height:1.2;min-width:0;max-width:100%;overflow-wrap:anywhere}
.nube .n{font:400 .72rem var(--sans);color:var(--suave);margin-left:3px}
.nube .t1{font-size:.95rem}.nube .t2{font-size:1.15rem}.nube .t3{font-size:1.4rem}
.nube .t4{font-size:1.75rem;color:var(--acento)}.nube .t5{font-size:2.2rem;color:var(--acento);font-weight:700}
/* --- Boletín a pantalla completa y quiz --- */
.boletin{max-width:900px;margin:0 auto}
.herramientas-boletin{display:flex;justify-content:flex-end;margin:0 0 10px}
.indice{display:flex;gap:6px;flex-wrap:wrap;margin:0 0 18px}
.indice a{text-decoration:none;font-size:.85rem;background:var(--chip);border-radius:999px;padding:4px 11px;
  max-width:100%;overflow-wrap:anywhere}
.seccion-grande{margin:0 0 22px;scroll-margin-top:var(--bajo-barra)}
.seccion-grande .cuerpo{padding:18px 22px 22px;gap:10px}
.seccion-grande h2{font:700 clamp(1.4rem,4vw,1.9rem)/1.2 var(--serif);margin:0;overflow-wrap:anywhere}
.seccion-grande .texto{font-size:1.08rem;line-height:1.6}
.quiz{margin-top:6px;padding:14px;border:1px solid var(--linea);border-radius:12px;background:var(--fondo)}
.quiz-pregunta{font:700 1.15rem/1.35 var(--serif);margin:0 0 10px;overflow-wrap:anywhere}
.quiz .opcion:disabled{cursor:default}
.quiz .opcion:disabled:not(.bien):not(.mal){opacity:.7}
.quiz-mensaje{min-height:1.5em;margin:10px 0 0;font-weight:600;overflow-wrap:anywhere}
.quiz-explicacion{font-weight:400;color:var(--suave)}
.quiz-marcador{background:var(--papel);border:1px solid var(--linea);border-radius:12px;padding:10px 14px;
  margin:0 0 14px;display:flex;flex-wrap:wrap;gap:6px;align-items:baseline}
:fullscreen{overflow:auto;background:var(--fondo)}
/* --- La palabra del día --- */
.pestanas{display:flex;gap:6px;justify-content:center;margin:0 0 18px;flex-wrap:wrap}
.pestanas a{text-decoration:none;font-size:.92rem;background:var(--chip);border-radius:999px;padding:6px 14px}
.pestanas a[aria-current="true"]{background:var(--tinta);color:var(--fondo)}
.centrado{text-align:center}
.juego-palabra .mensaje{text-align:center;min-height:1.6em}
.tablero{display:grid;gap:6px;justify-content:center}
.fila-letras{display:flex;gap:6px}
.letra{display:inline-flex;align-items:center;justify-content:center;width:min(50px,15vw);aspect-ratio:1;
  border:2px solid var(--linea);border-radius:8px;background:var(--papel);
  font:700 1.6rem var(--sans);text-transform:uppercase}
.letra.puesta{border-color:var(--suave)}
.letra.bien,.tecla.bien{background:#1e7b34;border-color:#1e7b34;color:#fff}
.letra.cerca,.tecla.cerca{background:#8a6100;border-color:#8a6100;color:#fff}
.letra.nada,.tecla.nada{background:#6b6963;border-color:#6b6963;color:#fff}
.leyenda{font-size:.85rem;color:var(--suave);text-align:center;margin:0 0 14px}
.leyenda .letra{width:24px;font-size:.85rem;border-radius:5px;margin-left:8px;vertical-align:middle}
.teclado{display:grid;gap:6px;margin:0 0 18px}
.fila-teclas{display:flex;gap:5px;justify-content:center}
.tecla{font:600 1rem var(--sans);text-transform:uppercase;flex:1 1 0;min-width:0;max-width:46px;height:48px;padding:0;
  border:1px solid var(--linea);border-radius:8px;background:var(--chip);color:var(--tinta);cursor:pointer}
.tecla.ancha{flex:1.7 1 0;max-width:80px;font-size:.78rem}
@media print{.barra,.herramientas,.pie,.arriba,.lectura{display:none!important}
  .tarjeta{box-shadow:none;break-inside:avoid}}
"""

# Se ejecuta en <head> para aplicar el tema guardado sin parpadeo y para
# esconder las fotos que no cargan (escucha en fase de captura).
JS_CABECERA = """
(function(){
  try{var t=localStorage.getItem('radar-tema');
    if(t==='claro'||t==='oscuro'){document.documentElement.setAttribute('data-tema',t);}}catch(e){}
  document.addEventListener('error',function(ev){
    var el=ev.target;
    if(el&&el.tagName==='IMG'){var caja=el.closest('.foto');if(caja){caja.remove();}else{el.remove();}}
  },true);
})();
"""

# Común a todas las páginas: botón de tema y "hace cuánto" en vivo.
JS_COMUN = """
(function(){
  var raiz=document.documentElement, boton=document.getElementById('boton-tema');
  function oscuroAhora(){
    var t=raiz.getAttribute('data-tema');
    if(t){return t==='oscuro';}
    return window.matchMedia&&matchMedia('(prefers-color-scheme: dark)').matches;
  }
  function pintar(){if(boton){boton.textContent=oscuroAhora()?'☀️ Claro':'🌙 Oscuro';}}
  if(boton){boton.addEventListener('click',function(){
    var nuevo=oscuroAhora()?'claro':'oscuro';
    raiz.setAttribute('data-tema',nuevo);
    try{localStorage.setItem('radar-tema',nuevo);}catch(e){}
    pintar();
  });}
  pintar();
  // Si el sistema cambia de claro a oscuro con la página abierta, el texto
  // del botón se actualiza.
  if(window.matchMedia){var mq=matchMedia('(prefers-color-scheme: dark)');
    if(mq.addEventListener){mq.addEventListener('change',pintar);}}
  function haceCuanto(ts){
    var s=Math.max(0,Math.floor(Date.now()/1000-ts));
    if(s<60)return 'hace un momento';
    var m=Math.floor(s/60); if(m<60)return 'hace '+m+' min';
    var h=Math.floor(m/60); if(h<24)return 'hace '+h+' h';
    var d=Math.floor(h/24); return d===1?'hace 1 día':'hace '+d+' días';
  }
  function refrescar(){
    document.querySelectorAll('time[data-ts]').forEach(function(t){
      var ts=parseFloat(t.getAttribute('data-ts')); if(ts){t.textContent=haceCuanto(ts);}
    });
  }
  refrescar(); setInterval(refrescar,60000);
  // En el móvil la barra se desliza: que se vea siempre la página actual.
  var nav=document.querySelector('.nav'), aqui=nav&&nav.querySelector('[aria-current]');
  if(aqui){nav.scrollLeft=aqui.offsetLeft-nav.offsetLeft-(nav.clientWidth-aqui.offsetWidth)/2;}
  // Los saltos internos paran justo debajo de la barra, que según el ancho
  // ocupa una, dos o tres líneas (y en el móvil no está fija).
  var barra=document.querySelector('.barra');
  function medir(){
    var fija=barra&&getComputedStyle(barra).position==='sticky';
    raiz.style.setProperty('--bajo-barra',((fija?barra.offsetHeight:0)+12)+'px');
  }
  medir(); window.addEventListener('resize',medir);
  // Botón de volver arriba: solo cuando ya se ha bajado bastante.
  var arriba=document.getElementById('arriba');
  if(arriba){
    var mirar=function(){arriba.classList.toggle('oculto',window.scrollY<900);};
    window.addEventListener('scroll',mirar,{passive:true}); mirar();
    arriba.addEventListener('click',function(){window.scrollTo(0,0);});
  }
  // Comparte con el menú del sistema (móvil) o copia el texto (ordenador).
  window.radarCompartir=function(datos,texto,boton){
    if(navigator.share){navigator.share(datos).catch(function(){});return;}
    // El texto original se apunta una sola vez: con dos pulsaciones seguidas
    // se tomaría "✓ Copiado" por el original y ya no se quitaría nunca.
    if(!boton.hasAttribute('data-texto')){boton.setAttribute('data-texto',boton.textContent);}
    function decir(t){boton.textContent=t;
      setTimeout(function(){boton.textContent=boton.getAttribute('data-texto');},1500);}
    if(!navigator.clipboard){decir('No se puede copiar');return;}
    navigator.clipboard.writeText(texto).then(function(){decir('✓ Copiado');},
      function(){decir('No se puede copiar');});
  };
})();
"""

# Buscador y chips de categoría (portada y hemeroteca). Cada elemento
# filtrable lleva la clase "filtrable" y data-cat; los bloques que los
# contienen llevan la clase "grupo" para ocultarse si quedan vacíos.
JS_FILTROS = """
(function(){
  function normal(t){return (t||'').toLowerCase().normalize('NFD').replace(/[\\u0300-\\u036f]/g,'');}
  var caja=document.getElementById('buscar');
  var chips=Array.prototype.slice.call(document.querySelectorAll('.chip[data-filtro]'));
  var elementos=Array.prototype.slice.call(document.querySelectorAll('.filtrable'));
  var contador=document.getElementById('contador');
  var textos=elementos.map(function(el){return normal(el.textContent);});
  var filtro='todas';
  window.radarFiltrar=function(){
    var q=normal(caja?caja.value.trim():'');
    var palabras=q?q.split(/\\s+/):[];
    var guardadas=window.radarGuardadas?window.radarGuardadas():{};
    var visibles=0;
    elementos.forEach(function(el,i){
      var ok=palabras.every(function(p){return textos[i].indexOf(p)!==-1;});
      if(ok&&filtro!=='todas'){
        if(filtro==='seguidos'){ok=el.hasAttribute('data-seguido');}
        else if(filtro==='guardadas'){ok=!!guardadas[el.getAttribute('data-id')];}
        else if(filtro==='sinleer'){ok=!el.classList.contains('leida');}
        else{ok=el.getAttribute('data-cat')===filtro;}
      }
      el.classList.toggle('oculto',!ok); if(ok){visibles++;}
    });
    document.querySelectorAll('.grupo').forEach(function(g){
      g.classList.toggle('oculto',!g.querySelector('.filtrable:not(.oculto)'));
    });
    if(contador){contador.textContent='Mostrando '+visibles+' de '+elementos.length;}
    var nada=document.getElementById('sin-resultados');
    if(nada){nada.classList.toggle('oculto',visibles>0||elementos.length===0);}
  };
  if(caja){
    // Un solo filtrado por fotograma aunque se teclee muy deprisa.
    var pendiente=0;
    caja.addEventListener('input',function(){
      cancelAnimationFrame(pendiente); pendiente=requestAnimationFrame(window.radarFiltrar);});
    caja.addEventListener('keydown',function(ev){
      if(ev.key==='Escape'){caja.value='';window.radarFiltrar();caja.blur();}});
  }
  function elegir(nuevo){
    filtro=nuevo;
    chips.forEach(function(o){
      o.setAttribute('aria-pressed',o.getAttribute('data-filtro')===nuevo?'true':'false');});
    window.radarFiltrar();
  }
  chips.forEach(function(c){c.addEventListener('click',function(){
    elegir(c.getAttribute('data-filtro'));});});
  // Un enlace interno a algo que el filtro esconde (una barra de la gráfica)
  // quita el filtro; si no, al pulsarlo no pasaría nada.
  document.addEventListener('click',function(ev){
    var a=ev.target.closest&&ev.target.closest('a[href^="#"]');
    var destino=a&&document.getElementById(a.getAttribute('href').slice(1));
    if(destino&&destino.closest('.oculto')){if(caja){caja.value='';} elegir('todas');}
  });
  document.addEventListener('keydown',function(ev){
    if(ev.key==='/'&&caja&&document.activeElement!==caja){ev.preventDefault();caja.focus();}
  });
  window.radarFiltrar();
})();
"""

# "Guardar para luego": lista de lectura en localStorage (solo portada).
JS_GUARDADAS = """
(function(){
  var CLAVE='radar-guardadas';
  // Lee la lista guardada; descarta lo que no tenga la forma esperada (por
  // si alguien la editó a mano) para que nunca rompa la página.
  function leer(){try{var d=JSON.parse(localStorage.getItem(CLAVE)||'{}');
    if(!d||typeof d!=='object'||Array.isArray(d)){return {};}
    Object.keys(d).forEach(function(k){if(!d[k]||typeof d[k]!=='object'){delete d[k];}});
    return d;}catch(e){return {};}}
  function escribir(d){try{localStorage.setItem(CLAVE,JSON.stringify(d));}catch(e){}}
  function segura(u){return typeof u==='string'&&/^https?:\\/\\//i.test(u);}
  window.radarGuardadas=leer;
  var panel=document.getElementById('lectura'), lista=document.getElementById('lista-lectura');
  var numero=document.getElementById('n-guardadas');
  function pintar(){
    var d=leer(), ids=Object.keys(d);
    ids.sort(function(a,b){return (d[b].t||0)-(d[a].t||0);});
    if(numero){numero.textContent=ids.length;}
    if(!panel)return;
    panel.classList.toggle('oculto',ids.length===0);
    lista.textContent='';
    ids.forEach(function(id){
      var it=d[id], li=document.createElement('li');
      var enlace=document.createElement(segura(it.enlace)?'a':'span');
      enlace.textContent=it.titulo||'(sin título)';
      if(segura(it.enlace)){enlace.href=it.enlace;enlace.rel='noopener noreferrer';enlace.target='_blank';}
      var fuente=document.createElement('span'); fuente.className='meta'; fuente.textContent=it.fuente||'';
      var quitar=document.createElement('button'); quitar.className='quitar'; quitar.type='button';
      quitar.textContent='✕'; quitar.setAttribute('aria-label','Quitar de la lista de lectura');
      quitar.addEventListener('click',function(){var x=leer();delete x[id];escribir(x);actualizar();});
      li.appendChild(enlace); li.appendChild(fuente); li.appendChild(quitar); lista.appendChild(li);
    });
  }
  function actualizar(){
    var d=leer();
    document.querySelectorAll('.guardar').forEach(function(b){
      var art=b.closest('[data-id]'), si=!!d[art.getAttribute('data-id')];
      b.setAttribute('aria-pressed',si?'true':'false');
      b.textContent=si?'🔖 Guardada':'🔖 Guardar';
    });
    pintar();
    if(window.radarFiltrar){window.radarFiltrar();}
  }
  document.querySelectorAll('.guardar').forEach(function(b){b.addEventListener('click',function(){
    var art=b.closest('[data-id]'), id=art.getAttribute('data-id'), d=leer();
    if(d[id]){delete d[id];}
    else{d[id]={titulo:art.getAttribute('data-titulo'),enlace:art.getAttribute('data-enlace'),
      fuente:art.getAttribute('data-fuente'),t:Date.now()};}
    escribir(d); actualizar();
  });});
  var vaciar=document.getElementById('vaciar-lectura');
  if(vaciar){vaciar.addEventListener('click',function(){
    if(confirm('¿Vaciar la lista de lectura?')){escribir({});actualizar();}});}
  actualizar();
})();
"""

# Portada: noticias leídas, compartir, escuchar los titulares y atajos.
JS_NOTICIAS = """
(function(){
  var CLAVE='radar-leidas', MAXIMO=800;
  var articulos=Array.prototype.slice.call(document.querySelectorAll('.noticia[data-id]'));
  function leer(){try{var d=JSON.parse(localStorage.getItem(CLAVE)||'[]');
    return Array.isArray(d)?d:[];}catch(e){return [];}}
  function pintar(){
    var d=leer(), sin=0;
    articulos.forEach(function(a){
      var si=d.indexOf(a.getAttribute('data-id'))!==-1;
      a.classList.toggle('leida',si); if(!si){sin++;}
    });
    var n=document.getElementById('n-sinleer'); if(n){n.textContent=sin;}
  }
  function abrir(ev){
    var a=ev.target.closest&&ev.target.closest('.noticia a'); if(!a||ev.button===2){return;}
    var id=a.closest('.noticia').getAttribute('data-id'), d=leer();
    if(d.indexOf(id)===-1){d.push(id);
      try{localStorage.setItem(CLAVE,JSON.stringify(d.slice(-MAXIMO)));}catch(e){}}
    pintar();
  }
  document.addEventListener('click',abrir);
  document.addEventListener('auxclick',abrir);  // botón central: otra pestaña
  document.querySelectorAll('.compartir').forEach(function(b){b.addEventListener('click',function(){
    var a=b.closest('.noticia'), t=a.getAttribute('data-titulo'), u=a.getAttribute('data-enlace');
    window.radarCompartir({title:t,url:u},t+' '+u,b);
  });});

  // Escuchar: lee en voz alta los titulares que se están viendo.
  var voz=document.getElementById('escuchar'), habla=window.speechSynthesis, leyendo=0;
  function visibles(){return articulos.filter(function(a){return !a.classList.contains('oculto');});}
  function callar(){leyendo=0;habla.cancel();voz.textContent='🔊 Escuchar';voz.setAttribute('aria-pressed','false');}
  if(voz&&habla&&window.SpeechSynthesisUtterance){
    voz.classList.remove('oculto');
    voz.addEventListener('click',function(){
      if(leyendo){callar();return;}
      var titulares=visibles().map(function(a){return a.getAttribute('data-titulo');});
      if(!titulares.length){return;}
      habla.cancel(); var turno=leyendo=Date.now();
      voz.textContent='⏹ Parar'; voz.setAttribute('aria-pressed','true');
      titulares.forEach(function(t,i){
        var u=new SpeechSynthesisUtterance(t); u.lang='es-ES';
        if(i===titulares.length-1){u.onend=u.onerror=function(){if(leyendo===turno){callar();}};}
        habla.speak(u);
      });
    });
    window.addEventListener('pagehide',function(){habla.cancel();});
  }

  // Atajos: j/k siguiente y anterior, s guardar, ? ayuda.
  var ayuda=document.getElementById('atajos');
  if(ayuda&&ayuda.showModal){
    var ba=document.getElementById('ver-atajos'); ba.classList.remove('oculto');
    ba.addEventListener('click',function(){ayuda.showModal();});
    document.getElementById('cerrar-atajos').addEventListener('click',function(){ayuda.close();});
  }
  document.addEventListener('keydown',function(ev){
    if(ev.ctrlKey||ev.metaKey||ev.altKey||/^(INPUT|TEXTAREA|SELECT)$/.test(ev.target.tagName)){return;}
    if(ayuda&&ayuda.open){return;}
    var actual=ev.target.closest?ev.target.closest('.noticia'):null;
    if(ev.key==='j'||ev.key==='k'){
      var lista=visibles().filter(function(a){return a.querySelector('h3 a');});
      var i=lista.indexOf(actual)+(ev.key==='j'?1:-1);
      if(i<0||i>=lista.length){return;}
      ev.preventDefault();
      var destino=lista[i].querySelector('h3 a');
      destino.focus({preventScroll:true}); lista[i].scrollIntoView({block:'center'});
    }else if(ev.key==='s'&&actual){ev.preventDefault();actual.querySelector('.guardar').click();}
    else if(ev.key==='?'&&ayuda&&ayuda.showModal){ev.preventDefault();ayuda.showModal();}
  });
  pintar();
})();
"""

JS_JUEGO = """
(function(){
  var datos=JSON.parse(document.getElementById('datos-juego').textContent||'[]');
  var zona=document.getElementById('zona-juego');
  var fuentes=[]; datos.forEach(function(d){if(fuentes.indexOf(d.f)===-1){fuentes.push(d.f);}});
  if(datos.length===0||fuentes.length<4){
    zona.innerHTML='';
    var p=document.createElement('p'); p.className='vacio';
    p.textContent='Todavía no hay titulares suficientes (hacen falta al menos 4 medios distintos). Vuelve tras la próxima edición.';
    zona.appendChild(p); return;
  }
  function barajar(a){for(var i=a.length-1;i>0;i--){var j=Math.floor(Math.random()*(i+1));var t=a[i];a[i]=a[j];a[j]=t;}return a;}
  function leerNum(c){try{return parseInt(localStorage.getItem(c)||'0',10)||0;}catch(e){return 0;}}
  var puntos=0, racha=0, record=leerNum('radar-juego-record'), jugadas=0;
  var mazo=[], actual=null, respondida=false;
  var elPregunta=document.getElementById('pregunta'), elCat=document.getElementById('categoria-pregunta');
  var elOpciones=document.getElementById('opciones'), elMensaje=document.getElementById('mensaje');
  var elSiguiente=document.getElementById('siguiente');
  function marcador(){
    document.getElementById('puntos').textContent=puntos+' / '+jugadas;
    document.getElementById('racha').textContent=racha;
    document.getElementById('record').textContent=record;
  }
  function opcionesPara(d){
    // Mejor engañar con medios de la misma categoría; si no hay, de otras.
    var misma=[], otras=[];
    fuentes.forEach(function(f){
      if(f===d.f)return;
      var deCat=datos.some(function(x){return x.f===f&&x.c===d.c;});
      (deCat?misma:otras).push(f);
    });
    var elegidas=barajar(misma).concat(barajar(otras)).slice(0,3);
    elegidas.push(d.f); return barajar(elegidas);
  }
  function nueva(){
    if(mazo.length===0){mazo=barajar(datos.slice());}
    actual=mazo.pop(); respondida=false;
    elPregunta.textContent='«'+actual.t+'»';
    elCat.textContent=actual.c?('Categoría: '+actual.c):'';
    elMensaje.textContent=''; elSiguiente.classList.add('oculto');
    elOpciones.textContent='';
    opcionesPara(actual).forEach(function(f,i){
      var b=document.createElement('button'); b.type='button'; b.className='opcion';
      var k=document.createElement('kbd'); k.textContent=String(i+1);
      b.appendChild(k); b.appendChild(document.createTextNode(f));
      b.setAttribute('data-fuente',f);
      b.addEventListener('click',function(){responder(b);});
      elOpciones.appendChild(b);
    });
    var primera=elOpciones.querySelector('button'); if(primera){primera.focus();}
  }
  function responder(b){
    if(respondida)return; respondida=true; jugadas++;
    var bien=b.getAttribute('data-fuente')===actual.f;
    elOpciones.querySelectorAll('button').forEach(function(o){
      o.disabled=true;
      if(o.getAttribute('data-fuente')===actual.f){o.classList.add('bien');}
    });
    if(bien){
      puntos++; racha++;
      if(racha>record){record=racha;try{localStorage.setItem('radar-juego-record',String(record));}catch(e){}}
      elMensaje.textContent=(racha>=3?'🔥 ':'✅ ')+'¡Correcto! Era '+actual.f+'. Racha: '+racha+'.';
    }else{
      b.classList.add('mal'); racha=0;
      elMensaje.textContent='❌ No. Era '+actual.f+'.';
    }
    if(/^https?:\\/\\//i.test(actual.e||'')){
      elMensaje.appendChild(document.createTextNode(' '));
      var a=document.createElement('a'); a.href=actual.e; a.target='_blank'; a.rel='noopener noreferrer';
      a.textContent='Leer la noticia'; elMensaje.appendChild(a);
    }
    marcador(); elSiguiente.classList.remove('oculto'); elSiguiente.focus();
  }
  elSiguiente.addEventListener('click',nueva);
  document.addEventListener('keydown',function(ev){
    if(ev.ctrlKey||ev.metaKey||ev.altKey)return;
    if(!respondida&&/^[1-4]$/.test(ev.key)){
      var b=elOpciones.querySelectorAll('button')[parseInt(ev.key,10)-1];
      if(b){ev.preventDefault();responder(b);}
    }else if(respondida&&(ev.key==='n'||((ev.key==='Enter'||ev.key===' ')&&!document.activeElement.closest('a,button')))){
      ev.preventDefault(); nueva();
    }
  });
  marcador(); nueva();
})();
"""

# boletin.html: botón de pantalla completa y quiz interactivo. Las preguntas
# llegan en un JSON embebido (json_para_script) y todo el texto se pone con
# textContent, nunca con innerHTML, así que no puede colarse HTML.
JS_BOLETIN = """
(function(){
  var bp=document.getElementById('boton-pantalla');
  if(bp&&document.documentElement.requestFullscreen){
    bp.classList.remove('oculto');
    bp.addEventListener('click',function(){
      if(document.fullscreenElement){document.exitFullscreen();}
      else{document.documentElement.requestFullscreen().catch(function(){});}
    });
  }
  var nodo=document.getElementById('datos-quiz'); if(!nodo){return;}
  var datos; try{datos=JSON.parse(nodo.textContent||'{}');}catch(e){return;}
  var preguntas=Array.isArray(datos.preguntas)?datos.preguntas:[];
  var CLAVE='radar-quiz';
  function vacio(){return {fecha:datos.fecha,respuestas:{}};}
  // Lo guardado solo vale si es del mismo día y tiene la forma esperada:
  // así la puntuación es "del día" y un valor editado a mano no rompe nada.
  function leer(){try{var d=JSON.parse(localStorage.getItem(CLAVE)||'null');
    if(!d||typeof d!=='object'||d.fecha!==datos.fecha||!d.respuestas||
      typeof d.respuestas!=='object'||Array.isArray(d.respuestas)){return vacio();}
    return d;}catch(e){return vacio();}}
  function escribir(d){try{localStorage.setItem(CLAVE,JSON.stringify(d));}catch(e){}}
  function valida(p,r){return typeof r==='number'&&r>=0&&r<p.opciones.length;}
  function marcador(){
    var d=leer(), aciertos=0, respondidas=0;
    preguntas.forEach(function(p){var r=d.respuestas[p.id];
      if(p.correcta!==null&&valida(p,r)){respondidas++; if(r===p.correcta){aciertos++;}}});
    var a=document.getElementById('quiz-aciertos'), r=document.getElementById('quiz-respondidas');
    if(a){a.textContent=aciertos;} if(r){r.textContent=respondidas;}
  }
  function mostrar(caja,p,elegida){
    caja.querySelectorAll('.opcion').forEach(function(b,i){
      b.disabled=true;
      if(i===elegida){b.setAttribute('aria-pressed','true');}
      if(p.correcta!==null&&i===p.correcta){b.classList.add('bien');}
      else if(i===elegida&&p.correcta!==null){b.classList.add('mal');}
    });
    var msg=caja.querySelector('.quiz-mensaje');
    if(p.correcta===null){msg.textContent='🗳️ Has votado. Esta encuesta no tiene respuesta correcta.';}
    else if(elegida===p.correcta){msg.textContent='✅ ¡Correcto!';}
    else{msg.textContent='❌ No. La respuesta era «'+p.opciones[p.correcta]+'».';}
    if(p.explicacion){var ex=document.createElement('span'); ex.className='quiz-explicacion';
      ex.textContent=' '+p.explicacion; msg.appendChild(ex);}
  }
  function pintar(caja,p){
    var zona=caja.querySelector('.quiz-opciones'); zona.textContent='';
    caja.querySelector('.quiz-mensaje').textContent='';
    p.opciones.forEach(function(texto,i){
      var b=document.createElement('button'); b.type='button'; b.className='opcion';
      b.setAttribute('aria-pressed','false');
      var k=document.createElement('kbd'); k.textContent=String.fromCharCode(65+i);
      b.appendChild(k); b.appendChild(document.createTextNode(String(texto)));
      b.addEventListener('click',function(){
        var d=leer(); if(valida(p,d.respuestas[p.id])){return;}
        d.respuestas[p.id]=i; escribir(d); mostrar(caja,p,i); marcador();
      });
      zona.appendChild(b);
    });
    var r=leer().respuestas[p.id];
    if(valida(p,r)){mostrar(caja,p,r);}
  }
  function pintarTodo(){
    document.querySelectorAll('.quiz[data-indice]').forEach(function(caja){
      var p=preguntas[parseInt(caja.getAttribute('data-indice'),10)];
      if(p&&Array.isArray(p.opciones)){pintar(caja,p);}
    });
    marcador();
  }
  var reiniciar=document.getElementById('quiz-reiniciar');
  if(reiniciar){reiniciar.addEventListener('click',function(){escribir(vacio());pintarTodo();});}
  pintarTodo();
})();
"""


def hash_csp(codigo):
    """Huella 'sha256-…' de un script para la política de seguridad (CSP).

    El navegador calcula la misma huella de cada <script> de la página y
    solo ejecuta los que coinciden. Así, aunque un titular malicioso
    consiguiera colar un <script> o un onerror="…", no se ejecutaría.
    """
    resumen = hashlib.sha256(codigo.encode("utf-8")).digest()
    return "'sha256-" + base64.b64encode(resumen).decode("ascii") + "'"


# Política de seguridad: nada externo salvo imágenes, sin conexiones desde
# JS y solo se ejecutan NUESTROS scripts (por su huella), nunca uno inyectado.
# style-src necesita 'unsafe-inline' por los style="height:…" de la gráfica
# (el CSS no puede ejecutar código). img-src y manifest-src incluyen 'self'
# para el icono y el manifest de la PWA (archivos de la propia web).
CSP = (
    "default-src 'none'; img-src 'self' https: http: data:; "
    "style-src 'unsafe-inline'; "
    "script-src " + " ".join(hash_csp(js) for js in (
        JS_CABECERA, JS_COMUN, JS_FILTROS, JS_GUARDADAS, JS_NOTICIAS,
        JS_JUEGO, JS_BOLETIN, web_palabra.JS_PALABRA)) + "; "
    "manifest-src 'self'; base-uri 'none'; form-action 'none'"
)

COLOR_TEMA = "#b3261e"  # color de la barra del navegador en el móvil

PAGINAS_NAV = (
    ("index.html", "📰 Portada"),
    ("boletin.html", "🗞️ Boletín"),
    ("archivo.html", "🗂️ Hemeroteca"),
    ("estadisticas.html", "📊 Estadísticas"),
    ("juego.html", "🎯 Juegos"),
)
# Descargas y suscripción: en el pie, para que la barra quepa en una línea.
PAGINAS_PIE = (
    ("feed.xml", "📡 Feed"),
    ("semana.epub", "📚 Semana en EPUB"),
)
JUEGOS = (
    ("juego.html", "🎯 Adivina el medio"),
    ("palabra.html", "🔤 La palabra del día"),
)


def pestanas_juegos(activo):
    """Enlaces para pasar de un juego a otro."""
    return ('<nav class="pestanas" aria-label="Juegos">' + "".join(
        f'<a href="{archivo}"' + (' aria-current="true"' if archivo == activo else "")
        + f">{texto}</a>" for archivo, texto in JUEGOS) + "</nav>")


def pagina(titulo, activa, cuerpo, scripts=""):
    """Envuelve el cuerpo con <head>, la barra de navegación y el pie."""
    enlaces = []
    for archivo, texto in PAGINAS_NAV:
        actual = ' aria-current="page"' if archivo == activa else ""
        enlaces.append(f'<a href="{archivo}"{actual}>{texto}</a>')
    pie = []
    for archivo, texto in PAGINAS_PIE:
        # El EPUB no es una página: "download" hace que se descargue.
        extra = (' download type="application/epub+zip"'
                 if archivo.endswith(".epub") else "")
        pie.append(f'<a href="{archivo}"{extra}>{texto}</a>')
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="{CSP}">
<meta name="color-scheme" content="light dark">
<meta name="theme-color" content="{COLOR_TEMA}">
<title>{esc(titulo)}</title>
<link rel="icon" href="{FAVICON}">
<link rel="manifest" href="manifest.webmanifest">
<link rel="alternate" type="application/atom+xml" title="{esc(NOMBRE_PERIODICO)}" href="feed.xml">
<style>{CSS}</style>
<script>{JS_CABECERA}</script>
</head>
<body>
<a class="saltar" href="#contenido">Saltar al contenido</a>
<header class="barra"><div class="envoltura">
<a class="marca" href="index.html">{esc(NOMBRE_PERIODICO)}</a>
<nav class="nav" aria-label="Secciones del sitio">{''.join(enlaces)}</nav>
<button class="boton" id="boton-tema" type="button" aria-label="Cambiar tema claro u oscuro">🌙 Oscuro</button>
</div></header>
<main id="contenido" class="envoltura">
{cuerpo}
</main>
<button type="button" class="arriba oculto" id="arriba" aria-label="Volver arriba">↑</button>
<footer class="pie-pagina envoltura"><p>{' · '.join(pie)}</p>Periódico personal generado automáticamente a partir de feeds públicos.
Los titulares y enlaces pertenecen a sus medios.</footer>
<script>{JS_COMUN}</script>
{scripts}
</body>
</html>
"""


def chips_categorias(conteos, extra=()):
    """Botones de filtro: Todas + una por categoría (+ extras)."""
    total = sum(n for _, _, n in conteos)
    botones = [
        '<button type="button" class="chip" data-filtro="todas" '
        f'aria-pressed="true">Todas<span class="n">{total}</span></button>'
    ]
    for cat_id, titulo, numero in conteos:
        botones.append(
            f'<button type="button" class="chip" data-filtro="{esc(cat_id)}" '
            f'aria-pressed="false">{esc(titulo)}<span class="n">{numero}</span>'
            "</button>"
        )
    for filtro, texto in extra:
        botones.append(
            f'<button type="button" class="chip" data-filtro="{esc(filtro)}" '
            f'aria-pressed="false">{texto}</button>'
        )
    return (
        '<div class="chips" role="group" aria-label="Filtrar por categoría">'
        + "".join(botones) + "</div>"
    )


def caja_buscar(texto_ayuda):
    """Campo de búsqueda en vivo con su etiqueta accesible."""
    return (
        '<label class="saltar" for="buscar">Buscar</label>'
        f'<input class="buscador" id="buscar" type="search" '
        f'placeholder="{esc(texto_ayuda)}" autocomplete="off">'
    )


# --- index.html -------------------------------------------------------------

def html_noticia(noticia, referencia, destacada=False):
    """Tarjeta de una noticia de la portada."""
    clases = "tarjeta noticia filtrable" + (" destacada" if destacada else "")
    atributos = [
        f'class="{clases}"',
        f'data-id="{esc(noticia["id"])}"',
        f'data-cat="{esc(noticia["categoria"])}"',
        f'data-titulo="{esc(noticia["titulo"])}"',
        f'data-fuente="{esc(noticia["fuente"])}"',
        f'data-enlace="{esc(noticia["enlace"] or "")}"',
    ]
    if noticia["seguido"]:
        atributos.append("data-seguido")
    partes = [f"<article {' '.join(atributos)}>"]
    if noticia["imagen"]:
        foto = (f'<img src="{esc(noticia["imagen"])}" alt="" '
                'loading="lazy" decoding="async" referrerpolicy="no-referrer">')
        if noticia["enlace"]:
            # La foto también abre la noticia. Con el teclado y los lectores
            # de pantalla basta el enlace del titular: este no se repite.
            foto = (f'<a href="{esc(noticia["enlace"])}" target="_blank" '
                    f'rel="noopener noreferrer" tabindex="-1" aria-hidden="true">{foto}</a>')
        partes.append(f'<div class="foto">{foto}</div>')
    partes.append('<div class="cuerpo">')
    partes.append(f'<span class="etiqueta">{esc(noticia["categoria_titulo"])}</span>')
    estrella = ""
    if noticia["seguido"]:
        estrella = '<span title="Sigues a alguien de esta noticia">⭐</span> '
    titulo = esc(noticia["titulo"])
    if noticia["enlace"]:
        titulo = (f'<a href="{esc(noticia["enlace"])}" target="_blank" '
                  f'rel="noopener noreferrer">{titulo}</a>')
    partes.append(f"<h3>{estrella}{titulo}</h3>")
    meta = esc(noticia["fuente"])
    if noticia["fecha"]:
        instante = datetime.fromtimestamp(noticia["fecha"], timezone.utc)
        meta += (f' · <time datetime="{rfc3339(instante)}" '
                 f'data-ts="{int(noticia["fecha"])}">'
                 f'{hace_cuanto(noticia["fecha"], referencia)}</time>')
    partes.append(f'<p class="meta">{meta}</p>')
    if noticia["descripcion"]:
        partes.append(f'<p class="desc">{esc(noticia["descripcion"])}</p>')
    compartir = ('<button type="button" class="compartir">📤 Compartir</button>'
                 if noticia["enlace"] else "")
    partes.append(
        f'<div class="pie">{compartir}<button type="button" class="guardar" '
        'aria-pressed="false">🔖 Guardar</button></div>'
    )
    partes.append("</div></article>")
    return "".join(partes)


def html_seccion(seccion):
    """Tarjeta de una sección del boletín (texto saneado + encuestas)."""
    partes = ['<article class="tarjeta seccion">']
    if seccion["imagen"]:
        partes.append(
            f'<div class="foto"><img src="{esc(seccion["imagen"])}" alt="" '
            'loading="lazy" decoding="async" referrerpolicy="no-referrer"></div>'
        )
    partes.append(f'<div class="cuerpo"><h3>{esc(seccion["titulo"])}</h3>')
    if seccion["texto"].strip():
        partes.append(
            f'<div class="texto">{sanear_html_telegram(seccion["texto"].strip())}</div>'
        )
    for encuesta in seccion["encuestas"]:
        partes.append('<div class="encuesta">')
        partes.append(f'<p>📊 {esc(encuesta["pregunta"])}</p><ol>')
        partes.extend(f"<li>{esc(o)}</li>" for o in encuesta["opciones"])
        partes.append("</ol>")
        if encuesta["correcta"] is not None:
            respuesta = esc(encuesta["opciones"][encuesta["correcta"]])
            explicacion = (f' — {esc(encuesta["explicacion"])}'
                           if encuesta["explicacion"] else "")
            partes.append(f"<details><summary>Ver respuesta</summary>"
                          f"<b>{respuesta}</b>{explicacion}</details>")
        partes.append("</div>")
    partes.append("</div></article>")
    return "".join(partes)


def html_portada(categorias, secciones, ahora_local):
    """Construye index.html completo."""
    referencia = ahora_local.timestamp()
    momento = NOMBRES_MOMENTO[momento_de(ahora_local)]
    total = sum(len(c["noticias"]) for c in categorias)
    texto_total = "1 noticia" if total == 1 else f"{total} noticias"

    partes = [
        '<section class="cabecera principal">',
        f"<h1>{esc(NOMBRE_PERIODICO)}</h1>",
        f'<p class="fecha">{esc(fecha_larga(ahora_local, mayuscula=True))}</p>',
        f'<span class="edicion">Edición de {momento} · {ahora_local:%H:%M} · '
        f"{texto_total}"
        + (' · <a href="#boletin">ir al boletín ↓</a>' if total and secciones else "")
        + "</span>",
        "</section>",
        # Lista de lectura: la rellena el JS desde localStorage.
        '<section class="lectura oculto" id="lectura" aria-labelledby="titulo-lectura">'
        '<h2 id="titulo-lectura">🔖 Mi lista de lectura</h2>'
        '<ul id="lista-lectura"></ul>'
        '<button type="button" class="quitar" id="vaciar-lectura">Vaciar lista</button>'
        "</section>",
    ]

    if total:
        conteos = [(c["id"], c["titulo"], len(c["noticias"]))
                   for c in categorias if c["noticias"]]
        extra = [("sinleer", 'Sin leer<span class="n" id="n-sinleer">0</span>'),
                 ("guardadas", '🔖 Guardadas<span class="n" id="n-guardadas">0</span>')]
        if any(n["seguido"] for c in categorias for n in c["noticias"]):
            extra.insert(0, ("seguidos", "⭐ Seguidos"))
        partes.append('<div class="herramientas" id="noticias">')
        partes.append(caja_buscar("Buscar en esta edición… (pulsa / )"))
        partes.append(chips_categorias(conteos, extra))
        partes.append(
            '<div class="fila-herramientas">'
            '<p class="contador" id="contador" aria-live="polite"></p>'
            # Los dos botones los enseña el JS si el navegador puede usarlos.
            '<button type="button" class="boton oculto" id="escuchar" '
            'aria-pressed="false">🔊 Escuchar</button>'
            '<button type="button" class="boton oculto" id="ver-atajos">⌨️ Atajos</button>'
            "</div></div>"
            '<dialog class="atajos" id="atajos" aria-labelledby="titulo-atajos">'
            '<h2 id="titulo-atajos">Atajos de teclado</h2>'
            "<p><kbd>j</kbd>noticia siguiente</p><p><kbd>k</kbd>noticia anterior</p>"
            "<p><kbd>Intro</kbd>abrir la noticia</p><p><kbd>s</kbd>guardar para luego</p>"
            "<p><kbd>/</kbd>buscar</p><p><kbd>?</kbd>esta ayuda</p>"
            '<button type="button" class="boton" id="cerrar-atajos">Cerrar</button></dialog>'
        )
        partes.append('<p class="vacio oculto" id="sin-resultados">'
                      "Nada coincide con la búsqueda.</p>")
        for categoria in categorias:
            if not categoria["noticias"]:
                continue
            numero = len(categoria["noticias"])
            partes.append(
                f'<section class="bloque grupo" id="cat-{esc(categoria["id"])}">'
                f'<h2>{esc(categoria["titulo"])}<span class="n">{numero}</span></h2>'
                '<div class="rejilla">'
            )
            for posicion, noticia in enumerate(categoria["noticias"]):
                # La primera noticia con foto de cada categoría va destacada.
                destacada = posicion == 0 and bool(noticia["imagen"])
                partes.append(html_noticia(noticia, referencia, destacada))
            partes.append("</div></section>")
    else:
        partes.append('<p class="vacio">No hay noticias nuevas en esta edición. '
                      'Echa un vistazo a la <a href="archivo.html">hemeroteca</a>.</p>')

    if secciones:
        partes.append('<section class="bloque" id="boletin" aria-labelledby="titulo-boletin">'
                      '<h2 id="titulo-boletin">Boletín<span class="n">'
                      '<a href="boletin.html">a pantalla completa y con quiz →</a>'
                      '</span></h2><div class="columnas">')
        partes.extend(html_seccion(s) for s in secciones)
        partes.append("</div></section>")

    # La lista de lectura vive en el navegador: también hace falta su script
    # cuando esta edición no trae noticias. Los demás, en cambio, no.
    scripts = f"<script>{JS_GUARDADAS}</script>"
    if total:
        # Primero las leídas: el filtro "Sin leer" mira la marca que ponen.
        scripts += f"<script>{JS_NOTICIAS}</script><script>{JS_FILTROS}</script>"
    titulo = f"{NOMBRE_PERIODICO} · {fecha_larga(ahora_local)}"
    return pagina(titulo, "index.html", "\n".join(partes), scripts)


# --- archivo.html -----------------------------------------------------------

def html_grafica(entradas, ahora_local):
    """Barras CSS con las noticias por día; cada una lleva a su día."""
    dias = dias_de_grafica(min(e["visto"].date() for e in entradas),
                           ahora_local.date(), DIAS_ARCHIVO)
    cuenta = {dia: 0 for dia in dias}
    for entrada in entradas:
        dia = entrada["visto"].date()
        if dia in cuenta:
            cuenta[dia] += 1
    maximo = max(cuenta.values()) or 1
    columnas = []
    for dia in dias:
        numero = cuenta[dia]
        alto = round(100 * numero / maximo, 1)
        texto = f"{dia.day} de {MESES[dia.month - 1]}: {numero}"
        barra = f'<span class="valor" style="height:{alto}%"></span>'
        if numero:
            columnas.append(f'<a class="col" href="#dia-{dia.isoformat()}" title="{esc(texto)}" '
                            f'aria-label="{esc(texto)}">{barra}</a>')
        else:
            columnas.append(f'<div class="col" title="{esc(texto)}">{barra}</div>')
    descripcion = (f"Noticias por día en los últimos {len(dias)} días; "
                   f"máximo {max(cuenta.values())} en un día. Ir a un día:")
    return (
        f'<nav class="grafica" aria-label="{esc(descripcion)}">'
        + "".join(columnas) + "</nav>"
        f'<div class="ejes" aria-hidden="true"><span>{dias[0].day}/{dias[0].month}'
        f"</span><span>hoy</span></div>"
    )


def html_archivo(entradas, titulos, ahora_local):
    """Construye archivo.html: hemeroteca agrupada por día."""
    partes = [
        '<section class="cabecera">',
        "<h1>Hemeroteca</h1>",
        f'<p class="fecha">Lo que pasó por el radar en los últimos {DIAS_ARCHIVO} días</p>',
        "</section>",
    ]
    if not entradas:
        partes.append('<p class="vacio">El historial está vacío o no tiene noticias '
                      f"de los últimos {DIAS_ARCHIVO} días.</p>")
        return pagina("Hemeroteca · " + NOMBRE_PERIODICO, "archivo.html",
                      "\n".join(partes))

    partes.append(html_grafica(entradas, ahora_local))
    conteos = {}
    for entrada in entradas:
        conteos[entrada["categoria"]] = conteos.get(entrada["categoria"], 0) + 1
    # Orden de las categorías: el del radar si existe; si no, alfabético.
    orden = list(titulos)
    lista_conteos = sorted(
        ((c, titulo_de_categoria(c, titulos), n) for c, n in conteos.items()),
        key=lambda t: (orden.index(t[0]) if t[0] in orden else len(orden), t[1]),
    )
    partes.append('<div class="herramientas">')
    partes.append(caja_buscar("Buscar titulares o medios… (pulsa / )"))
    partes.append(chips_categorias(lista_conteos))
    partes.append('<p class="contador" id="contador" aria-live="polite"></p></div>')
    partes.append('<p class="vacio oculto" id="sin-resultados">'
                  "Nada coincide con la búsqueda.</p>")

    por_dia = {}
    for entrada in entradas:
        por_dia.setdefault(entrada["visto"].date(), []).append(entrada)
    for dia in sorted(por_dia, reverse=True):
        lista = por_dia[dia]
        partes.append(f'<section class="bloque grupo dia" id="dia-{dia.isoformat()}"><h2>{esc(fecha_larga(dia, mayuscula=True))} '
                      f'<span class="meta">({len(lista)})</span></h2><ul class="lista">')
        for entrada in lista:
            titulo = esc(entrada["titulo"])
            if entrada["enlace"]:
                titulo = (f'<a href="{esc(entrada["enlace"])}" target="_blank" '
                          f'rel="noopener noreferrer">{titulo}</a>')
            categoria = titulo_de_categoria(entrada["categoria"], titulos)
            partes.append(
                f'<li class="filtrable" data-cat="{esc(entrada["categoria"])}">'
                f'<div class="titular">{titulo}</div>'
                f'<p class="meta">{esc(entrada["fuente"])} · {esc(categoria)} · '
                f'<time datetime="{rfc3339(entrada["visto"])}">'
                f'{entrada["visto"]:%H:%M}</time></p></li>'
            )
        partes.append("</ul></section>")
    scripts = f"<script>{JS_FILTROS}</script>"
    return pagina("Hemeroteca · " + NOMBRE_PERIODICO, "archivo.html",
                  "\n".join(partes), scripts)


# --- juego.html -------------------------------------------------------------

def titulares_juego(categorias, entradas, titulos):
    """Titulares para el juego: los del radar y, si faltan, del historial."""
    vistos = set()
    titulares = []

    def anadir(titulo, fuente, categoria, enlace):
        clave = titulo.lower()
        if clave in vistos or len(titulares) >= MAX_JUEGO:
            return
        vistos.add(clave)
        titulares.append({"t": titulo, "f": fuente, "c": categoria,
                          "e": enlace or ""})

    for categoria in categorias:
        for noticia in categoria["noticias"]:
            anadir(noticia["titulo"], noticia["fuente"],
                   categoria["titulo"], noticia["enlace"])
    fuentes = {t["f"] for t in titulares}
    if len(titulares) < 20 or len(fuentes) < 4:
        for entrada in entradas:
            anadir(entrada["titulo"], entrada["fuente"],
                   titulo_de_categoria(entrada["categoria"], titulos),
                   entrada["enlace"])
    return titulares


def html_juego(titulares):
    """Construye juego.html con los titulares embebidos como JSON."""
    cuerpo = f"""
<section class="cabecera">
<h1>Adivina el medio</h1>
<p class="fecha">¿Qué medio publicó este titular? Responde con el ratón o con las teclas 1-4.</p>
</section>
{pestanas_juegos("juego.html")}
<div class="juego">
<div class="marcador" aria-live="polite">
<div>Aciertos<b id="puntos">0</b></div>
<div>Racha<b id="racha">0</b></div>
<div>Récord<b id="record">0</b></div>
</div>
<div id="zona-juego">
<p class="meta" id="categoria-pregunta"></p>
<p class="pregunta" id="pregunta" aria-live="polite">Cargando titulares…</p>
<div class="opciones" id="opciones" role="group" aria-label="Posibles medios"></div>
<p class="mensaje" id="mensaje" role="status" aria-live="polite"></p>
<button type="button" class="boton oculto" id="siguiente">Siguiente titular (Intro) →</button>
</div>
</div>
<script type="application/json" id="datos-juego">{json_para_script(titulares)}</script>
"""
    return pagina("Adivina el medio · " + NOMBRE_PERIODICO, "juego.html", cuerpo,
                  f"<script>{JS_JUEGO}</script>")


# --- feed.xml ---------------------------------------------------------------

def _xml(texto):
    """Quita caracteres que XML 1.0 no permite."""
    return _NO_XML.sub("", str(texto or ""))


def generar_feed(categorias, entradas, ahora_local):
    """Devuelve el feed Atom (bytes UTF-8) con xml.etree.

    Usa las noticias del radar; si no hay ninguna, las últimas
    MAX_FEED_HISTORIAL del historial.
    """
    ET.register_namespace("", ATOM)

    def sub(padre, etiqueta, texto=None, **atributos):
        nodo = ET.SubElement(padre, f"{{{ATOM}}}{etiqueta}", atributos)
        if texto is not None:
            nodo.text = _xml(texto)
        return nodo

    elementos = []  # (titulo, enlace, fuente, categoria, fecha, resumen)
    for categoria in categorias:
        for noticia in categoria["noticias"]:
            fecha = (datetime.fromtimestamp(noticia["fecha"], timezone.utc)
                     if noticia["fecha"] else ahora_local)
            elementos.append((noticia["titulo"], noticia["enlace"],
                              noticia["fuente"], categoria["titulo"], fecha,
                              noticia["descripcion"]))
    if not elementos:
        for entrada in entradas[:MAX_FEED_HISTORIAL]:
            elementos.append((entrada["titulo"], entrada["enlace"],
                              entrada["fuente"], entrada["categoria"],
                              entrada["visto"], ""))

    raiz = ET.Element(f"{{{ATOM}}}feed",
                      {"{http://www.w3.org/XML/1998/namespace}lang": "es"})
    sub(raiz, "title", NOMBRE_PERIODICO + " · periódico personal")
    sub(raiz, "subtitle", "Noticias seleccionadas por el radar")
    sub(raiz, "id", ID_FEED)
    actualizado = max([e[4] for e in elementos], default=ahora_local)
    sub(raiz, "updated", rfc3339(actualizado))
    autor = sub(raiz, "author")
    sub(autor, "name", NOMBRE_PERIODICO)
    sub(raiz, "link", rel="alternate", type="text/html", href="index.html")
    sub(raiz, "generator", "web.py del Agente de noticias")

    ids_usados = set()
    for titulo, enlace, fuente, categoria, fecha, resumen in elementos:
        entrada = sub(raiz, "entry")
        sub(entrada, "title", titulo)
        # El id debe ser único y estable: la URL si existe; si no, un tag:.
        id_entrada = enlace or f"tag:radar-personal.invalid,2026:{identificador(titulo, fuente)}"
        while id_entrada in ids_usados:
            id_entrada = f"tag:radar-personal.invalid,2026:{identificador(id_entrada, titulo, fuente)}"
        ids_usados.add(id_entrada)
        sub(entrada, "id", id_entrada)
        sub(entrada, "updated", rfc3339(fecha))
        sub(entrada, "published", rfc3339(fecha))
        if enlace:
            sub(entrada, "link", rel="alternate", href=_xml(enlace))
        autor = sub(entrada, "author")
        sub(autor, "name", fuente)
        sub(entrada, "category", term=_xml(categoria))
        if resumen:
            sub(entrada, "summary", resumen, type="text")

    ET.indent(raiz)
    return ET.tostring(raiz, encoding="utf-8", xml_declaration=True)


# --- datos.json -------------------------------------------------------------

def generar_datos(categorias, secciones, ahora_local):
    """Diccionario de datos.json (radar + secciones con campos útiles)."""
    return {
        "version": 1,
        "generado": ahora_local.isoformat(timespec="seconds"),
        "momento": momento_de(ahora_local),
        "categorias": [
            {
                "id": c["id"],
                "titulo": c["titulo"],
                "noticias": [
                    {clave: n[clave] for clave in (
                        "titulo", "enlace", "fuente", "categoria", "fecha",
                        "descripcion", "imagen", "seguido")}
                    for n in c["noticias"]
                ],
            }
            for c in categorias
        ],
        "secciones": [
            {
                "id": s["id"],
                "titulo": s["titulo"],
                "texto": s["texto"],  # HTML de Telegram sin sanear
                "texto_plano": texto_plano_telegram(s["texto"]),
                "imagen": s["imagen"],
                "encuestas": s["encuestas"],
            }
            for s in secciones
        ],
    }


# --- Función principal ------------------------------------------------------

def _escribir(ruta, contenido):
    """Escribe con archivo temporal y os.replace (nunca queda a medias)."""
    temporal = ruta + ".tmp"
    modo = "wb" if isinstance(contenido, bytes) else "w"
    # errors="replace": si un texto trae un carácter imposible de guardar en
    # UTF-8 (un "surrogate" suelto de alguna API), se cambia por "?" en vez
    # de que falle la web entera.
    opciones = {} if isinstance(contenido, bytes) else {
        "encoding": "utf-8", "newline": "\n", "errors": "replace"}
    with open(temporal, modo, **opciones) as archivo:
        archivo.write(contenido)
    os.replace(temporal, ruta)


def generar_sitio(carpeta, radar, resultados_secciones=None, registro=None,
                  ahora=None):
    """Genera los archivos de la web en `carpeta` y devuelve sus rutas.

    - radar: dict de noticias.construir_radar (puede venir vacío o None).
    - resultados_secciones: lista de motor_secciones.ejecutar (o None).
    - registro: historial {"version", "noticias"} (o None): solo se lee.
    - ahora: datetime local de la edición (por defecto, el momento actual).
    """
    # Se importa aquí (y no arriba) porque web_extras a su vez importa web:
    # así ninguno de los dos necesita al otro mientras se está cargando.
    import web_extras

    # Para las horas del historial: sin `ahora` (o sin zona) se usa la zona
    # del sistema, que respeta el horario de verano; con zona, esa zona.
    zona = ahora.tzinfo if ahora is not None and ahora.tzinfo is not None else None
    ahora_local = a_local(ahora)
    categorias = categorias_del_radar(radar)
    secciones = secciones_web(resultados_secciones)
    entradas = entradas_historial(registro, ahora_local, zona=zona)
    titulos = {c["id"]: c["titulo"] for c in categorias}

    os.makedirs(carpeta, exist_ok=True)
    archivos = {
        "index.html": html_portada(categorias, secciones, ahora_local),
        "archivo.html": html_archivo(entradas, titulos, ahora_local),
        "juego.html": html_juego(titulares_juego(categorias, entradas, titulos)),
        "feed.xml": generar_feed(categorias, entradas, ahora_local),
        "datos.json": json.dumps(generar_datos(categorias, secciones, ahora_local),
                                 ensure_ascii=False, indent=1),
    }
    archivos.update(web_extras.generar_extras(registro, secciones, titulos,
                                              ahora_local, zona))
    rutas = []
    for nombre, contenido in archivos.items():
        ruta = os.path.join(carpeta, nombre)
        _escribir(ruta, contenido)
        rutas.append(ruta)
    return rutas


# --- Uso desde la línea de comandos -----------------------------------------

RADAR_VACIO = {
    "categorias": [],
    "resumen": {"fuentes_consultadas": 0, "con_error": 0},
    "avisos": [],
    "dormidas": [],
}


def leer_json(ruta):
    """Lee un JSON solo para consultarlo. Devuelve (datos, problema)."""
    try:
        with open(ruta, encoding="utf-8") as archivo:
            return json.load(archivo), None
    except FileNotFoundError:
        return None, f"no existe '{ruta}'"
    except (OSError, ValueError) as error:
        return None, f"no se pudo leer '{ruta}': {error}"


def main(argumentos=None):
    """Genera la web en local desde el historial y/o un datos.json previo."""
    parser = argparse.ArgumentParser(
        description="Genera la web estática del periódico personal."
    )
    parser.add_argument("--salida", default="publico",
                        help="carpeta donde se escribe la web (por defecto: publico)")
    parser.add_argument("--historial",
                        help="carpeta del historial para la hemeroteca (solo se lee)")
    parser.add_argument("--datos",
                        help="datos.json de una generación anterior (radar y secciones)")
    opciones = parser.parse_args(argumentos)

    registro = None
    if opciones.historial:
        # Se importa aquí y no arriba porque historial.py necesita feedparser
        # (a través de fuentes.py) y el resto de la web no. cargar() solo lee.
        import historial

        if historial.existe(opciones.historial):
            registro = historial.cargar(opciones.historial)
        else:
            print(f"Aviso: no existe '{opciones.historial}'; "
                  "la hemeroteca saldrá vacía.")

    radar, secciones = RADAR_VACIO, None
    if opciones.datos:
        datos, problema = leer_json(opciones.datos)
        if problema or not isinstance(datos, dict):
            print(f"Error: {problema or 'datos.json no tiene el formato esperado'}.")
            return 1
        categorias = datos.get("categorias") or []
        secciones = datos.get("secciones") or []
        if not isinstance(categorias, list) or not isinstance(secciones, list):
            print("Error: datos.json no tiene el formato esperado.")
            return 1
        radar = {"categorias": categorias}

    rutas = generar_sitio(opciones.salida, radar, secciones, registro)
    for ruta in rutas:
        print(f"Escrito: {ruta}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
