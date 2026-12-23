"""Porra semanal personal con estadísticas diferenciadas en 3 temáticas.

Temáticas diferenciadas en el conteo de aciertos, fallos, porcentaje y rachas:
1. Euroliga (Real Madrid) — 2 opciones (sin empate), API oficial de Euroliga.
2. Premier League — todos los partidos de la semana, 3 opciones (ESPN).
3. Resto — todos los de Champions League + Real Madrid en LaLiga y Copa del Rey,
   3 opciones (ESPN). En eliminatorias cuenta el marcador final sin penaltis.

Ciclo semanal (ejecución matinal de las 07:17):
- Lunes (o primer día disponible si falló el lunes): cierra las encuestas del
  domingo, envía el Balance Semanal + acumulado de temporada por temática y
  abre las encuestas de todos los partidos de la semana (lunes a domingo).
- Martes a domingo: cierra las encuestas de días anteriores ya terminados y,
  si hubo partidos, manda un mini-resumen diario.

No se usa close_date de Telegram porque una encuesta autocerrada no se puede
leer después con stopPoll. El estado vive en datos/porra.json (esquema v2 con
migración automática desde v1). Todo fallo es un aviso y no detiene el radar.
"""

import datetime
import html
import json
import os
import tempfile

import baloncesto
import resultados
import telegram_texto
from seguidos import normalizar


RUTA_POR_DEFECTO = os.path.join("datos", "porra.json")
VERSION_ESQUEMA = 2

EQUIPO = "Real Madrid"

# Orden fijo de las 3 temáticas en apertura, resúmenes y balances.
TEMATICAS = (
    ("euroliga", "Euroliga", "🏀"),
    ("premier", "Premier League", "🏴󠁧󠁢󠁥󠁮󠁧󠁿"),
    ("resto", "Resto", "⚽"),
)
CLAVES_TEMATICA = tuple(clave for clave, _, _ in TEMATICAS)
DATOS_TEMATICA = {clave: (nombre, icono) for clave, nombre, icono in TEMATICAS}

# (nombre visible, código ESPN, True si entran todos o False solo Real Madrid,
# clave de temática).
COMPETICIONES_FUTBOL = (
    ("Premier League", "eng.1", True, "premier"),
    ("Champions League", "uefa.champions", True, "resto"),
    ("LaLiga", "esp.1", False, "resto"),
    ("Copa del Rey", "esp.copa_del_rey", False, "resto"),
)

# Alias heredado por si algún código externo consulta COMPETICIONES.
COMPETICIONES = COMPETICIONES_FUTBOL

URL_MARCADOR = (
    "https://site.api.espn.com/apis/site/v2/sports/soccer/{liga}/scoreboard"
    "?dates={fecha}&lang=es&region=es"
)

# Margen para partidos aplazados o fallos transitorios de red/Telegram.
DIAS_MAXIMOS_PENDIENTE = 7
MAX_CERRADAS_IDS = 300

DIAS_SEMANA = ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom")

# Errores de Telegram que indican que la encuesta ya no podrá cerrarse jamás;
# ante cualquier otro error (timeout, red, 5xx, 429) la encuesta se conserva.
_ERRORES_CIERRE_DEFINITIVOS = (
    "already been closed",
    "poll has already been closed",
    "message to stop not found",
    "poll to stop not found",
    "message to be edited not found",
    "message is not a poll",
    "poll can't be stopped",
    "message_id_invalid",
)


def _contadores_vacios():
    return {
        "aciertos": 0,
        "fallos": 0,
        "no_votados": 0,
        "racha_actual": 0,
        "mejor_racha": 0,
    }


def _acumulado_vacio():
    return {
        "global": _contadores_vacios(),
        "por_tematica": {clave: _contadores_vacios() for clave in CLAVES_TEMATICA},
    }


def estado_vacio():
    """Devuelve un estado vacío en el formato v2 (semanal por 3 temáticas)."""
    return {
        "version": VERSION_ESQUEMA,
        "temporada": None,
        "ultima_semana_abierta": None,
        "acumulado": _acumulado_vacio(),
        "semana_actual": None,
        "pendientes": [],
        "cerradas_ids": [],
    }


def _entero_seguro(valor, por_defecto=0):
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < 0:
        return por_defecto
    return valor


def _sanear_contadores(bruto):
    base = _contadores_vacios()
    if not isinstance(bruto, dict):
        return base
    for clave in base:
        base[clave] = _entero_seguro(bruto.get(clave), 0)
    if base["mejor_racha"] < base["racha_actual"]:
        base["mejor_racha"] = base["racha_actual"]
    return base


def _recortar_utf16(texto, limite):
    """Recorta texto plano respetando unidades UTF-16 (límite real de Telegram)."""
    texto = str(texto or "")
    if telegram_texto.unidades_utf16(texto) <= limite:
        return texto
    usadas = 0
    corte = 0
    for indice, caracter in enumerate(texto):
        ancho = telegram_texto.unidades_utf16(caracter)
        if usadas + ancho > limite:
            break
        usadas += ancho
        corte = indice + 1
    return texto[:corte].rstrip()


def semana_iso(dia):
    """Identificador ISO de la semana de un día: ej. '2026-W50'."""
    anio, numero, _ = dia.isocalendar()
    return f"{anio}-W{numero:02d}"


def rango_semana(dia):
    """Devuelve (lunes, domingo) de la semana ISO de `dia`."""
    lunes = dia - datetime.timedelta(days=dia.weekday())
    return lunes, lunes + datetime.timedelta(days=6)


def temporada(dia):
    """Temporada deportiva de un día: diciembre de 2026 -> '2026-27'."""
    inicio = dia.year if dia.month >= 7 else dia.year - 1
    return f"{inicio}-{(inicio + 1) % 100:02d}"


def _tematica_valida(clave):
    return clave if clave in DATOS_TEMATICA else "resto"


def _normalizar_pendiente(entrada):
    """Asegura que un pendiente (v1 o v2) tiene todos los campos esperados."""
    if not isinstance(entrada, dict):
        return None
    fecha_local = entrada.get("fecha_local") or entrada.get("fecha")
    tipo_deporte = entrada.get("tipo_deporte")
    liga = entrada.get("liga") or ""
    if not tipo_deporte:
        tipo_deporte = "baloncesto" if liga == "euroliga" else "futbol"
    tematica = entrada.get("tematica")
    if not tematica:
        if tipo_deporte == "baloncesto":
            tematica = "euroliga"
        elif liga == "eng.1":
            tematica = "premier"
        else:
            tematica = "resto"
    tematica = _tematica_valida(tematica)
    local = str(entrada.get("local") or "")
    visitante = str(entrada.get("visitante") or "")
    lista_opciones = entrada.get("opciones")
    if not isinstance(lista_opciones, list) or len(lista_opciones) < 2:
        lista_opciones = opciones(
            {
                "local": local,
                "visitante": visitante,
                "tipo_deporte": tipo_deporte,
            }
        )
    return {
        "message_id": entrada.get("message_id"),
        "id": str(entrada.get("id") or ""),
        "tematica": tematica,
        "tipo_deporte": tipo_deporte,
        "liga": liga,
        "competicion": str(entrada.get("competicion") or ""),
        "semana": entrada.get("semana"),
        "fecha_utc": entrada.get("fecha_utc"),
        "fecha_local": fecha_local,
        "local": local,
        "visitante": visitante,
        "opciones": lista_opciones,
    }


def _migrar_estado(datos):
    """Convierte el formato v1 (diario) al v2 (semanal) o sanea un v2."""
    estado = estado_vacio()
    estado["temporada"] = datos.get("temporada")

    version = datos.get("version", 1)
    if version == 1 and "acumulado" not in datos:
        aciertos = _entero_seguro(datos.get("aciertos"), 0)
        jugadas = _entero_seguro(datos.get("jugadas"), 0)
        fallos = max(0, jugadas - aciertos)
        # En v1 solo existían Champions, LaLiga y Copa: pasan al bloque "resto".
        for destino in (
            estado["acumulado"]["global"],
            estado["acumulado"]["por_tematica"]["resto"],
        ):
            destino["aciertos"] = aciertos
            destino["fallos"] = fallos
    else:
        estado["ultima_semana_abierta"] = datos.get("ultima_semana_abierta")
        acumulado_bruto = datos.get("acumulado")
        if isinstance(acumulado_bruto, dict):
            estado["acumulado"]["global"] = _sanear_contadores(
                acumulado_bruto.get("global")
            )
            por_tematica = acumulado_bruto.get("por_tematica")
            if isinstance(por_tematica, dict):
                for clave in CLAVES_TEMATICA:
                    estado["acumulado"]["por_tematica"][clave] = (
                        _sanear_contadores(por_tematica.get(clave))
                    )
        semana = datos.get("semana_actual")
        if isinstance(semana, dict) and isinstance(semana.get("resultados"), list):
            estado["semana_actual"] = {
                "semana": semana.get("semana"),
                "inicio": semana.get("inicio"),
                "fin": semana.get("fin"),
                "resultados": [
                    r for r in semana["resultados"] if isinstance(r, dict)
                ],
            }
        adelantados = datos.get("resultados_adelantados")
        if isinstance(adelantados, list):
            estado["resultados_adelantados"] = [
                r for r in adelantados if isinstance(r, dict)
            ]
        cerradas = datos.get("cerradas_ids")
        if isinstance(cerradas, list):
            estado["cerradas_ids"] = [
                str(cid) for cid in cerradas[-MAX_CERRADAS_IDS:] if cid
            ]

    for pendiente in datos.get("pendientes", []):
        normalizado = _normalizar_pendiente(pendiente)
        if normalizado and normalizado["id"]:
            estado["pendientes"].append(normalizado)

    return estado


def _renombrar_corrupto(ruta):
    """Aparta un porra.json corrupto para no perder el histórico sin rastro."""
    marca = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    directorio = os.path.dirname(ruta) or "."
    destino = os.path.join(directorio, f"porra.corrupto-{marca}.json")
    try:
        os.replace(ruta, destino)
    except OSError:
        return None
    return destino


def cargar(ruta=RUTA_POR_DEFECTO, apartar_corrupto=True):
    """Lee y migra/valida el estado. Si falta o está roto, empieza de cero.

    Un archivo roto se renombra para conservarlo, salvo con
    `apartar_corrupto=False` (simulaciones y --no-guardar, que no deben tocar
    el disco).
    """
    try:
        with open(ruta, encoding="utf-8") as archivo:
            datos = json.load(archivo)
    except FileNotFoundError:
        return estado_vacio(), None
    except (OSError, ValueError) as error:
        respaldo = _renombrar_corrupto(ruta) if apartar_corrupto else None
        nota = f" (copia en '{respaldo}')" if respaldo else ""
        return (
            estado_vacio(),
            f"Porra: no se pudo leer '{ruta}' ({error}){nota}; se empieza de cero",
        )
    if not isinstance(datos, dict) or not isinstance(datos.get("pendientes"), list):
        respaldo = _renombrar_corrupto(ruta) if apartar_corrupto else None
        nota = f" (copia en '{respaldo}')" if respaldo else ""
        return (
            estado_vacio(),
            f"Porra: '{ruta}' no tiene el formato esperado{nota}; se empieza de cero",
        )
    return _migrar_estado(datos), None


def guardar(estado, ruta=RUTA_POR_DEFECTO):
    """Guarda con archivo temporal y os.replace; limpia el temporal si falla."""
    carpeta = os.path.dirname(ruta) or "."
    temporal = None
    try:
        os.makedirs(carpeta, exist_ok=True)
        descriptor, temporal = tempfile.mkstemp(dir=carpeta, suffix=".tmp")
        with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
            json.dump(estado, archivo, ensure_ascii=False, indent=2)
        os.replace(temporal, ruta)
        return True
    except OSError as error:
        print(f"Porra: no se pudo guardar '{ruta}': {error}")
        if temporal:
            try:
                os.remove(temporal)
            except OSError:
                pass
        return False


def opciones(partido):
    """Opciones de la encuesta: 2 en baloncesto (sin empate), 3 en fútbol."""
    local = _recortar_utf16(f"Gana {partido['local']}", 100)
    visitante = _recortar_utf16(f"Gana {partido['visitante']}", 100)
    if partido.get("tipo_deporte") == "baloncesto":
        return [local, visitante]
    return [local, "Empate", visitante]


def pregunta(partido):
    """Texto de la encuesta con icono, día y hora local.

    Ejemplo: "🏀 Mar 20:45 · Real Madrid – Fenerbahce (Euroliga)".
    """
    fecha_local = partido["fecha"].astimezone()
    dia_sem = DIAS_SEMANA[fecha_local.weekday()]
    hora = fecha_local.strftime("%H:%M")
    tematica = _tematica_valida(partido.get("tematica"))
    icono = DATOS_TEMATICA[tematica][1]
    texto = (
        f"{icono} {dia_sem} {hora} · {partido['local']} – {partido['visitante']} "
        f"({partido['competicion']})"
    )
    return _recortar_utf16(texto, 300)


def ganador(partido, tipo_deporte="futbol"):
    """Índice de la opción ganadora según marcador y deporte, o None.

    - Fútbol: 0 local, 1 empate, 2 visitante.
    - Baloncesto: 0 local, 1 visitante (no hay empate).
    """
    try:
        local = int(partido["goles_local"])
        visitante = int(partido["goles_visitante"])
    except (KeyError, TypeError, ValueError):
        return None
    if tipo_deporte == "baloncesto":
        if local > visitante:
            return 0
        if visitante > local:
            return 1
        return None
    if local > visitante:
        return 0
    if local == visitante:
        return 1
    return 2


_NOMBRES_MADRID = frozenset({"real madrid", "real madrid cf"})
_EQUIPOS_POR_DEFINIR = frozenset({"tbd", "por definir", "a definir"})


def _nombre_limpio(nombre):
    return " ".join(normalizar(nombre).split())


def _del_madrid(partido):
    return (
        _nombre_limpio(partido.get("local")) in _NOMBRES_MADRID
        or _nombre_limpio(partido.get("visitante")) in _NOMBRES_MADRID
    )


def _equipos_definidos(partido):
    local = _nombre_limpio(partido.get("local"))
    visitante = _nombre_limpio(partido.get("visitante"))
    return (
        bool(local)
        and bool(visitante)
        and local not in _EQUIPOS_POR_DEFINIR
        and visitante not in _EQUIPOS_POR_DEFINIR
    )


def _id_con_prefijo(prefijo, id_crudo):
    texto = str(id_crudo)
    return texto if texto.startswith(prefijo) else f"{prefijo}{texto}"


def _quitar_prefijo(id_texto, prefijo):
    texto = str(id_texto)
    return texto[len(prefijo):] if texto.startswith(prefijo) else texto


def _dias_espn(desde, hasta):
    """Lista de fechas (una por día) entre `desde` y `hasta`, ambos incluidos."""
    dias = []
    dia = desde
    while dia <= hasta:
        dias.append(dia)
        dia += datetime.timedelta(days=1)
    return dias


def _partidos_espn(liga, dias, descargar, cache=None):
    """Pide a ESPN el marcador de `liga` día a día y junta los partidos.

    ESPN rechaza los rangos de fechas ("dates=AAAAMMDD-AAAAMMDD" devuelve
    HTTP 400, comprobado el 2026-12-14), así que se hace una petición por
    día. `cache` (diccionario opcional) evita repetir la misma petición
    cuando varias encuestas comparten liga y día. Devuelve (partidos, error):
    los partidos de los días que sí respondieron, sin repetir id, y el último
    error encontrado (o None si todo fue bien).
    """
    if cache is None:
        cache = {}
    partidos = {}
    ultimo_error = None
    for dia in dias:
        clave_cache = (liga, dia.isoformat())
        if clave_cache not in cache:
            url = URL_MARCADOR.format(liga=liga, fecha=dia.strftime("%Y%m%d"))
            datos, error = descargar(url)
            cache[clave_cache] = (
                None if error else resultados.extraer_partidos(datos),
                error,
            )
        lista, error = cache[clave_cache]
        if error:
            ultimo_error = error
            continue
        for partido in lista or []:
            # Un aplazado puede salir en su fecha original (sin jugar) y en la
            # nueva (terminado): vale el que tiene el resultado.
            anterior = partidos.get(partido["id"])
            if anterior is None or (
                partido.get("terminado") and not anterior.get("terminado")
            ):
                partidos[partido["id"]] = partido
    return list(partidos.values()), ultimo_error


def partidos_de_la_semana(hoy, descargar=resultados.descargar_json):
    """Devuelve (partidos, avisos) con todos los partidos pendientes de esta semana.

    Cubre desde `hoy` hasta el domingo de la semana ISO actual (hora local),
    agrupados en las 3 temáticas:
    1. Euroliga (Real Madrid)
    2. Premier League (todos)
    3. Resto (todos los de Champions + Real Madrid en LaLiga y Copa del Rey)
    """
    _lunes, domingo = rango_semana(hoy)
    ahora = datetime.datetime.now(datetime.timezone.utc)
    es_hoy_de_verdad = hoy == ahora.astimezone().date()
    por_tematica = {clave: [] for clave in CLAVES_TEMATICA}
    vistos = set()
    avisos = []

    # 1. Euroliga (Real Madrid) — una única petición para toda la temporada.
    url_euro = baloncesto.URL_EUROLIGA.format(
        temporada=baloncesto.temporada_euroliga(domingo)
    )
    datos_euro, error_euro = descargar(url_euro)
    if error_euro:
        avisos.append(f"Porra (Euroliga): {error_euro}")
    else:
        for partido in sorted(
            baloncesto.extraer_partidos_euroliga(datos_euro),
            key=lambda p: p["fecha"],
        ):
            id_pref = _id_con_prefijo("euro-", partido["id"])
            if (
                partido["terminado"]
                or partido.get("en_juego")
                or not _equipos_definidos(partido)
                or id_pref in vistos
            ):
                continue
            dia_partido = partido["fecha"].astimezone().date()
            if not (hoy <= dia_partido <= domingo):
                continue
            # La Euroliga no avisa de que un partido está en juego: solo dice
            # si ha terminado. Por eso se mira si ya ha pasado su hora.
            if es_hoy_de_verdad and partido["fecha"] <= ahora:
                continue
            vistos.add(id_pref)
            por_tematica["euroliga"].append(
                {
                    **partido,
                    "id": id_pref,
                    "liga": "euroliga",
                    "competicion": "Euroliga",
                    "tematica": "euroliga",
                    "tipo_deporte": "baloncesto",
                }
            )

    # 2 y 3. Fútbol en ESPN, un día cada vez. ESPN agrupa por la fecha de
    # Estados Unidos, que va por detrás de España: empezamos en hoy - 1 para
    # no perder un partido de madrugada en hora española.
    dias_espn = _dias_espn(hoy - datetime.timedelta(days=1), domingo)
    for nombre, liga, todos, tematica in COMPETICIONES_FUTBOL:
        lista, error = _partidos_espn(liga, dias_espn, descargar)
        if error:
            # Aviso aunque otros días sí respondieran: así la semana no se
            # marca como abierta y mañana se rescata lo que falte (sin
            # duplicar, porque se comprueban los ids ya abiertos).
            avisos.append(f"Porra ({nombre}): {error}")
        for partido in sorted(lista, key=lambda p: p["fecha"]):
            id_pref = _id_con_prefijo("espn-", partido["id"])
            if (
                partido["terminado"]
                or partido.get("en_juego")
                or not partido.get("programado", True)
                or not _equipos_definidos(partido)
                or id_pref in vistos
            ):
                continue
            dia_partido = partido["fecha"].astimezone().date()
            if not (hoy <= dia_partido <= domingo):
                continue
            if not todos and not _del_madrid(partido):
                continue
            vistos.add(id_pref)
            por_tematica[tematica].append(
                {
                    **partido,
                    "id": id_pref,
                    "liga": liga,
                    "competicion": nombre,
                    "tematica": tematica,
                    "tipo_deporte": "futbol",
                }
            )

    elegidos = []
    for clave in CLAVES_TEMATICA:
        elegidos.extend(sorted(por_tematica[clave], key=lambda p: p["fecha"]))
    return elegidos, avisos


def _voto(encuesta):
    """Índice de la opción votada, o None si nadie votó."""
    try:
        votos = [opcion.get("voter_count", 0) for opcion in encuesta["options"]]
    except (KeyError, TypeError, AttributeError):
        return None
    if not votos or max(votos) <= 0:
        return None
    return votos.index(max(votos))


def _es_error_definitivo_cierre(error):
    """True si Telegram confirma que la encuesta no se podrá cerrar nunca."""
    texto = str(error or "").lower()
    return any(patron in texto for patron in _ERRORES_CIERRE_DEFINITIVOS)


def _resultado_real(pendiente, descargar, cache, hoy=None):
    """Busca el resultado oficial de un partido pendiente (con caché local)."""
    fecha_local = datetime.date.fromisoformat(pendiente["fecha_local"])

    if pendiente.get("tipo_deporte") == "baloncesto" or pendiente.get("liga") == "euroliga":
        temp = baloncesto.temporada_euroliga(fecha_local)
        clave_cache = ("euroliga", temp)
        if clave_cache not in cache:
            url = baloncesto.URL_EUROLIGA.format(temporada=temp)
            datos, error = descargar(url)
            cache[clave_cache] = (
                None if error else baloncesto.extraer_partidos_euroliga(datos),
                error,
            )
        lista, error = cache[clave_cache]
        if error:
            return None, error
        id_buscado = _quitar_prefijo(pendiente["id"], "euro-")
        for partido in lista or []:
            if partido["id"] == id_buscado:
                return partido, None
        return None, None

    # Fútbol en ESPN, un día cada vez (no admite rangos): el día del partido
    # y el anterior, porque ESPN agrupa por la fecha de Estados Unidos. Si el
    # partido se aplazó a días posteriores dentro de la ventana de 7 días,
    # probamos todos los días hasta hoy: así se encuentra aunque la porra no se
    # ejecutara justo al día siguiente de jugarse.
    ultimo_dia = fecha_local
    if hoy is not None and hoy > fecha_local + datetime.timedelta(days=1):
        ultimo_dia = hoy
    dias = _dias_espn(fecha_local - datetime.timedelta(days=1), ultimo_dia)
    lista, error = _partidos_espn(pendiente["liga"], dias, descargar, cache)
    id_buscado = _quitar_prefijo(pendiente["id"], "espn-")
    encontrado = None
    for partido in lista:
        if partido["id"] == id_buscado:
            if partido["terminado"]:
                return partido, None
            encontrado = partido
    if encontrado is not None:
        return encontrado, None
    # Si no aparece y algún día falló, es un error transitorio: se reintenta.
    return None, error


def _aplicar_contadores(contadores, estado_resultado):
    """Actualiza aciertos, fallos, no votados y rachas en un bloque de métricas."""
    if estado_resultado == "acierto":
        contadores["aciertos"] += 1
        contadores["racha_actual"] += 1
        if contadores["racha_actual"] > contadores["mejor_racha"]:
            contadores["mejor_racha"] = contadores["racha_actual"]
    elif estado_resultado == "fallo":
        contadores["fallos"] += 1
        contadores["racha_actual"] = 0
    elif estado_resultado == "no_votado":
        contadores["no_votados"] += 1


def _asegurar_semana_actual(estado, dia_referencia):
    """Inicializa semana_actual si aún no existe."""
    if estado.get("semana_actual") is None:
        lunes, domingo = rango_semana(dia_referencia)
        estado["semana_actual"] = {
            "semana": semana_iso(dia_referencia),
            "inicio": lunes.isoformat(),
            "fin": domingo.isoformat(),
            "resultados": [],
        }


def _registrar_cerrada(estado, id_partido):
    cerradas = estado.setdefault("cerradas_ids", [])
    if id_partido and id_partido not in cerradas:
        cerradas.append(id_partido)
        if len(cerradas) > MAX_CERRADAS_IDS:
            del cerradas[:-MAX_CERRADAS_IDS]


def cerrar_pendientes(estado, hoy, cerrar_encuesta, descargar=resultados.descargar_json):
    """Cierra las encuestas de días anteriores ya terminadas y actualiza métricas.

    Devuelve (resultados_cerrados, avisos). Cada elemento de `resultados_cerrados`
    es un diccionario con tematica, competicion, local, visitante, marcador,
    voto, estado ("acierto", "fallo" o "no_votado") y linea HTML.
    """
    cerrados = []
    avisos = []
    if estado.get("temporada") != temporada(hoy):
        estado["temporada"] = temporada(hoy)
        estado["acumulado"] = _acumulado_vacio()
        estado["semana_actual"] = None
        estado["resultados_adelantados"] = []
        estado["cerradas_ids"] = []

    cache = {}
    siguen = []
    for pendiente in estado["pendientes"]:
        fecha_texto = pendiente.get("fecha_local") or pendiente.get("fecha")
        try:
            fecha_partido = datetime.date.fromisoformat(fecha_texto)
        except (TypeError, ValueError):
            avisos.append("Porra: se descarta una encuesta guardada sin fecha válida")
            continue

        if fecha_partido >= hoy:
            siguen.append(pendiente)
            continue

        partido, error = _resultado_real(pendiente, descargar, cache, hoy=hoy)
        if error or partido is None or not partido["terminado"]:
            if (hoy - fecha_partido).days > DIAS_MAXIMOS_PENDIENTE:
                avisos.append(
                    f"Porra: se descarta {pendiente['local']} – {pendiente['visitante']} "
                    "(sin resultado tras varios días)"
                )
                _registrar_cerrada(estado, pendiente["id"])
            else:
                siguen.append(pendiente)
                if error:
                    avisos.append(f"Porra: {error}")
            continue

        tipo_deporte = pendiente.get("tipo_deporte", "futbol")
        real = ganador(partido, tipo_deporte=tipo_deporte)
        if real is None:
            # No cerramos la encuesta en Telegram hasta tener marcador válido
            # (evita confundir un marcador vacío con "no votaste").
            if (hoy - fecha_partido).days > DIAS_MAXIMOS_PENDIENTE:
                avisos.append(
                    f"Porra: se descarta {pendiente['local']} – {pendiente['visitante']} "
                    "(marcador inválido tras varios días)"
                )
                _registrar_cerrada(estado, pendiente["id"])
            else:
                siguen.append(pendiente)
                avisos.append(
                    f"Porra: marcador no disponible aún para "
                    f"{pendiente['local']} – {pendiente['visitante']}"
                )
            continue

        try:
            encuesta = cerrar_encuesta(pendiente["message_id"])
        except Exception as error_cierre:
            avisos.append(
                f"Porra: no se pudo cerrar la encuesta de {pendiente['local']} – "
                f"{pendiente['visitante']} ({error_cierre})"
            )
            if (
                not _es_error_definitivo_cierre(error_cierre)
                and (hoy - fecha_partido).days <= DIAS_MAXIMOS_PENDIENTE
            ):
                # Fallo transitorio (red/timeout/429/5xx): reintentar mañana.
                siguen.append(pendiente)
            else:
                _registrar_cerrada(estado, pendiente["id"])
            continue

        tematica = _tematica_valida(pendiente.get("tematica"))
        linea_marcador = resultados.linea_partido(partido)
        marcador = f"{partido['goles_local']}-{partido['goles_visitante']}"
        lista_opciones = pendiente.get("opciones") or opciones(pendiente)
        voto = _voto(encuesta)

        if voto is None or voto >= len(lista_opciones):
            estado_res = "no_votado"
            texto_voto = None
            linea_html = f"{linea_marcador} · no votaste"
        else:
            texto_voto = lista_opciones[voto]
            if voto == real:
                estado_res = "acierto"
                linea_html = (
                    f"{linea_marcador} · {html.escape(texto_voto, quote=False)} ✅"
                )
            else:
                estado_res = "fallo"
                linea_html = (
                    f"{linea_marcador} · {html.escape(texto_voto, quote=False)} ❌"
                )

        _aplicar_contadores(estado["acumulado"]["global"], estado_res)
        _aplicar_contadores(estado["acumulado"]["por_tematica"][tematica], estado_res)

        _asegurar_semana_actual(estado, fecha_partido)
        semana_partido = pendiente.get("semana") or semana_iso(fecha_partido)
        registro_res = {
            "id": pendiente["id"],
            "semana": semana_partido,
            "tematica": tematica,
            "competicion": pendiente.get("competicion", ""),
            "local": partido["local"],
            "visitante": partido["visitante"],
            "marcador": marcador,
            "voto": texto_voto,
            "estado": estado_res,
            "linea": linea_html,
        }
        if estado["semana_actual"].get("semana") == semana_partido:
            estado["semana_actual"]["resultados"].append(registro_res)
        else:
            # El balance anterior sigue sin enviarse: se guarda aparte para no
            # perderlo cuando por fin empiece su semana.
            estado.setdefault("resultados_adelantados", []).append(registro_res)
        cerrados.append(registro_res)
        _registrar_cerrada(estado, pendiente["id"])

    estado["pendientes"] = siguen
    return cerrados, avisos


def debe_abrir_semana(estado, hoy, forzar=False):
    """Indica si hoy corresponde abrir la porra de la semana ISO actual.

    Se abre el lunes (o el primer día disponible de la semana si falló el lunes
    o es la primera ejecución), o cuando se pasa `forzar=True`.
    """
    if forzar:
        return True
    return estado.get("ultima_semana_abierta") != semana_iso(hoy)


def _porcentaje(aciertos, fallos):
    votados = aciertos + fallos
    if not votados:
        return "-"
    return f"{round(100 * aciertos / votados)} %"


def _linea_metricas(nombre, icono, contadores, incluir_racha=False):
    aciertos = contadores["aciertos"]
    fallos = contadores["fallos"]
    no_votados = contadores["no_votados"]
    pct = _porcentaje(aciertos, fallos)
    prefijo = f"{icono} " if icono else ""
    texto = f"{prefijo}<b>{html.escape(nombre, quote=False)}:</b> {aciertos} ✅ · {fallos} ❌ ({pct})"
    if no_votados:
        texto += f" · {no_votados} sin votar"
    if incluir_racha and (aciertos + fallos) > 0:
        racha = contadores["racha_actual"]
        mejor = contadores["mejor_racha"]
        llama = "🔥 " if racha >= 2 else ""
        texto += f" · {llama}racha {racha} (mejor {mejor})"
    return texto


def _resumen_contadores_semana(resultados_semana):
    """Agrega aciertos, fallos y no votados de una lista de resultados."""
    global_c = _contadores_vacios()
    por_tematica = {clave: _contadores_vacios() for clave in CLAVES_TEMATICA}
    for res in resultados_semana:
        tematica = _tematica_valida(res.get("tematica"))
        estado_res = res.get("estado")
        _aplicar_contadores(global_c, estado_res)
        _aplicar_contadores(por_tematica[tematica], estado_res)
    return global_c, por_tematica


def _bloque_lineas_por_tematica(cerrados):
    """Agrupa las líneas de partidos cerrados bajo el título de su temática."""
    lineas = []
    for clave, nombre, icono in TEMATICAS:
        grupo = [c for c in cerrados if _tematica_valida(c.get("tematica")) == clave]
        if not grupo:
            continue
        lineas.append("")
        lineas.append(f"<b>{icono} {html.escape(nombre, quote=False)}</b>")
        for item in grupo:
            lineas.append(item["linea"])
    return lineas


def formatear_resumen_diario(cerrados, estado):
    """Mini-resumen HTML de los partidos cerrados ayer (martes–domingo)."""
    if not cerrados:
        return None
    lineas = ["<b>🎯 Porra · Resultados de ayer</b>"]
    lineas.extend(_bloque_lineas_por_tematica(cerrados))

    semana = estado.get("semana_actual")
    if semana and semana.get("resultados"):
        tot, _ = _resumen_contadores_semana(semana["resultados"])
        num_sem = str(semana.get("semana") or "").split("-W")[-1]
        pct = _porcentaje(tot["aciertos"], tot["fallos"])
        lineas.append("")
        lineas.append(
            f"<i>Semana {html.escape(num_sem, quote=False)} (en curso): "
            f"{tot['aciertos']} ✅ · {tot['fallos']} ❌ ({pct})</i>"
        )
    return "\n".join(lineas)


def formatear_balance_semanal(semana_cerrada, estado, cerrados_hoy=()):
    """Mensaje HTML con el balance de la semana cerrada y el acumulado de temporada.

    Desglosa por separado las 3 temáticas (Euroliga, Premier League y Resto)
    más el total global. Si hoy se cerraron partidos del domingo, los lista
    arriba para no mandar dos mensajes separados.
    """
    resultados_semana = (
        semana_cerrada.get("resultados") if isinstance(semana_cerrada, dict) else []
    )
    if not resultados_semana and not cerrados_hoy:
        return None

    etiqueta_sem = ""
    if isinstance(semana_cerrada, dict) and semana_cerrada.get("semana"):
        etiqueta_sem = " · Semana " + str(semana_cerrada["semana"]).split("-W")[-1]

    lineas = [f"<b>🏆 Balance de la Porra{html.escape(etiqueta_sem, quote=False)}</b>"]

    if cerrados_hoy:
        lineas.append("")
        lineas.append("<b>Últimos partidos cerrados</b>")
        lineas.extend(_bloque_lineas_por_tematica(cerrados_hoy))

    if resultados_semana:
        tot_sem, tem_sem = _resumen_contadores_semana(resultados_semana)
        lineas.append("")
        lineas.append("<b>Resultados de la semana</b>")
        for clave, nombre, icono in TEMATICAS:
            c = tem_sem[clave]
            if c["aciertos"] + c["fallos"] + c["no_votados"] == 0:
                lineas.append(f"{icono} <b>{html.escape(nombre, quote=False)}:</b> sin partidos")
            else:
                lineas.append(_linea_metricas(nombre, icono, c, incluir_racha=False))
        lineas.append(_linea_metricas("Total semana", "", tot_sem, incluir_racha=False))

    temp_txt = html.escape(str(estado.get("temporada") or ""), quote=False)
    lineas.append("")
    lineas.append(f"<b>📊 Acumulado temporada {temp_txt}</b>")
    for clave, nombre, icono in TEMATICAS:
        lineas.append(
            _linea_metricas(
                nombre,
                icono,
                estado["acumulado"]["por_tematica"][clave],
                incluir_racha=True,
            )
        )
    lineas.append(
        _linea_metricas(
            "Total temporada",
            "",
            estado["acumulado"]["global"],
            incluir_racha=True,
        )
    )
    return "\n".join(lineas)


def _rango_legible(inicio, fin):
    mes_ini = resultados.MESES[inicio.month - 1]
    mes_fin = resultados.MESES[fin.month - 1]
    if inicio.month == fin.month:
        return f"{inicio.day}–{fin.day} {mes_fin}"
    return f"{inicio.day} {mes_ini}–{fin.day} {mes_fin}"


def formatear_cabecera_apertura(partidos, hoy):
    """Mensaje HTML de presentación antes de lanzar las encuestas de la semana."""
    if not partidos:
        return None
    lunes, domingo = rango_semana(hoy)
    num_sem = semana_iso(hoy).split("-W")[-1]
    lineas = [
        f"<b>🎯 Porra semanal · Semana {num_sem} ({_rango_legible(lunes, domingo)})</b>",
        "",
        "Partidos de esta semana (vota antes de que empiecen):",
    ]
    for clave, nombre, icono in TEMATICAS:
        cantidad = sum(
            1 for p in partidos if _tematica_valida(p.get("tematica")) == clave
        )
        if not cantidad:
            continue
        etiqueta = "partido" if cantidad == 1 else "partidos"
        extra = " (Real Madrid)" if clave == "euroliga" else ""
        lineas.append(f"{icono} {html.escape(nombre + extra, quote=False)}: {cantidad} {etiqueta}")
    lineas.append("<i>En eliminatorias de fútbol cuenta el marcador final sin penaltis.</i>")
    return "\n".join(lineas)


def abrir_encuestas(estado, partidos, enviar_encuesta, hoy):
    """Envía una encuesta por partido y la registra como pendiente (sin repetir).

    Comprueba tanto `pendientes` como `cerradas_ids` para que nunca se abra
    dos veces el mismo partido aunque el radar se ejecute manualmente.
    """
    avisos = []
    ya_conocidos = {p.get("id") for p in estado["pendientes"]} | set(
        estado.get("cerradas_ids") or []
    )
    semana_actual = semana_iso(hoy)
    for partido in partidos:
        if partido["id"] in ya_conocidos:
            continue
        lista_opciones = opciones(partido)
        try:
            mensaje = enviar_encuesta(pregunta(partido), lista_opciones)
            message_id = mensaje["message_id"]
        except Exception as error:
            avisos.append(
                f"Porra: no se pudo enviar la encuesta de {partido['local']} – "
                f"{partido['visitante']} ({error})"
            )
            continue
        fecha_utc = partido["fecha"]
        fecha_local = fecha_utc.astimezone().date()
        estado["pendientes"].append(
            {
                "message_id": message_id,
                "id": partido["id"],
                "tematica": _tematica_valida(partido.get("tematica")),
                "tipo_deporte": partido.get("tipo_deporte", "futbol"),
                "liga": partido["liga"],
                "competicion": partido["competicion"],
                "semana": semana_actual,
                "fecha_utc": fecha_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "fecha_local": fecha_local.isoformat(),
                "local": partido["local"],
                "visitante": partido["visitante"],
                "opciones": lista_opciones,
            }
        )
        ya_conocidos.add(partido["id"])
    return avisos


def texto_simulacion(estado, partidos, hoy, toca_abrir=True):
    """Lo que haría la porra semanal, sin hablar con Telegram."""
    lineas = ["--- Porra semanal (simulación: no se envía ni se cierra nada) ---"]
    anteriores = [
        p
        for p in estado["pendientes"]
        if (p.get("fecha_local") or p.get("fecha") or "") < hoy.isoformat()
    ]
    for pendiente in anteriores:
        tem = DATOS_TEMATICA[_tematica_valida(pendiente.get("tematica"))][0]
        lineas.append(
            f"Se cerraría [{tem}]: {pendiente.get('local')} – {pendiente.get('visitante')}"
        )

    semana_hoy = semana_iso(hoy)
    semana_previa = estado.get("semana_actual")
    if (
        toca_abrir
        and semana_previa
        and semana_previa.get("semana") != semana_hoy
        and semana_previa.get("resultados")
    ):
        lineas.append(
            f"Se enviaría Balance Semanal de {semana_previa['semana']} "
            f"({len(semana_previa['resultados'])} partidos)."
        )

    ya_conocidos = {p.get("id") for p in estado["pendientes"]} | set(
        estado.get("cerradas_ids") or []
    )
    nuevos = [p for p in partidos if p.get("id") not in ya_conocidos]

    if toca_abrir and nuevos:
        lineas.append(f"Apertura {semana_hoy}: {len(nuevos)} encuestas")
        for clave, nombre, icono in TEMATICAS:
            grupo = [
                p for p in nuevos if _tematica_valida(p.get("tematica")) == clave
            ]
            if not grupo:
                continue
            lineas.append(f"  {icono} {nombre} ({len(grupo)}):")
            for partido in grupo:
                lineas.append(f"    Encuesta: {pregunta(partido)}")
                lineas.append("       " + " / ".join(opciones(partido)))
    elif not anteriores:
        lineas.append("Hoy no hay encuestas que cerrar ni apertura semanal pendiente.")
    return "\n".join(lineas)
