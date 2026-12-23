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


# Archivo local de credenciales de ESTE bot (el proyecto original usaba
# agente_noticias.env: así no se mezclan los dos canales de Telegram).
RUTA_POR_DEFECTO = "~/.telegramAPI/agente_noticias_esteroides.env"
LIMITE_TEXTO = telegram_texto.LIMITE_TEXTO
LIMITE_CAPTION = telegram_texto.LIMITE_CAPTION
CLAVES = ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")


# Si Telegram responde 429 (demasiadas peticiones), se espera el tiempo que
# indica y se reintenta una sola vez. El control antiflood por minuto en un
# mismo chat suele pedir entre 31 y 60 s tras una ráfaga larga (radar + porra),
# así que damos margen hasta 90 s (el workflow dispone de 20 minutos).
TOPE_ESPERA_429 = 90
ESPERA_429_POR_DEFECTO = 5


class ErrorTelegram(Exception):
    """Error controlado de Telegram con un mensaje seguro (sin secretos)."""


class ErrorLimiteTelegram(ErrorTelegram):
    """Error 429 de Telegram, con los segundos que hay que esperar."""

    def __init__(self, mensaje, espera):
        super().__init__(mensaje)
        self.espera = espera


def _espera_solicitada(datos):
    """Lee parameters.retry_after; si no es válido, usa la espera por defecto."""
    parametros = datos.get("parameters") if isinstance(datos, dict) else None
    valor = (
        parametros.get("retry_after") if isinstance(parametros, dict) else None
    )
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return ESPERA_429_POR_DEFECTO
    if valor < 0:
        return ESPERA_429_POR_DEFECTO
    return valor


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


def _datos_http(error):
    """Lee el cuerpo JSON de un error HTTP; devuelve None si no es un dict."""
    try:
        cuerpo = error.read()
    except Exception:
        cuerpo = b""

    if not cuerpo:
        return None
    try:
        datos = json.loads(cuerpo.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return datos if isinstance(datos, dict) else None


def _mensaje_http(codigo, datos, token):
    """Redacta el error HTTP con código y descripción, sin usar la URL."""
    descripcion = datos.get("description") if datos else None
    if descripcion:
        return f"HTTP {codigo}: {_texto_seguro(str(descripcion), token)}"
    return f"HTTP {codigo}: no se pudo leer la descripción de Telegram."


def _error_http(error, token):
    """Extrae código y descripción de un error HTTP sin usar la URL."""
    return _mensaje_http(error.code, _datos_http(error), token)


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
    except UnicodeDecodeError:
        # Windows PowerShell 5.1 guarda en UTF-16 al redirigir con ">".
        raise ErrorTelegram(
            "El archivo de credenciales de Telegram debe estar guardado en "
            f"UTF-8: '{ruta_archivo}'."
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
    """Envía una petición JSON a la Bot API y devuelve el resultado.

    Si Telegram responde 429, espera el tiempo indicado (hasta un tope) y
    reintenta una sola vez.
    """
    token, chat_id = _credenciales_validas(credenciales)

    datos = dict(datos)
    datos["chat_id"] = chat_id
    url = f"https://api.telegram.org/bot{token}/{metodo}"
    contenido = json.dumps(datos).encode("utf-8")

    try:
        return _enviar_una_vez(url, contenido, token, timeout)
    except ErrorLimiteTelegram as limite:
        if limite.espera > TOPE_ESPERA_429:
            raise ErrorTelegram(
                "Error de Telegram 429: demasiadas peticiones. Telegram pide "
                f"esperar {limite.espera:g} s, más del máximo de "
                f"{TOPE_ESPERA_429} s."
            ) from None
        time.sleep(limite.espera)

    # Segundo y último intento: cualquier error se informa tal cual.
    return _enviar_una_vez(url, contenido, token, timeout)


def _enviar_una_vez(url, contenido, token, timeout):
    """Hace un intento de envío; lanza ErrorLimiteTelegram si hay un 429."""
    peticion = urllib.request.Request(
        url,
        data=contenido,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(peticion, timeout=timeout) as respuesta:
            cuerpo = respuesta.read()
    except urllib.error.HTTPError as error:
        datos_error = _datos_http(error)
        mensaje = _mensaje_http(error.code, datos_error, token)
        if error.code == 429:
            raise ErrorLimiteTelegram(
                mensaje, _espera_solicitada(datos_error)
            ) from None
        raise ErrorTelegram(mensaje) from None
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
        mensaje = _descripcion_api(respuesta_json, token)
        if respuesta_json.get("error_code") == 429:
            raise ErrorLimiteTelegram(
                mensaje, _espera_solicitada(respuesta_json)
            )
        raise ErrorTelegram(mensaje)

    return respuesta_json.get("result")


def _comprobar_texto(texto):
    """Lanza ErrorTelegram si el texto está vacío o pasa del límite."""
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


def enviar_mensaje(texto, credenciales, timeout=15, silencioso=False, botones=None):
    """Envía un mensaje HTML y devuelve el resultado de Telegram.

    Valida el texto visible en unidades UTF-16, que es como Telegram mide el
    límite. Lanza ErrorTelegram ante cualquier fallo, sin incluir la URL ni el
    token. Con `silencioso=True`, Telegram no hace sonar la notificación.
    `botones` es un teclado de enlaces ("inline_keyboard") opcional.
    """
    _comprobar_texto(texto)
    datos = {
        "text": texto,
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
        "disable_notification": bool(silencioso),
    }
    if botones:
        datos["reply_markup"] = botones
    return _peticion("sendMessage", datos, credenciales, timeout)


def editar_mensaje(message_id, texto, credenciales, timeout=15, botones=None):
    """Cambia el texto de un mensaje ya enviado (Telegram no notifica nada)."""
    _comprobar_texto(texto)
    datos = {
        "message_id": message_id,
        "text": texto,
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
    }
    if botones:
        # Sin repetir los botones, la edición los quitaría.
        datos["reply_markup"] = botones
    return _peticion("editMessageText", datos, credenciales, timeout)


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


def enviar_encuesta(
    pregunta,
    opciones,
    credenciales,
    timeout=15,
    silencioso=True,
    correcta=None,
    explicacion=None,
):
    """Envía una encuesta (la de la porra) y devuelve el mensaje de Telegram.

    Telegram limita la pregunta a 300 unidades UTF-16, cada opción a 100 y el
    total entre 2 y 10 opciones. Por defecto va en silencio para no hacer sonar
    el móvil una vez por partido. Con `correcta` (posición de la respuesta
    buena) se envía como quiz: Telegram marca el acierto al votar y enseña la
    `explicacion` (hasta 200 unidades UTF-16).
    """
    if (
        not isinstance(pregunta, str)
        or not 1 <= telegram_texto.unidades_utf16(pregunta) <= 300
    ):
        raise ErrorTelegram(
            "La pregunta de la encuesta debe tener 1-300 unidades UTF-16."
        )
    if not 2 <= len(opciones) <= 10 or any(
        not isinstance(opcion, str)
        or not 1 <= telegram_texto.unidades_utf16(opcion) <= 100
        for opcion in opciones
    ):
        raise ErrorTelegram(
            "La encuesta necesita entre 2 y 10 opciones de 1-100 unidades UTF-16."
        )
    datos = {
        "question": pregunta,
        "options": [{"text": opcion} for opcion in opciones],
        "disable_notification": bool(silencioso),
    }
    if correcta is not None:
        if (
            isinstance(correcta, bool)
            or not isinstance(correcta, int)
            or not 0 <= correcta < len(opciones)
        ):
            raise ErrorTelegram("La respuesta correcta del quiz no es válida.")
        datos["type"] = "quiz"
        # Desde la Bot API 9.6 (abril de 2026) es una lista: puede haber varias
        # respuestas correctas. El antiguo "correct_option_id" ya no existe.
        datos["correct_option_ids"] = [correcta]
        if explicacion:
            if telegram_texto.unidades_utf16(explicacion) > 200:
                raise ErrorTelegram(
                    "La explicación del quiz no puede pasar de 200 unidades UTF-16."
                )
            datos["explanation"] = explicacion
    return _peticion("sendPoll", datos, credenciales, timeout)


def cerrar_encuesta(message_id, credenciales, timeout=15):
    """Cierra una encuesta enviada por el bot y devuelve sus resultados.

    Telegram devuelve la encuesta con cuántos votos tiene cada opción
    ("voter_count"); así se sabe qué votó el usuario sin leer sus mensajes.
    """
    return _peticion("stopPoll", {"message_id": message_id}, credenciales, timeout)


def _resultado(mensaje, ok, error, metodo, enviado=None):
    """Construye el resultado homogéneo de un mensaje.

    `enviado` es lo que devolvió Telegram: de ahí sale el número del mensaje,
    que sirve para enlazarlo desde la portada.
    """
    return {
        "message_id": enviado.get("message_id") if isinstance(enviado, dict) else None,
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
    acompaña es el mensaje obligatorio. Una foto opcional con `respaldo_texto`
    lleva su único texto en el caption, así que también cae a texto. No se
    detiene al primer fallo.
    """
    resultados = []
    total = len(mensajes)
    primero_entregado = False

    for indice, mensaje in enumerate(mensajes):
        tipo = mensaje.get("tipo", "texto")
        obligatoria = bool(mensaje.get("obligatoria", True))
        silencioso = primero_entregado

        if tipo == "encuesta" and isinstance(mensaje.get("encuesta"), dict):
            # Quiz o encuesta de una sección: siempre opcional y en silencio.
            encuesta = mensaje["encuesta"]
            try:
                enviar_encuesta(
                    encuesta.get("pregunta") or "",
                    list(encuesta.get("opciones") or []),
                    credenciales,
                    correcta=encuesta.get("correcta"),
                    explicacion=encuesta.get("explicacion"),
                )
                resultado = _resultado(mensaje, True, None, "sendPoll")
            except ErrorTelegram as error:
                resultado = _resultado(
                    mensaje,
                    False,
                    error.args[0] if error.args else "Error de Telegram.",
                    "sendPoll",
                )
            except Exception:
                resultado = _resultado(
                    mensaje, False, "Error inesperado al enviar la encuesta.", "sendPoll"
                )
        elif tipo == "foto" and mensaje.get("imagen"):
            try:
                enviado = enviar_foto(
                    mensaje.get("imagen"),
                    mensaje.get("caption") or "",
                    credenciales,
                    silencioso=silencioso,
                )
                resultado = _resultado(
                    mensaje, True, None, "sendPhoto", enviado
                )
            except ErrorTelegram as error:
                texto_error = (
                    error.args[0] if error.args else "Error de Telegram."
                )
                # Si el fallo es un 429 que superó el tope de espera, no
                # lanzamos fallback_texto encima contra la API bloqueada.
                tiene_respaldo = obligatoria or mensaje.get("respaldo_texto")
                if not tiene_respaldo or "429" in texto_error:
                    resultado = _resultado(
                        mensaje,
                        False,
                        texto_error,
                        "sendPhoto",
                    )
                else:
                    try:
                        enviado = enviar_mensaje(
                            mensaje.get("texto") or "",
                            credenciales,
                            silencioso=silencioso,
                        )
                        resultado = _resultado(
                            mensaje, True, None, "fallback_texto", enviado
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
            # Los botones solo se pasan si los hay (la portada).
            extra = {"botones": mensaje["botones"]} if mensaje.get("botones") else {}
            try:
                enviado = enviar_mensaje(
                    mensaje.get("texto") or "",
                    credenciales,
                    silencioso=silencioso,
                    **extra,
                )
                resultado = _resultado(
                    mensaje, True, None, "sendMessage", enviado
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
