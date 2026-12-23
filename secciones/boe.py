"""Lo útil del BOE de hoy: ayudas, becas, oposiciones, vivienda...

Fuente: API de datos abiertos del BOE
(https://www.boe.es/datosabiertos/api/boe/sumario/AAAAMMDD), gratuita y sin
clave. Se buscan en los títulos las palabras de config.json → secciones →
boe → palabras (por defecto, temas prácticos para cualquier ciudadano) y se
muestran como mucho 5 disposiciones con su enlace.

Detalle importante: esta API exige la cabecera "Accept: application/json"
(sin ella responde HTTP 400), y `ctx["descargar_json"]` no permite añadir
cabeceras. Por eso la sección trae su propia función de descarga con urllib,
con el mismo timeout (15 s) y User-Agent que el resto del proyecto.

Los domingos (y algún festivo) no hay BOE: la API responde 404 y la sección
simplemente no sale, sin avisos.
"""

import json
import re
import unicodedata
import urllib.error
import urllib.request

import fuentes
from secciones import comun


ID = "boe"
TITULO = "📜 BOE de hoy"
DESCRIPCION = "Disposiciones del BOE de hoy que contienen tus palabras clave"
MOMENTOS = ("manana",)
ORDEN = 40

URL = "https://www.boe.es/datosabiertos/api/boe/sumario/{fecha}"
URL_DIA = "https://www.boe.es/boe/dias/{anio}/{mes:02d}/{dia:02d}/"

PALABRAS_POR_DEFECTO = [
    "ayudas", "becas", "oposiciones", "vivienda", "subvenciones",
    "festivos", "fiestas laborales", "impuesto",
]
MAXIMO_RESULTADOS = 5
LARGO_TITULO = 170

# Secciones del BOE que interesan a un ciudadano. Se dejan fuera la IV
# (edictos de juzgados) y la V-A (contratos públicos), que son muchísimas
# entradas y casi nunca útiles.
SECCIONES_UTILES = {"1", "2B", "3", "5B"}

# Fórmula que separa el organismo del objeto de la disposición:
# ", por la que se convocan...", " mediante la cual se hace pública...".
SEPARADOR_OBJETO = re.compile(
    r",?\s+(?:por (?:la|el) (?:que|cual)|mediante (?:la|el) (?:que|cual))\s+",
    re.IGNORECASE,
)

TIMEOUT = 15
LIMITE_BYTES = comun.LIMITE_BYTES


def descargar_json_boe(url):
    """Descarga el sumario pidiendo JSON. Devuelve (datos, motivo).

    - (datos, None) si todo fue bien.
    - (None, None) si el BOE de ese día no existe (HTTP 404): no es un error.
    - (None, "motivo") ante cualquier otro fallo.
    """
    cabeceras = dict(fuentes.CABECERAS)
    cabeceras["Accept"] = "application/json"
    try:
        peticion = urllib.request.Request(url, headers=cabeceras)
        with urllib.request.urlopen(peticion, timeout=TIMEOUT) as respuesta:
            # Un byte de más para saber si se pasa del límite.
            datos = respuesta.read(LIMITE_BYTES + 1)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return None, None
        return None, f"HTTP {error.code}: {error.reason}"
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            return None, f"Timeout de {TIMEOUT} segundos."
        return None, f"Error de conexión: {error.reason}"
    except TimeoutError:
        return None, f"Timeout de {TIMEOUT} segundos."
    except OSError as error:
        return None, f"Error de red: {error}"
    except Exception as error:
        # Red de seguridad: urllib puede lanzar otras excepciones (por ejemplo
        # http.client.IncompleteRead si se corta la conexión a mitad de la
        # lectura). Una sección nunca debe dejar escapar una excepción.
        return None, f"Error inesperado al descargar: {type(error).__name__}: {error}"
    if len(datos) > LIMITE_BYTES:
        return None, "la respuesta del BOE es demasiado grande"
    try:
        return json.loads(datos.decode("utf-8", errors="replace")), None
    except (ValueError, RecursionError) as error:
        # RecursionError: un JSON con miles de corchetes anidados.
        return None, f"JSON inválido: {error}"


def normalizar(texto):
    """Minúsculas y sin tildes, para que 'Vivienda' y 'vivienda' coincidan."""
    sin_tildes = unicodedata.normalize("NFKD", str(texto or ""))
    sin_tildes = "".join(c for c in sin_tildes if not unicodedata.combining(c))
    return " ".join(sin_tildes.lower().split())


def como_lista(valor):
    """El JSON del BOE pone un objeto suelto cuando solo hay uno, y una lista
    cuando hay varios. Esta función lo convierte siempre en lista."""
    if isinstance(valor, list):
        return [v for v in valor if isinstance(v, dict)]
    if isinstance(valor, dict):
        return [valor]
    return []


def disposiciones(datos):
    """Recorre el sumario y devuelve [{"titulo", "url"}, ...].

    Estructura real: data → sumario → diario[] → seccion[] → departamento[]
    → epigrafe[] → item[] (en algunas secciones el item cuelga directamente
    del departamento, sin epígrafe).
    """
    if not isinstance(datos, dict):
        return []
    data = datos.get("data")
    sumario = data.get("sumario") if isinstance(data, dict) else None
    if not isinstance(sumario, dict):
        return []
    encontradas = []
    for diario in como_lista(sumario.get("diario")):
        for seccion in como_lista(diario.get("seccion")):
            if str(seccion.get("codigo")) not in SECCIONES_UTILES:
                continue
            for departamento in como_lista(seccion.get("departamento")):
                items = como_lista(departamento.get("item"))
                for epigrafe in como_lista(departamento.get("epigrafe")):
                    items.extend(como_lista(epigrafe.get("item")))
                for item in items:
                    titulo = item.get("titulo")
                    if isinstance(titulo, str) and titulo.strip():
                        encontradas.append({
                            "titulo": titulo.strip(),
                            "url": item.get("url_html"),
                        })
    return encontradas


def palabras_validas(opciones):
    """Palabras clave de las opciones, o las de por defecto."""
    palabras = opciones.get("palabras") if isinstance(opciones, dict) else None
    if isinstance(palabras, str):
        palabras = [palabras]
    if not isinstance(palabras, list):
        palabras = []
    limpias = [str(p).strip() for p in palabras if str(p).strip()]
    return limpias or PALABRAS_POR_DEFECTO


def partir_titulo(titulo):
    """Separa un título del BOE en (preámbulo, objeto).

    Los títulos suelen ser "Resolución de ..., del Departamento de
    Territorio, Vivienda y ..., por la que se otorga ...": lo que de verdad
    importa (el objeto) va detrás del "por la que". Si no hay esa fórmula,
    el preámbulo es "" y el objeto es el título entero.
    """
    coincidencia = SEPARADOR_OBJETO.search(titulo)
    if not coincidencia:
        return "", titulo
    return titulo[:coincidencia.start()], titulo[coincidencia.end():]


def parte_util(titulo):
    """Texto normalizado donde se buscan las palabras clave: solo el objeto.

    Si buscáramos en todo el título, "vivienda" coincidiría con el nombre del
    organismo ("Departamento de Territorio, Vivienda...") aunque la
    disposición no trate de vivienda.
    """
    return normalizar(partir_titulo(titulo)[1])


def titulo_corto(titulo):
    """Título para mostrar: 'Resolución de 9 de diciembre de 2026: se publica…'.

    Se quita el organismo del preámbulo (va hasta la primera coma) para que,
    al recortar, se vea el objeto y no solo la parte burocrática.
    """
    preambulo, objeto = partir_titulo(titulo)
    if not preambulo:
        return comun.recortar(objeto, LARGO_TITULO)
    tipo = comun.recortar(preambulo.split(",")[0], 60)
    return comun.recortar(f"{tipo}: {objeto}", LARGO_TITULO)


def coincidencias(lista, palabras):
    """Disposiciones cuyo título contiene alguna palabra: [(palabra, disp)].

    Tiene que haber una palabra que empiece igual: "impuesto" encuentra
    "impuestos", pero "oposiciones" no encuentra "proposiciones".
    """
    resultado = []
    for disposicion in lista:
        titulo = parte_util(disposicion["titulo"])
        for palabra in palabras:
            if re.search(rf"(?<!\w){re.escape(normalizar(palabra))}", titulo):
                resultado.append((palabra, disposicion))
                break
    return resultado


def generar(ctx):
    """Disposiciones del BOE de hoy que contienen las palabras clave."""
    hoy = ctx["hoy"]
    # Los domingos no se publica el BOE: ni siquiera se pregunta.
    if hoy.weekday() == 6:
        return None
    datos, motivo = descargar_json_boe(URL.format(fecha=hoy.strftime("%Y%m%d")))
    if motivo:
        return {"texto": None, "avisos": [motivo]}
    if datos is None:
        return None  # 404: hoy no hay BOE (festivo), no es un error

    lista = disposiciones(datos)
    if not lista:
        return {"texto": None, "avisos": ["sumario del BOE vacío o con formato inesperado"]}
    encontradas = coincidencias(lista, palabras_validas(ctx.get("opciones")))
    if not encontradas:
        return None

    lineas = [f"<i>{comun.fecha_legible(hoy).capitalize()} · temas que sigues</i>"]
    for palabra, disposicion in encontradas[:MAXIMO_RESULTADOS]:
        titulo = titulo_corto(disposicion["titulo"])
        lineas.append(
            f"• <b>{comun.escapar(palabra)}</b>: {comun.enlace(disposicion['url'], titulo)}"
        )
    sobran = len(encontradas) - MAXIMO_RESULTADOS
    if sobran > 0:
        url_dia = URL_DIA.format(anio=hoy.year, mes=hoy.month, dia=hoy.day)
        lineas.append(f"… y {sobran} más en el {comun.enlace(url_dia, 'sumario completo')}")
    return {"texto": "\n".join(lineas), "avisos": []}
