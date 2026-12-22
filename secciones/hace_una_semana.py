"""Hace una semana…: tres titulares entregados hace exactamente 7 días.

No usa la red. Sale del historial local (`ctx["registro"]`). El enlace se
reconstruye desde `clave_enlace`, que es el enlace original sin parámetros de
seguimiento; si no es una URL http(s) válida, el titular va sin enlace.
"""

from datetime import date, datetime, timedelta, timezone

from secciones import comun


ID = "hace_una_semana"
TITULO = "⏪ Hace una semana…"
DESCRIPCION = "Tres titulares que recibiste hace exactamente 7 días"
MOMENTOS = ("tarde",)
ORDEN = 66

DIAS_ATRAS = 7
MAXIMO_TITULARES = 3
MAXIMO_TITULAR = 120


def entradas_del_registro(registro):
    """Devuelve las entradas (diccionarios) del historial, o [] si no vale."""
    if not isinstance(registro, dict) or not isinstance(registro.get("noticias"), list):
        return []
    return [e for e in registro["noticias"] if isinstance(e, dict)]


def fecha_visto(entrada):
    """Convierte el campo 'visto' (ISO UTC) en datetime con zona, o None."""
    try:
        visto = datetime.fromisoformat(str(entrada.get("visto")))
    except (TypeError, ValueError):
        return None
    if visto.tzinfo is None:
        visto = visto.replace(tzinfo=timezone.utc)
    return visto


def dia_local(visto, zona):
    """Día de `visto` en hora local, o None si la fecha está fuera de rango.

    astimezone(None) usa la zona del sistema; con zona, la de ctx["ahora"].
    En Windows, una fecha absurda del historial ("0001-01-01") lanza OSError.
    """
    try:
        return visto.astimezone(zona).date()
    except (OverflowError, OSError, ValueError):
        return None


def texto(valor):
    """Texto limpio, o "" si el valor no es texto."""
    return " ".join(valor.split()) if isinstance(valor, str) else ""


def nombres_de_categorias(radar):
    """{id: título} de las categorías del radar ("futbol" → "Fútbol").

    El historial solo guarda el identificador de la categoría; si el radar de
    hoy la trae, enseñamos su título, que se lee mejor.
    """
    nombres = {}
    if isinstance(radar, dict) and isinstance(radar.get("categorias"), list):
        for categoria in radar["categorias"]:
            if isinstance(categoria, dict):
                ident, titulo = categoria.get("id"), categoria.get("titulo")
                if isinstance(ident, str) and isinstance(titulo, str) and titulo.strip():
                    nombres[ident] = " ".join(titulo.split())
    return nombres


def del_dia(entradas, dia, zona):
    """Entradas con titular vistas el día `dia` en hora local, por orden de visto."""
    elegidas = []
    for entrada in entradas:
        visto = fecha_visto(entrada)
        if visto is None or not texto(entrada.get("titulo")):
            continue
        if dia_local(visto, zona) == dia:
            elegidas.append((visto, entrada))
    # Todas tienen zona, así que se pueden ordenar sin problemas.
    elegidas.sort(key=lambda par: par[0])
    return [entrada for _, entrada in elegidas]


def escoger(candidatas, hoy):
    """Elige hasta 3, de categorías distintas si se puede, fijas para el día."""
    barajadas = list(candidatas)
    comun.aleatorio_del_dia(hoy, ID).shuffle(barajadas)
    elegidas = []
    categorias = set()
    # Primera pasada: una por categoría.
    for entrada in barajadas:
        categoria = texto(entrada.get("categoria"))
        if categoria not in categorias:
            elegidas.append(entrada)
            categorias.add(categoria)
        if len(elegidas) == MAXIMO_TITULARES:
            return elegidas
    # Segunda pasada: si faltan, se completan aunque repitan categoría.
    for entrada in barajadas:
        if entrada not in elegidas:
            elegidas.append(entrada)
        if len(elegidas) == MAXIMO_TITULARES:
            break
    return elegidas


def linea(entrada, nombres):
    """'• titular enlazado — fuente · categoría'."""
    titular = comun.recortar(texto(entrada.get("titulo")), MAXIMO_TITULAR)
    # comun.enlace solo pone el enlace si la URL es http(s) y segura.
    resultado = f"• {comun.enlace(entrada.get('clave_enlace'), titular)}"
    categoria = texto(entrada.get("categoria"))
    detalles = [texto(entrada.get("fuente")), nombres.get(categoria, categoria)]
    detalles = [d for d in detalles if d]
    if detalles:
        resultado += f" — <i>{comun.escapar(' · '.join(detalles))}</i>"
    return resultado


def generar(ctx):
    """Tres titulares de hace 7 días, o None si ese día no hay historial."""
    hoy = ctx.get("hoy")
    ahora = ctx.get("ahora")
    if not isinstance(hoy, date):
        return None
    zona = ahora.tzinfo if isinstance(ahora, datetime) else None
    try:
        dia = hoy - timedelta(days=DIAS_ATRAS)
    except OverflowError:
        return None  # fecha absurda en ctx["hoy"]
    candidatas = del_dia(entradas_del_registro(ctx.get("registro")), dia, zona)
    if not candidatas:
        return None
    elegidas = escoger(candidatas, hoy)
    # "Algunas de..." solo si de verdad hubo más noticias ese día.
    fecha = comun.fecha_legible(dia)
    if len(candidatas) > len(elegidas):
        cabecera = f"Algunas de las noticias que te llegaron el {fecha}:"
    else:
        cabecera = f"Esto te llegó el {fecha}:"
    lineas = [f"<i>{cabecera}</i>"]
    nombres = nombres_de_categorias(ctx.get("radar"))
    lineas += [linea(entrada, nombres) for entrada in elegidas]
    return {"texto": "\n".join(lineas), "avisos": []}
