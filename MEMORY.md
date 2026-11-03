# MEMORY — Agente personal de noticias

Documento de estado técnico del proyecto. Describe lo que existe hoy en el
repositorio, las decisiones registradas y lo que queda pendiente. No sustituye
a `AGENTS.md` ni a `docs/decisiones.md`.

## A. Objetivo del proyecto

**Problema que resuelve.** Reunir en una sola ejecución las noticias, análisis,
vídeos y novedades técnicas de varias fuentes RSS/Atom y de búsquedas de Google
News, para no tener que revisar cada web por separado.

**Objetivo a largo plazo.** Disponer de un agente personal que recopile, filtre
y entregue noticias por categorías, con historial para no repetir lo ya visto y
con notificaciones (Telegram, correo) además de la salida por terminal.

**Alcance funcional actual.**

- Modo radar por categorías definidas en `config.json`.
- Modo búsqueda por temas mediante Google News RSS.
- Filtro por antigüedad (`--dias`).
- Límites por fuente y por categoría, con `max` y `excluir` opcionales por fuente.
- Deduplicación por enlace y por título dentro de una ejecución.
- Historial local de noticias ya vistas.
- Salida por terminal y envío opcional por Telegram (`--telegram`).
- Envío de imágenes por Telegram, con `--imagenes N` opcional y fallback a texto.
- Control de límites de Telegram en unidades UTF-16 visibles.
- Diagnóstico de feeds candidatos con `comprobar_feeds.py`.

No hay interfaz gráfica ni ejecución automática.

## B. Entorno y herramientas

- **Sistema:** Windows 11, PowerShell (según `docs/decisiones.md`, con Warp como
  terminal).
- **Python:** 3.12.2, según `.venv/pyvenv.cfg`.
- **Entorno virtual:** `.venv` en la raíz del proyecto.
- **Dependencia declarada:** `feedparser==6.0.14` en `requirements.txt`.
  No hay otras dependencias declaradas en ese archivo.
- **OpenCode:** uso nativo en Windows, primero en modo Plan y después en modo
  Build (según `docs/decisiones.md`).
- **Git/GitHub:** un commit y un push los viernes (según `docs/decisiones.md`).

**Ruta del proyecto:**

```text
C:\Users\david\Documents\ProjectsIA\Agente_noticias
```

**Estructura general:**

```text
Agente_noticias/
├── AGENTS.md                 Reglas de trabajo del proyecto
├── README.md                 Uso y descripción general
├── MEMORY.md                 Este documento
├── noticias.py               Programa principal (temas y radar)
├── fuentes.py                Descarga y normalización de feeds
├── historial.py              Persistencia del historial
├── formato_telegram.py       Formateador HTML y selección de fotos
├── telegram_texto.py         Conteo de texto visible en UTF-16
├── telegram_envio.py         Lectura de credenciales y envío a Telegram
├── test_telegram_envio.py    Pruebas con mocks de telegram_envio
├── test_telegram_texto.py    Pruebas del conteo UTF-16
├── test_formato_telegram.py  Pruebas del formateador
├── test_noticias_telegram.py Pruebas de historial y entrega
├── test_descripciones.py     Pruebas de limpieza de descripciones
├── test_imagenes.py          Pruebas de extracción de imágenes
├── test_filtros.py           Pruebas de filtros por fuente
├── config.json               Categorías, temas y fuentes
├── comprobar_feeds.py        Diagnóstico de feeds candidatos
├── feeds_candidatos.txt      Lista de feeds para diagnóstico
├── requirements.txt          Dependencias declaradas
├── .gitignore                Exclusiones de Git
├── docs/
│   └── decisiones.md         Registro de decisiones
├── .venv/                    Entorno virtual (ignorado por Git)
├── datos/                    Datos locales (ignorado por Git)
└── __pycache__/              Bytecode (ignorado por Git)
```

`datos/` está ignorado por Git. Contiene `historial.json`, el historial local de
noticias vistas; se crea o actualiza solo al guardar.

## C. Arquitectura actual

### `noticias.py`

Punto de entrada y orquestador. Contiene dos flujos:

- **Modo temas:** construye la URL de búsqueda de Google News, descarga el feed,
  filtra por antigüedad y muestra las noticias por terminal.
- **Modo radar:** lee y valida la configuración, carga el historial, calcula el
  radar con `construir_radar()`, lo entrega por terminal o Telegram y, después
  de la entrega, registra y guarda el historial si corresponde.

El radar está separado en dos responsabilidades:

- `construir_radar()` calcula y devuelve los datos sin imprimir, sin registrar
  y sin guardar, con las descripciones ya limpias de coletillas y título
  repetido.
- `mostrar_radar()` recibe esa estructura y la imprime en terminal, incluido el
  recorte de las descripciones a `--descripcion`.

El modo radar incluye `--telegram-simular`, que construye el radar, lo formatea
con `formato_telegram.py` y lo muestra por pantalla sin enviar nada, sin leer
credenciales y sin registrar ni guardar historial. También incluye `--telegram`,
que envía los mensajes reales y es incompatible con la simulación. El argumento
`--imagenes N` limita las fotos por categoría; sin él se envían todas las
noticias con imagen válida y `0` desactiva las fotos.

### `telegram_envio.py`

Envío real con la Bot API usando solo la librería estándar. `leer_credenciales()`
lee `~/.telegramAPI/agente_noticias.env` (BOM, comentarios y líneas vacías).
`enviar_mensaje()` hace POST a `sendMessage` con `parse_mode=HTML` y
`link_preview_options={"is_disabled": true}`. `enviar_foto()` hace POST a
`sendPhoto` con `photo` y caption HTML opcional. Ambos validan caracteres
visibles en unidades UTF-16, convierten fallos en `ErrorTelegram` sin exponer
URL ni token, y `enviar_mensajes()` no se detiene ante errores. Si falla una foto
normal, intenta enviar su texto completo. `noticias_entregadas()` decide qué
noticias se registran: exige que todos sus mensajes obligatorios se hayan
entregado. El envío real no se ha probado contra Telegram.

### `formato_telegram.py`

Formateador puro para Telegram. Convierte la estructura de `construir_radar()`
en mensajes HTML (solo etiquetas `b`, `i` y `a`), selecciona fotos, calcula
captions, agrupa el texto restante sin partir noticias y añade un resumen final.
Conserva los párrafos de las descripciones, valida enlaces `http`/`https` y usa
`telegram_texto.longitud_visible_html()` para los límites. No imprime, no usa red
y no lee credenciales.

### `telegram_texto.py`

Módulo puro para medir texto de Telegram. `longitud_visible_html()` interpreta las
entidades HTML, ignora las etiquetas y cuenta unidades UTF-16 del texto visible.
`unidades_utf16()` aplica `encode("utf-16-le")` para que los emojis fuera del BMP
cuenten dos unidades, igual que en Telegram.

### `fuentes.py`

Se encarga de la red y de convertir las entradas de feedparser en un formato
común:

- Descarga con `urllib` (timeout de 15 segundos y cabecera `User-Agent`
  propia).
- Descomprime respuestas gzip cuando detecta la cabecera correspondiente.
- Interpreta el feed con feedparser y distingue fallos de red, HTTP o XML.
- Normaliza cada entrada a un diccionario con campos en español.
- Limpia HTML y elige la descripción más larga disponible.
- Genera claves de enlace y de título para detectar duplicados.

### `historial.py`

Persistencia local en JSON:

- `cargar()` devuelve un historial vacío si el archivo no existe.
- Si el archivo está corrupto, lo aparta y empieza de cero.
- `esta_vista()` compara por clave de enlace o de título.
- `registrar()` añade una noticia al historial en memoria.
- `purgar()` descarta entradas de más de 90 días o con fecha ilegible.
- `guardar()` purga y escribe usando un archivo temporal y `os.replace`.

Cargar no crea el archivo ni la carpeta: eso solo ocurre al guardar.

### `config.json`

Define las categorías y sus fuentes. Cada categoría tiene `titulo`, `temas`
opcional y `fuentes`. Cada fuente tiene `nombre`, `url`, `idioma` y `tipo`
(`actualidad`, `analisis`, `novedades` o `aprender`). Cada fuente admite además
`max` (entero mayor que 0 que anula `--max-fuente` solo para esa fuente) y
`excluir` (lista de textos que descarta noticias por título o enlace, sin
distinguir mayúsculas).

Categorías actuales y número de fuentes:

| Categoría | Título | Fuentes |
|---|---|---|
| `datos` | Datos y Power BI | 6 |
| `ia_programacion` | IA y programación | 10 |
| `actualidad_finanzas` | Actualidad, finanzas y tecnología | 10 |
| `futbol` | Fútbol | 5 |
| `baloncesto` | Baloncesto | 1 |

Total actual: **32 fuentes**.

### `datos/`

Carpeta local ignorada por Git. Almacena el historial del radar. No se versiona;
contiene `historial.json`, que se crea o actualiza solo al guardar.

### `comprobar_feeds.py` y `feeds_candidatos.txt`

Herramientas de diagnóstico. `feeds_candidatos.txt` contiene líneas con el
formato `categoria|nombre|url` y `comprobar_feeds.py` descarga cada feed para
comprobar estado HTTP, número de entradas, `bozo`, fecha más reciente y campos
disponibles. Sirven para evaluar fuentes candidatas antes de añadirlas a
`config.json`; **no participan en la ejecución normal del radar**.

### `docs/decisiones.md`

Registro de decisiones y pendientes del proyecto. Es documentación de apoyo, no
código ejecutable.

## D. Flujo de ejecución

### Modo por temas

Se activa cuando se pasan uno o varios temas como argumentos.

1. Para cada tema, `construir_url()` genera una URL de Google News RSS.
2. `obtener_noticias()` descarga e interpreta el feed. Los errores de descarga
   o de formato se muestran por terminal y devuelven una lista vacía.
3. `filtrar_por_antigüedad()` descarta las noticias fuera de `--dias`.
4. Si no queda ninguna, se informa y se pasa al siguiente tema.
5. `mostrar_noticias()` muestra como máximo `--max` noticias.

Este modo no usa `config.json`, ni historial, ni deduplicación entre fuentes.

### Modo radar

Se activa cuando no se pasan temas.

1. **Argumentos y validación.** Se comprueban los límites (`--max`, `--dias`,
   `--max-fuente`, `--max-categoria`, `--descripcion` e `--imagenes`).
2. **Lectura de configuración.** `cargar_config()` lee el JSON y
   `validar_config()` comprueba categorías, títulos, temas y fuentes.
3. **Filtro opcional.** `--categoria` limita el radar a una sola categoría.
4. **Historial.** Se carga con `historial.cargar()` salvo que se use
   `--sin-historial`.
5. **Cálculo.** `construir_radar()` recorre categorías y fuentes:
   - espera un segundo entre peticiones;
   - descarga cada fuente;
   - normaliza las entradas;
   - limpia las descripciones (coletillas, título repetido y vacías);
   - cuenta las noticias sin fecha;
   - filtra por antigüedad;
   - descarta las excluidas por el campo `excluir` de la fuente;
   - descarta las ya vistas (si hay historial);
   - ordena por fecha descendente;
   - elimina duplicados internos de la fuente;
   - recorta al máximo efectivo (`max` de la fuente o `--max-fuente`);
   - reparte por turnos entre fuentes hasta `--max-categoria`;
   - actualiza los conjuntos de enlaces y títulos ya elegidos para evitar
     repetirlos en categorías posteriores;
   - guarda los contadores y las noticias elegidas de la categoría.
6. **Presentación.** Por terminal, `mostrar_radar()` imprime cabeceras, avisos de
   fuentes fallidas, noticias (recortando la descripción a `--descripcion`),
   contadores de omitidas y el resumen global. Para Telegram,
   `formatear_radar()` selecciona fotos, agrupa el texto restante y añade un
   resumen. Con `--telegram-simular` se muestra el resultado sin enviar.
7. **Historial.** Solo después de imprimir o enviar, y si hay historial y no se
   usó `--no-guardar`, se registran las noticias elegidas y se guarda el archivo.
   Con `--telegram` solo se registran las noticias cuyos mensajes obligatorios se
   entregaron todos; si no se entregó ninguna, no se guarda nada.

Una fuente que falla no detiene el radar: se cuenta como error, se añade un
aviso y se continúa con las demás.

## E. Estructura de datos

`construir_radar()` devuelve un diccionario con tres claves:

```python
{
    "categorias": [
        {
            "id": "futbol",
            "titulo": "Fútbol",
            "noticias": [noticia, ...],
            "omitidas": {
                "sin_fecha": 0,
                "excluidas": 0,
                "duplicadas": 0,
                "ya_vistas": 0,
            },
        },
        # ...
    ],
    "resumen": {
        "fuentes_consultadas": 0,
        "con_error": 0,
    },
    "avisos": [
        {
            "categoria": "futbol",
            "fuente": "Marca futbol",
            "motivo": "Timeout de 15 segundos.",
        },
        # ...
    ],
}
```

**Cada categoría:**

- `id`: identificador de la categoría en `config.json`.
- `titulo`: título legible de la categoría.
- `noticias`: lista de noticias elegidas, ya ordenadas por fecha descendente.
- `omitidas`: contadores de descartes de esa categoría.
  - `sin_fecha`: entradas sin fecha válida.
  - `excluidas`: noticias descartadas por el campo `excluir` de su fuente.
  - `duplicadas`: duplicados internos de una fuente más duplicados entre
    fuentes o entre categorías.
  - `ya_vistas`: noticias descartadas por estar en el historial.

**Cada noticia** es el diccionario que produce
`fuentes.normalizar_entrada()`:

```python
{
    "titulo": str,
    "enlace": str,
    "fuente": str,
    "categoria": str,
    "fecha": int | None,          # timestamp UTC
    "descripcion": str,
    "imagen": str | None,         # URL HTTPS de la imagen principal
    "tipo": str,
    "idioma": str,
    "published_parsed": struct_time | None,
    "updated_parsed": struct_time | None,
}
```

`published_parsed` y `updated_parsed` se conservan para poder reutilizar el
filtro por antigüedad. Es una deuda técnica anotada en `docs/decisiones.md`.

**Resumen global:** número de fuentes consultadas y número de fuentes con error.

**Avisos:** lista de fuentes que fallaron. Cada aviso indica la categoría, el
nombre de la fuente y el motivo.

**Descripciones.** Durante el cálculo, `procesar_fuente()` aplica
`limpiar_descripcion_noticia()`: quita coletillas finales (Leer, Leer más,
Read more…), elimina el título repetido y deja el texto vacío si no queda nada
útil. Por tanto, los datos que devuelve `construir_radar()` ya llegan limpios a
cualquier canal. El recorte al límite `--descripcion` se aplica solo en la
presentación: `mostrar_noticia()`/`mostrar_noticias()` en terminal y
`_recortar()` en `formato_telegram.py`. El formateador conserva los párrafos y
usa `telegram_texto.longitud_visible_html()` para los límites de Telegram.

## F. Historial y duplicados

**Cómo se identifica una noticia ya vista.** `historial.esta_vista()` compara
dos claves calculadas por `fuentes.py`:

- `clave_enlace`: esquema y host en minúsculas, sin fragmento, sin barra final
  y sin parámetros de seguimiento como `utm_*`, `at_medium` o `at_campaign`.
- `clave_titulo`: título en minúsculas y con espacios colapsados.

Si coincide cualquiera de las dos claves, la noticia se considera vista.

**Qué información se conserva.** `historial.registrar()` guarda por cada
noticia:

- `clave_enlace`
- `clave_titulo`
- `titulo`
- `fuente`
- `categoria`
- `visto` (fecha y hora en UTC, en formato ISO)

**Opciones:**

- `--historial RUTA`: indica el archivo de historial. Por defecto,
  `datos/historial.json`.
- `--sin-historial`: no carga historial. No se filtran noticias ya vistas y no
  se guarda nada.
- `--no-guardar`: carga y usa el historial para filtrar, pero no registra ni
  guarda cambios. El archivo no se modifica.

**Duplicados dentro de una ejecución.** Se usan conjuntos en memoria:

- `quitar_duplicadas()` elimina duplicados dentro de cada fuente.
- `enlaces_mostrados` y `titulos_mostrados` evitan que una noticia elegida en
  una categoría vuelva a aparecer en otra.
- `repartir_por_turnos()` también cuenta como duplicadas las noticias que
  chocan con las ya elegidas o con el historial.

**Cuándo se actualiza el historial.** Solo al final del modo radar, después de
imprimir o enviar, si hay historial cargado y no se usó `--no-guardar`. Primero
se registran en memoria las noticias elegidas y después se llama a
`historial.guardar()`. Con `--telegram` solo entran las noticias cuyos mensajes
obligatorios se entregaron todos (el resumen no cuenta); si no se entregó
ninguna, no se guarda.

## G. Decisiones técnicas

Decisiones confirmadas en el código o en `docs/decisiones.md`:

- **Fuentes de noticias:** Google News RSS por temas y feeds RSS/Atom directos,
  incluidos canales de YouTube.
- **Validación de fuentes:** ningún feed entra en `config.json` sin probarlo
  antes con `comprobar_feeds.py`.
- **Criterio de `bozo`:** solo se considera fallo si hay error de red/HTTP o
  cero entradas; `bozo` con entradas legibles no invalida el feed.
- **Fechas:** no se inventan. Las noticias sin fecha se omiten y se cuentan.
- **Orden de trabajo:** primero filtrar por antigüedad, después ordenar por
  fecha y por último aplicar los límites.
- **Límites:** `--max-fuente` (3 por defecto) y `--max-categoria` (8 por
  defecto). Una fuente que falla no detiene las demás.
- **Gzip:** algunos servidores devuelven gzip sin pedirlo; se descomprime antes
  de analizar.
- **Nombres de campos:** en español (`titulo`, `enlace`, `fuente`, `fecha`,
  `categoria`, `tipo`, `idioma`, `descripcion`).
- **Reparto por turnos:** se eligió para no premiar solo a la fuente que más
  publica (documentado en `docs/decisiones.md`).
- **Separación cálculo/presentación:** `construir_radar()` no imprime ni guarda
  y devuelve las descripciones ya limpias; el recorte a `--descripcion` queda
  en la presentación (terminal y Telegram).
- **Historial al cargar:** no se crea el archivo ni la carpeta; solo se crean al
  guardar.
- **Telegram:** se usa `link_preview_options` (no el obsoleto
  `disable_web_page_preview`); los errores nunca incluyen URL ni token. Las
  noticias con imagen se envían como foto; el caption completo cabe hasta 1.024
  unidades UTF-16 y, si no cabe, se envía un caption corto y el texto completo
  aparte. El texto usa el límite visible de 4.096 unidades UTF-16. El historial
  solo registra noticias cuyos mensajes obligatorios se entregaron todos.
- **Documentación y Git:** notas del proyecto en Markdown dentro de `docs/` y
  un commit/push semanal los viernes.

## H. Pruebas realizadas

**Sesión Fase 3:** `py_compile` correcto en `noticias.py`,
`formato_telegram.py`, `telegram_envio.py` y `telegram_texto.py`.
`python -B -m unittest -v` ejecutó **134 pruebas con resultado OK**, sin red real
ni credenciales: se simularon `urllib.request.urlopen`, `socket.create_connection`
y `time.sleep`. Se cubren conteo UTF-16, entidades, emojis, etiquetas, saltos,
selección de fotos, límite `--imagenes`, captions, fallback, resumen e historial
por noticia.

**Simulación real controlada:**
`python -B noticias.py --categoria datos --telegram-simular --no-guardar
--sin-historial` consultó 6 fuentes con 0 errores. Generó 3 mensajes de foto,
uno de texto con 5 noticias y el resumen, sin enviar nada, sin leer credenciales
y sin modificar el historial.

**Comprobaciones anteriores que se mantienen:** 88/88 pruebas antes de Fase 3;
pruebas de extracción de imágenes (28), descripciones (27) y filtros (17). La
comprobación real de Fase 2 consultó 32 fuentes con 0 errores y 35 noticias
finales; no se repitió en esta sesión.

**Pendiente de comprobar:**

- No se ha ejecutado el envío real a Telegram, solo con mocks.
- No hay lint ni typecheck.
- No se ha verificado la salida byte a byte contra una versión anterior.
- El contenido de los feeds cambia entre ejecuciones, por lo que las noticias
  concretas no son reproducibles.
- No se descargan imágenes: Telegram recibe la URL y las descarga él.

## I. Pendiente y evolución futura

Las siguientes fases son propuestas de evolución; no están implementadas salvo
que se indique lo contrario.

1. **Consolidar el radar actual.** Estabilizar el flujo de categorías,
   deduplicación e historial, y mantener actualizada la documentación.
2. **Integrar Telegram.** Estado: **Fase 3 implementada con pruebas simuladas**.
   Ya existen `formato_telegram.py`, `telegram_texto.py`, `telegram_envio.py`,
   `--telegram-simular`, `--telegram` y `--imagenes`. Las noticias con imagen se
   envían como foto, con caption corto y texto completo cuando hace falta. El
   envío real sigue sin ejecutarse contra Telegram; las pruebas usan respuestas
   falsas y credenciales sintéticas. No se documentan rutas de secretos, nombres
   de variables sensibles, tokens ni otros datos sensibles.
3. **Incorporar correo electrónico.** Envío de resúmenes o noticias por correo.
4. **Mejorar filtros y clasificación.** Relevancia por tema, exclusión de
   contenidos no deseados y prioridad por fuente o categoría.
5. **Incorporar más fuentes.** Añadir feeds tras probarlos con
   `comprobar_feeds.py`.
6. **Automatizar la ejecución.** Programar el radar y la entrega sin intervención
   manual.
7. **Valorar resúmenes mediante IA y otras mejoras.** Resumen automático,
   traducción y otras funciones que se estudiarán más adelante.

## J. Problemas y limitaciones conocidas

Solo se recogen aspectos confirmados en el código o en la documentación:

- **Documentación desactualizada:** `docs/decisiones.md` indica 31 fuentes,
  mientras que `config.json` contiene actualmente 32.
- **Cobertura parcial de pruebas:** hay tests de Telegram, imágenes,
  descripciones y filtros; faltan lint, typecheck y pruebas del resto del radar.
- **Sin filtros de relevancia:** por ejemplo, fuentes de IA pueden traer
  noticias fuera de tema.
- **YouTube y directos:** pendiente excluir Shorts y live blogs (por ejemplo,
  los de Sky Sports).
- **Posible duplicación de BBC:** revisar si BBC Premier League repite
  contenido de BBC Sport fútbol.
- **Prioridad por fuente o categoría:** pendiente; algunas fuentes económicas en
  español no entran en la categoría de actualidad.
- **Gzip en el diagnóstico:** `comprobar_feeds.py` no aplica la descompresión
  gzip que sí usa `noticias.py`.
- **Deuda técnica:** las noticias conservan `published_parsed` y
  `updated_parsed` solo para reutilizar el filtro por antigüedad.
- **Canales de YouTube:** pendiente verificar que los canales configurados son
  los deseados.
- **Baloncesto:** la relevancia puede variar según la temporada.
- **Fallos de fuentes:** se avisan y se cuentan, pero no se reintentan.
- **Dependencia de la red:** la salida depende de la disponibilidad y del
  contenido cambiante de los feeds.
- **Telegram:** envío implementado y probado con mocks; el envío real no se ha
  ejecutado, así que credenciales y entrega real siguen sin verificar.
- **Telegram, imágenes:** no se comprueba que la URL de la imagen exista; solo
  que sea HTTPS válida. Telegram la descarga al enviar.
- **Telegram, encabezados:** una categoría con solo fotos no muestra su nombre,
  porque el encabezado se incluye únicamente en los bloques de texto agrupado.
- **Telegram, límites:** una noticia que supera 4.096 unidades UTF-16 visibles
  provoca un error controlado; no se trunca ni se divide automáticamente.
