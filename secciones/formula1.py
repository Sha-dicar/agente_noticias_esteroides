"""Fórmula 1: cuenta atrás de la próxima carrera y podio de la última.

Fuente: la API Jolpica (https://api.jolpi.ca), continuación gratuita y sin
clave de la antigua Ergast. Solo sale algo cuando es relevante:
- si la próxima carrera es en 7 días o menos: fecha y hora (de España) de la
  clasificación, la sprint (si hay) y la carrera;
- si hubo carrera en los últimos 2 días: podio, más Alonso y Sainz con ⭐.
Fuera de temporada (o entre carreras lejanas) devuelve None.

Los pilotos destacados se pueden cambiar en config.json → secciones →
formula1 → "pilotos" con los driverId de Jolpica (["alonso", "sainz"]).
"""

import datetime

from secciones import comun


ID = "formula1"
TITULO = "🏎️ Fórmula 1"
DESCRIPCION = "Cuenta atrás del próximo GP (≤ 7 días) y podio del último (≤ 2 días)"
MOMENTOS = ("manana",)
ORDEN = 27

BASE = "https://api.jolpi.ca/ergast/f1/current/"
URL_PROXIMA = BASE + "next.json"
URL_ULTIMA = BASE + "last/results.json"
URL_MUNDIAL = BASE + "driverStandings.json"

PILOTOS_POR_DEFECTO = ("alonso", "sainz")
DIAS_ANTES = 7
DIAS_DESPUES = 2

# Zona para mostrar las horas UTC de Jolpica. None = la del sistema (en
# GitHub Actions, Europe/Madrid por la variable TZ). Los tests la fijan.
ZONA = None

# Estados de carrera de Jolpica (en inglés) → texto corto en español.
ESTADOS = {
    "Finished": "",
    "Lapped": "doblado",
    "Retired": "abandono",
    "Disqualified": "descalificado",
    "Did not start": "no salió",
    "Withdrew": "retirado",
}


def _dic(valor):
    """El valor si es un diccionario; si no, uno vacío (respuestas raras)."""
    return valor if isinstance(valor, dict) else {}


def _lista(valor):
    """El valor si es una lista; si no, una vacía (respuestas raras)."""
    return valor if isinstance(valor, list) else []


def fecha_sesion(sesion):
    """datetime UTC de una sesión {"date": "2026-12-06", "time": "13:00:00Z"}.

    Si falta la hora devuelve el mediodía UTC (solo sirve para contar días).
    """
    if not isinstance(sesion, dict) or not isinstance(sesion.get("date"), str):
        return None
    hora = sesion.get("time") if isinstance(sesion.get("time"), str) else "12:00:00Z"
    texto = f"{sesion['date']}T{hora}".replace("Z", "+00:00")
    try:
        fecha = datetime.datetime.fromisoformat(texto)
    except ValueError:
        return None
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=datetime.timezone.utc)
    return fecha


# Jolpica da los nombres en inglés y con adjetivo ("Spanish Grand Prix"):
# los más habituales se traducen; uno nuevo sale tal cual ("GP de Kyalami").
PAISES_GP = {
    "Australian": "Australia", "Chinese": "China", "Japanese": "Japón",
    "Bahrain": "Baréin", "Saudi Arabian": "Arabia Saudí", "Miami": "Miami",
    "Emilia Romagna": "Emilia-Romaña", "Monaco": "Mónaco", "Spanish": "España",
    "Barcelona-Catalunya": "Barcelona-Cataluña", "Canadian": "Canadá",
    "Austrian": "Austria", "British": "Gran Bretaña", "Belgian": "Bélgica",
    "Hungarian": "Hungría", "Dutch": "Países Bajos", "Italian": "Italia",
    "Azerbaijan": "Azerbaiyán", "Singapore": "Singapur",
    "United States": "Estados Unidos", "Mexico City": "Ciudad de México",
    "São Paulo": "São Paulo", "Las Vegas": "Las Vegas", "Qatar": "Catar",
    "Abu Dhabi": "Abu Dhabi",
}


def nombre_gp(carrera):
    """'Spanish Grand Prix' → 'GP de España'."""
    nombre = str(carrera.get("raceName") or "Gran Premio")
    if nombre.endswith(" Grand Prix"):
        base = nombre[: -len(" Grand Prix")]
        return "GP de " + PAISES_GP.get(base, base)
    return nombre


def _carrera(datos):
    """Primera carrera de una respuesta de Jolpica, o None."""
    try:
        carreras = datos["MRData"]["RaceTable"]["Races"]
    except (KeyError, TypeError):
        return None
    if isinstance(carreras, list) and carreras and isinstance(carreras[0], dict):
        return carreras[0]
    return None


def cuando(fecha):
    """'domingo 7 de diciembre a las 14:00' en hora local."""
    local = fecha.astimezone(ZONA)
    return f"{comun.fecha_legible(local.date())} a las {local.strftime('%H:%M')}"


def bloque_proxima(carrera, hoy):
    """Cuenta atrás si la carrera es en los próximos 7 días; si no, None."""
    fecha = fecha_sesion(carrera)
    if fecha is None:
        return None
    dias = (fecha.astimezone(ZONA).date() - hoy).days
    if not 0 <= dias <= DIAS_ANTES:
        return None
    if dias == 0:
        falta = "¡es hoy!"
    elif dias == 1:
        falta = "mañana"
    else:
        falta = f"faltan {dias} días"
    circuito = _dic(carrera.get("Circuit"))
    lugar = _dic(circuito.get("Location")).get("country") or ""
    lineas = [
        f"🏁 <b>{comun.escapar(nombre_gp(carrera))}</b> ({comun.escapar(falta)})",
        f"<i>{comun.escapar(circuito.get('circuitName') or '')}"
        f"{', ' + comun.escapar(lugar) if lugar else ''}</i>",
    ]
    # Sesiones con fecha y hora, ordenadas por cuándo se corren (en los
    # fines de semana sprint el orden ha cambiado entre temporadas).
    sesiones = []
    for clave, texto in (("Sprint", "Sprint"), ("Qualifying", "Clasificación")):
        sesion = carrera.get(clave)
        if isinstance(sesion, dict) and isinstance(sesion.get("time"), str):
            momento = fecha_sesion(sesion)
            if momento:
                sesiones.append((momento, texto))
    for momento, texto in sorted(sesiones):
        lineas.append(f"⏱️ {texto}: {cuando(momento)}")
    if isinstance(carrera.get("time"), str):
        lineas.append(f"🏎️ Carrera: {cuando(fecha)}")
    else:
        lineas.append(f"🏎️ Carrera: {comun.fecha_legible(fecha.date())}")
    return "\n".join(lineas)


def _piloto(resultado):
    piloto = _dic(resultado.get("Driver"))
    nombre = f"{piloto.get('givenName', '')} {piloto.get('familyName', '')}".strip()
    return piloto.get("driverId"), nombre or "?"


def _escuderia(resultado):
    escuderias = _lista(resultado.get("Constructors")) or [resultado.get("Constructor")]
    return str(_dic(escuderias[0]).get("name") or "")


def bloque_ultima(carrera, hoy, pilotos):
    """Podio y pilotos destacados si la carrera fue hace 2 días o menos."""
    fecha = fecha_sesion(carrera)
    if fecha is None:
        return None
    dias = (hoy - fecha.astimezone(ZONA).date()).days
    if not 0 <= dias <= DIAS_DESPUES:
        return None
    resultados = [r for r in _lista(carrera.get("Results")) if isinstance(r, dict)]
    if not resultados:
        return None
    lineas = [f"🏆 <b>{comun.escapar(nombre_gp(carrera))}</b>: resultado"]
    medallas = ("🥇", "🥈", "🥉")
    for medalla, resultado in zip(medallas, resultados[:3]):
        _id, nombre = _piloto(resultado)
        lineas.append(
            f"{medalla} {comun.escapar(nombre)} ({comun.escapar(_escuderia(resultado))})"
        )
    for resultado in resultados:
        id_piloto, nombre = _piloto(resultado)
        if id_piloto not in pilotos:
            continue
        # Un estado que no es texto (lista, número) se ignora: además, una
        # lista no se puede buscar en un diccionario (lanzaría TypeError).
        status = resultado.get("status")
        status = status if isinstance(status, str) else ""
        estado = ESTADOS.get(status, status)
        if status.startswith("+"):
            estado = "doblado"  # "+1 Lap", "+2 Laps"
        posicion = str(resultado.get("positionText") or resultado.get("position") or "?")
        # Jolpica pone letras si no hay puesto ("R" = abandono, "D" =
        # descalificado): entonces basta con el estado, sin "PR" ni "PD".
        if posicion.isdigit():
            texto = f"⭐ {comun.escapar(nombre)}: P{posicion}"
            puntos = resultado.get("points")
            if puntos not in (None, "0", 0):
                texto += f", {comun.escapar(puntos)} pts"
            if estado:
                texto += f" ({comun.escapar(estado)})"
        else:
            texto = f"⭐ {comun.escapar(nombre)}: {comun.escapar(estado or 'sin puesto')}"
        lineas.append(texto)
    return "\n".join(lineas)


def linea_mundial(datos, pilotos):
    """'Mundial: 1. Antonelli 442 · 2. ... · ⭐ Alonso 18.º (7 pts)'."""
    try:
        listas = datos["MRData"]["StandingsTable"]["StandingsLists"]
        tabla = listas[0]["DriverStandings"]
    except (KeyError, IndexError, TypeError):
        return None
    if not isinstance(tabla, list):
        return None
    partes = []
    destacados = []
    for fila in tabla:
        if not isinstance(fila, dict):
            continue
        piloto = _dic(fila.get("Driver"))
        id_piloto = piloto.get("driverId")
        apellido = piloto.get("familyName") or "?"
        posicion = fila.get("position") or fila.get("positionText") or "?"
        puntos = fila.get("points") or "0"
        if len(partes) < 3:
            partes.append(f"{comun.escapar(posicion)}. {comun.escapar(apellido)} {comun.escapar(puntos)}")
        if id_piloto in pilotos:
            destacados.append(
                f"⭐ {comun.escapar(apellido)} {comun.escapar(posicion)}.º ({comun.escapar(puntos)} pts)"
            )
    if not partes:
        return None
    return "📊 Mundial: " + " · ".join(partes + destacados)


def generar(ctx):
    """Cuenta atrás y/o resultado; None si no hay nada cerca."""
    hoy = ctx["hoy"]
    opciones = _dic(ctx.get("opciones"))
    pilotos = opciones.get("pilotos") or PILOTOS_POR_DEFECTO
    if isinstance(pilotos, str):
        pilotos = [pilotos]  # "pilotos": "alonso" también vale
    if not isinstance(pilotos, (list, tuple)):
        pilotos = PILOTOS_POR_DEFECTO
    pilotos = tuple(p for p in pilotos if isinstance(p, str))
    bloques = []
    avisos = []

    datos, motivo = ctx["descargar_json"](URL_ULTIMA)
    if motivo:
        avisos.append(f"última carrera: {motivo}")
    else:
        carrera = _carrera(datos)
        bloque = bloque_ultima(carrera, hoy, pilotos) if carrera else None
        if bloque:
            bloques.append(bloque)

    datos, motivo = ctx["descargar_json"](URL_PROXIMA)
    if motivo:
        avisos.append(f"próxima carrera: {motivo}")
    else:
        carrera = _carrera(datos)
        bloque = bloque_proxima(carrera, hoy) if carrera else None
        if bloque:
            bloques.append(bloque)

    if not bloques:
        # Fuera de temporada o sin carrera cerca: no hay sección.
        return {"texto": None, "avisos": avisos} if avisos else None

    # La clasificación del Mundial solo se descarga si vamos a mostrar algo.
    datos, motivo = ctx["descargar_json"](URL_MUNDIAL)
    if motivo:
        avisos.append(f"Mundial: {motivo}")
    else:
        linea = linea_mundial(datos, pilotos)
        if linea:
            bloques.append(linea)
    return {"texto": "\n\n".join(bloques), "avisos": avisos}
