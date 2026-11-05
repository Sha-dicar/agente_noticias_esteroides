# Agente personal de noticias

Proyecto de aprendizaje en Python: un radar personal que recopila noticias, análisis, vídeos y novedades técnicas de feeds RSS y Google News.

## Uso diario (Windows, PowerShell)

```powershell
cd "C:\Users\david\Documents\ProjectsIA\Agente_noticias"
.\.venv\Scripts\Activate.ps1
python noticias.py
```

## Ejemplos

```powershell
python noticias.py "Real Madrid" --max 3
python noticias.py --categoria datos --dias 14
python noticias.py --max-fuente 1 --max-categoria 3
python noticias.py --telegram-simular --no-guardar
python noticias.py --telegram --imagenes 1
```

## Telegram

- `--telegram-simular` muestra por pantalla los mensajes que se enviarían. No
  envía nada, no lee credenciales y no modifica el historial.
- `--telegram` envía de verdad usando la Bot API. En local, las credenciales se
  leen de `~/.telegramAPI/agente_noticias.env`; en GitHub Actions se leen de los
  secretos del repositorio. Ningún archivo de credenciales se versiona.
- `--imagenes N` limita cuántas noticias con foto se envían por categoría. Sin
  este argumento se envían todas las que tengan imagen válida; `0` desactiva las
  fotos.
- Las noticias con imagen se envían como foto. Si el texto no cabe en el caption
  de 1.024 unidades UTF-16 visibles, la foto lleva un caption corto y el texto
  completo se envía en un mensaje aparte.
- Los mensajes de texto respetan el límite visible de 4.096 unidades UTF-16. No
  se truncan ni se dividen noticias individuales que superen ese límite.
- Si Telegram rechaza una foto, se intenta enviar su texto completo. El
  historial solo registra las noticias cuyos mensajes necesarios se entregaron.

## GitHub Actions

El workflow `.github/workflows/radar.yml` ejecuta el radar a las 07:17, 15:17 y
23:17 (Europe/Madrid). GitHub puede retrasar la ejecución unos minutos. En
repositorios públicos, GitHub puede desactivar los workflows programados tras 60
días sin actividad en el repositorio.

- En ejecución manual, el modo por defecto es `simulacion`: no lee credenciales,
  no envía nada y no modifica el historial.
- El modo `produccion` solo se puede elegir a mano o activar para las ejecuciones
  programadas con la variable de repositorio `RADAR_PRODUCCION_ACTIVA=true`.
- Los secretos `TELEGRAM_BOT_TOKEN` y `TELEGRAM_CHAT_ID` se pasan solo al paso de
  envío real. No se usan en simulación ni en las pruebas.
- El historial persistente vive en la rama `historial`, en
  `datos/historial.json`. El workflow lo descarga antes del envío y lo sube
  después; no usa force push.
- Si el radar termina con errores, el workflow intenta guardar el historial
  entregado y después marca la ejecución como fallida.
- La rama `historial` debe existir antes del primer uso. El workflow no la crea.
- Si la rama está protegida, hay que permitir los pushes de GitHub Actions.
- El workflow debe estar en la rama por defecto para que se active la programación.

### Puesta en marcha

1. Crear la rama huérfana `historial` con `datos/historial.json`:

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

## Archivos

- `noticias.py`: programa principal (modo temas y modo radar).
- `fuentes.py`: descarga y normalización de feeds.
- `historial.py`: historial local de noticias vistas.
- `formato_telegram.py`: formato HTML y selección de fotos para Telegram.
- `telegram_texto.py`: conteo de texto visible en unidades UTF-16.
- `telegram_envio.py`: lectura de credenciales y envío a Telegram.
- `config.json`: categorías, temas y fuentes.
- `feeds_candidatos.txt` y `comprobar_feeds.py`: catálogo y diagnóstico de feeds.
- `docs/decisiones.md`: registro de decisiones.
- `MEMORY.md`: estado técnico y funcional del proyecto.

## Estado

Radar por categorías con historial, deduplicación, filtros y envío por Telegram
con imágenes. El envío real a Telegram está implementado y probado con mocks,
pero no se ha ejecutado contra Telegram. El workflow de GitHub Actions está
preparado, pero todavía no se ha ejecutado en GitHub.
