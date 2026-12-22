"""Lanzamientos espaciales de las próximas 48 horas.

Fuente: Launch Library 2 de The Space Devs (https://thespacedevs.com), pública
y sin clave. Ojo: sin clave permite unas 15 peticiones por hora, así que la
sección hace UNA sola descarga y, si la API responde con error 429 (límite
superado), lo deja en los avisos sin reintentar.

Las horas vienen en UTC y se pasan a la hora local del equipo con
`astimezone()` (el runner de GitHub usa TZ=Europe/Madrid).
"""

from datetime import datetime, timedelta, timezone

from secciones import comun


ID = "lanzamientos"
TITULO = "🚀 Lanzamientos espaciales"
DESCRIPCION = "Cohetes que despegan en las próximas 48 h (Launch Library 2)"
MOMENTOS = ("manana",)
ORDEN = 35

# mode=normal trae cohete, misión, plataforma y probabilidad (mode=list no);
# hide_recent_previous quita los que ya despegaron hace unas horas.
URL = (
    "https://ll.thespacedevs.com/2.3.0/launches/upcoming/"
    "?limit=10&mode=normal&hide_recent_previous=true"
)

HORAS = 48
MAXIMO = 4

# Estado del lanzamiento (abreviatura de la API) → texto en español.
ESTADOS = {
    "Go": "✅ confirmado",
    "TBC": "🕓 por confirmar",
    "TBD": "❔ fecha provisional",
    "Hold": "⏸️ en espera",
    "In Flight": "🛰️ en vuelo",
}
# Estados que significan que ya despegó (o falló): no son "próximos".
ESTADOS_TERMINADOS = {"Success", "Failure", "Partial Failure"}
# Precisiones de la hora en las que tiene sentido enseñar HH:MM.
PRECISION_CON_HORA = {"SEC", "MIN", "HR", "5MIN", "10MIN", "15MIN", "30MIN"}


def leer_fecha(texto):
    """'2026-12-23T00:36:00Z' → datetime en UTC, o None si no se entiende."""
    if not isinstance(texto, str):
        return None
    try:
        fecha = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    except ValueError:
        return None
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=timezone.utc)
    return fecha.astimezone(timezone.utc)


def dia_relativo(fecha_local, hoy):
    """'hoy', 'mañana', 'pasado mañana' o la fecha legible."""
    dias = (fecha_local.date() - hoy).days
    return {0: "hoy", 1: "mañana", 2: "pasado mañana"}.get(
        dias, comun.fecha_legible(fecha_local.date())
    )


def texto_de(diccionario, *claves):
    """Busca un texto dentro de diccionarios anidados sin romperse si falta algo."""
    valor = diccionario
    for clave in claves:
        if not isinstance(valor, dict):
            return ""
        valor = valor.get(clave)
    # Solo textos y números: un diccionario o una lista mal colocados
    # saldrían en el mensaje como "{'a': 1}".
    if isinstance(valor, bool) or not isinstance(valor, (str, int, float)):
        return ""
    return " ".join(str(valor).split())


def datos_lanzamiento(lanzamiento):
    """Extrae lo que mostramos de un lanzamiento de la API."""
    nombre = texto_de(lanzamiento, "name")
    # El nombre viene como "Cohete | Misión": sirve si faltan los otros campos.
    partes = [p.strip() for p in nombre.split("|", 1)]
    cohete = (
        texto_de(lanzamiento, "rocket", "configuration", "full_name")
        or texto_de(lanzamiento, "rocket", "configuration", "name")
        or partes[0]
    )
    mision = texto_de(lanzamiento, "mission", "name") or (partes[1] if len(partes) > 1 else "")
    lugar = (
        texto_de(lanzamiento, "pad", "location", "name")
        or texto_de(lanzamiento, "pad", "name")
    )
    probabilidad = lanzamiento.get("probability")
    if isinstance(probabilidad, bool) or not isinstance(probabilidad, (int, float)) \
            or not 0 <= probabilidad <= 100:
        probabilidad = None   # la API pone null (o -1) cuando no la sabe
    return {
        "cohete": cohete or "Cohete sin nombre",
        "mision": mision,
        "lugar": lugar,
        "estado": texto_de(lanzamiento, "status", "abbrev"),
        "precision": texto_de(lanzamiento, "net_precision", "abbrev"),
        "probabilidad": probabilidad,
        "agencia": texto_de(lanzamiento, "launch_service_provider", "name"),
    }


def proximos(datos, ahora, horas=HORAS):
    """Lanzamientos de la respuesta entre ahora y ahora + horas, ordenados."""
    limite = ahora + timedelta(hours=horas)
    elegidos = []
    resultados = datos.get("results") if isinstance(datos, dict) else None
    for lanzamiento in resultados if isinstance(resultados, list) else []:
        if not isinstance(lanzamiento, dict):
            continue
        fecha = leer_fecha(lanzamiento.get("net"))
        if fecha is None or not ahora <= fecha <= limite:
            continue
        info = datos_lanzamiento(lanzamiento)
        if info["estado"] in ESTADOS_TERMINADOS:
            continue
        info["fecha"] = fecha
        elegidos.append(info)
    elegidos.sort(key=lambda info: info["fecha"])
    return elegidos


def bloque_lanzamiento(info, hoy):
    """Dos líneas por lanzamiento: cohete y misión; lugar, hora y estado."""
    titulo = f"🚀 <b>{comun.escapar(info['cohete'])}</b>"
    if info["mision"]:
        titulo += f" · {comun.escapar(info['mision'])}"
    local = info["fecha"].astimezone()
    cuando = dia_relativo(local, hoy)
    if info["precision"] in PRECISION_CON_HORA or not info["precision"]:
        cuando += f" a las {local.strftime('%H:%M')}"
    detalles = [f"🕐 {cuando}"]
    if info["lugar"]:
        detalles.insert(0, f"📍 {comun.escapar(info['lugar'])}")
    estado = ESTADOS.get(info["estado"])
    if estado:
        detalles.append(estado)
    if info["probabilidad"] is not None:
        detalles.append(f"🌤️ {round(info['probabilidad'])} % de buen tiempo")
    return titulo + "\n   " + " · ".join(detalles)


def generar(ctx):
    """Próximos lanzamientos; None si no hay ninguno en 48 h."""
    datos, motivo = ctx["descargar_json"](URL)
    if motivo:
        if "429" in str(motivo):
            motivo = f"límite de peticiones de la API superado ({motivo})"
        return {"texto": None, "avisos": [f"Launch Library: {motivo}"]}
    if not isinstance(datos, dict):
        return {"texto": None, "avisos": ["Launch Library: respuesta con formato inesperado"]}

    ahora = ctx["ahora"].astimezone(timezone.utc)
    lista = proximos(datos, ahora)
    if not lista:
        return None
    bloques = [bloque_lanzamiento(info, ctx["hoy"]) for info in lista[:MAXIMO]]
    cabecera = "<i>Próximas 48 horas (hora local)</i>"
    if len(lista) > MAXIMO:
        cabecera += f" <i>· y {len(lista) - MAXIMO} más</i>"
    return {"texto": cabecera + "\n" + "\n".join(bloques), "avisos": []}
