"""¿Se ha caído algo? Estado de servicios populares.

Fuente: las páginas públicas de estado de cada servicio. Todas usan
Statuspage (de Atlassian), que ofrece gratis y sin clave un JSON en
/api/v2/status.json con un "indicator" (none, minor, major, critical,
maintenance) y una descripción corta en inglés.

Si todo va bien se muestra una sola línea, para no ocupar sitio en el
boletín; si algo falla, se lista con su descripción y enlace a su página.

Comprobado en diciembre de 2026: los 6 servicios de la lista responden.
"""

from secciones import comun


ID = "estado_servicios"
TITULO = "🛰️ ¿Se ha caído algo?"
DESCRIPCION = "Estado de GitHub, Cloudflare, OpenAI, Anthropic, Discord y Reddit"
MOMENTOS = ("manana", "tarde", "noche")
ORDEN = 98

# Nombre que mostramos → página de estado (Statuspage).
SERVICIOS = (
    ("GitHub", "https://www.githubstatus.com"),
    ("Cloudflare", "https://www.cloudflarestatus.com"),
    ("OpenAI", "https://status.openai.com"),
    ("Anthropic", "https://status.anthropic.com"),
    ("Discord", "https://discordstatus.com"),
    ("Reddit", "https://www.redditstatus.com"),
)

# Traducción del "indicator" de Statuspage a emoji y texto en español.
INDICADORES = {
    "minor": ("🟡", "incidencia menor"),
    "major": ("🟠", "incidencia grave"),
    "critical": ("🔴", "caída importante"),
    "maintenance": ("🔧", "mantenimiento"),
}
MAXIMO_DESCRIPCION = 80
MAXIMO_INDICADOR = 20


def leer_estado(datos):
    """Saca (indicador, descripción) del JSON, o (None, None) si no sirve."""
    if not isinstance(datos, dict) or not isinstance(datos.get("status"), dict):
        return None, None
    indicador = datos["status"].get("indicator")
    descripcion = datos["status"].get("description")
    if not isinstance(indicador, str) or not indicador.strip():
        return None, None
    if not isinstance(descripcion, str):
        descripcion = ""
    return indicador.strip().lower(), descripcion


def linea_incidencia(nombre, pagina, indicador, descripcion):
    """Una línea para un servicio con problemas."""
    # Un indicador desconocido se muestra tal cual, pero recortado: viene de
    # fuera y no queremos que un valor raro y enorme llene el boletín.
    desconocido = f"estado «{comun.recortar(indicador, MAXIMO_INDICADOR)}»"
    emoji, texto = INDICADORES.get(indicador, ("⚠️", desconocido))
    linea = f"{emoji} <b>{comun.enlace(pagina, nombre)}</b>: {comun.escapar(texto)}"
    if descripcion:
        linea += f" — <i>{comun.escapar(comun.recortar(descripcion, MAXIMO_DESCRIPCION))}</i>"
    return linea


def generar(ctx):
    """Comprueba cada servicio y resume su estado."""
    operativos = []
    incidencias = []
    sin_respuesta = []
    avisos = []
    for nombre, pagina in SERVICIOS:
        datos, motivo = ctx["descargar_json"](pagina + "/api/v2/status.json")
        if motivo:
            sin_respuesta.append(nombre)
            avisos.append(f"{nombre}: {motivo}")
            continue
        indicador, descripcion = leer_estado(datos)
        if indicador is None:
            sin_respuesta.append(nombre)
            avisos.append(f"{nombre}: respuesta sin estado")
        elif indicador == "none":
            operativos.append(nombre)
        else:
            incidencias.append(linea_incidencia(nombre, pagina, indicador, descripcion))

    if not operativos and not incidencias:
        # Ningún servicio respondió: mejor no decir nada que dar un dato falso.
        return {"texto": None, "avisos": avisos}

    if not incidencias:
        cuantos = len(operativos)
        texto = f"✅ Todo operativo ({cuantos} servicio{'s' if cuantos != 1 else ''})"
    else:
        lineas = list(incidencias)
        if operativos:
            lineas.append(f"✅ Sin problemas: {comun.escapar(', '.join(operativos))}")
        texto = "\n".join(lineas)
    if sin_respuesta:
        texto += f"\n❔ Sin respuesta: {comun.escapar(', '.join(sin_respuesta))}"
    return {"texto": texto, "avisos": avisos}
