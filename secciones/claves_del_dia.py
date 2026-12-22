"""Las claves del día: resumen extractivo de las noticias del radar.

No usa la red. Funciona en dos pasos, sin inteligencia artificial:

1. Elegir las 3 noticias más "importantes". Una historia es importante si
   muchos medios hablan de ella, así que a cada noticia con descripción le
   damos un punto por cada palabra distintiva de su titular (las de
   `fuentes.palabras_clave`, las mismas que usa el radar para detectar "la
   misma historia") que aparece también en el titular de alguna noticia de
   otro medio del radar. Gana la que más puntos tiene; si empatan, la más reciente. Para
   no repetir historia, se salta una noticia que comparte 2 o más palabras
   distintivas con otra ya elegida.

2. De cada noticia elegida, quedarse con LA frase más representativa de su
   descripción: se cuentan las palabras con significado (sin palabras vacías
   como "el", "que" o "para") del titular y la descripción, y cada frase
   puntúa la media de lo frecuentes que son sus palabras. La frase que mejor
   repite "de qué va" la noticia gana. Se recorta a unos 180 caracteres.
"""

import html
import re
import unicodedata
from collections import Counter

import fuentes
from secciones import comun


ID = "claves_del_dia"
TITULO = "🔑 Las claves del día"
DESCRIPCION = "Resumen extractivo: las 3 historias más repetidas del radar y su frase clave"
MOMENTOS = ("manana", "noche")
ORDEN = 4

CANTIDAD = 3
MAXIMO_FRASE = 180
MAXIMO_TITULAR = 110
# Dos noticias que comparten tantas palabras distintivas cuentan la misma
# historia (igual que PALABRAS_MISMA_HISTORIA en el radar).
PALABRAS_MISMA_HISTORIA = 2
PALABRAS_MINIMAS_FRASE = 4
NOMBRE_GOOGLE_NEWS = "Google News"

# Palabras vacías en español (sin tildes): no dicen de qué va una frase.
PALABRAS_VACIAS = frozenset("""
a al algo algun alguna algunas alguno algunos ante antes aqui asi aun aunque
bajo bien cada casi como con contra cual cuales cuando cuanto de del desde
donde dos durante e el ella ellas ellos en entre era eran es esa esas ese eso
esos esta estaba estan estar estas este esto estos fue fueron ha habia han
hasta hay hace hacia la las le les lo los mas me mi mientras muy nada ni no
nos nuestra nuestro o otra otras otro otros para pero poco por porque pues que
quien se sea segun ser si sido sin sobre son su sus tal tambien tan tanto te
tiene tienen todo todos tras tu un una unas uno unos ya y yo sera seran este
puede pueden hoy ayer dijo segun cual ademas tras solo asi luego despues
""".split())


# Frases de relleno que algunos feeds añaden a la descripción: nunca son
# "la frase clave" de una noticia.
RELLENO = re.compile(
    r"read the full story|continue reading|read more|appeared first on|"
    r"leer m[aá]s|seguir leyendo|sigue leyendo|lee la noticia|ver m[aá]s|"
    r"la entrada .* se public[oó] primero",
    re.IGNORECASE,
)


def normalizar(texto):
    """Minúsculas y sin tildes."""
    texto = unicodedata.normalize("NFKD", str(texto or "").lower())
    return "".join(c for c in texto if not unicodedata.combining(c))


def texto_plano(valor):
    """Quita etiquetas HTML y entidades, y colapsa espacios. "" si no es texto."""
    if not isinstance(valor, str):
        return ""
    sin_etiquetas = re.sub(r"<[^>]+>", " ", valor)
    return " ".join(html.unescape(sin_etiquetas).split())


def palabras_utiles(texto):
    """Palabras con significado (3+ letras, sin palabras vacías)."""
    return [p for p in re.findall(r"[a-z0-9ñ]+", normalizar(texto))
            if len(p) >= 3 and p not in PALABRAS_VACIAS]


def dividir_frases(texto):
    """Parte un texto en frases por '.', '!', '?' o '…' seguidos de espacio."""
    return [f.strip() for f in re.split(r"(?<=[.!?…])\s+", texto) if f.strip()]


def noticias_del_radar(radar):
    """Noticias con titular, enlace y descripción, como diccionarios sencillos."""
    if not isinstance(radar, dict):
        return []
    lista = []
    categorias = radar.get("categorias")
    for categoria in categorias if isinstance(categorias, list) else []:
        if not isinstance(categoria, dict):
            continue
        noticias = categoria.get("noticias")
        for noticia in noticias if isinstance(noticias, list) else []:
            if not isinstance(noticia, dict):
                continue
            titulo = texto_plano(noticia.get("titulo"))
            if not titulo:
                continue
            fecha = noticia.get("fecha")
            if not isinstance(fecha, (int, float)) or isinstance(fecha, bool):
                fecha = 0
            lista.append({
                "titulo": titulo,
                "enlace": noticia.get("enlace"),
                "fuente": texto_plano(noticia.get("fuente")),
                "descripcion": texto_plano(noticia.get("descripcion")),
                "fecha": fecha,
                "claves": fuentes.palabras_clave(titulo),
            })
    return lista


def puntuar(noticias):
    """Añade a cada noticia sus 'puntos': palabras clave compartidas con otras.

    Solo cuenta si la palabra aparece en el titular de OTRO medio: así un blog
    que repite su tema en todos sus titulares ("Fabric", "Python"...) no
    parece más importante por hablar siempre de lo mismo.
    """
    # Para cada palabra clave, qué medios la usan en algún titular.
    medios_por_palabra = {}
    for noticia in noticias:
        for palabra in noticia["claves"]:
            medios_por_palabra.setdefault(palabra, set()).add(noticia["fuente"].lower())
    for noticia in noticias:
        propio = noticia["fuente"].lower()
        noticia["puntos"] = sum(1 for p in noticia["claves"]
                                if medios_por_palabra[p] - {propio})


def frase_clave(noticia):
    """La frase más representativa de la descripción, o None si no hay."""
    # Frecuencias en el titular y la descripción juntos: el titular "vota"
    # qué palabras importan.
    frecuencias = Counter(palabras_utiles(noticia["titulo"]))
    frecuencias.update(palabras_utiles(noticia["descripcion"]))
    titulo_normal = normalizar(noticia["titulo"]).strip(" .")
    mejor, mejor_puntos = None, -1.0
    frases = dividir_frases(noticia["descripcion"])
    for frase in frases:
        palabras = palabras_utiles(frase)
        # Una frase igual al titular no aporta nada nuevo.
        frase_normal = normalizar(frase).strip(" .")
        if not palabras or frase_normal in titulo_normal or titulo_normal in frase_normal:
            continue
        if RELLENO.search(frase):
            continue
        # Las frases muy cortas solo valen si no hay otra.
        if len(palabras) < PALABRAS_MINIMAS_FRASE and len(frases) > 1:
            continue
        puntos = sum(frecuencias[p] for p in palabras) / len(palabras)
        if puntos > mejor_puntos:
            mejor, mejor_puntos = frase, puntos
    return comun.recortar(mejor, MAXIMO_FRASE) if mejor else None


def misma_historia(noticia, elegidas):
    """True si comparte PALABRAS_MISMA_HISTORIA o más claves con una elegida."""
    return any(len(noticia["claves"] & otra["claves"]) >= PALABRAS_MISMA_HISTORIA
               for otra in elegidas)


def elegir(noticias):
    """Las 3 noticias más importantes, cada una con su frase clave."""
    puntuar(noticias)
    # sorted es estable: a igualdad de puntos y fecha se respeta el orden del radar.
    ordenadas = sorted(noticias, key=lambda n: (-n["puntos"], -n["fecha"]))
    elegidas = []
    for noticia in ordenadas:
        if not noticia["descripcion"] or misma_historia(noticia, elegidas):
            continue
        frase = frase_clave(noticia)
        if not frase:
            continue
        noticia["frase"] = frase
        elegidas.append(noticia)
        if len(elegidas) == CANTIDAD:
            break
    return elegidas


def bloque(numero, noticia):
    """'1. Titular enlazado (Medio)' y debajo la frase en cursiva."""
    titular = comun.recortar(noticia["titulo"], MAXIMO_TITULAR)
    linea = f"{numero}. <b>{comun.enlace(noticia['enlace'], titular)}</b>"
    if noticia["fuente"] and noticia["fuente"] != NOMBRE_GOOGLE_NEWS:
        linea += f" <i>({comun.escapar(noticia['fuente'])})</i>"
    return linea + f"\n   {comun.escapar(noticia['frase'])}"


def generar(ctx):
    """Las claves del día, o None si el radar no trae noticias con descripción."""
    elegidas = elegir(noticias_del_radar(ctx.get("radar")))
    if not elegidas:
        return None
    bloques = [bloque(i, n) for i, n in enumerate(elegidas, start=1)]
    return {"texto": "\n".join(bloques), "avisos": []}
