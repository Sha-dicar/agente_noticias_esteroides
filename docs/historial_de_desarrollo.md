# Historial de desarrollo

Archivo histórico del proyecto. Recoge decisiones, motivos técnicos,
alternativas descartadas, incidencias, limitaciones y resultados de pruebas de
etapas anteriores. No es el estado vigente: para eso se consulta `MEMORY.md`.
No debe cargarse salvo que se necesite reconstruir el contexto de una decisión.

## Origen y enfoque

El proyecto nace para reunir en una sola ejecución noticias, análisis, vídeos y
novedades técnicas de varias fuentes RSS/Atom y de búsquedas de Google News. La
evolución prevista era añadir historial para no repetir lo visto, entrega por
Telegram y correo, y automatización. Se mantuvo como proyecto de aprendizaje:
Python 3.12, Windows, PowerShell, código legible y comentarios en español.

Se eligieron Google News RSS para búsquedas por temas y feeds RSS/Atom directos,
incluidos canales de YouTube. Ningún feed debía entrar en `config.json` sin
probarlo antes con `comprobar_feeds.py`.

## Decisiones, motivos y alternativas descartadas

- **Descarga con `urllib` y no con feedparser.** Se quería controlar el timeout
  de 15 segundos y enviar una cabecera `User-Agent` propia. Por eso se pasan
  bytes a feedparser en lugar de dejar que él haga la petición.
- **`bozo` no invalida por sí solo.** Se decidió que un feed solo falla si hay
  error de red/HTTP o si no hay entradas utilizables. `bozo=1` con entradas
  legibles se trata como aviso, porque feedparser recupera contenido útil de
  XML imperfectos.
- **Fechas sin inventar.** Las entradas sin fecha válida se omiten y se cuentan.
  Se usa `calendar.timegm` porque feedparser entrega `struct_time` en UTC y
  `time.mktime` lo interpretaría como hora local.
- **Orden de filtros.** Primero antigüedad, después orden por fecha y al final
  los límites. Así los límites se aplican a noticias ya vigentes y ordenadas.
- **Reparto por turnos entre fuentes.** El orden por fecha premiaba a la fuente
  que más publica. Se optó por alternar fuentes para diversificar la categoría.
- **Límites por defecto.** `--max-fuente` 3 y `--max-categoria` 8. Una fuente
  que falla no detiene las demás.
- **Campos en español.** `titulo`, `enlace`, `fuente`, `fecha`, `categoria`,
  `tipo`, `idioma` y `descripcion` para mantener el código legible.
- **Documentación y Git.** Notas en Markdown dentro de `docs/` y un commit/push
  semanal los viernes, hecho por el usuario.
- **Descripción más larga, no concatenación.** Se revisan `summary`,
  `description` y todos los valores de `content`; se limpian y se elige el
  candidato más informativo. Se descartó concatenar campos distintos y se
  evitaron comparaciones difusas. Solo se descarta un texto cuando aparece
  completo, con límites de palabra, dentro de otro más largo.
- **Separación cálculo/presentación.** `construir_radar()` calcula y devuelve
  datos sin imprimir ni guardar, con las descripciones ya limpias. El recorte a
  `--descripcion` queda en terminal y en el formateador de Telegram.
- **Historial perezoso al cargar.** Cargar no crea el archivo ni la carpeta; solo
  se crean al guardar. Así `--no-guardar` no deja un historial nuevo por error.
- **Historial como rama, no como caché ni artifact.** Para GitHub Actions se
  eligió persistir `datos/historial.json` en la rama `historial`, sin force
  push, en lugar de usar una caché o un artifact.
- **Telegram con `link_preview_options`.** Se descartó el obsoleto
  `disable_web_page_preview`. Los errores se redactan para no incluir URL ni
  token.
- **Límites de Telegram en UTF-16 visibles.** Se cuenta el texto después de
  interpretar entidades HTML e ignorar etiquetas. Los emojis fuera del BMP
  cuentan dos unidades. Caption: 1.024; texto: 4.096; agrupación: 3.800.
- **Fallback de fotos.** Si una foto obligatoria falla, se intenta enviar su
  texto completo. Si el caption completo no cabe, la foto lleva caption corto y
  el texto completo va aparte; en ese caso la foto es opcional.
- **Workflow con pruebas previas.** El workflow ejecuta la suite antes del radar.
  La simulación manual es el modo por defecto y la producción programada solo se
  activa con `RADAR_PRODUCCION_ACTIVA=true`.
- **Sin force push.** Si falla el commit o el push del historial, la ejecución
  falla. Si el radar falla después de entregar, se intenta guardar el historial
  entregado y después se marca el fallo. Si no hay noticias nuevas, no se
  reescribe el historial.

## Incidencias y hallazgos

- **DeepMind devolvía gzip** sin que se pidiera. `noticias.py` lo descomprime,
  pero `comprobar_feeds.py` no aplica esa descompresión; quedó como pendiente.
- **BBC Sport repetía enlaces** en algunas listas. La deduplicación por enlace y
  título cubre los duplicados exactos dentro de una ejecución.
- **`docs/decisiones.md` indicaba 31 fuentes** cuando `config.json` ya tenía 32.
  Se dejó anotado como documentación desactualizada.
- **Canales de YouTube secundarios.** Se anotó que `midulive` no publicaba
  vídeos desde junio y que había que revisar los canales configurados.
- **Feeds candidatos descartados.** Yahoo Finance daba HTTP 404. Finimize y
  Morning Brew no tenían feed RSS verificado.
- **`feeds_candidatos.txt` no replica exactamente `config.json`.** Tiene 31
  líneas y algunos identificadores de canales de YouTube distintos; el radar
  usa 32 fuentes configuradas.
- **Tests duplicados por nombre.** `test_telegram_texto.py` tiene dos métodos
  llamados `test_texto_ascii` en clases distintas; unittest los ejecuta como
  pruebas separadas.

## Resultados de pruebas antiguos

- **Antes de la Fase 3:** 88/88 pruebas correctas. Se registraron además 28
  pruebas de extracción de imágenes, 27 de descripciones y 17 de filtros.
- **Fase 2, comprobación real:** 32 fuentes consultadas, 0 errores y 35 noticias
  finales. No se repitió en la sesión de Fase 3.
- **Fase 3:** `py_compile` correcto en `noticias.py`, `formato_telegram.py`,
  `telegram_envio.py` y `telegram_texto.py`. `python -B -m unittest -v` ejecutó
  134 pruebas con resultado OK, sin red real ni credenciales: se simularon
  `urllib.request.urlopen`, `socket.create_connection` y `time.sleep`. Se
  cubrieron conteo UTF-16, entidades, emojis, etiquetas, saltos, selección de
  fotos, límite `--imagenes`, captions, fallback, resumen e historial por
  noticia.
- **Simulación real controlada de Fase 3:**
  `python -B noticias.py --categoria datos --telegram-simular --no-guardar
  --sin-historial` consultó 6 fuentes con 0 errores. Generó 3 mensajes de foto,
  uno de texto con 5 noticias y el resumen, sin enviar nada, sin leer
  credenciales y sin modificar el historial.
- **Evolución de la suite:** de 134 pruebas en Fase 3 se pasó a 155. El
  2026-11-04 la ejecución real de `python -B -m unittest discover -q` terminó con
  `Ran 155 tests` y `OK`.
- **Estado de Fase 3 (superado después):** el envío real a Telegram no se había
  ejecutado; solo se había probado con mocks y credenciales sintéticas.
- **Envíos reales aportados por el usuario:** radar completo con 8 mensajes;
  baloncesto con 3 mensajes y fútbol con 4, con fotos. El resultado se considera
  correcto según la salida del programa. El aspecto visual de las fotos en el
  móvil no se confirmó.
- **Comprobaciones pendientes en Fase 3:** no se había verificado la salida byte
  a byte contra una versión anterior. El contenido de los feeds cambia entre
  ejecuciones, así que las noticias concretas no son reproducibles.

## Estado histórico de GitHub Actions

En la Fase 3 el workflow estaba diseñado pero no ejecutado. Se prepararon tres
ejecuciones diarias (07:17, 15:17 y 23:17, Europe/Madrid), simulación manual por
defecto, producción programada tras `RADAR_PRODUCCION_ACTIVA=true`, `checkout@v7`,
`setup-python@v7`, Python 3.12 con caché de pip, concurrencia `radar-noticias`
sin cancelar la ejecución en curso y permisos `contents: write`. Los secretos
debían usarse solo en el paso de producción y no imprimirse. La rama `historial`
aún no se había creado y el workflow no se había ejecutado en GitHub.

## Limitaciones y pendientes anotados en etapas anteriores

- Cobertura parcial: faltaban lint, typecheck y pruebas del resto del radar.
- Sin filtros de relevancia: fuentes de IA podían traer noticias fuera de tema.
- Pendiente excluir Shorts de YouTube y directos/live blogs de Sky Sports.
- Posible duplicación entre BBC Premier League y BBC Sport fútbol.
- Pendiente prioridad por fuente o categoría; algunas fuentes económicas en
  español no entraban en Actualidad.
- `comprobar_feeds.py` no aplicaba gzip.
- Deuda técnica: `published_parsed` y `updated_parsed` se conservan solo para
  reutilizar el filtro por antigüedad.
- La relevancia del baloncesto puede variar según la temporada.
- Los fallos de fuentes se avisan y se cuentan, pero no se reintentan.
- La salida depende de la red y del contenido cambiante de los feeds.
- No se descargan imágenes: Telegram recibe la URL y las descarga él. Tampoco
  se comprueba que la URL de la imagen exista; solo que sea HTTPS válida.
- Una noticia que supera 4.096 unidades UTF-16 visibles provoca un error
  controlado; no se trunca ni se divide automáticamente.
- Una categoría con solo fotos no muestra su nombre, porque el encabezado se
  incluye únicamente en los bloques de texto agrupado.

## Evolución prevista en etapas anteriores

Las fases propuestas eran: consolidar el radar actual; integrar Telegram;
incorporar correo; mejorar filtros y clasificación; añadir más fuentes probadas;
automatizar la ejecución; y valorar resúmenes con IA, traducción y otras
mejoras. Telegram quedó implementado después, con envíos reales posteriores.

## Referencias

- `docs/decisiones.md`: registro original de decisiones y notas fechadas.
- `MEMORY.md`: estado vigente, verificado contra el código.
