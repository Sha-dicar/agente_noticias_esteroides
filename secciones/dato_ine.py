"""Datos económicos oficiales de España (INE): IPC y tasa de paro.

Fuente: la API JSON pública y sin clave del Instituto Nacional de Estadística
(INE), "Tempus3": https://servicios.ine.es/wstempus/js/ES/DATOS_SERIE/<código>?nult=2
devuelve los 2 últimos datos de una serie, cada uno con su año (`Anyo`), su
periodo (`FK_Periodo`: 1-12 son meses y 19-22 los trimestres) y su `Valor`.

Series comprobadas a mano en diciembre de 2026:
- IPC290750: "Nacional. Índice general. Variación anual." (IPC base 2025).
  La serie antigua IPC251856 (base 2021) dejó de actualizarse en dic. 2025.
- EPA452434: "Tasa de paro de la población. Ambos sexos. Total Nacional.
  Total." (tabla 65334). La antigua EPA815 se quedó en el 3.er trimestre de 2023.

Si el INE cambia de base y una serie deja de actualizarse, se pueden poner
otras en config.json → secciones → dato_ine → series:
[{"codigo": "IPC290750", "nombre": "IPC (variación anual)"}].

Es solo informativo: muestra el último dato, su periodo y la diferencia con
el dato anterior (en puntos, porque los dos son tasas en %).
"""

import math
import re
from datetime import date

from secciones import comun


ID = "dato_ine"
TITULO = "📊 Datos del INE"
DESCRIPCION = "Último IPC anual y tasa de paro EPA del INE (los lunes)"
MOMENTOS = ("manana",)
DIAS_SEMANA = (0,)
ORDEN = 52

URL = "https://servicios.ine.es/wstempus/js/ES/DATOS_SERIE/{codigo}?nult=2"
ENLACE_INE = "https://www.ine.es/"
MAXIMO_SERIES = 4

SERIES_POR_DEFECTO = [
    {"codigo": "IPC290750", "nombre": "IPC general (variación anual)", "emoji": "🛒"},
    {"codigo": "EPA452434", "nombre": "Tasa de paro (EPA)", "emoji": "👷"},
]
# Los códigos de serie del INE son letras seguidas de números (IPC290750).
# Validarlos evita meter en la URL cualquier cosa escrita en config.json.
PATRON_CODIGO = re.compile(r"^[A-Z]{2,6}\d{1,8}$")
TRIMESTRES = {19: "primer", 20: "segundo", 21: "tercer", 22: "cuarto"}
# Si el último dato tiene más meses de antigüedad que esto, avisamos: puede
# que el INE haya cambiado de base y la serie ya no se actualice. El IPC
# mensual sale a mediados del mes siguiente y la EPA un mes después de cerrar
# el trimestre, así que en uso normal nunca se pasa de estos márgenes.
MESES_DATO_ANTIGUO_MENSUAL = 4
MESES_DATO_ANTIGUO_TRIMESTRAL = 8


def series_pedidas(opciones):
    """Series de opciones["series"] con código válido, o las de por defecto."""
    pedidas = opciones.get("series") if isinstance(opciones, dict) else None
    if not isinstance(pedidas, list):
        return SERIES_POR_DEFECTO
    validas = []
    for serie in pedidas:
        if not isinstance(serie, dict):
            continue
        codigo = str(serie.get("codigo") or "").strip().upper()
        if not PATRON_CODIGO.match(codigo):
            continue
        nombre = " ".join(str(serie.get("nombre") or codigo).split())
        validas.append({"codigo": codigo, "nombre": nombre, "emoji": "📌"})
    return validas[:MAXIMO_SERIES] or SERIES_POR_DEFECTO


def nombre_periodo(anio, periodo):
    """(2026, 11) → 'noviembre de 2026'; (2026, 21) → 'el tercer trimestre de 2026'.

    Los trimestres llevan artículo para que la frase suene bien:
    "10,18 % en el tercer trimestre".
    """
    if 1 <= periodo <= 12:
        return f"{comun.MESES[periodo - 1]} de {anio}"
    if periodo in TRIMESTRES:
        return f"el {TRIMESTRES[periodo]} trimestre de {anio}"
    return str(anio)


def respecto_a(texto_periodo):
    """'respecto a octubre…' o 'respecto al segundo trimestre…' (a + el = al)."""
    if texto_periodo.startswith("el "):
        return "respecto al " + texto_periodo[3:]
    return "respecto a " + texto_periodo


def meses_de_antiguedad(hoy, anio, periodo):
    """Meses aproximados entre el periodo del dato y hoy."""
    if 1 <= periodo <= 12:
        mes = periodo
    elif periodo in TRIMESTRES:
        mes = (periodo - 19) * 3 + 1  # primer mes del trimestre
    else:
        mes = 1
    return (hoy.year - anio) * 12 + (hoy.month - mes)


def datos_validos(respuesta):
    """Lista ordenada (más antiguo primero) de (año, periodo, valor)."""
    if not isinstance(respuesta, dict) or not isinstance(respuesta.get("Data"), list):
        return []
    datos = []
    for dato in respuesta["Data"]:
        if not isinstance(dato, dict) or dato.get("Secreto"):
            continue
        anio, periodo, valor = dato.get("Anyo"), dato.get("FK_Periodo"), dato.get("Valor")
        if not all(isinstance(x, int) and not isinstance(x, bool) for x in (anio, periodo)):
            continue
        if not isinstance(valor, (int, float)) or isinstance(valor, bool):
            continue
        # NaN o infinito no son datos: se mostrarían como "nan %".
        if not math.isfinite(valor):
            continue
        datos.append((anio, periodo, float(valor)))
    datos.sort()
    return datos


def linea_serie(serie, datos):
    """'🛒 IPC general (variación anual): 4,0 % en noviembre de 2026 (↘️ −0,9…)'."""
    anio, periodo, valor = datos[-1]
    decimales = 2 if serie["codigo"].startswith("EPA") else 1
    linea = (f"{serie['emoji']} <b>{comun.escapar(serie['nombre'])}</b>: "
             f"{comun.numero(valor, decimales)} % en {nombre_periodo(anio, periodo)}")
    if len(datos) >= 2:
        anio_antes, periodo_antes, valor_antes = datos[-2]
        diferencia = round(valor - valor_antes, decimales)
        if diferencia > 0:
            cambio = f"↗️ +{comun.numero(diferencia, decimales)} puntos"
        elif diferencia < 0:
            # Signo menos tipográfico (−) para que se lea mejor que el guion.
            cambio = f"↘️ −{comun.numero(-diferencia, decimales)} puntos"
        else:
            cambio = "➡️ sin cambios"
        linea += f"\n   {cambio} {respecto_a(nombre_periodo(anio_antes, periodo_antes))}"
    return linea


def generar(ctx):
    """Una línea por serie con el último dato, o None si no llegó ninguno."""
    if not isinstance(ctx.get("hoy"), date):
        return None
    lineas = []
    avisos = []
    for serie in series_pedidas(ctx.get("opciones") or {}):
        respuesta, motivo = ctx["descargar_json"](URL.format(codigo=serie["codigo"]))
        if motivo:
            avisos.append(f"INE {serie['codigo']}: {motivo}")
            continue
        datos = datos_validos(respuesta)
        if not datos:
            avisos.append(f"INE {serie['codigo']}: respuesta sin datos")
            continue
        lineas.append(linea_serie(serie, datos))
        anio, periodo, _valor = datos[-1]
        limite = (MESES_DATO_ANTIGUO_MENSUAL if 1 <= periodo <= 12
                  else MESES_DATO_ANTIGUO_TRIMESTRAL)
        if meses_de_antiguedad(ctx["hoy"], anio, periodo) > limite:
            avisos.append(f"INE {serie['codigo']}: el último dato es de "
                          f"{nombre_periodo(anio, periodo)}; ¿serie sin actualizar?")
    if not lineas:
        return {"texto": None, "avisos": avisos}
    lineas.append(f"<i>Fuente: {comun.enlace(ENLACE_INE, 'INE')}. Solo informativo.</i>")
    return {"texto": "\n".join(lineas), "avisos": avisos}
