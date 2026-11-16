# MEMORY — Agente personal de noticias

Estado técnico y funcional vigente. Se consulta al empezar y se actualiza cuando
cambia. No sustituye a `AGENTS.md` ni a `docs/decisiones.md`.
`docs/historial_de_desarrollo.md` es archivo histórico y no debe cargarse salvo
necesidad. Etiquetas: **tests automáticos**, **ejecución real del usuario** y
**sin verificar**.

## 1. Objetivo y alcance
Reunir en una ejecución noticias, análisis, vídeos y novedades de feeds RSS/Atom
y Google News, con historial para no repetir y entrega por terminal o Telegram.
A largo plazo: filtrar y entregar por categorías, con más canales y
automatización.

- Radar por categorías de `config.json` (**tests automáticos** parciales; **ejecución real del usuario**).
- Modo temas con Google News RSS (**sin verificación específica registrada**).
- `--dias`, `--max`, `--max-fuente`, `--max-categoria` y `--descripcion` (**tests automáticos** parciales; **ejecución real del usuario**).
- `max` y `excluir` por fuente (**tests automáticos**; ninguna fuente de `config.json` los usa todavía).
- Deduplicación por enlace y título (**sin verificación específica registrada**).
- Historial local (**tests automáticos**).
- Terminal, Telegram simulado y real (**tests automáticos**; **ejecución real del usuario**).
- Fotos con `--imagenes` (**tests automáticos**; **ejecución real del usuario**).
- Diagnóstico de contenido (**tests automáticos**); diagnóstico de candidatos de feeds (**sin verificación específica registrada**).
- Workflow de GitHub Actions (**sin verificar en GitHub**; ver sección 8).

No hay interfaz gráfica. La automatización es un workflow preparado, todavía no
ejecutado en GitHub.

## 2. Entorno
Windows 11 y PowerShell; Python 3.12.2 en `.venv`; `feedparser==6.0.14` como
única dependencia declarada, además de la librería estándar. No hay lint ni
typecheck.

## 3. Arquitectura
- **`noticias.py`** — Orquestador. Modo temas (Google News, descarga, antigüedad y terminal) y modo radar (valida configuración, carga historial, calcula, presenta y guarda). Separa `construir_radar()` (datos y descripciones limpias, sin imprimir ni guardar) de `mostrar_radar()` (presentación y recorte). Gestiona Telegram, simulación, imágenes y códigos de salida.
- **`fuentes.py`** — Red y normalización. Descarga con `urllib` (timeout 15 s y `User-Agent` propio), descomprime gzip, interpreta con feedparser y distingue fallos de red, HTTP o XML. Limpia HTML conservando párrafos, elige la descripción más larga, extrae imágenes HTTPS válidas y genera claves de enlace y título.
- **`historial.py`** — Persistencia JSON. `cargar()` devuelve un historial vacío si no existe o está corrupto (el corrupto se aparta). Compara por enlace o título, registra en memoria, purga entradas de más de 90 días o con fecha ilegible y guarda con archivo temporal y `os.replace`.
- **`formato_telegram.py`** — Formateador puro. Convierte el radar en mensajes HTML (solo `b`, `i`, `a`), selecciona fotos, calcula captions, agrupa texto sin partir noticias y añade un resumen. Valida enlaces y no imprime, no usa red ni lee credenciales.
- **`telegram_texto.py`** — Mide texto visible: interpreta entidades, ignora etiquetas y cuenta unidades UTF-16; los emojis fuera del BMP cuentan dos. Límites: 4.096 texto, 1.024 caption y 3.800 agrupación.
- **`telegram_envio.py`** — Envío con la Bot API y librería estándar. Lee credenciales de variables de entorno o de un archivo local fuera del repositorio. Envía `sendMessage` con HTML y `link_preview_options`, y `sendPhoto` con caption. Redacta errores sin URL ni token, no se detiene al primer fallo y una foto fallida cae a texto. `noticias_entregadas()` decide qué se registra.
- **`config.json`** — Categorías con `titulo`, `temas` opcional y `fuentes`. Cada fuente tiene `nombre`, `url`, `idioma`, `tipo` (`actualidad`, `analisis`, `novedades`, `aprender`) y, opcionalmente, `max` y `excluir`. Contiene 34 fuentes: datos 6, IA y programación 10, actualidad/finanzas 11, fútbol 5 y baloncesto 2.
- **`comprobar_feeds.py` y `feeds_candidatos.txt`** — Diagnóstico de candidatos con formato `categoria|nombre|url`: HTTP, entradas, `bozo`, fecha más reciente y campos de la primera entrada. No participa en el radar y no aplica gzip.
- **`diagnostico_contenido.py`** — Diagnóstico de solo lectura de los feeds de `config.json`: imágenes, campos, descripciones y fallos por fuente. Reutiliza la selección de descripción y las reglas de imágenes del radar, y conserva categoría, nombre y motivo en los fallos. No modifica archivos ni descarga imágenes o páginas. Admite `--config` y `--categoria`.
- **Pruebas** — Nueve archivos `test_*.py` con mocks, sin red ni credenciales reales. `python -B -m unittest` terminó el 2026-11-09 con `Ran 202 tests` y `OK`.
- **`docs/decisiones.md`** — Registro de decisiones y notas fechadas.
- **`datos/`** — Carpeta local ignorada por Git; contiene `historial.json`, que se crea o actualiza solo al guardar.

## 4. Flujo de ejecución
**Modo temas:** se activa al pasar temas. Construye la URL de Google News,
descarga, filtra por `--dias`, muestra como máximo `--max` y no usa
`config.json`, historial ni deduplicación entre fuentes.

**Modo radar:** se activa sin temas. Valida argumentos, carga y valida
`config.json` (`--categoria` limita a una categoría) y carga historial salvo
`--sin-historial`. Después `construir_radar()` recorre categorías y fuentes:
espera 1 s entre peticiones, descarga, normaliza, limpia descripciones, cuenta
sin fecha, filtra por antigüedad, aplica `excluir`, descarta vistas, ordena,
quita duplicados, recorta por fuente, reparte por turnos hasta `--max-categoria`
y evita repetir noticias entre categorías.

Luego presenta por terminal, formatea para Telegram o simula. Después de
presentar, registra y guarda si hay historial y no se usó `--no-guardar`. Con
`--telegram` solo registra lo entregado; sin noticias nuevas no reescribe el
historial. Una fuente que falla no detiene el radar: se cuenta, se avisa y se
continúa. Si fallan todas, no se envía ni se guarda nada y se devuelve 1.

## 5. Estructura de datos
`construir_radar()` devuelve:

```python
{"categorias": [{"id", "titulo", "noticias", "omitidas"}],
 "resumen": {"fuentes_consultadas", "con_error"},
 "avisos": [{"categoria", "fuente", "motivo"}]}
```

`omitidas` contiene `sin_fecha`, `excluidas`, `duplicadas` y `ya_vistas`. Cada
noticia contiene `titulo`, `enlace`, `fuente`, `categoria`, `fecha` (timestamp
UTC o `None`), `descripcion`, `imagen` (HTTPS o `None`), `tipo`, `idioma`,
`published_parsed` y `updated_parsed`. El historial es
`{"version": 1, "noticias": [...]}`; cada entrada guarda `clave_enlace`,
`clave_titulo`, `titulo`, `fuente`, `categoria` y `visto` (ISO UTC).

## 6. Historial y duplicados
`clave_enlace` usa esquema y host en minúsculas, sin fragmento, sin barra final
ni parámetros `utm_*`, `at_medium` o `at_campaign`. `clave_titulo` usa el título
en minúsculas y con espacios colapsados. Coincidir en cualquiera significa “ya
vista”.

`--historial RUTA` cambia el archivo (por defecto `datos/historial.json`);
`--sin-historial` no carga ni guarda; `--no-guardar` filtra pero no modifica.
`quitar_duplicadas()` limpia dentro de cada fuente; los conjuntos de enlaces y
títulos elegidos evitan repetir entre categorías.

## 7. Telegram
Credenciales: `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` en el entorno o en un
archivo local fuera del repositorio; los valores nunca se muestran.

Las noticias con imagen se envían como foto. Si el caption completo no cabe en
1.024 unidades UTF-16, se envía caption corto y el texto completo aparte. El
texto respeta 4.096 unidades visibles y no se truncan noticias individuales. El
resumen es opcional y no cuenta como entrega.

Estado: **tests automáticos** y **ejecución real del usuario**. El usuario
ejecutó envíos reales: radar completo con 8 mensajes; baloncesto con 3 y fútbol
con 4, con fotos. Enviado correctamente según la salida del programa, ejecutado
por el usuario; aspecto visual de las fotos en el móvil sin confirmar.

## 8. GitHub Actions
- Workflow implementado localmente en `.github/workflows/radar.yml`.
- Configuración general de GitHub Actions comprobada localmente: permisos `contents: write`, concurrencia `radar-noticias` sin cancelar, `checkout@v7`, `setup-python@v7`, Python 3.12 con caché de pip y tests previos.
- Horarios: 07:17, 15:17 y 23:17 (Europe/Madrid). GitHub puede retrasarlos.
- Manual: por defecto `simulacion` e `historial=no`; `produccion` e historial se eligen a mano. Programado: produce solo con `RADAR_PRODUCCION_ACTIVA=true`; si no, queda desactivado, y siempre usa `historial=no`.
- Producción con `historial=si`: descarga y valida la rama `historial`, envía por Telegram y sube el historial con commit y push sin force push. Sin historial: ejecuta `--sin-historial --no-guardar` y no descarga ni guarda. Si falla el guardado o el push, falla la ejecución. Si el radar falla tras entregar, se intenta guardar y después se marca el fallo. Sin noticias nuevas no se reescribe.
- **Rama `historial`: no creada. Workflow: no ejecutado en GitHub.**
- **Secretos `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID`: no configurados.**
- **Variable `RADAR_PRODUCCION_ACTIVA`: no creada; producción no activada.**

## 9. Comandos de uso y de pruebas
```powershell
.\.venv\Scripts\Activate.ps1
python noticias.py
python noticias.py "Real Madrid" --max 3
python noticias.py --categoria datos --dias 14
python noticias.py --telegram-simular --no-guardar
python noticias.py --telegram --imagenes 1
python comprobar_feeds.py
python diagnostico_contenido.py --categoria datos
python -B -m unittest discover -q
```

En pruebas del radar, usar `--no-guardar` para no alterar el historial. El envío
real necesita credenciales configuradas fuera del repositorio.

## 10. Decisiones técnicas vigentes
- Google News RSS por temas y feeds RSS/Atom directos, incluidos YouTube. Todo feed nuevo se prueba antes con `comprobar_feeds.py`.
- `bozo` solo invalida si hay error de red/HTTP o cero entradas. Las fechas no se inventan: sin fecha válida, la noticia se omite y se cuenta.
- Orden: antigüedad, fecha y después límites. Por defecto `--max-fuente` 3 y `--max-categoria` 8. El `max` de una fuente anula `--max-fuente` solo para ella. `excluir` descarta por título o enlace sin distinguir mayúsculas.
- Gzip se descomprime antes de analizar. Campos en español (`titulo`, `enlace`, `fuente`, `fecha`, `categoria`, `tipo`, `idioma`, `descripcion`).
- Reparto por turnos para no premiar solo a la fuente que más publica.
- Cálculo y presentación separados; el recorte de descripción es de la presentación. Cargar historial no crea archivo ni carpeta; solo guardar.
- Telegram: `link_preview_options`, errores sin URL ni token, límites UTF-16, fallback de foto y registro solo de noticias entregadas.

## 11. Limitaciones conocidas
- `docs/decisiones.md` indica 31 fuentes; `config.json` tiene 34.
- Cobertura parcial: faltan lint, typecheck y pruebas de partes del radar. Sin filtros de relevancia; fuentes de IA pueden traer noticias fuera de tema.
- Pendiente excluir Shorts de YouTube y directos/live blogs. Posible duplicación entre BBC Premier League y BBC Sport fútbol. Pendiente prioridad por fuente o categoría.
- `comprobar_feeds.py` no aplica gzip. Deuda técnica: `published_parsed` y `updated_parsed` se conservan solo para el filtro por antigüedad.
- Los fallos de fuentes se avisan y se cuentan, pero no se reintentan. La salida depende de la red y del contenido cambiante de los feeds.
- No se comprueba que la URL de la imagen exista; solo que sea HTTPS válida. Una categoría con solo fotos no muestra su nombre.
- Una noticia que supera 4.096 unidades UTF-16 provoca un error controlado; no se trunca ni se divide. El aspecto visual de las fotos enviadas en el móvil no se ha confirmado.

## 12. Pendientes
1. Crear la rama `historial`, configurar secretos y `RADAR_PRODUCCION_ACTIVA`, y ejecutar el workflow por primera vez en GitHub.
2. Usar en `config.json` el `excluir` y el `max` por fuente ya implementados y probados.
3. Notificaciones silenciosas.
4. Ajustar límites de volumen para producción (`--imagenes`, `--max-categoria`, `--dias`).
5. Revisar los canales de YouTube configurados.
6. Ignorar avatares como imágenes (por ejemplo, en OpenCode releases).
7. Añadir estadísticas de salud de fuentes.
8. Filtros de relevancia, exclusión de Shorts/directos y revisión de BBC.
9. Prioridad por fuente o categoría.
10. Correo, resumen con IA, traducción y nuevas fuentes probadas.
