"""Motor de las secciones enchufables (carpeta `secciones/`).

Descubre las secciones, decide cuáles tocan en cada ejecución, las ejecuta
aisladas (una sección rota nunca tumba el boletín) y convierte sus resultados
en mensajes de Telegram con el mismo formato que usa `telegram_envio.py`.
"""

import html
import importlib
import pkgutil
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import secciones
import telegram_texto
from secciones import comun


MOMENTOS = ("manana", "tarde", "noche")
# Hasta esta hora, un boletín de "noche" se considera del día anterior.
HORA_FIN_NOCHE_RETRASADA = 6
NO_SON_SECCIONES = {"comun"}
ATRIBUTOS_OBLIGATORIOS = ("ID", "TITULO", "DESCRIPCION", "MOMENTOS", "generar")

# Los boletines se agrupan hasta este tamaño visible (como las noticias).
LIMITE_BOLETIN = telegram_texto.LIMITE_AGRUPACION
# Una sección suelta nunca debería pasar de aquí: si pasa, se recorta.
LIMITE_SECCION = 3500
LIMITE_CAPTION = telegram_texto.LIMITE_CAPTION
# Las secciones pasan casi todo el tiempo esperando a una web: haciéndolas a la
# vez, el boletín tarda lo que la más lenta y no la suma de todas.
SECCIONES_A_LA_VEZ = 8


def momento_de(ahora):
    """Mañana antes de las 12, tarde antes de las 20 y noche después."""
    if ahora.hour < 12:
        return "manana"
    if ahora.hour < 20:
        return "tarde"
    return "noche"


def descubrir():
    """Importa todas las secciones válidas. Devuelve (secciones, problemas).

    `secciones` es un diccionario ID → módulo ordenado por ORDEN e ID. Un
    archivo que no cumple el contrato no se usa y se explica en `problemas`.
    """
    encontradas = {}
    problemas = []
    for info in pkgutil.iter_modules(secciones.__path__):
        nombre = info.name
        if nombre.startswith("_") or nombre in NO_SON_SECCIONES:
            continue
        try:
            modulo = importlib.import_module(f"secciones.{nombre}")
        except Exception as error:  # una sección rota no debe romper el resto
            problemas.append(f"sección {nombre}: no se pudo importar ({error})")
            continue
        faltan = [a for a in ATRIBUTOS_OBLIGATORIOS if not hasattr(modulo, a)]
        if faltan:
            problemas.append(f"sección {nombre}: le falta {', '.join(faltan)}")
            continue
        if modulo.ID != nombre:
            problemas.append(f"sección {nombre}: ID '{modulo.ID}' no coincide")
            continue
        encontradas[nombre] = modulo
    ordenadas = sorted(
        encontradas.values(), key=lambda m: (getattr(m, "ORDEN", 100), m.ID)
    )
    return {m.ID: m for m in ordenadas}, problemas


def seleccionar(disponibles, peticion, momento, hoy, desactivadas=()):
    """Decide qué secciones se ejecutan. Devuelve (lista de módulos, problemas).

    `peticion` es el texto de --secciones: "auto" (las de este momento y día),
    "todas", o una lista de IDs separados por comas (se respeta el ORDEN).
    `desactivadas` (de config.json → secciones → "desactivadas") se quitan de
    "auto" y "todas", pero se pueden seguir pidiendo por su ID.
    """
    desactivadas = set(desactivadas or ())
    peticion = (peticion or "").strip().lower()
    if not peticion:
        return [], []
    if peticion == "todas":
        return [m for m in disponibles.values() if m.ID not in desactivadas], []
    if peticion == "auto":
        elegidas = []
        for modulo in disponibles.values():
            dias = getattr(modulo, "DIAS_SEMANA", None)
            if modulo.ID in desactivadas:
                continue
            if momento in modulo.MOMENTOS and (dias is None or hoy.weekday() in dias):
                elegidas.append(modulo)
        return elegidas, []
    pedidas = [p.strip() for p in peticion.split(",") if p.strip()]
    problemas = [f"no existe la sección '{p}'" for p in pedidas if p not in disponibles]
    elegidas = [m for m in disponibles.values() if m.ID in pedidas]
    return elegidas, problemas


def crear_contexto(ahora=None, momento=None, opciones=None, radar=None,
                   registro=None, mis_seguidos=None, descargar_json=None,
                   descargar_texto=None):
    """Prepara el diccionario `ctx` que recibe cada sección."""
    ahora = ahora or datetime.now()
    momento = momento or momento_de(ahora)
    hoy = ahora.date()
    # GitHub puede retrasar la ejecución de las 23:17 hasta pasada la
    # medianoche. En ese caso el boletín "de la noche" sigue siendo del día
    # anterior: así el resumen del domingo no se pierde y "mañana" no salta
    # dos días.
    if momento == "noche" and ahora.hour < HORA_FIN_NOCHE_RETRASADA:
        hoy = hoy - timedelta(days=1)
    return {
        "hoy": hoy,
        "ahora": ahora,
        "momento": momento,
        "descargar_json": descargar_json or comun.descargar_json,
        "descargar_texto": descargar_texto or comun.descargar_texto,
        "opciones_todas": opciones or {},
        "radar": radar,
        "registro": registro,
        "seguidos": mis_seguidos or [],
    }


def _resultado_valido(resultado):
    """Comprueba la forma mínima de lo que devuelve una sección."""
    if resultado is None:
        return True
    if not isinstance(resultado, dict):
        return False
    texto = resultado.get("texto")
    encuestas = resultado.get("encuestas")
    if texto is not None and not isinstance(texto, str):
        return False
    if encuestas is not None and (
        not isinstance(encuestas, list)
        or any(not isinstance(encuesta, dict) for encuesta in encuestas)
    ):
        return False
    avisos = resultado.get("avisos")
    if avisos is not None and not isinstance(avisos, (list, tuple)):
        return False
    # Un resultado vacío (sin texto ni encuestas) es válido: sirve para
    # devolver solo avisos cuando falló la descarga.
    return True


def _ejecutar_una(modulo, ctx):
    """Ejecuta una sección aislada. Devuelve (resultado o None, avisos)."""
    avisos = []
    contexto = dict(ctx)
    # Las opciones vienen de config.json: si alguien escribe un texto o una
    # lista en vez de un diccionario, se ignoran con un aviso en lugar de
    # romper la ejecución.
    opciones = (ctx.get("opciones_todas") or {}).get(modulo.ID) or {}
    if not isinstance(opciones, dict):
        avisos.append(f"{modulo.ID}: sus opciones en config.json no son un diccionario; se ignoran")
        opciones = {}
    contexto["opciones"] = dict(opciones)
    inicio = time.monotonic()
    try:
        resultado = modulo.generar(contexto)
    except Exception as error:
        avisos.append(f"{modulo.ID}: error inesperado ({type(error).__name__}: {error})")
        return None, avisos
    segundos = time.monotonic() - inicio
    if not _resultado_valido(resultado):
        avisos.append(f"{modulo.ID}: devolvió un resultado con forma incorrecta")
        return None, avisos
    if resultado is None:
        return None, avisos
    avisos.extend(f"{modulo.ID}: {aviso}" for aviso in resultado.get("avisos") or [])
    if not resultado.get("texto") and not resultado.get("encuestas"):
        return None, avisos
    return {
        "id": modulo.ID,
        "titulo": modulo.TITULO,
        "texto": resultado.get("texto") or "",
        "imagen": comun.url_segura(resultado.get("imagen")),
        "encuestas": list(resultado.get("encuestas") or []),
        "segundos": round(segundos, 2),
    }, avisos


def ejecutar(modulos, ctx):
    """Ejecuta varias secciones a la vez. Devuelve (resultados, avisos).

    Cada resultado es {"id", "titulo", "texto", "imagen", "encuestas",
    "segundos"} y salen en el orden de `modulos`, no en el que acaban. Las
    secciones sin nada que contar no aparecen.
    """
    resultados = []
    avisos = []
    with ThreadPoolExecutor(max_workers=SECCIONES_A_LA_VEZ) as hilos:
        for resultado, avisos_seccion in hilos.map(
            lambda modulo: _ejecutar_una(modulo, ctx), modulos
        ):
            avisos.extend(avisos_seccion)
            if resultado is not None:
                resultados.append(resultado)
    return resultados, avisos


def _recortar_lineas(texto, maximo):
    """Recorta texto plano a `maximo` unidades UTF-16 (como cuenta Telegram).

    Conserva las líneas enteras que caben, para no convertir una lista en un
    párrafo ilegible. Si con eso se aprovecha menos de la mitad del sitio (una
    cabecera seguida de un párrafo enorme), añade también un trozo de la
    siguiente línea.
    """
    lineas = []
    usadas = 0
    todas = texto.splitlines()
    for linea in todas:
        ocupa = telegram_texto.unidades_utf16(linea) + 1  # +1 por el salto
        if usadas + ocupa > maximo - 1:  # se reserva sitio para "…"
            break
        lineas.append(linea)
        usadas += ocupa
    if usadas >= maximo // 2:
        return "\n".join(lineas).rstrip() + "\n…"
    resto = "\n".join(todas[len(lineas):])
    hueco = maximo - usadas
    corto = comun.recortar(resto, hueco)
    if telegram_texto.unidades_utf16(corto) > hueco:
        # En el peor caso todo son emojis, que ocupan dos unidades cada uno.
        corto = comun.recortar(resto, hueco // 2)
    return "\n".join(lineas + [corto])


def _bloque(resultado):
    """Cabecera en negrita + cuerpo de la sección, recortado si se pasa."""
    cuerpo = resultado["texto"].strip()
    bloque = f"<b>{comun.escapar(resultado['titulo'])}</b>\n{cuerpo}"
    if telegram_texto.longitud_visible_html(bloque) > LIMITE_SECCION:
        # Recorte seguro: pasamos a texto plano para no partir etiquetas.
        plano = _recortar_lineas(_texto_plano(cuerpo).strip(), LIMITE_SECCION - 200)
        bloque = f"<b>{comun.escapar(resultado['titulo'])}</b>\n{comun.escapar(plano)}"
    return bloque


def _texto_plano(texto_html):
    """Quita etiquetas y desescapa entidades (para terminal y recortes)."""
    return html.unescape(re.sub(r"<[^>]+>", "", texto_html or ""))


def texto_plano(resultado):
    """Versión para terminal de una sección."""
    return f"{resultado['titulo']}\n{_texto_plano(resultado['texto']).strip()}"


def _mensaje(tipo, texto, **extra):
    mensaje = {
        "tipo": tipo,
        "categoria": "secciones",
        "noticias": [],
        "texto": texto,
        "obligatoria": False,
    }
    mensaje.update(extra)
    return mensaje


def a_mensajes(resultados):
    """Convierte los resultados en mensajes de Telegram (todos opcionales).

    Las secciones de texto se agrupan en boletines de hasta LIMITE_BOLETIN; las
    que traen imagen van como foto (caption corto si el texto no cabe) y las
    encuestas se mandan como quiz justo después del boletín.
    """
    mensajes = []
    actual = []
    encuestas = []

    def cerrar_boletin():
        if actual:
            mensajes.append(_mensaje("texto", "\n\n".join(actual)))
            actual.clear()

    for resultado in resultados:
        if resultado["texto"]:
            bloque = _bloque(resultado)
            if resultado.get("imagen"):
                cerrar_boletin()
                if telegram_texto.longitud_visible_html(bloque) <= LIMITE_CAPTION:
                    # El texto solo va en el pie de foto: si Telegram rechaza
                    # la imagen, hay que mandarlo como mensaje normal.
                    mensajes.append(_mensaje("foto", bloque, imagen=resultado["imagen"],
                                             caption=bloque, respaldo_texto=True))
                else:
                    caption = f"<b>{comun.escapar(resultado['titulo'])}</b>"
                    mensajes.append(_mensaje("foto", bloque, imagen=resultado["imagen"],
                                             caption=caption))
                    mensajes.append(_mensaje("texto", bloque))
            else:
                propuesta = "\n\n".join(actual + [bloque])
                if actual and telegram_texto.longitud_visible_html(propuesta) > LIMITE_BOLETIN:
                    cerrar_boletin()
                actual.append(bloque)
        for encuesta in resultado.get("encuestas") or []:
            encuestas.append(_mensaje("encuesta", encuesta.get("pregunta", ""),
                                      encuesta=encuesta))
    cerrar_boletin()
    return mensajes + encuestas


def desactivadas_de_config(datos_config):
    """Lista de IDs en config.json → secciones → "desactivadas" (o [])."""
    lista = opciones_de_config(datos_config).get("desactivadas") or []
    if not isinstance(lista, list):
        return []
    return [str(x).strip() for x in lista if isinstance(x, str) and x.strip()]


def opciones_de_config(datos_config):
    """Devuelve el diccionario `secciones` de config.json (o {})."""
    opciones = (datos_config or {}).get("secciones") or {}
    return opciones if isinstance(opciones, dict) else {}


def listar(disponibles):
    """Texto para --listar-secciones."""
    lineas = []
    for modulo in disponibles.values():
        dias = getattr(modulo, "DIAS_SEMANA", None)
        cuando = ",".join(modulo.MOMENTOS) or "solo a mano"
        if dias is not None:
            cuando += " (" + ",".join(comun.DIAS_SEMANA[d][:3] for d in dias) + ")"
        lineas.append(f"{modulo.ID:<22} {cuando:<26} {modulo.DESCRIPCION}")
    return "\n".join(lineas)
