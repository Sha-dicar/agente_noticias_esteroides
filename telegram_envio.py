"""Envío de mensajes a Telegram con la Bot API, usando solo la librería estándar.

El token nunca forma parte de los mensajes de error: este módulo los redacta y
no expone la URL de la API ni los detalles crudos de las excepciones.
"""

import json
import os
import time
import urllib.error
import urllib.request

import telegram_texto


RUTA_POR_DEFECTO = "~/.telegramAPI/agente_noticias.env"
LIMITE_TEXTO = telegram_texto.LIMITE_TEXTO
LIMITE_CAPTION = telegram_texto.LIMITE_CAPTION
CLAVES = ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")


class ErrorTelegram(Exception):
    """Error controlado de Telegram con un mensaje seguro (sin secretos)."""


def _texto_seguro(texto, token):
    """Oculta el token si apareciera dentro de un texto."""
    if token and texto:
        return texto.replace(token, "[oculto]")
    return texto


def _descripcion_api(datos, token):
    """Devuelve el código y la descripción de una respuesta JSON de Telegram."""
    codigo = datos.get("error_code") or "desconocido"
    descripcion = datos.get("description") or "sin descripción"
    return (
        f"Error de Telegram {codigo}: "
        f"{_texto_seguro(str(descripcion), token)}"
    )


def _error_http(error, token):
    """Extrae código y descripción de un error HTTP sin usar la URL."""
    descripcion = None
    try:
        cuerpo = error.read()
    except Exception:
        cuerpo = b""

    if cuerpo:
        try:
            datos = json.loads(cuerpo.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            datos = None
        if isinstance(datos, dict) and datos.get("description"):
            descripcion = datos["description"]

    if descripcion:
        return f"HTTP {error.code}: {_texto_seguro(str(descripcion), token)}"
    return f"HTTP {error.code}: no se pudo leer la descripción de Telegram."


def _credenciales_desde_entorno():
    """Devuelve las credenciales de las variables de entorno, si existen.

    Si no hay ninguna variable definida, devuelve None para permitir el uso
    del archivo local. Si hay alguna pero falta la otra, el error solo nombra
    la clave ausente y nunca su valor.
    """
    datos = {
        clave: (os.environ.get(clave) or "").strip()
        for clave in CLAVES
    }
    if not any(datos.values()):
        return None

    faltan = [clave for clave in CLAVES if not datos[clave]]
    if faltan:
        raise ErrorTelegram(
            "Faltan variables de entorno de Telegram: "
            + ", ".join(faltan)
            + "."
        )
    return datos


def leer_credenciales(ruta=None):
    """Lee las credenciales del entorno o del archivo CLAVE=valor.

    Las variables de entorno tienen prioridad para que GitHub Actions pueda
    usar secretos sin escribir archivos. Si no hay variables, se lee el
    archivo local. Acepta BOM (utf-8-sig), líneas vacías y comentarios que
    empiezan por #. Si falta alguna clave, el error solo nombra la clave,
    nunca su valor.
    """
    credenciales_entorno = _credenciales_desde_entorno()
    if credenciales_entorno is not None:
        return credenciales_entorno

    ruta_archivo = os.path.expanduser(ruta or RUTA_POR_DEFECTO)

    try:
        with open(ruta_archivo, encoding="utf-8-sig") as archivo:
            lineas = archivo.readlines()
    except OSError:
        raise ErrorTelegram(
            "No se pudo leer el archivo de credenciales de Telegram: "
            f"'{ruta_archivo}'."
        ) from None

    datos = {}
    for linea in lineas:
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        datos[clave.strip()] = valor.strip()

    faltan = [clave for clave in CLAVES if not datos.get(clave)]
    if faltan:
        raise ErrorTelegram(
            "Faltan claves en el archivo de credenciales de Telegram: "
            + ", ".join(faltan)
            + "."
        )

    return {clave: datos[clave] for clave in CLAVES}


def _credenciales_validas(credenciales):
    """Devuelve token y chat_id o lanza un error seguro."""
    token = (credenciales or {}).get("TELEGRAM_BOT_TOKEN")
    chat_id = (credenciales or {}).get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        raise ErrorTelegram("Faltan las credenciales de Telegram.")
    return token, chat_id


def _peticion(metodo, datos, credenciales, timeout=15):
    """Envía una petición JSON a la Bot API y devuelve el resultado."""
    token, chat_id = _credenciales_validas(credenciales)

    datos = dict(datos)
    datos["chat_id"] = chat_id
    url = f"https://api.telegram.org/bot{token}/{metodo}"
    peticion = urllib.request.Request(
        url,
        data=json.dumps(datos).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(peticion, timeout=timeout) as respuesta:
            cuerpo = respuesta.read()
    except urllib.error.HTTPError as error:
        raise ErrorTelegram(_error_http(error, token)) from None
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise ErrorTelegram(
                "Timeout al conectar con Telegram."
            ) from None
        raise ErrorTelegram("Error de conexión con Telegram.") from None
    except TimeoutError:
        raise ErrorTelegram("Timeout al conectar con Telegram.") from None
    except OSError:
        raise ErrorTelegram("Error de red al conectar con Telegram.") from None
    except Exception:
        raise ErrorTelegram(
            "Error inesperado al enviar el mensaje a Telegram."
        ) from None

    try:
        respuesta_json = json.loads(cuerpo.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ErrorTelegram(
            "Telegram devolvió una respuesta que no se pudo interpretar."
        ) from None

    if not isinstance(respuesta_json, dict):
        raise ErrorTelegram("Telegram devolvió una respuesta no válida.")

    if not respuesta_json.get("ok"):
        raise ErrorTelegram(_descripcion_api(respuesta_json, token))

    return respuesta_json.get("result")


def enviar_mensaje(texto, credenciales, timeout=15, silencioso=False):
    """Envía un mensaje HTML y devuelve el resultado de Telegram.

    Valida el texto visible en unidades UTF-16, que es como Telegram mide el
    límite. Lanza ErrorTelegram ante cualquier fallo, sin incluir la URL ni el
    token. Con `silencioso=True`, Telegram no hace sonar la notificación.
    """
    if not isinstance(texto, str) or not texto:
        raise ErrorTelegram(
            "El mensaje debe tener entre 1 y 4096 unidades UTF-16 visibles."
        )

    longitud = telegram_texto.longitud_visible_html(texto)
    if longitud < 1:
        raise ErrorTelegram(
            "El mensaje debe tener entre 1 y 4096 unidades UTF-16 visibles."
        )
    if longitud > LIMITE_TEXTO:
        raise ErrorTelegram(
            "El mensaje supera el límite de 4096 unidades UTF-16 visibles."
        )

    datos = {
        "text": texto,
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
        "disable_notification": bool(silencioso),
    }
    return _peticion("sendMessage", datos, credenciales, timeout)


def enviar_foto(foto, caption, credenciales, timeout=15, silencioso=False):
    """Envía una foto por URL con un caption HTML opcional.

    Con `silencioso=True`, Telegram no hace sonar la notificación.
    """
    if not isinstance(foto, str) or not foto.strip():
        raise ErrorTelegram("La foto debe ser una URL válida.")

    if caption is None:
        caption = ""
    if not isinstance(caption, str):
        raise ErrorTelegram("El caption de la foto debe ser texto.")

    if (
        caption
        and telegram_texto.longitud_visible_html(caption) > LIMITE_CAPTION
    ):
        raise ErrorTelegram(
            "El caption de la foto supera el límite de 1024 "
            "unidades UTF-16 visibles."
        )

    datos = {"photo": foto.strip()}
    datos["disable_notification"] = bool(silencioso)
    if caption:
        datos["caption"] = caption
        datos["parse_mode"] = "HTML"

    return _peticion("sendPhoto", datos, credenciales, timeout)


def _resultado(mensaje, ok, error, metodo):
    """Construye el resultado homogéneo de un mensaje."""
    return {
        "tipo": mensaje.get("tipo", "texto"),
        "categoria": mensaje.get("categoria"),
        "noticias": list(mensaje.get("noticias") or []),
        "ok": ok,
        "error": error,
        "metodo": metodo,
        "obligatoria": bool(mensaje.get("obligatoria", True)),
    }


def enviar_mensajes(mensajes, credenciales, pausa=1.1):
    """Envía los mensajes y devuelve un resultado por cada uno.

    El primer mensaje entregado con éxito suena; los siguientes se envían en
    silencio. Las fotos normales caen a texto si Telegram rechaza la imagen.
    Las fotos con caption largo son opcionales: el texto completo que las
    acompaña es el mensaje obligatorio. No se detiene al primer fallo.
    """
    resultados = []
    total = len(mensajes)
    primero_entregado = False

    for indice, mensaje in enumerate(mensajes):
        tipo = mensaje.get("tipo", "texto")
        obligatoria = bool(mensaje.get("obligatoria", True))
        silencioso = primero_entregado

        if tipo == "foto" and mensaje.get("imagen"):
            try:
                enviar_foto(
                    mensaje.get("imagen"),
                    mensaje.get("caption") or "",
                    credenciales,
                    silencioso=silencioso,
                )
                resultado = _resultado(
                    mensaje, True, None, "sendPhoto"
                )
            except ErrorTelegram as error:
                if not obligatoria:
                    resultado = _resultado(
                        mensaje,
                        False,
                        error.args[0] if error.args else "Error de Telegram.",
                        "sendPhoto",
                    )
                else:
                    try:
                        enviar_mensaje(
                            mensaje.get("texto") or "",
                            credenciales,
                            silencioso=silencioso,
                        )
                        resultado = _resultado(
                            mensaje, True, None, "fallback_texto"
                        )
                    except ErrorTelegram as error_fallback:
                        resultado = _resultado(
                            mensaje,
                            False,
                            (
                                error_fallback.args[0]
                                if error_fallback.args
                                else "Error de Telegram."
                            ),
                            "fallback_texto",
                        )
            except Exception:
                resultado = _resultado(
                    mensaje,
                    False,
                    "Error inesperado al enviar la foto.",
                    "sendPhoto",
                )
        else:
            try:
                enviar_mensaje(
                    mensaje.get("texto") or "",
                    credenciales,
                    silencioso=silencioso,
                )
                resultado = _resultado(
                    mensaje, True, None, "sendMessage"
                )
            except ErrorTelegram as error:
                resultado = _resultado(
                    mensaje,
                    False,
                    error.args[0] if error.args else "Error de Telegram.",
                    "sendMessage",
                )
            except Exception:
                resultado = _resultado(
                    mensaje,
                    False,
                    "Error inesperado al enviar el mensaje.",
                    "sendMessage",
                )

        resultados.append(resultado)
        if resultado["ok"]:
            primero_entregado = True

        if indice < total - 1:
            time.sleep(pausa)

    return resultados


def noticias_entregadas(mensajes, resultados):
    """Devuelve las noticias cuyos mensajes obligatorios se entregaron todos.

    Una noticia con foto y texto completo solo cuenta si ambos mensajes
    obligatorios fueron bien. La foto opcional no impide registrarla.
    """
    estado = {}
    orden = []

    for mensaje, resultado in zip(mensajes, resultados):
        if not mensaje.get("obligatoria", True):
            continue
        if mensaje.get("tipo") == "resumen":
            continue

        for noticia in mensaje.get("noticias") or []:
            clave = id(noticia)
            if clave not in estado:
                estado[clave] = True
                orden.append((clave, noticia))
            estado[clave] = estado[clave] and bool(resultado.get("ok"))

    return [noticia for clave, noticia in orden if estado[clave]]
