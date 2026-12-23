# Agente de noticias con esteroides

Proyecto de aprendizaje en Python: un radar personal que recopila noticias, análisis, vídeos y novedades técnicas de feeds RSS y Google News, y las manda a Telegram tres veces al día. La versión "con esteroides" añade unas 50 **secciones enchufables** (tiempo, luz, avisos, terremotos, cohetes, la ISS, GitHub, Hacker News, fútbol, F1, juegos gratis, quiz de Telegram, acertijos, refranes, análisis del propio radar…) y una **web estática** del periódico (portada, boletín con quiz, hemeroteca, estadísticas, EPUB semanal) publicada en GitHub Pages.

Solo librería estándar de Python y feedparser; todas las APIs son públicas, gratuitas y sin clave.

## Uso diario (Windows, PowerShell)

```powershell
cd "C:\Users\david\Documents\ProjectsIA\Agente_noticias_esteroides"
.\.venv\Scripts\Activate.ps1
python noticias.py
```

## Ejemplos

```powershell
python noticias.py "Real Madrid" --max 3
python noticias.py --categoria datos --dias 14
python noticias.py --max-fuente 1 --max-categoria 3
python noticias.py --telegram-simular --no-guardar
python noticias.py --telegram-simular --sin-historial --no-guardar --resultados --efemeride --porra
python noticias.py --telegram-simular --no-guardar --tendencias
python noticias.py --no-guardar --detalle
python noticias.py --telegram --imagenes 1
python -B -m unittest discover -q
```

## Secciones

```powershell
python noticias.py --listar-secciones
python noticias.py --solo-secciones --secciones tiempo,cielo --telegram-simular --momento noche
python noticias.py --telegram-simular --sin-historial --no-guardar --secciones auto --momento manana
python noticias.py --telegram-simular --sin-historial --no-guardar --secciones todas --web publico
```

- `--secciones auto` elige las del momento (`manana`, `tarde`, `noche`) y el día de la semana; `todas`, todas; o una lista de IDs.
- Opciones de cada sección en `config.json` → `secciones` → `<id>` (ciudades, comunidad, monedas, recordatorios…). `desactivadas` quita secciones de `auto` y `todas`.
- Crear una sección: copia `secciones/tiempo.py`, sigue el contrato de `secciones/__init__.py` y añade `test_seccion_<id>.py`. El motor la encuentra solo.

## Web

`--web CARPETA` genera la web (también `python web.py --salida publico`). El workflow la publica en GitHub Pages solo con la variable `RADAR_WEB_ACTIVA=true` y Pages activado (Settings > Pages > Source: **GitHub Actions**; necesita repositorio público o plan de pago).

## Telegram

- `--telegram-simular` muestra por pantalla los mensajes que se enviarían. No
  envía nada, no lee credenciales y no modifica el historial.
- `--telegram` envía de verdad usando la Bot API. En local, las credenciales se
  leen de `~/.telegramAPI/agente_noticias_esteroides.env`; en GitHub Actions se leen de los
  secretos del repositorio. Ningún archivo de credenciales se versiona.
- `--imagenes N` limita cuántas noticias con foto se envían por categoría. Sin
  este argumento se envían todas las que tengan imagen válida; `0` desactiva las
  fotos.
- Las noticias con imagen se envían como foto. Si el texto no cabe en el caption
  de 1.024 unidades UTF-16 visibles, la foto lleva un caption corto y el texto
  completo se envía en un mensaje aparte.
- Los mensajes de texto respetan el límite visible de 4.096 unidades UTF-16. Si
  una noticia individual supera ese límite, se recorta de forma segura por
  unidades UTF-16 para no cancelar el resto del envío.
- Si Telegram rechaza una foto, se intenta enviar su texto completo. El
  historial solo registra las noticias cuyos mensajes necesarios se entregaron.

## GitHub Actions

El workflow `.github/workflows/radar.yml` comprueba cada 20 minutos si toca
enviar: boletín de mañana desde las 07:15, de tarde desde las 15:15 y de noche
desde las 23:15 (Europe/Madrid), una sola vez cada uno (`turnos.py`). En
repositorios públicos, GitHub puede desactivar los workflows programados tras 60
días sin actividad en el repositorio.

- En ejecución manual, el modo por defecto es `simulacion`: no lee credenciales,
  no envía nada y no modifica el historial.
- El modo `produccion` solo se puede elegir a mano o activar para las ejecuciones
  programadas con la variable de repositorio `RADAR_PRODUCCION_ACTIVA=true`.
- Los secretos `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` se pasan solo al paso de
  envío real. No se usan en simulación ni en las pruebas.
- El historial persistente vive en la rama `historial`, en la
  carpeta `datos/historial/`, con un archivo por mes (`2026-12.jsonl`) y una
  noticia por línea. El workflow la descarga antes del envío y la sube después;
  no usa force push. Se cargan los últimos 180 días; los meses anteriores se
  conservan. Un `datos/historial.json` antiguo se sigue leyendo.
- Si el radar termina con errores, el workflow intenta guardar el historial
  entregado y después marca la ejecución como fallida.
- La rama `historial` debe existir antes del primer uso. El workflow no la crea.
- Si la rama está protegida, hay que permitir los pushes de GitHub Actions.
- El workflow debe estar en la rama por defecto para que se active la programación.

### Puesta en marcha

1. Crear la rama huérfana `historial` con un `datos/historial.json` vacío (el
   radar crea después la carpeta `datos/historial/`):

   ```json
   {
     "version": 1,
     "noticias": []
   }
   ```

2. Añadir los secretos `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` en
   Settings > Secrets and variables > Actions.
3. Ejecutar el workflow a mano en modo `simulacion`.
4. Configurar `RADAR_PRODUCCION_ACTIVA=true` solo cuando se quiera activar el
   envío programado.
5. (Opcional) Publicar la web: activar GitHub Pages con origen "GitHub Actions"
   (repositorio público o plan de pago) y crear la variable `RADAR_WEB_ACTIVA=true`.

## Archivos

- `motor_secciones.py` y `secciones/`: boletín de secciones enchufables (contrato en `secciones/__init__.py`, utilidades en `secciones/comun.py`, datos estáticos en `datos_estaticos/`).
- `web.py` y `web_extras.py`: web estática, estadísticas SVG, EPUB y manifest.

- `noticias.py`: programa principal y orquestador (modo temas y modo radar).
- `configuracion.py`: carga y validación de `config.json`.
- `deduplicacion.py`: deduplicación exacta, detección de misma historia e índice del historial.
- `fuentes.py`: descarga (timeout, gzip acotado) y normalización de feeds RSS/Atom y Google News.
- `descripciones.py`, `filtros.py` y `presentacion.py`: limpieza de descripciones, filtros de contenido y salida por terminal.
- `resultados.py` y `baloncesto.py`: resultados de fútbol, selección española, Real Madrid en Euroliga y noche NBA (`--resultados`).
- `seguidos.py`: jugadores y equipos seguidos de `config.json` (etiqueta ⭐ y estadísticas NBA).
- `tendencias.py`: búsquedas en tendencia en España de Google Trends (`--tendencias`).
- `efemerides.py`: efeméride de deporte o tecnología de Wikipedia (`--efemeride`).
- `porra.py`: porra semanal en 3 temáticas (Euroliga Real Madrid, Premier League y Resto) con estadísticas diferenciadas (`--porra`, estado en `datos/porra.json`).
- `historial.py`: historial local de noticias vistas (`datos/historial/`, un archivo por mes).
- `formato_telegram.py`, `telegram_texto.py` y `telegram_envio.py`: formato HTML, conteo UTF-16 y envío por Bot API.
- `config.json`: seguidos, 8 categorías, temas y 53 fuentes.
- `feeds_candidatos.txt`, `comprobar_feeds.py` y `diagnostico_contenido.py`: catálogo y herramientas de diagnóstico.
- `docs/decisiones.md` y `MEMORY.md`: registro de decisiones y estado técnico actualizado.

## Estado

Versión con esteroides en producción: envíos y GitHub Pages funcionando desde el 2026-12-22. Base heredada: en producción con GitHub Actions 3 veces al día (desde las 07:15, 15:15 y 23:15 Europe/Madrid), con entrega a Telegram, persistencia en la rama `historial`, concurrencia controlada por host, extras diarios (`--resultados`, `--tendencias`, `--efemeride`) y porra semanal en 3 temáticas (`--porra`). Suite unitaria con mocks en `test_*.py`.
