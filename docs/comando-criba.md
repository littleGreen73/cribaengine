# El comando `criba`

Todo se maneja con un solo comando. `python -m cribaengine` hace lo mismo.

| Orden | Qué hace |
| :--- | :--- |
| `criba serve` | Arranca el motor en `127.0.0.1` y abre la app |
| `criba abrir` | Abre la app con un enlace nuevo si el motor ya está en marcha |
| `criba estado [--json]` | Versión, edición, módulos y base de datos. Con `--json`, para un parte de soporte |
| `criba indexar <ruta…>` | Indexa un Takeout (ZIP o carpeta) o `drive [carpeta]` |
| `criba buscar <texto>` | Búsqueda por contenido (llega en la fase 2) |
| `criba cribar <ruta…> --salida <carpeta>` | Propone qué fotos apartar de un Takeout. **No borra nada** |
| `criba google client <json>` | Importa el cliente OAuth de Google |
| `criba google connect` · `status` · `disconnect` | Conecta, muestra o revoca la cuenta |
| `criba google quota` · `folders [id]` | Espacio usado y carpetas de Drive |

## `criba serve`

Escribe en stdout una línea JSON para quien lo lance:

```json
{"event": "ready", "host": "127.0.0.1", "port": 54321, "token": "…"}
```

El token solo aparece si lo generó el motor; si lo pasaste con `CRIBA_TOKEN`, ya lo conoces. La API pide ese token en `Authorization: Bearer <token>` (o `?token=` en SSE). Mientras está en marcha deja `motor.json` en la carpeta de datos para `criba abrir`, y lo borra al parar, también con Ctrl+C o SIGTERM.

## `criba cribar`

Revisa uno o varios Takeout de Google Fotos y marca:

* **Duplicados exactos** (mismo SHA-256), aunque estén en álbumes distintos.
* **Casi iguales** (pHash a distancia 6 o menos) y **ráfagas** (3 segundos o menos entre fotos).
* **Borrosas** (varianza del laplaciano por debajo de `--nitidez-min`, 40 por defecto).
* **Capturas de pantalla** y fotos de **WhatsApp**.

De cada grupo propone quedarse con la mejor (más píxeles, más nítida, editada, más pesada). En `--salida` deja `criba.csv`, `resumen.json` e `informe.html` con miniaturas y un botón para descargar `decisiones.csv`. Si se corta, al relanzarla sigue donde iba. `--procesos N` fija cuántos núcleos usa.

## Google

El cliente OAuth es de tipo «aplicación de escritorio». Mientras la app de Google esté en modo *Testing*, la sesión caduca a los 7 días y hay que volver a hacer `criba google connect`. Las credenciales van al almacén seguro del sistema con el servicio `Criba`.
