"""Turnos del boletín: decide si toca enviar ahora y evita repetirlo.

GitHub puede retrasar horas una ejecución programada (el 2026-12-23 la de las
07:17 empezó a las 14:59). Por eso el workflow se intenta cada 20 minutos y este
módulo decide: envía la primera ejecución que llegue dentro de un turno aún no
enviado, y las demás terminan en segundos sin hacer nada.

El estado es un JSON pequeño en la rama `historial`:

    {"turno": "2026-12-23-manana", "estado": "enviado", "intentos": 1}

- "reservado": se apunta y se sube ANTES de enviar. Si algo se corta a medias no
  se reintenta: es mejor perder un boletín que mandarlo repetido cada 20 minutos.
- "enviado": salió al menos un mensaje.
- "fallido": se sabe que no salió ninguno; se reintenta hasta MAX_INTENTOS veces.
"""

import json
import os
import sys
from datetime import datetime, time, timedelta


# (nombre, hora de inicio, hora de fin). La noche acaba al día siguiente: si a
# las 04:00 no ha salido, esas noticias ya van en el boletín de la mañana.
TURNOS = (
    ("manana", time(7, 15), time(15, 15)),
    ("tarde", time(15, 15), time(23, 15)),
    ("noche", time(23, 15), time(4, 0)),
)
MAX_INTENTOS = 3


def turno_actual(ahora):
    """Devuelve (momento, clave) del turno en curso, o (None, None).

    La clave lleva el día en que empezó el turno: a las 00:30 seguimos en la
    noche de ayer.
    """
    hora = ahora.time()
    for momento, inicio, fin in TURNOS:
        if inicio < fin:
            dentro, dia = inicio <= hora < fin, ahora.date()
        else:  # cruza la medianoche
            dentro = hora >= inicio or hora < fin
            dia = ahora.date() if hora >= inicio else ahora.date() - timedelta(days=1)
        if dentro:
            return momento, f"{dia.isoformat()}-{momento}"
    return None, None


def leer(ruta):
    """Lee el estado, o None si falta o no se entiende."""
    try:
        with open(ruta, encoding="utf-8") as archivo:
            estado = json.load(archivo)
    except (OSError, ValueError):
        return None
    if not isinstance(estado, dict) or not isinstance(estado.get("turno"), str):
        return None
    intentos = estado.get("intentos")
    if isinstance(intentos, bool) or not isinstance(intentos, int):
        estado["intentos"] = MAX_INTENTOS  # ante la duda, no se reintenta
    return estado


def escribir(ruta, turno, estado, intentos):
    """Guarda el estado con archivo temporal, para no dejarlo a medias."""
    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    temporal = ruta + ".tmp"
    with open(temporal, "w", encoding="utf-8", newline="\n") as archivo:
        json.dump({"turno": turno, "estado": estado, "intentos": intentos}, archivo)
    os.replace(temporal, ruta)


def reservar(ruta, ahora):
    """Reserva el turno si toca enviarlo. Devuelve (momento o "", explicación)."""
    momento, clave = turno_actual(ahora)
    if momento is None:
        return "", "Fuera de turno: no hay nada que enviar a esta hora."
    estado = leer(ruta)
    if estado is None:
        # Sin estado no se sabe si este turno ya salió. Se da por hecho, para
        # no repetirlo, y se empieza a enviar en el siguiente.
        escribir(ruta, clave, "enviado", 0)
        return "", f"Primer uso: {clave} se da por enviado; se empieza en el siguiente."
    intentos = 0
    if estado["turno"] == clave:
        intentos = estado["intentos"]
        if estado.get("estado") != "fallido":
            return "", f"{clave} ya está {estado.get('estado')}."
        if intentos >= MAX_INTENTOS:
            return "", f"{clave} ha fallado {intentos} veces; no se reintenta más."
    escribir(ruta, clave, "reservado", intentos + 1)
    return momento, f"Toca {clave} (intento {intentos + 1})."


def cerrar(ruta, enviados):
    """Apunta cómo acabó el turno reservado, según los mensajes enviados.

    Con `enviados=None` (no se sabe) lo deja reservado, y no se reintentará.
    """
    estado = leer(ruta)
    if estado is None or estado.get("estado") != "reservado":
        return "No hay ningún turno reservado."
    if enviados is None:
        return f"{estado['turno']}: el envío se cortó a medias; no se reintenta."
    final = "enviado" if enviados > 0 else "fallido"
    escribir(ruta, estado["turno"], final, estado["intentos"])
    return f"{estado['turno']}: {final} ({enviados} mensajes)."


def contar_enviados(ruta_log):
    """Cuenta en el registro del radar las líneas "Mensaje 3/40 enviado".

    El radar las escribe al acabar de enviar. Si no hay ninguna pero sí consta
    "Empieza el envío", pudo cortarse con mensajes ya enviados: devuelve None.
    Si tampoco consta eso, falló antes y no salió nada.
    """
    try:
        with open(ruta_log, encoding="utf-8", errors="replace") as archivo:
            lineas = [linea.rstrip() for linea in archivo]
    except OSError:  # el radar no llegó a ejecutarse
        return 0
    mensajes = [linea for linea in lineas if linea.startswith("Mensaje ")]
    if mensajes:
        return sum(1 for linea in mensajes if linea.endswith(" enviado"))
    return None if "Empieza el envío" in lineas else 0


def main(argumentos):
    """turnos.py reservar ESTADO | turnos.py cerrar ESTADO LOG"""
    if len(argumentos) == 2 and argumentos[0] == "reservar":
        momento, explicacion = reservar(argumentos[1], datetime.now())
        print(explicacion)
        salida = os.environ.get("GITHUB_OUTPUT")
        if salida:
            with open(salida, "a", encoding="utf-8") as archivo:
                archivo.write(f"momento={momento}\n")
        return 0
    if len(argumentos) == 3 and argumentos[0] == "cerrar":
        print(cerrar(argumentos[1], contar_enviados(argumentos[2])))
        return 0
    print(main.__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
