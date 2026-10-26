# PhotonLocal

App de escritorio para macOS (Apple Silicon) que **limpia la fototeca de Apple Fotos/iCloud** (duplicados, similares, borrosas, vídeos pesados) y **migra fotos desde Google** (Google Drive en vivo y Google Fotos por Takeout) a Apple Fotos, analizándolas antes. Todo se procesa en local; la IA opcional corre en Ollama.

> **Estado:** Fase 0 · Cimientos. Todavía no hay código funcional.

## Estructura

```text
PhotonLocal/
├── app/                        # Tauri v2 + React + TypeScript + Tailwind (interfaz HIG)
│   ├── src/                    # components/, screens/, api/ (cliente HTTP + SSE), styles/
│   └── src-tauri/              # Ventana nativa, sidecar del backend, permisos de macOS
└── backend/                    # Python 3.12 + FastAPI (sidecar en 127.0.0.1)
    ├── photonlocal/
    │   ├── api/                # Rutas FastAPI
    │   ├── core/               # Base de datos SQLite, jobs, ajustes, modelos
    │   ├── sources/            # Google Takeout y Google Drive
    │   ├── engine/             # SHA-256, pHash, nitidez, agrupación, selección
    │   ├── photos/             # Puente con Apple Fotos (real en macOS + simulado)
    │   └── ai/                 # Ollama, etiquetado, chat, Apple Vision
    └── tests/                  # fixtures/ = dataset de prueba
```

## Documentación

La documentación del proyecto vive en la bóveda Obsidian, fuera de este repositorio: `PROYECTOS/bovedas Conocimiento/PhotonLocal-vault/`.

| Documento | Contenido |
| :--- | :--- |
| `00_STATUS_CLIENTE.md` | Fases, horas, deadlines y riesgos |
| `02_Requisitos_y_Consultoria/REQ-01-PhotonLocal-Requisitos.md` | Requisitos funcionales y criterios de aceptación |
| `03_Arquitectura_y_Codigo/TEC-01-PhotonLocal-Planificacion.md` | Arquitectura, decisiones (ADR) y tareas T-xxx |
| `03_Arquitectura_y_Codigo/BITACORA.md` | Backlog y registro de cambios |

## Convenciones

* **Ramas:** `feat/T-xxx-slug` (una por tarea de TEC-01).
* **Commits:** `feat(T-xxx): …`, `fix(T-xxx): …`, `docs: …`, `chore: …`.
* **Finales de línea:** LF en el repositorio (`.gitattributes`); se trabaja desde Windows y desde el Mac.
* **Secretos:** nunca en el repo. Las credenciales de Google van al Llavero de macOS.

## Desarrollo

Instrucciones de entorno pendientes de las tareas T-006 (Mac) y T-007 (Windows).
