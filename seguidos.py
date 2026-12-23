"""Jugadores y equipos seguidos (clave "seguidos" de config.json).

La lista se usa para dos cosas:
- marcar con ⭐ las noticias que los mencionan y ponerlas primero en su
  categoría;
- buscar sus estadísticas en los partidos de la NBA de la noche anterior.

Formato en config.json:
    "seguidos": {
      "jugadores": [{"nombre": "Luka Dončić", "buscar": ["Doncic"]}],
      "equipos": [{"nombre": "Golden State Warriors", "buscar": ["Warriors"]}]
    }
"buscar" es opcional: textos que también cuentan como mención (apellidos,
apodos). Se comparan sin mayúsculas ni tildes y como palabras completas.
"""

import re
import unicodedata


TIPOS = {"jugadores": "jugador", "equipos": "equipo"}

# Por defecto, la etiqueta ⭐ solo se aplica a categorías deportivas para evitar
# falsos positivos como "Dynasty Warriors" en videojuegos o "curry" en ciencia.
CATEGORIAS_DEPORTES = frozenset({"futbol", "baloncesto", "nba"})


def normalizar(texto):
    """Minúsculas y sin tildes, para comparar "Dončić" con "doncic"."""
    descompuesto = unicodedata.normalize("NFKD", str(texto or "").lower())
    return "".join(c for c in descompuesto if not unicodedata.combining(c))


def _texto_valido(valor):
    return isinstance(valor, str) and bool(valor.strip())


def validar_seguidos(datos):
    """Devuelve (lista, error) a partir del contenido completo de config.json.

    La lista tiene un diccionario por seguido con nombre, tipo ("jugador" o
    "equipo") y claves (nombre y textos de "buscar", ya normalizados). Sin la
    clave "seguidos" devuelve una lista vacía: es opcional.
    """
    bruto = datos.get("seguidos") if isinstance(datos, dict) else None
    if bruto is None:
        return [], None
    if not isinstance(bruto, dict):
        return None, '"seguidos" debe ser un objeto JSON'

    lista = []
    for clave, tipo in TIPOS.items():
        entradas = bruto.get(clave, [])
        if not isinstance(entradas, list):
            return None, f'"seguidos.{clave}" debe ser una lista'
        for entrada in entradas:
            if not isinstance(entrada, dict) or not _texto_valido(
                entrada.get("nombre")
            ):
                return None, (
                    f'cada elemento de "seguidos.{clave}" debe tener "nombre" '
                    "como texto no vacío"
                )
            buscar = entrada.get("buscar", [])
            if not isinstance(buscar, list) or not all(
                _texto_valido(texto) for texto in buscar
            ):
                return None, (
                    f'"buscar" de "{entrada["nombre"]}" debe ser una lista de '
                    "textos no vacíos"
                )
            claves = []
            for texto in [entrada["nombre"], *buscar]:
                normalizado = " ".join(normalizar(texto).split())
                if normalizado not in claves:
                    claves.append(normalizado)
            lista.append(
                {"nombre": entrada["nombre"].strip(), "tipo": tipo, "claves": claves}
            )
    return lista, None


def mencionado_en(texto, seguidos):
    """Nombre del primer seguido mencionado en `texto`, o None.

    Se busca como palabra completa: "Curry" no coincide con "Currys".
    """
    normalizado = " ".join(normalizar(texto).split())
    for seguido in seguidos:
        for clave in seguido["claves"]:
            # No se usa \b porque falla con nombres acabados en punto ("Jr.").
            if re.search(rf"(?<!\w){re.escape(clave)}(?!\w)", normalizado):
                return seguido["nombre"]
    return None


def marcar_radar(radar, seguidos, categorias_permitidas=CATEGORIAS_DEPORTES):
    """Marca las noticias que mencionan a un seguido y las pone primero.

    Añade a esas noticias la clave "seguido" con su nombre (la presentación
    pinta ⭐) y, dentro de cada categoría deportiva permitida, las coloca
    delante conservando el orden entre ellas. No cambia qué noticias se
    eligieron.
    """
    if not seguidos:
        return radar
    for categoria in radar.get("categorias", []):
        categoria_id = categoria.get("id")
        if (
            categorias_permitidas is not None
            and categoria_id is not None
            and categoria_id not in categorias_permitidas
        ):
            continue
        marcadas = []
        resto = []
        for noticia in categoria.get("noticias", []):
            nombre = mencionado_en(noticia.get("titulo"), seguidos)
            if nombre:
                noticia["seguido"] = nombre
                marcadas.append(noticia)
            else:
                resto.append(noticia)
        categoria["noticias"] = marcadas + resto
    return radar


def nombres_de_tipo(seguidos, tipo):
    """Los seguidos de un tipo ("jugador" o "equipo")."""
    return [seguido for seguido in seguidos if seguido["tipo"] == tipo]
