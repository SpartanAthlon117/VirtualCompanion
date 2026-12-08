# MEMORY.md — Diario de Estudio
Memoria del proyecto entre sesiones. Máximo ~50 líneas: resume o elimina lo que ya no
aporte.

## Estado actual
- **M1 de visión + evaluación experimental**: webcam → MediaPipe → EAR → calibración → `OPEN`/`CLOSED` → parpadeos, cierres y PERCLOS → `FatigueStateMachine` → `AlertManager` → CLI/panel/log. `MetricsPipeline` puro, `VisionEngine` síncrono y CLI separados.
- **Backend local validado con cámara**: `backend/` expone FastAPI + WebSocket con `MonitoringService` (motor en hilo), contratos JSON y pruebas con motor simulado. Inicia/detiene, recalibra y difunde estado/eventos/alertas.
- **Persistencia + página web (tarea 3)**: `session_id` aditivo; `STOPPED` conserva último id; `GET /api/sessions` `limit=1..50` default 50; API de solo lectura `/api/sessions/{id}`, `/assessments`, `/events`; `web/` sin build/npm sirve panel en vivo + historial.
- **Avatar (tarea 4)**: `web/avatar.js` 2D pseudo-holográfico creado pero **desactivado** de la interfaz activa hasta una fase posterior; corregido `svg.className` → `setAttribute("class", …)`, guardia para contenedor ausente y `app.js?v=2`.
- **Persistencia validada con cámara real**: base temporal separada; dos ciclos `start→stop→start→stop`; dos sesiones `COMPLETED`, ninguna `RUNNING`; evaluaciones y eventos persistidos; `CALIBRATION_COMPLETED`, `BLINK`, `RECALIBRATION_REQUESTED`; `PRAGMA user_version=1`; WAL; no se creó base en el repo ni se guardaron imágenes/video. En esta prueba no hubo alertas de fatiga.
- **Reinicio validado (2026-12-07, base real)**: sesión #12 `COMPLETED` (6 evaluaciones, 18 eventos) sobrevivió a un reinicio abrupto; sesión #13 quedó `ABORTED` al matar el backend sin detenerla; 0 sesiones `RUNNING`; historial y detalle accesibles por API; sin imágenes ni video.
- Reglas: `WARNING` con PERCLOS `>= 0.20` 10 s o cierre `>= 1.5 s`; `FATIGUE` con `>= 0.30` 10 s o cierre `>= 3.0 s`; `NORMAL` con PERCLOS `< 0.12` 20 s y sin cierre `>= 1.5 s`. Umbrales experimentales.
- Alertas solo al entrar en `WARNING`/`FATIGUE`; cooldowns 30/60 s; pausa sin alertas. Frecuencia y ausencia de parpadeo solo informan.
- Recuperación: ventana PERCLOS de 60 s; tras un cierre largo pueden pasar ~80 s. El panel muestra PERCLOS y objetivo.
- Suite **259 pruebas** (195 visión + 1 configuración + 26 backend previas + 16 almacenamiento + 10 persistencia + 8 API historial + 3 shell web). `compileall`. `node --check web/app.js` y `web/avatar.js`.
- **Validado con cámara (2026-11-30)**: start→calibración→eventos→stop→start→stop; cierre 1.5001 s → `WARNING`, cierre 3.0 s → `FATIGUE`; recalibración reinicia métricas; `stop` ~1.3 s y libera la cámara. Arranque en frío hasta ~16 s con `RUNNING` y `snapshot: null`.
- **Git**: tareas 2–4 y la corrección de estabilidad de la interfaz (`1c44fcd`) en `origin/master`. Push solo con autorización.

## Decisiones (y por qué)
- **Gobernanza**: `AGENTS.md` reglas permanentes; `MEMORY.md` diario ≤50 líneas.
- **Alcance MVP**: SQLite local (sin PostgreSQL), avatar 2D SVG/Canvas (sin Unity/3D), sin auth, web solo `127.0.0.1`, validación sin participantes.
- **Privacidad**: no guardar imágenes, video ni datos personales; logs solo métricas y mensajes.
- **Backend**: servicio en hilo con estado bloqueado y suscriptores; FastAPI solo orquesta. WebSocket envía `state` inicial y luego `state`/`event`/`alert` con secuencia. La recalibración se aplica en el worker para evitar carreras. `Host`/`Origin` deben ser loopback.
- **Persistencia**: conexión SQLite por operación, WAL, `foreign_keys=ON`, `busy_timeout` 5 s y esquema versionado con `PRAGMA user_version`. Alertas en `events` con `id` devuelto en `AlertEvent` y WebSocket.
- **Dependencias exactas** en `vision/requirements*.txt`; Starlette 1.10 prefiere `httpx2` para TestClient.
- **Pérdida de rostro**: pausa calibración, detectores, PERCLOS y estado; no se interpreta como ojos cerrados.
- **Estado**: solo PERCLOS sostenido y cierre actual; no ajustar umbrales por una persona.

## Aprendizajes y errores a evitar
- `TestClient` usa `testserver` como Host por defecto en WebSocket; en pruebas locales hay que enviar `host: 127.0.0.1`.
- **Ausencia de landmarks ≠ ojos cerrados**: timeout de frescura y pausa.
- **PERCLOS**: mínimo 20 s efectivos; la ventana de 60 s hace lenta la recuperación.
- **Overlay**: ASCII en `cv2.putText`; UTF-8 sin BOM en archivos.
- **Parpadeos de 23–57 ms**: artefactos de 1–2 frames; filtro técnico de duración mínima pendiente, sin tocar umbrales.
- Revisar `git status` y `git diff` antes/después; no sobrescribir cambios del usuario.
- **SQLite**: no compartir una conexión entre hilos; abrir una por operación. Los tests usan bases temporales, nunca `data/virtualcompanion.db`.

## Próximos pasos
- Filtrar parpadeos de duración anómala (artefactos de 1–2 frames) en las métricas.
- Validar visualmente la página web con navegador real; verificar recuperación tras reiniciar backend.
- Avatar 2D, MJPEG y audio; después validación controlada en Windows/Linux. El avatar permanece desactivado hasta reincorporarlo.
