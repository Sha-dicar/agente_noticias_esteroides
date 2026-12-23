"""Presentación del radar en la terminal.

Separa lo que se imprime del cálculo del radar (noticias.construir_radar).
`hace_cuanto` también lo usa el formato de Telegram.
"""

import re
import textwrap
import time
from datetime import datetime

import fuentes


# Una fuente que descarga bien pero cuya entrada más reciente supera estos
# días se considera "dormida" (por ejemplo, un feed congelado). Es solo un
# aviso: no cuenta como error.
DIAS_FUENTE_DORMIDA = 60


def mostrar_dormidas(radar):
    """Muestra las fuentes dormidas; no imprime nada si no hay ninguna."""
    dormidas = radar.get("dormidas") or []
    if not dormidas:
        return

    print(f"Fuentes sin publicar hace más de {DIAS_FUENTE_DORMIDA} días:")
    for dormida in dormidas:
        categoria = dormida.get("categoria") or "sin categoría"
        fuente = dormida.get("fuente") or "sin nombre"
        dias = dormida.get("dias")
        print(f"- {categoria} / {fuente}: última entrada hace {dias} días.")


def recortar(texto, limite):
    """Recorta en el último espacio antes del límite y añade '…'."""
    texto = " ".join(texto.split())
    if len(texto) <= limite:
        return texto

    corte = texto.rfind(" ", 0, limite)
    if corte <= 0:
        corte = limite - 1
    return texto[:corte].rstrip() + "…"


def elegir_plural(cantidad, singular, plural):
    """Devuelve la forma singular o plural según la cantidad."""
    return singular if cantidad == 1 else plural


def mostrar_descripcion(texto):
    """Muestra un texto ajustado a 100 columnas con sangría de 3 espacios."""
    print(
        textwrap.fill(
            texto,
            width=100,
            initial_indent="   ",
            subsequent_indent="   ",
        )
    )


def hace_cuanto(fecha):
    """Devuelve un texto relativo como 'hace 3 h' para una fecha UTC."""
    segundos = max(0, int(time.time() - fecha))
    if segundos < 60:
        return "hace un momento"

    minutos = segundos // 60
    if minutos < 60:
        return f"hace {minutos} min"

    horas = minutos // 60
    if horas < 24:
        return f"hace {horas} h"

    dias = horas // 24
    if dias == 1:
        return "hace 1 día"
    return f"hace {dias} días"


def formatear_fecha(fecha):
    """Convierte un timestamp UTC a la hora local del sistema."""
    try:
        return datetime.fromtimestamp(fecha).strftime("%Y-%m-%d %H:%M")
    except (OSError, OverflowError, ValueError):
        # Algún feed trae años absurdos (9999) que el sistema no admite.
        return "fecha no válida"


def mostrar_noticia(noticia, numero, max_descripcion):
    """Muestra una noticia normalizada del radar."""
    titulo = fuentes.limpiar_texto(noticia["titulo"])
    # Noticias que mencionan a un jugador o equipo seguido (seguidos.py).
    if noticia.get("seguido"):
        titulo = f"⭐ {titulo}"
    print(f"{numero}. {titulo}")
    print(
        f"   {noticia['fuente']} · {hace_cuanto(noticia['fecha'])} · "
        f"{formatear_fecha(noticia['fecha'])}"
    )
    print(f"   {noticia['enlace']}")

    descripcion = recortar(noticia["descripcion"], max_descripcion)
    if descripcion:
        mostrar_descripcion(descripcion)
    print()


def normalizar_motivo(motivo, limite=200):
    """Deja el motivo en una sola línea, sin URLs y con longitud limitada."""
    texto = " ".join(str(motivo or "").split())
    texto = re.sub(r"https?://\S+", "[url omitida]", texto)
    return texto[:limite]


def mostrar_avisos(radar):
    """Muestra las fuentes fallidas sin incluir URL ni datos sensibles."""
    avisos = radar.get("avisos") or []
    if not avisos:
        return

    print("Fuentes con error:")
    for aviso in avisos:
        categoria = aviso.get("categoria") or "sin categoría"
        fuente = aviso.get("fuente") or "sin nombre"
        motivo = normalizar_motivo(aviso.get("motivo")) or "sin detalle"
        print(f"- {categoria} / {fuente}: {motivo}")


ETIQUETAS_DESCARTE = {
    "misma_historia": "misma historia",
    "historial": "misma historia (historial)",
    "duplicada": "duplicada",
}


def _lineas_descartes(descartes, categoria_id=None):
    """Da formato a los descartes de una categoría, uno por pareja de líneas.

    Si la noticia con la que coincidió es de otra categoría, se indica cuál.
    """
    lineas = []
    for descarte in descartes:
        etiqueta = ETIQUETAS_DESCARTE.get(descarte["motivo"], descarte["motivo"])
        lineas.append(
            f"  [{etiqueta}] «{descarte['titulo']}» ({descarte['fuente']})"
        )
        if descarte.get("coincide_titulo"):
            otra_categoria = descarte.get("coincide_categoria")
            nota = (
                f" [categoría: {otra_categoria}]"
                if otra_categoria and otra_categoria != categoria_id
                else ""
            )
            lineas.append(
                f"      ≈ «{descarte['coincide_titulo']}» "
                f"({descarte.get('coincide_fuente') or 'sin fuente'}){nota}"
            )
        else:
            lineas.append("      ≈ (noticia ya mostrada en otra categoría)")
    return lineas


def mostrar_descartes(radar):
    """Imprime el detalle de descartes de todas las categorías (--detalle).

    Se usa en los modos de Telegram, que no pasan por mostrar_radar. No imprime
    nada si el radar no incluye "descartes". No afecta a los mensajes.
    """
    for categoria in radar["categorias"]:
        descartes = categoria.get("descartes")
        if not descartes:
            continue
        print(f"Descartadas en detalle - {categoria['titulo']}:")
        for linea in _lineas_descartes(descartes, categoria["id"]):
            print(linea)
        print()


def mostrar_radar(radar, max_descripcion):
    """Imprime el radar calculado y el resumen de descartes."""
    for categoria in radar["categorias"]:
        print(f"=== {categoria['titulo']} ===")

        # Los avisos van tras la cabecera de su categoría, igual que cuando
        # se imprimían durante la descarga de cada fuente.
        for aviso in radar["avisos"]:
            if aviso["categoria"] == categoria["id"]:
                print(
                    f'Aviso: la fuente "{aviso["fuente"]}" falló: '
                    f'{aviso["motivo"]}'
                )

        if categoria["noticias"]:
            for numero, noticia in enumerate(categoria["noticias"], start=1):
                if numero > 1:
                    print("-" * 40)
                mostrar_noticia(noticia, numero, max_descripcion)
        else:
            print("Sin novedades en esta categoría.")
            print()

        partes = []
        sin_fecha = categoria["omitidas"]["sin_fecha"]
        excluidas = categoria["omitidas"]["excluidas"]
        duplicadas = categoria["omitidas"]["duplicadas"]
        ya_vistas = categoria["omitidas"]["ya_vistas"]
        contenido = categoria["omitidas"].get("contenido", 0)
        misma_historia_repetida = categoria["omitidas"].get("misma_historia", 0)
        if sin_fecha:
            partes.append(f"{sin_fecha} sin fecha")
        if contenido:
            texto_contenido = elegir_plural(
                contenido,
                "descartada por contenido",
                "descartadas por contenido",
            )
            partes.append(f"{contenido} {texto_contenido}")
        if excluidas:
            partes.append(
                f"{excluidas} "
                f"{elegir_plural(excluidas, 'excluida', 'excluidas')}"
            )
        if duplicadas:
            partes.append(
                f"{duplicadas} "
                f"{elegir_plural(duplicadas, 'duplicada', 'duplicadas')}"
            )
        if misma_historia_repetida:
            partes.append(f"{misma_historia_repetida} misma historia")
        if ya_vistas:
            partes.append(
                f"{ya_vistas} "
                f"{elegir_plural(ya_vistas, 'ya vista', 'ya vistas')}"
            )
        if partes:
            print("Omitidas: " + ", ".join(partes))
        if categoria.get("descartes"):
            print("Descartadas en detalle:")
            for linea in _lineas_descartes(
                categoria["descartes"], categoria["id"]
            ):
                print(linea)
        print()

    print(
        f"Fuentes consultadas: {radar['resumen']['fuentes_consultadas']}, "
        f"con error: {radar['resumen']['con_error']}."
    )
