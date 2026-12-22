"""Recordatorios personales: tareas de hoy y cuentas atrás.

No usa la red: todo sale de config.json → secciones → recordatorios:

    "recordatorios": {
        "semanales": [{"dia": "martes", "texto": "Sacar el reciclaje"}],
        "mensuales": [{"dia": 1, "texto": "Pagar el alquiler"}],
        "cuentas_atras": [{"fecha": "2027-08-01", "texto": "Vacaciones"}]
    }

- semanales: salen el día de la semana indicado (con o sin tilde).
- mensuales: salen ese día de cada mes. Si el mes no tiene ese día (un 31 en
  abril, un 30 en febrero), salen el último día del mes para no perderlos.
- cuentas_atras: dicen cuántos días faltan ("¡es hoy!" el mismo día). Las
  fechas que ya han pasado se ignoran sin aviso.

Las entradas mal escritas no rompen nada: se saltan y se explica el motivo en
los avisos. Si no hay nada configurado, la sección no sale (sin avisos).
"""

import calendar
import unicodedata
from datetime import date, datetime

import telegram_texto
from secciones import comun


ID = "recordatorios"
TITULO = "📌 Recordatorios"
DESCRIPCION = "Tus recordatorios de hoy (semanales y mensuales) y cuentas atrás de config.json"
MOMENTOS = ("manana",)
ORDEN = 8

MAXIMO_TEXTO = 120
MAXIMO_CUENTAS = 6
# Tope de entradas que se leen de cada lista (por si alguien pega miles).
MAXIMO_ENTRADAS = 100
# Tamaño visible máximo de cada bloque ("Hoy toca" y "Cuentas atrás"). Con
# muchos recordatorios largos el mensaje pasaría de lo que cabe cómodamente
# en Telegram; lo que no quepa se resume en "y N más".
MAXIMO_VISIBLE_BLOQUE = 500

# Días de la semana sin tildes → número de datetime.weekday() (lunes = 0).
DIAS = {
    "lunes": 0, "martes": 1, "miercoles": 2, "jueves": 3,
    "viernes": 4, "sabado": 5, "domingo": 6,
}


def como_dict(valor):
    """El valor si es un diccionario; si no, uno vacío (datos mal formados)."""
    return valor if isinstance(valor, dict) else {}


def dia_de_hoy(ctx):
    """La fecha de hoy del contexto (si falta o es rara, la del sistema)."""
    hoy = ctx.get("hoy")
    if isinstance(hoy, datetime):
        return hoy.date()
    if isinstance(hoy, date):
        return hoy
    return datetime.now().date()


def sin_tildes(texto):
    """'Miércoles' → 'miercoles' (minúsculas y sin acentos)."""
    descompuesto = unicodedata.normalize("NFD", texto.strip().lower())
    return "".join(c for c in descompuesto if unicodedata.category(c) != "Mn")


def texto_valido(entrada):
    """El texto del recordatorio limpio, o None si falta o no es una cadena."""
    texto = entrada.get("texto")
    if not isinstance(texto, str) or not texto.strip():
        return None
    return comun.recortar(texto, MAXIMO_TEXTO)


def lista_de(opciones, clave, avisos):
    """La lista `clave` de las opciones (vacía si no está o no es una lista)."""
    valor = opciones.get(clave)
    if valor is None:
        return []
    if not isinstance(valor, list):
        avisos.append(f"'{clave}' debe ser una lista; se ignora")
        return []
    if len(valor) > MAXIMO_ENTRADAS:
        avisos.append(f"'{clave}' tiene más de {MAXIMO_ENTRADAS} entradas; solo se leen las primeras")
    return valor[:MAXIMO_ENTRADAS]


def semanales_de_hoy(entradas, hoy, avisos):
    """Textos de los recordatorios semanales que tocan hoy."""
    hoy_numero = hoy.weekday()
    textos = []
    for posicion, entrada in enumerate(entradas, start=1):
        if not isinstance(entrada, dict):
            avisos.append(f"semanales n.º {posicion}: no es un objeto {{\"dia\", \"texto\"}}")
            continue
        texto = texto_valido(entrada)
        dia = entrada.get("dia")
        numero = DIAS.get(sin_tildes(dia)) if isinstance(dia, str) else None
        if texto is None:
            avisos.append(f"semanales n.º {posicion}: falta el texto")
            continue
        if numero is None:
            avisos.append(
                f"semanales n.º {posicion}: día {comun.recortar(repr(dia), 30)} no reconocido "
                f"(usa lunes, martes, miércoles…)"
            )
            continue
        if numero == hoy_numero:
            textos.append(texto)
    return textos


def dia_mensual(valor):
    """El día del mes como entero de 1 a 31, o None si no vale.

    Acepta 5 o "5"; rechaza booleanos, decimales como 5.5 y valores fuera de rango.
    """
    if isinstance(valor, bool):
        return None
    if isinstance(valor, str):
        try:
            # int() acepta " 5 " pero no "5.5" ni "cinco" (ValueError).
            valor = int(valor.strip())
        except ValueError:
            return None
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    if not isinstance(valor, int) or not 1 <= valor <= 31:
        return None
    return valor


def mensuales_de_hoy(entradas, hoy, avisos):
    """Textos de los recordatorios mensuales que tocan hoy."""
    ultimo_dia = calendar.monthrange(hoy.year, hoy.month)[1]
    textos = []
    for posicion, entrada in enumerate(entradas, start=1):
        if not isinstance(entrada, dict):
            avisos.append(f"mensuales n.º {posicion}: no es un objeto {{\"dia\", \"texto\"}}")
            continue
        texto = texto_valido(entrada)
        dia = dia_mensual(entrada.get("dia"))
        if texto is None:
            avisos.append(f"mensuales n.º {posicion}: falta el texto")
            continue
        if dia is None:
            avisos.append(
                f"mensuales n.º {posicion}: día {comun.recortar(repr(entrada.get('dia')), 30)} "
                f"no válido (debe ser un número del 1 al 31)"
            )
            continue
        # Un "31" en un mes de 30 días sale el día 30 (el último del mes).
        if min(dia, ultimo_dia) == hoy.day:
            textos.append(texto)
    return textos


def fecha_cuenta(valor):
    """'2027-08-01' → date, o None si no es una fecha ISO válida."""
    if not isinstance(valor, str):
        return None
    try:
        return date.fromisoformat(valor.strip())
    except ValueError:
        return None


def cuentas_atras(entradas, hoy, avisos):
    """Lista de (días que faltan, fecha, texto) de hoy en adelante, ordenada."""
    cuentas = []
    for posicion, entrada in enumerate(entradas, start=1):
        if not isinstance(entrada, dict):
            avisos.append(f"cuentas_atras n.º {posicion}: no es un objeto {{\"fecha\", \"texto\"}}")
            continue
        texto = texto_valido(entrada)
        fecha = fecha_cuenta(entrada.get("fecha"))
        if texto is None:
            avisos.append(f"cuentas_atras n.º {posicion}: falta el texto")
            continue
        if fecha is None:
            avisos.append(
                f"cuentas_atras n.º {posicion}: fecha {comun.recortar(repr(entrada.get('fecha')), 30)} "
                f"no válida (formato AAAA-MM-DD)"
            )
            continue
        dias = (fecha - hoy).days
        if dias >= 0:
            cuentas.append((dias, fecha, texto))
    cuentas.sort(key=lambda c: (c[0], c[2]))
    return cuentas


def linea_cuenta(dias, fecha, texto, hoy):
    """'• Vacaciones: faltan 222 días (1 de agosto de 2027)'."""
    nombre = f"<b>{comun.escapar(texto)}</b>"
    if dias == 0:
        return f"• 🎉 {nombre}: ¡es hoy!"
    cuando = f"{fecha.day} de {comun.MESES[fecha.month - 1]}"
    if fecha.year != hoy.year:
        cuando += f" de {fecha.year}"
    if dias == 1:
        return f"• {nombre}: ¡es mañana! <i>({cuando})</i>"
    return f"• {nombre}: faltan {comun.numero(dias)} días <i>({cuando})</i>"


def lineas_que_caben(lineas, maximo=MAXIMO_VISIBLE_BLOQUE):
    """Las primeras líneas que caben en `maximo` caracteres visibles.

    Si sobran, se añade "y N más" al final. Siempre se deja al menos una.
    """
    elegidas = []
    usado = 0
    for linea in lineas:
        largo = telegram_texto.longitud_visible_html(linea) + 1
        if elegidas and usado + largo > maximo:
            break
        elegidas.append(linea)
        usado += largo
    if len(elegidas) < len(lineas):
        elegidas.append(f"<i>y {len(lineas) - len(elegidas)} más</i>")
    return elegidas


def generar(ctx):
    """Recordatorios de hoy y cuentas atrás; None si no hay nada que contar."""
    opciones = como_dict(ctx.get("opciones"))
    hoy = dia_de_hoy(ctx)
    avisos = []
    de_hoy = semanales_de_hoy(lista_de(opciones, "semanales", avisos), hoy, avisos)
    de_hoy += mensuales_de_hoy(lista_de(opciones, "mensuales", avisos), hoy, avisos)
    cuentas = cuentas_atras(lista_de(opciones, "cuentas_atras", avisos), hoy, avisos)

    bloques = []
    if de_hoy:
        lineas = lineas_que_caben([f"• {comun.escapar(t)}" for t in de_hoy])
        bloques.append("✅ <b>Hoy toca</b>\n" + "\n".join(lineas))
    if cuentas:
        lineas = [linea_cuenta(d, f, t, hoy) for d, f, t in cuentas]
        # Como mucho MAXIMO_CUENTAS y, además, que quepan en el bloque.
        lineas = lineas_que_caben(lineas[:MAXIMO_CUENTAS])
        if len(cuentas) > MAXIMO_CUENTAS:
            # Si lineas_que_caben ya puso "y N más", se cambia por el total real.
            if lineas[-1].startswith("<i>y "):
                lineas.pop()
            mostradas = len(lineas)
            lineas.append(f"<i>y {len(cuentas) - mostradas} más</i>")
        bloques.append("⏳ <b>Cuentas atrás</b>\n" + "\n".join(lineas))
    if not bloques:
        return {"texto": None, "avisos": avisos} if avisos else None
    cabecera = f"<i>{comun.fecha_legible(hoy).capitalize()}</i>"
    return {"texto": cabecera + "\n" + "\n\n".join(bloques), "avisos": avisos}
