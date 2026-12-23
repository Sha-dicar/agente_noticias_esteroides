"""Reto de Python de la semana (los lunes por la mañana).

Fuente: datos_estaticos/reto_python.json, con 52 retos originales de nivel
principiante-intermedio: título, enunciado, una pista y la solución (lista
de líneas de código, para que el JSON se lea fácil).

Se elige por número de semana ISO: la semana 1 toca el reto 1, la 2 el 2...
Así cada semana del año hay uno distinto y toda la semana es el mismo
aunque se ejecute varias veces. (Los años con semana 53 repiten el primero.)

La solución va oculta en un spoiler de Telegram, para que quien quiera
intentarlo no la vea sin querer.
"""

from secciones import comun


ID = "reto_python"
TITULO = "🐍 Reto de Python de la semana"
DESCRIPCION = "Un reto corto de Python con pista y solución oculta (lunes)"
MOMENTOS = ("manana",)
ORDEN = 85
DIAS_SEMANA = (0,)

ARCHIVO = "reto_python.json"
# Si la solución es más larga que esto, el spoiler con <code> se lee mal en
# el móvil y preferimos un bloque <pre> (visible, pero bien formateado).
MAXIMO_SPOILER = 400


def retos_validos(datos):
    """Se queda con los retos que tienen enunciado y solución."""
    if not isinstance(datos, list):
        return []
    validos = []
    for reto in datos:
        if not isinstance(reto, dict):
            continue
        enunciado = reto.get("enunciado")
        solucion = reto.get("solucion")
        if isinstance(solucion, list):
            solucion = "\n".join(str(linea) for linea in solucion)
        if not isinstance(enunciado, str) or not enunciado.strip():
            continue
        if not isinstance(solucion, str) or not solucion.strip():
            continue
        validos.append({
            "titulo": str(reto.get("titulo") or "").strip(),
            "enunciado": enunciado.strip(),
            "pista": str(reto.get("pista") or "").strip(),
            "solucion": solucion.rstrip(),
        })
    return validos


def reto_de_la_semana(retos, hoy):
    """Elige el reto según la semana ISO (1 a 53) de la fecha."""
    semana = hoy.isocalendar()[1]
    return semana, retos[(semana - 1) % len(retos)]


def presentar(reto, semana):
    """Enunciado, pista y solución escondida."""
    cabecera = f"<i>Semana {semana}</i>"
    if reto["titulo"]:
        cabecera += f" · <b>{comun.escapar(reto['titulo'])}</b>"
    lineas = [cabecera, comun.escapar(reto["enunciado"])]
    if reto["pista"]:
        lineas.append(f"💡 <b>Pista:</b> <i>{comun.escapar(reto['pista'])}</i>")
    codigo = comun.escapar(reto["solucion"])
    if len(reto["solucion"]) <= MAXIMO_SPOILER:
        # Sin <code>: Telegram no admite código dentro de un spoiler y la
        # solución quedaría a la vista.
        lineas.append(f"✅ <b>Solución</b> (toca para verla):\n<tg-spoiler>{codigo}</tg-spoiler>")
    else:
        lineas.append(f"✅ <b>Solución:</b>\n<pre>{codigo}</pre>")
    return "\n".join(lineas)


def generar(ctx, cargar=comun.cargar_estatico):
    """Reto de esta semana. `cargar` se puede cambiar en los tests."""
    datos, motivo = cargar(ARCHIVO)
    if motivo:
        return {"texto": None, "avisos": [motivo]}
    retos = retos_validos(datos)
    if not retos:
        return {"texto": None, "avisos": [f"{ARCHIVO} no tiene retos válidos"]}
    semana, reto = reto_de_la_semana(retos, ctx["hoy"])
    return {"texto": presentar(reto, semana), "avisos": []}
