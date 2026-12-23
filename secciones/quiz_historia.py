"""Quiz diario de historia: ¿en qué año ocurrió…?

Fuente: efemérides de la Wikipedia en español (API REST pública y sin clave):
https://es.wikipedia.org/api/rest_v1/feed/onthisday/events/MM/DD

Cada día se elige (siempre el mismo para la misma fecha, con
`comun.aleatorio_del_dia`) un acontecimiento de este día en la historia y se
manda como encuesta tipo quiz de Telegram con cuatro años posibles.

La pregunta, las opciones y la explicación de una encuesta son TEXTO PLANO
para Telegram (no HTML), así que ahí no se escapa nada: se mostraría "&amp;".
Telegram mide sus límites en "unidades UTF-16" (un emoji cuenta 2), por eso
se cuentan así y no con len().
"""

import re

from secciones import comun


ID = "quiz_historia"
TITULO = "🧠 Quiz de historia"
DESCRIPCION = "Encuesta quiz: ¿en qué año ocurrió esta efeméride? (Wikipedia)"
MOMENTOS = ("tarde",)
ORDEN = 95

URL = "https://es.wikipedia.org/api/rest_v1/feed/onthisday/events/{mes:02d}/{dia:02d}"

# Límites de Telegram para encuestas (en unidades UTF-16).
MAXIMO_PREGUNTA = 300
MAXIMO_OPCION = 100
MAXIMO_EXPLICACION = 200

# Textos con buena longitud para una pregunta: ni telegráficos ni un párrafo.
LARGO_MINIMO = 40
LARGO_MAXIMO = 220

# Un año escrito dentro del texto ("…hasta el 2023") daría pistas o
# confundiría, así que esos acontecimientos se descartan.
PATRON_ANIO = re.compile(r"\b(1\d{3}|20\d{2})\b")


def unidades_utf16(texto):
    """Longitud tal y como la cuenta Telegram (los emojis valen 2)."""
    return len(texto.encode("utf-16-le", errors="surrogatepass")) // 2


def recortar_utf16(texto, maximo):
    """Recorta con comun.recortar hasta que quepa en `maximo` unidades UTF-16."""
    limite = maximo
    while unidades_utf16(comun.recortar(texto, limite)) > maximo and limite > 1:
        limite -= 1
    return comun.recortar(texto, limite)


def limpiar(texto):
    """Espacios normales, primera letra en mayúscula y sin punto final.

    Solo acepta textos: una lista o un número no sirven como pregunta.
    """
    if not isinstance(texto, str):
        return ""
    texto = " ".join(texto.split()).rstrip(" .")
    return texto[:1].upper() + texto[1:]


def candidatos(datos, anio_actual):
    """Acontecimientos que sirven para preguntar: lista de (año, texto).

    Devuelve primero la lista de los "buenos" (longitud adecuada) y, si no hay
    ninguno, cualquiera que tenga año válido y texto sin otros años.
    """
    buenos, aceptables = [], []
    eventos = datos.get("events") if isinstance(datos, dict) else None
    for evento in eventos if isinstance(eventos, list) else []:
        if not isinstance(evento, dict):
            continue
        anio = evento.get("year")
        texto = limpiar(evento.get("text"))
        if isinstance(anio, bool) or not isinstance(anio, int):
            continue
        # Años "después de Cristo" y anteriores al actual; un año en el texto
        # delataría la respuesta.
        if not 1 <= anio < anio_actual or not texto or PATRON_ANIO.search(texto):
            continue
        # PATRON_ANIO solo ve años de cuatro cifras: un suceso del año 711
        # que diga "en 711" también regalaría la respuesta.
        if re.search(rf"(?<!\d){anio}(?!\d)", texto):
            continue
        elemento = (anio, texto)
        if LARGO_MINIMO <= len(texto) <= LARGO_MAXIMO:
            buenos.append(elemento)
        else:
            aceptables.append(elemento)
    return buenos or aceptables


def opciones_de_anios(anio, anio_actual, aleatorio):
    """Cuatro años ordenados (el correcto y tres cercanos). Devuelve (años, índice).

    Para que la respuesta buena no caiga siempre en el mismo sitio, primero se
    sortea su posición (0 a 3) y luego se colocan los otros años por debajo y
    por encima con saltos aleatorios. Los saltos son mayores cuanto más antiguo
    es el suceso: dudar entre 1520 y 1540 es tan difícil como entre 1998 y 2001.
    """
    salto_maximo = max(2, min(25, (anio_actual - anio) // 6 + 2))
    # Posiciones posibles: hace falta sitio por debajo (años >= 1) y por
    # encima (sin pasar del año actual).
    posiciones = [p for p in range(4) if anio - p >= 1 and anio + (3 - p) <= anio_actual]
    if not posiciones:
        return None, None   # no caben cuatro años distintos entre 1 y el año actual
    posicion = aleatorio.choice(posiciones)

    anios = [anio]
    for _ in range(posicion):                      # años por debajo
        quedan = posicion - len(anios) + 1         # cuántos faltan por poner abajo, incluido este
        hueco = anios[0] - 1 - (quedan - 1)        # sitio disponible hasta el año 1
        anios.insert(0, anios[0] - aleatorio.randint(1, max(1, min(salto_maximo, hueco))))
    for i in range(3 - posicion):                  # años por encima
        quedan = 3 - posicion - i
        hueco = anio_actual - anios[-1] - (quedan - 1)
        anios.append(anios[-1] + aleatorio.randint(1, max(1, min(salto_maximo, hueco))))
    return anios, posicion


def generar(ctx):
    """Devuelve una línea de texto y la encuesta quiz del día."""
    hoy = ctx["hoy"]
    datos, motivo = ctx["descargar_json"](URL.format(mes=hoy.month, dia=hoy.day))
    if motivo:
        return {"texto": None, "avisos": [f"Wikipedia: {motivo}"]}
    if not isinstance(datos, dict):
        return {"texto": None, "avisos": ["Wikipedia: respuesta con formato inesperado"]}

    lista = candidatos(datos, hoy.year)
    if not lista:
        return {"texto": None, "avisos": ["Wikipedia: no hay efemérides útiles para el quiz"]}

    aleatorio = comun.aleatorio_del_dia(hoy, ID)
    anio, texto = aleatorio.choice(lista)
    anios, correcta = opciones_de_anios(anio, hoy.year, aleatorio)
    if anios is None:
        return {"texto": None, "avisos": ["no se pudieron preparar cuatro años distintos"]}

    dia = f"{hoy.day} de {comun.MESES[hoy.month - 1]}"
    inicio = f"📅 Un {dia}… «"
    final = "». ¿En qué año ocurrió?"
    hueco = MAXIMO_PREGUNTA - unidades_utf16(inicio + final)
    pregunta = inicio + recortar_utf16(texto, hueco) + final

    hace = hoy.year - anio
    explicacion = f"✅ Fue en {anio}, hace {hace} año{'s' if hace != 1 else ''}."
    explicacion = recortar_utf16(explicacion, MAXIMO_EXPLICACION)

    encuesta = {
        "pregunta": pregunta,
        "opciones": [str(a) for a in anios],
        "correcta": correcta,
        "explicacion": explicacion,
    }
    return {
        "texto": "¿Qué tal vas de historia? Hoy toca adivinar el año 👇",
        "encuestas": [encuesta],
        "avisos": [],
    }
