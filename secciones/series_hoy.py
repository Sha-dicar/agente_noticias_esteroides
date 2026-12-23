"""Series de hoy: estrenos y episodios destacados según TVmaze.

Fuente: la API pública de TVmaze (https://www.tvmaze.com/api), gratuita y sin
clave. Se consultan dos programaciones del día:
- /schedule/web: lo que publican hoy las plataformas de streaming del mundo.
- /schedule?country=US: lo que emiten hoy las cadenas de Estados Unidos,
  donde se estrenan muchas de las series que luego llegan a España.

Cada día salen 100-150 emisiones (muchas son telediarios, programas de
entrevistas o culebrones diarios), así que se puntúa cada serie y se eligen
las 5 mejores. El criterio, de más a menos peso:
1. Estreno: el episodio 1 de una temporada (number == 1). Si además es la
   temporada 1, es el estreno de la serie.
2. Plataforma conocida en España: Netflix, HBO Max, Disney+, Prime Video,
   Apple TV+…
3. Popularidad en TVmaze ("weight", de 0 a 100) y nota media ("rating").
Se descartan noticias, deportes, tertulias, concursos y galas, y los
programas diarios: temporadas numeradas por años (2026) o con más de 60
episodios.

Opciones en config.json → secciones → series_hoy (opcional):
    {"maximo": 5}
"""

import math
from datetime import date, datetime

import telegram_texto
from secciones import comun


ID = "series_hoy"
TITULO = "📺 Series de hoy"
DESCRIPCION = "Estrenos y episodios destacados de hoy en streaming y TV de EE. UU. (TVmaze)"
MOMENTOS = ("tarde",)
ORDEN = 82

URL_WEB = "https://api.tvmaze.com/schedule/web?date={fecha}"
URL_EEUU = "https://api.tvmaze.com/schedule?country=US&date={fecha}"

MAXIMO = 5

# Plataformas que se pueden ver en España (en minúsculas para comparar).
# TVmaze a veces usa nombres antiguos ("Max", "Apple TV+"), por eso hay varios.
PLATAFORMAS_CONOCIDAS = {
    "netflix", "hbo max", "max", "hbo", "disney+", "prime video",
    "amazon prime video", "apple tv+", "apple tv", "skyshowtime",
    "movistar plus+", "paramount+", "filmin", "atresplayer",
}

# Tipos de programa que no son "series" en el sentido que buscamos.
TIPOS_DESCARTADOS = {"news", "sports", "talk show", "game show", "award show", "variety", "panel show"}

# Puntos de cada criterio (cuantos más, más arriba sale la serie).
PUNTOS_ESTRENO_SERIE = 150
PUNTOS_ESTRENO_TEMPORADA = 100
PUNTOS_PLATAFORMA = 80
PUNTOS_POR_NOTA = 5        # nota de 0 a 10 → hasta 50 puntos
# Más episodios que esto en una sola temporada = programa diario o culebrón
# (Coronation Street va por el 234), salvo que sea un estreno.
EPISODIO_MAXIMO = 60
# Una serie poco popular, sin estreno y fuera de las plataformas conocidas no
# se considera "destacada" aunque sea de lo poco que haya ese día.
PESO_MINIMO = 85
# Tamaño visible máximo del texto: con 8 series de nombre largo se pasaría de
# lo que cabe cómodamente en un mensaje; las que no quepan se dejan fuera.
MAXIMO_VISIBLE = 1050


def como_dict(valor):
    """El valor si es un diccionario; si no, uno vacío (datos mal formados)."""
    return valor if isinstance(valor, dict) else {}


def dia_de_hoy(ctx):
    """La fecha de hoy del contexto (si falta o es rara, la del sistema)."""
    hoy = ctx.get("hoy")
    if isinstance(hoy, datetime):
        return hoy.date()
    if isinstance(hoy, date):
        return hoy
    return datetime.now().date()


def como_lista(valor):
    """El valor si es una lista; si no, una vacía (datos mal formados)."""
    return valor if isinstance(valor, list) else []


def entero_o_none(valor):
    """Convierte a entero o devuelve None (descarta NaN, booleanos y textos raros)."""
    if isinstance(valor, bool):
        return None
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(numero):
        return None
    return int(numero)


def en_rango(numero, maximo=100000):
    """El número si está entre 0 y `maximo`; si no, None (datos absurdos)."""
    if numero is None or not 0 <= numero <= maximo:
        return None
    return numero


def numero_o_none(valor):
    """Convierte a float o devuelve None si no es un número finito."""
    if isinstance(valor, bool):
        return None
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return numero if math.isfinite(numero) else None


def texto(valor):
    """Texto limpio de espacios, o "" si no es una cadena."""
    return " ".join(valor.split()) if isinstance(valor, str) else ""


def leer_emision(elemento, origen):
    """Convierte una emisión de TVmaze en un diccionario sencillo, o None.

    En /schedule/web la serie viene en elemento["_embedded"]["show"]; en
    /schedule (TV) viene en elemento["show"]. La plataforma es el
    "webChannel" (streaming) o, si no hay, el "network" (cadena de TV).
    """
    elemento = como_dict(elemento)
    if origen == "web":
        serie = como_dict(como_dict(elemento.get("_embedded")).get("show"))
    else:
        serie = como_dict(elemento.get("show"))
    nombre = texto(serie.get("name"))
    if not nombre:
        return None
    plataforma = texto(como_dict(serie.get("webChannel")).get("name")) or texto(
        como_dict(serie.get("network")).get("name")
    )
    return {
        "id": entero_o_none(serie.get("id")) or nombre,
        "nombre": nombre,
        "tipo": texto(serie.get("type")).lower(),
        "plataforma": plataforma,
        "temporada": en_rango(entero_o_none(elemento.get("season"))),
        "episodio": en_rango(entero_o_none(elemento.get("number"))),
        "peso": entero_o_none(serie.get("weight")) or 0,
        "nota": numero_o_none(como_dict(serie.get("rating")).get("average")),
        "url": serie.get("url") or elemento.get("url"),
    }


def es_valida(emision):
    """True si la emisión es una serie de las que nos interesan."""
    if emision["tipo"] in TIPOS_DESCARTADOS:
        return False
    temporada = emision["temporada"]
    # Temporadas como "2026" = programas diarios (telediarios, culebrones).
    if temporada is not None and temporada >= 1900:
        return False
    episodio = emision["episodio"]
    if episodio is not None and episodio > EPISODIO_MAXIMO:
        return False
    return True


def agrupar(emisiones):
    """Junta las emisiones de la misma serie (a veces se publican 8 de golpe).

    Cada temporada va aparte: si el mismo día acaba la 2 y empieza la 3, el
    estreno es de la 3. Devuelve un diccionario por serie y temporada con la
    lista de episodios de hoy.
    """
    series = {}
    for emision in emisiones:
        clave = (emision["id"], emision["temporada"])
        if clave not in series:
            series[clave] = dict(emision, episodios=[])
        grupo = series[clave]
        if emision["episodio"] is not None and emision["episodio"] not in grupo["episodios"]:
            grupo["episodios"].append(emision["episodio"])
        # Si alguna emisión trae plataforma o nota y la primera no, se aprovecha.
        grupo["plataforma"] = grupo["plataforma"] or emision["plataforma"]
        if grupo["nota"] is None:
            grupo["nota"] = emision["nota"]
    for grupo in series.values():
        grupo["episodios"].sort()
    return list(series.values())


def es_estreno(serie):
    """True si hoy sale el episodio 1 de alguna temporada."""
    return 1 in serie["episodios"]


def plataforma_conocida(serie):
    return serie["plataforma"].lower() in PLATAFORMAS_CONOCIDAS


def puntuacion(serie):
    """Puntos de la serie según el criterio explicado arriba."""
    puntos = max(0, min(serie["peso"], 100))
    if es_estreno(serie):
        puntos += PUNTOS_ESTRENO_SERIE if serie["temporada"] == 1 else PUNTOS_ESTRENO_TEMPORADA
    if plataforma_conocida(serie):
        puntos += PUNTOS_PLATAFORMA
    if serie["nota"] is not None:
        puntos += max(0.0, min(serie["nota"], 10.0)) * PUNTOS_POR_NOTA
    return puntos


def es_destacada(serie):
    """Una serie entra si es estreno, de plataforma conocida o muy popular."""
    return es_estreno(serie) or plataforma_conocida(serie) or serie["peso"] >= PESO_MINIMO


def elegir(series, maximo):
    """Las `maximo` series destacadas con más puntos, sin repetir ninguna.

    Si una serie tiene hoy varias temporadas, se queda con la de más puntos:
    así no ocupa ella sola todos los huecos.
    """
    candidatas = [s for s in series if es_destacada(s)]
    candidatas.sort(key=lambda s: (-puntuacion(s), s["nombre"].lower()))
    elegidas = {}
    for serie in candidatas:
        elegidas.setdefault(serie["id"], serie)
    return list(elegidas.values())[:maximo]


def episodios_legibles(serie):
    """'T2·E1', 'T1·E2-9', 'T3·especial' o '' si no hay datos de temporada."""
    temporada, episodios = serie["temporada"], serie["episodios"]
    if temporada is None:
        return ""
    if not episodios:
        # TVmaze deja sin número los episodios especiales.
        return f"T{temporada}·especial"
    if len(episodios) == 1:
        return f"T{temporada}·E{episodios[0]}"
    return f"T{temporada}·E{episodios[0]}-{episodios[-1]}"


def linea_serie(serie):
    """'• 🆕 Nombre (T1·E1) · Netflix — estreno de la serie'."""
    marca = "🆕 " if es_estreno(serie) else ""
    linea = f"• {marca}<b>{comun.enlace(serie['url'], comun.recortar(serie['nombre'], 70))}</b>"
    episodios = episodios_legibles(serie)
    if episodios:
        linea += f" ({episodios})"
    if serie["plataforma"]:
        linea += f" · {comun.escapar(comun.recortar(serie['plataforma'], 30))}"
    if es_estreno(serie):
        if serie["temporada"] == 1:
            linea += " — <i>estreno de la serie</i>"
        else:
            linea += f" — <i>estreno de la temporada {serie['temporada']}</i>"
    if serie["nota"] is not None and serie["nota"] > 0:
        linea += f" · ⭐ {comun.numero(serie['nota'], 1)}"
    return linea


def maximo_de(opciones):
    """Número de series a mostrar (de 1 a 8; por defecto 5)."""
    valor = entero_o_none(como_dict(opciones).get("maximo"))
    if valor is None:
        return MAXIMO
    return max(1, min(valor, 8))


def generar(ctx):
    """Series destacadas de hoy; None si no hay ninguna que merezca la pena."""
    hoy = dia_de_hoy(ctx)
    fecha = hoy.isoformat()
    avisos = []
    emisiones = []
    for origen, url, nombre in (("web", URL_WEB, "streaming"), ("tv", URL_EEUU, "TV de EE. UU.")):
        datos, motivo = ctx["descargar_json"](url.format(fecha=fecha))
        if motivo:
            avisos.append(f"TVmaze ({nombre}): {motivo}")
            continue
        if not isinstance(datos, list):
            avisos.append(f"TVmaze ({nombre}): respuesta con formato inesperado")
            continue
        for elemento in datos:
            emision = leer_emision(elemento, origen)
            if emision and es_valida(emision):
                emisiones.append(emision)

    elegidas = elegir(agrupar(emisiones), maximo_de(ctx.get("opciones")))
    if not elegidas:
        return {"texto": None, "avisos": avisos} if avisos else None
    cabecera = (
        f"<i>{comun.fecha_legible(hoy).capitalize()} · estrenos y lo más visto "
        f"en streaming y TV de EE. UU.</i>"
    )
    pie = f"<i>Fuente: {comun.enlace('https://www.tvmaze.com/', 'TVmaze')}</i>"
    usado = telegram_texto.longitud_visible_html(cabecera + pie) + 2
    lineas = []
    for serie in elegidas:
        linea = linea_serie(serie)
        largo = telegram_texto.longitud_visible_html(linea) + 1
        if lineas and usado + largo > MAXIMO_VISIBLE:
            break
        lineas.append(linea)
        usado += largo
    return {"texto": cabecera + "\n" + "\n".join(lineas) + "\n" + pie, "avisos": avisos}
