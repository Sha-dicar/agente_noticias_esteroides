"""Tu semana en noticias: resumen de los últimos 7 días (domingos por la noche).

No usa la red. Todo sale del historial local (`ctx["registro"]`), que guarda
cada noticia entregada con su categoría, su fuente y cuándo se vio. Sin
historial no hay nada que resumir y la sección no sale.
"""

import re
from collections import Counter
from datetime import datetime, timedelta, timezone

import fuentes
from secciones import comun


ID = "semana"
TITULO = "🗓️ Tu semana en noticias"
DESCRIPCION = "Domingo noche: categorías, fuentes y palabras de los últimos 7 días"
MOMENTOS = ("noche",)
ORDEN = 64
DIAS_SEMANA = (6,)

DIAS = 7
MAXIMO_CATEGORIAS = 6
MAXIMO_FUENTES = 5
MAXIMO_PALABRAS = 5
# Ancho de la barra más larga del reparto por categorías.
ANCHO_BARRA = 10
BLOQUE = "▇"
# Una palabra "sube" si esta semana sale al menos en 2 titulares más que la
# anterior: con 1 solo sería casualidad.
SUBIDA_MINIMA = 2

SIGNOS = " .,;:!?¡¿\"'«»()[]{}“”‘’…|-—–/"


def entradas_del_registro(registro):
    """Devuelve las entradas (diccionarios) del historial, o [] si no vale."""
    if not isinstance(registro, dict) or not isinstance(registro.get("noticias"), list):
        return []
    return [e for e in registro["noticias"] if isinstance(e, dict)]


def fecha_visto(entrada):
    """Convierte el campo 'visto' (ISO UTC) en datetime con zona, o None."""
    try:
        visto = datetime.fromisoformat(str(entrada.get("visto")))
        if visto.tzinfo is None:
            visto = visto.replace(tzinfo=timezone.utc)
        return visto.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        # Fecha ilegible o fuera de rango (historial dañado): se ignora.
        return None


def texto(valor, por_defecto=""):
    """Texto limpio o `por_defecto` si el valor no es un texto con contenido."""
    if isinstance(valor, str) and valor.strip():
        return " ".join(valor.split())
    return por_defecto


def quitar_medio(titular, fuente):
    """Quita del final del titular el nombre de su fuente ("... | Marca")."""
    if fuente:
        final = r"\s*[|\-–—:·]\s*" + re.escape(fuente) + r"\s*$"
        titular = re.sub(final, "", titular, flags=re.IGNORECASE)
    return titular


def nombres_de_categorias(radar):
    """{id: título} de las categorías del radar ("futbol" → "Fútbol").

    El historial solo guarda el identificador de la categoría; si el radar de
    hoy la trae, enseñamos su título, que se lee mejor.
    """
    nombres = {}
    if isinstance(radar, dict) and isinstance(radar.get("categorias"), list):
        for categoria in radar["categorias"]:
            if isinstance(categoria, dict):
                ident, titulo = categoria.get("id"), categoria.get("titulo")
                if isinstance(ident, str) and isinstance(titulo, str) and titulo.strip():
                    nombres[ident] = " ".join(titulo.split())
    return nombres


def separar_semanas(entradas, ahora):
    """Divide el historial en (esta semana, semana anterior), con su fecha."""
    inicio = ahora - timedelta(days=DIAS)
    inicio_anterior = inicio - timedelta(days=DIAS)
    esta, anterior = [], []
    for entrada in entradas:
        visto = fecha_visto(entrada)
        if visto is None or visto > ahora:
            continue
        if visto >= inicio:
            esta.append((entrada, visto))
        elif visto >= inicio_anterior:
            anterior.append((entrada, visto))
    return esta, anterior


def barras_por_categoria(esta, nombres):
    """Líneas '▇▇▇▇▇ 23 Fútbol' con las categorías de más a menos noticias."""
    contador = Counter()
    for entrada, _ in esta:
        categoria = texto(entrada.get("categoria"), "sin categoría")
        contador[nombres.get(categoria, categoria)] += 1
    ordenadas = sorted(contador.items(), key=lambda p: (-p[1], p[0]))
    maximo = ordenadas[0][1]
    lineas = []
    for categoria, veces in ordenadas[:MAXIMO_CATEGORIAS]:
        # Proporcional a la mayor, pero al menos un bloque para que se vea.
        bloques = max(1, round(veces / maximo * ANCHO_BARRA))
        lineas.append(f"{BLOQUE * bloques} {veces} {comun.escapar(categoria)}")
    resto = sum(v for _, v in ordenadas[MAXIMO_CATEGORIAS:])
    if resto:
        lineas.append(f"… y {resto} en otras categorías")
    return lineas


def linea_fuentes(esta):
    """'Xataka 12 · Marca 9 · …' con las fuentes que más noticias entregaron."""
    contador = Counter(texto(e.get("fuente")) for e, _ in esta if texto(e.get("fuente")))
    if not contador:
        return None
    mejores = sorted(contador.items(), key=lambda p: (-p[1], p[0]))[:MAXIMO_FUENTES]
    return "📣 " + " · ".join(f"{comun.escapar(f)} {v}" for f, v in mejores)


def contar_palabras(pares):
    """Cuenta en cuántos titulares sale cada palabra distintiva.

    Devuelve (contador, formas); `formas` guarda cómo se escribía la palabra
    en los titulares para mostrar "Mbappé" en vez de "mbappe".
    """
    contador = Counter()
    formas = {}
    for entrada, _ in pares:
        titular = quitar_medio(texto(entrada.get("titulo")), texto(entrada.get("fuente")))
        claves = fuentes.palabras_clave(titular)
        contador.update(claves)
        # Se corta también por guiones y barras ("Bolonia-Real" son dos).
        for trozo in re.split(r"[\s\-–—/]+", titular):
            limpio = trozo.strip(SIGNOS)
            suelta = fuentes.palabras_clave(limpio)
            if len(suelta) == 1 and next(iter(suelta)) in claves:
                formas.setdefault(next(iter(suelta)), Counter())[limpio] += 1
    return contador, formas


def linea_palabras(esta, anterior):
    """Las palabras que más suben frente a la semana anterior, o None."""
    # No quitamos todas las palabras de los nombres de las fuentes: con fuentes
    # como "Marca Real Madrid", "Madrid" no podría subir nunca. Solo se quita
    # el "... | Medio" del final del titular (ver quitar_medio).
    actual, formas = contar_palabras(esta)
    previa, _ = contar_palabras(anterior)
    subidas = [(clave, veces - previa[clave]) for clave, veces in actual.items()
               if veces - previa[clave] >= SUBIDA_MINIMA]
    if not subidas:
        return None
    subidas.sort(key=lambda p: (-p[1], p[0]))
    trozos = []
    for clave, subida in subidas[:MAXIMO_PALABRAS]:
        forma = clave
        if formas.get(clave):
            forma = sorted(formas[clave].items(), key=lambda p: (-p[1], p[0]))[0][0]
        trozos.append(f"{comun.escapar(forma)} (+{subida})")
    return "📈 Suben: " + " · ".join(trozos)


def linea_dia_fuerte(esta, zona):
    """'📅 Día con más noticias: martes 15 de diciembre (34)'."""
    # El día se cuenta en hora local (la de ctx["ahora"]), no en UTC.
    try:
        por_dia = Counter(visto.astimezone(zona).date() for _, visto in esta)
    except (OverflowError, OSError, ValueError):
        return None
    dia, veces = sorted(por_dia.items(), key=lambda p: (-p[1], p[0]))[0]
    return f"📅 Día con más noticias: {comun.fecha_legible(dia)} ({veces})"


def generar(ctx):
    """Resumen de la semana desde el historial, o None si no hay datos."""
    entradas = entradas_del_registro(ctx.get("registro"))
    if not entradas:
        return None
    ahora_local = ctx.get("ahora")
    if not isinstance(ahora_local, datetime):
        ahora_local = datetime.now()
    # Si ctx["ahora"] trae zona la usamos; si no, la del sistema (None).
    zona = ahora_local.tzinfo
    try:
        ahora = ahora_local.astimezone(timezone.utc)
        esta, anterior = separar_semanas(entradas, ahora)
    except (OverflowError, OSError, ValueError):
        return None  # una hora absurda en ctx["ahora"]
    if not esta:
        return None

    plural = "noticia entregada" if len(esta) == 1 else "noticias entregadas"
    lineas = [f"📬 <b>{len(esta)}</b> {plural} en 7 días "
              f"(la semana anterior: {len(anterior)})"]
    lineas += barras_por_categoria(esta, nombres_de_categorias(ctx.get("radar")))
    for extra in (linea_fuentes(esta), linea_palabras(esta, anterior),
                  linea_dia_fuerte(esta, zona)):
        if extra:
            lineas.append(extra)
    return {"texto": "\n".join(lineas), "avisos": []}
