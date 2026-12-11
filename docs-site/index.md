---
title: CribaEngine
description: Motor local-first de Criba. Indexa, detecta duplicados, gestiona la cuarentena y habla con Google Drive, Takeout y Apple Fotos.
---
<div class="hero">
  <picture class="hero-brujula"><source srcset="assets/marca/rumbo-norte-brujula-oscuro.svg" media="(prefers-color-scheme: dark)"><img src="assets/marca/rumbo-norte-brujula-claro.svg" alt="" width="120" height="120"></picture>
  <span class="pill">v0.0.1 · Python 3.11</span>
  <h1>CribaEngine</h1>
  <p class="lead">El motor de Criba. Corre en tu equipo, lee tus fuentes de fotos y aparta lo que sobra sin sacar nada de casa.</p>
  <div class="flow" aria-label="Qué hace el motor">
    <span>Fuentes</span><i>→</i><span>Inventario en SQLite</span><i>→</i><span>Duplicados</span><i>→</i><span>Cuarentena</span><i>→</i><span>API local</span>
  </div>
</div>

<div class="cards">
  <a class="card" href="docs/instalar.html"><b>Instalar y arrancar</b><small>Versión publicada o desde el código, extras por módulo y cómo se abre la app.</small></a>
  <a class="card" href="docs/comando-criba.html"><b>El comando criba</b><small>serve, abrir, estado, indexar, cribar y la cuenta de Google.</small></a>
  <a class="card" href="docs/configuracion.html"><b>Configuración</b><small>config.yaml, variables CRIBA_* y qué no va en el fichero.</small></a>
  <a class="card" href="CHANGELOG.html"><b>Cambios</b><small>Qué trae cada versión, desde la v0.0.1 de la fase 0.</small></a>
  <a class="card" href="README.html"><b>README del repositorio</b><small>Qué hay ya, cómo arrancar el servidor local, variables de entorno y convenciones.</small></a>
  <a class="card" href="https://littlegreen73.github.io/criba/"><b>App Criba</b><small>La PWA que sirve el motor, con las ediciones CribaLocal y CribaPro.</small></a>
</div>

## Qué hay ya

| Módulo | Qué hace |
| :--- | :--- |
| `cribaengine/api/` | API local en `/api/v1`, en español: `/estado`, `/capacidades`, `/trabajos` (avance por SSE), `/ingesta` y `/fuentes/google`, con token por sesión. Sirve la PWA en la raíz |
| `cribaengine/photos/` | `criba cribar`: duplicados, casi iguales, ráfagas, borrosas, capturas y WhatsApp de un Takeout |
| `cribaengine/core/` | Ajustes, logs, SQLite con migraciones, modelos, repositorios, trabajos en segundo plano y almacén de secretos |
| `cribaengine/sources/` | Takeout (ZIP o carpeta, con las fechas de los `.json`), Google Drive sin descargas y OAuth de Google |

## Empezar

```bash
uv sync --all-extras    # .venv con Python 3.11 y todas las dependencias
uv run pytest           # tests
uv run criba serve      # motor en 127.0.0.1 y abre la app
```
