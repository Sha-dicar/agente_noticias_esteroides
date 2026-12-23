"""Modelos de IA en tendencia y el artículo del día en Hugging Face.

`arxiv` busca artículos por tus palabras y `github_trending` mira repositorios;
aquí se ve qué modelos está probando la gente (martes y viernes por la tarde).
Fuente: API pública de Hugging Face, sin clave.
"""

from secciones import comun


ID = "ia_tendencias"
TITULO = "🤗 IA en tendencia"
DESCRIPCION = "Modelos de moda y artículo más votado en Hugging Face (martes y viernes)"
MOMENTOS = ("tarde",)
ORDEN = 83
DIAS_SEMANA = (1, 4)

URL_MODELOS = "https://huggingface.co/api/models?sort=trendingScore&limit=15"
URL_ARTICULOS = "https://huggingface.co/api/daily_papers?limit=30"
MAXIMO_MODELOS = 5

TAREAS = {
    "text-generation": "texto",
    "image-text-to-text": "texto e imagen",
    "any-to-any": "multimodal",
    "text-to-image": "crea imágenes",
    "image-to-image": "edita imágenes",
    "text-to-video": "crea vídeo",
    "image-to-video": "crea vídeo",
    "text-to-speech": "voz",
    "automatic-speech-recognition": "transcribe audio",
    "image-to-3d": "crea 3D",
    "text-to-audio": "crea audio",
    "feature-extraction": "embeddings",
}


def corto(cantidad):
    """1.234.567 → '1,2 M'; 45.627 → '46 mil'."""
    if cantidad >= 999_500:  # redondeado ya sería "1.000 mil"
        return f"{comun.numero(cantidad / 1_000_000, 1)} M"
    if cantidad >= 10_000:
        return f"{comun.numero(cantidad / 1000)} mil"
    return comun.numero(cantidad)


def lineas_modelos(datos):
    """Una línea por modelo, sin repetir copias convertidas del mismo."""
    lineas, vistos = [], set()
    for modelo in datos if isinstance(datos, list) else []:
        if not isinstance(modelo, dict) or not isinstance(modelo.get("id"), str):
            continue
        autor, _, nombre = modelo["id"].rpartition("/")
        # "unsloth/Muse-30B-GGUF" es "meta/Muse-30B" en otro formato.
        base = nombre.lower().removesuffix("-gguf").removesuffix("-fp8")
        if not autor or base in vistos:
            continue
        vistos.add(base)
        detalles = []
        tarea = TAREAS.get(str(modelo.get("pipeline_tag")))
        if tarea:
            detalles.append(tarea)
        for clave, icono in (("likes", "❤️"), ("downloads", "⬇️")):
            cantidad = comun.numero_finito(modelo.get(clave))
            if cantidad and cantidad > 0:
                detalles.append(f"{icono} {corto(cantidad)}")
        titulo = comun.enlace(f"https://huggingface.co/{modelo['id']}",
                              comun.recortar(nombre, 60))
        lineas.append(f"• <b>{titulo}</b> <i>({comun.escapar(autor)})</i>"
                      + (" · " + " · ".join(detalles) if detalles else ""))
        if len(lineas) == MAXIMO_MODELOS:
            break
    return lineas


def linea_articulo(datos):
    """El artículo con más votos de los últimos publicados, o None."""
    mejor, votos_mejor = None, 0
    for entrada in datos if isinstance(datos, list) else []:
        articulo = entrada.get("paper") if isinstance(entrada, dict) else None
        if not isinstance(articulo, dict):
            continue
        votos = comun.numero_finito(articulo.get("upvotes")) or 0
        if votos > votos_mejor and articulo.get("title") and articulo.get("id"):
            mejor, votos_mejor = articulo, votos
    if mejor is None:
        return None
    enlace = comun.enlace(f"https://huggingface.co/papers/{mejor['id']}",
                          comun.recortar(mejor["title"], 120))
    return f"📄 Artículo más votado: {enlace} · 👍 {comun.numero(votos_mejor)}"


def generar(ctx):
    avisos, partes = [], []
    modelos, motivo = ctx["descargar_json"](URL_MODELOS)
    if motivo:
        avisos.append(f"modelos: {motivo}")
    lineas = lineas_modelos(modelos)
    if lineas:
        partes.append("\n".join(lineas))
    articulos, motivo = ctx["descargar_json"](URL_ARTICULOS)
    if motivo:
        avisos.append(f"artículos: {motivo}")
    articulo = linea_articulo(articulos)
    if articulo:
        partes.append(articulo)
    if not partes:
        return {"texto": None, "avisos": avisos} if avisos else None
    return {"texto": "\n\n".join(partes), "avisos": avisos}
