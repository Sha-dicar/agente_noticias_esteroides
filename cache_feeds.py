"""Caché HTTP condicional (ETag / Last-Modified) para evitar re-descargar feeds.

Guarda en datos/cache_feeds.json las cabeceras ETag y Last-Modified devueltas
por cada feed. En ejecuciones posteriores se envían If-None-Match e
If-Modified-Since: si el servidor responde HTTP 304 Not Modified, no se
descarga ni se analiza el XML.
"""

import json
import os
import tempfile
from datetime import datetime, timedelta, timezone


RUTA_POR_DEFECTO = os.path.join("datos", "cache_feeds.json")
DIAS_CACHE = 90


def nueva():
    """Devuelve una caché vacía en el formato vigente."""
    return {"version": 1, "feeds": {}}


def cargar(ruta=RUTA_POR_DEFECTO):
    """Lee la caché desde disco; si no existe o está corrupta, devuelve vacía."""
    try:
        with open(ruta, encoding="utf-8") as archivo:
            datos = json.load(archivo)
    except FileNotFoundError:
        return nueva()
    except (OSError, ValueError, RecursionError) as error:
        print(f"Aviso: no se pudo leer la caché de feeds '{ruta}' ({error}); se ignora.")
        return nueva()

    if not isinstance(datos, dict) or not isinstance(datos.get("feeds"), dict):
        print(f"Aviso: la caché de feeds '{ruta}' no tiene el formato esperado; se ignora.")
        return nueva()

    limpia = nueva()
    for url, entrada in datos["feeds"].items():
        if not isinstance(url, str) or not isinstance(entrada, dict):
            continue
        etag = entrada.get("etag")
        last_modified = entrada.get("last_modified")
        visto = entrada.get("visto")
        if (etag or last_modified) and isinstance(visto, str):
            limpia["feeds"][url] = {
                "etag": etag if isinstance(etag, str) else None,
                "last_modified": (
                    last_modified if isinstance(last_modified, str) else None
                ),
                "visto": visto,
            }
            dias = entrada.get("dias")
            if isinstance(dias, int) and not isinstance(dias, bool):
                limpia["feeds"][url]["dias"] = dias
    return limpia


def obtener(cache, url, dias=None):
    """Devuelve (etag, last_modified) guardados para `url`, o (None, None).

    Si ahora se piden más `dias` que cuando se guardó, no se devuelve nada: hay
    que descargar el feed entero, porque sus noticias más antiguas se dejaron
    fuera aquella vez y un HTTP 304 las ocultaría.
    """
    if not isinstance(cache, dict):
        return None, None
    entrada = (cache.get("feeds") or {}).get(url)
    if not isinstance(entrada, dict):
        return None, None
    guardados = entrada.get("dias")
    if dias is not None and guardados is not None and dias > guardados:
        return None, None
    return entrada.get("etag"), entrada.get("last_modified")


def actualizar(cache, url, etag=None, last_modified=None, ahora=None,
               sin_cambios=False, dias=None):
    """Actualiza las cabeceras de `url` en memoria. Devuelve True si cambió algo.

    Con `sin_cambios=True` (HTTP 304) la cabecera que falte se conserva, porque
    el contenido sigue siendo el mismo. En una descarga nueva no: un ETag viejo
    junto a una fecha nueva impediría volver a recibir un 304. `dias` es la
    antigüedad máxima de las noticias que se miraron (ver obtener).
    """
    if not isinstance(cache, dict) or not url or (not etag and not last_modified):
        return False
    feeds = cache.setdefault("feeds", {})
    anterior = feeds.get(url) or {}
    nuevo_etag = etag
    nuevo_lm = last_modified
    if sin_cambios:
        nuevo_etag = etag or anterior.get("etag")
        nuevo_lm = last_modified or anterior.get("last_modified")
    instante = (
        datetime.now(timezone.utc) if ahora is None else ahora
    ).isoformat()

    cambio = (
        anterior.get("etag") != nuevo_etag
        or anterior.get("last_modified") != nuevo_lm
        or url not in feeds
    )
    feeds[url] = {
        "etag": nuevo_etag,
        "last_modified": nuevo_lm,
        "visto": instante,
    }
    if sin_cambios and anterior.get("dias") is not None:
        # Con un 304 no se ha vuelto a mirar el feed: vale lo que ya se miró.
        dias = anterior["dias"]
    if dias is not None:
        feeds[url]["dias"] = dias
    return cambio or anterior.get("dias") != dias


def eliminar(cache, url):
    """Borra la entrada de `url` si existía. Devuelve True si la borró."""
    if not isinstance(cache, dict) or not url:
        return False
    feeds = cache.get("feeds")
    if isinstance(feeds, dict) and url in feeds:
        del feeds[url]
        return True
    return False


def purgar(cache, dias=DIAS_CACHE, ahora=None):
    """Elimina entradas con más de `dias` días sin usarse o fecha ilegible."""
    if not isinstance(cache, dict) or not isinstance(cache.get("feeds"), dict):
        return
    referencia = datetime.now(timezone.utc) if ahora is None else ahora
    limite = referencia - timedelta(days=dias)
    vigentes = {}
    for url, entrada in cache["feeds"].items():
        if not isinstance(entrada, dict):
            continue
        try:
            visto = datetime.fromisoformat(entrada["visto"])
        except (KeyError, TypeError, ValueError):
            continue
        if visto.tzinfo is None:
            visto = visto.replace(tzinfo=timezone.utc)
        if visto >= limite:
            vigentes[url] = entrada
    cache["feeds"] = vigentes


def guardar(cache, ruta=RUTA_POR_DEFECTO):
    """Purga y guarda la caché de forma atómica; devuelve True si se guardó."""
    purgar(cache)
    carpeta = os.path.dirname(ruta) or "."
    temporal = None
    try:
        os.makedirs(carpeta, exist_ok=True)
        descriptor, temporal = tempfile.mkstemp(dir=carpeta, suffix=".tmp")
        with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
            json.dump(cache, archivo, ensure_ascii=False, indent=2)
        os.replace(temporal, ruta)
        return True
    except OSError as error:
        print(f"Aviso: no se pudo guardar la caché de feeds '{ruta}': {error}")
        if temporal:
            try:
                os.remove(temporal)
            except OSError:
                pass
        return False
