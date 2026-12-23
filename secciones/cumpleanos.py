"""Cumpleaños, aniversarios y otras fechas personales.

Las fechas se escriben en config.json → secciones → cumpleanos → fechas:

    [{"nombre": "Ana", "fecha": "03-15", "anio": 1990, "tipo": "cumpleaños"},
     {"nombre": "Luis y Marta", "fecha": "06-20", "tipo": "aniversario"}]

"anio" es opcional (sirve para decir cuántos años cumple) y "tipo" puede ser
"cumpleaños", "aniversario" u "otro". Avisa de las de hoy y de los próximos
7 días. Sin fechas, o sin nada cerca, la sección no sale. No usa la red.
"""

import re
from datetime import date

from secciones import comun


ID = "cumpleanos"
TITULO = "🎂 Fechas especiales"
DESCRIPCION = "Cumpleaños y aniversarios de hoy y de los próximos 7 días"
MOMENTOS = ("manana",)
ORDEN = 7

DIAS_VISTA = 7
TIPOS = ("cumpleaños", "aniversario", "otro")
EMOJIS = {"cumpleaños": "🎂", "aniversario": "💍", "otro": "📌"}
MAXIMO_NOMBRE = 60
MAXIMO_LINEAS = 8


def validar(entrada, hoy):
    """Devuelve (fecha_valida, motivo). Una de las dos es None.

    fecha_valida = {"nombre", "mes", "dia", "anio" (o None), "tipo"}.
    """
    if not isinstance(entrada, dict):
        return None, "no es un objeto {...}"
    nombre = entrada.get("nombre")
    if not isinstance(nombre, str) or not nombre.strip():
        return None, "falta el nombre"
    nombre = comun.recortar(nombre, MAXIMO_NOMBRE)
    texto_fecha = entrada.get("fecha")
    if not isinstance(texto_fecha, str) or not re.fullmatch(r"\d{2}-\d{2}", texto_fecha.strip()):
        return None, f"{nombre}: la fecha debe ser \"MM-DD\""
    mes, dia = (int(parte) for parte in texto_fecha.strip().split("-"))
    try:
        # 2000 es bisiesto: así el 29 de febrero se acepta como fecha válida.
        date(2000, mes, dia)
    except ValueError:
        return None, f"{nombre}: la fecha {texto_fecha.strip()} no existe"
    anio = entrada.get("anio")
    if anio is not None:
        if isinstance(anio, bool) or not isinstance(anio, int) or not 1900 <= anio <= hoy.year:
            return None, f"{nombre}: el año debe ser un número entre 1900 y {hoy.year}"
    tipo = entrada.get("tipo") or "cumpleaños"
    if not isinstance(tipo, str):
        tipo = "otro"
    tipo = tipo.strip().lower()
    if tipo == "cumpleanos":  # sin eñe, por si se escribe así
        tipo = "cumpleaños"
    if tipo not in TIPOS:
        tipo = "otro"
    return {"nombre": nombre, "mes": mes, "dia": dia, "anio": anio, "tipo": tipo}, None


def proxima_vez(mes, dia, hoy):
    """Próxima fecha (hoy incluido) en que cae ese MM-DD.

    El 29 de febrero se celebra el 28 en los años que no son bisiestos.
    """
    for anio in (hoy.year, hoy.year + 1):
        try:
            fecha = date(anio, mes, dia)
        except ValueError:
            fecha = date(anio, 2, 28)
        if fecha >= hoy:
            return fecha
    return None  # no ocurre nunca, pero así la función siempre devuelve algo


def frase(fecha_valida, cuando, dias):
    """Construye la línea de una fecha según su tipo y si sabemos el año."""
    nombre = comun.escapar(fecha_valida["nombre"])
    tipo = fecha_valida["tipo"]
    anios = None
    if fecha_valida["anio"]:
        anios = cuando.year - fecha_valida["anio"]
    edad = comun.cantidad_con_nombre(anios, "año", "años")
    emoji = EMOJIS[tipo]
    if dias == 0:
        if tipo == "cumpleaños":
            if anios:
                return f"{emoji} <b>¡Hoy cumple {nombre} {edad}!</b>"
            return f"{emoji} <b>¡Hoy es el cumpleaños de {nombre}!</b>"
        if tipo == "aniversario":
            extra = f" ({edad})" if anios else ""
            return f"{emoji} <b>¡Hoy es el aniversario de {nombre}{extra}!</b>"
        extra = f" (hace {edad})" if anios else ""
        return f"{emoji} <b>Hoy: {nombre}{extra}</b>"
    momento = "mañana" if dias == 1 else f"el {comun.fecha_legible(cuando)} (en {dias} días)"
    if tipo == "cumpleaños":
        if anios:
            return f"• {emoji} {nombre} cumple {edad} {momento}"
        return f"• {emoji} Cumpleaños de {nombre} {momento}"
    if tipo == "aniversario":
        extra = f" ({edad})" if anios else ""
        return f"• {emoji} Aniversario de {nombre}{extra} {momento}"
    extra = f" (hace {edad})" if anios else ""
    return f"• {emoji} {nombre}{extra} {momento}"


def generar(ctx):
    """Fechas de hoy y de los próximos días; None si no hay nada que contar."""
    # El contrato pide no lanzar nunca excepciones: si el contexto viene mal,
    # devolvemos un aviso en vez de romper.
    hoy = ctx.get("hoy") if isinstance(ctx, dict) else None
    if not isinstance(hoy, date):
        return {"texto": None, "avisos": ["el contexto no trae la fecha 'hoy'"]}
    # Si 'opciones' no es un diccionario (config.json mal escrito), se ignora.
    opciones = ctx.get("opciones")
    fechas = opciones.get("fechas") if isinstance(opciones, dict) else None
    if not fechas:
        return None
    if not isinstance(fechas, list):
        return {"texto": None, "avisos": ["'fechas' debe ser una lista"]}

    avisos = []
    proximas = []
    for indice, entrada in enumerate(fechas, start=1):
        valida, motivo = validar(entrada, hoy)
        if motivo:
            avisos.append(f"entrada {indice} ignorada: {motivo}")
            continue
        cuando = proxima_vez(valida["mes"], valida["dia"], hoy)
        dias = (cuando - hoy).days
        if dias <= DIAS_VISTA:
            proximas.append((dias, valida["nombre"].lower(), valida, cuando))

    if not proximas:
        return {"texto": None, "avisos": avisos} if avisos else None
    proximas.sort(key=lambda p: (p[0], p[1]))
    # Con muchas fechas juntas el mensaje crecería sin límite: mostramos las
    # más cercanas y resumimos el resto en una línea.
    lineas = [frase(valida, cuando, dias)
              for dias, _, valida, cuando in proximas[:MAXIMO_LINEAS]]
    if len(proximas) > MAXIMO_LINEAS:
        resto = comun.cantidad_con_nombre(len(proximas) - MAXIMO_LINEAS, "fecha", "fechas")
        lineas.append(f"… y {resto} más esta semana")
    return {"texto": "\n".join(lineas), "avisos": avisos}
