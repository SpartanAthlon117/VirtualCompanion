# Estado del proyecto

## Fecha

2026-12-08

## Hito actual

**M1 — Visión por computadora básica, con evaluación experimental de fatiga y alertas. Backend local con FastAPI y WebSocket, persistencia SQLite y página web local con historial. Persistencia y recuperación tras reinicio validadas con la base real; avatar 2D creado pero desactivado.**

## Implementado

- Captura de video mediante webcam.
- Detección facial con MediaPipe Face Landmarker.
- Obtención de landmarks faciales.
- Cálculo del Eye Aspect Ratio (EAR).
- Calibración automática del EAR de referencia.
- Clasificación experimental `OPEN`/`CLOSED` basada en el EAR calibrado.
- Detección de parpadeos mediante la transición `OPEN → CLOSED → OPEN`.
- Medición de la duración de cada cierre ocular.
- Cálculo de la duración promedio de los cierres.
- Detección de cierres prolongados con umbral configurable y un evento por cierre.
- Cálculo de la frecuencia de parpadeo con ventana temporal configurable.
- Registro del tiempo transcurrido desde el último parpadeo.
- Pausa y reanudación ante pérdida de rostro, sin interpretar la ausencia como ojos cerrados.
- Overlay con parpadeos totales, último cierre, cierre promedio, frecuencia, tiempo desde el último parpadeo, PERCLOS, cierre actual, cierres prolongados y umbral.
- Cálculo de PERCLOS simplificado (`vision/src/perclos.py`) con ventana móvil de 60 s, mínimo de 20 s de observación efectiva y pausa ante la pérdida de rostro, integrado en el flujo en vivo y el overlay.
- Máquina de estados experimental (`vision/src/state_machine.py`) con `NORMAL`, `WARNING` y `FATIGUE`, histéresis, sostenimiento temporal y motivos explicables.
- Evaluación basada en PERCLOS sostenido y cierres prolongados; la frecuencia y la ausencia de parpadeo quedan como información y no escalan el estado.
- Recuperación a `NORMAL` con PERCLOS `< 0.12` sostenido durante 20 s y sin cierre `>= 1.5 s` en curso.
- Gestor de alertas (`vision/src/alert_manager.py`) con deduplicación y cooldowns independientes de 30 s para advertencias y 60 s para alertas críticas.
- Integración de la evaluación y las alertas en `MetricsPipeline`, con `Assessment` y `AlertEvent` en cada actualización.
- Panel de estado, nivel y motivo en el overlay, con indicador `(PAUSA)` y explicación del PERCLOS actual y el objetivo de recuperación.
- Salida de cambios de estado (`ESTADO`) y alertas (`ALERTA`) en consola y en el archivo de log.
- Suite de **259 pruebas automatizadas** para métricas, calibración, presencia de rostro, parpadeos, cierres prolongados, PERCLOS, configuración, logging, pipeline, motor, máquina de estados, alertas, integración, overlay, clasificación ocular, servicio de monitoreo, API REST, WebSocket, almacenamiento SQLite, integración de la persistencia, API de historial y shell web.
- Backend local con FastAPI y uvicorn: estado del monitoreo, inicio y parada de sesión, solicitud de recalibración y difusión de estado, eventos y alertas por WebSocket.
- Servicio de monitoreo que ejecuta el motor en un hilo de trabajo, conserva el último estado y notifica a los suscriptores sin bloquear el event loop.
- Contratos JSON para `MetricsSnapshot`, `Assessment`, `CalibrationStatus`, eventos, alertas, `session_id`, historial persistido y números de secuencia en el WebSocket.
- Validación de `Host` y `Origin` locales y escucha exclusiva en `127.0.0.1`.
- Pruebas del backend con un motor simulado, sin cámara ni MediaPipe.
- Persistencia SQLite local (`backend/storage.py`) de sesiones, evaluaciones, eventos y alertas en `data/virtualcompanion.db`, sin imágenes ni video.
- Ciclo de sesión persistente: `RUNNING` al iniciar, `COMPLETED` al detener y `ABORTED` ante error; las sesiones huérfanas se cierran al inicializar.
- Muestreo de evaluaciones cada 5 s de observación efectiva y de inmediato al cambiar el estado, sin muestrear durante las pausas por pérdida de rostro.
- Registro de eventos de visión, alertas y solicitudes de recalibración (`RECALIBRATION_REQUESTED`) con sus métricas asociadas.
- Alerta persistida con el `id` de su fila, también difundido por WebSocket.
- Esquema versionado con `PRAGMA user_version`, WAL, `foreign_keys = ON` y `busy_timeout`; un fallo de escritura no detiene la visión.
- 16 pruebas unitarias de almacenamiento y 10 de integración servicio-SQLite, además de la validación del intervalo de muestreo en la configuración.
- API de solo lectura `GET /api/sessions`, `/api/sessions/{id}`, `/assessments`, `/events`; `session_id` en `MonitoringStatePayload` y WebSocket; `STOPPED` conserva el último `session_id`.
- Página web local `web/` sin build ni npm: `GET /`, `styles.css`, `app.js`; panel en vivo, controles, reconexión WebSocket e historial de hasta 50 sesiones.
- Pruebas de API de historial, `session_id`, límite 50, 404/422/503, shell web, ausencia de assets externos y sintaxis JS con `node --check`.
- Registro de eventos en archivo con rotación por tamaño, nivel configurable y salida UTF-8 (`config/logging_setup.py`).
- Flujo de integración continua verificado en GitHub Actions con Windows y Python 3.13 (`pip check`, `compileall` y `pytest`); ejecución #1 concluida con éxito el 2026-10-23.
- Documentación de entorno consolidada en `docs/SETUP.md`.

## Validación de M1

- **Smoke test técnico en Linux (2026-11-02):** la cámara `0` abrió correctamente y se procesaron 164 frames en 12 s; los 164 contuvieron un rostro (100 %). La calibración completó con 61 muestras y un EAR de referencia de `0.417989`. Se observaron 85 estados `OPEN`, 4 `CLOSED`, 1 parpadeo incidental, 0 cierres prolongados y 0 pérdidas de rostro, con ~13.67 FPS. No se guardaron imágenes ni video.
- **Prueba manual de PERCLOS en Linux (2026-11-03):** calibración completada con 59 muestras. PERCLOS apareció tras 20 s de observación efectiva, descendió con ojos abiertos (14.2 % a 12.5 %), aumentó durante un cierre de 0.936 s (12.5 % a 15.7 %) y respetó las pausas por pérdida de rostro. Se registraron 13 parpadeos y ningún cierre prolongado. El operador confirmó que la línea se ve sin problemas y que cubrir la cámara detiene los cálculos.
- **Segunda prueba manual de PERCLOS (2026-11-04):** calibración completada con 54 muestras; la sesión terminó a los 30.18 s con PERCLOS en `--` porque las pausas impidieron acumular 20 s efectivos. La calibración (`Completada: True`, 54 muestras) y el contador de parpadeos (de 4 a 8) se conservaron tras las pérdidas de rostro; solo se reinició el cierre en curso, por diseño. No se produjeron errores.
- **Prueba manual en Windows (2026-11-10):** aplicación completa con cámara, 79 muestras de calibración y PERCLOS visible a los 20.02 s (33.8 %, con descenso a 24.9 % y ascenso a 37.3 % durante los cierres). Se registraron dos cierres prolongados (1.514 s y 1.520 s), pérdida y recuperación de rostro a los 21.07 s y salida limpia. El conteo de 13 parpadeos incluía dos cierres largos; con la regla vigente habría sido 11. No se guardaron imágenes ni video.
- **Panel web y reinicio del backend (2026-12-07):** la interfaz queda estable tras retirar el avatar de la interfaz activa y versionar `/app.js?v=2`. La sesión #12 `COMPLETED` (6 evaluaciones, 18 eventos) sobrevivió a un reinicio abrupto; una sesión huérfana (#13) pasó a `ABORTED`; 0 sesiones `RUNNING`. Ver `docs/validation/web-restart.md`.
- **Prueba manual de evaluación y alertas con cámara:** se observaron `WARNING` con un cierre de 1.519 s y `FATIGUE` con un cierre de 3.0 s, junto con las alertas de advertencia y crítica. El PERCLOS mínimo fue 13.8 % a los 41.98 s y después se mantuvo entre 20.7 % y 31.8 %, por lo que la recuperación a `NORMAL` no llegó a activarse; los cierres largos también reiniciaron la espera. El panel muestra desde entonces el PERCLOS actual y el objetivo de recuperación. No se guardaron imágenes ni video.
- **Smoke test técnico en Windows (2026-10-23):** 20 frames leídos, 7 con rostro, EAR promedio `0.339` y rango `0.283–0.396`. No se guardaron imágenes ni video.
- **Alcance:** los smoke tests verifican cámara, modelo, landmarks, EAR, calibración y clasificación básica. No sustituyen la validación funcional controlada de parpadeos, cierres prolongados, recuperación ante pérdida de rostro, gafas, distancias e iluminación.
- **Pendiente:** ejecutar el protocolo controlado con una persona frente a la cámara y repetirlo en Linux; registrar aciertos, falsos positivos, falsos negativos, FPS y latencia.
- **Registro:** `docs/validation/M1.md` contiene el entorno, el procedimiento, los resultados reales y las limitaciones. No se deben añadir resultados no observados.

## Limitaciones

- Es un prototipo académico y experimental; no es un dispositivo médico ni un sistema certificado.
- Las métricas y los umbrales no han sido validados científicamente para detectar fatiga.
- El umbral ocular actual (`0.70 × EAR de referencia`) es experimental.
- El umbral de cierre prolongado (`1.5 s` por defecto) es experimental y configurable.
- Un cierre que alcanza el umbral de cierre prolongado no se contabiliza como parpadeo; se registra solo como cierre prolongado.
- El PERCLOS implementado es una versión simplificada basada en la proporción de tiempo con ojos cerrados; no aplica el criterio P80 ni ha sido validado para estimar fatiga.
- La pérdida de rostro pausa el cálculo. En sesiones con pausas frecuentes, el mínimo de 20 s efectivos puede tardar más de lo esperado; conviene revisar el timeout de frescura y mostrar el tiempo de observación efectiva.
- Solo se procesa un rostro.
- Las alertas actuales son textuales y visuales en el CLI, el overlay y la página web local; el audio aún no está implementado.
- La recuperación a `NORMAL` es deliberadamente estricta: requiere PERCLOS `< 0.12` sostenido 20 s. Como la ventana de PERCLOS es de 60 s, después de un cierre largo pueden pasar aproximadamente 80 s antes de que el indicador salga de la ventana y se complete la recuperación. Los cierres `>= 1.5 s` reinician la espera.
- En la prueba manual con cámara no se observó la recuperación porque el PERCLOS no bajó de 0.12 y continuaron los cierres largos. El comportamiento es coherente con la regla, pero la recuperación sostenida todavía debe verificarse.
- La validación funcional controlada con cámara está pendiente; ya existe un smoke test técnico en Linux y un antecedente en Windows. La integración continua ejecuta pruebas sin hardware.
- La verificación estática actual se limita a la compilación de sintaxis (`compileall`) y a la consistencia de dependencias (`pip check`); no incluye linter ni tipado.
- No se ha adoptado todavía un linter o formatter porque el código existente no cuenta con una configuración acordada.
- El módulo de avatar 2D existe en `web/avatar.js` (SVG, sin dependencias), pero está desactivado de la interfaz activa hasta una fase posterior; la exportación CSV, la transmisión MJPEG, el audio, PostgreSQL, la voz y Unity aún no están implementados.
- El backend ya persiste sesiones, evaluaciones, eventos y alertas en SQLite y expone endpoints de solo lectura. La página web local muestra panel en vivo e historial. Un cliente WebSocket que se conecta tarde solo recibe el estado actual; los eventos anteriores se consultan por API.
- La persistencia se verificó con un motor simulado y con cámara real en dos ciclos `start→stop→start→stop`, con base temporal: dos sesiones `COMPLETED`, evaluaciones y eventos persistidos, WAL y `PRAGMA user_version=1`. La recuperación tras reiniciar el backend con la base real se verificó el 2026-12-07, incluida una sesión huérfana que pasó a `ABORTED`.
- El backend detiene la sesión ante un error de cámara o del motor; la reconexión automática queda pendiente.
- La API no tiene autenticación porque el MVP solo escucha en `127.0.0.1`; exponerla en red requerirá HTTPS y autenticación.

## Pendiente

- Verificación con cámara del backend: inicio, parada, recalibración y difusión por WebSocket.
- Revisión de layout y accesibilidad de la página web; la validación visual básica del 2026-12-07 confirmó el panel en vivo, pero no sustituye una revisión de diseño.
- Reincorporar el avatar 2D (módulo creado y corregido, hoy desactivado).
- Transmisión MJPEG de la vista en vivo, sin grabación.
- Validación funcional controlada de M1 (parpadeos, cierres prolongados, pérdida de rostro, gafas, distancias e iluminación) en Windows y Linux.
- Verificación con cámara de la recuperación sostenida a `NORMAL`, del panel de estado y de la salida de alertas.
- Estabilización y validación de las métricas de frecuencia y duración.
- Integración con el acompañante virtual y la interfaz 3D.
- Evaluación experimental con datos y metodología definidos.

## Documentos relacionados

- `README.md`: punto de entrada y resumen del proyecto.
- `docs/MVP_SCOPE.md`: alcance del MVP, decisiones, contratos y backlog.
- `docs/SETUP.md`: guía canónica de entorno y ejecución.
- `docs/validation/M1.md`: resultados del smoke test técnico y limitaciones.
- `docs/validation/web-restart.md`: validación del panel web, la persistencia y el reinicio del backend (2026-12-07).
- `AGENTS.md`: reglas permanentes del proyecto.
- `MEMORY.md`: memoria entre sesiones.
- `CHANGELOG.md`: registro de cambios.
