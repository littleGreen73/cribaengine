# CribaEngine

Motor **local-first** de la familia **Criba**: un paquete Python con una API local que indexa, busca, detecta duplicados, gestiona la cuarentena y habla con las fuentes (Google Drive, Takeout, Apple Fotos, carpetas). La app (una PWA con las ediciones CribaLocal y CribaPro) vive en el repo [`criba`](https://github.com/littleGreen73/criba) y depende de este paquete en una versión fija.

> **Estado:** pre-0.1. El código viene del backend de PhotonLocal (tareas T-101…T-107), que pasó a ser CribaLocal el 29/10/2026. La fase 0 de Criba (`GET /capacidades`, API `/api/v1` en español, proceso de indexado aparte, extras `fotos` y `documentos`, CI y `v0.0.1`) está pendiente.

## Qué hay ya

| Módulo | Qué hace |
| :--- | :--- |
| `cribaengine/api/` | API local en `/api/v1`, en español y con errores `{codigo, mensaje}`: `/estado`, `/trabajos` (avance en directo por SSE), `/ingesta` y `/fuentes/google`. Token por sesión en todas las rutas; la descripción está en `/api/v1/openapi.json` |
| `cribaengine/core/` | Ajustes (`CRIBA_*`), logs, SQLite con migraciones, modelos, repositorios, trabajos en segundo plano y almacén de secretos (`keyring`) |
| `cribaengine/sources/` | Takeout (ZIP o carpeta, con las fechas de los `.json`), Google Drive sin descargas (MD5, paginación, reintentos) y OAuth de Google |

## Desarrollo

Requisito: [uv](https://docs.astral.sh/uv/). Instala por su cuenta el Python 3.11 del proyecto.

```bash
uv sync                              # .venv con Python 3.11 y las dependencias
uv run pytest                        # tests
uv run python -m cribaengine serve   # servidor local en 127.0.0.1, puerto libre
uv run python -m cribaengine google status
```

`serve` escribe en stdout una línea JSON con el puerto (y el token, si no se pasó por entorno). Todas las rutas piden ese token: cabecera `Authorization: Bearer <token>`, o `?token=` para SSE.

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
