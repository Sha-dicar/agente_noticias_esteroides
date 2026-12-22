"""Bulos desmentidos hoy: últimas verificaciones de medios españoles.

Fuentes (RSS públicos, sin clave), comprobadas con comprobar_feeds.py:
- Maldita.es (https://maldita.es/desinfo/feed/): reúne sus desmentidos de
  /desinfo/ y /malditobulo/. No usamos el feed general (https://maldita.es/feed/)
  porque trae los artículos completos y supera el límite de 4 MB de descarga.
- EFE Verifica (https://verifica.efe.com/feed/): solo las etiquetadas como
  "Verificaciones".
- Newtral (https://www.newtral.es/feed/): solo las etiquetadas como "Fakes" o
  "Bulos". Su servidor devuelve HTTP 403 al User-Agent del proyecto, así que
  NO está activada por defecto; se puede probar poniendo en config.json →
  secciones → bulos → "fuentes": ["maldita", "efe", "newtral"].

Se muestran hasta 4 verificaciones de las últimas 24 horas, repartidas por
turnos entre medios para que no salgan todas del mismo. Si no hay ninguna, la
sección no sale.
"""

import calendar
import io
import unicodedata
from datetime import date, datetime

import feedparser

from secciones import comun


ID = "bulos"
TITULO = "🕵️ Bulos desmentidos hoy"
DESCRIPCION = "Últimas verificaciones de Maldita y EFE Verifica (24 h)"
MOMENTOS = ("tarde",)
ORDEN = 42

MAXIMO = 4
HORAS_POR_DEFECTO = 24
MAXIMO_TITULAR = 150

# Cada fuente: nombre visible, URL del feed y cómo reconocer un desmentido.
# Una entrada vale si su enlace contiene alguna de las "rutas" o si tiene
# alguna de las "etiquetas" (comparadas sin mayúsculas ni tildes).
FUENTES = {
    "maldita": {
        "nombre": "Maldita.es",
        "url": "https://maldita.es/desinfo/feed/",
        "rutas": ("/malditobulo/", "/desinfo/"),
        "etiquetas": (),
    },
    "efe": {
        "nombre": "EFE Verifica",
        "url": "https://verifica.efe.com/feed/",
        "rutas": (),
        "etiquetas": ("verificaciones",),
    },
    "newtral": {
        "nombre": "Newtral",
        "url": "https://www.newtral.es/feed/",
        "rutas": ("/bulo/",),
        "etiquetas": ("fakes", "bulos", "fact check"),
    },
}
FUENTES_POR_DEFECTO = ("maldita", "efe")
# Comienzos de titular (sin tildes) de artículos explicativos que estos feeds
# mezclan con los desmentidos: "Qué sabemos del SMS de GLS..." cuenta un
# hecho real (una estafa, un ciberataque), no desmiente un bulo.
INICIOS_NO_DESMENTIDO = ("que sabemos", "lo que sabemos")


def normalizar(texto):
    """Minúsculas y sin tildes."""
    texto = unicodedata.normalize("NFKD", str(texto or "").lower())
    return "".join(c for c in texto if not unicodedata.combining(c)).strip()


def fuentes_pedidas(opciones):
    """IDs de fuentes de opciones["fuentes"] que existan, o las de por defecto."""
    pedidas = opciones.get("fuentes") if isinstance(opciones, dict) else None
    if not isinstance(pedidas, list):
        return list(FUENTES_POR_DEFECTO)
    validas = []
    for pedida in pedidas:
        clave = normalizar(pedida) if isinstance(pedida, str) else ""
        if clave in FUENTES and clave not in validas:
            validas.append(clave)
    return validas or list(FUENTES_POR_DEFECTO)


def horas_pedidas(opciones):
    """Ventana de horas (1 a 72); por defecto 24."""
    try:
        horas = int((opciones or {}).get("horas", HORAS_POR_DEFECTO))
    except (TypeError, ValueError, AttributeError, OverflowError):
        # OverflowError: int(float("inf")).
        return HORAS_POR_DEFECTO
    return max(1, min(72, horas))


def es_desmentido(entrada, fuente):
    """True si la entrada del feed es una verificación según la fuente."""
    titulo = normalizar(entrada.get("title")).lstrip("¿¡\"'«“ ")
    if titulo.startswith(INICIOS_NO_DESMENTIDO):
        return False
    if not fuente["rutas"] and not fuente["etiquetas"]:
        return True
    enlace = str(entrada.get("link") or "")
    if any(ruta in enlace for ruta in fuente["rutas"]):
        return True
    etiquetas = set()
    for etiqueta in entrada.get("tags") or []:
        if isinstance(etiqueta, dict):
            etiquetas.add(normalizar(etiqueta.get("term")))
    return any(e in etiquetas for e in fuente["etiquetas"])


def leer_entradas(texto, fuente):
    """Convierte el RSS en [{"titulo", "enlace", "fecha", "medio"}]."""
    if not isinstance(texto, str) or not texto.strip():
        return []
    try:
        # BytesIO y no la cadena: si feedparser recibe algo que parece una URL
        # o una ruta, la descargaría o abriría. Así solo lee lo descargado.
        feed = feedparser.parse(io.BytesIO(texto.encode("utf-8")))
    except Exception:  # feedparser casi nunca falla, pero por si acaso
        return []
    entradas = []
    for entrada in getattr(feed, "entries", []) or []:
        titulo = " ".join(str(entrada.get("title") or "").split())
        enlace = entrada.get("link")
        fecha = entrada.get("published_parsed") or entrada.get("updated_parsed")
        if not titulo or not comun.url_segura(enlace) or not fecha:
            continue
        if not es_desmentido(entrada, fuente):
            continue
        try:
            # published_parsed viene en UTC: timegm lo pasa a segundos.
            segundos = calendar.timegm(fecha)
        except (TypeError, ValueError, OverflowError):
            continue
        entradas.append({"titulo": titulo, "enlace": enlace,
                         "fecha": segundos, "medio": fuente["nombre"]})
    return entradas


def recientes(entradas, ahora_segundos, horas):
    """Las de las últimas `horas` (tolera 1 h de reloj adelantado)."""
    desde = ahora_segundos - horas * 3600
    return [e for e in entradas if desde <= e["fecha"] <= ahora_segundos + 3600]


def repartir(por_medio):
    """Elige hasta MAXIMO por turnos entre medios, la más reciente primero."""
    colas = [sorted(lista, key=lambda e: -e["fecha"]) for lista in por_medio if lista]
    elegidas = []
    vistos = set()
    while colas and len(elegidas) < MAXIMO:
        for cola in list(colas):
            while cola:
                entrada = cola.pop(0)
                clave = (entrada["enlace"], normalizar(entrada["titulo"]))
                if clave[0] in vistos or clave[1] in vistos:
                    continue  # el mismo desmentido en dos feeds
                vistos.update(clave)
                elegidas.append(entrada)
                break
            if not cola:
                colas.remove(cola)
            if len(elegidas) == MAXIMO:
                break
    elegidas.sort(key=lambda e: -e["fecha"])
    return elegidas


def hace_cuanto(segundos):
    """'hace 3 h' o 'hace 25 min'."""
    minutos = max(0, int(segundos // 60))
    if minutos < 60:
        return f"hace {minutos} min"
    return f"hace {minutos // 60} h"


def linea(entrada, ahora_segundos):
    """'• titular enlazado — Maldita.es · hace 3 h'."""
    titular = comun.recortar(entrada["titulo"], MAXIMO_TITULAR)
    cuando = hace_cuanto(ahora_segundos - entrada["fecha"])
    return (f"• {comun.enlace(entrada['enlace'], titular)} — "
            f"<i>{comun.escapar(entrada['medio'])} · {cuando}</i>")


def segundos_de(ahora):
    """Segundos UTC de `ahora`, o los de este momento si no vale.

    astimezone() pone la zona del sistema si `ahora` no la trae; así
    timestamp() da los segundos UTC correctos para comparar con el feed. En
    Windows falla (OSError) con fechas anteriores a 1970: por eso el try.
    """
    if isinstance(ahora, datetime):
        try:
            return ahora.astimezone().timestamp()
        except (OverflowError, OSError, ValueError):
            pass
    return datetime.now().timestamp()


def generar(ctx):
    """Hasta 4 desmentidos recientes, o None si no hay ninguno."""
    if not isinstance(ctx.get("hoy"), date):
        return None
    ahora_segundos = segundos_de(ctx.get("ahora"))
    opciones = ctx.get("opciones") or {}
    horas = horas_pedidas(opciones)

    avisos = []
    por_medio = []
    for clave in fuentes_pedidas(opciones):
        fuente = FUENTES[clave]
        texto, motivo = ctx["descargar_texto"](fuente["url"])
        if motivo:
            avisos.append(f"{fuente['nombre']}: {motivo}")
            continue
        por_medio.append(recientes(leer_entradas(texto, fuente), ahora_segundos, horas))
    elegidas = repartir(por_medio)
    if not elegidas:
        return {"texto": None, "avisos": avisos} if avisos else None
    lineas = [linea(e, ahora_segundos) for e in elegidas]
    return {"texto": "\n".join(lineas), "avisos": avisos}
