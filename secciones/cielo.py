"""Cielo de esta noche: Luna, Sol y próximos hitos astronómicos, SIN red.

Todo se calcula con matemáticas, así que esta sección nunca falla por la red:
- Fases de la Luna: el mes sinódico (29,53 días entre lunas nuevas) contado
  desde una luna nueva conocida (6 de enero de 2000), más las correcciones
  principales del libro "Astronomical Algorithms" de Jean Meeus, que bajan el
  error de unas 14 horas a menos de una hora.
- Salida y puesta del Sol: la ecuación de la hoja de cálculo del NOAA
  (Administración Oceánica y Atmosférica de EE. UU.).
- Solsticios y equinoccios: fórmula media de Meeus (error de minutos).

Las horas se dan en hora peninsular española (CET/CEST). La regla de cambio de
hora de la UE se calcula aquí mismo para no depender de la base de datos de
zonas horarias, que en Windows no siempre está instalada.

Opciones en config.json → secciones → cielo (todas opcionales):
    {"lugar": "Madrid", "lat": 40.4168, "lon": -3.7038}
"""

import math
from datetime import date, datetime, timedelta, timezone

from secciones import comun


ID = "cielo"
TITULO = "🌌 Cielo de esta noche"
DESCRIPCION = "Fase lunar, salida y puesta del sol y próximos hitos (sin red)"
MOMENTOS = ("noche",)
ORDEN = 90

LUGAR_POR_DEFECTO = {"lugar": "Madrid", "lat": 40.4168, "lon": -3.7038}

MES_SINODICO = 29.530588861       # días entre dos lunas nuevas (de media)
DIAS_AVISO_ESTACION = 15          # solsticio/equinoccio: avisar si faltan < 15 días

# Fases en el orden en que ocurren, de 0 (luna nueva) a 7.
FASES = (
    ("🌑", "Luna nueva"),
    ("🌒", "Luna creciente"),
    ("🌓", "Cuarto creciente"),
    ("🌔", "Gibosa creciente"),
    ("🌕", "Luna llena"),
    ("🌖", "Gibosa menguante"),
    ("🌗", "Cuarto menguante"),
    ("🌘", "Luna menguante"),
)

ESTACIONES = (
    # (mes, nombre, emoji, coeficientes de la fórmula media de Meeus, tabla 27.B)
    (3, "Equinoccio de primavera", "🌸",
     (2451623.80984, 365242.37404, 0.05169, -0.00411, -0.00057)),
    (6, "Solsticio de verano", "☀️",
     (2451716.56767, 365241.62603, 0.00325, 0.00888, -0.00030)),
    (9, "Equinoccio de otoño", "🍂",
     (2451810.21715, 365242.01767, -0.11575, 0.00337, 0.00078)),
    (12, "Solsticio de invierno", "❄️",
     (2451900.05952, 365242.74049, -0.06223, -0.00823, 0.00032)),
)

# El "día juliano" cuenta días seguidos desde el año 4713 a. C.; es la forma
# cómoda de hacer cuentas astronómicas sin pelearse con meses y años.
EPOCA_UNIX_JULIANA = 2440587.5    # día juliano del 1-1-1970 a las 00:00 UTC
EPOCA_UNIX = datetime(1970, 1, 1, tzinfo=timezone.utc)

# Las fórmulas (NOAA y la media de Meeus) son buenas en torno al año 2000;
# fuera de este margen la sección prefiere callarse a dar datos dudosos.
ANIO_MINIMO, ANIO_MAXIMO = 1900, 2100


# ----------------------------------------------------------------------------
# Fechas, días julianos y hora de Madrid
# ----------------------------------------------------------------------------

def a_juliano(momento_utc):
    """datetime con zona → día juliano (número con decimales)."""
    return momento_utc.timestamp() / 86400 + EPOCA_UNIX_JULIANA


def desde_juliano(juliano):
    """Día juliano → datetime en UTC.

    Se suma un timedelta en vez de usar fromtimestamp() porque en Windows
    fromtimestamp() falla con fechas anteriores a 1970.
    """
    return EPOCA_UNIX + timedelta(days=juliano - EPOCA_UNIX_JULIANA)


def ultimo_domingo(anio, mes):
    """Fecha del último domingo de un mes (para el cambio de hora)."""
    dia = date(anio, mes + 1, 1) - timedelta(days=1) if mes < 12 else date(anio, 12, 31)
    return dia - timedelta(days=(dia.weekday() - 6) % 7)


def desfase_madrid(momento_utc):
    """Horas que suma la hora peninsular a UTC: 2 en verano y 1 en invierno.

    Regla de la UE: el horario de verano va del último domingo de marzo al
    último domingo de octubre, cambiando a la 01:00 UTC.
    """
    anio = momento_utc.year
    inicio = datetime.combine(ultimo_domingo(anio, 3), datetime.min.time(),
                              timezone.utc) + timedelta(hours=1)
    fin = datetime.combine(ultimo_domingo(anio, 10), datetime.min.time(),
                           timezone.utc) + timedelta(hours=1)
    return 2 if inicio <= momento_utc < fin else 1


def a_madrid(momento_utc):
    """datetime en UTC → datetime "naive" en hora peninsular."""
    desfase = desfase_madrid(momento_utc)
    return (momento_utc + timedelta(hours=desfase)).replace(tzinfo=None)


def ahora_utc(ctx):
    """ctx['ahora'] en UTC. Si viene sin zona se entiende como hora de Madrid."""
    ahora = ctx["ahora"]
    if ahora.tzinfo is not None:
        return ahora.astimezone(timezone.utc)
    # Primera aproximación con el desfase de invierno y luego el bueno.
    aproximado = ahora.replace(tzinfo=timezone.utc) - timedelta(hours=1)
    return ahora.replace(tzinfo=timezone.utc) - timedelta(hours=desfase_madrid(aproximado))


# ----------------------------------------------------------------------------
# La Luna
# ----------------------------------------------------------------------------

def fase_exacta(k):
    """Momento (día juliano) de la luna nueva número k desde enero de 2000.

    Con k entero sale una luna nueva; con k + 0,5, una luna llena. Es la
    fórmula de Meeus (capítulo 49) con sus seis correcciones más grandes, que
    tienen en cuenta que las órbitas de la Luna y la Tierra no son círculos.
    """
    media = 2451550.09766 + MES_SINODICO * k
    rad = math.radians
    m_sol = rad(2.5534 + 29.10535670 * k)        # anomalía media del Sol
    m_luna = rad(201.5643 + 385.81693528 * k)    # anomalía media de la Luna
    f_luna = rad(160.7108 + 390.67050284 * k)    # argumento de latitud
    if k % 1 == 0:   # luna nueva
        coef = (-0.40720, 0.17241, 0.01608, 0.01039, 0.00739, -0.00514)
    else:            # luna llena
        coef = (-0.40614, 0.17302, 0.01614, 0.01043, 0.00734, -0.00515)
    correccion = (
        coef[0] * math.sin(m_luna)
        + coef[1] * math.sin(m_sol)
        + coef[2] * math.sin(2 * m_luna)
        + coef[3] * math.sin(2 * f_luna)
        + coef[4] * math.sin(m_luna - m_sol)
        + coef[5] * math.sin(m_luna + m_sol)
    )
    return media + correccion


def lunas_alrededor(momento_utc):
    """Devuelve (k de la última luna nueva, su día juliano) antes del momento."""
    juliano = a_juliano(momento_utc)
    k = math.floor((juliano - 2451550.09766) / MES_SINODICO)
    # La estimación media puede fallar por unas horas: se ajusta mirando las
    # lunas nuevas exactas de alrededor.
    while fase_exacta(k) > juliano:
        k -= 1
    while fase_exacta(k + 1) <= juliano:
        k += 1
    return k


def estado_luna(momento_utc):
    """Diccionario con la fase de la Luna en un momento dado.

    `fraccion` va de 0 (luna nueva) a 1 (la siguiente luna nueva), pasando
    por 0,5 en la luna llena. La parte iluminada sale de esa fracción con un
    coseno: 0 % en luna nueva, 100 % en luna llena.
    """
    k = lunas_alrededor(momento_utc)
    anterior, llena, siguiente = fase_exacta(k), fase_exacta(k + 0.5), fase_exacta(k + 1)
    juliano = a_juliano(momento_utc)
    # Cada mitad (nueva → llena y llena → nueva) se mide por separado porque
    # no duran exactamente lo mismo: así la luna llena cae justo en 0,5.
    if juliano < llena:
        fraccion = 0.5 * (juliano - anterior) / (llena - anterior)
    else:
        fraccion = 0.5 + 0.5 * (juliano - llena) / (siguiente - llena)
    iluminacion = (1 - math.cos(2 * math.pi * fraccion)) / 2
    indice = int(fraccion * 8 + 0.5) % 8
    emoji, nombre = FASES[indice]
    return {
        "fraccion": fraccion,
        "iluminacion": iluminacion,
        "edad": juliano - anterior,
        "emoji": emoji,
        "nombre": nombre,
        "k": k,
    }


def proximas_fases(momento_utc):
    """(próxima luna llena, próxima luna nueva) como datetimes en UTC."""
    juliano = a_juliano(momento_utc)
    k = lunas_alrededor(momento_utc)
    llena = fase_exacta(k + 0.5)
    if llena <= juliano:
        llena = fase_exacta(k + 1.5)
    nueva = fase_exacta(k + 1)
    return desde_juliano(llena), desde_juliano(nueva)


# ----------------------------------------------------------------------------
# El Sol (ecuación del NOAA)
# ----------------------------------------------------------------------------

def sol_del_dia(dia, lat, lon):
    """Salida, puesta y duración del día. Devuelve (salida, puesta, minutos).

    `salida` y `puesta` son datetimes en UTC; si el Sol no sale o no se pone
    (cerca de los polos) devuelve (None, None, None).
    """
    rad, grados = math.radians, math.degrees
    # Cálculo hecho para el mediodía (12:00 UTC) del día pedido.
    mediodia = datetime(dia.year, dia.month, dia.day, 12, tzinfo=timezone.utc)
    t = (a_juliano(mediodia) - 2451545) / 36525   # siglos desde el año 2000

    longitud_media = (280.46646 + t * (36000.76983 + t * 0.0003032)) % 360
    anomalia = 357.52911 + t * (35999.05029 - 0.0001537 * t)
    excentricidad = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    centro = (
        math.sin(rad(anomalia)) * (1.914602 - t * (0.004817 + 0.000014 * t))
        + math.sin(rad(2 * anomalia)) * (0.019993 - 0.000101 * t)
        + math.sin(rad(3 * anomalia)) * 0.000289
    )
    omega = 125.04 - 1934.136 * t
    longitud_aparente = longitud_media + centro - 0.00569 - 0.00478 * math.sin(rad(omega))
    oblicuidad_media = 23 + (26 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60) / 60
    oblicuidad = oblicuidad_media + 0.00256 * math.cos(rad(omega))
    declinacion = math.asin(math.sin(rad(oblicuidad)) * math.sin(rad(longitud_aparente)))

    # "Ecuación del tiempo": cuánto adelanta o atrasa el Sol respecto al reloj.
    y = math.tan(rad(oblicuidad / 2)) ** 2
    l0, m = rad(longitud_media), rad(anomalia)
    ecuacion_tiempo = 4 * grados(
        y * math.sin(2 * l0)
        - 2 * excentricidad * math.sin(m)
        + 4 * excentricidad * y * math.sin(m) * math.cos(2 * l0)
        - 0.5 * y * y * math.sin(4 * l0)
        - 1.25 * excentricidad * excentricidad * math.sin(2 * m)
    )

    # Ángulo horario de la salida: 90,833° incluye la refracción de la
    # atmósfera y el radio del disco solar (el Sol "sale" antes de verse entero).
    coseno = (
        math.cos(rad(90.833)) / (math.cos(rad(lat)) * math.cos(declinacion))
        - math.tan(rad(lat)) * math.tan(declinacion)
    )
    if not -1 <= coseno <= 1:
        return None, None, None
    angulo = grados(math.acos(coseno))

    mediodia_solar = 720 - 4 * lon - ecuacion_tiempo   # minutos desde las 00:00 UTC
    medianoche = mediodia - timedelta(hours=12)
    salida = medianoche + timedelta(minutes=mediodia_solar - 4 * angulo)
    puesta = medianoche + timedelta(minutes=mediodia_solar + 4 * angulo)
    return salida, puesta, 8 * angulo


# ----------------------------------------------------------------------------
# Solsticios y equinoccios
# ----------------------------------------------------------------------------

def momento_estacion(anio, coeficientes):
    """Momento (UTC) de un solsticio o equinoccio con la fórmula media de Meeus."""
    y = (anio - 2000) / 1000
    a, b, c, d, e = coeficientes
    return desde_juliano(a + b * y + c * y ** 2 + d * y ** 3 + e * y ** 4)


def proxima_estacion(hoy):
    """(nombre, emoji, datetime en hora de Madrid) del siguiente solsticio o
    equinoccio desde hoy (incluido), o None si falta más de DIAS_AVISO_ESTACION."""
    candidatos = []
    for anio in (hoy.year, hoy.year + 1):
        for _mes, nombre, emoji, coeficientes in ESTACIONES:
            local = a_madrid(momento_estacion(anio, coeficientes))
            if local.date() >= hoy:
                candidatos.append((local, nombre, emoji))
    if not candidatos:
        return None
    local, nombre, emoji = min(candidatos)
    if (local.date() - hoy).days >= DIAS_AVISO_ESTACION:
        return None
    return nombre, emoji, local


# ----------------------------------------------------------------------------
# Texto
# ----------------------------------------------------------------------------

def duracion(minutos):
    """9,3 h → '9 h 18 min'."""
    total = round(minutos)
    return f"{total // 60} h {total % 60:02d} min"


def diferencia(minutos):
    """Cambio de duración del día: '+1 min 52 s', '−25 s'."""
    segundos = round(minutos * 60)
    signo = "+" if segundos >= 0 else "−"
    segundos = abs(segundos)
    if segundos >= 60:
        return f"{signo}{segundos // 60} min {segundos % 60} s"
    return f"{signo}{segundos} s"


def cuando(momento_local, hoy):
    """'hoy a las 21:50', 'mañana a las 02:42' o 'jueves 24 de diciembre (en 3 días)'."""
    dias = (momento_local.date() - hoy).days
    hora = momento_local.strftime("%H:%M")
    if dias == 0:
        return f"hoy a las {hora}"
    if dias == 1:
        return f"mañana a las {hora}"
    return f"{comun.fecha_legible(momento_local.date())} (en {dias} días)"


def lugar_valido(opciones):
    """Lugar de las opciones o Madrid si falta o está mal."""
    try:
        lat, lon = float(opciones["lat"]), float(opciones["lon"])
        nombre = str(opciones.get("lugar") or "").strip() or "tu ciudad"
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            return {"lugar": nombre, "lat": lat, "lon": lon}
    except (KeyError, TypeError, ValueError):
        pass
    return LUGAR_POR_DEFECTO


def generar(ctx):
    """Construye la sección; como no usa la red, casi nunca tiene avisos."""
    opciones = ctx.get("opciones")
    lugar = lugar_valido(opciones if isinstance(opciones, dict) else {})
    hoy = ctx["hoy"]
    if not ANIO_MINIMO <= hoy.year <= ANIO_MAXIMO:
        return {"texto": None, "avisos": [f"año {hoy.year} fuera del rango de las fórmulas"]}
    ahora = ahora_utc(ctx)
    lineas = [f"<i>{comun.fecha_legible(hoy).capitalize()} · {comun.escapar(lugar['lugar'])}</i>"]

    # Luna de ahora mismo.
    luna = estado_luna(ahora)
    lineas.append(
        f"{luna['emoji']} <b>{luna['nombre']}</b>, iluminada al "
        f"{round(luna['iluminacion'] * 100)} % "
        f"<i>({comun.numero(luna['edad'], 1)} días de lunación)</i>"
    )

    # Sol de hoy y cambio respecto a ayer.
    salida, puesta, minutos = sol_del_dia(hoy, lugar["lat"], lugar["lon"])
    if salida is None:
        lineas.append("☀️ Hoy el Sol no sale ni se pone en este lugar")
    else:
        # El tiempo del verbo depende de la hora: la sección es de noche, pero
        # se puede pedir a mano por la mañana con --secciones cielo.
        verbo_salida = "salió" if ahora >= salida else "sale"
        verbo_puesta = "se puso" if ahora >= puesta else "se pone"
        lineas.append(
            f"🌅 Sol: {verbo_salida} a las {a_madrid(salida).strftime('%H:%M')} "
            f"y {verbo_puesta} a las {a_madrid(puesta).strftime('%H:%M')}"
        )
        _s, _p, minutos_ayer = sol_del_dia(hoy - timedelta(days=1), lugar["lat"], lugar["lon"])
        texto_dia = f"⏱️ Día de {duracion(minutos)}"
        if minutos_ayer is not None:
            texto_dia += f" <i>({diferencia(minutos - minutos_ayer)} respecto a ayer)</i>"
        lineas.append(texto_dia)
        salida_manana, _p, _m = sol_del_dia(hoy + timedelta(days=1), lugar["lat"], lugar["lon"])
        if salida_manana is not None:
            lineas.append(f"🌄 Mañana amanece a las {a_madrid(salida_manana).strftime('%H:%M')}")

    # Próximos hitos.
    llena, nueva = proximas_fases(ahora)
    hitos = [
        (a_madrid(llena), f"🌕 Luna llena: {cuando(a_madrid(llena), hoy)}"),
        (a_madrid(nueva), f"🌑 Luna nueva: {cuando(a_madrid(nueva), hoy)}"),
    ]
    estacion = proxima_estacion(hoy)
    if estacion:
        nombre, emoji, local = estacion
        hitos.append((local, f"{emoji} {nombre}: {cuando(local, hoy)}"))
    hitos.sort()
    lineas.append("")
    lineas.append("<b>Próximamente</b>")
    lineas.extend(texto for _momento, texto in hitos)

    return {"texto": "\n".join(lineas), "avisos": []}
