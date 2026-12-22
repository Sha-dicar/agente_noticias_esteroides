"""Las palabras del día: de qué se ha hablado más en los titulares.

No usa la red. Cuenta las palabras distintivas (`fuentes.palabras_clave`) de
los titulares del radar actual y, si hay historial, de los entregados en las
últimas 24 horas. Cada palabra cuenta una vez por titular, para que un titular
que repite "Trump" tres veces no pese más que tres titulares distintos.
"""

import re
from collections import Counter
from datetime import datetime, timedelta, timezone

import fuentes
from secciones import comun


ID = "palabras_del_dia"
TITULO = "☁️ Las palabras del día"
DESCRIPCION = "Las palabras más repetidas en los titulares de hoy (radar + últimas 24 h)"
MOMENTOS = ("noche",)
ORDEN = 62

MAXIMO_PALABRAS = 8
# Una palabra que sale en un solo titular no es "tendencia": pedimos al menos 2.
MINIMO_APARICIONES = 2
# Con menos palabras que estas la nube no dice nada interesante.
MINIMO_PALABRAS = 3
# Cuántas de las primeras van en negrita (las "grandes" de la nube).
EN_NEGRITA = 3
HORAS_HISTORIAL = 24

# Medios que a veces aparecen dentro del titular ("..., según Reuters"). No
# quitamos todas las palabras de los nombres de las fuentes: hay fuentes como
# "Marca Real Madrid" o "El Mundo futbol" y entonces "Madrid" o "fútbol" no
# podrían salir nunca. Del nombre de la propia fuente solo se quita el final
# "... | Medio" del titular (ver quitar_medio).
MEDIOS_CONOCIDOS = frozenset({
    "reuters", "bloomberg", "xataka", "genbeta", "applesfera", "engadget",
    "techcrunch", "verge", "wired", "elpais", "elmundo", "mundodeportivo",
})

# Palabras de relleno típicas de titulares que no cuentan de qué va la noticia.
RELLENO = frozenset({
    "directo", "ultima", "minuto", "noticia", "resumen", "highlight", "video",
})

# Signos que rodean a las palabras en un titular y que no forman parte de ellas.
SIGNOS = " .,;:!?¡¿\"'«»()[]{}“”‘’…|-—–/"


def noticias_del_radar(radar):
    """Devuelve la lista de noticias (diccionarios) del radar, o [] si no vale."""
    if not isinstance(radar, dict):
        return []
    noticias = []
    for categoria in radar.get("categorias") or []:
        if not isinstance(categoria, dict):
            continue
        for noticia in categoria.get("noticias") or []:
            if isinstance(noticia, dict):
                noticias.append(noticia)
    return noticias


def entradas_del_registro(registro):
    """Devuelve las entradas (diccionarios) del historial, o [] si no vale."""
    if not isinstance(registro, dict):
        return []
    entradas = registro.get("noticias")
    if not isinstance(entradas, list):
        return []
    return [e for e in entradas if isinstance(e, dict)]


def fecha_visto(entrada):
    """Convierte el campo 'visto' (ISO UTC) en datetime con zona, o None."""
    try:
        visto = datetime.fromisoformat(str(entrada.get("visto")))
        if visto.tzinfo is None:
            # El historial guarda UTC; si falta la zona, la suponemos.
            visto = visto.replace(tzinfo=timezone.utc)
        return visto.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        # Fecha ilegible o fuera de rango (historial dañado): se ignora.
        return None


def ahora_utc(ctx):
    """El momento actual en UTC (ctx["ahora"] puede venir sin zona = local)."""
    ahora = ctx.get("ahora")
    try:
        return ahora.astimezone(timezone.utc)
    except (AttributeError, TypeError, ValueError, OverflowError, OSError):
        # Sin una hora válida usamos la del reloj.
        return datetime.now(timezone.utc)


def titulares_recientes(ctx):
    """Titulares del radar + los del historial de las últimas 24 horas.

    Las noticias del radar nunca están ya en el historial (el radar descarta
    las ya vistas), así que no se cuentan dos veces.
    """
    elegidas = list(noticias_del_radar(ctx.get("radar")))
    limite = ahora_utc(ctx) - timedelta(hours=HORAS_HISTORIAL)
    for entrada in entradas_del_registro(ctx.get("registro")):
        visto = fecha_visto(entrada)
        if visto is not None and visto >= limite:
            elegidas.append(entrada)
    titulares = [quitar_medio(n.get("titulo"), n.get("fuente")) for n in elegidas]
    return [t for t in titulares if t.strip()]


def quitar_medio(titular, fuente):
    """Quita del final del titular el nombre de su propia fuente.

    "Navidad en Bruselas | Mundo Deportivo" → "Navidad en Bruselas". Devuelve
    "" si el titular no es texto.
    """
    if not isinstance(titular, str):
        return ""
    if isinstance(fuente, str) and fuente.strip():
        final = r"\s*[|\-–—:·]\s*" + re.escape(fuente.strip()) + r"\s*$"
        titular = re.sub(final, "", titular, flags=re.IGNORECASE)
    return titular


def contar_palabras(titulares, excluidas):
    """Cuenta en cuántos titulares sale cada palabra distintiva.

    Devuelve (contador, formas): `formas` recuerda cómo se escribía la
    palabra en los titulares, porque `palabras_clave` la devuelve en
    minúsculas, sin tildes y sin plural ("lesion"), y para leer es mejor
    "lesión" o "Mbappé".
    """
    contador = Counter()
    formas = {}
    for titular in titulares:
        claves = fuentes.palabras_clave(titular) - excluidas - RELLENO
        contador.update(claves)
        # Para cada palabra suelta del titular miramos a qué clave corresponde.
        # También se corta por guiones y barras: en "rock-bottom" la clave es
        # solo "bottom" y no queremos enseñar "rock-bottom".
        for trozo in re.split(r"[\s\-–—/]+", titular):
            limpio = trozo.strip(SIGNOS)
            clave_suelta = fuentes.palabras_clave(limpio)
            if len(clave_suelta) == 1:
                clave = next(iter(clave_suelta))
                if clave in claves:
                    formas.setdefault(clave, Counter())[limpio] += 1
    return contador, formas


def forma_bonita(clave, formas):
    """La forma más habitual de la palabra en los titulares (o la clave)."""
    if clave in formas and formas[clave]:
        # En caso de empate gana la que va primero alfabéticamente: así el
        # resultado no depende del orden de los titulares.
        return sorted(formas[clave].items(), key=lambda par: (-par[1], par[0]))[0][0]
    return clave


def generar(ctx):
    """Nube de texto con las palabras más repetidas, o None si no hay bastantes."""
    titulares = titulares_recientes(ctx)
    if not titulares:
        return None
    contador, formas = contar_palabras(titulares, MEDIOS_CONOCIDOS)
    # Orden: más apariciones primero y, a igualdad, alfabético (determinista).
    candidatas = sorted(
        (par for par in contador.items() if par[1] >= MINIMO_APARICIONES),
        key=lambda par: (-par[1], par[0]),
    )[:MAXIMO_PALABRAS]
    if len(candidatas) < MINIMO_PALABRAS:
        return None

    trozos = []
    for posicion, (clave, veces) in enumerate(candidatas):
        texto = comun.escapar(forma_bonita(clave, formas))
        if posicion < EN_NEGRITA:
            texto = f"<b>{texto}</b>"
        trozos.append(f"{texto} ×{veces}")
    pie = f"<i>En {len(titulares)} titulares de las últimas 24 h.</i>"
    return {"texto": " · ".join(trozos) + "\n" + pie, "avisos": []}
