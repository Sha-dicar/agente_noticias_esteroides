"""Agente personal de noticias: radar por categorías y búsqueda por temas."""

import argparse
import concurrent.futures
import sys
import time
import urllib.parse
from datetime import datetime, timedelta

import baloncesto
import cache_feeds
import configuracion
import deduplicacion
import efemerides
import formato_telegram
import fuentes
import historial
import motor_secciones
import portada_telegram
import porra
import resultados as resultados_futbol
import seguidos
import telegram_envio
import telegram_texto
import tendencias
import web
from configuracion import (
    ORDENES_TEMAS,
    ORDEN_TEMAS_POR_DEFECTO,
    TIPOS_FUENTE,
    cargar_config,
    validar_config,
    validar_fuente,
)
from deduplicacion import (
    COBERTURA_MINIMA_ENTRE_CATEGORIAS,
    HORAS_MISMA_HISTORIA,
    HOST_GOOGLE_NEWS,
    PALABRAS_MISMA_HISTORIA,
    _clave_repetida,
    _cobertura_para,
    _comparten_historia,
    _descarte,
    _medio,
    _misma_historia_noticias,
    _pareja_de,
    misma_historia,
    quitar_duplicadas,
)
from descripciones import limpiar_descripcion_noticia
from filtros import (
    coincide_titulo_o_medio,
    esta_excluida,
    motivo_descarte_contenido,
)
from presentacion import (
    DIAS_FUENTE_DORMIDA,
    hace_cuanto,
    mostrar_avisos,
    mostrar_descartes,
    mostrar_descripcion,
    mostrar_dormidas,
    mostrar_radar,
    recortar,
)


def construir_url(tema):
    """Codifica el tema y construye la URL de búsqueda de Google News.

    quote_plus transforma espacios y caracteres especiales para que el tema
    pueda viajar de forma segura dentro de la URL del feed.
    """
    tema_codificado = urllib.parse.quote_plus(tema)
    return (
        "https://news.google.com/rss/search?"
        f"q={tema_codificado}&hl=es&gl=ES&ceid=ES:es"
    )


# Temas del radar: cada categoría con "temas" añade una fuente más (Google News
# RSS con todos sus temas unidos por OR). Sus noticias no ocupan huecos de los
# feeds directos: se añaden aparte, hasta "temas_max" por categoría.
TEMAS_MAX_POR_DEFECTO = 2
CANDIDATAS_TEMAS = 10
NOMBRE_FUENTE_TEMAS = "Google News (temas)"

# Si Google News responde 429 (demasiadas peticiones), se espera esto y se
# reintenta una sola vez; si vuelve a fallar, es un aviso como cualquier fuente.
ESPERA_REINTENTO_429 = 10


def _motivo_es_limite_de_peticiones(motivo):
    """Indica si el motivo de fallo de una fuente es un HTTP 429."""
    return isinstance(motivo, str) and motivo.startswith("HTTP 429")


def construir_consulta_temas(temas):
    """Une los temas con OR y entre comillas: "Real Madrid" OR "LaLiga"."""
    consultas = []
    for tema in temas:
        limpio = " ".join(tema.replace('"', " ").split())
        if limpio:
            consultas.append(f'"{limpio}"')
    return " OR ".join(consultas)


def fuente_de_temas(categoria):
    """Devuelve la fuente de Google News de una categoría, o None sin temas."""
    consulta = construir_consulta_temas(categoria.get("temas") or [])
    if not consulta:
        return None

    return {
        "nombre": NOMBRE_FUENTE_TEMAS,
        "url": construir_url(consulta),
        "idioma": "es",
        "tipo": "actualidad",
        # Se piden más candidatas de las que se mostrarán: algunas serán
        # duplicados de los feeds directos y se descartarán después.
        "max": CANDIDATAS_TEMAS,
        "google_news": True,
        # Textos que descartan una noticia si aparecen en su título o en el
        # nombre de su medio (ver coincide_titulo_o_medio, más abajo).
        "temas_excluir": list(categoria.get("temas_excluir") or []),
        # Google News devuelve el feed en su propio orden de relevancia: por
        # defecto se conserva en lugar de reordenar por fecha, que favorecía
        # notas recién publicadas y poco relevantes.
        "conservar_orden": (
            categoria.get("temas_orden", ORDEN_TEMAS_POR_DEFECTO)
            != "fecha"
        ),
    }


def obtener_noticias(url, tema):
    """Descarga el feed y devuelve todas las noticias disponibles.

    Reutiliza fuentes.descargar_feed, igual que el radar: así se aplican el
    timeout, el User-Agent propio y la regla del proyecto de que `bozo` solo
    invalida el feed si hay un error de red o no hay entradas. Los mensajes
    incluyen el tema para saber cuál ha fallado al consultar varios.
    """
    feed, motivo = fuentes.descargar_feed(url)
    if feed is None:
        print(f"[{tema}] No se pudo descargar el feed de noticias: {motivo}")
        return []

    return feed.entries


def limpiar_descripcion(texto):
    """Limpia el HTML de una descripción conservando sus párrafos."""
    return fuentes.limpiar_texto_con_parrafos(texto)


def filtrar_por_antigüedad(elementos, dias, obtener_fecha=None):
    """Devuelve solo los elementos publicados en los últimos `dias`.

    Por defecto se leen noticias normalizadas del radar, cuya "fecha" es un
    timestamp UTC (o None si no tiene fecha válida; esas se descartan). El modo
    temas trabaja con entradas crudas de feedparser y pasa `obtener_fecha`
    (fuentes.fecha_utc) para calcular ese timestamp.
    """
    if obtener_fecha is None:
        obtener_fecha = lambda noticia: noticia["fecha"]

    limite = time.time() - dias * 86400
    recientes = []
    for elemento in elementos:
        fecha = obtener_fecha(elemento)
        if fecha is not None and fecha >= limite:
            recientes.append(elemento)
    return recientes


def mostrar_noticias(noticias, max_descripcion):
    """Muestra los campos disponibles de cada noticia."""
    for indice, noticia in enumerate(noticias, start=1):
        # Usamos `get` y valores alternativos para no fallar si Google News
        # omite algún campo en una entrada concreta.
        titulo = fuentes.limpiar_texto(
            noticia.get("title") or "no disponible"
        )
        enlace = noticia.get("link") or "no disponible"
        fecha = noticia.get("published") or noticia.get("updated") or "no disponible"

        fuente = "no disponible"
        datos_fuente = noticia.get("source")
        if datos_fuente:
            fuente = datos_fuente.get("title") or "no disponible"
        fuente = fuentes.limpiar_texto(fuente)

        descripcion = fuentes.descripcion_mas_larga(
            noticia, limpiar_descripcion
        )
        descripcion = limpiar_descripcion_noticia(
            titulo, descripcion, fuente, noticia.get("link") or ""
        )
        descripcion = recortar(descripcion, max_descripcion)

        print(f"{indice}. {titulo}")
        print(f"   Fuente: {fuente}")
        print(f"   Fecha: {fecha}")
        print(f"   Enlace: {enlace}")
        if descripcion:
            mostrar_descripcion(f"Descripción: {descripcion}")
        print()


def procesar_tema(tema, dias, maximo, max_descripcion):
    """Consulta un tema y muestra su cabecera y sus noticias."""
    print(f"=== Tema: {tema} ===")

    url = construir_url(tema)
    noticias = obtener_noticias(url, tema)
    noticias = filtrar_por_antigüedad(
        noticias, dias, obtener_fecha=fuentes.fecha_utc
    )

    if not noticias:
        print(f"[{tema}] No hay noticias de los últimos {dias} días.")
        print()
        return

    # El máximo es por tema y se aplica después del filtro por antigüedad.
    mostrar_noticias(noticias[:maximo], max_descripcion)


def preparar_indice_historial(registro):
    """Delega en deduplicacion pasando el reloj actual (compatible con mocks)."""
    return deduplicacion.preparar_indice_historial(registro, ahora=time.time())


def historia_ya_entregada(noticia, registro, indice=None):
    """Delega en deduplicacion pasando el reloj actual (compatible con mocks)."""
    return deduplicacion.historia_ya_entregada(
        noticia, registro, indice, ahora=time.time()
    )


def _entrada_misma_historia(noticia, registro, indice=None):
    """Delega en deduplicacion pasando el reloj actual (compatible con mocks)."""
    return deduplicacion._entrada_misma_historia(
        noticia, registro, indice, ahora=time.time()
    )


def repartir_por_turnos(
    listas_fuente,
    maximo,
    enlaces_vistos,
    titulos_vistos,
    previas=None,
    descartes=None,
    ordenar=True,
):
    """Elige noticias por turnos entre fuentes.

    Devuelve (elegidas, duplicadas, misma_historia): las noticias elegidas, las
    descartadas por repetir enlace o título y las descartadas por contar la
    misma historia que otra ya elegida de la categoría.

    Cada lista ya viene filtrada por fecha, ordenada, sin duplicados internos
    y recortada a --max-fuente. Las fuentes se ordenan por la fecha de su
    noticia más reciente.

    `previas` son noticias ya elegidas antes en la misma categoría (por
    ejemplo, las de los feeds directos cuando se reparten las de los temas):
    no se devuelven ni cuentan para `maximo`, pero sí se comparan para no
    repetirlas.

    `enlaces_vistos` y `titulos_vistos` pueden ser conjuntos de claves o
    diccionarios clave -> noticia; con diccionarios, el detalle sabe con qué
    noticia ya mostrada coincidió una duplicada. Si se pasa la lista
    `descartes`, se añade a ella cada noticia descartada (solo para --detalle).

    Por defecto las elegidas se devuelven ordenadas por fecha; con
    `ordenar=False` se conserva el orden en que se eligieron (el de cada lista).
    """
    listas = [lista for lista in listas_fuente if lista]
    listas.sort(key=lambda lista: lista[0]["fecha"], reverse=True)

    previas = list(previas or [])
    elegidas = []
    duplicadas = 0
    misma_historia_repetida = 0
    enlaces_elegidos = {}
    titulos_elegidos = {}
    for previa in previas:
        clave_e = fuentes.clave_enlace(previa["enlace"])
        clave_t = fuentes.clave_titulo(previa["titulo"])
        if clave_e is not None:
            enlaces_elegidos[clave_e] = previa
        if clave_t is not None:
            titulos_elegidos[clave_t] = previa
    turno = 0

    while len(elegidas) < maximo:
        hubo_candidatas = False
        for lista in listas:
            if turno >= len(lista):
                continue
            hubo_candidatas = True
            noticia = lista[turno]
            enlace = fuentes.clave_enlace(noticia["enlace"])
            titulo = fuentes.clave_titulo(noticia["titulo"])

            if (
                _clave_repetida(enlace, enlaces_vistos, enlaces_elegidos)
                or _clave_repetida(titulo, titulos_vistos, titulos_elegidos)
            ):
                duplicadas += 1
                if descartes is not None:
                    pareja = _pareja_de(
                        enlace, enlaces_elegidos, enlaces_vistos
                    ) or _pareja_de(titulo, titulos_elegidos, titulos_vistos)
                    descartes.append(_descarte("duplicada", noticia, pareja))
                continue

            coincidente = next(
                (
                    otra
                    for otra in previas + elegidas
                    if _misma_historia_noticias(noticia, otra)
                ),
                None,
            )
            if coincidente is not None:
                misma_historia_repetida += 1
                if descartes is not None:
                    descartes.append(
                        _descarte("misma_historia", noticia, coincidente)
                    )
                continue

            if enlace is not None:
                enlaces_elegidos[enlace] = noticia
            if titulo is not None:
                titulos_elegidos[titulo] = noticia
            elegidas.append(noticia)
            if len(elegidas) >= maximo:
                break

        if not hubo_candidatas:
            break
        turno += 1

    if ordenar:
        elegidas.sort(key=lambda noticia: noticia["fecha"], reverse=True)
    return elegidas, duplicadas, misma_historia_repetida


def extra_aislado(nombre, funcion, *argumentos, si_falla=None, **opciones):
    """Prepara un añadido del boletín sin que un error suyo lo cancele entero.

    Si la función lanza algo inesperado (por ejemplo, porque una web cambió de
    formato), se avisa y se devuelve `si_falla`: las noticias salen igual.
    """
    try:
        return funcion(*argumentos, **opciones)
    except Exception as error:
        print(f"Aviso: {nombre} no disponible ({type(error).__name__}: {error})")
        return si_falla


def texto_resultados_de_ayer(hoy=None, descargar=None, mis_seguidos=None):
    """Prepara el mensaje HTML con los resultados del día anterior.

    Junta, por este orden: fútbol (LaLiga, Premier y Champions), la selección
    española de fútbol si jugó, el Real Madrid en la Euroliga y la noche de la
    NBA de los equipos y jugadores seguidos (`mis_seguidos`, de config.json).

    Devuelve el texto o None si no hubo nada que contar. Los fallos se
    muestran como avisos y no detienen el radar.
    """
    if hoy is None:
        hoy = datetime.now().date()
    ayer = hoy - timedelta(days=1)
    argumentos = {} if descargar is None else {"descargar": descargar}
    bloques, avisos = resultados_futbol.resultados_del_dia(ayer, **argumentos)

    bloque, aviso = resultados_futbol.resultado_seleccion(ayer, **argumentos)
    if bloque:
        bloques.append(bloque)
    avisos.extend([aviso] if aviso else [])

    lineas_madrid, aviso = baloncesto.madrid_euroliga(ayer, **argumentos)
    avisos.extend([aviso] if aviso else [])

    mis_seguidos = mis_seguidos or []
    lineas_nba, avisos_nba = baloncesto.noche_nba(
        baloncesto.dia_nba_de_la_noche(hoy),
        seguidos.nombres_de_tipo(mis_seguidos, "jugador"),
        seguidos.nombres_de_tipo(mis_seguidos, "equipo"),
        **argumentos,
    )
    avisos.extend(avisos_nba)

    for aviso in avisos:
        print(f"Aviso: {aviso}")
    extras = [
        ("Euroliga · Real Madrid", lineas_madrid),
        ("NBA · tus jugadores y equipos", lineas_nba),
    ]
    return resultados_futbol.formatear_resultados(ayer, bloques, extras)


def texto_tendencias_de_hoy(descargar=None):
    """Prepara el mensaje HTML con las tendencias de búsqueda en España.

    Devuelve el texto o None si falló la descarga o no hubo tendencias. El
    fallo se muestra como aviso y no detiene el radar.
    """
    argumentos = {} if descargar is None else {"descargar": descargar}
    texto, aviso = tendencias.tendencias_de_hoy(**argumentos)
    if aviso:
        print(f"Aviso: {aviso}")
    return texto


def texto_efemeride_de_hoy(hoy=None, descargar=None):
    """Prepara el mensaje HTML "Tal día como hoy" (deporte o tecnología).

    Devuelve el texto o None si falló la descarga o ese día no hay ninguna
    efeméride de esos temas. El fallo se muestra como aviso.
    """
    argumentos = {} if descargar is None else {"descargar": descargar}
    texto, aviso = efemerides.efemeride_de_hoy(hoy, **argumentos)
    if aviso:
        print(f"Aviso: {aviso}")
    return texto


def ejecutar_porra(argumentos, credenciales, hoy=None, descargar=None):
    """Gestiona la porra semanal: cierra terminados, resume y abre la semana.

    - Martes a domingo: cierra partidos de días anteriores y manda mini-resumen
      si hubo resultados.
    - Lunes (o primer día disponible si falló el lunes): cierra los del domingo,
      manda el Balance Semanal + acumulado de temporada en 3 temáticas
      (Euroliga, Premier League y Resto) y abre todas las encuestas de la semana.

    Solo habla con Telegram con --telegram; en simulación y en terminal muestra
    lo que haría. Los fallos son avisos. Devuelve False solo si no se pudo
    guardar el estado (las encuestas enviadas quedarían sin cerrar).
    """
    if hoy is None:
        hoy = datetime.now().date()
    argumentos_descarga = {} if descargar is None else {"descargar": descargar}
    # Una simulación o --no-guardar no deben mover ni un archivo corrupto.
    guarda_estado = argumentos.telegram and not argumentos.no_guardar
    estado, aviso = porra.cargar(
        argumentos.porra_archivo, apartar_corrupto=guarda_estado
    )
    avisos = [aviso] if aviso else []

    forzar = bool(getattr(argumentos, "porra_forzar_apertura", False))
    toca_abrir = porra.debe_abrir_semana(estado, hoy, forzar=forzar)
    partidos = []
    avisos_partidos = []
    if toca_abrir:
        partidos, avisos_partidos = porra.partidos_de_la_semana(
            hoy, **argumentos_descarga
        )
        avisos.extend(avisos_partidos)

    if not argumentos.telegram:
        for aviso in avisos:
            print(f"Aviso: {aviso}")
        print()
        print(porra.texto_simulacion(estado, partidos, hoy, toca_abrir=toca_abrir))
        return True

    def cerrar(message_id):
        return telegram_envio.cerrar_encuesta(message_id, credenciales)

    def enviar(pregunta, opciones):
        # Misma pausa que entre mensajes, para no superar el ritmo de Telegram.
        time.sleep(1.1)
        return telegram_envio.enviar_encuesta(pregunta, opciones, credenciales)

    cerrados, avisos_cierre = porra.cerrar_pendientes(
        estado, hoy, cerrar, **argumentos_descarga
    )
    avisos.extend(avisos_cierre)

    semana_hoy = porra.semana_iso(hoy)
    semana_previa = estado.get("semana_actual")
    es_cierre_semanal = (
        toca_abrir
        and semana_previa is not None
        and semana_previa.get("semana") != semana_hoy
        and bool(semana_previa.get("resultados"))
    )

    if es_cierre_semanal:
        resumen = porra.formatear_balance_semanal(
            semana_previa, estado, cerrados_hoy=cerrados
        )
    else:
        resumen = porra.formatear_resumen_diario(cerrados, estado)

    resumen_enviado = True
    if resumen:
        try:
            telegram_envio.enviar_mensaje(resumen, credenciales, silencioso=True)
            print("Resumen de la porra enviado")
        except telegram_envio.ErrorTelegram as error:
            resumen_enviado = False
            avisos.append(f"Porra: no se pudo enviar el resumen ({error})")

    if toca_abrir:
        # Si había Balance Semanal de la semana anterior y falló su envío,
        # conservamos semana_actual para no perder sus resultados y reintentar
        # mañana antes de abrir el contador de la semana nueva.
        if resumen_enviado and (
            es_cierre_semanal
            or estado.get("semana_actual") is None
            or estado["semana_actual"].get("semana") != semana_hoy
        ):
            lunes, domingo = porra.rango_semana(hoy)
            adelantados = estado.pop("resultados_adelantados", [])
            estado["semana_actual"] = {
                "semana": semana_hoy,
                "inicio": lunes.isoformat(),
                "fin": domingo.isoformat(),
                # Si el balance anterior salió con retraso, puede que ya se haya
                # cerrado algún partido de la semana nueva.
                "resultados": [
                    r for r in adelantados if r.get("semana") == semana_hoy
                ],
            }

        ya_conocidos = {p.get("id") for p in estado["pendientes"]} | set(
            estado.get("cerradas_ids") or []
        )
        nuevos = [p for p in partidos if p["id"] not in ya_conocidos]
        avisos_apertura = []
        if nuevos:
            cabecera = porra.formatear_cabecera_apertura(nuevos, hoy)
            if cabecera:
                time.sleep(1.1)
                try:
                    telegram_envio.enviar_mensaje(
                        cabecera, credenciales, silencioso=True
                    )
                except telegram_envio.ErrorTelegram as error:
                    avisos.append(
                        f"Porra: no se pudo enviar la cabecera semanal ({error})"
                    )
            avisos_apertura = porra.abrir_encuestas(estado, nuevos, enviar, hoy)
            avisos.extend(avisos_apertura)

        # Solo marcamos la semana como abierta si no falló ninguna descarga,
        # envío de encuestas ni el Balance Semanal previo: así, si falló algo
        # el lunes, el martes se rescata lo que faltó sin duplicar encuestas.
        if (
            not avisos_partidos
            and not avisos_apertura
            and (not es_cierre_semanal or resumen_enviado)
        ):
            estado["ultima_semana_abierta"] = semana_hoy

    print(f"Porra: {len(estado['pendientes'])} encuestas abiertas")
    for aviso in avisos:
        print(f"Aviso: {aviso}")

    if argumentos.no_guardar:
        return True
    return porra.guardar(estado, argumentos.porra_archivo)


def anadir_mensaje_resultados(mensajes, texto, categoria="resultados"):
    """Inserta un mensaje extra (resultados o tendencias) antes del resumen.

    No es obligatorio: si falla su envío, las noticias se siguen registrando
    en el historial. No lleva noticias, así que tampoco se registra.
    `categoria` solo identifica el mensaje ("resultados" o "tendencias").
    """
    if not texto:
        return mensajes
    mensaje = {
        "tipo": "texto",
        "categoria": categoria,
        "noticias": [],
        "texto": texto,
        "obligatoria": False,
    }
    posicion = len(mensajes)
    if mensajes and mensajes[-1].get("tipo") == "resumen":
        posicion -= 1
    mensajes.insert(posicion, mensaje)
    return mensajes


def anadir_mensajes_secciones(mensajes, nuevos):
    """Inserta los mensajes de las secciones (boletín, fotos y quiz) antes del
    resumen final. Son opcionales: si fallan, no impiden registrar noticias.
    """
    if not nuevos:
        return mensajes
    posicion = len(mensajes)
    if mensajes and mensajes[-1].get("tipo") == "resumen":
        posicion -= 1
    mensajes[posicion:posicion] = list(nuevos)
    return mensajes


def enlazar_portada(mensajes, resultados, radar, credenciales, momento, dia):
    """Edita la portada ya enviada para que su índice lleve a cada categoría.

    Es un adorno: si algo falla, la portada se queda sin enlaces y ya está.
    """
    portada, enviada = mensajes[0], resultados[0]
    enlaces = portada_telegram.enlaces_a_mensajes(
        credenciales.get("TELEGRAM_CHAT_ID"), resultados
    )
    if not enviada.get("message_id") or not enlaces:
        return
    try:
        telegram_envio.editar_mensaje(
            enviada["message_id"],
            portada_telegram.texto(radar, mensajes, momento, dia, enlaces),
            credenciales,
            botones=portada.get("botones"),
        )
        print("Portada enlazada")
    except telegram_envio.ErrorTelegram as error:
        print(f"Aviso: no se pudo enlazar la portada ({error})")


def ejecutar_secciones(argumentos, datos_config, radar, registro, mis_seguidos):
    """Ejecuta las secciones enchufables pedidas con --secciones.

    Devuelve (resultados, mensajes de Telegram). Los avisos se imprimen y
    nunca detienen el radar.
    """
    disponibles, problemas = motor_secciones.descubrir()
    ctx = motor_secciones.crear_contexto(
        momento=argumentos.momento,
        opciones=motor_secciones.opciones_de_config(datos_config),
        radar=radar,
        registro=registro,
        mis_seguidos=mis_seguidos,
    )
    elegidas, problemas_seleccion = motor_secciones.seleccionar(
        disponibles,
        argumentos.secciones,
        ctx["momento"],
        ctx["hoy"],
        motor_secciones.desactivadas_de_config(datos_config),
    )
    for problema in problemas + problemas_seleccion:
        print(f"Aviso: {problema}")
    print(
        f"Secciones ({ctx['momento']}): "
        + (", ".join(m.ID for m in elegidas) or "ninguna")
    )
    resultados_secciones, avisos = motor_secciones.ejecutar(elegidas, ctx)
    for aviso in avisos:
        print(f"Aviso: sección {aviso}")
    return resultados_secciones, motor_secciones.a_mensajes(resultados_secciones)


def procesar_fuente(
    fuente,
    categoria,
    dias,
    maximo,
    limpiar,
    registro,
    detalle=False,
    indice=None,
    cache_http=None,
):
    """Descarga una fuente y devuelve un diccionario con el resultado.

    Claves:
    - "noticias": las noticias elegidas de la fuente, ya recortadas.
    - "sin_fecha", "excluidas", "ya_vistas", "duplicadas" y "contenido":
      cuántas se omitieron por cada motivo ("contenido" son las descartadas
      por los filtros de contenido).
    - "dormida": None, o {"fuente", "dias"} si la entrada más reciente supera
      DIAS_FUENTE_DORMIDA días.
    - "motivo": None si la fuente se procesó bien, o el texto del fallo.
    - "descartes": solo con `detalle=True`; lista de noticias descartadas por
      duplicadas o por contar la misma historia que una del historial, cada
      una con la noticia con la que coincidió.

    `indice` es el resultado de preparar_indice_historial(registro); si hay
    historial y no se pasa, se prepara aquí. construir_radar lo prepara una
    sola vez y lo comparte entre todas las fuentes.

    Si se pasa `cache_http` (ver cache_feeds.py), se envían If-None-Match e
    If-Modified-Since; un HTTP 304 devuelve 0 noticias y sin error.
    """
    resultado = {
        "noticias": [],
        "sin_fecha": 0,
        "excluidas": 0,
        "ya_vistas": 0,
        "duplicadas": 0,
        "contenido": 0,
        "dormida": None,
        "motivo": None,
    }

    descartes = [] if detalle else None
    if detalle:
        resultado["descartes"] = descartes

    if cache_http is not None and not fuente.get("google_news"):
        etag, last_modified = cache_feeds.obtener(
            cache_http, fuente["url"], dias=dias
        )
        feed, motivo, meta = fuentes.descargar_feed_condicional(
            fuente["url"], etag=etag, last_modified=last_modified
        )
        resultado["cache_meta"] = meta
        if meta.get("sin_cambios"):
            resultado["sin_cambios"] = True
            return resultado
    else:
        feed, motivo = fuentes.descargar_feed(fuente["url"])
    if feed is None:
        resultado["motivo"] = motivo
        return resultado

    if fuente.get("google_news"):
        noticias = [
            fuentes.normalizar_entrada_google_news(
                entrada, categoria, fuente["tipo"], fuente["idioma"], limpiar
            )
            for entrada in feed.entries
        ]
    else:
        noticias = [
            fuentes.normalizar_entrada(
                entrada,
                fuente["nombre"],
                categoria,
                fuente["tipo"],
                fuente["idioma"],
                limpiar,
            )
            for entrada in feed.entries
        ]
    for noticia in noticias:
        noticia["descripcion"] = limpiar_descripcion_noticia(
            fuentes.limpiar_texto(noticia["titulo"]),
            noticia["descripcion"],
            noticia["fuente"],
            noticia["enlace"],
        )
    resultado["sin_fecha"] = sum(
        1 for noticia in noticias if noticia["fecha"] is None
    )

    # Se mira la entrada más reciente antes de filtrar por --dias, para saber
    # si la fuente sigue publicando. Sin ninguna fecha válida no se puede saber.
    fechas = [
        noticia["fecha"] for noticia in noticias if noticia["fecha"] is not None
    ]
    if fechas:
        segundos = time.time() - max(fechas)
        if segundos > DIAS_FUENTE_DORMIDA * 86400:
            resultado["dormida"] = {
                "fuente": fuente["nombre"],
                "dias": int(segundos // 86400),
            }

    noticias = filtrar_por_antigüedad(noticias, dias)

    # Los filtros editoriales se aplican antes de los topes por fuente y del
    # historial: una noticia descartada no debe consumir un hueco ni marcarse
    # como vista.
    total_antes = len(noticias)
    noticias = [
        noticia
        for noticia in noticias
        if motivo_descarte_contenido(noticia) is None
    ]
    resultado["contenido"] = total_antes - len(noticias)

    # Orden: contenido, excluidas, ya vistas, orden, duplicados y recorte.
    excluir = fuente.get("excluir")
    temas_excluir = fuente.get("temas_excluir")
    total_antes = len(noticias)
    noticias = [
        noticia
        for noticia in noticias
        if not esta_excluida(noticia, excluir)
        and not coincide_titulo_o_medio(noticia, temas_excluir)
    ]
    resultado["excluidas"] = total_antes - len(noticias)

    if registro is not None:
        if indice is None:
            indice = preparar_indice_historial(registro)
        total_antes = len(noticias)
        pendientes = []
        for noticia in noticias:
            if historial.esta_vista(noticia, registro, indice):
                continue
            entrada = _entrada_misma_historia(noticia, registro, indice)
            if entrada is not None:
                if descartes is not None:
                    descartes.append(_descarte("historial", noticia, entrada))
                continue
            pendientes.append(noticia)
        noticias = pendientes
        resultado["ya_vistas"] = total_antes - len(noticias)

    # Los feeds directos se ordenan por fecha; la fuente de temas puede
    # conservar el orden de relevancia de Google News.
    if not fuente.get("conservar_orden"):
        noticias.sort(key=lambda noticia: noticia["fecha"], reverse=True)

    total_antes = len(noticias)
    noticias = quitar_duplicadas(noticias, set(), set(), descartes)
    resultado["duplicadas"] = total_antes - len(noticias)

    # "max" de la fuente anula --max-fuente solo para esa fuente.
    maximo_fuente = fuente.get("max", maximo)
    if cache_http is not None:
        resultado["quedan_pendientes"] = len(noticias) > maximo_fuente
    resultado["noticias"] = noticias[:maximo_fuente]
    return resultado


# Concurrencia controlada por dominio al descargar feeds en el radar:
# varios dominios distintos se descargan en paralelo, pero las peticiones al
# mismo host siempre van en serie y espaciadas para no saturar servidores.
TRABAJADORES_DESCARGA = 6
PAUSA_POR_HOST = 1.0
PAUSA_GOOGLE_NEWS = 2.0


def _host_de_url(url):
    """Devuelve el host en minúsculas (sin 'www.') para agrupar por servidor."""
    if not isinstance(url, str):
        return ""
    try:
        host = (urllib.parse.urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return host


def _pausa_de(host):
    """Segundos entre dos peticiones al mismo servidor."""
    return PAUSA_GOOGLE_NEWS if host == HOST_GOOGLE_NEWS else PAUSA_POR_HOST


def _procesar_lote_host(
    host, tareas, dias, max_fuente, registro, detalle, indice, cache_http=None
):
    """Descarga en orden todas las fuentes de un mismo host con pausa entre ellas.

    Al agrupar por host y ejecutar un trabajador por dominio se evitan
    peticiones simultáneas al mismo servidor sin necesidad de bloqueos, y se
    conserva el orden determinista de consulta para cada dominio.
    """
    pausa = _pausa_de(host)
    resultados = {}
    for posicion, (clave, categoria_id, fuente, es_temas) in enumerate(tareas):
        if posicion:
            time.sleep(pausa)
        datos = procesar_fuente(
            fuente,
            categoria_id,
            dias,
            max_fuente,
            limpiar_descripcion,
            registro,
            detalle=detalle,
            indice=indice,
            cache_http=cache_http,
        )
        if es_temas and _motivo_es_limite_de_peticiones(datos["motivo"]):
            # Un único reintento tras una pausa; no cuenta como otra fuente.
            time.sleep(ESPERA_REINTENTO_429)
            datos = procesar_fuente(
                fuente,
                categoria_id,
                dias,
                max_fuente,
                limpiar_descripcion,
                registro,
                detalle=detalle,
                indice=indice,
                cache_http=cache_http,
            )
        resultados[clave] = datos
    return resultados


def construir_radar(
    categorias,
    dias,
    max_fuente,
    max_categoria,
    registro,
    usar_temas=True,
    detalle=False,
    trabajadores=TRABAJADORES_DESCARGA,
    cache_http=None,
):
    """Calcula el radar y devuelve los datos, sin imprimir ni guardar nada.

    El historial solo se consulta con esta_vista; no se modifica aquí. La
    descripción de cada noticia se devuelve ya limpia (sin coletillas, título
    repetido ni texto vacío): el recorte a --descripcion es responsabilidad de
    la presentación.

    Las descargas de distintos servidores se ejecutan en paralelo (hasta
    `trabajadores` hilos), manteniendo las peticiones al mismo host en serie y
    espaciadas (PAUSA_POR_HOST; PAUSA_GOOGLE_NEWS para Google News). El reparto
    por turnos, la deduplicación, los avisos y las dormidas se ensamblan
    después en el orden exacto de `config.json`.

    Si `usar_temas` es True, cada categoría con "temas" consulta además Google
    News. Esas noticias se añaden al final de la categoría, sin quitar huecos a
    los feeds directos: hasta "temas_max" extra (por defecto
    TEMAS_MAX_POR_DEFECTO), y solo si no repiten una noticia ya elegida.

    Con `detalle=True`, cada categoría incluye además "descartes": las noticias
    descartadas por duplicadas o por contar la misma historia, con la noticia
    con la que coincidieron. Sin `detalle`, esa clave no existe.
    """
    total_fuentes = 0
    total_errores = 0
    # Diccionarios clave -> noticia (se usan como conjuntos de claves); así el
    # detalle sabe con qué noticia ya mostrada coincidió una duplicada.
    enlaces_mostrados = {}
    titulos_mostrados = {}
    # Noticias ya elegidas en categorías anteriores de esta ejecución: se
    # comparan para no repetir la misma historia entre categorías.
    elegidas_anteriores = []
    resultado = []
    avisos = []
    dormidas = []
    # Se prepara una sola vez por ejecución y se comparte entre las fuentes,
    # en lugar de recorrer el historial entero por cada noticia candidata.
    indice = None
    if registro is not None:
        indice = preparar_indice_historial(registro)

    # Fase 1: recoger todas las fuentes a consultar y agruparlas por host.
    fuentes_temas_por_cat = {}
    lotes_por_host = {}
    for categoria_id, categoria in categorias.items():
        for idx_fuente, fuente in enumerate(categoria["fuentes"]):
            clave = (categoria_id, "fuente", idx_fuente)
            host = _host_de_url(fuente["url"])
            lotes_por_host.setdefault(host, []).append(
                (clave, categoria_id, fuente, False)
            )
            total_fuentes += 1

        fuente_temas = fuente_de_temas(categoria) if usar_temas else None
        fuentes_temas_por_cat[categoria_id] = fuente_temas
        if fuente_temas is not None:
            clave = (categoria_id, "temas", 0)
            host = _host_de_url(fuente_temas["url"])
            lotes_por_host.setdefault(host, []).append(
                (clave, categoria_id, fuente_temas, True)
            )
            total_fuentes += 1

    datos_por_tarea = {}
    if trabajadores <= 1 or len(lotes_por_host) <= 1:
        for host, tareas in lotes_por_host.items():
            datos_por_tarea.update(
                _procesar_lote_host(
                    host,
                    tareas,
                    dias,
                    max_fuente,
                    registro,
                    detalle,
                    indice,
                    cache_http=cache_http,
                )
            )
    else:
        max_hilos = min(trabajadores, len(lotes_por_host))
        # Primero los lotes con más pausas (Google News): son los que marcan
        # cuánto tarda todo, y si esperan a tener hilo libre lo alargan.
        lotes = sorted(
            lotes_por_host.items(),
            key=lambda lote: len(lote[1]) * _pausa_de(lote[0]),
            reverse=True,
        )
        with concurrent.futures.ThreadPoolExecutor(
            max_workers=max_hilos
        ) as ejecutor:
            futuros = [
                ejecutor.submit(
                    _procesar_lote_host,
                    host,
                    tareas,
                    dias,
                    max_fuente,
                    registro,
                    detalle,
                    indice,
                    cache_http,
                )
                for host, tareas in lotes
            ]
            for futuro in futuros:
                datos_por_tarea.update(futuro.result())

    # Fase 2: ensamblar categorías en el orden exacto de config.json.
    # Anotamos qué fuentes dejaron candidatas válidas fuera por tope de fuente
    # o de categoría (o están dormidas) para no silenciarlas con HTTP 304 en la
    # ejecución siguiente.
    fuentes_no_cacheables = set()
    for categoria_id, categoria in categorias.items():
        listas_fuente = []
        fuentes_directas_ok = []
        sin_fecha = 0
        excluidas = 0
        ya_vistas = 0
        duplicadas = 0
        contenido = 0
        descartes_categoria = []
        # None desactiva la recogida de descartes (comportamiento normal).
        descartes_entre_fuentes = descartes_categoria if detalle else None

        for idx_fuente, fuente in enumerate(categoria["fuentes"]):
            clave_tarea = (categoria_id, "fuente", idx_fuente)
            datos = datos_por_tarea[clave_tarea]
            if datos["motivo"]:
                total_errores += 1
                avisos.append(
                    {
                        "categoria": categoria_id,
                        "fuente": fuente["nombre"],
                        "motivo": datos["motivo"],
                    }
                )
                continue

            sin_fecha += datos["sin_fecha"]
            excluidas += datos["excluidas"]
            ya_vistas += datos["ya_vistas"]
            duplicadas += datos["duplicadas"]
            contenido += datos["contenido"]
            listas_fuente.append(datos["noticias"])
            fuentes_directas_ok.append((clave_tarea, datos))
            descartes_categoria.extend(datos.get("descartes", []))
            if datos["dormida"]:
                dormidas.append(
                    {"categoria": categoria_id, **datos["dormida"]}
                )
                fuentes_no_cacheables.add(clave_tarea)
            if datos.get("quedan_pendientes"):
                fuentes_no_cacheables.add(clave_tarea)

        limite_categoria = min(
            categoria.get("max", max_categoria), max_categoria
        )
        elegidas, entre_fuentes, misma_historia_repetida = repartir_por_turnos(
            listas_fuente,
            limite_categoria,
            enlaces_mostrados,
            titulos_mostrados,
            previas=elegidas_anteriores,
            descartes=descartes_entre_fuentes,
        )
        duplicadas += entre_fuentes

        if len(elegidas) >= limite_categoria:
            ids_elegidas = {id(noticia) for noticia in elegidas}
            for clave_tarea, datos in fuentes_directas_ok:
                if any(id(n) not in ids_elegidas for n in datos["noticias"]):
                    fuentes_no_cacheables.add(clave_tarea)

        fuente_temas = fuentes_temas_por_cat[categoria_id]
        if fuente_temas is not None:
            datos = datos_por_tarea[(categoria_id, "temas", 0)]
            if datos["motivo"]:
                total_errores += 1
                avisos.append(
                    {
                        "categoria": categoria_id,
                        "fuente": fuente_temas["nombre"],
                        "motivo": datos["motivo"],
                    }
                )
            else:
                sin_fecha += datos["sin_fecha"]
                excluidas += datos["excluidas"]
                ya_vistas += datos["ya_vistas"]
                duplicadas += datos["duplicadas"]
                contenido += datos["contenido"]
                descartes_categoria.extend(datos.get("descartes", []))

                # Las de los temas se reparten aparte y después de las
                # directas, comparándolas con ellas para no repetir.
                extras, entre_temas, historia_temas = repartir_por_turnos(
                    [datos["noticias"]],
                    categoria.get("temas_max", TEMAS_MAX_POR_DEFECTO),
                    enlaces_mostrados,
                    titulos_mostrados,
                    previas=elegidas_anteriores + elegidas,
                    descartes=descartes_entre_fuentes,
                    ordenar=not fuente_temas["conservar_orden"],
                )
                duplicadas += entre_temas
                misma_historia_repetida += historia_temas
                elegidas = elegidas + extras

        # Solo las noticias elegidas cuentan como vistas para las siguientes
        # categorías; los conjuntos viven en memoria durante esta ejecución.
        for noticia in elegidas:
            clave_enlace = fuentes.clave_enlace(noticia["enlace"])
            clave_titulo = fuentes.clave_titulo(noticia["titulo"])
            if clave_enlace is not None:
                enlaces_mostrados[clave_enlace] = noticia
            if clave_titulo is not None:
                titulos_mostrados[clave_titulo] = noticia
        elegidas_anteriores.extend(elegidas)

        datos_categoria = {
            "id": categoria_id,
            "titulo": categoria["titulo"],
            "noticias": elegidas,
            "omitidas": {
                "sin_fecha": sin_fecha,
                "excluidas": excluidas,
                "duplicadas": duplicadas,
                "ya_vistas": ya_vistas,
                "contenido": contenido,
                "misma_historia": misma_historia_repetida,
            },
        }
        if detalle:
            datos_categoria["descartes"] = descartes_categoria
        resultado.append(datos_categoria)

    # Actualizamos la caché HTTP tras el reparto: solo se cachean las fuentes
    # directas activas cuyas noticias elegibles ya salieron todas. Si quedaron
    # noticias pendientes por tope (o está dormida), se borra su entrada para
    # que la siguiente ejecución vuelva a leer el feed y sigan rotando.
    if cache_http is not None:
        cambio_cache = False
        for tareas in lotes_por_host.values():
            for clave, _cat, fuente, es_temas in tareas:
                if es_temas or fuente.get("google_news"):
                    continue
                datos = datos_por_tarea[clave]
                if datos["motivo"]:
                    continue
                if clave in fuentes_no_cacheables:
                    if cache_feeds.eliminar(cache_http, fuente["url"]):
                        cambio_cache = True
                    continue
                meta = datos.get("cache_meta") or {}
                if meta.get("etag") or meta.get("last_modified"):
                    if cache_feeds.actualizar(
                        cache_http,
                        fuente["url"],
                        etag=meta.get("etag"),
                        last_modified=meta.get("last_modified"),
                        sin_cambios=bool(meta.get("sin_cambios")),
                        dias=dias,
                    ):
                        cambio_cache = True
        if cambio_cache:
            cache_http["_modificada"] = True

    return {
        "categorias": resultado,
        "resumen": {
            "fuentes_consultadas": total_fuentes,
            "con_error": total_errores,
        },
        "avisos": avisos,
        # Fuentes que descargan bien pero no publican hace tiempo. No son
        # errores: no cuentan en "con_error" ni cambian el código de salida.
        "dormidas": dormidas,
    }


def _todas_las_fuentes_fallaron(radar):
    """Indica si se consultaron fuentes y todas terminaron con error."""
    resumen = radar["resumen"]
    return (
        resumen["fuentes_consultadas"] > 0
        and resumen["con_error"] == resumen["fuentes_consultadas"]
    )


def _hay_fallos_obligatorios(resultados):
    """Indica si algún mensaje obligatorio de Telegram falló."""
    return any(
        resultado.get("obligatoria", True) and not resultado.get("ok")
        for resultado in resultados
    )


def main():
    """Decide entre el modo temas y el modo radar.

    Devuelve 0 si la ejecución termina correctamente y 1 si hay un error
    controlado que debe hacer fallar al workflow.
    """
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")

    parser = argparse.ArgumentParser(
        description=(
            "Muestra noticias de Google News RSS por temas o, sin temas, "
            "las de las categorías de config.json."
        )
    )
    parser.add_argument(
        "temas",
        nargs="*",
        help="tema o temas a buscar; si se omiten, se ejecuta el modo radar",
    )
    parser.add_argument(
        "--config",
        dest="config",
        default="config.json",
        metavar="RUTA",
        help="archivo de configuración de categorías (por defecto: config.json)",
    )
    parser.add_argument(
        "--max",
        dest="maximo",
        type=int,
        default=10,
        metavar="N",
        help="máximo de noticias por tema (por defecto: 10)",
    )
    parser.add_argument(
        "--dias",
        dest="dias",
        type=int,
        default=7,
        metavar="N",
        help="solo muestra noticias de los últimos N días (por defecto: 7)",
    )
    parser.add_argument(
        "--categoria",
        dest="categoria",
        metavar="ID",
        help="limita el radar a una categoría (solo modo radar)",
    )
    parser.add_argument(
        "--max-fuente",
        dest="max_fuente",
        type=int,
        default=3,
        metavar="N",
        help="máximo de noticias por fuente en el radar (por defecto: 3)",
    )
    parser.add_argument(
        "--max-categoria",
        dest="max_categoria",
        type=int,
        default=8,
        metavar="N",
        help="máximo de noticias por categoría en el radar (por defecto: 8)",
    )
    parser.add_argument(
        "--descripcion",
        dest="descripcion",
        type=int,
        default=400,
        metavar="N",
        help="máximo de caracteres por descripción (por defecto: 400)",
    )
    parser.add_argument(
        "--imagenes",
        dest="imagenes",
        type=int,
        default=None,
        metavar="N",
        help=(
            "máximo de noticias con foto por categoría en Telegram "
            "(por defecto: todas; 0 desactiva las fotos)"
        ),
    )
    parser.add_argument(
        "--historial",
        dest="historial",
        default=historial.RUTA_POR_DEFECTO,
        metavar="RUTA",
        help=(
            "carpeta del historial del radar, con un archivo por mes "
            "(por defecto: datos/historial)"
        ),
    )
    parser.add_argument(
        "--sin-historial",
        dest="sin_historial",
        action="store_true",
        help="ignora el historial y no lo guarda (solo modo radar)",
    )
    parser.add_argument(
        "--cache-feeds",
        dest="cache_feeds",
        default=cache_feeds.RUTA_POR_DEFECTO,
        metavar="RUTA",
        help=(
            "caché HTTP condicional (ETag/Last-Modified) de los feeds "
            "(por defecto: datos/cache_feeds.json)"
        ),
    )
    parser.add_argument(
        "--sin-cache",
        dest="sin_cache",
        action="store_true",
        help="desactiva la caché HTTP condicional de feeds (solo modo radar)",
    )
    parser.add_argument(
        "--sin-temas",
        dest="sin_temas",
        action="store_true",
        help=(
            "no consulta Google News con los temas de cada categoría "
            "(solo modo radar)"
        ),
    )
    parser.add_argument(
        "--detalle",
        dest="detalle",
        action="store_true",
        help=(
            "lista las noticias descartadas por duplicadas y por misma "
            "historia, con la noticia con la que coincidieron (solo modo radar)"
        ),
    )
    parser.add_argument(
        "--resultados",
        dest="resultados",
        action="store_true",
        help=(
            "añade los resultados de ayer (LaLiga, Premier League, Champions, "
            "selección española, Euroliga Real Madrid y NBA seguidos; solo modo radar)"
        ),
    )
    parser.add_argument(
        "--tendencias",
        dest="tendencias",
        action="store_true",
        help=(
            "añade las 5 búsquedas en tendencia en España según Google Trends "
            "(solo modo radar)"
        ),
    )
    parser.add_argument(
        "--efemeride",
        dest="efemeride",
        action="store_true",
        help=(
            "añade una efeméride de deporte o tecnología de la Wikipedia "
            "(\"Tal día como hoy\"; solo modo radar)"
        ),
    )
    parser.add_argument(
        "--porra",
        dest="porra",
        action="store_true",
        help=(
            "porra semanal en 3 temáticas (Euroliga Real Madrid, Premier League "
            "y Resto): cierra encuestas terminadas y abre la semana los lunes "
            "(solo modo radar)"
        ),
    )
    parser.add_argument(
        "--porra-forzar-apertura",
        dest="porra_forzar_apertura",
        action="store_true",
        help="fuerza la comprobación de apertura semanal de la porra",
    )
    parser.add_argument(
        "--porra-archivo",
        dest="porra_archivo",
        default=porra.RUTA_POR_DEFECTO,
        metavar="RUTA",
        help="estado de la porra (por defecto: datos/porra.json)",
    )
    parser.add_argument(
        "--secciones",
        dest="secciones",
        default="",
        metavar="LISTA",
        help=(
            "secciones extra del boletín: 'auto' (las que tocan a esta hora), "
            "'todas' o IDs separados por comas (ver --listar-secciones)"
        ),
    )
    parser.add_argument(
        "--momento",
        dest="momento",
        choices=motor_secciones.MOMENTOS,
        default=None,
        help="fuerza el momento del día para --secciones auto (por defecto, la hora)",
    )
    parser.add_argument(
        "--listar-secciones",
        dest="listar_secciones",
        action="store_true",
        help="muestra las secciones disponibles y cuándo salen, y termina",
    )
    parser.add_argument(
        "--solo-secciones",
        dest="solo_secciones",
        action="store_true",
        help=(
            "no descarga noticias: solo ejecuta las secciones pedidas "
            "(útil para probarlas; implica --sin-historial)"
        ),
    )
    parser.add_argument(
        "--web",
        dest="web",
        default=None,
        metavar="CARPETA",
        help=(
            "genera la web estática del periódico (portada, hemeroteca, feed "
            "Atom y minijuego) en CARPETA al terminar"
        ),
    )
    parser.add_argument(
        "--no-guardar",
        dest="no_guardar",
        action="store_true",
        help="filtra con el historial pero no lo guarda (solo modo radar)",
    )
    parser.add_argument(
        "--telegram",
        dest="telegram",
        action="store_true",
        help=(
            "envía el radar por Telegram (solo modo radar; requiere "
            "credenciales locales o variables de entorno)"
        ),
    )
    parser.add_argument(
        "--telegram-simular",
        dest="telegram_simular",
        action="store_true",
        help=(
            "muestra el radar formateado para Telegram sin enviarlo "
            "(solo modo radar)"
        ),
    )
    argumentos = parser.parse_args()

    if argumentos.listar_secciones:
        disponibles, problemas = motor_secciones.descubrir()
        print(motor_secciones.listar(disponibles))
        for problema in problemas:
            print(f"Aviso: {problema}")
        return 1 if problemas else 0

    if argumentos.telegram and argumentos.telegram_simular:
        print("--telegram y --telegram-simular no se pueden usar juntos.")
        return 1

    if argumentos.maximo <= 0:
        print("El número máximo de noticias debe ser mayor que cero.")
        return 1
    if argumentos.dias <= 0:
        print("El número de días debe ser mayor que cero.")
        return 1
    if argumentos.max_fuente <= 0:
        print("El número máximo por fuente debe ser mayor que cero.")
        return 1
    if argumentos.max_categoria <= 0:
        print("El número máximo por categoría debe ser mayor que cero.")
        return 1
    if argumentos.descripcion <= 0:
        print("El número de caracteres por descripción debe ser mayor que cero.")
        return 1
    if argumentos.imagenes is not None and argumentos.imagenes < 0:
        print("El número de imágenes por categoría no puede ser negativo.")
        return 1

    # Con temas se mantiene el comportamiento original de Google News.
    if argumentos.temas:
        for tema in argumentos.temas:
            procesar_tema(
                tema, argumentos.dias, argumentos.maximo, argumentos.descripcion
            )
        return 0

    datos = cargar_config(argumentos.config)
    if datos is None:
        return 1

    categorias = validar_config(datos, argumentos.config)
    if categorias is None:
        return 1

    # Jugadores y equipos seguidos: marcan noticias con ⭐ y se buscan en la
    # NBA de la noche anterior. Es una clave opcional de config.json.
    mis_seguidos, problema = seguidos.validar_seguidos(datos)
    if problema:
        print(f"En '{argumentos.config}', {problema}.")
        return 1

    if argumentos.categoria:
        if argumentos.categoria not in categorias:
            print(
                f"No existe la categoría '{argumentos.categoria}' en "
                f"'{argumentos.config}'."
            )
            return 1
        categorias = {
            argumentos.categoria: categorias[argumentos.categoria]
        }

    credenciales = None
    if argumentos.telegram:
        try:
            credenciales = telegram_envio.leer_credenciales()
        except telegram_envio.ErrorTelegram as error:
            print(
                error.args[0]
                if error.args
                else "No se pudieron leer las credenciales de Telegram."
            )
            return 1

    if argumentos.solo_secciones:
        argumentos.sin_historial = True
        argumentos.no_guardar = True
        if not argumentos.secciones:
            argumentos.secciones = "todas"

    if argumentos.sin_historial:
        registro = None
        cache_http = None
    else:
        registro = historial.cargar(argumentos.historial)
        cache_http = (
            None
            if argumentos.sin_cache
            else cache_feeds.cargar(argumentos.cache_feeds)
        )

    noticias_entregadas = None
    resultados = []
    porra_guardada = True
    porra_fallo = False
    try:
        extra_radar = (
            {"cache_http": cache_http} if cache_http is not None else {}
        )
        if argumentos.solo_secciones:
            # Radar vacío: solo interesan las secciones.
            radar = {
                "categorias": [],
                "resumen": {"fuentes_consultadas": 0, "con_error": 0},
                "avisos": [],
                "dormidas": [],
            }
        else:
            radar = construir_radar(
                categorias,
                argumentos.dias,
                argumentos.max_fuente,
                argumentos.max_categoria,
                registro,
                usar_temas=not argumentos.sin_temas,
                detalle=argumentos.detalle,
                **extra_radar,
            )
        seguidos.marcar_radar(radar, mis_seguidos)
        if argumentos.telegram or argumentos.telegram_simular:
            mostrar_avisos(radar)
            mostrar_dormidas(radar)
            mostrar_descartes(radar)
        if not argumentos.solo_secciones and _todas_las_fuentes_fallaron(radar):
            print(
                "Todas las fuentes fallaron; no se enviará ni se guardará nada."
            )
            return 1
        # Los resultados y las tendencias se piden después de comprobar las
        # fuentes: si todo falló no se envía nada, tampoco estos mensajes.
        texto_resultados = None
        if argumentos.resultados:
            texto_resultados = extra_aislado(
                "resultados", texto_resultados_de_ayer, mis_seguidos=mis_seguidos
            )
        texto_tendencias = None
        if argumentos.tendencias:
            texto_tendencias = extra_aislado("tendencias", texto_tendencias_de_hoy)
        texto_efemeride = None
        if argumentos.efemeride:
            texto_efemeride = extra_aislado("efeméride", texto_efemeride_de_hoy)
        # Mensajes extra, en el orden en que se envían antes del resumen.
        extras = [
            (texto_resultados, "resultados"),
            (texto_tendencias, "tendencias"),
            (texto_efemeride, "efemeride"),
        ]
        resultados_secciones, mensajes_secciones = [], []
        if argumentos.secciones:
            resultados_secciones, mensajes_secciones = extra_aislado(
                "secciones", ejecutar_secciones,
                argumentos, datos, radar, registro, mis_seguidos,
                si_falla=([], []),
            )
        # Portada con el índice de la edición (opcional, en config.json). El
        # boletín de noche que sale de madrugada es del día anterior.
        opciones_portada = portada_telegram.opciones(datos)
        contexto = motor_secciones.crear_contexto(momento=argumentos.momento)
        momento, dia = contexto["momento"], contexto["hoy"]
        if argumentos.telegram:
            mensajes = formato_telegram.formatear_radar(
                radar,
                argumentos.descripcion,
                hace_cuanto,
                argumentos.imagenes,
            )
            for texto_extra, categoria_extra in extras:
                anadir_mensaje_resultados(mensajes, texto_extra, categoria_extra)
            anadir_mensajes_secciones(mensajes, mensajes_secciones)
            if argumentos.solo_secciones:
                # Sin noticias, el resumen de fuentes no aporta nada.
                mensajes = [m for m in mensajes if m.get("tipo") != "resumen"]
            elif opciones_portada:
                mensajes.insert(0, portada_telegram.crear(
                    radar, mensajes, momento, dia, opciones_portada["web"]
                ))
            # turnos.py busca esta línea: sin ella consta que no salió nada y el
            # boletín se puede reintentar sin miedo a repetirlo.
            print("Empieza el envío", flush=True)
            resultados = telegram_envio.enviar_mensajes(
                mensajes, credenciales
            )
            for numero, resultado in enumerate(resultados, start=1):
                if resultado["ok"]:
                    print(f"Mensaje {numero}/{len(resultados)} enviado")
                else:
                    print(
                        f"Mensaje {numero}/{len(resultados)} no enviado: "
                        f"{resultado['error']}"
                    )
            noticias_entregadas = telegram_envio.noticias_entregadas(
                mensajes, resultados
            )
            if mensajes and mensajes[0].get("tipo") == "portada":
                enlazar_portada(
                    mensajes, resultados, radar, credenciales, momento, dia
                )
        elif argumentos.telegram_simular:
            mensajes = formato_telegram.formatear_radar(
                radar,
                argumentos.descripcion,
                hace_cuanto,
                argumentos.imagenes,
            )
            for texto_extra, categoria_extra in extras:
                anadir_mensaje_resultados(mensajes, texto_extra, categoria_extra)
            anadir_mensajes_secciones(mensajes, mensajes_secciones)
            if argumentos.solo_secciones:
                # Sin noticias, el resumen de fuentes no aporta nada.
                mensajes = [m for m in mensajes if m.get("tipo") != "resumen"]
            elif opciones_portada:
                mensajes.insert(0, portada_telegram.crear(
                    radar, mensajes, momento, dia, opciones_portada["web"]
                ))
            for numero, mensaje in enumerate(mensajes, start=1):
                tipo = mensaje.get("tipo", "texto")
                if tipo == "encuesta":
                    encuesta = mensaje.get("encuesta") or {}
                    print(f"--- Mensaje {numero}/{len(mensajes)} (encuesta) ---")
                    print(f"❓ {encuesta.get('pregunta')}")
                    for posicion, opcion in enumerate(encuesta.get("opciones") or []):
                        marca = "✅" if posicion == encuesta.get("correcta") else "▫️"
                        print(f"  {marca} {opcion}")
                    if encuesta.get("explicacion"):
                        print(f"  ℹ️ {encuesta['explicacion']}")
                elif tipo == "foto":
                    caption = mensaje.get("caption") or ""
                    longitud = telegram_texto.longitud_visible_html(caption)
                    print(
                        f"--- Mensaje {numero}/{len(mensajes)} "
                        f"(foto, {longitud} unidades de caption) ---"
                    )
                    print(f"Imagen: {mensaje.get('imagen')}")
                    if caption:
                        print(caption)
                    else:
                        print("(sin caption)")
                else:
                    texto = mensaje.get("texto") or ""
                    longitud = telegram_texto.longitud_visible_html(texto)
                    print(
                        f"--- Mensaje {numero}/{len(mensajes)} "
                        f"({tipo}, {longitud} unidades) ---"
                    )
                    print(texto)
                print()
        else:
            mostrar_radar(radar, argumentos.descripcion)
            mostrar_dormidas(radar)
            for texto_extra, _categoria in extras:
                if texto_extra:
                    print()
                    print(resultados_futbol.texto_plano(texto_extra))
            for resultado_seccion in resultados_secciones:
                print()
                print(motor_secciones.texto_plano(resultado_seccion))
                for encuesta in resultado_seccion.get("encuestas") or []:
                    print(f"❓ {encuesta.get('pregunta')}")
                    for opcion in encuesta.get("opciones") or []:
                        print(f"  - {opcion}")
    except Exception as error:
        print(f"Error inesperado durante el radar: {error}")
        return 1

    # La porra se ejecuta aislada del radar: si lanza un error inesperado tras
    # haberse enviado las noticias, el historial se sigue guardando igualmente
    # para no repetirlas en la ejecución siguiente.
    if argumentos.porra and argumentos.telegram and argumentos.no_guardar:
        # Sin guardar su estado, las encuestas quedarían abiertas para siempre
        # en el canal: nadie sabría que hay que cerrarlas.
        print("Aviso: la porra no se envía porque su estado no se guardaría.")
    elif argumentos.porra:
        try:
            porra_guardada = ejecutar_porra(argumentos, credenciales)
        except Exception as error:
            print(f"Error inesperado en la porra: {error}")
            porra_fallo = True

    # La simulación no registra ni guarda el historial.
    if argumentos.telegram_simular:
        if argumentos.web:
            try:
                rutas = web.generar_sitio(
                    argumentos.web, radar, resultados_secciones, registro
                )
                print(f"Web generada: {len(rutas)} archivos en {argumentos.web}")
            except Exception as error:
                print(f"Aviso: no se pudo generar la web ({error})")
        return 1 if porra_fallo else 0

    # Por Telegram solo se registran las noticias cuyos mensajes obligatorios
    # se entregaron todos. Si no se entregó ninguna, no hay nada que guardar.
    if argumentos.telegram:
        noticias_para_registrar = noticias_entregadas or []
    else:
        noticias_para_registrar = [
            noticia
            for categoria in radar["categorias"]
            for noticia in categoria["noticias"]
        ]

    # Sin noticias nuevas no se escribe el historial: así se conserva intacto.
    guardado_correcto = True
    if (
        noticias_para_registrar
        and registro is not None
        and not argumentos.no_guardar
    ):
        for noticia in noticias_para_registrar:
            historial.registrar(registro, noticia)
        guardado_correcto = historial.guardar(
            registro, argumentos.historial
        )
        if not guardado_correcto:
            print(
                "El historial no se pudo guardar; "
                "la ejecución se marcará como fallida."
            )

    # Si falló algún mensaje obligatorio de Telegram no guardamos la caché
    # HTTP: así, en la ejecución siguiente no se saltará con HTTP 304 un feed
    # cuyas noticias quedaron pendientes de entregar.
    if (
        cache_http is not None
        and cache_http.pop("_modificada", False)
        and not argumentos.no_guardar
        and not (argumentos.telegram and _hay_fallos_obligatorios(resultados))
    ):
        cache_feeds.guardar(cache_http, argumentos.cache_feeds)

    # La web se genera al final, con el historial ya actualizado, para que la
    # hemeroteca incluya lo de hoy. Un fallo aquí nunca hace fallar el envío.
    if argumentos.web:
        try:
            rutas = web.generar_sitio(
                argumentos.web, radar, resultados_secciones, registro
            )
            print(f"Web generada: {len(rutas)} archivos en {argumentos.web}")
        except Exception as error:
            print(f"Aviso: no se pudo generar la web ({error})")

    if argumentos.telegram and _hay_fallos_obligatorios(resultados):
        return 1
    if not guardado_correcto:
        return 1
    if porra_fallo:
        return 1
    if not porra_guardada:
        print("El estado de la porra no se pudo guardar; la ejecución se marcará como fallida.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
