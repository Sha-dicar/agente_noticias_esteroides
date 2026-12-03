"""Porra personal: encuestas "¿Quién gana?" antes de los partidos.

Cada mañana (opción --porra):
1. Se cierran las encuestas de días anteriores. Telegram devuelve cuántos
   votos tiene cada opción; con un único votante (el usuario) eso dice qué
   votó. Se compara con el resultado real y se suma al acumulado.
2. Se manda un mensaje con los aciertos y el acumulado de la temporada.
3. Se abre una encuesta por cada partido de hoy: todos los de la Champions y
   los del Real Madrid en LaLiga y la Copa del Rey (sin repetir los suyos de
   Champions).

El estado (encuestas abiertas y acumulado) vive en un JSON, por defecto
datos/porra.json, junto al historial. Los partidos salen del marcador público
de ESPN, como resultados.py. Todo fallo es un aviso: la porra nunca detiene el
radar. Las funciones que hablan con Telegram o con ESPN se reciben como
parámetros para poder probarlas sin red.
"""

import datetime
import html
import json
import os
import tempfile

import resultados


RUTA_POR_DEFECTO = os.path.join("datos", "porra.json")

EQUIPO = "Real Madrid"

# (nombre, código de ESPN, True si entran todos los partidos o False si solo
# los del Real Madrid). El orden decide en qué competición se queda un partido
# repetido: el del Madrid en Champions sale una sola vez.
COMPETICIONES = (
    ("Champions League", "uefa.champions", True),
    ("LaLiga", "esp.1", False),
    ("Copa del Rey", "esp.copa_del_rey", False),
)

URL_MARCADOR = (
    "https://site.api.espn.com/apis/site/v2/sports/soccer/{liga}/scoreboard"
    "?dates={fecha}&lang=es&region=es"
)

# Una encuesta cuyo partido no ha terminado (aplazado, por ejemplo) se
# conserva unos días; después se descarta con un aviso.
DIAS_MAXIMOS_PENDIENTE = 3


def estado_vacio():
    return {
        "version": 1,
        "temporada": None,
        "aciertos": 0,
        "jugadas": 0,
        "pendientes": [],
    }


def cargar(ruta=RUTA_POR_DEFECTO):
    """Lee el estado. Si no existe o está roto, empieza de cero con un aviso."""
    try:
        with open(ruta, encoding="utf-8") as archivo:
            datos = json.load(archivo)
    except FileNotFoundError:
        return estado_vacio(), None
    except (OSError, ValueError) as error:
        return estado_vacio(), f"Porra: no se pudo leer '{ruta}' ({error}); se empieza de cero"
    if not isinstance(datos, dict) or not isinstance(datos.get("pendientes"), list):
        return estado_vacio(), f"Porra: '{ruta}' no tiene el formato esperado; se empieza de cero"
    estado = estado_vacio()
    estado.update(datos)
    return estado, None


def guardar(estado, ruta=RUTA_POR_DEFECTO):
    """Guarda con un archivo temporal y os.replace, como el historial.

    Así un corte a mitad de escritura no deja el archivo a medias.
    Devuelve True si se guardó.
    """
    carpeta = os.path.dirname(ruta) or "."
    try:
        os.makedirs(carpeta, exist_ok=True)
        descriptor, temporal = tempfile.mkstemp(dir=carpeta, suffix=".tmp")
        with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
            json.dump(estado, archivo, ensure_ascii=False, indent=2)
        os.replace(temporal, ruta)
        return True
    except OSError as error:
        print(f"Porra: no se pudo guardar '{ruta}': {error}")
        return False


def temporada(dia):
    """Temporada de fútbol de un día: diciembre de 2026 -> "2026-27"."""
    inicio = dia.year if dia.month >= 7 else dia.year - 1
    return f"{inicio}-{(inicio + 1) % 100:02d}"


def opciones(partido):
    """Las tres respuestas de la encuesta, recortadas al límite de Telegram."""
    return [
        f"Gana {partido['local']}"[:100],
        "Empate",
        f"Gana {partido['visitante']}"[:100],
    ]


def pregunta(partido):
    """Texto de la encuesta: "Real Madrid – Barcelona · 21:00 (LaLiga)"."""
    hora = partido["fecha"].astimezone().strftime("%H:%M")
    texto = (
        f"{partido['local']} – {partido['visitante']} · {hora} "
        f"({partido['competicion']})"
    )
    return texto[:300]


def ganador(partido):
    """0 si gana el local, 1 si empatan, 2 si gana el visitante; None si no se sabe."""
    try:
        local = int(partido["goles_local"])
        visitante = int(partido["goles_visitante"])
    except (KeyError, TypeError, ValueError):
        return None
    if local > visitante:
        return 0
    if local == visitante:
        return 1
    return 2


def _del_madrid(partido):
    return EQUIPO in (partido["local"], partido["visitante"])


def partidos_de_hoy(hoy, descargar=resultados.descargar_json):
    """Devuelve (partidos, avisos) con los partidos de hoy que van a la porra.

    Solo los que aún no han terminado y se juegan hoy en hora local. Cada
    partido lleva además "liga" (código de ESPN) y "competicion".
    """
    elegidos = []
    vistos = set()
    avisos = []
    for nombre, liga, todos in COMPETICIONES:
        datos, error = descargar(
            URL_MARCADOR.format(liga=liga, fecha=hoy.strftime("%Y%m%d"))
        )
        if error:
            avisos.append(f"Porra ({nombre}): {error}")
            continue
        for partido in sorted(resultados.extraer_partidos(datos), key=lambda p: p["fecha"]):
            if partido["terminado"] or partido["id"] in vistos:
                continue
            if partido["fecha"].astimezone().date() != hoy:
                continue
            if not todos and not _del_madrid(partido):
                continue
            vistos.add(partido["id"])
            elegidos.append({**partido, "liga": liga, "competicion": nombre})
    return elegidos, avisos


def _voto(encuesta):
    """Índice de la opción votada, o None si nadie votó.

    Con más de un votante (un grupo, por ejemplo) gana la opción más votada.
    """
    try:
        votos = [opcion.get("voter_count", 0) for opcion in encuesta["options"]]
    except (KeyError, TypeError, AttributeError):
        return None
    if not votos or max(votos) <= 0:
        return None
    return votos.index(max(votos))


def _resultado_real(pendiente, descargar):
    """Busca el partido en el marcador de su día. Devuelve (partido, error)."""
    fecha = datetime.date.fromisoformat(pendiente["fecha"])
    datos, error = descargar(
        URL_MARCADOR.format(liga=pendiente["liga"], fecha=fecha.strftime("%Y%m%d"))
    )
    if error:
        return None, error
    for partido in resultados.extraer_partidos(datos):
        if partido["id"] == pendiente["id"]:
            return partido, None
    return None, None


def cerrar_pendientes(estado, hoy, cerrar_encuesta, descargar=resultados.descargar_json):
    """Cierra las encuestas de días anteriores y actualiza el acumulado.

    `cerrar_encuesta(message_id)` devuelve la encuesta de Telegram (o lanza
    una excepción). Devuelve (líneas HTML del resumen, avisos).
    """
    lineas = []
    avisos = []
    if estado.get("temporada") != temporada(hoy):
        # Nueva temporada: el acumulado vuelve a cero.
        estado["temporada"] = temporada(hoy)
        estado["aciertos"] = 0
        estado["jugadas"] = 0

    siguen = []
    for pendiente in estado["pendientes"]:
        try:
            fecha = datetime.date.fromisoformat(pendiente["fecha"])
        except (KeyError, TypeError, ValueError):
            avisos.append("Porra: se descarta una encuesta guardada sin fecha válida")
            continue
        if fecha >= hoy:
            siguen.append(pendiente)
            continue

        partido, error = _resultado_real(pendiente, descargar)
        if error or partido is None or not partido["terminado"]:
            if (hoy - fecha).days > DIAS_MAXIMOS_PENDIENTE:
                avisos.append(
                    f"Porra: se descarta {pendiente['local']} – {pendiente['visitante']} "
                    "(sin resultado tras varios días)"
                )
            else:
                siguen.append(pendiente)
                if error:
                    avisos.append(f"Porra: {error}")
            continue

        try:
            encuesta = cerrar_encuesta(pendiente["message_id"])
        except Exception as error:
            # Si la encuesta ya estaba cerrada o se borró, no hay votos que leer.
            avisos.append(
                f"Porra: no se pudo cerrar la encuesta de {pendiente['local']} – "
                f"{pendiente['visitante']} ({error})"
            )
            continue

        linea = resultados.linea_partido(partido)
        voto = _voto(encuesta)
        real = ganador(partido)
        if voto is None or real is None:
            lineas.append(f"{linea} · no votaste")
            continue
        acierto = voto == real
        estado["jugadas"] += 1
        estado["aciertos"] += 1 if acierto else 0
        votado = html.escape(opciones(pendiente)[voto], quote=False)
        lineas.append(f"{linea} · {votado} {'✅' if acierto else '❌'}")

    estado["pendientes"] = siguen
    return lineas, avisos


def formatear_resumen(lineas, estado):
    """Mensaje HTML con los aciertos de ayer y el acumulado, o None sin líneas."""
    if not lineas:
        return None
    texto = ["<b>🎯 Porra</b>", "", *lineas, ""]
    texto.append(
        f"Temporada {html.escape(str(estado['temporada']))}: "
        f"{estado['aciertos']}/{estado['jugadas']} aciertos"
    )
    return "\n".join(texto)


def abrir_encuestas(estado, partidos, enviar_encuesta, hoy):
    """Envía una encuesta por partido y la apunta como pendiente.

    `enviar_encuesta(pregunta, opciones)` devuelve el mensaje de Telegram (o
    lanza una excepción). Devuelve la lista de avisos.
    """
    avisos = []
    ya_abiertas = {pendiente.get("id") for pendiente in estado["pendientes"]}
    for partido in partidos:
        if partido["id"] in ya_abiertas:
            # Por si la porra se ejecuta dos veces el mismo día.
            continue
        try:
            mensaje = enviar_encuesta(pregunta(partido), opciones(partido))
            message_id = mensaje["message_id"]
        except Exception as error:
            avisos.append(
                f"Porra: no se pudo enviar la encuesta de {partido['local']} – "
                f"{partido['visitante']} ({error})"
            )
            continue
        estado["pendientes"].append(
            {
                "message_id": message_id,
                "id": partido["id"],
                "liga": partido["liga"],
                "competicion": partido["competicion"],
                "fecha": hoy.isoformat(),
                "local": partido["local"],
                "visitante": partido["visitante"],
            }
        )
    return avisos


def texto_simulacion(estado, partidos, hoy):
    """Lo que haría la porra, sin hablar con Telegram (modo simulación)."""
    lineas = ["--- Porra (simulación: no se envía ni se cierra nada) ---"]
    anteriores = [p for p in estado["pendientes"] if p.get("fecha", "") < hoy.isoformat()]
    for pendiente in anteriores:
        lineas.append(
            f"Se cerraría la encuesta de {pendiente.get('local')} – {pendiente.get('visitante')}"
        )
    for partido in partidos:
        lineas.append(f"Encuesta: {pregunta(partido)}")
        lineas.append("   " + " / ".join(opciones(partido)))
    if len(lineas) == 1:
        lineas.append("Hoy no hay encuestas que cerrar ni partidos que pronosticar.")
    return "\n".join(lineas)
