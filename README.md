# Virtual Companion

Prototipo académico de acompañante virtual para el monitoreo de indicadores visuales asociados con la fatiga y la somnolencia en conductores de tractocamiones.

## Estado

En desarrollo. M1 de visión implementado, con evaluación experimental de fatiga y alertas en el CLI. El backend local con FastAPI y WebSocket, la persistencia SQLite de sesiones, evaluaciones y eventos y la página web local con historial ya están implementados; el módulo de avatar 2D existe pero está desactivado hasta una fase posterior.

## Objetivo

Desarrollar un prototipo modular que integre visión por computadora para monitorear indicadores visuales asociados con la fatiga y proporcione asistencia mediante un acompañante virtual.

## Tecnologías principales

Implementadas actualmente:

* Python
* OpenCV
* MediaPipe
* FastAPI y uvicorn, para la API local
* SQLite, mediante el módulo estándar `sqlite3`, para la persistencia local
* HTML, CSS y JavaScript local, sin build ni npm
* Git

Planificadas para el MVP, aún no implementadas:

* Avatar 2D

Contempladas para etapas posteriores:

* Unity
* C#

## Estado actual

**Milestone M1 — Visión por computadora básica.**

Actualmente se encuentran implementadas las siguientes capacidades:

* Captura de video mediante webcam.
* Detección facial mediante MediaPipe Face Landmarker.
* Obtención de landmarks faciales.
* Cálculo del Eye Aspect Ratio (EAR).
* Calibración automática del EAR de referencia.
* Clasificación experimental del estado ocular.
* Clasificación y visualización del estado de los ojos como `OPEN` o `CLOSED`.
* Detección de eventos de parpadeo mediante la transición `OPEN → CLOSED → OPEN`.
* Medición de la duración de cada cierre ocular.
* Cálculo de la duración promedio de los cierres oculares.
* Detección de cierres oculares prolongados con umbral configurable y un evento por cierre.
* Cálculo de la frecuencia de parpadeo dentro de una ventana temporal de análisis.
* Registro del tiempo transcurrido desde el último parpadeo detectado.
* Módulo de cálculo de PERCLOS simplificado (`vision/src/perclos.py`), integrado en el flujo en vivo y en el overlay.
* Pausa y reanudación de la calibración, los parpadeos, los cierres prolongados y PERCLOS ante la pérdida del rostro.
* Visualización en el overlay de parpadeos totales, último cierre, cierre promedio, frecuencia, tiempo desde el último parpadeo, PERCLOS, cierre actual, cierres prolongados y umbral.
* Máquina de estados experimental `NORMAL`, `WARNING` y `FATIGUE` basada en PERCLOS sostenido y cierres prolongados.
* Evaluación con motivos explicables, histéresis y recuperación sostenida.
* Gestor de alertas con deduplicación y cooldown independiente por nivel.
* Panel de estado, nivel y motivo en el overlay, con indicador de pausa.
* Salida de cambios de estado y alertas en consola y en el archivo de log.
* Registro de eventos en archivo con rotación por tamaño (`config/logging_setup.py`).
* Backend local con FastAPI y WebSocket para iniciar o detener el monitoreo, recalibrar y difundir estado, eventos y alertas.
* Persistencia local en SQLite de sesiones, evaluaciones periódicas, eventos y alertas, sin almacenar imágenes, video ni datos personales.
* Página web local en `web/` con panel en vivo, controles, reconexión WebSocket e historial persistido de hasta 50 sesiones por consulta.

El motor de visión se ejecuta en un hilo de trabajo y la API no bloquea el event loop. El backend sirve la interfaz local; no incluye transmisión de video ni avatar.

La clasificación del estado ocular utiliza el EAR promedio y un EAR de referencia obtenido durante la calibración.

El detector de parpadeos utiliza la secuencia temporal del estado ocular para identificar eventos de parpadeo y registra la duración del cierre ocular en segundos.

La duración del cierre se obtiene desde el momento en que los ojos pasan de `OPEN` a `CLOSED` hasta que regresan a `OPEN`. Esa duración alimenta el conteo de parpadeos y la detección de cierres prolongados. Un cierre que alcanza el umbral de cierre prolongado se mide, pero no se contabiliza como parpadeo: así el conteo y la frecuencia no duplican un mismo evento.

La duración del cierre ocular se utiliza como uno de los indicadores de la evaluación experimental. Por sí sola no confirma fatiga ni sustituye una valoración con evidencia independiente.

El umbral utilizado actualmente es relativo al EAR de referencia. Este parámetro es experimental y todavía no representa un umbral validado científicamente para la detección de fatiga.

El detector utiliza una ventana temporal de análisis configurable, cuyo valor predeterminado es de 60 segundos, para calcular la frecuencia de parpadeo en parpadeos por minuto. Durante la fase inicial de observación, antes de completar la ventana configurada, el cálculo utiliza el tiempo transcurrido desde la primera actualización del detector. Una vez alcanzada la duración de la ventana, el cálculo utiliza los eventos registrados dentro de la ventana temporal móvil, excluyendo aquellos que quedan fuera de ella.

Este enfoque híbrido permite estimar la frecuencia sin esperar a que transcurra un minuto completo desde el inicio de la observación. Sin embargo, las estimaciones iniciales pueden variar considerablemente debido al reducido tiempo de observación y no deben interpretarse de manera aislada como evidencia de fatiga.

La lógica del detector cuenta los parpadeos completados mediante la transición `OPEN → CLOSED → OPEN`. Por ello, un cierre ocular que continúa sin una reapertura todavía no se registra como un parpadeo completado.

También se conserva de manera independiente el instante del último parpadeo para poder calcular el tiempo transcurrido desde ese evento, incluso cuando el parpadeo ya se encuentra fuera de la ventana de análisis.

Estas métricas constituyen indicadores temporales. La frecuencia y la ausencia de parpadeo se conservan como información y no intervienen en las transiciones de estado; la evaluación combina únicamente PERCLOS sostenido y cierres prolongados.

### Cierres prolongados

La detección de cierres prolongados utiliza un componente independiente. El umbral predeterminado es de `1.5 s`; es un valor **experimental y configurable**, no un umbral clínico validado.

El evento se emite una sola vez cuando un cierre cruza el umbral. Mientras los ojos permanezcan cerrados no se repite, y al reabrir se registra la duración final. Si se pierde el rostro, el cierre en curso se descarta; si los ojos siguen cerrados al reanudar, comienza un nuevo conteo.

Un cierre que alcanza el umbral de cierre prolongado **no** se contabiliza como parpadeo completado: se registra únicamente como cierre prolongado. De este modo, el conteo de parpadeos, la frecuencia por minuto y el tiempo desde el último parpadeo describen parpadeos, mientras que los cierres largos quedan representados por su propio indicador. La duración del último cierre y la duración promedio siguen reflejando todos los cierres completados, incluidos los prolongados.

Los cierres prolongados alimentan la evaluación de fatiga descrita más adelante. Un cierre aislado se registra como evento y no se presenta como un diagnóstico.

### PERCLOS simplificado

El módulo `vision/src/perclos.py` calcula un PERCLOS simplificado: la proporción del tiempo de observación válido en el que los ojos estuvieron cerrados. Utiliza una ventana móvil de `60 s` y no devuelve un valor hasta acumular `20 s` de observación efectiva; mientras tanto, el overlay muestra `--`.

El tiempo en el que el rostro no está presente se excluye del cálculo. Al recuperar el rostro, el cálculo continúa desde el estado ocular observado y no interpreta la ausencia como un cierre.

El resultado se presenta como porcentaje en el overlay y también se incluye en la salida de depuración. Es un indicador **experimental**: no distingue por sí mismo fatiga, somnolencia ni otros estados, y no sustituye una validación con evidencia independiente.

### Evaluación experimental de fatiga

`vision/src/state_machine.py` combina dos indicadores observables: PERCLOS sostenido y duración del cierre ocular en curso. Los estados son `NORMAL`, `WARNING` y `FATIGUE`.

Reglas predeterminadas, configurables y experimentales:

| Condición | Estado |
|---|---|
| PERCLOS `>= 0.20` durante `10 s` | `WARNING` |
| PERCLOS `>= 0.30` durante `10 s` | `FATIGUE` |
| Cierre ocular `>= 1.5 s` | `WARNING` |
| Cierre ocular `>= 3.0 s` | `FATIGUE` |
| PERCLOS `< 0.12` durante `20 s` y sin cierre `>= 1.5 s` | vuelve a `NORMAL` |

La recuperación exige que el PERCLOS descienda de forma sostenida. Como la ventana de PERCLOS es de `60 s`, después de un cierre largo pueden pasar aproximadamente `80 s` antes de que el indicador salga de la ventana y se complete la recuperación. Los cierres `>= 1.5 s` reinician la espera. El panel muestra el PERCLOS actual y el objetivo para explicar por qué el estado sigue elevado.

La frecuencia de parpadeo y la ausencia de parpadeo no escalan el estado; se mantienen como información. Las reglas no constituyen un diagnóstico clínico.

### Alertas

`vision/src/alert_manager.py` emite una alerta solo al entrar en `WARNING` o `FATIGUE`, no en cada evaluación. Los cooldowns predeterminados son `30 s` para advertencias y `60 s` para alertas críticas. Una pausa por pérdida de rostro no emite alertas ni actualiza el estado recordado.

Las alertas se muestran en consola y se registran en el archivo de log. También aparecen en el panel del overlay y en la página web local. El audio aún no está implementado.

### Pérdida de rostro

Si MediaPipe deja de detectar el rostro o no entrega resultados nuevos durante 0.5 segundos, la calibración, la detección de parpadeos, la detección de cierres prolongados y el cálculo de PERCLOS se pausan. La ausencia de landmarks no se interpreta como ojos cerrados. Al recuperar el rostro, los componentes se reanudan y se descarta cualquier cierre ocular que haya quedado interrumpido.

El tiempo máximo sin resultados nuevos se define en `vision/src/face_presence.py` mediante `FACE_LOSS_TIMEOUT_SECONDS`.

### Métricas en el overlay

Después de completar la calibración, el overlay muestra el número total de parpadeos, la duración del último cierre, la duración promedio de los cierres, la frecuencia estimada, el tiempo transcurrido desde el último parpadeo, el PERCLOS de la ventana móvil, la duración del cierre actual, el número de cierres prolongados y el umbral configurado. Los valores `--` indican que todavía no existe información suficiente.

Cuando un cierre supera el umbral, la línea del cierre actual muestra `[PROLONGADO]` y cambia de color; el texto se conserva para no depender únicamente del color. Cuando el rostro no está presente, las métricas se congelan y el overlay indica `Metricas en pausa (sin rostro)`. El texto gráfico utiliza caracteres ASCII para evitar problemas de representación con las fuentes de OpenCV.

El panel de evaluación muestra el estado (`NORMAL`, `ADVERTENCIA`, `FATIGA`), el nivel de alerta y el motivo principal, con el indicador `(PAUSA)` cuando no hay rostro. Cuando el estado está elevado, el panel indica el PERCLOS actual y el objetivo de recuperación. El color del estado es verde, amarillo o rojo, pero el texto siempre expresa el estado para no depender solo del color.

### Registro de eventos

`config/logging_setup.py` configura un logger que escribe en el archivo definido en `[logging]` de `config/default.toml` (`logs/virtualcompanion.log` por defecto), con rotación por tamaño (`max_bytes`) y un número limitado de copias (`backup_count`). El directorio se crea si no existe y el archivo se escribe en UTF-8.

El CLI registra el inicio y el fin de la sesión, los eventos de calibración, parpadeo, cierre prolongado, pérdida o recuperación de rostro, los cambios de estado y las alertas, además de los errores. El archivo conserva esos registros y la consola mantiene su formato habitual. No se registran imágenes, video ni datos personales; solo métricas y mensajes de estado.

La función `configure_logging()` es idempotente: al invocarla de nuevo cierra los manejadores anteriores, de modo que el futuro servicio web pueda reutilizarla sin duplicar líneas.

### Backend local

`backend/` expone una API local para controlar el monitoreo, consultar el historial persistido y recibir su estado en tiempo real. `web/` sirve el panel local sin build; no incluye transmisión de video ni avatar.

| Ruta | Método | Función |
|---|---|---|
| `/api/health` | `GET` | Comprueba que el servicio responde. |
| `/api/monitoring` | `GET` | Devuelve el último estado conocido. |
| `/api/monitoring/start` | `POST` | Inicia la sesión y abre la cámara. |
| `/api/monitoring/stop` | `POST` | Detiene la sesión y libera la cámara. |
| `/api/monitoring/recalibrate` | `POST` | Solicita una recalibración. |
| `/api/sessions` | `GET` | Devuelve sesiones recientes; `limit=1..50`, default `50`. |
| `/api/sessions/{session_id}` | `GET` | Devuelve una sesión persistida. |
| `/api/sessions/{session_id}/assessments` | `GET` | Devuelve evaluaciones en orden temporal. |
| `/api/sessions/{session_id}/events` | `GET` | Devuelve eventos y alertas en orden temporal. |
| `/ws/monitoring` | `WebSocket` | Difunde estado, eventos y alertas. |
| `/` | `GET` | Sirve el panel web local `web/index.html`. |

El WebSocket envía primero un mensaje `state` con el estado completo y después mensajes `state`, `event` o `alert`. Cada mensaje incluye un número de secuencia. `state` incluye `session_id`. Un cliente que se conecta tarde recibe el estado actual, pero no los eventos anteriores; para eso está el historial persistido en SQLite y la API de lectura.

La API solo acepta encabezados `Host` y `Origin` locales y escucha en `127.0.0.1`. No guarda imágenes, video ni datos personales. La cámara se abre únicamente al iniciar el monitoreo; las pruebas automatizadas usan un motor simulado y no requieren hardware.

### Persistencia local

El backend guarda el historial en `data/virtualcompanion.db`, ruta configurable en la sección `[storage]` de `config/default.toml`. Al iniciar el monitoreo se crea una fila en `sessions` en estado `RUNNING`; al detenerlo pasa a `COMPLETED` y, si el motor falla, a `ABORTED`. Las sesiones que quedaron abiertas por un cierre abrupto se marcan `ABORTED` al inicializar la base.

Las evaluaciones se muestrean cada `assessment_interval_seconds` (5 s por defecto) de observación efectiva y de inmediato cuando cambia el estado. Durante las pausas por pérdida de rostro no se muestrean. Los eventos de visión, las alertas y las solicitudes de recalibración se registran en `events`; las alertas conservan además el `id` de su fila, que también se difunde por WebSocket.

Un fallo de escritura se registra en el log y no detiene la visión. En cambio, un fallo al inicializar la base impide arrancar el backend. La base, sus archivos WAL y los logs están excluidos de Git. Para inspeccionarla puedes usar `sqlite3` o cualquier cliente compatible:

```powershell
.\.venv\Scripts\python.exe -c "import sqlite3; c = sqlite3.connect('data/virtualcompanion.db'); print(c.execute('SELECT id, started_at, ended_at, status FROM sessions ORDER BY id DESC LIMIT 5').fetchall())"
```

## Instalación y ejecución

Windows es el entorno de referencia y de integración continua. Linux se verificó parcialmente el 2026-11-02 con un smoke test técnico (cámara, modelo, landmarks, EAR y calibración); la ejecución completa con ventana y la web local aún no se han validado en Linux. La guía detallada está en [`docs/SETUP.md`](docs/SETUP.md).

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r vision/requirements.txt -r vision/requirements-dev.txt
```

Descarga el modelo de MediaPipe (no se versiona):

```powershell
New-Item -ItemType Directory -Force -Path vision/models | Out-Null
Invoke-WebRequest -Uri "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task" -OutFile "vision/models/face_landmarker.task"
```

Ejecuta el seguimiento facial:

```powershell
.\.venv\Scripts\python.exe vision/src/face_tracker.py
```

La consola muestra una línea `EVENTO` por cada evento detectado, una línea `ESTADO` cuando cambia la evaluación, una línea `ALERTA` por cada alerta emitida y como máximo una línea `DEBUG` por segundo con el resumen de métricas.

Ejecuta el backend local:

```powershell
.\.venv\Scripts\python.exe -m backend
```

El servicio queda disponible en `http://127.0.0.1:8000`. La documentación interactiva de FastAPI está en `/docs`. Abre `http://127.0.0.1:8000` para usar el panel local. El backend no abre la cámara hasta recibir `POST /api/monitoring/start`.

Las versiones exactas de las dependencias están fijadas en `vision/requirements.txt` y `vision/requirements-dev.txt`.

## Pruebas

Desde la raíz del repositorio:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

La suite incluye 259 pruebas de métricas geométricas, calibración, presencia de rostro, detección de parpadeos, cierres prolongados, PERCLOS, configuración, logging, pipeline, motor, máquina de estados, gestor de alertas, integración de la evaluación, formato y panel del overlay, clasificación ocular, servicio de monitoreo, API REST, WebSocket, almacenamiento SQLite, integración de la persistencia, API de historial y shell web. Las pruebas del backend utilizan un motor simulado y bases temporales, y no abren la cámara.

El 2026-11-02 se ejecutó un smoke test técnico en Linux: 164 frames, 100 % con rostro, calibración completada con EAR de referencia `0.417989` y un parpadeo incidental. Los resultados y las limitaciones están en [`docs/validation/M1.md`](docs/validation/M1.md).

El 2026-11-03 se verificó manualmente la integración de PERCLOS en Linux: el valor apareció tras 20 s de observación efectiva, varió con los cierres oculares y respetó las pausas por pérdida de rostro. El 2026-11-04 se confirmó que la línea se ve sin problemas y que la pausa detiene los cálculos. En una segunda sesión, las pausas impidieron acumular 20 s efectivos y PERCLOS permaneció en `--`; la calibración y el contador de parpadeos se conservaron.

El 2026-11-10 se ejecutó la aplicación completa en Windows con cámara: calibración con 79 muestras, PERCLOS visible a los 20.02 s (33.8 %, con descenso a 24.9 % y ascenso a 37.3 % durante los cierres), dos cierres prolongados de 1.514 s y 1.520 s, pérdida y recuperación de rostro y salida limpia. El conteo mostrado entonces (13 parpadeos) incluía dos cierres largos; con la regla vigente el conteo habría sido 11.

En una sesión manual posterior con cámara se observaron `WARNING` con un cierre de 1.519 s y `FATIGUE` con un cierre de 3.0 s, junto con sus alertas. La recuperación a `NORMAL` no se observó porque el PERCLOS no bajó de 0.12 y continuaron los cierres largos; el panel muestra ahora el PERCLOS actual y el objetivo de recuperación. Queda pendiente verificar la recuperación sostenida con cámara.

La validación funcional controlada de M1 sigue pendiente: 10 parpadeos, 3 cierres superiores a 2 s, pérdida de rostro, gafas, distancias e iluminación. No se guardan imágenes ni video.

## Calidad y CI

El flujo `.github/workflows/ci.yml` está configurado para ejecutarse en Windows con Python 3.13. Instala las dependencias fijadas, verifica su consistencia con `pip check`, compila `vision/`, `config/` y `backend/` y ejecuta `pytest`. Linux todavía no forma parte de la matriz.

La verificación actual es funcional y sintáctica. No se ha adoptado todavía un linter o formatter porque el código existente no cuenta con una configuración acordada y su incorporación requiere una limpieza separada.

## Documentación

* [`docs/MVP_SCOPE.md`](docs/MVP_SCOPE.md) — alcance del MVP, decisiones, contratos y backlog.
* [`docs/SETUP.md`](docs/SETUP.md) — guía canónica de entorno y ejecución.
* [`docs/PROJECT_STATUS.md`](docs/PROJECT_STATUS.md) — estado actual, limitaciones y pendientes.
* [`docs/validation/M1.md`](docs/validation/M1.md) — smoke test técnico y limitaciones.
* [`docs/validation/web-restart.md`](docs/validation/web-restart.md) — panel web, persistencia y reinicio del backend (2026-12-07).
* [`docs/VirtualCompanion_SETUP.md`](docs/VirtualCompanion_SETUP.md) — referencia histórica; redirige a la guía canónica.
* [`AGENTS.md`](AGENTS.md) — reglas permanentes del proyecto.
* [`MEMORY.md`](MEMORY.md) — memoria entre sesiones.
* [`CHANGELOG.md`](CHANGELOG.md) — registro de cambios.

## Estructura

* `vision/` — módulo de visión por computadora.
  * `vision/src/` — captura, métricas, calibración, clasificación, parpadeos, cierres prolongados, PERCLOS, máquina de estados, alertas y overlay.
  * `vision/tests/` — pruebas automatizadas.
* `backend/` — API local FastAPI y servicio de monitoreo.
  * `backend/app.py` — rutas REST y WebSocket.
  * `backend/monitoring_service.py` — ejecución del motor en un hilo, difusión de estado y persistencia.
  * `backend/storage.py` — repositorio SQLite de sesiones, evaluaciones, eventos y alertas.
  * `backend/contracts.py` — contratos JSON de la API.
  * `backend/tests/` — pruebas con un motor simulado, sin cámara.
* `data/` — base SQLite local (`virtualcompanion.db`, excluida de Git) y estructura para datos experimentales.
* `docs/` — documentación técnica, alcance, estado y guía de entorno.
  * `docs/validation/` — resultados de validación con evidencia real.
* `.github/workflows/` — integración continua.
* `web/` — panel local HTML/CSS/JS sin build: `index.html`, `styles.css`, `app.js`.
* `config/` — configuración externa y logging de la aplicación.
* `AGENTS.md`, `PROJECT_CONTEXT.md`, `MEMORY.md` y `CHANGELOG.md` — reglas, contexto, memoria y registro de cambios.

## Próximas etapas

El alcance detallado está en [`docs/MVP_SCOPE.md`](docs/MVP_SCOPE.md). La secuencia prevista es:

1. Verificar con cámara la recuperación sostenida a `NORMAL` y la salida de alertas.
2. Cerrar la validación funcional controlada de M1 en Windows y Linux.
3. Reincorporar el avatar 2D pseudo-holográfico (módulo creado y desactivado) e integrar el MVP.
4. Alertas sonoras.
5. Fase posterior: login de administrador único, avatar 3D/Unity, voz y validación con participantes.
