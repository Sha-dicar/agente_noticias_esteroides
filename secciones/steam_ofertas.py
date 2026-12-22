"""Ofertas destacadas de Steam para el fin de semana.

Fuente: el escaparate público de la tienda de Steam
(https://store.steampowered.com/api/featuredcategories), gratuito y sin clave.
No es una API documentada oficialmente: si cambia o falla, la sección devuelve
un aviso y el boletín sigue adelante.

Con cc=es los precios vienen en euros, pero en céntimos (3899 = 38,99 €).
Se muestran los juegos de la categoría "specials" (ofertas) en el orden en que
los destaca Steam, como mucho 5, con el precio final, el original tachado, el
porcentaje de descuento y hasta cuándo dura la oferta.

Sale los viernes y sábados por la tarde, que es cuando más apetece mirar
juegos para el fin de semana.
"""

import math
from datetime import date, datetime

from secciones import comun


ID = "steam_ofertas"
TITULO = "🎮 Ofertas de Steam"
DESCRIPCION = "Juegos rebajados destacados en la tienda de Steam (viernes y sábado)"
MOMENTOS = ("tarde",)
DIAS_SEMANA = (4, 5)
ORDEN = 81

URL = "https://store.steampowered.com/api/featuredcategories?cc=es&l=spanish"
URL_JUEGO = "https://store.steampowered.com/app/{id}/"
MAXIMO = 5
PRECIO_MAXIMO = 10_000_000  # en céntimos (100.000 €)


def como_dict(valor):
    """El valor si es un diccionario; si no, uno vacío (datos mal formados)."""
    return valor if isinstance(valor, dict) else {}


def dia_de_hoy(ctx):
    """La fecha de hoy del contexto (si falta o es rara, la del sistema)."""
    hoy = ctx.get("hoy")
    if isinstance(hoy, datetime):
        return hoy.date()
    if isinstance(hoy, date):
        return hoy
    return datetime.now().date()


def como_lista(valor):
    """El valor si es una lista; si no, una vacía (datos mal formados)."""
    return valor if isinstance(valor, list) else []


def entero_o_none(valor):
    """Convierte a entero o devuelve None (descarta NaN, infinito y booleanos)."""
    if isinstance(valor, bool):
        return None
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(numero):
        return None
    return int(numero)


def euros(centimos):
    """3899 → '38,99 €'; 0 → 'gratis'."""
    if centimos == 0:
        return "gratis"
    return f"{comun.numero(centimos / 100, 2)} €"


def fecha_fin(segundos):
    """Fecha local en la que acaba la oferta ('domingo 3 de enero') o None.

    Steam da un "timestamp" Unix en segundos. Una fecha absurda (negativa o
    gigantesca) no debe romper la sección: se ignora.
    """
    if segundos is None or segundos <= 0:
        return None
    try:
        return datetime.fromtimestamp(segundos).date()
    except (OverflowError, OSError, ValueError):
        return None


def leer_oferta(elemento):
    """Convierte un juego del JSON de Steam en un diccionario sencillo, o None.

    Solo valen los que tienen nombre, identificador y un descuento real
    (precio final menor que el original).
    """
    elemento = como_dict(elemento)
    nombre = elemento.get("name")
    identificador = entero_o_none(elemento.get("id"))
    descuento = entero_o_none(elemento.get("discount_percent"))
    final = entero_o_none(elemento.get("final_price"))
    original = entero_o_none(elemento.get("original_price"))
    if not isinstance(nombre, str) or not nombre.strip() or identificador is None:
        return None
    if descuento is None or not 0 < descuento <= 100:
        return None
    if final is None or original is None or final < 0 or original <= final:
        return None
    if original > PRECIO_MAXIMO:
        # Más de 100.000 €: dato absurdo, mejor no mostrarlo.
        return None
    moneda = elemento.get("currency")
    if moneda not in (None, "EUR"):
        # Si Steam no respeta cc=es y devuelve otra moneda, no la mostramos
        # como si fueran euros.
        return None
    return {
        "id": identificador,
        "nombre": " ".join(nombre.split()),
        "descuento": descuento,
        "final": final,
        "original": original,
        "fin": fecha_fin(entero_o_none(elemento.get("discount_expiration"))),
    }


def ofertas(datos, maximo=MAXIMO):
    """Lista de ofertas válidas sin repetir, en el orden de Steam."""
    elegidas = []
    vistos = set()
    for elemento in como_lista(como_dict(como_dict(datos).get("specials")).get("items")):
        oferta = leer_oferta(elemento)
        if oferta is None or oferta["id"] in vistos:
            continue
        vistos.add(oferta["id"])
        elegidas.append(oferta)
        if len(elegidas) >= maximo:
            break
    return elegidas


def linea_oferta(oferta, hoy):
    """'• Cyberpunk 2077 — 17,99 € (59,99 €) -70 % · hasta el 5 ene'."""
    enlace = comun.enlace(URL_JUEGO.format(id=oferta["id"]), comun.recortar(oferta["nombre"], 60))
    linea = (
        f"• <b>{enlace}</b> — {euros(oferta['final'])} "
        f"<s>{euros(oferta['original'])}</s> <b>-{oferta['descuento']} %</b>"
    )
    fin = oferta["fin"]
    if fin is not None and fin >= hoy:
        linea += f" · <i>hasta el {fin.day} de {comun.MESES[fin.month - 1]}</i>"
    return linea


def generar(ctx):
    """Hasta 5 ofertas destacadas de Steam; None si hoy no hay ninguna."""
    hoy = dia_de_hoy(ctx)
    datos, motivo = ctx["descargar_json"](URL)
    if motivo:
        return {"texto": None, "avisos": [f"Steam: {motivo}"]}
    if not isinstance(datos, dict):
        return {"texto": None, "avisos": ["Steam: respuesta con formato inesperado"]}
    lista = ofertas(datos)
    if not lista:
        return None
    cabecera = "<i>Rebajas destacadas en la tienda de Steam (precios en España)</i>"
    lineas = [linea_oferta(o, hoy) for o in lista]
    return {"texto": cabecera + "\n" + "\n".join(lineas), "avisos": []}
