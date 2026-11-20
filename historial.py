"""Historial local de las noticias que ya ha mostrado el radar."""

import json
import os
from datetime import datetime, timedelta, timezone

import fuentes


DIAS_HISTORIAL = 90
RUTA_POR_DEFECTO = os.path.join("datos", "historial.json")


def nuevo():
    """Devuelve un historial vacío con el formato actual."""
    return {"version": 1, "noticias": []}


def _renombrar_corrupto(ruta):
    """Aparta un historial corrupto para no perderlo ni sobrescribirlo."""
    marca = datetime.now().strftime("%Y%m%d-%H%M%S")
    directorio = os.path.dirname(ruta) or "."
    destino = os.path.join(directorio, f"historial.corrupto-{marca}.json")
    try:
        os.replace(ruta, destino)
    except OSError as error:
        print(
            f"Aviso: no se pudo renombrar el historial corrupto '{ruta}': "
            f"{error}"
        )
        return
    print(
        f"Aviso: el historial '{ruta}' estaba corrupto; se ha movido a "
        f"'{destino}'."
    )


def cargar(ruta):
    """Carga el historial; si no existe o está corrupto, devuelve uno vacío.

    No crea el archivo ni su carpeta: eso solo ocurre al guardar. Así,
    --no-guardar nunca deja un historial nuevo por accidente.
    """
    try:
        with open(ruta, encoding="utf-8") as archivo:
            datos = json.load(archivo)
    except FileNotFoundError:
        return nuevo()
    except json.JSONDecodeError as error:
        print(f"Aviso: el historial '{ruta}' no es un JSON válido: {error}.")
        _renombrar_corrupto(ruta)
        return nuevo()
    except OSError as error:
        print(f"Aviso: no se pudo leer el historial '{ruta}': {error}")
        return nuevo()

    if not isinstance(datos, dict) or not isinstance(datos.get("noticias"), list):
        print(f"Aviso: el historial '{ruta}' no tiene el formato esperado.")
        _renombrar_corrupto(ruta)
        return nuevo()

    return datos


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
    """Añade al historial en memoria una noticia que se acaba de mostrar."""
    registro["noticias"].append(
        {
            "clave_enlace": fuentes.clave_enlace(noticia["enlace"]),
            "clave_titulo": fuentes.clave_titulo(noticia["titulo"]),
            "titulo": noticia["titulo"],
            "fuente": noticia["fuente"],
            "categoria": noticia["categoria"],
            "visto": datetime.now(timezone.utc).isoformat(),
        }
    )


def purgar(registro, dias=DIAS_HISTORIAL):
    """Descarta entradas con más de `dias` días o con fecha ilegible."""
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


def guardar(registro, ruta):
    """Purga y escribe el historial; devuelve True solo si lo consigue.

    Usa un archivo temporal y os.replace para no dejar el historial a medias.
    El valor devuelto permite que el programa principal y el workflow
    distingan una escritura correcta de un fallo de persistencia.
    """
    purgar(registro)

    directorio = os.path.dirname(ruta) or "."
    temporal = ruta + ".tmp"
    try:
        os.makedirs(directorio, exist_ok=True)
        with open(temporal, "w", encoding="utf-8") as archivo:
            json.dump(registro, archivo, ensure_ascii=False, indent=2)
        os.replace(temporal, ruta)
    except OSError as error:
        print(f"No se pudo guardar el historial '{ruta}': {error}")
        try:
            os.remove(temporal)
        except OSError:
            pass
        return False

    return True
