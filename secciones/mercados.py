"""Cierre de las bolsas y de las criptomonedas, de lunes a viernes por la noche.

Fuente: gráficos públicos de Yahoo Finance (sin clave, pero no es una API
oficial: si deja de responder, la sección no sale y el boletín sigue igual).

Se piden 5 días y se compara el último dato con el anterior que exista: Yahoo a
veces deja un día en blanco, y por eso se dice siempre desde qué día se mide.

Es solo informativo: no se dan consejos de inversión.

Opciones en config.json → secciones → mercados:
    "valores": [["^IBEX", "🇪🇸 IBEX 35"], ["BTC-EUR", "₿ Bitcoin"]]
"""

import urllib.parse
from datetime import datetime, timedelta, timezone

from secciones import comun


ID = "mercados"
TITULO = "📈 Mercados"
DESCRIPCION = "IBEX 35, S&P 500, Nasdaq, oro, petróleo y bitcoin (Yahoo Finance)"
MOMENTOS = ("noche",)
ORDEN = 51
DIAS_SEMANA = (0, 1, 2, 3, 4)

URL = "https://query1.finance.yahoo.com/v8/finance/chart/{simbolo}?range=5d&interval=1d"

VALORES_POR_DEFECTO = [
    ("^IBEX", "🇪🇸 IBEX 35"),
    ("^GSPC", "🇺🇸 S&P 500"),
    ("^IXIC", "💻 Nasdaq"),
    ("GC=F", "🥇 Oro"),
    ("BZ=F", "🛢️ Petróleo Brent"),
    ("BTC-EUR", "🪙 Bitcoin"),
]
MAXIMO_VALORES = 8
SIMBOLOS = {"EUR": "€", "USD": "$"}
# Más de este cambio entre dos sesiones es un dato roto, no una noticia.
CAMBIO_MAXIMO = 60


def valores_validos(opciones):
    """Pares (símbolo, nombre) de las opciones, o los de por defecto."""
    lista = opciones.get("valores") if isinstance(opciones, dict) else None
    validos = []
    for par in lista if isinstance(lista, list) else []:
        if (isinstance(par, (list, tuple)) and len(par) == 2
                and all(isinstance(v, str) and v.strip() for v in par)):
            validos.append((par[0].strip(), par[1].strip()))
    return validos[:MAXIMO_VALORES] or VALORES_POR_DEFECTO


def leer_cierres(datos):
    """Devuelve ([(día, precio), ...] en orden, moneda) de una respuesta."""
    try:
        resultado = datos["chart"]["result"][0]
        meta = resultado["meta"]
        marcas = resultado["timestamp"]
        precios = resultado["indicators"]["quote"][0]["close"]
        desfase = int(meta.get("gmtoffset") or 0)
        cierres = {}
        for marca, precio in zip(marcas, precios):
            precio = comun.numero_finito(precio)
            if precio is None or precio <= 0:
                continue  # día sin dato
            momento = datetime.fromtimestamp(marca, timezone.utc) + timedelta(seconds=desfase)
            cierres[momento.date()] = precio
        return sorted(cierres.items()), str(meta.get("currency") or "")
    except (KeyError, IndexError, TypeError, ValueError, AttributeError,
            OverflowError, OSError):
        return [], ""


def linea(nombre, cierres, moneda, es_indice):
    """'🇪🇸 IBEX 35: 19.464 ↑ 1,70 % desde el lunes', o None si falta algo."""
    if len(cierres) < 2:
        return None
    (dia_antes, antes), (_, ahora) = cierres[-2:]
    cambio = (ahora / antes - 1) * 100
    if abs(cambio) > CAMBIO_MAXIMO:
        return None
    # Un índice se mide en puntos; el resto, en su moneda.
    unidad = "" if es_indice else f" {comun.escapar(SIMBOLOS.get(moneda, moneda))}".rstrip()
    decimales = 0 if ahora >= 1000 else 2
    redondo = round(cambio, 2)
    flecha = "🟢 ↑" if redondo > 0 else "🔴 ↓" if redondo < 0 else "⚪ ="
    return (
        f"{comun.escapar(nombre)}: <b>{comun.numero(ahora, decimales)}{unidad}</b> "
        f"{flecha} {comun.numero(abs(cambio), 2)} % "
        f"<i>desde el {comun.DIAS_SEMANA[dia_antes.weekday()]}</i>"
    )


def generar(ctx):
    lineas, avisos = [], []
    for simbolo, nombre in valores_validos(ctx.get("opciones")):
        datos, motivo = ctx["descargar_json"](
            URL.format(simbolo=urllib.parse.quote(simbolo, safe="")))
        if motivo:
            avisos.append(f"{nombre}: {motivo}")
            continue
        cierres, moneda = leer_cierres(datos)
        # Si la noche sale de madrugada, el bitcoin ya trae el día siguiente.
        cierres = [c for c in cierres if c[0] <= ctx["hoy"]]
        # Si la bolsa lleva días cerrada (festivos), el dato ya no es noticia.
        if cierres and (ctx["hoy"] - cierres[-1][0]).days > 3:
            continue
        texto = linea(nombre, cierres, moneda, simbolo.startswith("^"))
        if texto is None:
            avisos.append(f"{nombre}: sin datos suficientes")
            continue
        # En un festivo unas bolsas abren y otras no: se avisa en cada línea.
        if cierres[-1][0] != ctx["hoy"]:
            texto += f" <i>(cierre del {comun.DIAS_SEMANA[cierres[-1][0].weekday()]})</i>"
        lineas.append(texto)
    if not lineas:
        return {"texto": None, "avisos": avisos} if avisos else None
    lineas.append("<i>Informativo: no es una recomendación de inversión.</i>")
    return {"texto": "\n".join(lineas), "avisos": avisos}
