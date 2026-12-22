"""Clasificación de LaLiga y de la Premier League (los lunes por la mañana).

Fuente: la clasificación pública de ESPN (JSON, sin clave). Ojo: la URL que
funciona es la de `apis/v2` (la de `apis/site/v2/.../standings` devuelve un
objeto casi vacío). No es una API oficial: si falla, solo hay avisos.

Para que quepa en pocas líneas se muestran los 5 primeros, el Real Madrid (y
los equipos de config.json → secciones → clasificacion → "equipos") si no
están arriba, y los 3 últimos, en una tabla alineada dentro de <pre>.
"""

import seguidos as modulo_seguidos
from secciones import comun


ID = "clasificacion"
TITULO = "🏆 Clasificación"
DESCRIPCION = "Clasificación de LaLiga y Premier (top 5, Real Madrid y descenso)"
MOMENTOS = ("manana",)
DIAS_SEMANA = (0,)  # lunes, después de la jornada del fin de semana
ORDEN = 26

# (nombre que se muestra, código de la liga en ESPN).
LIGAS = (
    ("LaLiga", "esp.1"),
    ("Premier League", "eng.1"),
)

URL = "https://site.api.espn.com/apis/v2/sports/soccer/{liga}/standings?lang=es&region=es"

EQUIPOS_FIJOS = ("Real Madrid",)
ARRIBA = 5
ABAJO = 3
ANCHO_NOMBRE = 14


def _estadistica(entrada, nombre):
    """Valor de una estadística de ESPN por su nombre ("points", "rank"...)."""
    estadisticas = entrada.get("stats")
    for dato in estadisticas if isinstance(estadisticas, list) else []:
        if isinstance(dato, dict) and dato.get("name") == nombre:
            valor = dato.get("value")
            if valor is None:
                valor = dato.get("displayValue")
            try:
                return int(float(valor))
            # OverflowError: un "Infinity" en el JSON no se puede pasar a entero.
            except (TypeError, ValueError, OverflowError):
                return None
    return None


def extraer_tabla(datos):
    """Lista de equipos ordenada por posición: posicion, nombre, pts, pj, dg.

    ESPN mete la tabla en children[0].standings.entries. Las filas raras se
    descartan para que una respuesta extraña no rompa la sección.
    """
    try:
        entradas = datos["children"][0]["standings"]["entries"]
    except (KeyError, IndexError, TypeError):
        return []
    if not isinstance(entradas, list):
        return []
    tabla = []
    for entrada in entradas:
        if not isinstance(entrada, dict) or not isinstance(entrada.get("team"), dict):
            continue
        equipo = entrada["team"]
        fila = {
            "posicion": _estadistica(entrada, "rank"),
            "nombre": str(equipo.get("shortDisplayName") or equipo.get("displayName") or "?"),
            "completo": str(equipo.get("displayName") or ""),
            "pts": _estadistica(entrada, "points"),
            "pj": _estadistica(entrada, "gamesPlayed"),
            "dg": _estadistica(entrada, "pointDifferential"),
        }
        if fila["posicion"] is None or fila["pts"] is None:
            continue
        tabla.append(fila)
    tabla.sort(key=lambda f: f["posicion"])
    return tabla


def es_destacado(fila, equipos):
    """True si el equipo está en la lista de destacados (sin tildes ni mayúsculas)."""
    nombres = {
        modulo_seguidos.normalizar(fila["nombre"]),
        modulo_seguidos.normalizar(fila["completo"]),
    }
    return any(modulo_seguidos.normalizar(e) in nombres for e in equipos)


def filas_resumidas(tabla, equipos):
    """Top 5 + destacados del medio + 3 últimos. None marca un hueco ("…")."""
    if len(tabla) <= ARRIBA + ABAJO:
        return list(tabla)
    elegidas = []
    for indice, fila in enumerate(tabla):
        arriba = indice < ARRIBA
        abajo = indice >= len(tabla) - ABAJO
        if arriba or abajo or es_destacado(fila, equipos):
            elegidas.append((indice, fila))
    filas = []
    anterior = -1
    for indice, fila in elegidas:
        if indice != anterior + 1:
            filas.append(None)
        filas.append(fila)
        anterior = indice
    return filas


def _numero(valor, con_signo=False):
    if valor is None:
        return "?"
    return f"{valor:+d}" if con_signo else str(valor)


def tabla_pre(filas, equipos):
    """Tabla en <pre>: '#  Equipo  Pts PJ DG'. ⭐ al final para no desalinear."""
    lineas = [f"{'#':>2} {'Equipo':<{ANCHO_NOMBRE}} {'Pts':>3} {'PJ':>2} {'DG':>4}"]
    for fila in filas:
        if fila is None:
            lineas.append(" …")
            continue
        nombre = fila["nombre"][:ANCHO_NOMBRE]
        linea = (
            f"{fila['posicion']:>2} {nombre:<{ANCHO_NOMBRE}} "
            f"{_numero(fila['pts']):>3} {_numero(fila['pj']):>2} "
            f"{_numero(fila['dg'], con_signo=True):>4}"
        )
        if es_destacado(fila, equipos):
            linea += " ⭐"
        lineas.append(linea)
    # Se escapa el texto completo: los nombres vienen de fuera.
    return "<pre>" + comun.escapar("\n".join(lineas)) + "</pre>"


def generar(ctx):
    """Clasificación resumida de cada liga; None si no hay ninguna tabla."""
    opciones = ctx.get("opciones") if isinstance(ctx.get("opciones"), dict) else {}
    extra = opciones.get("equipos") or []
    if isinstance(extra, str):
        extra = [extra]  # "equipos": "Betis" también vale (un solo equipo)
    extra = [e for e in extra if isinstance(e, str)] if isinstance(extra, list) else []
    equipos = list(EQUIPOS_FIJOS) + extra
    bloques = []
    avisos = []
    for nombre, liga in LIGAS:
        datos, motivo = ctx["descargar_json"](URL.format(liga=liga))
        if motivo:
            avisos.append(f"{nombre}: {motivo}")
            continue
        tabla = extraer_tabla(datos)
        if not tabla:
            avisos.append(f"{nombre}: la clasificación llegó vacía o con otro formato")
            continue
        filas = filas_resumidas(tabla, equipos)
        bloques.append(f"<b>{comun.escapar(nombre)}</b>\n" + tabla_pre(filas, equipos))
    if not bloques:
        return {"texto": None, "avisos": avisos}
    return {"texto": "\n".join(bloques), "avisos": avisos}
