# Agente personal de noticias

Proyecto de aprendizaje en Python 3.12 (Windows, PowerShell). El usuario es principiante: código sencillo, legible, con comentarios en español que expliquen el porqué.

## Entorno
- Usa el entorno `.venv`. Si el comando `python` no encuentra feedparser, dilo y no instales nada.
- Solo librería estándar y feedparser. No añadas dependencias sin pedirlo.

## Forma de trabajar
- Primero explica el plan y espera confirmación antes de editar.
- Cambia solo los archivos que la tarea indica, salvo actualizar `MEMORY.md` cuando el cambio deje su información desactualizada. Una funcionalidad por tarea.
- Informa de lo que has ejecutado de verdad y de lo que no has podido comprobar. No afirmes que algo funciona ni que una prueba se ha ejecutado sin haberlo hecho.
- Si hay un error, muéstralo tal cual y detente sin arreglos no pedidos.

## Memoria del proyecto
- `AGENTS.md` contiene las instrucciones permanentes; `MEMORY.md` contiene el estado técnico y funcional actualizado, las decisiones, las pruebas, los problemas conocidos y los próximos pasos.
- Al comenzar una sesión de trabajo, consulta `MEMORY.md` para conocer el estado actual del proyecto.
- Antes de modificar código, revisa también los archivos concretos afectados y sus dependencias relevantes. No confíes exclusivamente en la memoria.
- Usa `MEMORY.md` como referencia de contexto, no como sustituto del código real.
- Actualiza `MEMORY.md` cuando se complete una fase relevante, cambie una decisión técnica, se incorpore una funcionalidad o se descubra un problema importante.
- Mantén separadas las funcionalidades implementadas, las comprobadas, las propuestas y las pendientes.
- Si una modificación de código deja desactualizada información de `MEMORY.md`, actualízala en la misma tarea cuando corresponda.
- Mantén `MEMORY.md` conciso y evita registrar cambios triviales que no aporten contexto futuro.

## Seguridad
- No leas, imprimas ni pidas tokens, contraseñas o archivos `.env`. Los secretos viven fuera del proyecto.
- No incluyas tokens, contraseñas, claves API ni credenciales en `MEMORY.md` ni en ningún otro archivo versionado.
- No envíes mensajes reales (Telegram, correo) ni hagas operaciones externas: usa siempre el modo de simulación.
- En pruebas del radar usa `--no-guardar` para no alterar `datos/historial.json`.
- No ejecutes comandos de Git: los hace el usuario.

## Estructura
- `noticias.py`: programa principal (modo temas y modo radar).
- `fuentes.py`: descarga y normalización de feeds.
- `descripciones.py`, `filtros.py` y `presentacion.py`: limpieza de descripciones, filtros de contenido y salida por terminal del radar.
- `resultados.py`: resultados de fútbol del día anterior (`--resultados`).
- `tendencias.py`: búsquedas en tendencia en España de Google Trends (`--tendencias`).
- `efemerides.py`: efeméride de deporte o tecnología de la Wikipedia (`--efemeride`).
- `baloncesto.py`: Real Madrid en la Euroliga y noche NBA de los seguidos (dentro de `--resultados`).
- `seguidos.py`: jugadores y equipos seguidos de `config.json` (etiqueta ⭐).
- `porra.py`: encuestas de la porra en Telegram (`--porra`; estado en `datos/porra.json`).
- `formato_telegram.py`, `telegram_texto.py` y `telegram_envio.py`: mensajes y envío por Telegram.
- `historial.py`: historial local (carpeta `datos/`, ignorada por Git).
- `config.json`: categorías, temas y fuentes. `comprobar_feeds.py` y `feeds_candidatos.txt`: diagnóstico.
- `docs/decisiones.md`: decisiones del proyecto.
- `MEMORY.md`: estado técnico y funcional actualizado del proyecto; se consulta al empezar y se actualiza cuando cambia el estado.
- Todo feed nuevo debe probarse con `comprobar_feeds.py` antes de entrar en `config.json`.