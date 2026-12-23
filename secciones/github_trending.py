"""Repos en alza: los repositorios de GitHub creados esta semana con más estrellas.

Fuente: la API de búsqueda de GitHub (https://docs.github.com/rest/search),
que se puede usar sin token. Sin token permite 10 búsquedas por minuto, y
aquí hacemos solo una por ejecución, así que sobra.

No existe una API oficial de "trending", pero buscar repos creados en los
últimos 7 días ordenados por estrellas da un resultado muy parecido.

Opciones en config.json → secciones → github_trending:
    "dias": 7        cuántos días hacia atrás mirar (1 a 30)
    "cantidad": 5    cuántos repos mostrar (1 a 10)
"""

import urllib.parse
from datetime import timedelta

from secciones import comun


ID = "github_trending"
TITULO = "🚀 Repos en alza"
DESCRIPCION = "Repos de GitHub creados esta semana con más estrellas"
MOMENTOS = ("tarde",)
ORDEN = 70

URL = "https://api.github.com/search/repositories?"
DIAS_POR_DEFECTO = 7
CANTIDAD_POR_DEFECTO = 5
MAXIMO_DESCRIPCION = 110
MAXIMO_NOMBRE = 60


def entero_entre(valor, minimo, maximo, por_defecto):
    """Convierte una opción a entero dentro de [minimo, maximo].

    Si en config.json alguien escribe algo raro ("muchos", -3...), usamos
    el valor por defecto en vez de fallar.
    """
    try:
        valor = int(valor)
    except (TypeError, ValueError, OverflowError):
        return por_defecto
    return max(minimo, min(maximo, valor))


def construir_url(hoy, dias, cantidad):
    """URL de búsqueda: repos creados después de hace `dias` días."""
    desde = hoy - timedelta(days=dias)
    parametros = {
        "q": f"created:>{desde.isoformat()}",
        "sort": "stars",
        "order": "desc",
        "per_page": cantidad,
    }
    return URL + urllib.parse.urlencode(parametros)


def linea_repo(repo):
    """Dos líneas por repo: nombre con enlace + estrellas y lenguaje, y la
    descripción recortada. Devuelve None si al repo le falta el nombre."""
    if not isinstance(repo, dict):
        return None
    nombre = repo.get("full_name")
    if not isinstance(nombre, str) or not nombre.strip():
        return None
    url = repo.get("html_url") or f"https://github.com/{nombre}"
    # El nombre también se recorta: en GitHub puede llegar a 140 caracteres.
    visible = comun.recortar(nombre, MAXIMO_NOMBRE)
    linea = f"• <b>{comun.enlace(url, visible)}</b> · ⭐ {comun.numero(repo.get('stargazers_count'))}"
    lenguaje = repo.get("language")
    if isinstance(lenguaje, str) and lenguaje.strip():
        linea += f" · {comun.escapar(lenguaje.strip())}"
    descripcion = repo.get("description")
    if isinstance(descripcion, str) and descripcion.strip():
        # Recortamos ANTES de escapar: así no partimos una entidad como &amp;
        linea += f"\n   <i>{comun.escapar(comun.recortar(descripcion, MAXIMO_DESCRIPCION))}</i>"
    return linea


def generar(ctx):
    """Lista de los repos nuevos con más estrellas de la semana."""
    opciones = ctx.get("opciones")
    if not isinstance(opciones, dict):  # config.json mal escrito
        opciones = {}
    dias = entero_entre(opciones.get("dias"), 1, 30, DIAS_POR_DEFECTO)
    cantidad = entero_entre(opciones.get("cantidad"), 1, 10, CANTIDAD_POR_DEFECTO)

    datos, motivo = ctx["descargar_json"](construir_url(ctx["hoy"], dias, cantidad))
    if motivo:
        return {"texto": None, "avisos": [f"GitHub: {motivo}"]}
    if not isinstance(datos, dict) or not isinstance(datos.get("items"), list):
        return {"texto": None, "avisos": ["GitHub: respuesta sin lista de repos"]}

    lineas = []
    for repo in datos["items"][:cantidad]:
        linea = linea_repo(repo)
        if linea:
            lineas.append(linea)
    if not lineas:
        return {"texto": None, "avisos": ["GitHub: no hay repos que mostrar"]}

    periodo = "el último día" if dias == 1 else f"los últimos {dias} días"
    cabecera = f"<i>Creados en {periodo}, por estrellas</i>"
    return {"texto": cabecera + "\n" + "\n".join(lineas), "avisos": []}
