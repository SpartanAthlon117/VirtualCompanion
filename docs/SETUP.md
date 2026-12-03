# Guía de entorno y ejecución

Esta es la guía canónica para preparar y ejecutar VirtualCompanion. **Windows con Python 3.13 (probado con 3.13.15)** es el entorno de referencia y de integración continua. En Linux se verificó parcialmente el 2026-11-02 un smoke test técnico (cámara, modelo, landmarks, EAR y calibración); la ejecución completa con ventana y la web aún no se han validado en Linux.

## 1. Requisitos

- Windows (entorno de referencia) o Linux (compatibilidad verificada parcialmente)
- Python 3.13.x
- Git
- Webcam para la ejecución en tiempo real
- Conexión a Internet para instalar dependencias y descargar el modelo

Editor de código opcional: Visual Studio Code.

## 2. Clonar el repositorio

```bash
git clone https://github.com/SpartanAthlon117/VirtualCompanion.git
cd VirtualCompanion
```

## 3. Crear el entorno virtual

En Windows:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
```

En Linux:

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

`.venv` es específico del sistema operativo y está excluido de Git.

## 4. Instalar dependencias

Las versiones exactas están fijadas en `vision/requirements.txt` y `vision/requirements-dev.txt`.

En Windows:

```powershell
.\.venv\Scripts\python.exe -m pip install -r vision/requirements.txt -r vision/requirements-dev.txt
```

En Linux, con el entorno activo:

```bash
python -m pip install -r vision/requirements.txt -r vision/requirements-dev.txt
```

Comprobar las bibliotecas principales:

```powershell
.\.venv\Scripts\python.exe -c "import cv2, mediapipe, numpy, fastapi, uvicorn; print('OpenCV:', cv2.__version__); print('MediaPipe:', mediapipe.__version__); print('NumPy:', numpy.__version__); print('FastAPI:', fastapi.__version__); print('uvicorn:', uvicorn.__version__)"
```

Se utiliza `opencv-contrib-python` para evitar conflictos con el `cv2` que requiere MediaPipe.

## 5. Descargar el modelo de MediaPipe

El modelo se guarda en `vision/models/face_landmarker.task` y está excluido de Git.

En Windows (PowerShell):

```powershell
New-Item -ItemType Directory -Force -Path vision/models | Out-Null
Invoke-WebRequest -Uri "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task" -OutFile "vision/models/face_landmarker.task"
```

En Linux:

```bash
mkdir -p vision/models
wget -O vision/models/face_landmarker.task \
https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task
```

## 6. Ejecutar el prototipo

En Windows:

```powershell
.\.venv\Scripts\python.exe vision/src/camera.py
.\.venv\Scripts\python.exe vision/src/face_tracker.py
```

En Linux, con el entorno activo:

```bash
python vision/src/camera.py
python vision/src/face_tracker.py
```

`face_tracker.py` inicia la cámara, la calibración del EAR, la clasificación ocular, la detección de parpadeos y cierres prolongados, el cálculo de PERCLOS, la evaluación experimental de fatiga, el gestor de alertas y el overlay de métricas y estado. Para salir, pulsa `q`, `ESC` o cierra la ventana. `camera.py` solo utiliza `q`. La consola muestra líneas `EVENTO`, `ESTADO`, `ALERTA` y como máximo una línea `DEBUG` por segundo.

En Linux se verificaron cámara, modelo, MediaPipe, EAR y calibración mediante un smoke test sin ventana. La ejecución de `face_tracker.py` con interfaz gráfica no se validó en esa sesión. La web local está disponible desde el backend; la persistencia SQLite también.

### Registro de eventos

La ejecución crea `logs/virtualcompanion.log`, ruta definida en la sección `[logging]` de `config/default.toml`. El archivo rota al alcanzar `max_bytes` y conserva `backup_count` copias; se escribe en UTF-8 con el nivel configurado (`INFO` por defecto). El CLI registra eventos, cambios de estado y alertas en el archivo, y mantiene su salida por consola.

## 7. Backend local

El backend expone la misma sesión de visión mediante una API local. Sirve el panel web local en `/`, no incluye transmisión de video ni avatar, y persiste el historial en SQLite.

En Windows:

```powershell
.\.venv\Scripts\python.exe -m backend
```

En Linux, con el entorno activo:

```bash
python -m backend
```

El servicio escucha en `http://127.0.0.1:8000`, dirección y puerto definidos en la sección `[web]` de la configuración. La documentación interactiva de FastAPI está disponible en `/docs`. Abre `http://127.0.0.1:8000` para usar el panel local.

Rutas principales:

- `GET /api/health`: comprobación del servicio.
- `GET /api/monitoring`: último estado conocido.
- `POST /api/monitoring/start`: inicia la sesión y abre la cámara.
- `POST /api/monitoring/stop`: detiene la sesión y libera la cámara.
- `POST /api/monitoring/recalibrate`: solicita una recalibración.
- `GET /api/sessions?limit=50`: sesiones recientes; `limit` `1..50`.
- `GET /api/sessions/{session_id}`: sesión persistida.
- `GET /api/sessions/{session_id}/assessments`: evaluaciones en orden temporal.
- `GET /api/sessions/{session_id}/events`: eventos/alertas en orden temporal.
- `WS /ws/monitoring`: difunde estado, eventos y alertas.
- `GET /`: panel web local.

### Panel web local

`web/` contiene HTML, CSS y JavaScript sin build ni npm. El panel muestra `status`, `session_id`, `snapshot`, `calibration`, `assessment`, eventos recientes y controles `Iniciar`, `Detener`, `Recalibrar`. Usa `GET /api/monitoring`, `POST /api/monitoring/*` y WebSocket `/ws/monitoring`, con reconexión. No hay MJPEG ni avatar. La página muestra una advertencia: prototipo académico, no diagnóstico ni prevención certificada.

`GET /api/monitoring` y los mensajes `state` del WebSocket incluyen `session_id`. `STOPPED` conserva el `session_id` de la última sesión para consultar su historial. La API de historial es de solo lectura y devuelve `404` si la sesión no existe, `422` si `limit` no es `1..50` y `503` si no hay persistencia.

El backend no abre la cámara hasta recibir una petición de inicio. Solo acepta encabezados `Host` y `Origin` locales. No guarda imágenes, video ni datos personales; solo métricas, eventos y alertas.

### Persistencia SQLite

Al arrancar, el backend inicializa `data/virtualcompanion.db` (configurable en `[storage]`) y marca como `ABORTED` cualquier sesión que haya quedado en `RUNNING` por un cierre abrupto. Cada inicio de monitoreo crea una sesión; al detenerlo se cierra como `COMPLETED` y, si el motor falla, como `ABORTED` con una nota del error.

La base contiene tres tablas:

- `sessions`: identificador, inicio, fin, estado y notas.
- `assessments`: estado estimado, nivel de alerta, EAR, PERCLOS, frecuencia de parpadeo y motivos.
- `events`: eventos de visión, alertas y solicitudes de recalibración, con nivel, mensaje y métricas asociadas.

Las evaluaciones se guardan cada `assessment_interval_seconds` (5 s por defecto) de observación efectiva y siempre que cambia el estado. Las pausas por pérdida de rostro no generan evaluaciones. La solicitud de recalibración se registra como evento `RECALIBRATION_REQUESTED` y después llega `CALIBRATION_COMPLETED` desde el motor.

Para inspeccionar el historial sin abrir un cliente gráfico:

```powershell
.\.venv\Scripts\python.exe -c "import sqlite3; c = sqlite3.connect('data/virtualcompanion.db'); [print(row) for row in c.execute('SELECT id, started_at, ended_at, status FROM sessions ORDER BY id DESC LIMIT 5')]"
.\.venv\Scripts\python.exe -c "import sqlite3; c = sqlite3.connect('data/virtualcompanion.db'); [print(row) for row in c.execute('SELECT id, type, level, occurred_at FROM events ORDER BY id DESC LIMIT 10')]"
```

La base usa WAL, `foreign_keys = ON`, un `busy_timeout` de 5 s y una versión de esquema en `PRAGMA user_version`. El archivo `.db`, sus archivos `-wal`/`-shm` y los logs están excluidos de Git. Un fallo de escritura se registra y no detiene la visión; un fallo al inicializar la base impide arrancar el backend.

### Comprobación con cámara

Inicia el backend en una terminal y deja que permanezca en ejecución:

```powershell
.\.venv\Scripts\python.exe -m backend
```

En otra terminal, inicia el monitoreo y consulta el estado:

```powershell
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/monitoring/start"
Start-Sleep -Seconds 10
Invoke-RestMethod "http://127.0.0.1:8000/api/monitoring"
```

El primer arranque abre la cámara y carga el modelo, por lo que puede tardar varios segundos. Un estado `RUNNING` con `snapshot: null` indica que el motor todavía no ha entregado el primer fotograma; espera unos segundos y repite la consulta. Después de la calibración, `calibration.completed` pasa a `true` y `calibration.progress` a `1.0`.

Para observar los eventos en tiempo real, conecta un cliente al WebSocket `ws://127.0.0.1:8000/ws/monitoring`. El primer mensaje es un `state` completo y después llegan mensajes `state`, `event` y `alert`, todos con un número de `sequence`.

Solicita una recalibración, detén la sesión y comprueba que el servicio sigue vivo:

```powershell
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/monitoring/recalibrate"
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/monitoring/stop"
Invoke-RestMethod "http://127.0.0.1:8000/api/health"
```

La recalibración reinicia la calibración, las métricas y la máquina de estados. Tras `stop`, el `snapshot` conserva los últimos valores; lo relevante es que `status` sea `STOPPED`. Un nuevo `start` debe abrir la cámara y empezar una sesión desde cero: si el dispositivo no se hubiera liberado, el estado pasaría a `ERROR` con un mensaje de cámara.

Los resultados observados en la validación del 2026-11-30 están en `docs/validation/backend-camera.md`. La persistencia SQLite se comprobó con un motor simulado (sesión `COMPLETED`, una evaluación y eventos con `id`) y con cámara real en dos ciclos `start→stop→start→stop` sobre una base temporal: dos sesiones `COMPLETED`, evaluaciones y eventos persistidos, WAL y `PRAGMA user_version=1`. La recuperación de eventos tras reiniciar el backend con una base real queda pendiente.

## 8. Ejecutar las pruebas

Desde la raíz del repositorio:

```powershell
.\.venv\Scripts\python.exe -m pytest
```

Las pruebas no requieren cámara. Ejecutar `pytest` desde `vision/` produce `ModuleNotFoundError: No module named 'vision'`; el directorio de trabajo debe ser la raíz.

## 9. Integración continua

El flujo `.github/workflows/ci.yml` está configurado para Windows con Python 3.13. Instala las dependencias fijadas, verifica su consistencia con `pip check`, compila `vision/`, `config/` y `backend/` con `compileall` y ejecuta `pytest`.

Linux todavía no forma parte de la matriz de CI. La ejecución remota verificada es la #1 del 2026-10-23. La integración continua no sustituye la validación con cámara.

## 10. Problemas comunes

### No se encuentra el módulo `vision`

Ejecuta las pruebas desde la raíz del repositorio, no desde `vision/`.

### No se encuentra el modelo

Comprueba que exista `vision/models/face_landmarker.task`. Si falta, descárgalo con los comandos de la sección 5.

### La cámara no se abre

Comprueba que no esté siendo utilizada por otra aplicación y que el sistema tenga permisos de acceso a la webcam. El prototipo abre el dispositivo `0` por defecto.

### Falla la instalación de dependencias

Confirma que estás usando Python 3.13 y el intérprete de `.venv`. No instales las dependencias globalmente.

### `GET /health` devuelve 404

La ruta de comprobación del backend es `GET /api/health`. No existe `/health`; un cliente externo que la solicite recibirá `404 Not Found`.

### `409` al iniciar, detener o recalibrar

`POST /api/monitoring/start` devuelve `409` si ya hay una sesión activa. `POST /api/monitoring/stop` y `POST /api/monitoring/recalibrate` devuelven `409` si el monitoreo no está en ejecución. Consulta `GET /api/monitoring` para conocer el estado actual.

### `RUNNING` sin `snapshot`

Es el arranque en frío: el servicio ya está en ejecución, pero la cámara y el modelo aún no han entregado el primer fotograma. Espera unos segundos. Si el estado sigue así después de ~30 s, revisa la cámara, el modelo y el registro del backend; un fallo real termina en `ERROR` con un mensaje en el campo `error`.

### La base SQLite no se crea o aparece bloqueada

Comprueba que el proceso tenga permisos de escritura sobre `data/` y que la ruta configurada en `[storage]` sea válida. Si un fallo de inicialización impide arrancar el backend, revisa el log: la base no se crea de forma silenciosa. Para copiar el historial con el backend en ejecución, usa la API de respaldo de SQLite en lugar de copiar el archivo `.db` a mano, porque los cambios recientes pueden estar en el archivo `-wal`.

## 11. Documentos relacionados

- `README.md`: descripción, estado, instalación resumida y estructura.
- `docs/MVP_SCOPE.md`: alcance del MVP, decisiones, contratos y backlog.
- `docs/PROJECT_STATUS.md`: estado detallado, limitaciones y pendientes.
- `docs/validation/M1.md`: smoke test técnico y limitaciones.
- `docs/validation/backend-camera.md`: validación del backend con cámara del 2026-11-30.
- `AGENTS.md`: reglas permanentes del proyecto.
- `MEMORY.md`: memoria entre sesiones.
- `CHANGELOG.md`: registro de cambios.
