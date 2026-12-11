# Instalar y arrancar

CribaEngine es un paquete de Python 3.11 que corre en tu equipo. No sube fotos a ningún sitio: lee tus fuentes, guarda el inventario en SQLite y sirve la app Criba en `127.0.0.1`.

## Instalar una versión publicada

Cada etiqueta `vX.Y.Z` publica el `.whl` en [GitHub Releases](https://github.com/littleGreen73/cribaengine/releases). Con [uv](https://docs.astral.sh/uv/):

```bash
uv tool install "cribaengine[fotos] @ https://github.com/littleGreen73/cribaengine/releases/download/v0.0.1/cribaengine-0.0.1-py3-none-any.whl"
criba --version
```

## Extras por módulo

El motor arranca siempre. Cada módulo solo se activa si lo pides en la configuración **y** está instalado su extra:

| Extra | Qué añade |
| :--- | :--- |
| `fotos` | Duplicados, casi iguales, ráfagas y borrosas (Pillow, pHash, HEIC) |
| `documentos` | Base para texto y OCR de PDF (fase 3) |
| `todo` | Todos los anteriores |

Un módulo pedido sin su extra aparece como «no instalado» en `criba estado` y en `GET /api/v1/capacidades`.

## Desde el código

```bash
git clone https://github.com/littleGreen73/cribaengine
cd cribaengine
uv sync --all-extras        # .venv con Python 3.11 y todo
uv run pytest               # tests
uv run criba serve          # motor en 127.0.0.1, puerto libre
```

Para desarrollar la app a la vez, clona [`criba`](https://github.com/littleGreen73/criba) al lado: el motor sirve la carpeta hermana `../criba/pwa` si no le indicas otra con `pwa_dir`.

## Abrir la app

Al arrancar, `criba serve` abre el navegador con un **enlace de un solo uso** que caduca a los 5 minutos. Al usarlo deja una cookie de sesión de 30 días, solo para `127.0.0.1`. Si cierras la pestaña, `criba abrir` pide al motor un enlace nuevo.

En un servidor sin navegador pon `abrir_navegador: false`: el enlace sale por la consola.
