"""Tipos de cambio del euro (referencia del BCE), de lunes a viernes.

Fuente: Frankfurter (https://frankfurter.dev), gratuita y sin clave, que
republica los tipos de referencia del Banco Central Europeo. El BCE los
publica hacia las 16:00 de cada día hábil, así que por la mañana se ve el
cambio del último día hábil comparado con el anterior.

Se pide una serie de los últimos 10 días en una sola descarga: así siempre
hay al menos dos días hábiles para calcular la variación, aunque haya puente
o fin de semana por medio.

Es solo informativo: no se dan consejos de inversión.

Opciones en config.json → secciones → divisas:
    "monedas": ["USD", "GBP", "CHF", "JPY"]   (códigos ISO de 3 letras)
"""

import math
import urllib.parse
from datetime import date, timedelta

from secciones import comun


ID = "divisas"
TITULO = "💱 Divisas"
DESCRIPCION = "Euro frente a dólar, libra, franco y yen (BCE vía Frankfurter)"
MOMENTOS = ("manana",)
ORDEN = 50
DIAS_SEMANA = (0, 1, 2, 3, 4)  # el BCE no publica en fin de semana

# frankfurter.app redirige aquí: se usa directamente la dirección final.
URL = "https://api.frankfurter.dev/v1/{desde}..?"
DIAS_ATRAS = 10

MONEDAS_POR_DEFECTO = ["USD", "GBP", "CHF", "JPY"]
MAXIMO_MONEDAS = 6

# Límites de un tipo creíble: la moneda del BCE con más unidades por euro
# es la rupia indonesia (unas 17.000) y la que menos, la libra (unos 0,85).
# Fuera de este margen tan amplio el dato está roto.
TIPO_MINIMO = 0.001
TIPO_MAXIMO = 1_000_000

# Bandera y símbolo de las monedas más habituales (las demás, sin adornos).
DATOS_MONEDA = {
    "USD": ("🇺🇸", "$"),
    "GBP": ("🇬🇧", "£"),
    "CHF": ("🇨🇭", "CHF"),
    "JPY": ("🇯🇵", "¥"),
    "CNY": ("🇨🇳", "¥"),
    "MXN": ("🇲🇽", "$"),
    "CAD": ("🇨🇦", "$"),
    "AUD": ("🇦🇺", "$"),
    "SEK": ("🇸🇪", "kr"),
    "NOK": ("🇳🇴", "kr"),
}


def monedas_validas(opciones):
    """Códigos de moneda de las opciones (3 letras) o los de por defecto."""
    monedas = []
    lista = opciones.get("monedas") if isinstance(opciones, dict) else None
    if isinstance(lista, str):
        lista = [lista]  # "USD" a secas también vale
    if not isinstance(lista, list):
        lista = []
    for codigo in lista:
        codigo = str(codigo).strip().upper()
        if len(codigo) == 3 and codigo.isalpha() and codigo != "EUR" and codigo not in monedas:
            monedas.append(codigo)
    return monedas[:MAXIMO_MONEDAS] or MONEDAS_POR_DEFECTO


def construir_url(hoy, monedas):
    """URL de la serie de los últimos días con el euro como base."""
    desde = hoy - timedelta(days=DIAS_ATRAS)
    parametros = {"from": "EUR", "to": ",".join(monedas)}
    return URL.format(desde=desde.isoformat()) + urllib.parse.urlencode(parametros)


def ultimos_dos_dias(datos):
    """Devuelve [(fecha, tipos), ...] con los dos últimos días de la serie.

    La respuesta real es {"rates": {"2026-12-18": {"USD": 1.07, ...}, ...}}.
    Las fechas en formato ISO se ordenan bien como texto.
    """
    if not isinstance(datos, dict) or not isinstance(datos.get("rates"), dict):
        return []
    dias = []
    for fecha, tipos in datos["rates"].items():
        if not isinstance(tipos, dict):
            continue
        try:
            dia = date.fromisoformat(str(fecha))
        except ValueError:
            continue
        dias.append((dia, tipos))
    dias.sort(key=lambda d: d[0])
    return dias[-2:]


def numero_valido(valor):
    """El tipo como float positivo, o None si es un dato raro.

    Se descartan también NaN, infinitos y valores absurdos, que darían
    textos como "inf $" o números de cien cifras.
    """
    if isinstance(valor, bool):
        return None
    try:
        valor = float(valor)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(valor) or not TIPO_MINIMO <= valor <= TIPO_MAXIMO:
        return None
    return valor


def linea_moneda(codigo, actual, anterior):
    """'🇺🇸 1 € = 1,0707 $ ↑ 0,03 %'."""
    bandera, simbolo = DATOS_MONEDA.get(codigo, ("💶", codigo))
    # El yen vale poco frente al euro (173 ¥): con 2 decimales basta.
    decimales = 2 if actual >= 20 else 4
    linea = f"{bandera} 1 € = <b>{comun.numero(actual, decimales)} {comun.escapar(simbolo)}</b>"
    if simbolo != codigo:
        linea += f" ({comun.escapar(codigo)})"
    if anterior:
        variacion = (actual - anterior) / anterior * 100
        if round(variacion, 2) > 0:
            flecha = "↑"
        elif round(variacion, 2) < 0:
            flecha = "↓"
        else:
            flecha = "="
        linea += f" {flecha} {comun.numero(abs(variacion), 2)} %"
    return linea


def generar(ctx):
    """Tipos del último día hábil y variación respecto al anterior."""
    monedas = monedas_validas(ctx.get("opciones"))
    datos, motivo = ctx["descargar_json"](construir_url(ctx["hoy"], monedas))
    if motivo:
        return {"texto": None, "avisos": [motivo]}
    dias = ultimos_dos_dias(datos)
    if not dias:
        return {"texto": None, "avisos": ["respuesta de Frankfurter sin tipos de cambio"]}

    fecha, tipos = dias[-1]
    tipos_anteriores = dias[-2][1] if len(dias) == 2 else {}
    lineas = []
    for codigo in monedas:
        actual = numero_valido(tipos.get(codigo))
        if actual is None:
            continue
        anterior = numero_valido(tipos_anteriores.get(codigo))
        lineas.append(linea_moneda(codigo, actual, anterior))
    if not lineas:
        return {"texto": None, "avisos": ["ninguna de las monedas pedidas tiene tipo"]}

    cabecera = f"Referencia del BCE del {comun.fecha_legible(fecha)}"
    if len(dias) == 2:
        cabecera += f" (vs. {comun.fecha_legible(dias[0][0])})"
    cabecera = f"<i>{cabecera}</i>"
    pie = "<i>Dato informativo, no es una recomendación de inversión.</i>"
    return {"texto": "\n".join([cabecera] + lineas + [pie]), "avisos": []}
