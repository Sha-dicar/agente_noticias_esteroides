"""Refrán del día para el boletín de la noche.

Los refranes están en `datos_estaticos/refran_del_dia.json`: son refranes
populares españoles (de dominio público) y el significado de cada uno está
redactado para este proyecto en una frase. No usa la red.

Se elige con `comun.elegir_del_dia`, así que durante todo el día sale el mismo
refrán (aunque el boletín se repita o se simule antes).
"""

from datetime import date, datetime

from secciones import comun


ID = "refran_del_dia"
TITULO = "🗣️ El refrán del día"
DESCRIPCION = "Un refrán popular español con su significado, fijo para cada día"
MOMENTOS = ("noche",)
ORDEN = 89

ARCHIVO = "refran_del_dia.json"
MAXIMO_REFRAN = 200
MAXIMO_SIGNIFICADO = 400


def refranes_validos(datos):
    """Se queda con los refranes bien formados (refrán y significado no vacíos).

    Si alguien rompe una entrada al editar el JSON a mano, esa entrada no se
    usa y el resto sigue funcionando.
    """
    if isinstance(datos, dict):
        datos = datos.get("refranes")
    if not isinstance(datos, list):
        return []
    validos = []
    for entrada in datos:
        if not isinstance(entrada, dict):
            continue
        refran = entrada.get("refran")
        significado = entrada.get("significado")
        if isinstance(refran, str) and refran.strip() and isinstance(significado, str) and significado.strip():
            validos.append({"refran": refran.strip(), "significado": significado.strip()})
    return validos


def formatear(entrada):
    """'<blockquote><b>refrán</b></blockquote>\n💡 significado'."""
    refran = comun.escapar(comun.recortar(entrada["refran"], MAXIMO_REFRAN))
    significado = comun.escapar(comun.recortar(entrada["significado"], MAXIMO_SIGNIFICADO))
    return f"<blockquote><b>{refran}</b></blockquote>\n💡 <i>{significado}</i>"


def generar(ctx, cargar=comun.cargar_estatico):
    """Elige el refrán de hoy. `cargar` se sustituye en los tests."""
    hoy = ctx.get("hoy") if isinstance(ctx, dict) else None
    if isinstance(hoy, datetime):
        hoy = hoy.date()
    if not isinstance(hoy, date):
        return {"texto": None, "avisos": ["el contexto no trae la fecha 'hoy'"]}
    datos, motivo = cargar(ARCHIVO)
    if motivo:
        return {"texto": None, "avisos": [motivo]}
    refranes = refranes_validos(datos)
    if not refranes:
        return {"texto": None, "avisos": [f"{ARCHIVO} no tiene refranes válidos"]}
    entrada = comun.elegir_del_dia(refranes, hoy, sal=ID)
    return {"texto": formatear(entrada), "avisos": []}
