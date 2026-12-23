"""Páginas extra de la web estática: estadísticas, boletín, EPUB y PWA.

web.generar_sitio llama a generar_extras() y escribe lo que devuelve:

    estadisticas.html     gráficas SVG del historial (últimos 90 días)
    boletin.html          secciones del día a pantalla completa + quiz interactivo
    semana.epub           libro electrónico con las noticias de los últimos 7 días
    manifest.webmanifest  datos para "instalar" la web en el móvil (PWA ligera)
    icono.svg             icono propio de la web (un periódico dibujado en SVG)
    palabra.html          juego diario de palabras (web_palabra.py)

Se separa de web.py solo para que ninguno de los dos archivos sea enorme.
Reutiliza las protecciones de web.py: todo el texto pasa por web.esc, los
enlaces por web.url_segura, el HTML de las secciones por el saneador de
lista blanca y los datos del quiz por web.json_para_script. El único script
nuevo (web.JS_BOLETIN) vive en web.py para que su huella entre en la CSP.

Las gráficas se dibujan en Python como SVG dentro del HTML: no hace falta
JavaScript ni librerías, y cada una lleva <title>, <desc> y una tabla con
los mismos datos para quien no pueda verlas.
"""

import io
import json
import re
import unicodedata
import urllib.parse
import uuid
import zipfile
from collections import Counter
from datetime import timedelta, timezone

# web.py importa este módulo dentro de generar_sitio (no al principio), así
# que este "import web" no forma un círculo al cargar los módulos.
import web
import web_palabra


# --- Constantes -------------------------------------------------------------

DIAS_ESTADISTICAS = 90   # días que resume estadisticas.html
DIAS_PALABRAS = 30       # "palabras del mes": últimos 30 días
DIAS_EPUB = 7            # días que entran en semana.epub
TOP_FUENTES = 10
TOP_PALABRAS = 24
DIAS_CORTOS = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")

COLOR_TEMA = web.COLOR_TEMA  # el --acento del CSS claro
COLOR_FONDO = "#f6f4ef"   # el --fondo del CSS claro
SVG_NS = "http://www.w3.org/2000/svg"


# --- Utilidades -------------------------------------------------------------

def hora_local(visto, zona):
    """Pasa una fecha del historial a la hora local en la que se mostrará.

    zona=None significa "la zona del sistema", que sí tiene en cuenta el
    horario de verano (una noticia de agosto sale con su hora de agosto).
    Con una zona concreta (los tests) se usa esa, para que sea reproducible.
    """
    try:
        return visto.astimezone(zona) if zona is not None else visto.astimezone()
    except (OverflowError, ValueError, OSError):
        return visto  # fecha absurda: se deja como venía


def numero_es(valor, decimales=1):
    """12.5 -> '12,5' (coma decimal, como se escribe en español)."""
    return f"{valor:.{decimales}f}".replace(".", ",")


def plural(numero, singular, varios):
    """'1 noticia' o '3 noticias'."""
    return f"{numero} {singular if numero == 1 else varios}"


def _c(valor):
    """Coordenada SVG corta: 12.0 -> '12', 12.3456 -> '12.35'."""
    texto = f"{valor:.2f}".rstrip("0").rstrip(".")
    return texto or "0"


def svg_abrir(id_svg, ancho, alto, titulo, descripcion, clase=""):
    """Etiqueta <svg> accesible: role=img + <title> + <desc>.

    El xmlns no es obligatorio dentro de HTML, pero así el mismo código
    también es un SVG válido por sí solo (y los tests lo leen con xml.etree).
    `clase` añade una clase CSS más (por ejemplo, "svg-barras").
    """
    clases = f"svg-grafica {clase}".strip()
    return (
        f'<svg xmlns="{SVG_NS}" class="{clases}" id="{id_svg}" '
        f'viewBox="0 0 {ancho} {alto}" role="img" '
        f'aria-labelledby="{id_svg}-t {id_svg}-d">'
        f'<title id="{id_svg}-t">{web.esc(titulo)}</title>'
        f'<desc id="{id_svg}-d">{web.esc(descripcion)}</desc>'
    )


def tabla_datos(leyenda, cabeceras, filas):
    """Tabla con los datos de una gráfica, plegada dentro de <details>.

    Las columnas cuyo título empieza por "#" se alinean a la derecha (son
    números); el "#" no se muestra.
    """
    numericas = [c.startswith("#") for c in cabeceras]
    partes = [
        '<details class="datos"><summary>Ver los datos en una tabla</summary>',
        '<div class="tabla-scroll"><table class="tabla">',
        f"<caption>{web.esc(leyenda)}</caption><thead><tr>",
    ]
    for cabecera, numerica in zip(cabeceras, numericas):
        clase = ' class="num"' if numerica else ""
        partes.append(f'<th scope="col"{clase}>{web.esc(cabecera.lstrip("#"))}</th>')
    partes.append("</tr></thead><tbody>")
    for fila in filas:
        partes.append("<tr>")
        for posicion, (valor, numerica) in enumerate(zip(fila, numericas)):
            clase = ' class="num"' if numerica else ""
            # La primera celda de cada fila hace de cabecera de esa fila.
            etiqueta = "th" if posicion == 0 else "td"
            alcance = ' scope="row"' if posicion == 0 else ""
            partes.append(f"<{etiqueta}{alcance}{clase}>{web.esc(valor)}</{etiqueta}>")
        partes.append("</tr>")
    partes.append("</tbody></table></div></details>")
    return "".join(partes)


# --- Palabras clave ---------------------------------------------------------

def _palabras_sencillas(titulo):
    """Plan B si fuentes.py no se puede importar (falta feedparser).

    Minúsculas, sin tildes y solo palabras de 6 letras o más.
    """
    texto = unicodedata.normalize("NFKD", str(titulo or "").lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return frozenset(p for p in re.findall(r"[a-z0-9]+", texto) if len(p) >= 6)


def funcion_palabras_clave():
    """Devuelve fuentes.palabras_clave (la misma que usa la deduplicación).

    Se importa aquí dentro y no arriba porque fuentes.py necesita
    feedparser: si faltara, la web se genera igual con el plan B.
    """
    try:
        from fuentes import palabras_clave
    except ImportError:
        return _palabras_sencillas
    return palabras_clave


def palabras_del_mes(entradas, desde):
    """[(palabra, nº de titulares en que aparece)] de las entradas >= desde."""
    palabras_clave = funcion_palabras_clave()
    cuenta = Counter()
    for entrada in entradas:
        if entrada["local"] >= desde:
            # Un conjunto por titular: una palabra repetida cuenta una vez.
            cuenta.update(palabras_clave(entrada["titulo"]))
    # Orden: más frecuente primero y, si empatan, alfabético (estable).
    return sorted(cuenta.items(), key=lambda par: (-par[1], par[0]))[:TOP_PALABRAS]


# --- Gráficas SVG -----------------------------------------------------------

def svg_noticias_por_dia(dias, cuentas):
    """Barras verticales: una por día, con la media como línea discontinua."""
    ancho, alto = 900, 240
    izquierda, derecha, arriba, abajo = 40, 10, 14, 30
    zona_ancho = ancho - izquierda - derecha
    zona_alto = alto - arriba - abajo
    maximo = max(cuentas, default=0)
    escala = maximo or 1
    base = arriba + zona_alto
    paso = zona_ancho / max(1, len(dias))
    total = sum(cuentas)
    # Media desde el primer día con noticias, igual que la cifra del resumen:
    # los días en blanco de antes de estrenar el historial no cuentan.
    primero = next((i for i, n in enumerate(cuentas) if n), 0)
    media = total / max(1, len(cuentas) - primero)
    cada = max(1, round(len(dias) / 6))

    def y_de(valor):
        return base - zona_alto * valor / escala

    descripcion = (f"{plural(total, 'noticia', 'noticias')} en {len(dias)} días; "
                   f"máximo {maximo} en un día y media de {numero_es(media)} por día.")
    partes = [svg_abrir("svg-dias", ancho, alto, "Noticias por día", descripcion)]
    # Líneas de referencia con su valor a la izquierda (0, mitad y máximo).
    for valor in sorted({0, maximo // 2, maximo}):
        y = y_de(valor)
        partes.append(f'<line class="eje" x1="{izquierda}" y1="{_c(y)}" '
                      f'x2="{ancho - derecha}" y2="{_c(y)}"/>')
        partes.append(f'<text x="{izquierda - 6}" y="{_c(y + 4)}" '
                      f'text-anchor="end">{valor}</text>')
    for posicion, (dia, numero) in enumerate(zip(dias, cuentas)):
        x = izquierda + posicion * paso
        texto = f"{web.fecha_larga(dia, mayuscula=True)}: {plural(numero, 'noticia', 'noticias')}"
        if numero:
            y = y_de(numero)
            partes.append(
                f'<rect class="barra" x="{_c(x + paso * 0.12)}" y="{_c(y)}" '
                f'width="{_c(paso * 0.76)}" height="{_c(base - y)}">'
                f"<title>{web.esc(texto)}</title></rect>"
            )
        # Etiquetas del eje X (como mucho seis o siete) y "hoy" al final.
        # "hoy" se alinea por la derecha con el borde de la gráfica: centrado
        # en la última barra se salía del SVG con la letra grande del móvil.
        if posicion == len(dias) - 1:
            partes.append(f'<text x="{ancho - derecha}" y="{alto - 10}" '
                          'text-anchor="end">hoy</text>')
        elif posicion % cada == 0 and len(dias) - 1 - posicion >= cada / 2:
            partes.append(f'<text x="{_c(x + paso / 2)}" y="{alto - 10}" '
                          f'text-anchor="middle">{dia.day}/{dia.month}</text>')
    if total:
        y = y_de(media)
        partes.append(
            f'<line class="media" x1="{izquierda}" y1="{_c(y)}" '
            f'x2="{ancho - derecha}" y2="{_c(y)}">'
            f"<title>Media: {numero_es(media)} noticias por día</title></line>"
        )
    partes.append("</svg>")
    return "".join(partes)


def svg_barras_horizontales(id_svg, titulo, filas):
    """Barras horizontales: la etiqueta encima de cada barra y el número al final.

    Con la etiqueta encima (y no a la izquierda) cabe un texto más largo y
    la gráfica se sigue leyendo cuando se encoge en la pantalla del móvil.
    """
    ancho, alto_fila, derecha = 640, 44, 64
    alto = max(1, len(filas)) * alto_fila + 6
    maximo = max((n for _, n in filas), default=0) or 1
    total = sum(n for _, n in filas) or 1
    descripcion = "; ".join(f"{etiqueta}: {n}" for etiqueta, n in filas) or "Sin datos"
    partes = [svg_abrir(id_svg, ancho, alto, titulo, descripcion, "svg-barras")]
    for posicion, (etiqueta, numero) in enumerate(filas):
        y = 4 + posicion * alto_fila
        largo = max(2, (ancho - derecha) * numero / maximo)
        porcentaje = numero_es(100 * numero / total)
        # Un <g> por fila: el <title> da la información completa al pasar
        # el ratón, aunque la etiqueta visible esté recortada.
        partes.append(f"<g><title>{web.esc(etiqueta)}: "
                      f"{plural(numero, 'noticia', 'noticias')} ({porcentaje} %)</title>")
        partes.append(f'<text x="0" y="{y + 16}">'
                      f"{web.esc(web.recortar(etiqueta, 48))}</text>")
        partes.append(f'<rect class="barra" x="0" y="{y + 22}" '
                      f'width="{_c(largo)}" height="14" rx="3"/>')
        partes.append(f'<text class="valor-texto" x="{_c(largo + 6)}" '
                      f'y="{y + 35}">{numero}</text></g>')
    partes.append("</svg>")
    return "".join(partes)


def svg_mapa_calor(matriz):
    """Rejilla 7 × 24 (día de la semana × hora); más intenso = más noticias."""
    celda_ancho, celda_alto = 26, 24
    izquierda, arriba = 44, 22
    ancho = izquierda + 24 * celda_ancho + 6
    alto = arriba + 7 * celda_alto + 6
    maximo = max((max(fila) for fila in matriz), default=0)
    dia_max, hora_max = 0, 0
    for d in range(7):
        for h in range(24):
            if matriz[d][h] > matriz[dia_max][hora_max]:
                dia_max, hora_max = d, h
    if maximo:
        descripcion = (f"Momento con más noticias: {web.DIAS_SEMANA[dia_max]} de "
                       f"{hora_max}:00 a {hora_max}:59 ({maximo}).")
    else:
        descripcion = "Sin datos."
    partes = [svg_abrir("svg-calor", ancho, alto,
                        "Noticias por día de la semana y hora", descripcion)]
    for hora in range(0, 24, 3):
        partes.append(f'<text x="{_c(izquierda + hora * celda_ancho + celda_ancho / 2)}" '
                      f'y="14" text-anchor="middle">{hora}h</text>')
    for dia in range(7):
        partes.append(f'<text x="{izquierda - 8}" y="{arriba + dia * celda_alto + 16}" '
                      f'text-anchor="end">{DIAS_CORTOS[dia]}</text>')
        for hora in range(24):
            numero = matriz[dia][hora]
            x = izquierda + hora * celda_ancho + 1
            y = arriba + dia * celda_alto + 1
            if numero:
                # fill-opacity es un atributo de presentación del SVG (no un
                # style=): la intensidad va de 0,15 a 1 según el máximo.
                opacidad = f' fill-opacity="{_c(0.15 + 0.85 * numero / maximo)}"'
                clase = "celda"
            else:
                opacidad, clase = "", "celda-vacia"
            texto = (f"{web.DIAS_SEMANA[dia].capitalize()}, de {hora}:00 a {hora}:59: "
                     f"{plural(numero, 'noticia', 'noticias')}")
            partes.append(
                f'<rect class="{clase}" x="{x}" y="{y}" width="{celda_ancho - 2}" '
                f'height="{celda_alto - 2}" rx="3"{opacidad}>'
                f"<title>{web.esc(texto)}</title></rect>"
            )
    partes.append("</svg>")
    return "".join(partes)


# --- estadisticas.html ------------------------------------------------------

def html_estadisticas(entradas, titulos, ahora_local, zona):
    """Construye estadisticas.html a partir de las entradas del historial.

    `entradas` son las de web.entradas_historial (últimos 90 días).
    """
    titulo_pagina = "Estadísticas · " + web.NOMBRE_PERIODICO
    hoy = ahora_local.date()
    # Cada entrada con su hora local (la que verá quien lea la página).
    for entrada in entradas:
        entrada["local"] = hora_local(entrada["visto"], zona)
    # Los días que se dibujan: desde el primero con datos, hasta 90.
    primer_dato = min((e["local"].date() for e in entradas), default=hoy)
    dias = (web.dias_de_grafica(primer_dato, hoy, DIAS_ESTADISTICAS) if entradas
            else [hoy - timedelta(days=i) for i in range(DIAS_ESTADISTICAS - 1, -1, -1)])
    primer_dia = dias[0]
    partes = [
        '<section class="cabecera">',
        "<h1>Estadísticas</h1>",
        f'<p class="fecha">El radar en los últimos {len(dias)} días '
        f"(del {primer_dia.day} de {web.MESES[primer_dia.month - 1]} "
        f"al {web.fecha_larga(hoy)})</p>",
        "</section>",
    ]
    if not entradas:
        partes.append('<p class="vacio">El historial está vacío o no tiene noticias '
                      f"de los últimos {DIAS_ESTADISTICAS} días.</p>")
        return web.pagina(titulo_pagina, "estadisticas.html", "\n".join(partes))

    # 1) Noticias por día.
    por_dia = Counter(e["local"].date() for e in entradas)
    cuentas = [por_dia.get(dia, 0) for dia in dias]

    # 2) Categorías y 3) fuentes.
    categorias = Counter(web.titulo_de_categoria(e["categoria"], titulos) for e in entradas)
    fuentes = Counter(e["fuente"] for e in entradas)
    filas_categorias = sorted(categorias.items(), key=lambda p: (-p[1], p[0]))
    filas_fuentes = sorted(fuentes.items(), key=lambda p: (-p[1], p[0]))[:TOP_FUENTES]

    # 4) Mapa de calor: matriz[día de la semana][hora].
    matriz = [[0] * 24 for _ in range(7)]
    for entrada in entradas:
        matriz[entrada["local"].weekday()][entrada["local"].hour] += 1

    # 5) Palabras del mes.
    desde = ahora_local - timedelta(days=DIAS_PALABRAS)
    palabras = palabras_del_mes(entradas, desde)

    # Resumen en cifras. La media se calcula desde el primer día con datos
    # (si el historial tiene 20 días, dividir entre 90 engañaría).
    total = len(entradas)
    dias_con_datos = max(1, min(DIAS_ESTADISTICAS, (hoy - primer_dato).days + 1))
    dia_record = max(por_dia, key=lambda d: (por_dia[d], d))
    total_categorias = sum(categorias.values())
    partes.append('<div class="resumen">')
    for cifra, texto in (
        (total, f"noticias en {len(dias)} días"),
        (numero_es(total / dias_con_datos), "de media al día"),
        (por_dia[dia_record], f"el {dia_record.day}/{dia_record.month}, el día con más"),
        (len(fuentes), "fuentes distintas"),
        (len(categorias), "categorías"),
    ):
        partes.append(f"<div><b>{web.esc(cifra)}</b><span>{web.esc(texto)}</span></div>")
    partes.append("</div>")

    partes.append('<section class="panel" aria-labelledby="t-dias">'
                  '<h2 id="t-dias">📈 Noticias por día</h2>')
    partes.append(svg_noticias_por_dia(dias, cuentas))
    partes.append(tabla_datos(
        f"Noticias por día de los últimos {len(dias)} días",
        ["Día", "#Noticias"],
        [(f"{web.DIAS_SEMANA[d.weekday()]} {d.day}/{d.month}/{d.year}", n)
         for d, n in zip(reversed(dias), reversed(cuentas))],
    ))
    partes.append("</section>")

    partes.append('<section class="panel" aria-labelledby="t-cat">'
                  '<h2 id="t-cat">🗂️ Reparto por categoría</h2>')
    partes.append(svg_barras_horizontales("svg-cat", "Noticias por categoría",
                                          filas_categorias))
    partes.append(tabla_datos(
        "Noticias por categoría", ["Categoría", "#Noticias", "#Porcentaje"],
        [(c, n, numero_es(100 * n / total_categorias) + " %")
         for c, n in filas_categorias],
    ))
    partes.append("</section>")

    partes.append('<section class="panel" aria-labelledby="t-fuentes">'
                  f'<h2 id="t-fuentes">🏆 Las {len(filas_fuentes)} fuentes con más noticias</h2>')
    partes.append(svg_barras_horizontales("svg-fuentes", "Fuentes con más noticias",
                                          filas_fuentes))
    partes.append(tabla_datos(
        "Fuentes con más noticias", ["#Puesto", "Fuente", "#Noticias"],
        [(posicion, f, n) for posicion, (f, n) in enumerate(filas_fuentes, start=1)],
    ))
    partes.append("</section>")

    zona_texto = "en hora local" if zona is None else "con la zona horaria de la edición"
    partes.append('<section class="panel" aria-labelledby="t-calor">'
                  '<h2 id="t-calor">🕒 ¿Cuándo llegan las noticias?</h2>'
                  f'<p class="meta">Día de la semana y hora ({zona_texto}) en que el radar '
                  "vio cada noticia. Cuanto más intenso el color, más noticias.</p>")
    partes.append(svg_mapa_calor(matriz))
    partes.append(tabla_datos(
        "Noticias por día de la semana (filas) y hora (columnas)",
        ["Día"] + [f"#{h}h" for h in range(24)],
        [[web.DIAS_SEMANA[d]] + matriz[d] for d in range(7)],
    ))
    partes.append("</section>")

    partes.append('<section class="panel" aria-labelledby="t-palabras">'
                  '<h2 id="t-palabras">🔤 Palabras del mes</h2>'
                  f'<p class="meta">Palabras clave más repetidas en los titulares de los '
                  f"últimos {DIAS_PALABRAS} días (el número es cuántos titulares la "
                  "contienen; sin tildes y en singular).</p>")
    if palabras:
        maximo = palabras[0][1]
        partes.append('<ol class="nube">')
        for palabra, numero in palabras:
            # Cinco tamaños según lo cerca que esté del máximo.
            tamano = 1 + min(4, int(4 * numero / maximo))
            partes.append(f'<li class="t{tamano}">{web.esc(palabra)}'
                          f'<span class="n">{numero}</span></li>')
        partes.append("</ol>")
    else:
        partes.append('<p class="vacio">No hay titulares de este mes.</p>')
    partes.append("</section>")
    return web.pagina(titulo_pagina, "estadisticas.html", "\n".join(partes))


# --- boletin.html -----------------------------------------------------------

def html_quiz(indice, encuesta):
    """Hueco de una pregunta: el JS pone los botones desde el JSON embebido.

    La pregunta se escribe ya en el HTML (escapada) y, para quien no tenga
    JavaScript, <noscript> muestra las opciones y la respuesta.
    """
    partes = [
        f'<div class="quiz" data-indice="{indice}">',
        f'<p class="quiz-pregunta">📊 {web.esc(encuesta["pregunta"])}</p>',
        '<div class="opciones quiz-opciones" role="group" '
        'aria-label="Opciones de respuesta"></div>',
        '<p class="quiz-mensaje" role="status" aria-live="polite"></p>',
        "<noscript><ol>",
    ]
    partes.extend(f"<li>{web.esc(o)}</li>" for o in encuesta["opciones"])
    partes.append("</ol>")
    if encuesta["correcta"] is not None:
        partes.append(f"<p>Respuesta: <b>{web.esc(encuesta['opciones'][encuesta['correcta']])}"
                      f"</b> {web.esc(encuesta['explicacion'])}</p>")
    partes.append("</noscript></div>")
    return "".join(partes)


def html_boletin(secciones, ahora_local):
    """Construye boletin.html: una sección tras otra, grandes y legibles.

    Las encuestas se convierten en preguntas de quiz. Sus datos van en un
    <script type="application/json"> (no se ejecuta, así que no necesita
    huella en la CSP) y los lee web.JS_BOLETIN.
    """
    titulo_pagina = "Boletín · " + web.NOMBRE_PERIODICO
    momento = web.NOMBRES_MOMENTO[web.momento_de(ahora_local)]
    preguntas = []
    tarjetas = []
    indice_enlaces = []
    for numero, seccion in enumerate(secciones, start=1):
        ancla = f"sec-{numero}"
        indice_enlaces.append(f'<a href="#{ancla}">{web.esc(seccion["titulo"])}</a>')
        partes = [f'<article class="tarjeta seccion seccion-grande" id="{ancla}">']
        if seccion["imagen"]:
            partes.append(
                f'<div class="foto"><img src="{web.esc(seccion["imagen"])}" alt="" '
                'loading="lazy" decoding="async" referrerpolicy="no-referrer"></div>'
            )
        partes.append(f'<div class="cuerpo"><h2>{web.esc(seccion["titulo"])}</h2>')
        if seccion["texto"].strip():
            partes.append(f'<div class="texto">'
                          f'{web.sanear_html_telegram(seccion["texto"].strip())}</div>')
        for encuesta in seccion["encuestas"]:
            # Sin pregunta o con menos de dos opciones no hay nada que jugar.
            if not encuesta["pregunta"] or len(encuesta["opciones"]) < 2:
                continue
            id_pregunta = web.identificador(seccion["id"], encuesta["pregunta"],
                                            *encuesta["opciones"])
            if any(p["id"] == id_pregunta for p in preguntas):
                id_pregunta = web.identificador(id_pregunta, len(preguntas))
            partes.append(html_quiz(len(preguntas), encuesta))
            preguntas.append({
                "id": id_pregunta,
                "pregunta": encuesta["pregunta"],
                "opciones": encuesta["opciones"],
                "correcta": encuesta["correcta"],
                "explicacion": encuesta["explicacion"],
            })
        partes.append("</div></article>")
        tarjetas.append("".join(partes))

    con_respuesta = sum(1 for p in preguntas if p["correcta"] is not None)
    cuerpo = [
        '<section class="cabecera">',
        "<h1>Boletín del día</h1>",
        f'<p class="fecha">{web.esc(web.fecha_larga(ahora_local, mayuscula=True))} · '
        f"edición de {momento}</p>",
        "</section>",
        '<div class="boletin">',
        '<div class="herramientas-boletin">'
        '<button type="button" class="boton oculto" id="boton-pantalla">'
        "⛶ Pantalla completa</button></div>",
    ]
    if not secciones:
        cuerpo.append('<p class="vacio">No hay secciones en esta edición. Vuelve a la '
                      '<a href="index.html">portada</a>.</p>')
    else:
        if con_respuesta:
            cuerpo.append(
                '<div class="quiz-marcador" aria-live="polite">🧠 Quiz de hoy · '
                'aciertos: <b id="quiz-aciertos">0</b> · respondidas: '
                f'<b id="quiz-respondidas">0</b> de {con_respuesta} '
                '<button type="button" class="quitar" id="quiz-reiniciar">'
                "Volver a empezar</button></div>"
            )
        cuerpo.append('<nav class="indice" aria-label="Secciones del boletín">'
                      + "".join(indice_enlaces) + "</nav>")
        cuerpo.extend(tarjetas)
    cuerpo.append("</div>")
    datos = {"fecha": ahora_local.date().isoformat(), "preguntas": preguntas}
    cuerpo.append('<script type="application/json" id="datos-quiz">'
                  f"{web.json_para_script(datos)}</script>")
    return web.pagina(titulo_pagina, "boletin.html", "\n".join(cuerpo),
                      f"<script>{web.JS_BOLETIN}</script>")


# --- semana.epub ------------------------------------------------------------

def _x(texto):
    """Texto seguro para XHTML: sin caracteres prohibidos en XML y escapado."""
    return web.esc(web._xml(texto))


def xhtml(titulo, cuerpo):
    """Documento XHTML 5 completo (los capítulos del EPUB deben ser XML)."""
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        "<!DOCTYPE html>\n"
        '<html xmlns="http://www.w3.org/1999/xhtml" '
        'xmlns:epub="http://www.idpf.org/2007/ops" xml:lang="es" lang="es">\n'
        f'<head><meta charset="utf-8"/><title>{_x(titulo)}</title>'
        '<link rel="stylesheet" type="text/css" href="estilo.css"/></head>\n'
        f"<body>\n{cuerpo}\n</body>\n</html>\n"
    )


CSS_EPUB = """
body{font-family:serif;line-height:1.45;margin:0 4%}
h1{font-size:1.6em;margin:1em 0 .3em}
h2{font-size:1.25em;margin:1em 0 .4em;border-bottom:1px solid #999}
ol.noticias{padding-left:1.4em}
ol.noticias li{margin:0 0 .8em}
.titular{font-weight:bold;margin:0}
.meta{font-size:.85em;color:#555;margin:.1em 0 0}
a{color:inherit}
"""


def generar_epub(entradas, titulos, ahora_local, zona):
    """Devuelve los bytes de semana.epub (EPUB 3) con las noticias por día.

    Un EPUB es un ZIP con unas reglas fijas:
      1. el primer archivo se llama "mimetype", va SIN comprimir y contiene
         exactamente "application/epub+zip" (así los lectores lo reconocen);
      2. META-INF/container.xml dice dónde está el content.opf;
      3. content.opf lista todos los archivos (manifest) y el orden de
         lectura (spine);
      4. nav.xhtml es el índice; los capítulos son XHTML (XML estricto).
    """
    hoy = ahora_local.date()
    primero = hoy - timedelta(days=DIAS_EPUB - 1)
    por_dia = {}
    for entrada in entradas:
        local = hora_local(entrada["visto"], zona)
        if local.date() >= primero:
            por_dia.setdefault(local.date(), []).append((local, entrada))
    titulo_libro = (f"{web.NOMBRE_PERIODICO} · semana del {primero.day}/{primero.month} "
                    f"al {hoy.day}/{hoy.month}/{hoy.year}")
    total = sum(len(lista) for lista in por_dia.values())

    capitulos = []  # (nombre de archivo, título, xhtml)
    # Del día más antiguo al más reciente, como se lee un libro.
    for numero, dia in enumerate(sorted(por_dia), start=1):
        lista = sorted(por_dia[dia], key=lambda par: par[0])
        titulo = web.fecha_larga(dia, mayuscula=True)
        elementos = []
        for local, entrada in lista:
            titular = _x(entrada["titulo"])
            meta = [_x(entrada["fuente"]),
                    _x(web.titulo_de_categoria(entrada["categoria"], titulos)),
                    f"{local:%H:%M}"]
            if entrada["enlace"]:
                titular = f'<a href="{_x(entrada["enlace"])}">{titular}</a>'
                dominio = urllib.parse.urlsplit(entrada["enlace"]).netloc
                meta.append(_x(dominio))
            elementos.append(f'<li><p class="titular">{titular}</p>'
                             f'<p class="meta">{" · ".join(meta)}</p></li>')
        cuerpo = (f'<section epub:type="chapter"><h1>{_x(titulo)}</h1>'
                  f'<p class="meta">{plural(len(lista), "noticia", "noticias")}</p>'
                  f'<ol class="noticias">{"".join(elementos)}</ol></section>')
        capitulos.append((f"dia-{numero}.xhtml", titulo, xhtml(titulo, cuerpo)))

    # Portada: siempre existe (un EPUB necesita al menos un capítulo).
    if capitulos:
        resumen = "".join(
            f"<li>{_x(titulo)}: {plural(len(por_dia[dia]), 'noticia', 'noticias')}</li>"
            for (_, titulo, _), dia in zip(capitulos, sorted(por_dia)))
        texto_portada = (f"<p>{plural(total, 'noticia', 'noticias')} vistas por el radar "
                         f"en los últimos {DIAS_EPUB} días.</p><ul>{resumen}</ul>")
    else:
        texto_portada = (f"<p>El historial no tiene noticias de los últimos "
                         f"{DIAS_EPUB} días.</p>")
    portada = xhtml(titulo_libro, f'<section epub:type="titlepage"><h1>'
                                  f"{_x(titulo_libro)}</h1>{texto_portada}</section>")

    indice = "".join(f'<li><a href="{nombre}">{_x(titulo)}</a></li>'
                     for nombre, titulo, _ in capitulos)
    nav = xhtml("Índice", '<nav epub:type="toc" id="toc"><h1>Índice</h1><ol>'
                          f'<li><a href="portada.xhtml">Portada</a></li>{indice}</ol></nav>')

    # Identificador estable para la misma semana (uuid5 = huella de un texto).
    identificador = uuid.uuid5(uuid.NAMESPACE_URL,
                               f"https://radar-personal.invalid/semana/{hoy.isoformat()}")
    modificado = ahora_local.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    manifest = ['<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" '
                'properties="nav"/>',
                '<item id="estilo" href="estilo.css" media-type="text/css"/>',
                '<item id="portada" href="portada.xhtml" '
                'media-type="application/xhtml+xml"/>']
    spine = ['<itemref idref="portada"/>']
    for numero, (nombre, _, _) in enumerate(capitulos, start=1):
        manifest.append(f'<item id="dia{numero}" href="{nombre}" '
                        'media-type="application/xhtml+xml"/>')
        spine.append(f'<itemref idref="dia{numero}"/>')
    opf = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" '
        'unique-identifier="id-libro" xml:lang="es">\n'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">\n'
        f'<dc:identifier id="id-libro">urn:uuid:{identificador}</dc:identifier>\n'
        f"<dc:title>{_x(titulo_libro)}</dc:title>\n"
        "<dc:language>es</dc:language>\n"
        f"<dc:creator>{_x(web.NOMBRE_PERIODICO)}</dc:creator>\n"
        f"<dc:date>{hoy.isoformat()}</dc:date>\n"
        f'<meta property="dcterms:modified">{modificado}</meta>\n'
        "</metadata>\n"
        f"<manifest>\n{chr(10).join(manifest)}\n</manifest>\n"
        f"<spine>\n{chr(10).join(spine)}\n</spine>\n"
        "</package>\n"
    )
    contenedor = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
        '<rootfiles><rootfile full-path="EPUB/content.opf" '
        'media-type="application/oebps-package+xml"/></rootfiles>\n'
        "</container>\n"
    )

    archivos = [("META-INF/container.xml", contenedor), ("EPUB/content.opf", opf),
                ("EPUB/nav.xhtml", nav), ("EPUB/estilo.css", CSS_EPUB),
                ("EPUB/portada.xhtml", portada)]
    archivos += [(f"EPUB/{nombre}", texto) for nombre, _, texto in capitulos]

    # Fecha de los archivos dentro del ZIP: la de la edición (el formato ZIP
    # no admite años anteriores a 1980).
    fecha_zip = ahora_local.timetuple()[:6]
    if fecha_zip[0] < 1980:
        fecha_zip = (1980, 1, 1, 0, 0, 0)
    memoria = io.BytesIO()
    with zipfile.ZipFile(memoria, "w") as libro:
        info = zipfile.ZipInfo("mimetype", date_time=fecha_zip)
        info.compress_type = zipfile.ZIP_STORED  # regla 1: sin comprimir
        libro.writestr(info, "application/epub+zip")
        for nombre, texto in archivos:
            info = zipfile.ZipInfo(nombre, date_time=fecha_zip)
            info.compress_type = zipfile.ZIP_DEFLATED
            libro.writestr(info, texto.encode("utf-8", "replace"))
    return memoria.getvalue()


# --- PWA: manifest e icono ---------------------------------------------------

ICONO_SVG = f"""<svg xmlns="{SVG_NS}" viewBox="0 0 512 512">
<title>{web.NOMBRE_PERIODICO}</title>
<rect width="512" height="512" rx="104" fill="{COLOR_TEMA}"/>
<rect x="150" y="112" width="262" height="300" rx="18" fill="#e8e2d6"/>
<rect x="100" y="100" width="290" height="312" rx="18" fill="#fffdf8"/>
<rect x="130" y="132" width="230" height="44" rx="8" fill="#1c1b19"/>
<rect x="130" y="196" width="104" height="92" rx="8" fill="{COLOR_TEMA}" fill-opacity="0.35"/>
<rect x="250" y="198" width="110" height="14" rx="7" fill="#5d5a53"/>
<rect x="250" y="226" width="110" height="14" rx="7" fill="#5d5a53"/>
<rect x="250" y="254" width="80" height="14" rx="7" fill="#5d5a53"/>
<rect x="130" y="310" width="230" height="14" rx="7" fill="#5d5a53"/>
<rect x="130" y="338" width="230" height="14" rx="7" fill="#5d5a53"/>
<rect x="130" y="366" width="150" height="14" rx="7" fill="#5d5a53"/>
</svg>
"""


def generar_manifest():
    """manifest.webmanifest: nombre, colores e icono para instalar la web."""
    datos = {
        "name": f"{web.NOMBRE_PERIODICO} · periódico personal",
        "short_name": web.NOMBRE_PERIODICO,
        "description": "Periódico personal generado a partir de feeds públicos.",
        "lang": "es",
        "start_url": "index.html",
        "scope": "./",
        "display": "standalone",
        "background_color": COLOR_FONDO,
        "theme_color": COLOR_TEMA,
        # Accesos directos al mantener pulsado el icono de la web instalada.
        "shortcuts": [{"name": nombre, "url": archivo} for nombre, archivo in (
            ("Boletín", "boletin.html"), ("Hemeroteca", "archivo.html"),
            ("La palabra del día", "palabra.html"))],
        "icons": [{"src": "icono.svg", "sizes": "any", "type": "image/svg+xml",
                   "purpose": "any"}],
    }
    return json.dumps(datos, ensure_ascii=False, indent=1)


# --- Función principal ------------------------------------------------------

def generar_extras(registro, secciones, titulos, ahora_local, zona):
    """Devuelve {nombre de archivo: contenido} con las páginas extra.

    - registro: historial {"version", "noticias"} o None (solo se lee).
    - secciones: lista ya normalizada con web.secciones_web.
    - titulos: {id de categoría: título bonito} del radar.
    - zona: None para usar la zona del sistema (con horario de verano).
    """
    entradas = web.entradas_historial(registro, ahora_local, DIAS_ESTADISTICAS, zona)
    # entradas_historial admite hasta un día "en el futuro" (relojes
    # desajustados). Aquí se quitan: si no, saldría un "día récord" de
    # mañana, el total no cuadraría con la gráfica y el EPUB tendría un
    # capítulo de un día que aún no ha llegado.
    entradas = [e for e in entradas if e["visto"] <= ahora_local]
    return {
        "boletin.html": html_boletin(secciones, ahora_local),
        "estadisticas.html": html_estadisticas(entradas, titulos, ahora_local, zona),
        "semana.epub": generar_epub(entradas, titulos, ahora_local, zona),
        "manifest.webmanifest": generar_manifest(),
        "icono.svg": ICONO_SVG,
        "palabra.html": web.pagina(
            "La palabra del día · " + web.NOMBRE_PERIODICO, "juego.html",
            web_palabra.cuerpo(web.json_para_script(web_palabra.cargar_palabras()))
            .replace("</section>\n", "</section>\n" + web.pestanas_juegos("palabra.html"), 1),
            f"<script>{web_palabra.JS_PALABRA}</script>"),
    }
