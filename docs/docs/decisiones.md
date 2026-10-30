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
- Cinco categorias: datos, ia_programacion, actualidad_finanzas, futbol, baloncesto.
- Cada fuente: nombre, url, idioma y tipo (actualidad, analisis, novedades, aprender).
- Nombres de campos en espanol (titulo, enlace, fuente, fecha, categoria, tipo, idioma, descripcion).

## Reglas
- Criterio funcional de `bozo`: solo es fallo si hay error de red/HTTP o cero entradas.
- Las fechas no se inventan. Las noticias sin fecha se omiten con un aviso.
- Orden: filtrar por antiguedad, ordenar por fecha y despues aplicar los limites.
- Limites: `--max-fuente` (3) y `--max-categoria` (8). Una fuente que falla no detiene las demas.
- Sin IA, duplicados ni historial de momento.

## Pendiente
- Duplicados exactos e historial local.
- Aplicar gzip tambien en `comprobar_feeds.py`.
- Deuda tecnica: la noticia conserva `published_parsed`/`updated_parsed` solo para reutilizar el filtro.
- Verificar que los canales de YouTube (MoureDev TV, midulive, Dot CSV Lab) son los deseados.
- Temas de Google News dentro de cada categoria.
- Quitar el "Leer" final de las descripciones de Marca.
- Relevancia estacional del baloncesto, traduccion, resumen con IA, correo/Telegram, X.

## Hecho (29 oct)
- Radar por categorias con 31 fuentes y 0 errores.
- Duplicados exactos dentro de una ejecucion (clave por enlace normalizado y por titulo).
- El feed de BBC Sport lista algunos enlaces dos veces.
- DeepMind devolvia gzip: el comprobador falla, noticias.py lo descomprime.
- Reparto por turnos entre fuentes (el orden por fecha premia a la que mas publica).

## Pendiente nuevo
- Canales de YouTube probablemente secundarios (midulive sin videos desde junio).
- Excluir Shorts de YouTube y directos de Sky Sports.
- Revisar si BBC Premier League repite BBC Sport futbol.
- Pendiente: prioridad por fuente o categoria (las fuentes economicas en espanol no entran en Actualidad).
- Pendiente: filtros de relevancia (Ars Technica IA trae noticias fuera de tema) y excluir live blogs de Sky.
