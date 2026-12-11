# Changelog

Todos los cambios de CribaEngine. Formato de [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/)
y versiones [semver](https://semver.org/lang/es/). Cada etiqueta `vX.Y.Z` publica el `.whl` en GitHub Releases.

## [Sin publicar]

## [0.0.1] - 2026-12-11

Fase 0 de Criba.

### Añadido
- Configuración en `config.yaml` con `CRIBA_*` por encima, errores en español con la línea (T-002).
- Módulos `fotos`, `documentos` y `consolidacion` con sus extras de instalación (T-003).
- `config.example.yaml` con todas las opciones comentadas (T-004).
- Tabla `sesiones` para el acceso de la PWA (T-005).
- CI con ruff y pytest en Ubuntu, macOS y Windows; publicación al etiquetar (T-006, T-007).
- API `/api/v1` en español con errores `{codigo, mensaje}` (T-008).
- `GET /api/v1/capacidades`: la licencia decide la edición CribaLocal o CribaPro (T-009).
- Comando `criba` (estado, indexar, buscar, abrir, cribar…) con `python -m cribaengine` como envoltorio (T-014).
- Acceso a la PWA con enlace de un solo uso (5 min) y cookie de sesión; `motor.json` para
  `criba abrir`, que se borra también al cerrar con SIGTERM (T-010).
- El motor sirve la PWA de Criba (tema Software Factory, sin fuentes externas) (T-011).
- Criba de un Takeout: duplicados exactos y casi iguales, ráfagas, borrosas, capturas y
  WhatsApp, con informe HTML y CSV de decisiones (`criba cribar`).

### Cambiado
- Tablas de la base de datos en español, con migración y sin perder datos (T-005).

## [0.0.0] - 2026-10-29

### Añadido
- Código heredado del backend de PhotonLocal (T-101…T-107): API local con token, trabajos con
  progreso SSE, SQLite con migraciones, ingesta de Takeout y de Google Drive sin descargas,
  OAuth de Google con las credenciales en el almacén seguro del sistema.
