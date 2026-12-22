"""Secciones enchufables del boletín "esteroides".

Cada archivo de esta carpeta (salvo `comun.py` y los que empiezan por `_`) es
una sección independiente. `motor_secciones.py` las descubre solas: para añadir
una sección nueva basta con crear su archivo, sin tocar `noticias.py`.

Contrato de una sección (ver `secciones/tiempo.py` como ejemplo):

    ID = "tiempo"                 # igual que el nombre del archivo
    TITULO = "🌦️ El tiempo"       # cabecera en negrita que añade el motor
    DESCRIPCION = "Qué hace hoy"  # una línea para --listar-secciones
    MOMENTOS = ("manana",)        # cuándo entra con --secciones auto:
                                  # "manana" (07:17), "tarde" (15:17), "noche" (23:17)
    ORDEN = 10                    # posición en el boletín (menor = antes)
    DIAS_SEMANA = None            # opcional: (0,) = solo lunes; None = todos

    def generar(ctx):
        ...
        return {"texto": "cuerpo en HTML de Telegram", "avisos": []}
        # o None si hoy no hay nada que contar

El cuerpo solo puede usar las etiquetas que acepta Telegram: <b>, <i>, <u>,
<s>, <code>, <pre>, <a href="...">, <blockquote> y <tg-spoiler>. Todo texto que venga de
fuera se escapa con `comun.escapar`. Claves opcionales del resultado:

    "imagen": "https://..."       # la sección se envía como foto con caption
    "encuestas": [{"pregunta": "...", "opciones": ["a", "b"],
                   "correcta": 0, "explicacion": "..."}]   # quiz de Telegram

`ctx` es un diccionario con: `hoy` (date), `ahora` (datetime local),
`momento`, `descargar_json(url)` y `descargar_texto(url)` (devuelven
`(datos, motivo)`; `motivo` es None si fue bien), `opciones` (la parte de
`config.json` → `secciones` → ID, o {}), `radar` (el radar ya construido o
None), `registro` (historial o None) y `seguidos`.

Una sección nunca debe lanzar excepciones hacia fuera: el motor las captura de
todos modos y las convierte en avisos, para que una sección rota no tumbe el
boletín ni el envío de noticias.
"""
