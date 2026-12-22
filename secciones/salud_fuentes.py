"""Salud de las fuentes: qué feeds fallan, duermen o se han callado (lunes mañana).

No usa la red. Junta tres señales:
- `radar["avisos"]`: fuentes que han dado error al descargarse hoy;
- `radar["dormidas"]`: fuentes que descargan bien pero no publican hace
  más de 60 días;
- el historial: fuentes que antes entregaban noticias y llevan 14 días o más
  sin entregar ninguna (quizá cambió el feed o todo lo filtramos). Las
  noticias de Google News no cuentan: su "fuente" es el medio que la publicó,
  no un feed nuestro que se pueda revisar.
`config.json` no llega a las secciones, así que solo se usan radar e historial.
Si todo está bien la sección no sale.
"""

import urllib.parse
from collections import Counter
from datetime import datetime, timezone

from secciones import comun


ID = "salud_fuentes"
TITULO = "🩺 Salud de las fuentes"
DESCRIPCION = "Lunes mañana: fuentes con error, dormidas o calladas hace 14 días"
MOMENTOS = ("manana",)
ORDEN = 99
DIAS_SEMANA = (0,)

DIAS_SILENCIO = 14
# Las entregas más antiguas no cuentan (el historial recuerda más días): así se
# deja de avisar de fuentes que seguramente ya quitamos de config.json.
DIAS_OLVIDO = 90
# Una fuente que entregó 1 o 2 noticias sueltas no "se ha callado": nunca
# fue habitual.
MINIMO_ENTREGAS = 3
MAXIMO_POR_GRUPO = 6
MAXIMO_MOTIVO = 70


def texto(valor):
    """Texto limpio, o "" si el valor no es texto."""
    return " ".join(valor.split()) if isinstance(valor, str) else ""


def lista_de_dicts(valor):
    """Solo los diccionarios de una lista (o [] si no es lista)."""
    return [x for x in valor if isinstance(x, dict)] if isinstance(valor, list) else []


def fecha_visto(entrada):
    """Convierte el campo 'visto' (ISO UTC) en datetime con zona, o None."""
    try:
        visto = datetime.fromisoformat(str(entrada.get("visto")))
    except (TypeError, ValueError):
        return None
    if visto.tzinfo is None:
        visto = visto.replace(tzinfo=timezone.utc)
    return visto


def es_de_google_news(entrada):
    """True si la entrada del historial llegó por Google News (por su enlace)."""
    enlace = entrada.get("clave_enlace")
    if not isinstance(enlace, str):
        return False
    try:
        host = urllib.parse.urlsplit(enlace).hostname or ""
    except ValueError:
        return False
    return host == "news.google.com"


def con_categoria(fuente, categoria):
    """'Fuente (categoría)' escapado, o solo la fuente si no hay categoría."""
    resultado = f"<b>{comun.escapar(fuente)}</b>"
    if categoria:
        resultado += f" ({comun.escapar(categoria)})"
    return resultado


def acotar(lineas):
    """Corta un grupo largo y añade '… y N más' para no llenar el mensaje."""
    if len(lineas) <= MAXIMO_POR_GRUPO:
        return lineas
    sobran = len(lineas) - MAXIMO_POR_GRUPO
    return lineas[:MAXIMO_POR_GRUPO] + [f"   … y {sobran} más"]


def lineas_con_error(radar):
    """'❌ Fuente (cat): motivo' por cada fuente que falló hoy (sin repetir)."""
    lineas, vistas = [], set()
    for aviso in lista_de_dicts(radar.get("avisos")):
        fuente = texto(aviso.get("fuente"))
        if not fuente or fuente in vistas:
            continue
        vistas.add(fuente)
        motivo = comun.recortar(texto(aviso.get("motivo")) or "error", MAXIMO_MOTIVO)
        lineas.append(f"❌ {con_categoria(fuente, texto(aviso.get('categoria')))}: "
                      f"{comun.escapar(motivo)}")
    return lineas, vistas


def lineas_dormidas(radar):
    """'💤 Fuente (cat): 90 días sin publicar' por cada fuente dormida."""
    lineas, vistas = [], set()
    for dormida in lista_de_dicts(radar.get("dormidas")):
        fuente = texto(dormida.get("fuente"))
        if not fuente or fuente in vistas:
            continue
        vistas.add(fuente)
        dias = dormida.get("dias")
        cuanto = (f"{dias} días sin publicar"
                  if isinstance(dias, int) and not isinstance(dias, bool)
                  else "sin publicar hace tiempo")
        lineas.append(f"💤 {con_categoria(fuente, texto(dormida.get('categoria')))}: {cuanto}")
    return lineas, vistas


def fuentes_activas(radar):
    """Nombres de las fuentes que traen alguna noticia en el radar de hoy."""
    activas = set()
    for categoria in lista_de_dicts(radar.get("categorias")):
        for noticia in lista_de_dicts(categoria.get("noticias")):
            if texto(noticia.get("fuente")):
                activas.add(texto(noticia.get("fuente")))
    return activas


def lineas_calladas(registro, ahora, ya_contadas):
    """'🔇 Fuente (cat): última noticia hace 20 días' desde el historial."""
    ultima = {}
    categoria_de = {}
    entregas = Counter()
    entradas = registro.get("noticias") if isinstance(registro, dict) else None
    for entrada in lista_de_dicts(entradas):
        fuente = texto(entrada.get("fuente"))
        visto = fecha_visto(entrada)
        if not fuente or visto is None or es_de_google_news(entrada):
            continue
        if (ahora - visto).days > DIAS_OLVIDO:
            continue
        entregas[fuente] += 1
        if fuente not in ultima or visto > ultima[fuente]:
            ultima[fuente] = visto
            categoria_de[fuente] = texto(entrada.get("categoria"))
    calladas = []
    for fuente, visto in ultima.items():
        dias = (ahora - visto).days
        if (dias >= DIAS_SILENCIO and entregas[fuente] >= MINIMO_ENTREGAS
                and fuente not in ya_contadas):
            calladas.append((dias, fuente))
    # Primero las que llevan más tiempo calladas; a igualdad, alfabético.
    calladas.sort(key=lambda par: (-par[0], par[1]))
    return [f"🔇 {con_categoria(f, categoria_de[f])}: última noticia hace {d} días"
            for d, f in calladas]


def generar(ctx):
    """Lista de fuentes con problemas, o None si todo va bien."""
    radar = ctx.get("radar") if isinstance(ctx.get("radar"), dict) else {}
    ahora = ctx.get("ahora")
    try:
        ahora = ahora.astimezone(timezone.utc)
    except (AttributeError, TypeError, ValueError, OverflowError, OSError):
        # Sin una hora válida en ctx["ahora"] usamos la del reloj.
        ahora = datetime.now(timezone.utc)

    errores, con_error = lineas_con_error(radar)
    dormidas, dormidas_nombres = lineas_dormidas(radar)
    # Las que ya salen arriba o publican hoy no se cuentan como "calladas".
    ya_contadas = con_error | dormidas_nombres | fuentes_activas(radar)
    calladas = lineas_calladas(ctx.get("registro"), ahora, ya_contadas)

    lineas = acotar(errores) + acotar(dormidas) + acotar(calladas)
    if not lineas:
        return None
    pie = "<i>Revisa sus feeds con comprobar_feeds.py.</i>"
    return {"texto": "\n".join(lineas) + "\n" + pie, "avisos": []}
