# Registro de decisiones

## Entorno
- Windows 11, PowerShell (Warp solo como terminal), Python 3.12, entorno virtual `.venv`.
- OpenCode nativo en Windows. Se usa primero en modo Plan y luego en Build.
- Notas del proyecto en Markdown dentro del repositorio (`docs/`).
- Git y GitHub: un commit y un push los viernes.

## Fuentes
- Google News RSS por temas y feeds RSS/Atom directos, incluidos canales de YouTube.
- Ningun feed entra en `config.json` sin probarlo antes con `comprobar_feeds.py`.
- Descartados: Yahoo Finance (HTTP 404). Finimize y Morning Brew no tienen feed RSS verificado.
- Algunos servidores devuelven gzip: se descomprime antes de analizar.

## Datos
- Seis categorias: datos, ia_programacion, actualidad_finanzas, futbol, baloncesto, videojuegos.
- Cada fuente: nombre, url, idioma y tipo (actualidad, analisis, novedades, aprender).
- Nombres de campos en espanol (titulo, enlace, fuente, fecha, categoria, tipo, idioma, descripcion).

## Reglas
- Criterio funcional de `bozo`: solo es fallo si hay error de red/HTTP o cero entradas.
- Las fechas no se inventan. Las noticias sin fecha se omiten con un aviso.
- Orden: filtrar por antiguedad, ordenar por fecha y despues aplicar los limites. Excepcion: las noticias de temas de Google News conservan el orden de relevancia del feed (`temas_orden`, por defecto `relevancia`).
- Limites: `--max-fuente` (3) y `--max-categoria` (8). Una fuente que falla no detiene las demas.
- Sin IA ni correo por ahora; duplicados exactos, misma historia con titulares distintos, historial local, temas de Google News y Telegram ya implementados.

## Pendiente
- Revisar los canales de YouTube configurados (MoureDev, midudev, Dot CSV Lab, Guy in a Cube).
- Relevancia estacional del baloncesto, traduccion, resumen con IA, correo, X.
- Decidir si los temas de Google News se consultan por separado (una peticion por tema) para que uno no domine.
- Confirmar que la produccion en GitHub guarda el historial en la rama `historial`.

## Hecho (29 oct)
- Radar por categorias con 31 fuentes y 0 errores (hoy 32).
- Duplicados exactos dentro de una ejecucion (clave por enlace normalizado y por titulo).
- El feed de BBC Sport lista algunos enlaces dos veces.
- DeepMind devolvia gzip: el comprobador falla, noticias.py lo descomprime.
- Reparto por turnos entre fuentes (el orden por fecha premia a la que mas publica).

## Pendiente nuevo
- Revisar si BBC Premier League repite BBC Sport futbol (atenuado con `max` 1 en BBC Sport futbol y con la deteccion de misma historia).
- Pendiente: prioridad por fuente o categoria (las fuentes economicas en espanol no entran en Actualidad).
- Pendiente: filtros de relevancia (Ars Technica IA trae noticias fuera de tema) y excluir live blogs de otras fuentes (Sky ya excluye `/live/` y `/live-blog/`).

## Hecho (3 nov)
- Radar con 32 fuentes.
- Telegram con imagenes, simulacion y codigos de salida; 155 pruebas OK.
- Persistencia del historial en la rama `historial`, con `datos/historial.json`; no se usa como cache ni artifact. La rama aun no se ha creado.
- Workflow de GitHub Actions preparado: 07:17, 15:17 y 23:17 (Europe/Madrid), simulacion manual por defecto y produccion programada tras `RADAR_PRODUCCION_ACTIVA=true`.
- Actions: `checkout@v7`, `setup-python@v7`, Python 3.12 y cache de pip.
- Concurrencia `radar-noticias` sin cancelar la ejecucion en curso; permisos `contents: write`.
- Secretos solo en el paso de produccion; no se imprimen.
- Si falla el guardado o el push del historial, la ejecucion falla; sin force push.
- Si el radar falla despues de entregar noticias, se guarda el historial y luego se marca el fallo.
- Un fallo total de fuentes no envia ni guarda nada.
- Sin noticias nuevas no se reescribe el historial.

## Hecho (14 nov)
- Baloncesto: se sustituye Marca baloncesto por NBAmaniacs, comprobado antes con `comprobar_feeds.py` (HTTP 200, 15 entradas, última 2026-11-13 20:07); se conserva Gigantes del Basket. Total: 45 fuentes.
- Nuevo `max` opcional por categoría. El límite efectivo es `min(max de la categoría, --max-categoria)`; baloncesto queda limitado a 2 noticias. El `max` por fuente y los límites globales no cambian.

## Preparado (14 nov)
- Las ejecuciones programadas usarán `historial=si` cuando `RADAR_PRODUCCION_ACTIVA=true`; si la producción está desactivada, seguirán con `modo=desactivado` e `historial=no`. Las ejecuciones manuales conservan su comportamiento.
- El cambio está preparado localmente. La activación efectiva queda pendiente de crear y publicar la rama `historial` con `datos/historial.json`, configurar los secretos y la variable `RADAR_PRODUCCION_ACTIVA`, y publicar estos cambios.

## Hecho (16-19 nov)
- Fuentes: 43 en `config.json`. Se quitan BBC News World (repetia BBC Mundo) y Dot CSV (YouTube) (inactiva); Marca futbol (feed congelado desde abril de 2025) se sustituye por AS futbol. `excluir` nuevos en BBC (`/videos/`), The Verge, AS futbol, Gigantes, Xataka, NBAmaniacs y Sky; `max` 1 en BBC Sport futbol y Simon Willison. `validar_fuente` exige `url` http(s) y un `tipo` valido.
- Temas de Google News en el radar: una consulta por categoria con los temas unidos por OR; hasta `temas_max` (2 por defecto) noticias extra al final de la categoria, sin quitar huecos a los feeds directos; conservan el orden de relevancia de Google (`temas_orden`); `temas_excluir` descarta por titulo o medio; un unico reintento tras 10 s ante un 429; `--sin-temas` lo desactiva. Medido: el orden de Google no es cronologico (edad mediana de las 10 primeras ~12,6 h frente a ~3 h por fecha) y con OR un tema puede dominar. La consulta por tema se estudio y no se aplico.
- Misma historia: titulares de medios distintos con al menos 2 palabras distintivas y menos de 48 h de diferencia. Tambien entre categorias (cobertura minima del 60 %, gana la primera categoria del config) y contra el historial. En Google News el medio es el nombre de la fuente. Es generosa a proposito: se prefirio agrupar sagas a perderlas, a costa de algun falso positivo.
- Los marcadores "(sin enlace)" y "(sin titulo)" ya no se usan como clave de duplicados ni del historial.
- Imagenes: se descartan las que declaran en la URL un ancho menor de 400 px (ruta y parametros de consulta). Encabezado de categoria en cada foto de Telegram.
- Descripciones: entidades escapadas dos veces, creditos de foto, `Tags:` y enlaces internos de fuentes concretas, y publicidad inicial de YouTube (parrafos con URL o "cupon").
- Fuentes dormidas: aviso (no error) si la entrada mas reciente supera 60 dias (antes 30).
- Descarga de feeds limitada a 5 MB (tambien descomprimido). Telegram reintenta una vez ante un 429 segun `retry_after`.
- `--detalle` lista las noticias descartadas por duplicada o misma historia con su pareja. El historial se indexa una vez por ejecucion.
- Refactor: `procesar_fuente` devuelve un diccionario y la noticia ya no conserva `published_parsed`/`updated_parsed`.
- Workflow: los valores externos llegan por `env:` y `RADAR_LIMITES` incluye `--imagenes 2`.
- 689 pruebas en 22 archivos.

## Hecho (20 nov)
- Nueva categoria `videojuegos` ("Videojuegos (industria)"), la ultima del config para que la regla de misma historia entre categorias no quite noticias a las anteriores. Fuentes comprobadas con `comprobar_feeds.py`: Eurogamer.es y AnaitGames (las mas de industria), 3DJuegos, Vida Extra y HobbyConsolas, con `excluir` por seccion para quitar series, cine, anime, trivia, guias y contenido patrocinado. Tema de Google News: "industria del videojuego". Descartadas: Vandal (XML invalido), MeriStation (HTTP 403), Gamereactor España (sin fechas), IGN España y Areajugones (casi todo GTA 6 o guias). Total: 48 fuentes.
- Filtros propios de videojuegos (en `motivo_descarte_contenido`, como los quizzes deportivos): guias por el inicio del titulo ("Como"/"Donde" solo si les sigue una palabra en minuscula, para no quitar reportajes como "Como Nintendo forjo..."; "Guia", "Truco(s)", "Todos los logros/trofeos/...") y ofertas solo con expresiones de chollo o con "rebaja"/"descuento" junto a una tienda. "Rebaja" o "descuento" a secas no bastan: "Sony rebaja el precio de la PS3" es una noticia de la industria. Medido sobre 490 titulos reales: 46 guias y 53 ofertas; la primera version habria tirado unas 15 noticias de industria. Quedan 3 noticias de industria mal clasificadas (descuentos de PS Plus a quien cancela) y 1 oferta que se escapa, documentadas en los tests.
- El tema de Google News pasa a "estudio de videojuegos": "industria del videojuego" traia noticias institucionales y de salud. Una consulta con "despidos OR cierre OR adquisicion" daba mejores resultados, pero el radar pone cada tema entre comillas como frase exacta.
- Pendiente de valorar con uso real: siguen entrando curiosidades de GTA 6 que no son de industria.
- Activacion en GitHub: rama `historial` creada, `RADAR_PRODUCCION_ACTIVA=true` y primera produccion manual con historial.
- Se quita `--imagenes 2` del workflow: con 2 fotos por categoria casi todo llegaba como texto. Ahora cada noticia con imagen valida va como foto (unas 30 por ejecucion), a cambio de mas mensajes.

## Hecho (25 nov)
- Filtro de pasatiempos en todas las categorias: Wordle, "palabra del dia" y "solucion de hoy" (HobbyConsolas publica el Wordle a diario). Sin "Connections" ni "Strands": salen en noticias reales de IA.
- AS futbol se sustituye por El Mundo futbol (comprobado con `comprobar_feeds.py`: HTTP 200, 49 entradas, ultima del mismo dia). AS traia directos, encuestas, promociones y fichas de pretemporada. Marca no sirve: sus secciones de LaLiga, Champions y Premier estaban paradas desde el 5-7 nov y la portada mezcla todo. Descartados tambien El Pais futbol (404), Relevo (404), Sport (406), Mundo Deportivo (casi todo declaraciones) y El Confidencial deportes (mezcla tenis).
- Resultados de futbol: un mensaje diario con los partidos terminados de ayer de LaLiga, Premier y Champions, solo en la ejecucion de las 07:17 (`--resultados`). Fuente: marcador publico de ESPN en JSON, sin clave y con nombres en espanol; no es una API oficial y puede cambiar. Se eligio "resultados de ayer en la manana" porque no repite partidos sin necesidad de historial. Sin penaltis, prorroga ni numero de jornada.
- `comprobar_feeds.py` descarga con `fuentes.descargar_datos`, la misma descarga del radar (gzip, 5 MB, timeout y User-Agent): lo que pasa en el comprobador pasa en el radar. Comprobado: 52 candidatos OK, DeepMind incluida.
- `noticias.py` se divide sin cambiar el comportamiento: `descripciones.py` (limpieza), `filtros.py` (filtros de contenido) y `presentacion.py` (salida por terminal). `noticias.py` conserva el calculo del radar, la misma historia, la configuracion y `main`.

## Hecho (2 dic)
- Nueva categoria `sorpresa` ("Sorpresa"), la ultima del config: 2 noticias por envio (`max` 2, sin temas) de temas fuera de las demas categorias. Fuentes comprobadas con `comprobar_feeds.py`: Microsiervos, La Brujula Verde, El Pais Ciencia, Quanta Magazine y NASA. Fallaron Agencia SINC (certificado SSL), ESA (404) y National Geographic Espana e Historia NG (403). Descartadas por contenido: Naukas (solo eventos), Xataka Ciencia (citas de "expertos"), Muy Interesante (ofertas y moviles), Atlas Obscura y Kottke.
- No es aleatoria: el reparto por turnos elige las fuentes con la noticia mas reciente y el historial hace que roten. Se descarto programar una eleccion al azar.
- Ideas aceptadas para proximas tareas, registradas en `MEMORY.md` (seccion 13): baloncesto personalizado, resultados del Real Madrid de baloncesto, estadisticas de jugadores seguidos, selecciones espanolas, etiqueta de seguidos, porra, curiosidad del dia y tendencias de Espana.
- Tendencias de busqueda en Espana (`tendencias.py`, `--tendencias`): las 5 busquedas de mas trafico del RSS de Google Trends (`trending/rss?geo=ES`, no es API oficial) con la primera noticia de cada una, en un mensaje antes del resumen; no obligatorio, sin historial y con los fallos como aviso. Solo en la ejecucion de las 23:17, como resumen del dia (a las 07:17 saldrian sobre todo busquedas de la noche y en las tres se repetirian). Se lee con `xml.etree` porque feedparser solo conserva la ultima noticia de cada tendencia. No se filtra el ruido (nombres de webs, noticias en otros idiomas o que no corresponden): se valorara con el uso real.
- Efemeride del dia (`efemerides.py`, `--efemeride`, 07:17): Wikipedia en espanol, clasificada por la descripcion de los articulos (no por el texto, que nombra estadios), al azar fija por fecha y con prioridad al Real Madrid.
- Resultados ampliados en el mismo mensaje de `--resultados`: seleccion espanola de futbol (calendario de ESPN), Real Madrid en la Euroliga (API oficial de la Euroliga) y noche NBA de los seguidos (resumen de cada partido en ESPN). Sin fuente abierta para la Liga Endesa ni para la seleccion de baloncesto: ESPN da de alta las ligas pero sin partidos y TheSportsDB responde 403.
- Seguidos (`seguidos.py`, clave `seguidos` de `config.json`): marcan noticias con estrella y las ponen primero, y se buscan en la NBA. Para estadisticas se exige el nombre completo (el apellido solo sumaria a Seth Curry).
- Nueva categoria `nba` ("NBA: tus jugadores") solo con temas de Google News; baloncesto deja el tema "NBA". `validar_config` acepta `"fuentes": []` si hay temas.
- Porra (`porra.py`, `--porra`, 07:17): `sendPoll` para todos los partidos de Champions y los del Madrid en LaLiga y Copa; al dia siguiente `stopPoll` da el voto, se compara con el marcador de ESPN y se acumula por temporada. Estado en `datos/porra.json`, guardado en la rama `historial`. Solo en produccion con historial. Sin verificar en Telegram real.

## Hecho (22 dic) — con esteroides
- Repositorio y canal propios. Credenciales locales en `~/.telegramAPI/agente_noticias_esteroides.env`.
- Secciones enchufables en vez de más flags en `noticias.py`: cada funcionalidad nueva es un archivo en `secciones/` con su test, así varios agentes trabajan a la vez sin pisarse y una sección rota no tumba el boletín. Los extras antiguos (`--resultados`, `--porra`, etc.) se mantienen tal cual.
- Se sigue en Python con solo librería estándar y feedparser: el usuario lo pidió flexible, pero cambiar de lenguaje no aportaba nada y rompía lo que ya funciona. Las gráficas, el EPUB y la web se hacen a mano (SVG, zipfile, HTML sin CDNs).
- Momento del boletín sacado del cron del workflow, no de la hora: así un retraso de GitHub no cambia qué secciones salen. Además, un boletín de noche antes de las 06:00 cuenta como del día anterior.
- Web con CSP estricta (huellas sha256) porque muestra texto de terceros.
- Quiz de Telegram (`sendPoll` tipo `quiz`) para los juegos: no necesita leer respuestas del usuario (sin `getUpdates`).
- Validación cruzada: cada pieza la revisó un agente distinto del que la escribió, con fuzz de datos raros; se encontraron y arreglaron decenas de excepciones con fechas absurdas, tipos inesperados y NaN.
- Historial por meses: `datos/historial/AAAA-MM.jsonl`, una noticia por línea, en la misma rama `historial`; sustituye al `datos/historial.json` único. Motivo: simulando un año con 90 noticias inventadas al día, la rama ocupaba unos 143 MB con el JSON reescrito tres veces al día y unos 7 MB añadiendo líneas; además una línea rota no estropea el resto. Se cargan 180 días (elegido por el usuario; antes 90) y los meses viejos no se borran. El JSON antiguo se sigue leyendo, sin migrarlo. Descartado SQLite: es binario y Git lo gestiona peor.
- `salud_fuentes` deja de avisar de una fuente callada a los 90 días: con 180 días de historial, las que se quitan de `config.json` taparían los avisos recientes.
