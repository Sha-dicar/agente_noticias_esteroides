"""¿Te acuerdas? Quiz de repaso con una noticia que viste hace 3 días.

No usa la red. Sale del historial local (`ctx["registro"]`).

La idea viene del sistema Leitner de tarjetas de estudio: lo que se repasa
pasado un tiempo se recuerda mejor que lo que se relee enseguida. Aquí usamos
la versión más sencilla, una sola "caja" con repaso a los 3 días: se elige
(fija para todo el día) una noticia vista hace exactamente 3 días, en fecha
local, y se pregunta en qué categoría salió o qué medio la publicó. Las tres
respuestas falsas son categorías o medios reales sacados del mismo historial.

Si no hay noticias de ese día o no hay al menos 4 categorías (o medios)
distintos para las opciones, la sección no sale.
"""

from datetime import date, datetime, timedelta, timezone

from secciones import comun


ID = "repaso"
TITULO = "🧠 ¿Te acuerdas?"
DESCRIPCION = "Quiz de repaso: categoría o medio de una noticia vista hace 3 días"
MOMENTOS = ("manana",)
ORDEN = 97

DIAS_ATRAS = 3
OPCIONES = 4
NOMBRE_GOOGLE_NEWS = "Google News"
# Límites de Telegram para un quiz, en unidades UTF-16 (un emoji cuenta 2).
MAXIMO_PREGUNTA = 300
MAXIMO_OPCION = 100
MAXIMO_EXPLICACION = 200
PREGUNTAS = {
    "categoria": "¿En qué categoría salió?",
    "fuente": "¿Qué medio la publicó?",
}


def unidades_utf16(texto):
    """Cuántas unidades UTF-16 ocupa un texto (así cuenta Telegram)."""
    return len(texto.encode("utf-16-le", errors="surrogatepass")) // 2


def recortar_utf16(texto, maximo):
    """Recorta por palabras hasta que quepa en `maximo` unidades UTF-16."""
    limite = maximo
    recortado = comun.recortar(texto, limite)
    while unidades_utf16(recortado) > maximo and limite > 1:
        limite -= 1
        recortado = comun.recortar(texto, limite)
    return recortado


def texto(valor):
    """Texto limpio, o "" si el valor no es texto."""
    return " ".join(valor.split()) if isinstance(valor, str) else ""


def entradas_del_registro(registro):
    """Entradas válidas del historial: con titular y fecha 'visto' legible."""
    if not isinstance(registro, dict) or not isinstance(registro.get("noticias"), list):
        return []
    validas = []
    for entrada in registro["noticias"]:
        if not isinstance(entrada, dict) or not texto(entrada.get("titulo")):
            continue
        try:
            visto = datetime.fromisoformat(str(entrada.get("visto")))
        except (TypeError, ValueError):
            continue
        if visto.tzinfo is None:
            visto = visto.replace(tzinfo=timezone.utc)  # el historial guarda UTC
        validas.append({
            "titulo": texto(entrada["titulo"]),
            "fuente": texto(entrada.get("fuente")),
            "categoria": texto(entrada.get("categoria")),
            "visto": visto,
        })
    return validas


def nombres_de_categorias(radar):
    """Diccionario id → título de las categorías del radar (si lo hay)."""
    nombres = {}
    categorias = radar.get("categorias") if isinstance(radar, dict) else None
    if isinstance(categorias, list):
        for categoria in categorias:
            if isinstance(categoria, dict):
                ident, titulo = texto(categoria.get("id")), texto(categoria.get("titulo"))
                if ident and titulo:
                    nombres[ident] = titulo
    return nombres


def nombre_legible(valor, tipo, nombres):
    """Para categorías, su título del radar o 'ia programacion' → 'Ia programacion'."""
    if tipo != "categoria":
        return valor
    return nombres.get(valor) or valor.replace("_", " ").capitalize()


def valores_validos(entradas, tipo):
    """Valores distintos (ordenados) de categoría o medio en el historial."""
    valores = {e[tipo] for e in entradas if e[tipo]}
    if tipo == "fuente":
        valores.discard(NOMBRE_GOOGLE_NEWS)  # no dice qué medio fue
    # "Marca" y "MARCA" son el mismo medio: solo cuenta una vez.
    distintos = {}
    for valor in sorted(valores):
        distintos.setdefault(valor.casefold(), valor)
    return sorted(distintos.values())


def candidatas_para(del_dia, tipo):
    """Noticias del día que sirven para preguntar por `tipo`."""
    candidatas = []
    for entrada in del_dia:
        valor = entrada[tipo]
        if not valor:
            continue
        if tipo == "fuente":
            # Si el titular nombra al medio, la respuesta sería regalada.
            if valor == NOMBRE_GOOGLE_NEWS or valor.lower() in entrada["titulo"].lower():
                continue
        candidatas.append(entrada)
    return candidatas


def fecha_local(visto, zona):
    """Fecha local de un 'visto', o None si no se puede convertir.

    astimezone(None) usa la zona del sistema; con zona, la de ctx["ahora"].
    En Windows falla (OSError) con fechas anteriores a 1970: por eso el try.
    """
    try:
        return visto.astimezone(zona).date()
    except (OverflowError, OSError, ValueError):
        return None


def crear_encuesta(entradas, hoy, zona, nombres):
    """Prepara el quiz, o None si no hay datos suficientes."""
    try:
        dia = hoy - timedelta(days=DIAS_ATRAS)
    except OverflowError:  # `hoy` en los primeros días del calendario
        return None
    del_dia = sorted((e for e in entradas if fecha_local(e["visto"], zona) == dia),
                     key=lambda e: (e["visto"], e["titulo"]))
    if not del_dia:
        return None
    azar = comun.aleatorio_del_dia(hoy, ID)
    tipos = ["categoria", "fuente"]
    azar.shuffle(tipos)
    for tipo in tipos:  # si un tipo no tiene opciones bastantes, se prueba el otro
        valores = valores_validos(entradas, tipo)
        candidatas = candidatas_para(del_dia, tipo)
        if len(valores) < OPCIONES or not candidatas:
            continue
        elegida = azar.choice(candidatas)
        falsas = azar.sample(
            [v for v in valores if v.casefold() != elegida[tipo].casefold()],
            OPCIONES - 1,
        )
        opciones = [elegida[tipo]] + falsas
        azar.shuffle(opciones)
        visibles = [recortar_utf16(nombre_legible(o, tipo, nombres), MAXIMO_OPCION)
                    for o in opciones]
        if len(set(visibles)) < OPCIONES:
            continue  # dos opciones se verían iguales: el quiz sería confuso
        cabecera = (f"¿Te acuerdas? El {comun.fecha_legible(dia)} te llegó:\n«")
        cola = f"»\n{PREGUNTAS[tipo]}"
        sitio = MAXIMO_PREGUNTA - unidades_utf16(cabecera + cola)
        pregunta = cabecera + recortar_utf16(elegida["titulo"], sitio) + cola
        explicacion = "Salió"
        if elegida["categoria"]:
            explicacion += f" en {nombre_legible(elegida['categoria'], 'categoria', nombres)}"
        # "Google News" no es un medio: no dice quién la publicó de verdad.
        if elegida["fuente"] and elegida["fuente"] != NOMBRE_GOOGLE_NEWS:
            explicacion += f", publicada por {elegida['fuente']}"
        return {
            "pregunta": pregunta,
            "opciones": visibles,
            "correcta": opciones.index(elegida[tipo]),
            "explicacion": recortar_utf16(explicacion + ".", MAXIMO_EXPLICACION),
        }
    return None


def generar(ctx):
    """Una línea de presentación y el quiz, o None si faltan datos."""
    hoy = ctx.get("hoy")
    if not isinstance(hoy, date):
        return None
    ahora = ctx.get("ahora")
    zona = ahora.tzinfo if isinstance(ahora, datetime) else None
    encuesta = crear_encuesta(entradas_del_registro(ctx.get("registro")), hoy, zona,
                              nombres_de_categorias(ctx.get("radar")))
    if encuesta is None:
        return None
    # El quiz se envía como texto plano (no HTML): no hace falta escapar la
    # pregunta. La línea de presentación no lleva texto externo.
    linea = f"Repaso rápido de lo que leíste hace {DIAS_ATRAS} días. Responde al quiz 👇"
    return {"texto": linea, "encuestas": [encuesta], "avisos": []}
