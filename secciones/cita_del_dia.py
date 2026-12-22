"""Cita del día para el boletín de la mañana.

Las citas están en `datos_estaticos/cita_del_dia.json`, escritas a mano para
este proyecto: solo autores en dominio público, con las obras no españolas
traducidas por nosotros. No usa la red.
"""

from datetime import date

from secciones import comun


ID = "cita_del_dia"
TITULO = "💬 La cita del día"
DESCRIPCION = "Una cita de un autor clásico (dominio público), fija para cada día"
MOMENTOS = ("manana",)
ORDEN = 2

ARCHIVO = "cita_del_dia.json"
MAXIMO_CITA = 400


def citas_validas(datos):
    """Se queda solo con las citas bien formadas (texto y autor no vacíos).

    Así un error al editar el JSON a mano no rompe la sección: la entrada
    rota simplemente no se usa.
    """
    if isinstance(datos, dict):
        datos = datos.get("citas")
    if not isinstance(datos, list):
        return []
    validas = []
    for cita in datos:
        if not isinstance(cita, dict):
            continue
        texto = cita.get("texto")
        autor = cita.get("autor")
        if isinstance(texto, str) and texto.strip() and isinstance(autor, str) and autor.strip():
            obra = cita.get("obra")
            validas.append({
                "texto": texto.strip(),
                "autor": autor.strip(),
                "obra": obra.strip() if isinstance(obra, str) else "",
            })
    return validas


def formatear(cita):
    """'<blockquote>cita</blockquote> — <i>autor</i>, obra'."""
    texto = comun.escapar(comun.recortar(cita["texto"], MAXIMO_CITA))
    linea_autor = f"— <i>{comun.escapar(cita['autor'])}</i>"
    if cita.get("obra"):
        linea_autor += f", {comun.escapar(cita['obra'])}"
    return f"<blockquote>{texto}</blockquote>\n{linea_autor}"


def generar(ctx, cargar=comun.cargar_estatico):
    """Elige la cita de hoy (siempre la misma durante todo el día).

    `cargar` se puede sustituir en los tests para no depender del archivo.
    """
    # El contrato pide no lanzar nunca excepciones: si el contexto viene mal,
    # devolvemos un aviso en vez de romper.
    hoy = ctx.get("hoy") if isinstance(ctx, dict) else None
    if not isinstance(hoy, date):
        return {"texto": None, "avisos": ["el contexto no trae la fecha 'hoy'"]}
    datos, motivo = cargar(ARCHIVO)
    if motivo:
        return {"texto": None, "avisos": [motivo]}
    citas = citas_validas(datos)
    if not citas:
        return {"texto": None, "avisos": [f"{ARCHIVO} no tiene citas válidas"]}
    cita = comun.elegir_del_dia(citas, hoy, sal=ID)
    return {"texto": formatear(cita), "avisos": []}
