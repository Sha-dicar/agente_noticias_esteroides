"""Diagnóstico de feeds candidatos: descarga y comprueba su estructura."""

import argparse
import calendar
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

import feedparser


CABECERAS = {
    "User-Agent": "agente-noticias-personal/0.1 (uso personal, aprendizaje)"
}
CAMPOS_INTERES = (
    "published_parsed",
    "updated_parsed",
    "summary",
    "content",
    "author",
)


def limpiar_texto(texto):
    """Reduce un mensaje a una sola línea para que no rompa el informe."""
    return " ".join(str(texto).split())


def leer_candidatos(ruta):
    """Lee las líneas categoria|nombre|url del archivo indicado.

    Ignoramos comentarios y líneas vacías para poder anotar el archivo sin
    que esas anotaciones se conviertan en feeds. Las líneas incompletas se
    avisan y se omiten para no detener el resto del diagnóstico.
    """
    candidatos = []
    try:
        with open(ruta, encoding="utf-8") as archivo:
            for numero, linea in enumerate(archivo, start=1):
                linea = linea.strip()
                if not linea or linea.startswith("#"):
                    continue

                partes = linea.split("|", 2)
                if len(partes) != 3 or any(not parte.strip() for parte in partes):
                    print(
                        f"Línea {numero} ignorada: se esperaban categoria|nombre|url."
                    )
                    continue

                categoria, nombre, url = (parte.strip() for parte in partes)
                candidatos.append((categoria, nombre, url))
    except FileNotFoundError:
        print(f"No se encontró el archivo de candidatos '{ruta}'.")
        return None
    except OSError as error:
        print(
            f"No se pudo leer el archivo de candidatos '{ruta}': "
            f"{limpiar_texto(error)}"
        )
        return None

    return candidatos


def fecha_mas_reciente(entradas):
    """Devuelve la fecha UTC más reciente de las entradas disponibles.

    feedparser entrega las fechas como struct_time en UTC. calendar.timegm
    evita que se interpreten como hora local y permite compararlas con una
    marca de tiempo común.
    """
    marcas = []
    for entrada in entradas:
        for campo in ("published_parsed", "updated_parsed"):
            fecha = entrada.get(campo)
            if not fecha:
                continue
            try:
                marcas.append(calendar.timegm(fecha))
            except (TypeError, ValueError, OverflowError):
                continue

    if not marcas:
        return "-"

    try:
        fecha_utc = datetime.fromtimestamp(max(marcas), tz=timezone.utc)
    except (OSError, OverflowError, ValueError):
        return "-"
    return fecha_utc.strftime("%Y-%m-%d %H:%M")


def tiene_imagen(entrada):
    """Indica si la primera entrada trae imagen en campos multimedia."""
    return bool(
        entrada.get("media_thumbnail")
        or entrada.get("media_content")
        or entrada.get("enclosures")
    )


def campos_primera_entrada(entrada):
    """Indica qué campos de interés están presentes en la primera entrada."""
    if not entrada:
        return "-"

    presentes = [campo for campo in CAMPOS_INTERES if entrada.get(campo)]
    detalle = ", ".join(presentes) if presentes else "-"
    imagen = "si" if tiene_imagen(entrada) else "no"
    return f"{detalle}, imagen 1a entrada: {imagen}"


def describir_bozo(feed):
    """Extrae un resumen legible de la excepción de formato de feedparser."""
    error = getattr(feed, "bozo_exception", None)
    if error is None:
        return "sin detalle"

    tipo = type(error).__name__
    mensaje = limpiar_texto(error)
    if mensaje and mensaje != tipo:
        return f"{tipo}: {mensaje}"
    return tipo


def mostrar_resultado(
    estado, categoria, nombre, titulo, codigo, entradas, bozo, fecha, campos
):
    """Imprime la línea común de todos los feeds, también en los fallos."""
    print(
        f"{estado} | {categoria} | {nombre} | título {titulo} | HTTP {codigo} | "
        f"entradas {entradas} | bozo {bozo} | última {fecha} | campos: {campos}"
    )


def comprobar_feed(categoria, nombre, url):
    """Descarga y analiza un feed; devuelve 'ok', 'aviso' o 'fallo'."""
    codigo = "-"
    motivo = None
    datos = None

    try:
        peticion = urllib.request.Request(url, headers=CABECERAS)
        # Pasamos bytes a feedparser para que la descarga use nuestro timeout
        # y nuestra cabecera, en lugar de dejar que feedparser vuelva a pedir.
        with urllib.request.urlopen(peticion, timeout=15) as respuesta:
            codigo = respuesta.getcode() or "-"
            datos = respuesta.read()
    except urllib.error.HTTPError as error:
        codigo = error.code
        motivo = f"HTTP {error.code}: {error.reason}"
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            motivo = "Timeout de 15 segundos."
        else:
            motivo = f"Error de conexión: {error.reason}"
    except TimeoutError:
        motivo = "Timeout de 15 segundos."
    except OSError as error:
        motivo = f"Error de red: {error}"
    except Exception as error:
        motivo = f"Error inesperado al descargar: {error}"

    if motivo:
        mostrar_resultado(
            "FALLO", categoria, nombre, "-", codigo, "-", "-", "-", "-"
        )
        print(f"  Motivo: {limpiar_texto(motivo)}")
        return "fallo"

    try:
        feed = feedparser.parse(datos)
    except Exception as error:
        mostrar_resultado(
            "FALLO", categoria, nombre, "-", codigo, "-", "-", "-", "-"
        )
        print(f"  Motivo: excepción al analizar el feed: {limpiar_texto(error)}")
        return "fallo"

    datos_feed = getattr(feed, "feed", None) or {}
    titulo = limpiar_texto(datos_feed.get("title") or "-")
    entradas = getattr(feed, "entries", []) or []
    bozo = 1 if getattr(feed, "bozo", False) else 0
    fecha = fecha_mas_reciente(entradas) if entradas else "-"
    campos = campos_primera_entrada(entradas[0]) if entradas else "-"
    total = len(entradas)

    if not entradas:
        mostrar_resultado(
            "FALLO", categoria, nombre, titulo, codigo, 0, bozo, fecha, campos
        )
        if bozo:
            print(f"  Motivo: XML inválido sin entradas ({describir_bozo(feed)}).")
        else:
            print("  Motivo: el feed no contiene entradas utilizables.")
        return "fallo"

    mostrar_resultado(
        "OK", categoria, nombre, titulo, codigo, total, bozo, fecha, campos
    )

    if bozo:
        # bozo no invalida por sí solo el feed: feedparser puede recuperar
        # entradas útiles, pero conviene dejar constancia del problema.
        print(
            f"  Aviso: bozo=1 ({describir_bozo(feed)}); "
            f"{total} entradas legibles."
        )
        return "aviso"

    return "ok"


def mostrar_resumen(resultados):
    """Separa los resultados en OK, OK con aviso y FALLO."""
    ok = [resultado for resultado in resultados if resultado[0] == "ok"]
    avisos = [resultado for resultado in resultados if resultado[0] == "aviso"]
    fallos = [resultado for resultado in resultados if resultado[0] == "fallo"]

    print()
    print(
        f"Resumen: {len(ok)} OK, {len(avisos)} OK con aviso, "
        f"{len(fallos)} FALLO."
    )

    if avisos:
        nombres = "; ".join(
            f"{categoria}/{nombre}" for _, categoria, nombre in avisos
        )
        print(f"Con aviso: {nombres}.")
    else:
        print("Con aviso: ninguno.")

    if fallos:
        nombres = "; ".join(
            f"{categoria}/{nombre}" for _, categoria, nombre in fallos
        )
        print(f"Fallan: {nombres}.")
    else:
        print("Fallan: ninguno.")


def main():
    """Lee los argumentos y comprueba los feeds en orden."""
    parser = argparse.ArgumentParser(
        description="Descarga y comprueba los feeds candidatos."
    )
    parser.add_argument(
        "--archivo",
        default="feeds_candidatos.txt",
        metavar="RUTA",
        help="archivo de feeds (por defecto: feeds_candidatos.txt)",
    )
    argumentos = parser.parse_args()

    candidatos = leer_candidatos(argumentos.archivo)
    if candidatos is None:
        return
    if not candidatos:
        print(f"El archivo '{argumentos.archivo}' no contiene feeds válidos.")
        return

    print(
        "Nota: 'imagen 1a entrada' solo mira media_thumbnail, media_content o "
        "enclosures de la primera entrada. 'no' no significa que el feed no "
        "tenga imágenes, y las imágenes dentro del HTML del contenido no se "
        "detectan con este cambio."
    )
    print()

    resultados = []
    for indice, (categoria, nombre, url) in enumerate(candidatos):
        if indice:
            # Espaciamos las peticiones para no saturar los servidores.
            time.sleep(1)
        try:
            grupo = comprobar_feed(categoria, nombre, url)
        except Exception as error:
            # Última barrera para que un fallo imprevisto no muestre una traza.
            mostrar_resultado(
                "FALLO", categoria, nombre, "-", "-", "-", "-", "-", "-"
            )
            print(f"  Motivo: error inesperado: {limpiar_texto(error)}")
            grupo = "fallo"
        resultados.append((grupo, categoria, nombre))

    mostrar_resumen(resultados)


if __name__ == "__main__":
    main()
