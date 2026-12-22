"""Historial de las noticias que ya ha mostrado el radar.

Se guarda en una carpeta con un archivo por mes (`datos/historial/2026-12.jsonl`)
y una noticia por línea. Así cada ejecución solo añade líneas al final del mes
actual: Git ocupa mucho menos que reescribiendo un JSON enorme y una línea
estropeada no estropea el resto. Los meses viejos no se borran; simplemente no
se cargan cuando pasan de DIAS_HISTORIAL.

Antes todo iba en un único `datos/historial.json`. Si ese archivo existe junto a
la carpeta, se sigue leyendo (sus noticias caducan solas), pero ya no se escribe.
"""

import json
import os
import re
from datetime import datetime, timedelta, timezone

import fuentes


DIAS_HISTORIAL = 180  # días que se cargan para no repetir noticias
RUTA_POR_DEFECTO = os.path.join("datos", "historial")
PATRON_MES = re.compile(r"\d{4}-\d{2}\.jsonl")


def nuevo():
    """Devuelve un historial vacío con el formato actual."""
    return {"version": 1, "noticias": []}


def separar_rutas(ruta):
    """Devuelve (carpeta mensual, archivo único antiguo) para una ruta.

    Acepta también la ruta antigua: "datos/historial.json" equivale a
    "datos/historial", para que los comandos de siempre sigan funcionando.
    """
    if ruta.lower().endswith(".json"):
        ruta = ruta[:-len(".json")]
    carpeta = ruta.rstrip("/\\")
    return carpeta, carpeta + ".json"


def existe(ruta):
    """Indica si hay algo guardado, en el formato mensual o en el antiguo."""
    carpeta, antiguo = separar_rutas(ruta)
    return os.path.isdir(carpeta) or os.path.isfile(antiguo)


def _leer_antiguo(ruta):
    """Noticias del antiguo historial.json, o [] si no existe o no se entiende."""
    try:
        with open(ruta, encoding="utf-8") as archivo:
            datos = json.load(archivo)
    except FileNotFoundError:
        return []
    except (OSError, ValueError, RecursionError) as error:
        print(f"Aviso: no se pudo leer el historial antiguo '{ruta}': {error}")
        return []
    if not isinstance(datos, dict) or not isinstance(datos.get("noticias"), list):
        print(f"Aviso: el historial antiguo '{ruta}' no tiene el formato esperado.")
        return []
    return datos["noticias"]


def _leer_mes(ruta):
    """Noticias de un archivo mensual; las líneas ilegibles se saltan."""
    try:
        with open(ruta, "rb") as archivo:
            contenido = archivo.read()
    except OSError as error:
        print(f"Aviso: no se pudo leer el historial '{ruta}': {error}")
        return []

    noticias = []
    ilegibles = 0
    # Se separa en bytes y solo por "\n": str.splitlines() cortaría también por
    # caracteres raros (como U+2028) que pueden venir dentro de un titular.
    for linea in contenido.split(b"\n"):
        if not linea.strip():
            continue
        try:
            entrada = json.loads(linea.decode("utf-8"))
        # ValueError: JSON inválido o bytes que no son UTF-8.
        # RecursionError: miles de corchetes anidados (archivo manipulado).
        except (ValueError, RecursionError):
            entrada = None
        if isinstance(entrada, dict):
            noticias.append(entrada)
        else:
            ilegibles += 1
    if ilegibles:
        print(f"Aviso: {ilegibles} líneas ilegibles en el historial '{ruta}'.")
    return noticias


def cargar(ruta, dias=DIAS_HISTORIAL):
    """Carga las noticias de los últimos `dias`; vacío si no hay historial.

    Solo lee: no crea, mueve ni modifica nada en el disco. Así, --no-guardar
    nunca deja un historial nuevo por accidente.
    """
    carpeta, antiguo = separar_rutas(ruta)
    registro = nuevo()
    registro["noticias"].extend(_leer_antiguo(antiguo))

    # Los nombres "AAAA-MM" se ordenan igual que las fechas, así que basta con
    # comparar textos para no abrir los meses demasiado viejos.
    limite = datetime.now(timezone.utc) - timedelta(days=dias)
    primer_mes = limite.strftime("%Y-%m") + ".jsonl"
    try:
        nombres = sorted(os.listdir(carpeta))
    except FileNotFoundError:
        nombres = []
    except OSError as error:
        print(f"Aviso: no se pudo leer el historial '{carpeta}': {error}")
        nombres = []
    for nombre in nombres:
        if PATRON_MES.fullmatch(nombre) and nombre >= primer_mes:
            registro["noticias"].extend(_leer_mes(os.path.join(carpeta, nombre)))

    purgar(registro, dias)
    return registro


def crear_indice(registro):
    """Prepara, una sola vez, los conjuntos de claves de un historial.

    Devuelve {"enlaces": {...}, "titulos": {...}} con las claves de enlace y de
    título que son texto. Las entradas que no son diccionarios y las claves
    ausentes, None o de otro tipo se ignoran, igual que al recorrer el
    historial. No modifica el registro ni su formato en disco.
    """
    enlaces = set()
    titulos = set()
    for entrada in registro["noticias"]:
        if not isinstance(entrada, dict):
            continue
        clave_enlace = entrada.get("clave_enlace")
        clave_titulo = entrada.get("clave_titulo")
        if isinstance(clave_enlace, str):
            enlaces.add(clave_enlace)
        if isinstance(clave_titulo, str):
            titulos.add(clave_titulo)
    return {"enlaces": enlaces, "titulos": titulos}


def esta_vista(noticia, registro, indice=None):
    """Indica si la noticia coincide por enlace o título con el historial.

    Con un `indice` (ver crear_indice) se consulta sin recorrer el historial;
    sin él se recorre `registro`, con el mismo resultado.
    """
    enlace = fuentes.clave_enlace(noticia["enlace"])
    titulo = fuentes.clave_titulo(noticia["titulo"])

    if indice is not None:
        return (
            enlace is not None and enlace in indice["enlaces"]
        ) or (titulo is not None and titulo in indice["titulos"])

    for entrada in registro["noticias"]:
        if not isinstance(entrada, dict):
            continue
        # Una clave None (marcador "(sin enlace)" o "(sin título)") no se
        # compara: dos noticias sin enlace no son la misma.
        if (
            enlace is not None and entrada.get("clave_enlace") == enlace
        ) or (
            titulo is not None and entrada.get("clave_titulo") == titulo
        ):
            return True

    return False


def registrar(registro, noticia):
    """Añade al historial en memoria una noticia que se acaba de mostrar.

    También la apunta en `nuevas`, la lista de lo que falta por escribir en el
    disco: guardar() solo añade esas, sin tocar lo que ya estaba.
    """
    entrada = {
        "clave_enlace": fuentes.clave_enlace(noticia["enlace"]),
        "clave_titulo": fuentes.clave_titulo(noticia["titulo"]),
        "titulo": noticia["titulo"],
        "fuente": noticia["fuente"],
        "categoria": noticia["categoria"],
        "visto": datetime.now(timezone.utc).isoformat(),
    }
    registro["noticias"].append(entrada)
    registro.setdefault("nuevas", []).append(entrada)


def purgar(registro, dias=DIAS_HISTORIAL):
    """Quita de la memoria (no del disco) lo caducado o con fecha ilegible."""
    limite = datetime.now(timezone.utc) - timedelta(days=dias)
    recientes = []

    for entrada in registro["noticias"]:
        if not isinstance(entrada, dict):
            continue
        try:
            visto = datetime.fromisoformat(entrada["visto"])
        except (KeyError, TypeError, ValueError):
            continue
        if visto.tzinfo is None:
            visto = visto.replace(tzinfo=timezone.utc)
        if visto >= limite:
            recientes.append(entrada)

    registro["noticias"] = recientes


def _anadir_al_mes(ruta, entradas):
    """Añade líneas al final de un archivo mensual. Lanza OSError si falla.

    Escribe una copia completa en un archivo temporal y la cambia de golpe con
    os.replace: si algo falla a medias, el archivo bueno queda intacto.
    """
    try:
        with open(ruta, "rb") as archivo:
            contenido = archivo.read()
    except FileNotFoundError:
        contenido = b""
    # Si la última línea quedó sin terminar, lo nuevo empieza en otra línea.
    if contenido and not contenido.endswith(b"\n"):
        contenido += b"\n"
    for entrada in entradas:
        linea = json.dumps(entrada, ensure_ascii=False)
        # "replace" cambia por "?" un carácter imposible de escribir en UTF-8
        # (medio emoji suelto): mejor eso que quedarse sin guardar nada.
        contenido += linea.encode("utf-8", errors="replace") + b"\n"

    temporal = ruta + ".tmp"
    try:
        with open(temporal, "wb") as archivo:
            archivo.write(contenido)
        os.replace(temporal, ruta)
    except OSError:
        try:
            os.remove(temporal)
        except OSError:
            pass
        raise


def guardar(registro, ruta):
    """Escribe las noticias nuevas; devuelve True solo si lo consigue.

    El valor devuelto permite que el programa principal y el workflow
    distingan una escritura correcta de un fallo de persistencia.
    """
    carpeta, _ = separar_rutas(ruta)

    # Casi siempre es un solo mes; serán dos si la ejecución cruza el cambio.
    por_mes = {}
    for entrada in registro.get("nuevas", []):
        por_mes.setdefault(entrada["visto"][:7], []).append(entrada)

    try:
        for mes, entradas in sorted(por_mes.items()):
            os.makedirs(carpeta, exist_ok=True)
            _anadir_al_mes(os.path.join(carpeta, mes + ".jsonl"), entradas)
            # Ya están en el disco: si se vuelve a guardar, no se duplican.
            registro["nuevas"] = [
                e for e in registro["nuevas"] if e["visto"][:7] != mes
            ]
    except OSError as error:
        print(f"No se pudo guardar el historial '{carpeta}': {error}")
        return False

    return True
