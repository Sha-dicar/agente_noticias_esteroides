"""Palabra curiosa del español para el boletín de la tarde.

Las palabras están en `datos_estaticos/palabra_del_dia.json`, con su
categoría gramatical, una definición redactada para este proyecto (no copiada
de ningún diccionario) y un ejemplo de uso inventado. No usa la red.
"""

from datetime import date

from secciones import comun


ID = "palabra_del_dia"
TITULO = "📖 La palabra del día"
DESCRIPCION = "Una palabra poco común del español con definición y ejemplo"
MOMENTOS = ("tarde",)
ORDEN = 88

ARCHIVO = "palabra_del_dia.json"
CAMPOS = ("palabra", "categoria", "definicion", "ejemplo")
MAXIMO_TEXTO = 300


def palabras_validas(datos):
    """Se queda solo con las entradas que tienen los cuatro campos de texto."""
    if isinstance(datos, dict):
        datos = datos.get("palabras")
    if not isinstance(datos, list):
        return []
    validas = []
    for entrada in datos:
        if not isinstance(entrada, dict):
            continue
        if all(isinstance(entrada.get(c), str) and entrada[c].strip() for c in CAMPOS):
            validas.append({c: entrada[c].strip() for c in CAMPOS})
    return validas


def formatear(palabra):
    """Palabra en negrita, categoría en cursiva, definición y ejemplo."""
    def limpio(campo):
        return comun.escapar(comun.recortar(palabra[campo], MAXIMO_TEXTO))

    return (
        f"<b>{limpio('palabra')}</b> <i>({limpio('categoria')})</i>\n"
        f"{limpio('definicion')}\n"
        f"💬 <i>«{limpio('ejemplo')}»</i>"
    )


def generar(ctx, cargar=comun.cargar_estatico):
    """Elige la palabra de hoy (la misma durante todo el día)."""
    # El contrato pide no lanzar nunca excepciones: si el contexto viene mal,
    # devolvemos un aviso en vez de romper.
    hoy = ctx.get("hoy") if isinstance(ctx, dict) else None
    if not isinstance(hoy, date):
        return {"texto": None, "avisos": ["el contexto no trae la fecha 'hoy'"]}
    datos, motivo = cargar(ARCHIVO)
    if motivo:
        return {"texto": None, "avisos": [motivo]}
    palabras = palabras_validas(datos)
    if not palabras:
        return {"texto": None, "avisos": [f"{ARCHIVO} no tiene palabras válidas"]}
    palabra = comun.elegir_del_dia(palabras, hoy, sal=ID)
    return {"texto": formatear(palabra), "avisos": []}
