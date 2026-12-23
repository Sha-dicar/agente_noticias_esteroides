# MEMORY — Agente de noticias con esteroides

Estado técnico y funcional vigente. Se consulta al empezar y se actualiza cuando
cambia. No sustituye a `AGENTS.md` ni a `docs/decisiones.md`.
`docs/historial_de_desarrollo.md` es archivo histórico y no debe cargarse salvo
necesidad. Etiquetas: **tests automáticos**, **ejecución real del usuario** y
**sin verificar**.

## 0. Con esteroides (desde el 2026-12-22)
Copia del proyecto `Agente_noticias` con canal de Telegram y repositorio propios
(`Sha-dicar/agente_noticias_esteroides`). Credenciales locales en
`~/.telegramAPI/agente_noticias_esteroides.env` (fuera del proyecto); en Actions,
secretos `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID`. Construido en "modo
enjambre": cada pieza la hizo un agente y la validó otro distinto (tests, fuzz
con datos raros y simulación real).

- **Secciones enchufables** (`motor_secciones.py` + `secciones/`, contrato en
  `secciones/__init__.py`): ~50 módulos que el motor descubre solo. Cada uno
  dice en qué momentos (`manana`/`tarde`/`noche`) y días sale. Fallos aislados
  (una sección rota no tumba las demás), resultados validados, agrupación en
  boletines de ≤ 3.800 unidades, fotos y quiz de Telegram (`sendPoll` tipo
  `quiz`). `--secciones auto|todas|id1,id2` (sin el flag no hay secciones), `--momento`, `--solo-secciones`
  (sin noticias ni historial), `--listar-secciones`. Opciones por sección en
  `config.json → secciones → <id>`; `desactivadas` quita secciones de
  auto/todas. Un boletín de "noche" ejecutado antes de las 06:00 cuenta como
  del día anterior (retrasos de GitHub). (**tests automáticos**; simulación
  real de cada sección con `--telegram-simular`; envío real **sin verificar**)
- Grupos de secciones: utilidad (tiempo, avisos_meteo, calidad_aire, luz,
  carburantes, divisas, festivos, recordatorios, cumpleanos, boe, dato_ine),
  ciencia (cielo, terremotos, lanzamientos, espacio_ahora, foto_del_dia, arxiv),
  tecnología (github_trending, hacker_news, versiones, estado_servicios,
  proyecto_del_dia con los 1000 proyectos de la hoja del usuario, reto_python),
  deporte (agenda_hoy, clasificacion, formula1, tenis_motor, ajedrez), ocio
  (juegos_gratis, steam_ofertas, series_hoy, libro_semanal), cultura (wikipedia,
  nacimientos, dia_mundial, cita_del_dia, palabra_del_dia, refran_del_dia),
  juegos (quiz_historia, quiz_titulares, repaso, acertijo), análisis del propio
  radar (lectura, claves_del_dia, palabras_del_dia, semana, hace_una_semana,
  clickbait, salud_fuentes, bulos) y buenos_dias. Lista viva:
  `python noticias.py --listar-secciones`.
- Decisión del usuario: `nacimientos` ("Hoy cumplirían años") desactivada en
  `config.json`; en su lugar `juegos_gratis` (Epic + sorteos de Steam) sale
  todas las tardes (antes solo jueves y viernes), con su ORDEN 58.
- **Web estática** (`web.py` + `web_extras.py`, `--web CARPETA`): portada,
  boletín con quiz interactivo, hemeroteca con buscador, estadísticas con SVG
  hechos en Python, minijuego, feed Atom, EPUB semanal, manifest PWA. Sin CDNs;
  CSP estricta con huellas sha256 (sin `unsafe-inline`), JSON escapado. Se
  publica en GitHub Pages desde el workflow (job `web`, no bloquea el envío).
  (**tests automáticos**, revisión en navegador local; Pages publicada, comprobada el 2026-12-23)
- **Turnos** (`turnos.py`, 2026-12-23): GitHub lanzaba el cron de las 15:17 a las
  20:58, así que el workflow mira cada 20 min si queda un boletín por enviar
  (mañana desde 07:15, tarde 15:15, noche 23:15 hasta las 04:00). El trabajo
  `turno` lo reserva en `datos/turno.json` (rama `historial`) ANTES de enviar;
  si no se entregó nada se libera (máximo 3 intentos) y si no se sabe cuánto se
  entregó no se repite. (**tests automáticos** y simulación en bash con un
  repositorio temporal; en GitHub **sin verificar**)
- **Portada de Telegram** (`portada_telegram.py`, clave `portada` de
  `config.json`): primer mensaje, el único que suena; índice por categorías y
  botones a la web. Al terminar se edita para enlazar cada categoría. Las
  descripciones de más de 200 caracteres van plegadas (`<blockquote expandable>`).
  (**tests automáticos** y simulación; aspecto real **sin verificar**)
- Secciones nuevas (2026-12-23): mercados, proximos_partidos, ia_tendencias,
  clima_espacial y mas_jugados. El motor las ejecuta de 8 en 8 (de 29,5 s a 4,2 s).
- Web (2026-12-23): noticias antes que el boletín, leídas, compartir, escuchar,
  atajos de teclado, gráficas ajustadas a los días con datos y juego
  "La palabra del día" (`web_palabra.py`, lista en `datos_estaticos/palabras.json`).
- Workflow: en las programadas, `--secciones auto` con el momento que da el
  turno; en manual se eligen `secciones` y `momento`.
- Suite: 2.028 tests el 2026-12-23 (`python -B -m unittest discover -q`).
- Auditoría del 2026-12-23 (tests `test_auditoria_*.py`, validada por otro
  agente): el quiz usa `correct_option_ids` (Bot API 9.6); un extra roto
  (resultados, tendencias, efeméride, secciones) no impide enviar las noticias;
  con `--telegram --no-guardar` la porra no abre encuestas; descargas cortadas y
  emojis partidos se detectan; `resultados_adelantados` guarda en `porra.json`
  los partidos cerrados mientras el balance anterior sigue sin enviarse.
- Limitaciones: carburantes no se pudo comprobar en vivo (la API del Ministerio
  daba HTTP 503); Newtral da 403 (desactivada en bulos); Open Notify es poco
  fiable (espacio_ahora omite esa línea si falla); claves_del_dia aporta poco
  porque el radar ya quita noticias de la misma historia; los endpoints de
  ESPN, Steam y Google Trends no son oficiales.

## 1. Objetivo y alcance
Reunir en una ejecución noticias, análisis, vídeos y novedades de feeds RSS/Atom
y Google News, con historial para no repetir y entrega por terminal o Telegram.
A largo plazo: filtrar y entregar por categorías, con más canales y
automatización.

- Radar por categorías de `config.json` (**tests automáticos**, incluido un recorrido completo de `construir_radar` con dos categorías, deduplicación entre categorías, contadores de omitidas y fuentes caídas, con `descargar_feed` simulado; **ejecución real del usuario**).
- Modo temas con Google News RSS; la descarga reutiliza `fuentes.descargar_feed` (timeout, User-Agent y regla de `bozo` del radar) (**tests automáticos** con mocks de `construir_url`, `filtrar_por_antigüedad`, `obtener_noticias`, `mostrar_noticias`, `procesar_tema` y `main` en modo temas; ejecución real contra Google News **sin verificar** tras este cambio).
- `--dias`, `--max`, `--max-fuente`, `--max-categoria` y `--descripcion` (**tests automáticos** parciales; **ejecución real del usuario**).
- `max` y `excluir` por fuente, y `max` por categoría (**tests automáticos**; `config.json` ya los usa: `excluir` en 17 fuentes, `max` en 5 fuentes y en baloncesto). Simulación `--telegram-simular --no-guardar` del 2026-11-18 con 43 fuentes y las 5 consultas de temas: 48 consultadas, 1 con error (AS futbol, timeout de 15 s; en una comprobación posterior volvió a agotar el tiempo) (**ejecución real**, sin enviar ni guardar). Avisó de 4 fuentes dormidas (Dot CSV Lab 35 días, Israel Álvarez 38, Miguel Troyano 42 y Fernando Pullutasig 57). El patrón `/videos/` de BBC coincide con URL reales; `/entertainment/` y `/wnba/` no aparecían ese día, así que **sin verificar**.
- Categoría `videojuegos` ("Videojuegos (industria)", 2026-11-20): Eurogamer.es y AnaitGames (las más centradas en la industria), 3DJuegos, Vida Extra y HobbyConsolas con `excluir` por sección (series, anime, cine, trivia, guías, recomendados, patrocinado) y el tema "estudio de videojuegos" (sustituyó a "industria del videojuego", que traía ruido institucional y de salud). Comprobadas con `comprobar_feeds.py`; descartadas Vandal (XML inválido), MeriStation (HTTP 403), Gamereactor España (sin fechas), IGN España y Areajugones (casi todo GTA 6 o guías, sin secciones filtrables). Filtros de contenido propios de la categoría, contados en `contenido`: guías (títulos que empiezan por "Cómo"/"Dónde" seguidos de palabra en minúscula, es decir un verbo y no un nombre propio como "Cómo Nintendo forjó…"; o por "Guía", "Truco(s)" o "Todos los logros/trofeos/coleccionables/secretos") y ofertas (solo expresiones de chollo: "en oferta", "ofertas", "chollo", "precio mínimo", "rebajados", "las rebajas", Black Friday/Prime Day/Cyber Monday/Days of Play, "menos de N euros", "N % de descuento", "hasta un N %", "llévate", "precio reducido", o "rebaja"/"descuento" junto a una tienda como Amazon, MediaMarkt, PS Store, eShop, Steam o GAME en mayúsculas; "Sony/Nintendo rebaja el precio de…" se mantiene). Medido sobre 490 títulos reales: 46 guías y 53 ofertas; la regla anterior ("descuento"/"rebaja" a secas, "Cómo" con cualquier palabra) habría tirado unas 15 noticias de industria. Limitaciones conocidas, fijadas en tests: 3 noticias de industria sobre descuentos a quien cancela PS Plus caen como oferta, y "Promoción exclusiva… cómo aprovechar la rebaja" se escapa. Simulación real de la categoría sin enviar ni guardar: 10 noticias sin guías ni ofertas y extras de Google News de industria (Ubisoft Motherbrain, salida de la guionista de Expedition 33); siguen entrando curiosidades de GTA 6 (**ejecución real**; calidad **sin evaluar** en uso).
- Filtros de contenido (`motivo_descarte_contenido`: Hacker News de Simon Willison, secciones comerciales de Xataka/Marca/Gigantes, pasatiempos en cualquier categoría, quizzes deportivos, directos/minuto a minuto en deportes y actualidad y, solo en videojuegos, guías y ofertas comerciales preservando ofertas de compra/adquisición/empleo) (**tests automáticos**). Pasatiempos (2026-11-25): títulos con "Wordle", "palabra del día" o "solución(es) (para/de) hoy"; HobbyConsolas publica cada día "Wordle español y tildes: Solución para hoy…". No se incluyen "Connections" ni "Strands" porque aparecen en noticias reales de IA (OpenAI, Hugging Face).
- Resultados de fútbol (`resultados.py`, opción `--resultados`, 2026-11-25): un mensaje de Telegram con los partidos terminados de ayer (fecha local) de LaLiga, Premier League y Champions League, antes del resumen final; no es obligatorio y no se registra en el historial. Solo aparecen las competiciones que jugaron; sin partidos no hay mensaje. Datos del marcador público de ESPN (`site.api.espn.com`, JSON sin clave, nombres en español con `lang=es`); no es una API oficial. Se piden dos fechas por competición (ESPN agrupa por fecha de EE. UU.) y se filtra por la fecha local; cada fallo es un aviso. No muestra penaltis, prórroga ni número de jornada (**tests automáticos** con descargas simuladas; simulación real del 2026-11-25 sin enviar ni guardar: mensaje con los 9 partidos de Champions del 24 nov y 0 avisos; envío real **sin verificar**).
- Tendencias de búsqueda en España (`tendencias.py`, opción `--tendencias`, 2026-12-02; ajustado 2026-12-21): un mensaje "🔎 De qué habla España hoy" con las 5 búsquedas de más tráfico del RSS de Google Trends (`trends.google.com/trending/rss?geo=ES`, no es API oficial; trae 10 tendencias de las últimas horas) y la primera noticia de cada una (título, enlace y medio). Va antes del resumen, no es obligatorio, no se registra en el historial y un fallo es solo un aviso. El XML se lee con `xml.etree` porque feedparser solo conserva la última noticia de cada tendencia; desescapa entidades dobles (`html.unescape`), valida estrictamente la URL (sin espacios, barras invertidas ni puertos inválidos) y deduplica búsquedas ignorando tildes y guiones (`"garcía-page"` == `"garcia page"`). Ruido conocido y sin filtrar: búsquedas que son nombres de webs ("as com"), noticias en otros idiomas y alguna noticia que no corresponde a la búsqueda (**tests automáticos**; simulación real del 2026-12-21 sin enviar ni guardar: 5 tendencias sin duplicados ni avisos; envío real en producción confirmado en resumen de GitHub Actions).
- Temas de cada categoría como fuente de Google News en el radar (una petición por categoría con los temas unidos por OR, hasta `temas_max` noticias extra por categoría, por defecto 2, que se suman al límite y van al final sin quitar huecos a los feeds directos; `--sin-temas` lo desactiva; las noticias de temas conservan el orden de relevancia del feed de Google News en lugar de ordenarse por fecha, salvo que la categoría ponga `"temas_orden": "fecha"` (medido el 2026-11-19: el orden de Google no es cronológico y las 10 primeras tienen una edad mediana de ~12,6 h frente a ~3 h por fecha; en la prueba real salió como extra de Baloncesto la portada "Liga Endesa | acb.com", de baja utilidad); el campo opcional `temas_excluir` de la categoría descarta noticias de Google News cuyo título o medio contenga alguno de sus textos, sin distinguir mayúsculas pero sí tildes, y las cuenta en `excluidas`) (**tests automáticos** con mocks; simulación real del 2026-11-16 sin enviar ni guardar: salieron extras en Fútbol, Baloncesto e IA y **una de las cinco peticiones a Google News recibió HTTP 429**; con el reintento único tras 10 s, una segunda simulación terminó con 49 fuentes y 0 errores; abrir los enlaces desde Telegram **sin verificar**).
- `--detalle` (modo radar): tras cada categoría lista las noticias descartadas por duplicada, misma historia y misma historia contra el historial, con título, fuente y la noticia con la que coincidieron; en los modos de Telegram se imprime por consola antes de los mensajes, que no cambian. Sin `--detalle` el radar y la salida son idénticos (**tests automáticos** con mocks; **sin probar contra feeds reales**).
- Detección de la misma historia con titulares distintos (palabras distintivas, medios distintos, 48 h, también contra el historial) (**tests automáticos** con mocks y titulares reales como casos; simulación real del 2026-11-16 sin enviar ni guardar: 2 descartadas en 44 fuentes; la precisión en uso real **sin verificar**).
- Aviso de fuentes "dormidas" (la entrada más reciente supera 60 días, independiente de `--dias`; antes eran 30 y señalaba blogs que publican cada mes o mes y medio): se muestra en terminal y en simulación/envío de Telegram (solo consola, no en los mensajes), sin contar como error ni cambiar el código de salida (**tests automáticos**; ejecución real **sin verificar**).
- Notificaciones silenciosas en Telegram: suena el primer mensaje entregado y los demás van en silencio (**tests automáticos**).
- Deduplicación por enlace y título (**sin verificación específica registrada**).
- Historial local (**tests automáticos**).
- Terminal, Telegram simulado y real (**tests automáticos**; **ejecución real del usuario**).
- Fotos con `--imagenes` (**tests automáticos**; **ejecución real del usuario**).
- Diagnóstico de contenido (**tests automáticos**); diagnóstico de candidatos de feeds (**tests automáticos** desde el 2026-11-25; ejecución real del 2026-11-25 sobre `feeds_candidatos.txt`: 52 OK, 0 fallos, DeepMind incluida).
- Categoría `sorpresa` ("Sorpresa", 2026-12-02): dos noticias por envío (`max` 2, sin temas) de temas fuera de las demás categorías: Microsiervos (curiosidades), La Brújula Verde (historia y arqueología), El País Ciencia, Quanta Magazine y NASA. Es la última del `config.json`, así que una noticia que ya salió en otra categoría no se repite en ella. No es aleatoria: el reparto por turnos favorece a las fuentes con la noticia más reciente, y el historial hace que vayan rotando. Comprobadas con `comprobar_feeds.py` 14 candidatas: fallaron Agencia SINC (certificado SSL), ESA (404) y National Geographic España e Historia NG (403); se descartaron por contenido Naukas (solo eventos), Xataka Ciencia (citas de "expertos"), Muy Interesante (ofertas y móviles), Atlas Obscura y Kottke (**tests automáticos**; simulación real del 2026-12-02 sin enviar ni guardar: 5 fuentes, 0 errores, NASA como foto y Microsiervos como texto; uso diario **sin evaluar**).
- Efeméride del día (`efemerides.py`, `--efemeride`, 2026-12-02; ajustado 2026-12-21): mensaje "📅 Tal día como hoy" con un acontecimiento de deporte o tecnología (incluye espacio y videojuegos; exige `"transbordador espacial"` para no incluir ferris marítimos y formatea años `<= 0` como `a. C.`) del servicio de efemérides de la Wikipedia en español (`es.wikipedia.org/api/rest_v1/feed/onthisday/events/MM/DD`, ~0,5-0,8 MB). Se clasifica por la descripción corta de los artículos enlazados (no por el texto, que nombra estadios y lugares), con límites de palabra `\b` para palabras completas y prefijo `\b` para raíces (evita falsos positivos por subcadena como `"nasa"` en `"quinasa"`); se descartan textos con restos de formato (`[[`, `]]`). Elige al azar pero fija por fecha (semilla = día) y, si alguna habla del Real Madrid, elige entre esas y prioriza su enlace. Sin ninguna efeméride de esos temas no hay mensaje. Solo en la ejecución de las 07:17 (**tests automáticos**; simulación real del 2026-12-21 sin enviar ni guardar: efeméride del 21 dic sin avisos).
- Resultados ampliados (`--resultados`, 2026-12-02, ajustado 2026-12-14), en el mismo mensaje y por este orden: fútbol de antes, **selección española de fútbol** si jugó ayer (calendario de ESPN del equipo 164, que guarda el estado dentro de la competición y el marcador como `{"displayValue"}`), **Real Madrid en la Euroliga** (API oficial `api-live.euroleague.net/v2/.../E{temporada}/games?teamCode=MAD`; temporada = año de inicio, desde agosto) y **NBA de la noche** para los seguidos: marcador de los partidos de equipos seguidos y línea "Nombre (SIGLAS): pts, reb, ast en min" (o "no jugó", también si ESPN devuelve `didNotPlay=False` con 0 min y 0 pts/reb/ast) de los jugadores seguidos, leída del `boxscore` del resumen de cada partido terminado **o en juego** (`state == "in"`, marcado con `(en juego)`, para no perder partidos de la Costa Oeste activos a las 07:17; una petición por partido, ~0,5 MB, con 1 s de pausa). Para las estadísticas se exige el nombre completo, no el apellido (evita sumar a Seth Curry). **No hay fuente abierta para la Liga Endesa ni para la selección de baloncesto**: ESPN tiene las ligas dadas de alta pero sin partidos y TheSportsDB responde 403 (**tests automáticos**; simulación real del 2026-12-14 sin enviar ni guardar: LaLiga, Premier y NBA con Hugo González, Aday Mara y Baba Miller como "no jugó", 0 avisos; envío real **sin verificar**).
- Seguidos y etiqueta ⭐ (`seguidos.py`, clave opcional `seguidos` de `config.json`, actualizado 2026-12-08): jugadores (Dončić, Curry, LeBron y los 5 españoles NBA 2026-27: Santi Aldama, Hugo González, Aday Mara, Sergio de Larrea y Baba Miller) y equipos (Warriors) con textos `buscar` opcionales. Las noticias cuyo título los menciona (sin mayúsculas ni tildes, palabra completa) llevan ⭐ en Telegram y terminal y pasan delante en su categoría, acotado por defecto a categorías deportivas (`futbol`, `baloncesto`, `nba`) para no marcar otras categorías (**tests automáticos**; ejecución real anterior con Dončić y LeBron; nuevos españoles **sin verificar** en red).
- Categoría `nba` ("NBA: tus jugadores", actualizado 2026-12-08), justo después de baloncesto: feed directo `NBAmaniacs` (`max: 2`, movido desde `baloncesto`) más temas de Google News (Luka Doncic, Stephen Curry, LeBron James, Golden State Warriors, "españoles en la NBA"), `temas_max` 3 y orden por fecha. Baloncesto queda centrada en baloncesto europeo/español (`Gigantes del Basket` + temas Euroliga/Liga Endesa/Real Madrid, con `temas_excluir: ["acb.com"]`) (**tests automáticos**).
- Porra semanal (`porra.py`, `--porra`, `--porra-archivo` y `--porra-forzar-apertura`, rediseñada a formato semanal v2 el 2026-12-08; corregida el 2026-12-14 y endurecida el 2026-12-21): cubre **3 temáticas diferenciadas** en el conteo de aciertos, fallos, no votados, porcentaje y rachas (`racha_actual`/`mejor_racha`): **🏀 Euroliga (Real Madrid)** (API oficial de Euroliga, 2 opciones sin empate), **🏴󠁧󠁢󠁥󠁮󠁧󠁿 Premier League** (todos los partidos, ESPN, 3 opciones) y **⚽ Resto** (todos los de Champions + Real Madrid en LaLiga y Copa del Rey, ESPN, 3 opciones; acepta `"Real Madrid"` y `"Real Madrid CF"`; en eliminatorias cuenta el marcador final sin penaltis). Los lunes a las 07:17 (o el primer día disponible si falló alguna fuente o el envío del Balance Semanal el lunes, como rescate automático sin duplicar) cierra las encuestas del domingo, envía el **Balance Semanal + acumulado de temporada** desglosado en las 3 temáticas y abre con `sendPoll` (en silencio, 1,1 s entre cabecera y encuestas, con icono, día y hora local) todos los partidos programados (`state == "pre"`, excluyendo empezados, terminados, suspendidos y cruces `TBD`) de lunes a domingo, ordenados cronológicamente dentro de cada temática. ESPN rechaza rangos de fechas (`dates=AAAAMMDD-AAAAMMDD` devuelve HTTP 400), así que tanto la apertura (`[hoy-1, domingo]`) como el cierre (`[fecha_local-1, fecha_local]`, más `[hoy-1, hoy]` si un partido se aplazó a días posteriores) consultan día a día con caché local por `(liga, día)`. De martes a domingo solo cierra con `stopPoll` los terminados de días anteriores y envía un mini-resumen diario si hubo cierres (no se usa `close_date` de Telegram porque impediría leer los votos con `stopPoll`). Los errores transitorios de red/Telegram en `stopPoll` y los marcadores ilegibles conservan la encuesta pendiente hasta 7 días; solo los errores definitivos la descartan, y al cambiar de temporada se limpia también `cerradas_ids`. Estado en `datos/porra.json` (versión 2 con migración automática desde v1, `cerradas_ids`, respaldo del corrupto y escritura atómica; `--no-guardar` no escribe y un fallo al guardar devuelve 1). Validación UTF-16 de pregunta (300) y opciones (100) en `porra.py` y `telegram_envio.py` (**tests automáticos** completos; comprobado el 2026-12-21 contra ESPN y Euroliga reales sin Telegram: cierre de `2026-W51` + Balance Semanal + apertura de 11 encuestas de `2026-W52` y simulación de rescate del martes 22 dic sin duplicar Euroliga, 0 avisos; **envío y cierre real con `sendPoll`/`stopPoll` de fútbol en GitHub pendiente de hacer `git commit` + `git push`, ya que el remoto seguía en `1725f09` del 2026-12-08**).
- Workflow de GitHub Actions en producción desde el 2026-11-20 (**ejecución real del usuario**; detalles y lo que falta por confirmar en la sección 8).

No hay interfaz gráfica. La automatización es el workflow de GitHub Actions,
que envía el radar a Telegram tres veces al día.

## 2. Entorno
Windows 11 y PowerShell; Python 3.12.2 en `.venv`; `feedparser==6.0.14` como
única dependencia declarada, además de la librería estándar. No hay lint ni
typecheck.

## 3. Arquitectura
- **`noticias.py`** — Orquestador (~1.444 líneas). Modo temas (Google News, descarga, antigüedad y terminal) y modo radar (`procesar_fuente`, `construir_radar` con concurrencia controlada por host, `repartir_por_turnos`, adaptadores de extras, Telegram, simulación y códigos de salida). Delega en cinco módulos extraídos sin cambio de comportamiento:
- **`configuracion.py`** — Carga y validación de `config.json` (`cargar_config`, `validar_fuente`, `validar_config`, `TIPOS_FUENTE`, `ORDENES_TEMAS`). Re-exportado por `noticias.py`.
- **`deduplicacion.py`** — Deduplicación exacta (`quitar_duplicadas`), detección de misma historia (`_medio`, `misma_historia`, `_misma_historia_noticias`) e índice del historial (`preparar_indice_historial`, `historia_ya_entregada`). Re-exportado por `noticias.py`.
- **`descripciones.py`** — Limpieza pura de descripciones. Patrones específicos anclados (`quitar_boilerplate`: crédito "Photo by … on Unsplash" inicial, línea final "Tags: …", líneas "Más: …"; `quitar_titulo_repetido`: prefijo "Release: " solo si va seguido del título), además de las coletillas "Leer más". Solo para enlaces de `youtube.com` (y subdominios), `quitar_publicidad_inicial_youtube` quita los párrafos iniciales con una URL (`http://`, `https://` o `www.`) o la palabra "cupón", hasta el primer párrafo sin ellas, y deja la descripción vacía si no queda nada; no mira direcciones sin esquema ni quita publicidad sin URL ni "cupón". `diagnostico_contenido.py` también la aplica pasando el enlace de cada entrada. Punto de entrada: `limpiar_descripcion_noticia`.
- **`filtros.py`** — Filtros puros: `esta_excluida` (`excluir`), `coincide_titulo_o_medio` (`temas_excluir`) y `motivo_descarte_contenido` con sus expresiones (comerciales, pasatiempos, quizzes, directos, guías y ofertas de videojuegos).
- **`presentacion.py`** — Salida por terminal del radar (`mostrar_radar`, `mostrar_noticia`, avisos, `mostrar_dormidas`/`DIAS_FUENTE_DORMIDA`, descartes de `--detalle`, recortes) y `hace_cuanto`, que también usa el formato de Telegram. `construir_radar()` calcula sin imprimir; `mostrar_radar()` presenta y recorta.
- **`fuentes.py`** — Red y normalización. `descargar_datos` (bytes, código HTTP y motivo) es la descarga común del radar y de `comprobar_feeds.py`; `descargar_feed` la usa y analiza con feedparser. Descarga con `urllib` (timeout 15 s y `User-Agent` propio), descomprime gzip (con tope de 5 MB tanto en la lectura como en lo descomprimido; si se supera, la fuente falla con un motivo claro), interpreta con feedparser y distingue fallos de red, HTTP o XML. Limpia HTML conservando párrafos (con una segunda pasada que decodifica entidades escapadas dos veces, como `&amp;nbsp;` de Marca, salvo `lt`, `gt` y `amp`), elige la descripción más larga, extrae imágenes HTTPS válidas (descarta las que declaran en la URL un ancho menor de 400 px: `/standard/N/`, `/ws/N/` de BBC, sufijos `_NxM.jpg` / `-NxM.jpg` de Marca y WordPress y parámetros de consulta `s`, `size`, `w`, `width`, `maxwidth` (entero) y `resize`, `fit` (`ancho,alto`), como los avatares `?s=60` de GitHub y `?resize=395%2C112` de Jetpack; comprobado en el feed real de OpenCode releases, cuyas 10 entradas traían el avatar como `media_thumbnail`; sin red, así que no detecta miniaturas sin pista en la URL) y genera claves de enlace y título. Normaliza también las entradas de Google News (`normalizar_entrada_google_news`: quita del título el sufijo " - Medio", la fuente es el medio real y la descripción queda vacía).
- **`historial.py`** — Persistencia por meses (desde el 2026-12-22): carpeta `datos/historial/` con `AAAA-MM.jsonl` (mes en UTC) y una noticia por línea. `cargar()` solo lee: abre los meses de los últimos `DIAS_HISTORIAL = 180` días, salta con aviso las líneas ilegibles y suma el `historial.json` antiguo si existe junto a la carpeta. `registrar()` apunta la noticia también en `registro["nuevas"]` y `guardar()` solo añade esas al final de su mes (archivo temporal y `os.replace`). Los meses viejos no se borran. La ruta antigua `X.json` equivale a la carpeta `X`. Compara por enlace o título (`crear_indice`).
- **`formato_telegram.py`** — Formateador puro (solo reutiliza de `fuentes.py` la validación `url_imagen_valida`). Convierte el radar en mensajes HTML (solo `b`, `i`, `a`), selecciona fotos, calcula captions, agrupa texto sin partir noticias y añade un resumen. Valida enlaces y no imprime, no usa red ni lee credenciales.
- **`telegram_texto.py`** — Mide texto visible: interpreta entidades, ignora etiquetas y cuenta unidades UTF-16; los emojis fuera del BMP cuentan dos. Límites: 4.096 texto, 1.024 caption y 3.800 agrupación.
- **`telegram_envio.py`** — Envío con la Bot API y librería estándar. Lee credenciales de variables de entorno o de un archivo local fuera del repositorio. Envía `sendMessage` con HTML y `link_preview_options`, y `sendPhoto` con caption. Ante un 429 lee `parameters.retry_after`, espera (tope 90 s para absorber el control antiflood por minuto en ráfagas largas de radar + porra; por defecto 5 s si falta) y reintenta una sola vez; si pide más de 90 s no reintenta (ni lanza `fallback_texto` encima si el 429 fue en `sendPhoto`). Redacta errores sin URL ni token, no se detiene al primer fallo y una foto rechazada cae a texto. `noticias_entregadas()` decide qué se registra.
- **`config.json`** — Categorías con `titulo`, `temas` opcional y `fuentes`. Cada fuente tiene `nombre`, `url`, `idioma`, `tipo` (`actualidad`, `analisis`, `novedades`, `aprender`) y, opcionalmente, `max` y `excluir`; `validar_fuente` exige que `url` empiece por `http://` o `https://` y que `tipo` sea uno de los cuatro; la categoría admite además `max` y `temas_max` (enteros > 0; `temas_max` = noticias extra de Google News, por defecto 2), `temas_orden` (`"relevancia"`, por defecto, o `"fecha"`) y `temas_excluir` (lista de textos no vacíos, validada como `excluir` de las fuentes; activa en `futbol` y `baloncesto`). Los `temas` de cada categoría los usa el radar (ver sección 1) y el modo temas por línea de comandos es independiente. Admite además la clave opcional `seguidos` (ver `seguidos.py`) y categorías sin feeds directos si tienen temas. Contiene 53 fuentes en 8 categorías: datos 17, IA y programación 9 (se quitó Dot CSV (YouTube) por inactiva), actualidad/finanzas 10 (se quitó BBC News World por repetir BBC Mundo), fútbol 5 (El Mundo fútbol sustituyó a AS fútbol el 2026-11-25; directos excluidos en El Mundo y Marca), baloncesto 1 (`Gigantes del Basket`, `max` 2 y `temas_max` 1), nba 1 (`NBAmaniacs` `max` 2 + temas), videojuegos 5 (la penúltima) y sorpresa 5 (la última, con `max` 2).
- **`comprobar_feeds.py` y `feeds_candidatos.txt`** — Diagnóstico de candidatos con formato `categoria|nombre|url`: HTTP, entradas, `bozo`, fecha más reciente y campos de la primera entrada. No participa en el radar. Desde el 2026-11-25 descarga con `fuentes.descargar_datos`, así que aplica el mismo gzip, tope de 5 MB, timeout y User-Agent que el radar (antes fallaba con feeds gzip como DeepMind).
- **`diagnostico_contenido.py`** — Diagnóstico de solo lectura de los feeds de `config.json`: imágenes, campos, descripciones y fallos por fuente. Reutiliza la selección de descripción y las funciones de imágenes de `fuentes.py` (sin copias propias, salvo la limpieza de párrafos de referencia, que es distinta a propósito), así que aplica las mismas reglas que el radar, incluidas las miniaturas por URL, que cuenta aparte, y conserva categoría, nombre y motivo en los fallos. No modifica archivos ni descarga imágenes o páginas. Admite `--config` y `--categoria`.
- **`resultados.py`** — Resultados de fútbol de un día desde el marcador de ESPN: descarga JSON reutilizando `fuentes.descargar_datos` (timeout 15 s, User-Agent del proyecto y descompresión gzip acotada a 3 MB), extrae partidos ignorando eventos mal formados, filtra terminados del día local y formatea el mensaje HTML. Expone `fecha_utc` para `baloncesto.py`. Las funciones de análisis y formato son puras.
- **`tendencias.py`** — Tendencias de búsqueda en España desde el RSS de Google Trends: descarga con `fuentes.descargar_datos`, extrae con `xml.etree` cada tendencia con su tráfico y su primera noticia con enlace http(s) válido, elige las 5 de más tráfico sin repetir búsqueda y formatea el mensaje HTML (títulos recortados a 200 caracteres). Las funciones de análisis y formato son puras. `noticias.py` añade el mensaje con `anadir_mensaje_resultados(..., "tendencias")`.
- **`efemerides.py`** — Efeméride del día de la Wikipedia en español: descarga con `fuentes.descargar_datos`, clasifica por descripción (`tema_de`), elige con semilla de fecha (`elegir_efemeride`, prioridad al Real Madrid) y formatea. Funciones puras salvo `efemeride_de_hoy`.
- **`baloncesto.py`** — Euroliga del Real Madrid (`madrid_euroliga`) y noche NBA de los seguidos (`noche_nba`, `lineas_jugadores`), con `resultados.descargar_json`; devuelven líneas HTML que `resultados.formatear_resultados` añade como bloques extra.
- **`seguidos.py`** — Valida la clave `seguidos` de `config.json`, normaliza (`normalizar`, también la usa `efemerides.py`), detecta menciones y marca el radar (`marcar_radar`, clave `seguido` en cada noticia que la presentación pinta con ⭐).
- **`porra.py`** — Porra semanal v2 con 3 temáticas diferenciadas (`euroliga`, `premier`, `resto`): migración automática v1→v2, partidos de la semana (Euroliga + ESPN día a día sin rangos), cierre progresivo con caché local por `(liga, día)` y tolerancia a fallos transitorios de `stopPoll`, mini-resumen diario, balance semanal + acumulado por temática, apertura semanal y simulación. `telegram_envio.py` valida límites UTF-16 en `enviar_encuesta` (`sendPoll`) y `cerrar_encuesta` (`stopPoll`); `noticias.ejecutar_porra` lo orquesta todo.
- **`cache_feeds.py`** — Caché HTTP condicional (`ETag` / `Last-Modified`, por defecto `datos/cache_feeds.json`, purga a 90 días, guardado atómico). `fuentes.descargar_feed_condicional` envía `If-None-Match`/`If-Modified-Since` y trata `HTTP 304 Not Modified` como sin cambios (0 bytes, 0 parseo XML, 0 errores). Solo cachea feeds directos activos que no dejaron noticias pendientes por tope de fuente o categoría (como `sorpresa`) ni están dormidos, para que las noticias restantes sigan rotando en las ejecuciones de tarde/noche. Se controla con `--cache-feeds` y `--sin-cache` (desactivada con `--sin-historial`; no escribe en `--no-guardar`/`--telegram-simular` ni si falla algún mensaje obligatorio de Telegram). En GitHub Actions se persiste en la rama `historial`.
- **Pruebas** — 108 archivos `test_*.py` con mocks, sin red ni credenciales reales. `python -B -m unittest discover -q` con `.venv` terminó el 2026-12-23 con 2.028 tests y `OK`. `test_historial_independiente.py` y `test_validacion_independiente.py` los escribieron agentes distintos del autor del código (norma del usuario: antes de cada commit, pruebas nuevas de un agente distinto). Con el `python` global (sin feedparser) fallan los imports.
- **`docs/decisiones.md`** — Registro de decisiones y notas fechadas.
- **`datos/`** — Carpeta local ignorada por Git; contiene `historial/` (un archivo por mes), que se crea o actualiza solo al guardar.

## 4. Flujo de ejecución
**Modo temas:** se activa al pasar temas. Construye la URL de Google News,
descarga, filtra por `--dias`, muestra como máximo `--max` y no usa
`config.json`, historial ni deduplicación entre fuentes.

**Modo radar:** se activa sin temas. Valida argumentos, carga y valida
`config.json` (`--categoria` limita a una categoría) y carga historial salvo
`--sin-historial`; con historial, prepara una sola vez su índice. Después
`construir_radar()` agrupa las fuentes por host y las descarga en paralelo con
`ThreadPoolExecutor` (`TRABAJADORES_DESCARGA = 6`), manteniendo en serie y con
pausa solo las peticiones al mismo host (`PAUSA_POR_HOST = 1 s`;
`PAUSA_GOOGLE_NEWS = 2 s` para `news.google.com`). Después ensambla categorías,
avisos, dormidas, reparto por turnos y deduplicación en el orden exacto de
`config.json`. Por cada fuente (`procesar_fuente`): descarga, normaliza, limpia
descripciones (incluida la publicidad inicial de YouTube), cuenta las sin fecha,
detecta si la fuente está dormida, filtra por antigüedad (con el campo `fecha`;
el modo temas usa `fuentes.fecha_utc` sobre las entradas crudas), aplica los
filtros de contenido, `excluir` (y `temas_excluir` en la fuente de temas),
descarta las ya vistas (por enlace o título, o por misma historia contra el
historial), ordena por fecha (la fuente de temas conserva el orden de Google),
quita duplicados y recorta por fuente. Después reparte por turnos hasta el tope
de la categoría (el menor entre su `max` y `--max-categoria`), descartando
duplicadas y noticias de la misma historia que otra ya elegida en la categoría o
en categorías anteriores, y por último añade, aparte y al final, las noticias de
temas de Google News (hasta `temas_max`), comparándolas con las anteriores. Los
filtros de contenido van antes de topes e historial: una noticia descartada no
ocupa hueco ni se marca como vista.

Luego presenta por terminal, formatea para Telegram o simula. Después de
presentar, registra y guarda si hay historial y no se usó `--no-guardar`. Con
`--telegram` solo registra lo entregado; sin noticias nuevas no reescribe el
historial. Una fuente que falla no detiene el radar: se cuenta, se avisa y se
continúa. Si fallan todas, no se envía ni se guarda nada y se devuelve 1. Una
fuente cuya entrada más reciente tiene más de 60 días se lista como "dormida"
(solo aviso por consola).

## 5. Estructura de datos
`construir_radar()` devuelve:

```python
{"categorias": [{"id", "titulo", "noticias", "omitidas"}],
 "resumen": {"fuentes_consultadas", "con_error"},
 "avisos": [{"categoria", "fuente", "motivo"}],
 "dormidas": [{"categoria", "fuente", "dias"}]}
```

`avisos` son errores de fuentes; `dormidas` son fuentes que descargan bien pero
no publican hace más de 60 días (no cuentan en `con_error`).

`omitidas` contiene `sin_fecha`, `excluidas`, `duplicadas`, `ya_vistas`,
`contenido` (descartadas por los filtros de contenido; el terminal las muestra
como "descartadas por contenido") y `misma_historia` (descartadas por contar la
misma historia que otra elegida; ver sección 6). Con `--detalle`, cada categoría
incluye además `descartes` (y `procesar_fuente()` también): lista de
`{"motivo", "titulo", "fuente", "coincide_titulo", "coincide_fuente",
"coincide_categoria"}`, con motivo `duplicada`, `misma_historia` o `historial`;
sin `--detalle` esa clave no existe. Cada
noticia contiene `titulo`, `enlace`, `fuente`, `categoria`, `fecha` (timestamp
UTC o `None`), `descripcion`, `imagen` (HTTPS o `None`), `tipo` e `idioma`; ya no se
conservan `published_parsed` ni `updated_parsed`. `procesar_fuente()` devuelve un
diccionario por fuente (`noticias`, `sin_fecha`, `excluidas`, `ya_vistas`,
`duplicadas`, `contenido`, `dormida` y `motivo`). El historial en memoria es
`{"version": 1, "noticias": [...]}` (más `nuevas`, lo pendiente de escribir); cada entrada, una línea en el disco, guarda `clave_enlace`,
`clave_titulo`, `titulo`, `fuente`, `categoria` y `visto` (ISO UTC).

## 6. Historial y duplicados
`clave_enlace` usa esquema y host en minúsculas, sin fragmento, sin barra final
ni parámetros `utm_*`, `at_medium` o `at_campaign`. `clave_titulo` usa el título
en minúsculas y con espacios colapsados. Coincidir en cualquiera significa “ya
vista”. Si el enlace o el título es solo un marcador (`(sin enlace)` o
`(sin título)`), su clave es `None` y no se compara ni se añade a los
conjuntos: las noticias sin enlace no se confunden entre sí. Una noticia sin
ninguna de las dos claves no se puede deduplicar ni reconocer en el historial.
El historial puede contener `null` en las claves, y las entradas antiguas con
el marcador como texto no bloquean nada y caducan a los 180 días.

**Índice del historial:** `construir_radar` prepara una sola vez por ejecución
(`preparar_indice_historial`) los conjuntos de claves de enlace y título
(`historial.crear_indice`, para `esta_vista`) y la lista de entradas de las
últimas 48 h con su fecha interpretada, su medio y sus palabras distintivas ya
calculadas (para `historia_ya_entregada`), y lo comparte entre las fuentes. Sin
índice, ambas funciones recorren el historial como antes, con el mismo
resultado. Medido con un historial sintético de 10.800 entradas y 400
candidatas: unos 2,6 s sin índice (la comparación con cualquier categoría
encareció `historia_ya_entregada`) y 0,02 s con índice.

`--historial RUTA` cambia la carpeta (por defecto `datos/historial`);
`--sin-historial` no carga ni guarda; `--no-guardar` filtra pero no modifica.
`quitar_duplicadas()` limpia dentro de cada fuente; los conjuntos de enlaces y
títulos elegidos evitan repetir entre categorías.

**Misma historia (titulares distintos):** dos noticias de la misma categoría
(y, con las condiciones de más abajo, de categorías distintas) cuentan como la
misma historia si son de medios distintos (host del enlace, sin `www.`; en las
noticias de Google News, donde todas comparten `news.google.com`, el nombre de
la fuente, que es el medio real, comparado sin mayúsculas; el mismo medio nunca
coincide consigo mismo), se publicaron con menos de 48 h de diferencia y sus
titulares comparten al menos 2 palabras distintivas (`fuentes.palabras_clave`:
sin tildes, de 6 o más letras recortando plurales simples `-es` tras consonante
y `-s` final, además de `_PALABRAS_CORTAS_CLAVE` como `nba`, `curry`, `messi`,
`ibex`, `ps5`, `gta`, `gpt`, sin palabras vacías ni relleno genérico como
"league", "partido", "victoria", "temporada" o "modelo"; los números cuentan si
tienen 4 o más dígitos sin separador de millares, `20.000` = `20000`, y no son
un año). En el reparto por
turnos se queda la primera elegida y las demás se cuentan en `misma_historia`.
`historia_ya_entregada()` aplica la misma regla contra las entradas del
historial vistas en las últimas 48 h, de cualquier categoría, para que la
descartada no salga en la ejecución siguiente (se cuenta como `ya_vistas`).

**Entre categorías:** el reparto de cada categoría compara también con las
noticias ya elegidas en categorías anteriores de la misma ejecución (parámetro
`previas`), incluidas las de temas; la descartada cuenta en `misma_historia` de
su categoría y **gana la categoría que va primero en `config.json`**. Entre
categorías distintas (también contra el historial) se exige además una cobertura
mínima: las palabras compartidas deben ser al menos el 60 % de las del titular
con menos (`COBERTURA_MINIMA_ENTRE_CATEGORIAS`), para no agrupar fútbol y
baloncesto por vocabulario genérico ("resumen", "resultado"); el umbral salió de
solo 10 pares medidos. `--detalle` indica la categoría de la pareja cuando
difiere. Constantes: `PALABRAS_MISMA_HISTORIA`, `HORAS_MISMA_HISTORIA`,
`COBERTURA_MINIMA_ENTRE_CATEGORIAS` y `LONGITUD_MINIMA_PALABRA_CLAVE`.

## 7. Telegram
Credenciales: `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` en el entorno o en un
archivo local fuera del repositorio; los valores nunca se muestran.

Las noticias con imagen se envían como foto (sin tope en producción), y cada caption (y el texto completo que lo acompaña) empieza con el título de la categoría en negrita; ese encabezado cuenta dentro de los límites UTF-16. Si hay noticias ⭐ (`seguido`) sin imagen delante de fotos normales, salen primero en su orden exacto para que mantengan prioridad sin perder ninguna foto. Si el caption completo no cabe en
1.024 unidades UTF-16, se envía caption corto y el texto completo aparte. El
texto respeta 4.096 unidades visibles: si una noticia individual supera el límite, se recorta de forma segura por unidades UTF-16 (primero la descripción y, en extremo, el título) en lugar de cancelar el envío completo, y la paginación ` (i/n)` reserva margen propio. El resumen es opcional y no cuenta como entrega. `ejecutar_porra` corre aislada en su propio `try/except` para que un fallo inesperado en la porra nunca impida guardar el historial ya entregado; `fuentes.clave_enlace` devuelve `None` ante URLs malformadas.

Estado: **tests automáticos** y **ejecución real del usuario**. El usuario
ejecutó envíos reales: radar completo con 8 mensajes; baloncesto con 3 y fútbol
con 4, con fotos. Enviado correctamente según la salida del programa, ejecutado
por el usuario; aspecto visual de las fotos en el móvil sin confirmar.

## 8. GitHub Actions
- Workflow en `.github/workflows/radar.yml`, en producción en GitHub desde el 2026-11-20.
- Configuración general de GitHub Actions comprobada localmente: permisos `contents: write`, concurrencia `radar-noticias` sin cancelar, `checkout@v7`, `setup-python@v7`, Python 3.12 con caché de pip y tests previos.
- Horarios: un cron cada 20 minutos y `turnos.py` (ver sección 0). Donde más abajo se cite `EVENTO_CRON`, ahora decide `TURNO`.
- Manual: por defecto `simulacion` e `historial=no`; `produccion` e historial se eligen a mano. Programado: con `RADAR_PRODUCCION_ACTIVA=true` produce con `historial=si`; si no, queda desactivado. Los límites del workflow están en `RADAR_LIMITES` (`--max-categoria 10 --dias 2`). Sin `--imagenes`: cada noticia con imagen válida va como foto individual y solo las que no tienen imagen van agrupadas en texto (en la simulación del 2026-11-20, 32 fotos en una ejecución). Antes se usaba `--imagenes 2`, que dejaba casi todo en texto. Resultados de fútbol: la ejecución programada de las 07:17 añade `--resultados` (se reconoce por `github.event.schedule`, que llega al script como `EVENTO_CRON`); las de 15:17 y 23:17 no. En las manuales hay un input `resultados` (por defecto `no`). El argumento llega a los comandos como `$RADAR_RESULTADOS`, vacío cuando no toca (comprobado con tests estáticos; que `github.event.schedule` traiga exactamente `17 7 * * *` con `timezone` **sin verificar en GitHub**). Tendencias (2026-12-02): igual, pero solo en la ejecución programada de las 23:17 (`17 23 * * *`), con input manual `tendencias` (por defecto `no`) y argumento `$RADAR_TENDENCIAS` (tests estáticos; **sin verificar en GitHub**). Efeméride y porra (2026-12-02): solo en la de las 07:17, con inputs manuales `efemeride` y `porra` (por defecto `no`) y argumentos `$RADAR_EFEMERIDE` y `$RADAR_PORRA`. La porra solo se pasa en producción con historial: el comando añade `--porra-archivo "$GITHUB_WORKSPACE/historial-repo/datos/porra.json"` y el paso "Guardar historial en la rama" añade también `datos/porra.json` si existe; sin historial no se abren encuestas que luego no se podrían cerrar (tests estáticos; **sin verificar en GitHub**).
- Los valores externos (`inputs.modo`, `inputs.historial`, `vars.RADAR_PRODUCCION_ACTIVA`) llegan al paso "Determinar modo" por `env:` y se usan como `"$VARIABLE"`, sin insertarse en el script de bash (comprobado solo con tests estáticos; sin verificar en GitHub).
- Producción con `historial=si`: descarga (`fetch-depth: 1`) y valida la rama `historial` (la carpeta `datos/historial/` o el `datos/historial.json` antiguo, y `datos/porra.json` si existe; una línea ilegible es un aviso, un mes sin ninguna línea buena detiene el envío), envía por Telegram (capturando `stdout` en `$RUNNER_TEMP/radar.log` para resumir mensajes enviados, detalle de mensajes fallidos, fuentes con error, dormidas y avisos en `GITHUB_STEP_SUMMARY`) y sube el historial con commit y push sin force push. `Determinar modo` imprime y publica también `EVENTO_CRON` (`cron`). Sin historial: ejecuta `--sin-historial --no-guardar` y no descarga ni guarda. Si falla el guardado o el push, falla la ejecución. Si el radar falla tras entregar, se intenta guardar y después se marca el fallo. Sin noticias nuevas no se reescribe. Confirmado por ejecución real del usuario (2026-12-11, `17 23 * * *`): `github.event.schedule` coincide con el cron y activa `tendencias=si`, y el historial se persiste con commit en la rama `historial`. Las 4 fuentes alojadas en `*.substack.com` (`datos`) reciben `HTTP 403` desde los runners de GitHub Actions aunque responden bien en local.
- **Rama `historial`: creada y publicada (2026-11-20) con `datos/historial.json` vacío.**
- **Variable `RADAR_PRODUCCION_ACTIVA=true`: creada; las ejecuciones programadas producen.**
- **Primera ejecución manual en producción con `historial=si` (2026-11-20): los mensajes llegaron a Telegram según el usuario. Sin confirmar todavía que "Guardar historial" hiciera el commit en la rama `historial`.**

## 9. Comandos de uso y de pruebas
```powershell
.\.venv\Scripts\Activate.ps1
python noticias.py
python noticias.py "Real Madrid" --max 3
python noticias.py --categoria datos --dias 14
python noticias.py --telegram-simular --no-guardar
python noticias.py --no-guardar --sin-temas
python noticias.py --no-guardar --detalle
python noticias.py --telegram --imagenes 1
python noticias.py --telegram-simular --sin-historial --no-guardar --resultados
python noticias.py --categoria sorpresa --telegram-simular --no-guardar --tendencias
python noticias.py --telegram-simular --sin-historial --no-guardar --resultados --efemeride --porra
python comprobar_feeds.py
python diagnostico_contenido.py --categoria datos
python -B -m unittest discover -q
```

En pruebas del radar, usar `--no-guardar` para no alterar el historial. El envío
real necesita credenciales configuradas fuera del repositorio.

## 10. Decisiones técnicas vigentes
- Google News RSS por temas y feeds RSS/Atom directos, incluidos YouTube. Todo feed nuevo se prueba antes con `comprobar_feeds.py`.
- `bozo` solo invalida si hay error de red/HTTP o cero entradas. Las fechas no se inventan: sin fecha válida, la noticia se omite y se cuenta.
- Orden: antigüedad, fecha y después límites (las noticias de temas de Google News conservan el orden de relevancia del feed, salvo `temas_orden: "fecha"`). Por defecto `--max-fuente` 3 y `--max-categoria` 8. El `max` de una fuente anula `--max-fuente` solo para ella. `excluir` descarta por título o enlace sin distinguir mayúsculas.
- Gzip se descomprime antes de analizar. Campos en español (`titulo`, `enlace`, `fuente`, `fecha`, `categoria`, `tipo`, `idioma`, `descripcion`).
- Reparto por turnos para no premiar solo a la fuente que más publica.
- Temas del radar: la fuente de Google News de cada categoría se procesa con el mismo `procesar_fuente`, pero se reparte aparte y después de los directos (`repartir_por_turnos(..., previas=...)`), sin ocupar sus huecos. Se quita el sufijo " - Medio" del título (así coincide con el feed directo), la fuente pasa a ser el medio real y la descripción queda vacía.
- Cálculo y presentación separados; el recorte de descripción es de la presentación. Cargar historial no crea archivo ni carpeta; solo guardar.
- Filtros de contenido solo sobre título, enlace y categoría (no descripciones, por los textos de patrocinio); deliberadamente específicos, sin palabras genéricas como "oferta" o "gratis".
- Telegram: primer mensaje con sonido y el resto silenciosos, `link_preview_options`, errores sin URL ni token, límites UTF-16, fallback de foto y registro solo de noticias entregadas.

## 11. Limitaciones conocidas
- Cobertura parcial: faltan lint y typecheck; el radar y el modo temas tienen pruebas con mocks, pero ninguna contra la red. Sin filtros de relevancia; fuentes de IA pueden traer noticias fuera de tema.
- La detección de la misma historia es deliberadamente generosa (se prefirió agrupar sagas a perderlas): medido sobre 3.332 títulos reales, de 46 pares detectados unos 8 eran falsos positivos (nombres de equipo o persona compartidos por noticias distintas, crónica frente a noticia de fichaje). No detecta paráfrasis ni titulares que comparten una sola palabra. Se descartó bajar el mínimo a 5 letras: sobre esos títulos subía de 46 a 79 pares, casi todos falsos positivos ("Black Friday"). Admitir números como palabra clave no añadió pares en esa muestra, pero no se ha medido con más datos.
- Google News RSS no es una API oficial: puede limitar peticiones (en la simulación del 2026-11-16, una de cinco dio HTTP 429; la fuente de temas falla como aviso y cuenta como error, sin tumbar el radar), sus enlaces son redirecciones de `news.google.com` (sin verificar desde Telegram) y trae ruido (webs oficiales de clubes, medios menores). Ante un HTTP 429 de la fuente de temas se espera 10 s y se reintenta una vez (`ESPERA_REINTENTO_429`); no se informa por pantalla de que hubo reintento.
- Con una sola consulta `OR`, un tema puede dominar el feed de Google News (medido el 2026-11-19 en Baloncesto: de 100 entradas, Euroliga 37, NBA 33, Liga Endesa 16 y Real Madrid baloncesto 5; por fecha, NBA 7 de las 10 primeras) y la web oficial de un club ocupa muchos primeros puestos (5 de 10 en Fútbol). Opción estudiada y no implementada: una consulta por tema con reparto por turnos (14 peticiones en vez de 5, más riesgo de 429).
- Pendiente excluir directos/live blogs de otras fuentes (Sky ya excluye `/live/` y `/live-blog/`). Posible duplicación entre BBC Premier League y BBC Sport fútbol (atenuada con `max` 1 en BBC Sport fútbol). Pendiente prioridad por fuente o categoría.
- Los fallos de fuentes se avisan y se cuentan, pero no se reintentan (salvo el único reintento de la fuente de temas ante un 429). La salida depende de la red y del contenido cambiante de los feeds.
- No se comprueba que la URL de la imagen exista; solo que sea HTTPS válida y que su URL no declare un ancho pequeño.
- El aspecto visual de las fotos enviadas en el móvil no se ha confirmado.

## 12. Pendientes
0. Los envíos programados funcionan desde el 2026-12-22 por la noche (226 noticias en el historial el 2026-12-23) y Pages está activa. Falta mirar en Telegram cómo se ven secciones, fotos y quiz.
1. Historial: guardado comprobado en la rama `historial` (`datos/historial/2026-12.jsonl`).
2. Ajustar límites de volumen para producción (`--max-categoria`, `--dias`; fotos sin límite desde el 2026-11-20: valorar si son demasiados mensajes).
3. Revisar los canales de YouTube configurados.
4. Estadísticas de salud de fuentes: hecho como sección `salud_fuentes` (lunes por la mañana).
5. Filtros de relevancia y revisión de BBC (`excluir` ya cubre Shorts en las 4 fuentes de YouTube, directos en Sky, El Mundo y Marca, y `filtros.py` descarta directos/minuto a minuto).
6. Prioridad por fuente o categoría.
7. Decidir si los temas de Google News se consultan por separado (una petición por tema) para que uno no domine; ver sección 11.
8. Correo, resumen con IA, traducción y nuevas fuentes probadas.
9. Buscar una fuente abierta para la Liga Endesa y para la selección española de baloncesto (ESPN no tiene partidos; TheSportsDB da 403).
10. Valorar "españoles en Europa" (los 5 españoles NBA 2026-27 ya están en `seguidos`).
11. Probar la porra de verdad: que `sendPoll` funcione en el chat privado y que `stopPoll` devuelva el voto.

## 13. Propuestas (ideas aceptadas por el usuario, sin plan ni implementación)
Ninguna: todas las del 2026-12-02 se implementaron (ver sección 1).
