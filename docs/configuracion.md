# Configuración

Sin fichero de configuración el motor ya funciona con valores por defecto. Para cambiarlos, copia [`config.example.yaml`](https://github.com/littleGreen73/cribaengine/blob/main/config.example.yaml) como `config.yaml` en la carpeta de datos:

| Sistema | Carpeta de datos |
| :--- | :--- |
| Windows | `%LOCALAPPDATA%\Criba\` |
| macOS | `~/Library/Application Support/Criba/` |
| Linux | `~/.local/share/Criba/` |

O indica otra ruta con `CRIBA_CONFIG`. Si el fichero tiene un error, el motor lo dice en español con la línea.

## Orden de prioridad

1. Variables de entorno `CRIBA_<OPCIÓN>`. Las anidadas, con doble guion bajo: `CRIBA_UMBRALES__PHASH_DISTANCIA=8`.
2. `config.yaml`.
3. Valores por defecto.

## Opciones

| Opción | Qué hace | Por defecto |
| :--- | :--- | :--- |
| `perfil` | `personal` (CribaLocal) o `pro` (CribaPro, con licencia) | `personal` |
| `modulos.fotos` | Fotos y vídeos. Necesita el extra `fotos` | `true` |
| `modulos.documentos` | Texto y OCR de documentos. Extra `documentos` | `false` |
| `modulos.consolidacion` | Familias de documentos. Extra `documentos` | `false` |
| `umbrales.phash_distancia` | Distancia máxima de pHash (0-64) para fotos casi iguales | `6` |
| `umbrales.casi_duplicado` | Similitud mínima (0-1) para casi duplicados | `0.95` |
| `umbrales.radio_gps_m` | Radio para agrupar por lugar | `500` |
| `umbrales.retencion_cuarentena_dias` | Días en cuarentena antes de proponer el borrado | `90` |
| `host` · `port` | Solo `127.0.0.1`; `0` es un puerto libre en cada arranque | `127.0.0.1` · `0` |
| `data_dir` · `cache_dir` | Base de datos y registros · copias temporales y miniaturas | Las del sistema |
| `abrir_navegador` | Abrir la app al arrancar | `true` |
| `pwa_dir` | Carpeta de la PWA | `../criba/pwa` |
| `log_level` | `DEBUG`, `INFO`, `WARNING` o `ERROR` | `INFO` |

## Lo que no va en el fichero

* **Token de sesión:** lo genera el motor al arrancar o se pasa con `CRIBA_TOKEN`.
* **Licencia:** por entorno. En la fase 0 solo existe la de desarrollo: `CRIBA_MODO_DESARROLLO=1 CRIBA_LICENCIA=desarrollo-pro`.
* **Credenciales de Google:** en el Llavero (macOS) o el Administrador de credenciales (Windows).
