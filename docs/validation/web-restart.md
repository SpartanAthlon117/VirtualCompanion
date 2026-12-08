# Validación del panel web y del reinicio del backend

## Fecha

2026-12-07.

## Tipo de validación

Prueba manual del panel web local y del backend con cámara real:
estabilidad de la interfaz, inicio y parada de sesión, persistencia en
SQLite, reinicio abrupto del backend y recuperación de una sesión huérfana.
**No** es una validación funcional controlada, una validación con
participantes ni una validación clínica. No se guardaron imágenes ni video.

## Entorno

| Elemento | Valor |
|---|---|
| Sistema operativo | Windows |
| Python | 3.13 |
| FastAPI | 0.163.0 |
| uvicorn | 0.54.0 |
| MediaPipe | 1.1.1 |
| OpenCV | 4.14.0.94 |
| Cámara | índice 0, 640 × 480 |
| Modelo | `vision/models/face_landmarker.task` |
| Backend | `python -m backend` en `http://127.0.0.1:8000` |
| Base de datos | `data/virtualcompanion.db` |
| Almacenamiento de imágenes | Ninguno |

## Corrección de estabilidad de la interfaz

La versión anterior de la interfaz intentaba montar un avatar 2D al cargar
`app.js`. En un módulo ES (modo estricto) la asignación `svg.className = …`
lanza una excepción porque `SVGElement.className` es de solo lectura
(`SVGAnimatedString`). El módulo se detenía antes de inicializar `avatar` y
el clic en «Iniciar monitoreo» producía:

```
No se pudo iniciar: can't access lexical declaration 'avatar' before initialization
```

Corrección aplicada y commiteada (`1c44fcd`):

- El avatar se retiró de la interfaz activa (`index.html`, `app.js`) hasta
  una fase posterior.
- `web/avatar.js` queda como módulo inactivo, con `setAttribute("class", …)`
  en lugar de `svg.className`, guardia para contenedor ausente y flash sin
  perder la clase de estado.
- `index.html` sirve `/app.js?v=2` para evitar cachés antiguas.
- Una prueba de regresión comprueba que el avatar no está cableado al shell
  y que `/avatar.js` sigue disponible.

Tras la corrección, el operador confirmó en el navegador que «Iniciar
monitoreo» funciona sin el error TDZ y que el panel muestra el estado y las
métricas en vivo.

## Procedimiento de persistencia y reinicio

1. Arrancar `python -m backend` y comprobar `GET /api/health`.
2. Ejecutar `POST /api/monitoring/start` y esperar a `RUNNING` con cámara.
3. Dejar correr la sesión unos segundos y ejecutar
   `POST /api/monitoring/stop`.
4. Consultar la base y la API de historial: la sesión debe quedar
   `COMPLETED` con sus evaluaciones y eventos.
5. Terminar el proceso del backend de forma abrupta, sin parada ordenada.
6. Arrancar de nuevo el backend y consultar `GET /api/sessions`, el detalle
   de la sesión y su base SQLite.
7. Iniciar otra sesión, esperar a `RUNNING` y matar el backend sin detenerla.
8. Arrancar de nuevo el backend y comprobar que la sesión huérfana pasa a
   `ABORTED` y que ninguna sesión queda en `RUNNING`.

## Resultados de la sesión detenida

| Comprobación | Resultado observado |
|---|---|
| `POST /api/monitoring/start` | `202 Accepted`; `STARTING` y después `RUNNING`; sesión #12 |
| Cámara | Abierta; rostro presente; calibración completada |
| Calibración | 121 muestras; EAR de referencia 0.4171; umbral ocular 0.2920 |
| Parpadeos al detener | 11 |
| PERCLOS final | 0.0571 (5.7 %) |
| Estado de evaluación | `NORMAL`, `alert_level: NONE` |
| `POST /api/monitoring/stop` | `STOPPED`; `session_id` 12 conservado |
| Duración aproximada | 46 s |
| Evaluaciones persistidas | 6 |
| Eventos persistidos | 18 |
| Estado en SQLite | `COMPLETED` |

## Resultados del reinicio

| Comprobación | Resultado observado |
|---|---|
| Cierre del backend | Proceso terminado abruptamente tras la sesión `COMPLETED` |
| `GET /api/health` tras reiniciar | `200 OK` |
| `GET /api/sessions?limit=50` | 12 sesiones; la #12 sigue `COMPLETED` |
| `GET /api/sessions/12` | Detalle disponible |
| `GET /api/sessions/12/assessments` | 6 registros |
| `GET /api/sessions/12/events` | 18 registros |
| Sesiones `RUNNING` | 0 |
| Consulta directa a SQLite | Sesión #12 `COMPLETED`; 0 sesiones `RUNNING` |

## Resultados de la sesión huérfana

| Comprobación | Resultado observado |
|---|---|
| `POST /api/monitoring/start` | Sesión #13; `STARTING` y después `RUNNING` |
| Calibración | Completada; 121 muestras |
| Backend terminado sin `stop` | Proceso matado con la sesión activa |
| Estado tras reiniciar | Sesión #13 en `ABORTED` |
| `ended_at` de #13 | Registrado por la recuperación de huérfanas |
| Evaluaciones de #13 | 2 |
| Eventos de #13 | 3 |
| Sesiones `RUNNING` | 0 |

## Registro y privacidad

- No se generaron imágenes, video ni datos personales; solo se conservaron
  `data/virtualcompanion.db` y el log textual de métricas.
- El log no contiene `Traceback` ni errores nuevos. Las entradas `CRITICAL`
  observadas corresponden a alertas de fatiga reales de pruebas anteriores,
  no a fallos del backend.
- No se modificaron umbrales, contratos de API ni el comportamiento del CLI.

## Limitaciones

- Una sola persona, una sola cámara y pocas sesiones.
- Sin protocolo controlado ni ground truth; no se evalúa precisión de las
  alertas ni su utilidad para estimar fatiga.
- El reinicio abrupto se provocó intencionalmente para comprobar la
  recuperación; no representa un corte de energía real.
- La validación visual de la interfaz es básica y no sustituye una revisión
  de layout, accesibilidad o compatibilidad entre navegadores.
- Los resultados no validan el sistema como dispositivo médico ni como
  mecanismo de prevención de accidentes.
