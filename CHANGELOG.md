# Changelog

Todos los cambios de CribaEngine. Formato de [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/)
y versiones [semver](https://semver.org/lang/es/). Cada etiqueta `vX.Y.Z` publica el `.whl` en GitHub Releases.

## [Sin publicar]

Fase 0 de Criba. Se publicará como `v0.0.1`.

### Añadido
- Configuración en `config.yaml` con `CRIBA_*` por encima, errores en español con la línea (T-002).
- Módulos `fotos`, `documentos` y `consolidacion` con sus extras de instalación (T-003).
- `config.example.yaml` con todas las opciones comentadas (T-004).
- Tabla `sesiones` para el acceso de la PWA (T-005).
- CI con ruff y pytest en Ubuntu, macOS y Windows; publicación al etiquetar (T-006, T-007).

### Cambiado
- Tablas de la base de datos en español, con migración y sin perder datos (T-005).

## [0.0.0] - 2026-10-29

### Añadido
- Código heredado del backend de PhotonLocal (T-101…T-107): API local con token, trabajos con
  progreso SSE, SQLite con migraciones, ingesta de Takeout y de Google Drive sin descargas,
  OAuth de Google con las credenciales en el almacén seguro del sistema.
