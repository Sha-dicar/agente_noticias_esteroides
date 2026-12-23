"""Precios de la gasolina 95 y del gasóleo A (lunes y viernes).

Fuente: servicio REST del Ministerio para la Transición Ecológica
(sedeaplicaciones.minetur.gob.es/ServiciosRESTCarburantes), gratuito y sin
clave. Devuelve todas las gasolineras de una provincia con sus precios.

Opciones en config.json → secciones → carburantes:
    "provincia": código INE de la provincia (28 = Madrid, por defecto).
    "municipio": nombre del municipio para afinar (opcional), p. ej. "Getafe".

Ojo: los precios llegan como texto con coma decimal ("1,459"), y las
gasolineras que no venden un combustible lo traen vacío ("").
"""

import unicodedata

from secciones import comun


ID = "carburantes"
TITULO = "⛽ Carburantes"
DESCRIPCION = "Media y gasolineras más baratas de gasolina 95 y gasóleo A (lunes y viernes)"
MOMENTOS = ("manana",)
ORDEN = 45
DIAS_SEMANA = (0, 4)  # lunes y viernes: antes de la semana y del fin de semana

URL = (
    "https://sedeaplicaciones.minetur.gob.es/ServiciosRESTCarburantes/"
    "PreciosCarburantes/EstacionesTerrestres/FiltroProvincia/{provincia:02d}"
)
URL_MAPA = "https://geoportalgasolineras.es/"

PROVINCIA_POR_DEFECTO = 28  # Madrid

# (nombre que se muestra, campo de la API).
COMBUSTIBLES = [
    ("Gasolina 95", "Precio Gasolina 95 E5"),
    ("Gasóleo A", "Precio Gasoleo A"),
]
CUANTAS_BARATAS = 3

# Precios fuera de este rango (€/litro) se consideran errores de la fuente.
PRECIO_MINIMO = 0.5
PRECIO_MAXIMO = 5.0


def normalizar(texto):
    """Minúsculas y sin tildes, para comparar nombres de municipio."""
    sin_tildes = unicodedata.normalize("NFKD", str(texto or ""))
    sin_tildes = "".join(c for c in sin_tildes if not unicodedata.combining(c))
    return " ".join(sin_tildes.lower().split())


def provincia_valida(opciones):
    """Código de provincia de las opciones (1-52) o Madrid."""
    try:
        provincia = int(opciones.get("provincia", PROVINCIA_POR_DEFECTO))
    except (TypeError, ValueError, OverflowError):
        # OverflowError: int() de un infinito (p. ej. 1e999 en el JSON).
        return PROVINCIA_POR_DEFECTO
    return provincia if 1 <= provincia <= 52 else PROVINCIA_POR_DEFECTO


def leer_precio(texto):
    """'1,459' → 1.459. Devuelve None si está vacío o no es un precio."""
    if not isinstance(texto, str):
        return None
    try:
        precio = float(texto.strip().replace(",", "."))
    except ValueError:
        return None
    if not PRECIO_MINIMO <= precio <= PRECIO_MAXIMO:
        return None
    return precio


def bonito(texto):
    """La API da las direcciones en MAYÚSCULAS; así se leen mejor."""
    texto = " ".join(str(texto or "").split())
    return texto.title() if texto.isupper() else texto


def estaciones(datos, municipio=None):
    """Lista de gasolineras (diccionarios) filtrada por municipio si se pide."""
    if not isinstance(datos, dict):
        return []
    lista = datos.get("ListaEESSPrecio")
    if not isinstance(lista, list):
        return []
    lista = [e for e in lista if isinstance(e, dict)]
    if municipio:
        buscado = normalizar(municipio)
        lista = [e for e in lista if normalizar(e.get("Municipio")) == buscado]
    return lista


def bloque_combustible(nombre, campo, lista):
    """Líneas de un combustible: media y las más baratas. None si no hay."""
    con_precio = []
    for estacion in lista:
        precio = leer_precio(estacion.get(campo))
        if precio is not None:
            con_precio.append((precio, estacion))
    if not con_precio:
        return None
    media = sum(p for p, _ in con_precio) / len(con_precio)
    con_precio.sort(key=lambda p: p[0])
    lineas = [
        f"<b>{nombre}</b>: media {comun.numero(media, 3)} €/l "
        f"({comun.cantidad_con_nombre(len(con_precio), 'gasolinera', 'gasolineras')})"
    ]
    for precio, estacion in con_precio[:CUANTAS_BARATAS]:
        rotulo = comun.recortar(bonito(estacion.get("Rótulo")) or "Sin rótulo", 25)
        direccion = comun.recortar(bonito(estacion.get("Dirección")), 40)
        municipio = comun.recortar(bonito(estacion.get("Municipio")), 25)
        lineas.append(
            f"   {comun.numero(precio, 3)} € · {comun.escapar(rotulo)} — "
            f"{comun.escapar(direccion)} ({comun.escapar(municipio)})"
        )
    return lineas


def generar(ctx):
    """Media y gasolineras más baratas de la provincia (o del municipio)."""
    opciones = ctx.get("opciones")
    if not isinstance(opciones, dict):
        opciones = {}
    provincia = provincia_valida(opciones)
    municipio = str(opciones.get("municipio") or "").strip()
    datos, motivo = ctx["descargar_json"](URL.format(provincia=provincia))
    if motivo:
        return {"texto": None, "avisos": [motivo]}

    lista = estaciones(datos, municipio)
    if not lista:
        donde = f"el municipio «{municipio}»" if municipio else f"la provincia {provincia}"
        return {"texto": None, "avisos": [f"sin gasolineras para {donde}"]}

    lineas = []
    for nombre, campo in COMBUSTIBLES:
        bloque = bloque_combustible(nombre, campo, lista)
        if bloque:
            lineas.extend(bloque)
    if not lineas:
        return {"texto": None, "avisos": ["ninguna gasolinera trae precios válidos"]}

    # El nombre de la provincia sale de los propios datos (p. ej. "MADRID").
    zona = municipio or bonito(lista[0].get("Provincia")) or f"provincia {provincia}"
    zona = comun.recortar(zona, 40)
    cabecera = f"<i>{comun.escapar(zona)} · {comun.fecha_legible(ctx['hoy'])}</i>"
    pie = comun.enlace(URL_MAPA, "Mapa oficial de gasolineras")
    return {"texto": "\n".join([cabecera] + lineas + [pie]), "avisos": []}
