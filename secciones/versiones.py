"""Versiones y soporte: última versión de Python, Node.js, Android… y avisos.

Fuente: la API pública de endoflife.date (https://endoflife.date/docs/api),
gratuita y sin clave. Para cada producto devuelve sus "ciclos" (ramas de
versiones: 3.12, 3.13…) con la fecha de salida, la última versión publicada
("latest") y la fecha de fin de soporte ("eol", end of life), que puede ser
una fecha o true/false.

Para alguien que aprende Python es útil saber dos cosas:
- cuál es la última versión (la que conviene instalar en proyectos nuevos);
- cuándo deja de recibir parches de seguridad una versión, para no quedarse
  en una que ya no se arregla. Se avisa de las que acaban en los próximos
  90 días.
Además, para Python se indica hasta cuándo tiene soporte la versión con la
que se está ejecutando este programa (la del entorno .venv).

Opciones en config.json → secciones → versiones (opcional):
    {"productos": ["python", "nodejs", "android"]}
Los nombres son los de endoflife.date (por ejemplo "windows", "ubuntu").
"""

import re
import sys
from datetime import date, datetime

import telegram_texto
from secciones import comun


ID = "versiones"
TITULO = "🧩 Versiones y soporte"
DESCRIPCION = "Última versión de Python, Node.js, Android… y fines de soporte cercanos (endoflife.date)"
MOMENTOS = ("manana",)
DIAS_SEMANA = (2,)
ORDEN = 76

URL = "https://endoflife.date/api/{producto}.json"
URL_PAGINA = "https://endoflife.date/{producto}"

PRODUCTOS_POR_DEFECTO = ["python", "nodejs", "android"]
MAXIMO_PRODUCTOS = 5
DIAS_AVISO = 90
MAXIMO_AVISOS_POR_PRODUCTO = 2
# Tamaño visible máximo del texto: con 5 productos llenos de avisos se
# pasaría de lo razonable para un mensaje; el producto que no quepa se omite
# con un aviso.
MAXIMO_VISIBLE = 1000

# Nombres bonitos de los productos más habituales; el resto se capitaliza.
NOMBRES = {
    "python": "Python",
    "nodejs": "Node.js",
    "android": "Android",
    "windows": "Windows",
    "ios": "iOS",
    "macos": "macOS",
    "ubuntu": "Ubuntu",
    "django": "Django",
    "postgresql": "PostgreSQL",
    "java": "Java",
    "php": "PHP",
}

# Un nombre de producto de endoflife.date solo lleva minúsculas, números,
# puntos, guiones y guiones bajos. Así evitamos meter cosas raras en la URL.
PATRON_PRODUCTO = re.compile(r"^[a-z0-9][a-z0-9._-]{0,40}$")


def como_dict(valor):
    """El valor si es un diccionario; si no, uno vacío (datos mal formados)."""
    return valor if isinstance(valor, dict) else {}


def como_lista(valor):
    """El valor si es una lista; si no, una vacía (datos mal formados)."""
    return valor if isinstance(valor, list) else []


def dia_de_hoy(ctx):
    """La fecha de hoy del contexto (si falta o es rara, la del sistema)."""
    hoy = ctx.get("hoy")
    if isinstance(hoy, datetime):
        return hoy.date()
    if isinstance(hoy, date):
        return hoy
    return datetime.now().date()


def fecha_o_none(valor):
    """'2026-10-01' → date; cualquier otra cosa (true, None, '¿?') → None."""
    if not isinstance(valor, str):
        return None
    try:
        return date.fromisoformat(valor.strip()[:10])
    except ValueError:
        return None


def texto(valor):
    """Texto limpio si es cadena o número; "" en otro caso."""
    if isinstance(valor, bool) or valor is None:
        return ""
    if isinstance(valor, (int, float, str)):
        return " ".join(str(valor).split())
    return ""


def fecha_corta(dia, hoy):
    """'8 de diciembre' (o '8 de diciembre de 2028' si no es de este año)."""
    corta = f"{dia.day} de {comun.MESES[dia.month - 1]}"
    return corta if dia.year == hoy.year else f"{corta} de {dia.year}"


def productos_pedidos(opciones):
    """Lista de productos válidos de las opciones. Devuelve (lista, avisos)."""
    pedidos = como_dict(opciones).get("productos")
    if pedidos is None:
        return list(PRODUCTOS_POR_DEFECTO), []
    if not isinstance(pedidos, list):
        return list(PRODUCTOS_POR_DEFECTO), ["'productos' debe ser una lista; uso los de por defecto"]
    validos, avisos = [], []
    for producto in pedidos:
        nombre = producto.strip().lower() if isinstance(producto, str) else None
        if not nombre or not PATRON_PRODUCTO.match(nombre):
            avisos.append(f"producto no válido ignorado: {comun.recortar(repr(producto), 40)}")
            continue
        if nombre not in validos:
            validos.append(nombre)
    if len(validos) > MAXIMO_PRODUCTOS:
        avisos.append(f"solo se muestran los {MAXIMO_PRODUCTOS} primeros productos")
        validos = validos[:MAXIMO_PRODUCTOS]
    if not validos:
        return list(PRODUCTOS_POR_DEFECTO), avisos + ["sin productos válidos; uso los de por defecto"]
    return validos, avisos


def leer_ciclos(datos, hoy):
    """Ciclos ya publicados (fecha de salida <= hoy), del más nuevo al más viejo.

    Cada ciclo: {"ciclo", "ultima", "fecha_ultima", "salida", "fin", "lts", "nombre_clave"}.
    """
    ciclos = []
    for elemento in como_lista(datos):
        elemento = como_dict(elemento)
        ciclo = texto(elemento.get("cycle"))
        salida = fecha_o_none(elemento.get("releaseDate"))
        if not ciclo or salida is None or salida > hoy:
            continue
        lts = elemento.get("lts")
        # "lts" puede ser true/false o la fecha en que la rama pasó a ser LTS.
        if isinstance(lts, str):
            fecha_lts = fecha_o_none(lts)
            es_lts = fecha_lts is not None and fecha_lts <= hoy
        else:
            es_lts = lts is True
        ciclos.append({
            "ciclo": ciclo,
            "ultima": texto(elemento.get("latest")),
            "fecha_ultima": fecha_o_none(elemento.get("latestReleaseDate")),
            "salida": salida,
            "fin": fecha_o_none(elemento.get("eol")),
            "sin_soporte": elemento.get("eol") is True,
            "sin_fecha_fin": elemento.get("eol") is False,
            "lts": es_lts,
            "nombre_clave": texto(elemento.get("codename")),
        })
    ciclos.sort(key=lambda c: c["salida"], reverse=True)
    return ciclos


def con_soporte(ciclo, hoy):
    """True si la rama sigue teniendo soporte hoy."""
    if ciclo["sin_soporte"]:
        return False
    return ciclo["fin"] is None or ciclo["fin"] >= hoy


def nombre_version(ciclo):
    """'3.15.3', o '17 «Cinnamon Bun»' si no hay número de versión exacto."""
    if ciclo["ultima"]:
        return ciclo["ultima"]
    if ciclo["nombre_clave"]:
        return f"{ciclo['ciclo']} «{ciclo['nombre_clave']}»"
    return ciclo["ciclo"]


def bloque_producto(producto, ciclos, hoy, version_local=None):
    """Líneas de un producto: última versión, LTS, la de este equipo y avisos."""
    nombre = NOMBRES.get(producto, producto.capitalize())
    reciente = ciclos[0]
    cabecera = comun.enlace(URL_PAGINA.format(producto=producto), nombre)
    linea = f"• <b>{cabecera}</b>: última <code>{comun.escapar(comun.recortar(nombre_version(reciente), 40))}</code>"
    if reciente["fecha_ultima"] and reciente["fecha_ultima"] <= hoy:
        linea += f" <i>({fecha_corta(reciente['fecha_ultima'], hoy)})</i>"

    # Node.js recomienda las versiones LTS (soporte largo) para el día a día.
    # Si la más reciente ya es LTS se dice en la misma línea; si no, aparte.
    lts = next((c for c in ciclos if c["lts"] and con_soporte(c, hoy)), None)
    if lts is reciente:
        linea += " · LTS"
    lineas = [linea]
    if lts and lts is not reciente:
        lineas.append(f"   LTS recomendada: <code>{comun.escapar(comun.recortar(nombre_version(lts), 40))}</code>")

    if version_local:
        propia = next((c for c in ciclos if c["ciclo"] == version_local), None)
        # "eol" puede ser true (ya sin soporte, sin fecha) o false (con
        # soporte y sin fecha de fin anunciada): también se explica.
        if propia and propia["sin_soporte"]:
            lineas.append(f"   ⚠️ La de este proyecto ({comun.escapar(version_local)}) ya no tiene soporte")
        elif propia and propia["sin_fecha_fin"]:
            lineas.append(
                f"   La de este proyecto ({comun.escapar(version_local)}): con soporte, "
                f"sin fecha de fin anunciada"
            )
        elif propia and propia["fin"]:
            if propia["fin"] >= hoy:
                lineas.append(
                    f"   La de este proyecto ({comun.escapar(version_local)}): parches "
                    f"de seguridad hasta el {fecha_corta(propia['fin'], hoy)}"
                )
            else:
                lineas.append(
                    f"   ⚠️ La de este proyecto ({comun.escapar(version_local)}) ya no tiene "
                    f"soporte desde el {fecha_corta(propia['fin'], hoy)}"
                )

    proximos = [
        c for c in ciclos
        if c["fin"] is not None and 0 <= (c["fin"] - hoy).days <= DIAS_AVISO
    ]
    proximos.sort(key=lambda c: c["fin"])
    for ciclo in proximos[:MAXIMO_AVISOS_POR_PRODUCTO]:
        dias = (ciclo["fin"] - hoy).days
        cuando = "hoy" if dias == 0 else f"en {dias} día{'s' if dias != 1 else ''}"
        lineas.append(
            f"   ⚠️ {comun.escapar(nombre)} {comun.escapar(comun.recortar(ciclo['ciclo'], 20))} "
            f"pierde el soporte {cuando} ({fecha_corta(ciclo['fin'], hoy)})"
        )
    return "\n".join(lineas), bool(proximos)


def generar(ctx):
    """Versiones de los productos pedidos; avisos si alguno falla."""
    hoy = dia_de_hoy(ctx)
    productos, avisos = productos_pedidos(ctx.get("opciones"))
    version_python = f"{sys.version_info.major}.{sys.version_info.minor}"
    bloques = []
    usado = 0
    hay_fines = False
    for producto in productos:
        datos, motivo = ctx["descargar_json"](URL.format(producto=producto))
        if motivo:
            avisos.append(f"{producto}: {motivo}")
            continue
        ciclos = leer_ciclos(datos, hoy)
        if not ciclos:
            avisos.append(f"{producto}: sin versiones reconocibles en la respuesta")
            continue
        local = version_python if producto == "python" else None
        bloque, con_fines = bloque_producto(producto, ciclos, hoy, local)
        if bloques and usado + telegram_texto.longitud_visible_html(bloque) > MAXIMO_VISIBLE:
            avisos.append(f"{producto}: no cabe en el mensaje; se omite")
            continue
        usado += telegram_texto.longitud_visible_html(bloque) + 1
        bloques.append(bloque)
        hay_fines = hay_fines or con_fines
    if not bloques:
        return {"texto": None, "avisos": avisos}
    if not hay_fines:
        bloques.append(f"✅ <i>Ningún fin de soporte en los próximos {DIAS_AVISO} días</i>")
    cabecera = "<i>Instala la última versión en proyectos nuevos; evita las que se quedan sin parches.</i>"
    return {"texto": cabecera + "\n" + "\n".join(bloques), "avisos": avisos}
