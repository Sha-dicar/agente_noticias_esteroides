"""Quiz "¿Qué medio publicó este titular?" con las noticias del propio radar.

No usa la red. Elige (fija para todo el día, con `comun.aleatorio_del_dia`) un
titular del radar y tres medios distintos del mismo radar como respuestas
falsas. Las noticias cuya fuente es solo "Google News" no valen: no se sabe
qué medio las publicó.
"""

import re
from datetime import date

import telegram_texto
from secciones import comun


ID = "quiz_titulares"
TITULO = "🧩 Quiz de titulares"
DESCRIPCION = "Quiz de Telegram: adivina qué medio publicó un titular del radar"
MOMENTOS = ("noche",)
ORDEN = 96

NOMBRE_GOOGLE_NEWS = "Google News"
OPCIONES = 4
# Límites de Telegram para un quiz, en unidades UTF-16 (un emoji cuenta 2).
MAXIMO_PREGUNTA = 300
MAXIMO_OPCION = 100
MAXIMO_EXPLICACION = 200
PREGUNTA = "¿Qué medio publicó este titular?"


# Así cuenta Telegram los límites: un emoji fuera del BMP ocupa 2 unidades.
unidades_utf16 = telegram_texto.unidades_utf16


def recortar_utf16(texto, maximo):
    """Recorta por palabras hasta que quepa en `maximo` unidades UTF-16.

    `comun.recortar` cuenta caracteres de Python; un emoji ocupa uno ahí
    pero dos en Telegram, así que vamos bajando hasta que quepa de verdad.
    """
    limite = maximo
    recortado = comun.recortar(texto, limite)
    while unidades_utf16(recortado) > maximo and limite > 1:
        limite -= 1
        recortado = comun.recortar(texto, limite)
    return recortado


def texto_valido(valor):
    """Devuelve el texto sin espacios sobrantes, o "" si no es texto."""
    return " ".join(valor.split()) if isinstance(valor, str) else ""


def nombra_al_medio(titulo, fuente):
    """True si el titular contiene el nombre del medio como palabras completas.

    Con palabras completas, el medio "AS" no se confunde con "las" o "más" ni
    "Marca" con "marcador".
    """
    patron = r"(?<!\w)" + re.escape(fuente.lower()) + r"(?!\w)"
    return re.search(patron, titulo.lower()) is not None


def noticias_validas(radar):
    """Noticias con titular y con un medio concreto (no "Google News")."""
    if not isinstance(radar, dict):
        return []
    validas = []
    for categoria in radar.get("categorias") or []:
        if not isinstance(categoria, dict):
            continue
        for noticia in categoria.get("noticias") or []:
            if not isinstance(noticia, dict):
                continue
            titulo = texto_valido(noticia.get("titulo"))
            fuente = texto_valido(noticia.get("fuente"))
            if not titulo or not fuente or fuente == NOMBRE_GOOGLE_NEWS:
                continue
            # Si el titular nombra al medio ("... | Marca"), el quiz sería
            # regalado: esa noticia no sirve como pregunta.
            if nombra_al_medio(titulo, fuente):
                continue
            # Para la explicación es más claro el título de la categoría
            # ("NBA: tus jugadores") que su identificador ("nba").
            nombre_categoria = (texto_valido(categoria.get("titulo"))
                                or texto_valido(noticia.get("categoria")))
            validas.append({"titulo": titulo, "fuente": fuente,
                            "categoria": nombre_categoria})
    return validas


def todas_las_fuentes(radar):
    """Nombres distintos de medios del radar (sin "Google News"), ordenados.

    "Marca" y "MARCA" cuentan como el mismo medio: si no, el quiz podría
    tener dos respuestas que parecen iguales.
    """
    nombres = {}
    if isinstance(radar, dict):
        for categoria in radar.get("categorias") or []:
            if not isinstance(categoria, dict):
                continue
            for noticia in categoria.get("noticias") or []:
                if isinstance(noticia, dict):
                    fuente = texto_valido(noticia.get("fuente"))
                    if fuente and fuente != NOMBRE_GOOGLE_NEWS:
                        # Se queda la primera forma en orden alfabético.
                        clave = fuente.lower()
                        nombres[clave] = min(nombres.get(clave, fuente), fuente)
    # Ordenar hace que el sorteo dependa solo de la fecha, no del orden de llegada.
    return sorted(nombres.values())


def crear_encuesta(radar, hoy):
    """Prepara el quiz, o None si no hay al menos 4 medios distintos."""
    fuentes_radar = todas_las_fuentes(radar)
    candidatas = noticias_validas(radar)
    if len(fuentes_radar) < OPCIONES or not candidatas:
        return None
    azar = comun.aleatorio_del_dia(hoy, ID)
    elegida = azar.choice(candidatas)
    otras = [f for f in fuentes_radar if f.lower() != elegida["fuente"].lower()]
    if len(otras) < OPCIONES - 1:
        return None
    opciones = [elegida["fuente"]] + azar.sample(otras, OPCIONES - 1)
    azar.shuffle(opciones)

    opciones_cortas = [recortar_utf16(opcion, MAXIMO_OPCION) for opcion in opciones]
    # Dos nombres larguísimos podrían quedar iguales al recortarlos: sin
    # opciones distintas el quiz no tiene sentido.
    if len({opcion.lower() for opcion in opciones_cortas}) < OPCIONES:
        return None
    # La pregunta lleva el titular entre comillas; se recorta lo que haga falta.
    sitio = MAXIMO_PREGUNTA - unidades_utf16(PREGUNTA + "\n«»")
    pregunta = f"{PREGUNTA}\n«{recortar_utf16(elegida['titulo'], sitio)}»"
    explicacion = f"Lo publicó {elegida['fuente']}"
    if elegida["categoria"]:
        explicacion += f" (categoría «{elegida['categoria']}»)"
    return {
        "pregunta": pregunta,
        "opciones": opciones_cortas,
        "correcta": opciones.index(elegida["fuente"]),
        "explicacion": recortar_utf16(explicacion + ".", MAXIMO_EXPLICACION),
    }


def generar(ctx):
    """Una línea de presentación y el quiz, o None si no hay medios bastantes."""
    hoy = ctx.get("hoy")
    if not isinstance(hoy, date):
        return None
    encuesta = crear_encuesta(ctx.get("radar"), hoy)
    if encuesta is None:
        return None
    # El quiz se envía como texto plano (no HTML), así que no hace falta
    # escapar la pregunta; la línea de presentación no lleva texto externo.
    texto = "¿Te fijas en quién firma lo que lees? Responde al quiz de abajo 👇"
    return {"texto": texto, "encuestas": [encuesta], "avisos": []}
