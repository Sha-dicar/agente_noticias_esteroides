"""Carga y validación del archivo de configuración del radar (config.json).

Separa la lectura y validación de categorías, fuentes y opciones de temas del
orquestador principal (noticias.py).
"""

import json


# Tipos de fuente que acepta la configuración.
TIPOS_FUENTE = ("actualidad", "analisis", "novedades", "aprender")

# Orden de las noticias de temas: "relevancia" conserva el del feed de Google
# News y "fecha" las ordena por fecha, de la más reciente a la más antigua.
ORDENES_TEMAS = ("relevancia", "fecha")
ORDEN_TEMAS_POR_DEFECTO = "relevancia"


def cargar_config(ruta):
    """Lee el JSON de configuración; devuelve el objeto o None si falla."""
    try:
        # "utf-8-sig" acepta también el BOM que añaden algunos editores.
        with open(ruta, encoding="utf-8-sig") as archivo:
            datos = json.load(archivo)
    except FileNotFoundError:
        print(f"No se encontró el archivo de configuración '{ruta}'.")
        return None
    except json.JSONDecodeError as error:
        print(f"El archivo de configuración '{ruta}' no es un JSON válido: {error}.")
        return None
    except UnicodeDecodeError:
        print(f"El archivo de configuración '{ruta}' debe guardarse en UTF-8.")
        return None
    except OSError as error:
        print(f"No se pudo leer el archivo de configuración '{ruta}': {error}")
        return None

    if not isinstance(datos, dict):
        print(f"El archivo de configuración '{ruta}' debe ser un objeto JSON.")
        return None

    return datos


def validar_fuente(fuente):
    """Devuelve None si la fuente es válida o un texto con el problema."""
    if not isinstance(fuente, dict):
        return "debe ser un objeto JSON"

    for campo in ("nombre", "url", "idioma", "tipo"):
        valor = fuente.get(campo)
        if not isinstance(valor, str) or not valor.strip():
            return f'debe tener "{campo}" como texto no vacío'

    nombre = fuente["nombre"]

    # Solo se comprueba el prefijo: es una validación sencilla, no una
    # comprobación completa de la URL.
    if not fuente["url"].strip().lower().startswith(("http://", "https://")):
        return (
            f'en la fuente "{nombre}", "url" debe empezar por http:// '
            "o https://"
        )

    if fuente["tipo"] not in TIPOS_FUENTE:
        return (
            f'en la fuente "{nombre}", "tipo" debe ser uno de: '
            + ", ".join(TIPOS_FUENTE)
        )

    # "max" es opcional. bool es subclase de int en Python, así que hay que
    # rechazarlo de forma explícita antes de comprobar el tipo entero.
    if "max" in fuente:
        maximo = fuente["max"]
        if (
            isinstance(maximo, bool)
            or not isinstance(maximo, int)
            or maximo <= 0
        ):
            return (
                f'en la fuente "{nombre}", "max" debe ser un entero '
                "mayor que cero"
            )

    # "excluir" es opcional; si existe, debe ser una lista de textos no vacíos.
    # Una lista vacía es válida y no excluye nada.
    if "excluir" in fuente:
        textos = fuente["excluir"]
        if not isinstance(textos, list) or any(
            not isinstance(texto, str) or not texto.strip()
            for texto in textos
        ):
            return (
                f'en la fuente "{nombre}", "excluir" debe ser una lista '
                "de textos no vacíos"
            )

    return None


def validar_config(datos, ruta):
    """Valida el formato de config.json y devuelve el diccionario de categorías."""
    categorias = datos.get("categorias")
    if not isinstance(categorias, dict) or not categorias:
        print(
            f"El archivo de configuración '{ruta}' debe contener un objeto "
            'no vacío en "categorias".'
        )
        return None

    for categoria_id, categoria in categorias.items():
        if not isinstance(categoria, dict):
            print(
                f"En '{ruta}', la categoría '{categoria_id}' debe ser un "
                "objeto JSON."
            )
            return None

        titulo = categoria.get("titulo")
        if not isinstance(titulo, str) or not titulo.strip():
            print(
                f"En '{ruta}', la categoría '{categoria_id}' debe tener "
                '"titulo" como texto no vacío.'
            )
            return None

        if "max" in categoria:
            maximo = categoria["max"]
            if (
                isinstance(maximo, bool)
                or not isinstance(maximo, int)
                or maximo <= 0
            ):
                print(
                    f"En '{ruta}', la categoría '{categoria_id}' debe tener "
                    '"max" como un entero mayor que cero.'
                )
                return None

        # "temas_excluir" es opcional y se valida igual que "excluir" de las
        # fuentes: una lista (puede ser vacía) de textos no vacíos.
        if "temas_excluir" in categoria:
            textos = categoria["temas_excluir"]
            if not isinstance(textos, list) or any(
                not isinstance(texto, str) or not texto.strip()
                for texto in textos
            ):
                print(
                    f"En '{ruta}', la categoría '{categoria_id}' debe tener "
                    '"temas_excluir" como una lista de textos no vacíos.'
                )
                return None

        if "temas_orden" in categoria:
            if categoria["temas_orden"] not in ORDENES_TEMAS:
                print(
                    f"En '{ruta}', la categoría '{categoria_id}' debe tener "
                    '"temas_orden" como "relevancia" o "fecha".'
                )
                return None

        if "temas_max" in categoria:
            maximo_temas = categoria["temas_max"]
            if (
                isinstance(maximo_temas, bool)
                or not isinstance(maximo_temas, int)
                or maximo_temas <= 0
            ):
                print(
                    f"En '{ruta}', la categoría '{categoria_id}' debe tener "
                    '"temas_max" como un entero mayor que cero.'
                )
                return None

        temas = categoria.get("temas")
        if temas is not None and (
            not isinstance(temas, list)
            or any(
                not isinstance(tema, str) or not tema.strip() for tema in temas
            )
        ):
            print(
                f"En '{ruta}', \"temas\" de la categoría '{categoria_id}' "
                "debe ser una lista de textos no vacíos."
            )
            return None

        # Una categoría puede no tener feeds directos ("fuentes": []) si tiene
        # temas: entonces todas sus noticias salen de Google News.
        lista_fuentes = categoria.get("fuentes")
        if not isinstance(lista_fuentes, list) or (
            not lista_fuentes and not temas
        ):
            print(
                f"En '{ruta}', la categoría '{categoria_id}' debe tener una "
                'lista no vacía en "fuentes" (o una lista vacía y "temas").'
            )
            return None

        for indice, fuente in enumerate(lista_fuentes, start=1):
            problema = validar_fuente(fuente)
            if problema:
                # Si ya conocemos el nombre, lo usamos para que el mensaje
                # identifique la fuente aunque no sea la primera de la lista.
                nombre = fuente.get("nombre") if isinstance(fuente, dict) else None
                if isinstance(nombre, str) and nombre.strip():
                    print(
                        f"En '{ruta}', categoría '{categoria_id}': "
                        f"{problema}."
                    )
                else:
                    print(
                        f"En '{ruta}', la fuente {indice} de la categoría "
                        f"'{categoria_id}' {problema}."
                    )
                return None

    return categorias
