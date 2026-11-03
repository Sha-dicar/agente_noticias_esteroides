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
- `--telegram` envía de verdad usando la Bot API. Las credenciales se leen de
  `~/.telegramAPI/agente_noticias.env`; el archivo no se versiona.
- `--imagenes N` limita cuántas noticias con foto se envían por categoría. Sin
  este argumento se envían todas las que tengan imagen válida; `0` desactiva las
  fotos.
- Las noticias con imagen se envían como foto. Si el texto no cabe en el caption
  de 1.024 caracteres, la foto lleva un caption corto y el texto completo se
  envía en un mensaje aparte.
- Los mensajes de texto respetan el límite visible de 4.096 unidades UTF-16. No
  se truncan ni se dividen noticias individuales que superen ese límite.
- Si Telegram rechaza una foto, se intenta enviar su texto completo. El
  historial solo registra las noticias cuyos mensajes necesarios se entregaron.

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
pero no se ha ejecutado contra Telegram.
