"""Portada del boletín en Telegram: el primer mensaje, que hace de índice.

Es el único que suena, así que la notificación del móvil enseña un resumen y no
una noticia cualquiera. Se envía primero sin enlaces y, cuando ya han salido los
demás mensajes, se edita para que cada categoría lleve a su primera noticia.

Se activa en config.json:
    "portada": {"activa": true, "web": "https://usuario.github.io/repo/"}

Módulo puro: no usa red ni lee credenciales.
"""

import html

from secciones import comun


NOMBRES = {
    "manana": "☀️ Boletín de la mañana",
    "tarde": "🌇 Boletín de la tarde",
    "noche": "🌙 Boletín de la noche",
}
MAXIMO_SEGUIDAS = 3
# Mensajes que no son noticias: (categoría del mensaje, nombre en el índice).
EXTRAS = (
    ("resultados", "⚽ Resultados de ayer"),
    ("tendencias", "🔎 Tendencias"),
    ("efemeride", "📜 Tal día como hoy"),
    ("secciones", "🧩 Secciones y juegos"),
)


def opciones(datos_config):
    """Lee la clave "portada" de config.json. Devuelve {"web"} o None."""
    datos = datos_config.get("portada") if isinstance(datos_config, dict) else None
    if not isinstance(datos, dict) or datos.get("activa") is not True:
        return None
    return {"web": comun.url_segura(datos.get("web"))}


def _enlazar(texto, url):
    """`texto` ya va escapado; la URL la construye este módulo."""
    return f'<a href="{html.escape(url, quote=True)}">{texto}</a>' if url else texto


def texto(radar, mensajes, momento, dia, enlaces=None):
    """HTML de la portada. `enlaces` es {categoría: URL de su primer mensaje}."""
    enlaces = enlaces or {}
    categorias = [c for c in radar.get("categorias") or [] if c.get("noticias")]
    total = sum(len(c["noticias"]) for c in categorias)
    lineas = [
        f"<b>{NOMBRES.get(momento, '📰 Boletín')}</b>",
        f"<i>{comun.fecha_legible(dia)} · "
        f"{comun.cantidad_con_nombre(total, 'noticia', 'noticias')}</i>",
    ]
    seguidas = [n for c in categorias for n in c["noticias"] if n.get("seguido")]
    if seguidas:
        lineas += ["", "⭐ <b>De los tuyos</b>"]
        lineas += [
            f"• {comun.enlace(n.get('enlace'), comun.recortar(n.get('titulo') or '(sin título)', 110))}"
            for n in seguidas[:MAXIMO_SEGUIDAS]
        ]
        if len(seguidas) > MAXIMO_SEGUIDAS:
            lineas.append(f"<i>…y {len(seguidas) - MAXIMO_SEGUIDAS} más</i>")
    indice = [
        f"▸ {_enlazar(comun.escapar(c['titulo']), enlaces.get(c['id']))} · {len(c['noticias'])}"
        for c in categorias
    ]
    presentes = {m.get("categoria") for m in mensajes}
    indice += [f"▸ {_enlazar(nombre, enlaces.get(clave))}"
               for clave, nombre in EXTRAS if clave in presentes]
    if indice:
        lineas += ["", "<b>En esta edición</b>"] + indice
    return "\n".join(lineas)


def botones(web):
    """Teclado con los botones de la web, o None si no hay dirección."""
    if not web:
        return None
    base = web.rstrip("/")
    return {"inline_keyboard": [[
        {"text": "🌐 Leer en la web", "url": f"{base}/index.html"},
        {"text": "🎯 Jugar", "url": f"{base}/juego.html"},
    ]]}


def crear(radar, mensajes, momento, dia, web):
    """Mensaje de portada con la forma que espera telegram_envio."""
    mensaje = {
        "tipo": "portada",
        "categoria": None,
        "noticias": [],
        "texto": texto(radar, mensajes, momento, dia),
        "obligatoria": False,
    }
    teclado = botones(web)
    if teclado:
        mensaje["botones"] = teclado
    return mensaje


def enlaces_a_mensajes(chat_id, resultados):
    """{categoría: URL de su primer mensaje entregado}, o {} si no se puede.

    Solo los canales y supergrupos tienen enlaces a mensajes: su id empieza
    por -100 (o es un @nombre público). Un chat privado no los admite.
    """
    chat = str(chat_id or "")
    if chat.startswith("-100") and chat[4:].isdigit():
        base = f"https://t.me/c/{chat[4:]}"
    elif chat.startswith("@") and chat[1:].replace("_", "").isalnum():
        base = f"https://t.me/{chat[1:]}"
    else:
        return {}
    enlaces = {}
    for resultado in resultados:
        categoria, numero = resultado.get("categoria"), resultado.get("message_id")
        if categoria and numero and resultado.get("ok"):
            enlaces.setdefault(categoria, f"{base}/{numero}")
    return enlaces
