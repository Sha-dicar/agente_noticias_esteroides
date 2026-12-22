"""Proyecto de GitHub del día, sacado de la lista personal de proyectos.

Fuente: datos_estaticos/proyecto_del_dia.json, una lista de ~1000 proyectos
de código abierto con explicación, categoría, idea para adaptarlo y
dificultad. No usa la red: el archivo va dentro del proyecto.

Cada día se elige uno con `comun.elegir_del_dia`, así que si el boletín se
genera dos veces el mismo día sale el mismo proyecto.

Opciones en config.json → secciones → proyecto_del_dia:
    "excluir_categorias": ["Juegos", "Utilidades para Mac"]
"""

from secciones import comun


ID = "proyecto_del_dia"
TITULO = "🧰 Proyecto de GitHub del día"
DESCRIPCION = "Un proyecto de tu lista personal de GitHub, distinto cada día"
MOMENTOS = ("manana",)
ORDEN = 20

ARCHIVO = "proyecto_del_dia.json"
MAXIMO_EXPLICACION = 300

# Emoji según la dificultad que pone la hoja de cálculo.
EMOJI_DIFICULTAD = {
    "baja": "🟢",
    "media": "🟡",
    "alta": "🔴",
    "variable": "⚪",
}


def texto(proyecto, clave):
    """Lee un campo como texto limpio ("" si falta o no es texto)."""
    valor = proyecto.get(clave)
    return " ".join(valor.split()) if isinstance(valor, str) else ""


def proyectos_validos(datos, excluidas):
    """Se queda con los proyectos con nombre y URL de GitHub válida que no
    estén en una categoría excluida ni marcados como "No compatible"."""
    if not isinstance(datos, list):
        return []
    validos = []
    for proyecto in datos:
        if not isinstance(proyecto, dict):
            continue
        url = comun.url_segura(proyecto.get("url"))
        if not texto(proyecto, "nombre") or not url:
            continue
        if not url.startswith("https://github.com/"):
            continue
        if texto(proyecto, "categoria").lower() in excluidas:
            continue
        # La lista marca con "No compatible" los que no funcionan en tus
        # aparatos (solo Mac, solo Linux...): no tiene sentido proponerlos.
        if texto(proyecto, "donde").lower() == "no compatible":
            continue
        validos.append(proyecto)
    return validos


def categorias_excluidas(opciones):
    """Conjunto de categorías a evitar, en minúsculas para comparar fácil."""
    lista = opciones.get("excluir_categorias")
    if not isinstance(lista, list):
        return set()
    return {c.strip().lower() for c in lista if isinstance(c, str) and c.strip()}


def presentar(proyecto):
    """Texto bonito del proyecto: nombre, categoría, para qué, idea..."""
    lineas = [f"<b>{comun.enlace(proyecto['url'], texto(proyecto, 'nombre'))}</b>"]
    categoria = texto(proyecto, "categoria")
    donde = texto(proyecto, "donde")
    detalles = " · ".join(comun.escapar(t) for t in (categoria, donde) if t)
    if detalles:
        lineas.append(f"<i>{detalles}</i>")
    para_que = texto(proyecto, "para_que")
    if para_que:
        lineas.append(f"🎯 {comun.escapar(para_que)}")
    explicacion = texto(proyecto, "explicacion")
    if explicacion:
        lineas.append(comun.escapar(comun.recortar(explicacion, MAXIMO_EXPLICACION)))
    idea = texto(proyecto, "idea")
    if idea:
        lineas.append(f"💡 <b>Idea:</b> {comun.escapar(idea)}")
    dificultad = texto(proyecto, "dificultad")
    if dificultad:
        emoji = EMOJI_DIFICULTAD.get(dificultad.lower(), "⚪")
        lineas.append(f"{emoji} Dificultad: {comun.escapar(dificultad.lower())}")
    return "\n".join(lineas)


def generar(ctx, cargar=comun.cargar_estatico):
    """Elige el proyecto del día. `cargar` se puede cambiar en los tests."""
    datos, motivo = cargar(ARCHIVO)
    if motivo:
        return {"texto": None, "avisos": [motivo]}
    opciones = ctx.get("opciones")
    if not isinstance(opciones, dict):  # config.json mal escrito
        opciones = {}
    excluidas = categorias_excluidas(opciones)
    candidatos = proyectos_validos(datos, excluidas)
    if not candidatos:
        return {"texto": None, "avisos": [f"{ARCHIVO} no tiene proyectos válidos"]}
    proyecto = comun.elegir_del_dia(candidatos, ctx["hoy"], sal=ID)
    return {"texto": presentar(proyecto), "avisos": []}
