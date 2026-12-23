"""Precio de la luz (PVPC) de hoy o de mañana.

Fuente: API pública de Red Eléctrica (https://apidatos.ree.es), gratuita y sin
clave. Por la mañana se muestran los precios de HOY; por la noche, los de
MAÑANA, que REE publica hacia las 20:30 (si aún no están, solo hay un aviso).

La API devuelve el precio en €/MWh; aquí se pasa a €/kWh (dividiendo entre
1000), que es la unidad que aparece en la factura y la que entiende todo el
mundo.
"""

import math
from datetime import timedelta

from secciones import comun


ID = "luz"
TITULO = "💡 Precio de la luz"
DESCRIPCION = "PVPC de hoy (mañana) o de mañana (noche) con la API de Red Eléctrica"
MOMENTOS = ("manana", "noche")
ORDEN = 15

URL = (
    "https://apidatos.ree.es/es/datos/mercados/precios-mercados-tiempo-real"
    "?start_date={dia}T00:00&end_date={dia}T23:59&time_trunc=hour"
)

# Horas "de día" para el consejo alternativo: mucha gente no quiere poner la
# lavadora de madrugada, así que también se sugiere la hora más barata de día.
PRIMERA_HORA_DE_DIA = 8
ULTIMA_HORA_DE_DIA = 22


def construir_url(dia):
    """URL de REE con los precios horarios de un día completo."""
    return URL.format(dia=dia.isoformat())


def precios_pvpc(datos, dia):
    """Saca de la respuesta de REE la lista [(hora, €/kWh), ...] del PVPC.

    La respuesta trae varias series en "included" (PVPC y precio spot); nos
    quedamos con la del PVPC y solo con las horas del día pedido. Cualquier
    dato raro se salta en lugar de romper la sección.
    """
    if not isinstance(datos, dict):
        return []
    serie = None
    series = datos.get("included")
    for elemento in series if isinstance(series, list) else []:
        if isinstance(elemento, dict) and elemento.get("type") == "PVPC":
            serie = elemento
            break
    if serie is None:
        return []
    atributos = serie.get("attributes")
    valores = atributos.get("values") if isinstance(atributos, dict) else None
    if not isinstance(valores, list):
        return []
    prefijo = dia.isoformat()
    precios = []
    for valor in valores:
        if not isinstance(valor, dict):
            continue
        momento = str(valor.get("datetime") or "")
        # Formato real: "2026-12-21T03:00:00.000+01:00".
        if not momento.startswith(prefijo) or len(momento) < 13:
            continue
        try:
            hora = int(momento[11:13])
            precio = float(valor["value"]) / 1000
        except (KeyError, TypeError, ValueError):
            continue
        # Un precio "NaN" o infinito (JSON raro) estropearía la media.
        if not math.isfinite(precio) or not 0 <= hora <= 23:
            continue
        precios.append((hora, precio))
    return precios


def formato_precio(precio):
    """0.14079 → '0,141' (tres decimales, como en la factura)."""
    return comun.numero(precio, 3)


def lista_horas(precios):
    """'3:00 (0,141), 2:00 (0,143)'."""
    return ", ".join(f"{hora}:00 ({formato_precio(precio)})" for hora, precio in precios)


def consejo(precios):
    """Consejo práctico con la hora más barata (y la más barata de día)."""
    hora_barata = min(precios, key=lambda p: p[1])[0]
    texto = f"💡 Pon la lavadora a las {hora_barata}:00"
    if not PRIMERA_HORA_DE_DIA <= hora_barata <= ULTIMA_HORA_DE_DIA:
        de_dia = [
            p for p in precios
            if PRIMERA_HORA_DE_DIA <= p[0] <= ULTIMA_HORA_DE_DIA
        ]
        if de_dia:
            hora_dia = min(de_dia, key=lambda p: p[1])[0]
            texto += f" (o a las {hora_dia}:00 si la quieres de día)"
    return texto + "."


def generar(ctx):
    """Media, horas más baratas y más caras del PVPC del día que toca."""
    es_noche = ctx["momento"] == "noche"
    dia = ctx["hoy"] + timedelta(days=1 if es_noche else 0)
    datos, motivo = ctx["descargar_json"](construir_url(dia))
    if motivo:
        if es_noche:
            # Por la noche lo normal de un fallo es que REE aún no haya
            # publicado los precios de mañana (responde con un error 502).
            return {"texto": None, "avisos": [
                f"precios de mañana aún no disponibles ({motivo})"
            ]}
        return {"texto": None, "avisos": [motivo]}

    precios = precios_pvpc(datos, dia)
    # Un día normal tiene 24 horas (23 o 25 en los cambios de hora); con
    # menos de 20 los datos están incompletos y la media engañaría.
    if len(precios) < 20:
        return {"texto": None, "avisos": [
            f"datos del PVPC incompletos ({len(precios)} horas)"
        ]}

    media = sum(p[1] for p in precios) / len(precios)
    por_precio = sorted(precios, key=lambda p: p[1])
    baratas = por_precio[:3]
    caras = list(reversed(por_precio[-2:]))

    cuando = "Mañana" if es_noche else "Hoy"
    lineas = [
        f"<i>{cuando}, {comun.fecha_legible(dia)} · €/kWh</i>",
        f"Media del día: <b>{formato_precio(media)} €/kWh</b>",
        f"🟢 Más baratas: {lista_horas(baratas)}",
        f"🔴 Más caras: {lista_horas(caras)}",
        consejo(precios),
    ]
    return {"texto": "\n".join(lineas), "avisos": []}
