"""Días internacionales y mundiales que se celebran hoy.

Los datos están en `datos_estaticos/dia_mundial.json`:
- "fijos": clave "MM-DD" → lista de nombres (el día cae siempre igual).
- "moviles": reglas sencillas del tipo "primer domingo de mayo", porque
  algunos días (como el Día de la Madre en España) cambian de fecha cada año.
No usa la red. Si hoy no se celebra nada, la sección no sale.
"""

import calendar
from datetime import date

from secciones import comun


ID = "dia_mundial"
TITULO = "🌍 Hoy se celebra…"
DESCRIPCION = "Días internacionales y mundiales de hoy (ONU y otros conocidos)"
MOMENTOS = ("manana",)
ORDEN = 4

ARCHIVO = "dia_mundial.json"
MAXIMO_DIAS = 5
MAXIMO_NOMBRE = 140


def fecha_regla(anio, mes, dia_semana, n):
    """Fecha del n-ésimo `dia_semana` (0 = lunes) del mes, o None si no existe.

    n = 1 es el primero, 2 el segundo... y n = -1 el último del mes.
    Ejemplo: primer domingo de mayo → fecha_regla(anio, 5, 6, 1).
    """
    dias_del_mes = calendar.monthrange(anio, mes)[1]
    coincidencias = [
        date(anio, mes, dia)
        for dia in range(1, dias_del_mes + 1)
        if date(anio, mes, dia).weekday() == dia_semana
    ]
    if n == -1:
        return coincidencias[-1]
    if 1 <= n <= len(coincidencias):
        return coincidencias[n - 1]
    return None


def regla_valida(regla):
    """Devuelve (mes, dia_semana, n, nombre) si la regla está bien, o None."""
    if not isinstance(regla, dict):
        return None
    nombre = regla.get("nombre")
    mes, dia_semana, n = regla.get("mes"), regla.get("dia_semana"), regla.get("n")
    # bool es subclase de int en Python: lo descartamos expresamente.
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in (mes, dia_semana, n)):
        return None
    if not (isinstance(nombre, str) and nombre.strip()):
        return None
    if not (1 <= mes <= 12 and 0 <= dia_semana <= 6 and (n == -1 or 1 <= n <= 5)):
        return None
    return mes, dia_semana, n, nombre.strip()


def dias_de_hoy(datos, hoy):
    """Lista de nombres que se celebran en `hoy` (fijos y móviles), sin repetir.

    Devuelve también cuántas entradas del JSON estaban mal formadas, para
    avisar sin romper la sección.
    """
    if not isinstance(datos, dict):
        return [], 1
    nombres = []
    rotas = 0
    fijos = datos.get("fijos")
    if isinstance(fijos, dict):
        lista = fijos.get(f"{hoy.month:02d}-{hoy.day:02d}") or []
        if not isinstance(lista, list):
            lista, rotas = [], rotas + 1
        for nombre in lista:
            if isinstance(nombre, str) and nombre.strip():
                nombres.append(nombre.strip())
            else:
                rotas += 1
    moviles = datos.get("moviles")
    for regla in moviles if isinstance(moviles, list) else []:
        valida = regla_valida(regla)
        if valida is None:
            rotas += 1
            continue
        mes, dia_semana, n, nombre = valida
        if mes == hoy.month and fecha_regla(hoy.year, mes, dia_semana, n) == hoy:
            nombres.append(nombre)
    # Quitamos repetidos conservando el orden original.
    return list(dict.fromkeys(nombres)), rotas


def generar(ctx, cargar=comun.cargar_estatico):
    """Lista los días de hoy; None si no hay ninguno."""
    # El contrato pide no lanzar nunca excepciones: si el contexto viene mal,
    # devolvemos un aviso en vez de romper.
    hoy = ctx.get("hoy") if isinstance(ctx, dict) else None
    if not isinstance(hoy, date):
        return {"texto": None, "avisos": ["el contexto no trae la fecha 'hoy'"]}
    datos, motivo = cargar(ARCHIVO)
    if motivo:
        return {"texto": None, "avisos": [motivo]}
    nombres, rotas = dias_de_hoy(datos, hoy)
    avisos = [f"{rotas} entradas mal formadas en {ARCHIVO}"] if rotas else []
    if not nombres:
        return {"texto": None, "avisos": avisos} if avisos else None
    lineas = [
        f"• {comun.escapar(comun.recortar(nombre, MAXIMO_NOMBRE))}"
        for nombre in nombres[:MAXIMO_DIAS]
    ]
    return {"texto": "\n".join(lineas), "avisos": avisos}
