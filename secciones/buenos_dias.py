"""Saludo de cabecera del boletín de la mañana.

Dice qué día es, cuánto llevamos de año (con una barrita de progreso), el
número de semana ISO y cuánto falta para la próxima fecha señalada
(Nochebuena, Reyes, Semana Santa, el verano...). No usa la red: todo se
calcula con la fecha de hoy, así que nunca falla por una API caída.
"""

from datetime import date, timedelta

from secciones import comun


ID = "buenos_dias"
TITULO = "🗓️ Tu día"
DESCRIPCION = "Saludo con la fecha, el progreso del año y la cuenta atrás"
MOMENTOS = ("manana",)
ORDEN = 1

ANCHO_BARRA = 10

# Fechas señaladas fijas: (mes, día, nombre para "faltan X días para...",
# frase para "¡Hoy ...!", emoji). Las estaciones usan la fecha habitual; el
# día astronómico exacto puede variar uno arriba o abajo según el año.
FECHAS_FIJAS = [
    (1, 1, "Año Nuevo", "es Año Nuevo", "🥂"),
    (1, 6, "Reyes", "es el día de Reyes", "👑"),
    (2, 14, "San Valentín", "es San Valentín", "💘"),
    (3, 20, "la primavera", "empieza la primavera", "🌸"),
    (4, 23, "el Día del Libro", "es el Día del Libro", "📚"),
    (6, 21, "el verano", "empieza el verano", "🏖️"),
    (6, 23, "la noche de San Juan", "es la noche de San Juan", "🔥"),
    (9, 23, "el otoño", "empieza el otoño", "🍂"),
    (10, 31, "Halloween", "es Halloween", "🎃"),
    (12, 21, "el invierno", "empieza el invierno", "❄️"),
    (12, 24, "Nochebuena", "es Nochebuena", "🎄"),
    (12, 25, "Navidad", "es Navidad", "🎁"),
    (12, 31, "Nochevieja", "es Nochevieja", "🍇"),
]


def domingo_de_pascua(anio):
    """Calcula el Domingo de Pascua con el algoritmo anónimo gregoriano.

    Es el "computus" clásico (Meeus/Jones/Butcher): solo usa divisiones
    enteras y restos, y vale para cualquier año del calendario gregoriano.
    """
    a = anio % 19
    b, c = divmod(anio, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    dl = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * dl) // 451
    mes = (h + dl - 7 * m + 114) // 31
    dia = (h + dl - 7 * m + 114) % 31 + 1
    return date(anio, mes, dia)


def fechas_senaladas(anio):
    """Lista de (fecha, nombre, frase_hoy, emoji) de un año, ordenada."""
    fechas = [
        (date(anio, mes, dia), nombre, frase, emoji)
        for mes, dia, nombre, frase, emoji in FECHAS_FIJAS
    ]
    # La Semana Santa empieza el Domingo de Ramos, una semana antes de Pascua.
    ramos = domingo_de_pascua(anio) - timedelta(days=7)
    fechas.append((ramos, "Semana Santa", "empieza la Semana Santa", "✝️"))
    return sorted(fechas)


def barra(porcentaje, ancho=ANCHO_BARRA):
    """Barra de texto ▓░. Redondea hacia abajo para no llenarla antes de tiempo."""
    porcentaje = max(0, min(100, porcentaje))
    llenos = int(porcentaje * ancho // 100)
    return "▓" * llenos + "░" * (ancho - llenos)


def linea_saludo(hoy):
    """'☀️ Buenos días, hoy es lunes 21 de diciembre (día 355 del año, quedan 10)'."""
    dia_del_anio = hoy.timetuple().tm_yday
    total = 366 if _es_bisiesto(hoy.year) else 365
    quedan = total - dia_del_anio
    if quedan == 0:
        resto = "último día del año"
    elif quedan == 1:
        resto = "queda 1"
    else:
        resto = f"quedan {quedan}"
    return (
        f"☀️ <b>Buenos días</b>, hoy es {comun.fecha_legible(hoy)} "
        f"(día {dia_del_anio} del año, {resto})"
    )


def _es_bisiesto(anio):
    """Año bisiesto del calendario gregoriano."""
    return anio % 4 == 0 and (anio % 100 != 0 or anio % 400 == 0)


def linea_progreso(hoy):
    """Barra con el porcentaje del año transcurrido y la semana ISO."""
    dia_del_anio = hoy.timetuple().tm_yday
    total = 366 if _es_bisiesto(hoy.year) else 365
    porcentaje = dia_del_anio * 100 / total
    semana = hoy.isocalendar()[1]
    # Redondeamos hacia abajo, igual que la barra: así el 30 de diciembre
    # no dice "100 %" con la barra aún sin llenar.
    return (
        f"📊 {barra(porcentaje)} {int(porcentaje)} % del año"
        f" · semana {semana}"
    )


def lineas_cuenta_atras(hoy):
    """'¡Hoy es X!' si toca, y siempre la cuenta atrás a la siguiente fecha."""
    # Juntamos este año y el siguiente para que en diciembre se vea Reyes, etc.
    todas = fechas_senaladas(hoy.year) + fechas_senaladas(hoy.year + 1)
    lineas = []
    for fecha, _nombre, frase, emoji in todas:
        if fecha == hoy:
            lineas.append(f"🎉 ¡Hoy {frase}! {emoji}")
    futuras = [f for f in todas if f[0] > hoy]
    if futuras:
        # Puede haber dos fechas el mismo día (p. ej. el Domingo de Ramos cae
        # algún año el 20 de marzo, con la primavera): las juntamos todas.
        fecha = futuras[0][0]
        mismas = [f for f in futuras if f[0] == fecha]
        nombres = " y ".join(f[1] for f in mismas)
        frases = " y ".join(f[2] for f in mismas)
        emojis = "".join(f[3] for f in mismas)
        dias = (fecha - hoy).days
        if dias == 1:
            lineas.append(f"⏳ ¡Mañana {frases}! {emojis}")
        else:
            lineas.append(f"⏳ Faltan {dias} días para {nombres} {emojis}")
    return lineas


def generar(ctx):
    """Saludo de la mañana. Sin red: no puede fallar por descargas."""
    # El contrato pide no lanzar nunca excepciones: si el contexto viene mal,
    # devolvemos un aviso en vez de romper.
    hoy = ctx.get("hoy") if isinstance(ctx, dict) else None
    if not isinstance(hoy, date):
        return {"texto": None, "avisos": ["el contexto no trae la fecha 'hoy'"]}
    lineas = [linea_saludo(hoy), linea_progreso(hoy)]
    lineas.extend(lineas_cuenta_atras(hoy))
    return {"texto": "\n".join(lineas), "avisos": []}
