"""Juegos gratis: los de Epic Games Store y sorteos de Steam de GamerPower.

Fuentes (públicas, gratuitas y sin clave):
- Epic: el mismo JSON que usa su página de juegos gratis. Un juego está
  "gratis ahora" si tiene una promoción activa con discountPercentage 0 (es
  decir, precio final 0 %); las promociones futuras van a "próximamente".
- GamerPower: sorteos de juegos de Steam ordenados por popularidad (máx. 3).

Sale todas las tardes, en el hueco que antes ocupaba "Hoy cumplirían años"
(Epic cambia su juego gratis los jueves; los sorteos de Steam cambian a diario).
Si el primer juego de Epic tiene imagen horizontal https, se envía como foto.
"""

import datetime
import re
import urllib.parse

import resultados
import telegram_texto
from secciones import comun


ID = "juegos_gratis"
TITULO = "🎮 Juegos gratis"
DESCRIPCION = "Juegos gratis de Epic (ahora y próximos) y sorteos de Steam (GamerPower)"
MOMENTOS = ("tarde",)
ORDEN = 58  # el sitio de nacimientos, desactivada en config.json

URL_EPIC = (
    "https://store-site-backend-static.ak.epicgames.com/freeGamesPromotions"
    "?locale=es-ES&country=ES&allowCountries=ES"
)
URL_GAMERPOWER = (
    "https://www.gamerpower.com/api/giveaways?platform=steam&type=game&sort-by=popularity"
)
TIENDA_EPIC = "https://store.epicgames.com/es-ES/p/"
PAGINA_GRATIS_EPIC = "https://store.epicgames.com/es-ES/free-games"

MAXIMO_EPIC = 4
MAXIMO_GAMERPOWER = 3
# Los títulos largos se recortan para que la sección quepa en el pie de foto.
MAXIMO_TITULO = 60

# Zona para mostrar las fechas UTC. None = la del sistema (Europe/Madrid en
# GitHub Actions). Los tests la fijan.
ZONA = None


def _dic(valor):
    """El valor si es un diccionario; si no, uno vacío (respuestas raras)."""
    return valor if isinstance(valor, dict) else {}


def _lista(valor):
    """El valor si es una lista; si no, una vacía (respuestas raras)."""
    return valor if isinstance(valor, list) else []


def _ahora_utc(ctx):
    """ctx["ahora"] es la hora local sin zona: la pasamos a UTC para comparar."""
    ahora = ctx.get("ahora") or datetime.datetime.now()
    return ahora.astimezone(datetime.timezone.utc)


def fecha_corta(fecha):
    """'jue 24/12 17:00' en hora local."""
    local = fecha.astimezone(ZONA)
    return f"{comun.DIAS_SEMANA[local.weekday()][:3]} {local:%d/%m %H:%M}"


def _ofertas_gratis(bloques):
    """(inicio, fin) de las ofertas al 0 % de una lista de promociones de Epic."""
    ofertas = []
    for bloque in _lista(bloques):
        for oferta in _lista(_dic(bloque).get("promotionalOffers")):
            if not isinstance(oferta, dict):
                continue
            ajuste = _dic(oferta.get("discountSetting"))
            # Ojo: en Python False == 0, y un False no significa "gratis".
            porcentaje = ajuste.get("discountPercentage")
            if porcentaje != 0 or isinstance(porcentaje, bool):
                continue
            inicio = resultados.fecha_utc(oferta.get("startDate"))
            fin = resultados.fecha_utc(oferta.get("endDate"))
            if inicio and fin:
                ofertas.append((inicio, fin))
    return ofertas


def enlace_epic(juego):
    """URL de la tienda de Epic del juego, o la página general de gratis."""
    candidatos = [juego.get("productSlug")]
    candidatos += [_dic(m).get("pageSlug") for m in _lista(juego.get("offerMappings"))]
    candidatos += [
        _dic(m).get("pageSlug") for m in _lista(_dic(juego.get("catalogNs")).get("mappings"))
    ]
    for slug in candidatos:
        if isinstance(slug, str) and slug.strip() and slug != "[]":
            # A veces viene "juego/home": nos quedamos con la primera parte.
            limpio = slug.strip().split("/")[0]
            if re.fullmatch(r"[A-Za-z0-9._-]+", limpio):
                return TIENDA_EPIC + urllib.parse.quote(limpio)
    return PAGINA_GRATIS_EPIC


def imagen_epic(juego):
    """URL https de la imagen horizontal (OfferImageWide) o None."""
    for imagen in _lista(juego.get("keyImages")):
        if isinstance(imagen, dict) and imagen.get("type") == "OfferImageWide":
            url = comun.url_segura(imagen.get("url"))
            if url and url.startswith("https://"):
                return url
    return None


def juegos_epic(datos, ahora):
    """Devuelve (gratis_ahora, proximamente): listas de dicts título/url/fechas."""
    try:
        elementos = datos["data"]["Catalog"]["searchStore"]["elements"]
    except (KeyError, TypeError):
        return [], []
    if not isinstance(elementos, list):
        return [], []
    ahora_lista, proximos = [], []
    for juego in elementos:
        if not isinstance(juego, dict) or not juego.get("title"):
            continue
        promociones = juego.get("promotions") or {}
        if not isinstance(promociones, dict):
            continue
        titulo = comun.recortar(juego["title"], MAXIMO_TITULO)
        # En las rebajas de Navidad Epic oculta el juego hasta el día de la
        # promoción y lo llama "Mystery Game N - Holiday Sale": lo traducimos.
        if titulo.lower().startswith("mystery game"):
            titulo = "Juego misterioso (se desvela ese día)"
        base = {
            "titulo": titulo,
            "url": enlace_epic(juego),
            "imagen": imagen_epic(juego),
        }
        for inicio, fin in _ofertas_gratis(promociones.get("promotionalOffers")):
            if inicio <= ahora < fin:
                ahora_lista.append(dict(base, inicio=inicio, fin=fin))
                break
        for inicio, fin in _ofertas_gratis(promociones.get("upcomingPromotionalOffers")):
            if inicio > ahora:
                proximos.append(dict(base, inicio=inicio, fin=fin))
                break
    ahora_lista.sort(key=lambda j: j["fin"])
    proximos.sort(key=lambda j: j["inicio"])
    return ahora_lista, proximos


def sorteos_gamerpower(datos):
    """Hasta 3 sorteos activos: título, valor y enlace.

    Si no hay sorteos, GamerPower responde con un objeto {"status": 0, ...} en
    vez de una lista: lo tratamos como "nada".
    """
    if not isinstance(datos, list):
        return []
    sorteos = []
    for sorteo in datos:
        if not isinstance(sorteo, dict) or not sorteo.get("title"):
            continue
        if str(sorteo.get("status", "Active")).lower() != "active":
            continue
        titulo = re.sub(r"\s*(Key\s+)?Giveaway$", "", str(sorteo["title"])).strip()
        valor = comun.recortar(sorteo.get("worth") or "", 15)
        sorteos.append({
            "titulo": comun.recortar(titulo or sorteo["title"], MAXIMO_TITULO),
            "valor": "" if valor.upper() in ("", "N/A") else valor,
            "url": sorteo.get("open_giveaway_url") or sorteo.get("gamerpower_url"),
        })
        if len(sorteos) == MAXIMO_GAMERPOWER:
            break
    return sorteos


def componer(gratis, proximos, sorteos, maximo):
    """Líneas HTML de la sección con, como mucho, `maximo` juegos por lista."""
    lineas = []
    if gratis:
        lineas.append("<b>Epic Games, gratis ahora</b>")
        for juego in gratis[:maximo]:
            lineas.append(
                f"🆓 {comun.enlace(juego['url'], juego['titulo'])} "
                f"<i>(hasta el {fecha_corta(juego['fin'])})</i>"
            )
    if proximos:
        lineas.append("<b>Próximamente en Epic</b>")
        for juego in proximos[:maximo]:
            lineas.append(
                f"⏳ {comun.escapar(juego['titulo'])} "
                f"<i>(del {fecha_corta(juego['inicio'])} al {fecha_corta(juego['fin'])})</i>"
            )
    if sorteos:
        lineas.append("<b>Sorteos en Steam</b> <i>(GamerPower)</i>")
        for sorteo in sorteos[:maximo]:
            linea = f"🎁 {comun.enlace(sorteo['url'], sorteo['titulo'])}"
            if sorteo["valor"]:
                linea += f" <i>(vale {comun.escapar(sorteo['valor'])})</i>"
            lineas.append(linea)
    return "\n".join(lineas)


def cabe_en_pie_de_foto(texto):
    """True si título + texto caben en el pie de una foto de Telegram (1024).

    El motor añade el título en negrita delante: lo contamos también.
    """
    bloque = f"<b>{comun.escapar(TITULO)}</b>\n{texto}"
    return telegram_texto.longitud_visible_html(bloque) <= telegram_texto.LIMITE_CAPTION


def generar(ctx):
    """Juegos gratis de Epic y sorteos de Steam; None si no hay nada."""
    ahora = _ahora_utc(ctx)
    avisos = []
    gratis, proximos, sorteos = [], [], []

    datos, motivo = ctx["descargar_json"](URL_EPIC)
    if motivo:
        avisos.append(f"Epic: {motivo}")
    else:
        gratis, proximos = juegos_epic(datos, ahora)
        if not gratis and not proximos:
            avisos.append("Epic: no se encontraron promociones gratis")

    datos, motivo = ctx["descargar_json"](URL_GAMERPOWER)
    if motivo:
        avisos.append(f"GamerPower: {motivo}")
    else:
        sorteos = sorteos_gamerpower(datos)

    if not gratis and not proximos and not sorteos:
        return {"texto": None, "avisos": avisos} if avisos else None
    # Con imagen, todo debe caber en el pie de foto (si no, el motor manda
    # la foto solo con el título y el texto aparte). Quitamos juegos de cada
    # lista hasta que quepa; casi siempre cabe a la primera.
    maximo = max(MAXIMO_EPIC, MAXIMO_GAMERPOWER)
    texto = componer(gratis, proximos, sorteos, maximo)
    while maximo > 1 and not cabe_en_pie_de_foto(texto):
        maximo -= 1
        texto = componer(gratis, proximos, sorteos, maximo)
    resultado = {"texto": texto, "avisos": avisos}
    imagen = gratis[0]["imagen"] if gratis else None
    if imagen:
        resultado["imagen"] = imagen
    return resultado
