# Agente de noticias con esteroides

Bot personal de noticias en Python 3.12 (Windows, PowerShell) que manda boletines a Telegram tres veces al día desde GitHub Actions y publica una web estática. Copia "con esteroides" del proyecto `Agente_noticias`. El usuario es principiante: código sencillo, legible, con comentarios en español que expliquen el porqué.

## Entorno
- Usa el entorno `.venv` (`.venv\Scripts\python`). Si `python` no encuentra feedparser, dilo y no instales nada.
- Solo librería estándar y feedparser. No añadas dependencias: si algo parece necesitar una librería, recréalo en Python puro o en HTML/JS sin CDNs.
- APIs externas: solo públicas, gratuitas y sin clave.

## Forma de trabajar
- Por defecto, explica el plan y espera confirmación antes de editar. Si el usuario pide trabajo autónomo ("modo enjambre", "hazlo todo"), trabaja sin pedir confirmación en cada paso y resume al final.
- Una funcionalidad nueva = una sección en `secciones/` con su test. Así se puede trabajar en paralelo (varios agentes) sin tocar los mismos archivos.
- Lo que construye un agente lo valida otro distinto (tests + simulación real) antes de darlo por bueno.
- Informa de lo que has ejecutado de verdad y de lo que no has podido comprobar. No afirmes que algo funciona ni que una prueba se ha ejecutado sin haberlo hecho.
- Si hay un error, muéstralo tal cual. En modo autónomo, arréglalo si es tuyo; si no, detente y avisa.

## Secciones enchufables (`secciones/`)
- Contrato en `secciones/__init__.py`; ejemplo de referencia en `secciones/tiempo.py`; utilidades en `secciones/comun.py`; motor en `motor_secciones.py` (las descubre solo).
- Cada sección: `ID`, `TITULO`, `DESCRIPCION`, `MOMENTOS` (`manana`/`tarde`/`noche`), `ORDEN`, `DIAS_SEMANA` opcional y `generar(ctx)`, que devuelve `None` o `{"texto", "avisos", "imagen"?, "encuestas"?}` y nunca lanza excepciones.
- Escapa todo texto externo (`comun.escapar`) y los enlaces (`comun.enlace`). Datos estáticos en `datos_estaticos/<id>.json`, originales o de dominio público.
- Test obligatorio `test_seccion_<id>.py`, sin red (ctx falso). Si usa el reloj real, sus fechas deben calcularse desde hoy: el workflow ejecuta los tests antes de enviar y uno que caduque deja sin boletín.
- Prueba real: `python noticias.py --solo-secciones --secciones <id> --telegram-simular --momento manana`.

## Memoria del proyecto
- `AGENTS.md` contiene las instrucciones permanentes; `MEMORY.md` contiene el estado técnico y funcional actualizado, las decisiones, las pruebas, los problemas conocidos y los próximos pasos.
- Al comenzar una sesión de trabajo, consulta `MEMORY.md`. Antes de modificar código, revisa los archivos afectados y sus dependencias: no confíes solo en la memoria.
- Actualiza `MEMORY.md` cuando se complete una fase, cambie una decisión técnica, se incorpore una funcionalidad o se descubra un problema importante. Mantén separadas las funcionalidades implementadas, comprobadas, propuestas y pendientes. Mantenlo conciso.

## Seguridad
- No leas, imprimas ni pidas tokens, contraseñas o archivos `.env`. Los secretos viven fuera del proyecto (o en los secretos de GitHub).
- No incluyas tokens, contraseñas, claves API ni credenciales en ningún archivo versionado.
- No envíes mensajes reales (Telegram, correo): en pruebas usa siempre `--telegram-simular`. Leer APIs públicas para probar sí está permitido.
- En pruebas del radar usa `--no-guardar` (o `--sin-historial`) para no alterar `datos/historial/`.
- Git: solo cuando el usuario lo pida expresamente. Nunca `push --force` ni reescribir historia. El remoto es `https://github.com/Sha-dicar/agente_noticias_esteroides`.

## Estructura
- `noticias.py`: programa principal (modo temas, modo radar, `--secciones`, `--web`).
- `motor_secciones.py` + `secciones/`: boletín de secciones enchufables (`--secciones auto|todas|id1,id2`, `--listar-secciones`, `--solo-secciones`, `--momento`).
- `web.py`: web estática del periódico (portada, hemeroteca, feed Atom, minijuego) para GitHub Pages; `web_extras.py`: boletín, estadísticas y EPUB; `web_palabra.py`: juego diario de palabras.
- `turnos.py`: decide en el workflow si toca enviar el boletín de mañana, tarde o noche. `portada_telegram.py`: primer mensaje, con el índice enlazado.
- `fuentes.py`: descarga y normalización de feeds. `descripciones.py`, `filtros.py`, `presentacion.py`: limpieza, filtros y salida por terminal.
- `resultados.py`, `baloncesto.py`, `tendencias.py`, `efemerides.py`, `porra.py`, `seguidos.py`: extras históricos (`--resultados`, `--tendencias`, `--efemeride`, `--porra`, etiqueta ⭐).
- `formato_telegram.py`, `telegram_texto.py`, `telegram_envio.py`: mensajes y envío por Telegram (texto, fotos, encuestas y quiz).
- `historial.py`, `cache_feeds.py`: historial y caché HTTP (carpeta `datos/`, ignorada por Git; en Actions viven en la rama `historial`).
- `config.json`: categorías, temas, fuentes, `seguidos` y opciones de `secciones`. `comprobar_feeds.py` y `feeds_candidatos.txt`: diagnóstico. Todo feed nuevo se prueba con `comprobar_feeds.py` antes de entrar en `config.json`.
- `docs/decisiones.md`: decisiones. `MEMORY.md`: estado actual.
