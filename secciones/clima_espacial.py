"""Asteroides que pasan cerca y tormentas geomagnéticas (posibles auroras).

Solo sale cuando hay algo que contar: un asteroide más cerca que la Luna en las
próximas 48 horas, o una tormenta de nivel G2 o más (Kp 6). Casi todas las
noches no hay nada y la sección no aparece.

Fuentes públicas sin clave: NASA/JPL (acercamientos) y NOAA (índice Kp).
"""

from datetime import datetime, timedelta, timezone

from secciones import comun


ID = "clima_espacial"
TITULO = "☄️ Vigilancia espacial"
DESCRIPCION = "Asteroides más cerca que la Luna y tormentas solares (NASA y NOAA)"
MOMENTOS = ("noche",)
ORDEN = 91

URL_ASTEROIDES = ("https://ssd-api.jpl.nasa.gov/cad.api?dist-max=0.00257"
                  "&date-min={desde}&date-max={hasta}&sort=dist&fullname=true")
URL_KP = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json"

KM_POR_UA = 149_597_870.7
KM_LUNA = 384_400
KP_MINIMO = 6
MAXIMO_ASTEROIDES = 3
MESES_INGLES = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep",
                "Oct", "Nov", "Dec")


def tamano(magnitud):
    """Tamaño aproximado en metros a partir del brillo (H), o ''.

    El brillo no dice de qué está hecho, así que se da el intervalo habitual
    (albedo entre 0,25 y 0,05).
    """
    h = comun.numero_finito(magnitud)
    if h is None or not 5 < h < 40:
        return ""
    menor, mayor = (1329 / albedo ** 0.5 * 10 ** (-h / 5) * 1000 for albedo in (0.25, 0.05))
    return f"de {comun.numero(max(menor, 1))} a {comun.numero(max(mayor, 1))} m"


def fecha_jpl(texto):
    """'2026-Dec-23 18:44' (UTC) → datetime local. No depende del idioma."""
    dia, hora = texto.split(" ")
    ano, mes, numero = dia.split("-")
    horas, minutos = hora.split(":")
    return datetime(int(ano), MESES_INGLES.index(mes) + 1, int(numero), int(horas),
                    int(minutos), tzinfo=timezone.utc).astimezone()


def lineas_asteroides(datos, ahora):
    """Asteroides de las próximas 48 horas, del más cercano al más lejano."""
    lineas = []
    try:
        campos = datos["fields"]
        filas = datos.get("data") or []
    except (TypeError, KeyError, AttributeError):
        return []
    for fila in filas if isinstance(filas, list) else []:
        try:
            dato = dict(zip(campos, fila))
            cuando = fecha_jpl(dato["cd"])
            km = float(dato["dist"]) * KM_POR_UA
            if not ahora <= cuando <= ahora + timedelta(hours=48) or not 0 < km < KM_LUNA:
                continue
            nombre = str(dato.get("fullname") or dato["des"]).strip().strip("()")
        except (KeyError, TypeError, ValueError, AttributeError, OverflowError, OSError):
            continue
        medida = tamano(dato.get("h"))
        dia = "hoy" if cuando.date() == ahora.date() else f"el {comun.DIAS_SEMANA[cuando.weekday()]}"
        lineas.append(
            f"☄️ <b>{comun.escapar(nombre)}</b>"
            + (f" ({medida})" if medida else "")
            + f" pasa {dia} a las {cuando:%H:%M} a <b>{comun.numero(km, 0)} km</b>, "
            f"el {comun.numero(100 * km / KM_LUNA)} % de la distancia a la Luna"
        )
        if len(lineas) == MAXIMO_ASTEROIDES:
            break
    return lineas


def linea_tormenta(datos, ahora):
    """Aviso si se prevé Kp ≥ 6 en las próximas 24 horas, o None."""
    maximo, cuando_maximo = 0, None
    for fila in datos if isinstance(datos, list) else []:
        try:
            kp = comun.numero_finito(fila.get("kp"))
            cuando = datetime.fromisoformat(fila["time_tag"])
            if cuando.tzinfo is None:
                cuando = cuando.replace(tzinfo=timezone.utc)
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
        # Cada valor cubre 3 horas.
        en_plazo = ahora - timedelta(hours=3) < cuando < ahora + timedelta(hours=24)
        if kp is not None and en_plazo and maximo < kp <= 9:
            maximo, cuando_maximo = kp, cuando.astimezone()
    if maximo < KP_MINIMO:
        return None
    nivel = min(5, int(maximo) - 4)
    auroras = ("podrían verse auroras incluso desde España" if maximo >= 8
               else "auroras en el norte de Europa")
    return (f"🌌 <b>Tormenta geomagnética G{nivel}</b> prevista hacia las "
            f"{cuando_maximo:%H:%M} (Kp {comun.numero(maximo, 1)}): {auroras}")


def generar(ctx):
    ahora = ctx["ahora"]
    if ahora.tzinfo is None:
        ahora = ahora.astimezone()
    utc = ahora.astimezone(timezone.utc)
    avisos, lineas = [], []
    datos, motivo = ctx["descargar_json"](URL_ASTEROIDES.format(
        desde=utc.date().isoformat(), hasta=(utc.date() + timedelta(days=3)).isoformat()))
    if motivo:
        avisos.append(f"asteroides: {motivo}")
    # A la NASA se le piden días enteros; aquí se dejan solo 48 horas.
    lineas += lineas_asteroides(datos, ahora)
    datos, motivo = ctx["descargar_json"](URL_KP)
    if motivo:
        avisos.append(f"índice Kp: {motivo}")
    tormenta = linea_tormenta(datos, ahora)
    if tormenta:
        lineas.append(tormenta)
    if not lineas:
        return {"texto": None, "avisos": avisos} if avisos else None
    return {"texto": "\n".join(lineas), "avisos": avisos}
