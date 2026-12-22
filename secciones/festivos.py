"""Próximos festivos en España (nacionales y de tu comunidad autónoma).

Fuente: Nager.Date (https://date.nager.at), gratuita y sin clave. Muestra los
festivos de los próximos 21 días y avisa de puentes posibles (festivo en
martes o jueves) y de fines de semana largos (tres días libres o más).

Opción en config.json → secciones → festivos → comunidad: código ISO de la
comunidad, por ejemplo "ES-MD" (Madrid, por defecto), "ES-CT" o "ES-AN".
"""

import re
from datetime import date, timedelta

from secciones import comun


ID = "festivos"
TITULO = "🏖️ Próximos festivos"
DESCRIPCION = "Festivos nacionales y de tu comunidad en 21 días, con puentes"
MOMENTOS = ("manana",)
DIAS_SEMANA = (0, 4)  # lunes y viernes: para planificar la semana y el finde
ORDEN = 6

URL = "https://date.nager.at/api/v3/PublicHolidays/{anio}/ES"
DIAS_VISTA = 21
COMUNIDAD_POR_DEFECTO = "ES-MD"
MAXIMO_FESTIVOS = 5
MAXIMO_NOMBRES = 100  # tope de la lista de nombres de un mismo día

# Nager.Date da el "localName" casi siempre en castellano, pero algunos llegan
# en catalán, gallego o incluso en inglés. Los normalizamos con un diccionario
# de nombres conocidos (se puede ampliar si aparece alguno nuevo).
NOMBRES_EN_ESPANOL = {
    "Dia de les Illes Balears": "Día de las Illes Balears",
    "Diada Nacional de Catalunya": "Diada Nacional de Cataluña",
    "Dia de la Comunitat Valenciana": "Día de la Comunitat Valenciana",
    "Día das Letras Galegas": "Día de las Letras Gallegas",
    "Sant Joan": "San Juan",
    "Sant Esteve": "San Esteban",
    "Feast of Saint Stephen": "San Esteban",
    "Fiesta del trabajo": "Fiesta del Trabajo",
    "Día de todos los Santos": "Día de Todos los Santos",
    "Sustitución 15 de agosto": "Asunción (se traslada el festivo del 15 de agosto)",
}

# Si no hay "localName" (o es igual que el nombre en inglés), traducimos el
# "name" en inglés con esta tabla.
NOMBRES_DESDE_INGLES = {
    "New Year's Day": "Año Nuevo",
    "Epiphany": "Día de Reyes",
    "Saint Joseph's Day": "San José",
    "Maundy Thursday": "Jueves Santo",
    "Good Friday": "Viernes Santo",
    "Easter Monday": "Lunes de Pascua",
    "Labour Day": "Fiesta del Trabajo",
    "Whit Monday": "Lunes de Pentecostés",
    "St. John's Day": "San Juan",
    "Assumption": "Asunción",
    "National Day of Spain": "Fiesta Nacional de España",
    "All Saints Day": "Día de Todos los Santos",
    "Constitution Day": "Día de la Constitución",
    "Immaculate Conception": "Inmaculada Concepción",
    "Christmas Day": "Navidad",
    "St. Stephen's Day": "San Esteban",
    "National Day of Catalonia": "Diada Nacional de Cataluña",
    "Day of the Balearic Islands": "Día de las Illes Balears",
    "Day of the Valencian Community": "Día de la Comunitat Valenciana",
    "Galician Literature Day": "Día de las Letras Gallegas",
}

COMUNIDADES = {
    "ES-AN": "Andalucía",
    "ES-AR": "Aragón",
    "ES-AS": "Asturias",
    "ES-CB": "Cantabria",
    "ES-CE": "Ceuta",
    "ES-CL": "Castilla y León",
    "ES-CM": "Castilla-La Mancha",
    "ES-CN": "Canarias",
    "ES-CT": "Cataluña",
    "ES-EX": "Extremadura",
    "ES-GA": "Galicia",
    "ES-IB": "Illes Balears",
    "ES-MC": "Región de Murcia",
    "ES-MD": "Comunidad de Madrid",
    "ES-ML": "Melilla",
    "ES-NC": "Navarra",
    "ES-PV": "País Vasco",
    "ES-RI": "La Rioja",
    "ES-VC": "Comunitat Valenciana",
}


def comunidad_elegida(opciones):
    """Devuelve (código, aviso). Si la opción no vale, Madrid y un aviso."""
    if not isinstance(opciones, dict):
        opciones = {}
    codigo = opciones.get("comunidad")
    if codigo is None:
        return COMUNIDAD_POR_DEFECTO, None
    codigo = str(codigo).strip().upper()
    if codigo in COMUNIDADES:
        return codigo, None
    return COMUNIDAD_POR_DEFECTO, (
        f"comunidad '{comun.recortar(codigo, 20)}' desconocida, uso {COMUNIDAD_POR_DEFECTO}"
    )


def nombre_en_espanol(entrada):
    """Nombre del festivo en castellano (o None si no trae ninguno válido)."""
    local = entrada.get("localName")
    ingles = entrada.get("name")
    local = local.strip() if isinstance(local, str) else ""
    ingles = ingles.strip() if isinstance(ingles, str) else ""
    if local in NOMBRES_EN_ESPANOL:
        return NOMBRES_EN_ESPANOL[local]
    # Si el nombre "local" es distinto del inglés, damos por hecho que está
    # en castellano; si coincide (o falta), probamos a traducir el inglés.
    if local and local != ingles:
        return local
    if ingles in NOMBRES_DESDE_INGLES:
        return NOMBRES_DESDE_INGLES[ingles]
    return local or ingles or None


def leer_festivos(datos, comunidad):
    """Convierte la respuesta de la API en {fecha: [nombres]} de esta comunidad.

    Un festivo entra si es nacional ("global": true) o si su lista
    "counties" incluye la comunidad. Las entradas raras se saltan.
    """
    festivos = {}
    if not isinstance(datos, list):
        return festivos
    for entrada in datos:
        if not isinstance(entrada, dict):
            continue
        texto_fecha = entrada.get("date")
        if not isinstance(texto_fecha, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", texto_fecha):
            continue
        try:
            fecha = date.fromisoformat(texto_fecha)
        except ValueError:
            continue
        regiones = entrada.get("counties") or []
        nacional = entrada.get("global") is True
        if not nacional and not (isinstance(regiones, list) and comunidad in regiones):
            continue
        nombre = nombre_en_espanol(entrada)
        if not nombre:
            continue
        nombre += "" if nacional else " (regional)"
        festivos.setdefault(fecha, [])
        if nombre not in festivos[fecha]:
            festivos[fecha].append(nombre)
    return festivos


def es_libre(dia, festivos):
    """Un día es libre si es sábado, domingo o festivo."""
    return dia.weekday() >= 5 or dia in festivos


def bloque_libre(dia, festivos):
    """Primer y último día del tramo de días libres seguidos que incluye `dia`."""
    inicio = fin = dia
    while es_libre(inicio - timedelta(days=1), festivos):
        inicio -= timedelta(days=1)
    while es_libre(fin + timedelta(days=1), festivos):
        fin += timedelta(days=1)
    return inicio, fin


def nota_del_festivo(dia, festivos):
    """Texto de puente o fin de semana largo (o "" si no aplica)."""
    inicio, fin = bloque_libre(dia, festivos)
    dias_libres = (fin - inicio).days + 1
    if dias_libres >= 3:
        return (
            f"🎉 {dias_libres} días libres seguidos: "
            f"del {comun.fecha_legible(inicio)} al {comun.fecha_legible(fin)}"
        )
    if dia.weekday() == 1:
        return "🌉 posible puente (con el lunes)"
    if dia.weekday() == 3:
        return "🌉 posible puente (con el viernes)"
    if dia.weekday() >= 5:
        return "😕 cae en fin de semana"
    return ""


def cuando(dias):
    """'hoy', 'mañana' o 'en N días'."""
    if dias == 0:
        return "hoy"
    if dias == 1:
        return "mañana"
    return f"en {dias} días"


def generar(ctx):
    """Festivos de los próximos 21 días; None si no hay ninguno."""
    # El contrato pide no lanzar nunca excepciones: si el contexto viene mal,
    # devolvemos un aviso en vez de romper.
    hoy = ctx.get("hoy") if isinstance(ctx, dict) else None
    descargar = ctx.get("descargar_json") if isinstance(ctx, dict) else None
    if not isinstance(hoy, date) or not callable(descargar):
        return {"texto": None, "avisos": ["el contexto no trae 'hoy' o 'descargar_json'"]}
    comunidad, aviso = comunidad_elegida(ctx.get("opciones"))
    avisos = [aviso] if aviso else []
    # En diciembre los 21 días pueden llegar a enero: pedimos también el año que viene.
    anios = [hoy.year, hoy.year + 1] if hoy.month == 12 else [hoy.year]

    festivos = {}
    descargados = 0
    for anio in anios:
        datos, motivo = descargar(URL.format(anio=anio))
        if motivo:
            avisos.append(f"festivos de {anio}: {motivo}")
            continue
        if not isinstance(datos, list):
            avisos.append(f"festivos de {anio}: respuesta con formato inesperado")
            continue
        descargados += 1
        for fecha, nombres in leer_festivos(datos, comunidad).items():
            lista = festivos.setdefault(fecha, [])
            for nombre in nombres:
                if nombre not in lista:
                    lista.append(nombre)

    if not descargados:
        return {"texto": None, "avisos": avisos}

    limite = hoy + timedelta(days=DIAS_VISTA)
    proximos = sorted(f for f in festivos if hoy <= f <= limite)
    if not proximos:
        return {"texto": None, "avisos": avisos} if avisos else None

    lineas = [f"<i>Próximos {DIAS_VISTA} días · {comun.escapar(COMUNIDADES[comunidad])}</i>"]
    bloques_avisados = set()
    for fecha in proximos[:MAXIMO_FESTIVOS]:
        nombres = comun.recortar(" / ".join(festivos[fecha]), MAXIMO_NOMBRES)
        lineas.append(
            f"📅 <b>{comun.fecha_legible(fecha).capitalize()}</b> "
            f"({cuando((fecha - hoy).days)}): {comun.escapar(nombres)}"
        )
        # Si dos festivos forman el mismo puente largo, la nota sale una vez.
        bloque = bloque_libre(fecha, festivos)
        nota = nota_del_festivo(fecha, festivos)
        if nota and (bloque not in bloques_avisados or not nota.startswith("🎉")):
            lineas.append(f"   {nota}")
        bloques_avisados.add(bloque)
    return {"texto": "\n".join(lineas), "avisos": avisos}
