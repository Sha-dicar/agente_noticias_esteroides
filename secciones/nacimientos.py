"""Hoy cumplirían años: tres personas famosas que nacieron un día como hoy.

Fuente: la API "En este día" de la Wikipedia en español (gratuita y sin clave):
https://es.wikipedia.org/api/rest_v1/feed/onthisday/births/MM/DD

Cada nacimiento trae el año, un texto corto ("Ralph Fiennes, actor británico.")
y la página de la persona con su descripción corta ("actor, director y
productor británico"). Con esa descripción clasificamos a cada persona en
deporte, ciencia, tecnología o cultura buscando palabras como "futbolista",
"física" o "pintor". Se eligen hasta 3 de categorías distintas (fijas para todo
el día con `comun.aleatorio_del_dia`) y, dentro de cada categoría, se prefieren
las que tienen foto y un resumen largo: es una pista sencilla de que son más
conocidas.
"""

import re
import unicodedata
import urllib.parse
from datetime import date

from secciones import comun


ID = "nacimientos"
TITULO = "🎂 Hoy cumplirían años"
DESCRIPCION = "Tres famosos (deporte, ciencia, tecnología, cultura) nacidos tal día"
MOMENTOS = ("tarde",)
ORDEN = 58

URL = "https://es.wikipedia.org/api/rest_v1/feed/onthisday/births/{mes:02d}/{dia:02d}"
CANTIDAD = 3
# Entre cuántas "mejores" de cada categoría se sortea la elegida.
FINALISTAS = 5
MAXIMO_DESCRIPCION = 90
# Por encima de esta edad damos por hecho que ya no vive.
EDAD_MAXIMA_VIVO = 110

# Palabras (sin tildes, en minúsculas) que delatan cada categoría. Se miran en
# este orden: la más específica primero ("ingeniero" es tecnología aunque la
# descripción diga también "escritor").
CATEGORIAS = [
    ("tecnologia", "💻", (
        "informatic", "programador", "ingenier", "inventor", "computacion",
        "videojuego", "software", "internet", "tecnolog", "astronauta",
        "criptograf", "robotic",
    )),
    ("ciencia", "🔬", (
        "cientific", "fisic", "quimic", "matematic", "biolog", "astronom",
        "medic", "naturalista", "geolog", "botanic", "zoolog", "genetist",
        "neurolog", "economista", "filosof", "psicolog", "paleontolog",
        "investigador", "farmaceutic", "arqueolog", "fisiolog", "entomolog",
    )),
    ("deporte", "🏅", (
        "futbolista", "tenista", "baloncestista", "ciclista", "atleta",
        "piloto", "nadador", "boxeador", "jugador", "entrenador",
        "beisbolista", "golfista", "ajedrecista", "deportista", "gimnasta",
        "esquiador", "balonmanista", "voleibolista", "luchador", "patinador",
        "corredor", "remero", "judoka", "karateca", "alpinista", "montañista",
        "jinete", "arquero", "portero",
    )),
    ("cultura", "🎭", (
        "escritor", "pintor", "actor", "actriz", "cantante", "compositor",
        "music", "cineasta", "director de cine", "poeta", "poetisa",
        "novelista", "escultor", "arquitect", "dramaturg", "guitarrista",
        "pianista", "bailarin", "bailarina", "fotograf", "dibujante",
        "historietista", "cantautor", "violinista", "rapero", "rapera",
        "director de orquesta", "humorista", "comediante", "guionista",
        "ilustrador", "artista", "productor", "bajista", "baterista",
    )),
]
EMOJIS = {nombre: emoji for nombre, emoji, _ in CATEGORIAS}


def normalizar(texto):
    """Minúsculas y sin tildes, para buscar palabras clave."""
    texto = unicodedata.normalize("NFKD", str(texto or "").lower())
    return "".join(c for c in texto if not unicodedata.combining(c))


def clasificar(descripcion):
    """Devuelve 'tecnologia', 'ciencia', 'deporte', 'cultura' o None."""
    texto = normalizar(descripcion)
    for nombre, _emoji, palabras in CATEGORIAS:
        if any(palabra in texto for palabra in palabras):
            return nombre
    return None


def texto_limpio(valor):
    """Texto sin espacios sobrantes, o "" si no es texto."""
    return " ".join(valor.split()) if isinstance(valor, str) else ""


def leer_persona(nacimiento, anio_actual):
    """Convierte un nacimiento de la API en un diccionario, o None si no vale."""
    if not isinstance(nacimiento, dict):
        return None
    anio = nacimiento.get("year")
    # bool es un int en Python: lo descartamos expresamente.
    if not isinstance(anio, int) or isinstance(anio, bool):
        return None
    if anio <= 0 or anio >= anio_actual:
        return None
    paginas = nacimiento.get("pages")
    pagina = paginas[0] if isinstance(paginas, list) and paginas else None
    if not isinstance(pagina, dict):
        return None
    titulos = pagina.get("titles") if isinstance(pagina.get("titles"), dict) else {}
    nombre = texto_limpio(titulos.get("normalized")) or texto_limpio(
        str(pagina.get("title") or "").replace("_", " "))
    # Quitamos la aclaración final del título: "Místico (luchador)" → "Místico".
    nombre = re.sub(r"\s*\([^)]*\)$", "", nombre).strip()
    if not nombre:
        return None
    resumen = texto_limpio(nacimiento.get("text"))
    # Si la página no trae descripción corta, usamos lo que va tras la coma
    # en el texto ("Ralph Fiennes, actor británico.").
    descripcion = texto_limpio(pagina.get("description"))
    if not descripcion and "," in resumen:
        descripcion = resumen.split(",", 1)[1].strip().rstrip(".")
    urls = pagina.get("content_urls") if isinstance(pagina.get("content_urls"), dict) else {}
    escritorio = urls.get("desktop") if isinstance(urls.get("desktop"), dict) else {}
    enlace = escritorio.get("page")
    if not comun.url_segura(enlace):
        titulo = str(pagina.get("title") or nombre).replace(" ", "_")
        enlace = "https://es.wikipedia.org/wiki/" + urllib.parse.quote(titulo, errors="replace")
    edad = anio_actual - anio
    # "(f. 1988)" en el texto indica que ha fallecido.
    fallecido = "(f." in resumen or "†" in resumen or edad > EDAD_MAXIMA_VIVO
    extracto = pagina.get("extract") if isinstance(pagina.get("extract"), str) else ""
    # Pista de fama: tener foto y un resumen largo en la Wikipedia.
    notoriedad = (1 if isinstance(pagina.get("thumbnail"), dict) else 0) + len(extracto) / 1000
    return {
        "nombre": nombre,
        "anio": anio,
        "edad": edad,
        "fallecido": fallecido,
        "descripcion": descripcion,
        # Si la descripción no delata la categoría (o trae erratas), se
        # prueba con el texto del día ("Dick Parry, músico británico...").
        "categoria": clasificar(descripcion) or clasificar(resumen),
        "enlace": enlace,
        "notoriedad": notoriedad,
    }


def elegir(personas, hoy):
    """Hasta 3 personas de categorías distintas, fijas para el día."""
    azar = comun.aleatorio_del_dia(hoy, ID)
    por_categoria = {}
    for persona in personas:
        if persona["categoria"]:
            por_categoria.setdefault(persona["categoria"], []).append(persona)
    categorias = sorted(por_categoria)  # orden fijo antes de barajar
    azar.shuffle(categorias)
    elegidas = []
    for categoria in categorias:
        grupo = sorted(por_categoria[categoria],
                       key=lambda p: (-p["notoriedad"], p["nombre"]))
        elegidas.append(azar.choice(grupo[:FINALISTAS]))
        if len(elegidas) == CANTIDAD:
            return elegidas
    # Faltan: se completa con las más conocidas que queden (de cualquier tipo,
    # primero las de categorías de interés).
    resto = sorted(
        (p for p in personas if p not in elegidas),
        key=lambda p: (p["categoria"] is None, -p["notoriedad"], p["nombre"]),
    )
    return elegidas + resto[: CANTIDAD - len(elegidas)]


def linea(persona):
    """'🎭 Ralph Fiennes (1962), actor británico: cumple 64 años.'"""
    emoji = EMOJIS.get(persona["categoria"], "⭐")
    resultado = f"{emoji} {comun.enlace(persona['enlace'], persona['nombre'])} ({persona['anio']})"
    if persona["descripcion"]:
        descripcion = comun.recortar(persona["descripcion"], MAXIMO_DESCRIPCION)
        resultado += f", <i>{comun.escapar(descripcion)}</i>"
    verbo = "cumpliría" if persona["fallecido"] else "cumple"
    return resultado + f": {verbo} {persona['edad']} años."


def generar(ctx):
    """Tres personas nacidas un día como hoy, o None si no hay datos."""
    hoy = ctx.get("hoy")
    if not isinstance(hoy, date):
        return None
    datos, motivo = ctx["descargar_json"](URL.format(mes=hoy.month, dia=hoy.day))
    if motivo:
        return {"texto": None, "avisos": [f"Wikipedia: {motivo}"]}
    nacimientos = datos.get("births") if isinstance(datos, dict) else None
    if not isinstance(nacimientos, list):
        return {"texto": None, "avisos": ["Wikipedia: respuesta sin nacimientos"]}
    personas = [p for p in (leer_persona(n, hoy.year) for n in nacimientos) if p]
    if not personas:
        return None
    elegidas = elegir(personas, hoy)
    elegidas.sort(key=lambda p: p["anio"])  # de la más antigua a la más joven
    lineas = [f"<i>Nacieron un {hoy.day} de {comun.MESES[hoy.month - 1]}:</i>"]
    lineas += [linea(persona) for persona in elegidas]
    return {"texto": "\n".join(lineas), "avisos": []}
