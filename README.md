# CribaEngine

Motor **local-first** de la familia **Criba**: un paquete Python con una API local que indexa, busca, detecta duplicados, gestiona la cuarentena y habla con las fuentes (Google Drive, Takeout, Apple Fotos, carpetas). La app (una PWA con las ediciones CribaLocal y CribaPro) vive en el repo [`criba`](https://github.com/littleGreen73/criba) y depende de este paquete en una versión fija.

> **Estado:** `v0.0.1`, fase 0 de Criba cerrada el 11/12/2026: configuración en `config.yaml`, extras `fotos` y `documentos`, API `/api/v1` en español, `GET /capacidades`, comando `criba`, acceso de la PWA con enlace de un solo uso y CI en Ubuntu, macOS y Windows. El código de partida viene del backend de PhotonLocal (T-101…T-107).

Guías: [instalar y arrancar](docs/instalar.md) · [el comando `criba`](docs/comando-criba.md) · [configuración](docs/configuracion.md) · [cambios](CHANGELOG.md). También en la [web de documentación](https://littlegreen73.github.io/cribaengine/).

## Qué hay ya

| Módulo | Qué hace |
| :--- | :--- |
| `cribaengine/api/` | API local en `/api/v1`, en español y con errores `{codigo, mensaje}`: `/estado`, `/capacidades`, `/trabajos` (avance en directo por SSE), `/ingesta`, `/criba-local` (análisis de fotos local) y `/fuentes/google`. Token por sesión en todas las rutas; la descripción está en `/api/v1/openapi.json`. Sirve también la PWA en la raíz |
| `cribaengine/photos/` | `criba cribar`: duplicados, casi iguales, ráfagas, borrosas, capturas y WhatsApp de un Takeout, con informe HTML |
| `cribaengine/cli.py` | El comando `criba` (`serve`, `abrir`, `estado`, `indexar`, `cribar`, `google …`) |
| `cribaengine/core/` | Ajustes (`CRIBA_*`), logs, SQLite con migraciones, modelos, repositorios, trabajos en segundo plano y almacén de secretos (`keyring`) |
| `cribaengine/sources/` | Takeout (ZIP o carpeta, con las fechas de los `.json`), Google Drive sin descargas (MD5, paginación, reintentos) y OAuth de Google |

## Desarrollo

Requisito: [uv](https://docs.astral.sh/uv/). Instala por su cuenta el Python 3.11 del proyecto.

```bash
uv sync --all-extras    # .venv con Python 3.11 y todas las dependencias
uv run pytest           # tests
uv run criba serve      # motor en 127.0.0.1, puerto libre, y abre la app
uv run criba estado
```

`serve` escribe en stdout una línea JSON con el puerto (y el token, si no se pasó por entorno). Todas las rutas piden ese token: cabecera `Authorization: Bearer <token>`, o `?token=` para SSE.

### Contrato CribaLocal

Con el módulo `fotos` instalado y activo, la PWA puede lanzar un análisis local:

* `POST /api/v1/criba-local/analisis` con `{"rutas":["<carpeta>","<takeout.zip>"]}` devuelve `202` y el trabajo estándar `{id,tipo,estado,avance,...}`. Solo acepta carpetas existentes o ZIP legibles, no permite elegir una carpeta de salida y no devuelve las rutas de origen en `parametros`.
* Consulta avance con `GET /api/v1/trabajos/{id}` o `GET /api/v1/trabajos/{id}/eventos`; este último emite SSE `trabajo.avance` y `trabajo.terminado`. Para EventSource se puede autenticar mediante cookie de sesión o `?token=`.
* Al terminar, `GET /api/v1/criba-local/{id}/resultados` devuelve `{trabajo_id,resumen,archivos}`. `archivos` enlaza `informe.html`, `criba.csv` y `resumen.json`; sus rutas son de solo lectura y las miniaturas del informe se sirven desde `.../archivos/miniaturas/{nombre}`.
* Los archivos solo se descargan para un trabajo CribaLocal terminado, por su ID y mediante nombres permitidos. Se guardan en `<CRIBA_DATA_DIR>/criba-local/{id}`. Todas las rutas requieren el token Bearer o la cookie local de sesión. El análisis no mueve ni borra originales.

| Variable | Uso | Por defecto |
| :--- | :--- | :--- |
| `CRIBA_TOKEN` | Token de la sesión | Aleatorio en cada arranque |
| `CRIBA_PORT` | Puerto | `0` (libre) |
| `CRIBA_DATA_DIR` | Base de datos y logs | `~/Library/Application Support/Criba` (macOS) · `%LOCALAPPDATA%\Criba` (Windows) |
| `CRIBA_LOG_LEVEL` | Nivel de log | `INFO` |

Las credenciales de Google van al almacén seguro del sistema con el servicio `Criba`. Las que se guardaron como `PhotonLocal` se pasan solas al nombre nuevo la primera vez que se leen.

## Documentación

Vive en la bóveda Obsidian, fuera de este repo: `PROYECTOS/bovedas Conocimiento/Criba-vault/`. Allí están la propuesta (`PROP-02-Criba-Propuesta`), los principios, las decisiones (`DEC-02`), la BITÁCORA y el wiki.

## Convenciones

* **Ramas:** `feat/T-xxx-slug`, `fix/…`, `chore/…`.
* **Commits:** `tipo(T-xxx): …` y `Closes #N`.
* **Versiones:** semver con etiqueta `vX.Y.Z` y CHANGELOG.
* **Finales de línea:** LF (`.gitattributes`).
* **Secretos:** nunca en el repo.
