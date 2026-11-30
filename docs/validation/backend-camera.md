# Validación del backend con cámara

## Fecha

2026-11-30.

## Tipo de validación

Prueba manual del backend local con cámara real: inicio y parada de la
sesión, calibración, difusión por WebSocket, eventos, alertas por cierre
ocular, recalibración y reinicio. **No** es una validación funcional
controlada, una validación con participantes ni una validación clínica.
No se guardaron imágenes ni video.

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
| Cliente de observación | WebSocket `ws://127.0.0.1:8000/ws/monitoring` |
| Almacenamiento de imágenes | Ninguno |

## Procedimiento

1. Iniciar el backend y comprobar `GET /api/health`.
2. Conectar un cliente al WebSocket y comprobar el mensaje `state` inicial.
3. Ejecutar `POST /api/monitoring/start`.
4. Esperar a que la cámara entregue el primer fotograma y a que termine la
   calibración.
5. Realizar parpadeos naturales y provocar cierres oculares de distinta
   duración.
6. Solicitar `POST /api/monitoring/recalibrate` y comprobar el reinicio de
   las métricas.
7. Ejecutar `POST /api/monitoring/stop`, comprobar `GET /api/health` y
   verificar que el servidor sigue respondiendo.
8. Ejecutar un segundo `POST /api/monitoring/start` para comprobar que la
   cámara quedó libre, y detener de nuevo la sesión.

## Resultados del ciclo de vida

| Comprobación | Resultado observado |
|---|---|
| `POST /api/monitoring/start` | `202 Accepted`; estado `STARTING` y después `RUNNING` |
| `GET /api/health` | `200 OK` |
| `GET /api/monitoring` | `200 OK` con el último estado conocido |
| WebSocket | `state` inicial y después `state`, `event` y `alert` con `sequence` |
| `POST /api/monitoring/stop` | `200 OK`; secuencia `STOPPING` → `STOPPED` |
| Latencia de `stop` | aproximadamente 1.3 s entre el último fotograma y `STOPPED` |
| Servidor tras `stop` | `GET /api/health` siguió devolviendo `200 OK` |
| Segundo `start` | `202 Accepted`; cámara reabierta y sesión nueva |
| Segundo `stop` | `STOPPING` → `STOPPED`; apagado limpio del servidor |

Tras `stop`, el `snapshot` conserva los últimos valores medidos. Lo que
determina el cierre de la sesión es `status: STOPPED`, no la ausencia de
datos en el `snapshot`.

## Sesión de evaluación y alertas

| Observación | Resultado |
|---|---|
| Calibración | Completada |
| Eventos recibidos | `BLINK`, `FACE_LOST`, `FACE_RECOVERED`, `PROLONGED_CLOSURE`, `CALIBRATION_COMPLETED` |
| Cierre de 1.5001 s | `ALERT FATIGUE_WARNING`; estado `WARNING` |
| Cierre de 3.0 s | `ALERT FATIGUE_CRITICAL`; estado `FATIGUE` |
| Recalibración | Completada en aproximadamente 5 s; métricas y estado reiniciados |
| Parada | `STOPPING` → `STOPPED` en aproximadamente 1.3 s |

Los umbrales utilizados son heurísticas experimentales. Que una alerta se
genere correctamente no demuestra que el sistema detecte fatiga.

## Sesión de parada y reinicio

Primera sesión:

| Métrica | Valor |
|---|---|
| Duración | 43.9 s |
| Parpadeos | 6 |
| PERCLOS final | 0.0286 |
| Cierres prolongados | 0 |
| Duración media del cierre | 0.2089 s |
| Frecuencia de parpadeo | 8.21 por minuto |
| `stop` | `STOPPING` → `STOPPED` |

Segunda sesión, iniciada después del `stop`:

| Métrica | Valor |
|---|---|
| Primer fotograma | `calibration.progress` 0.132, `blink_count` 0 |
| Calibración | Completada; `progress` 1.0 |
| Parpadeos | 3 |
| Parada | `STOPPING` → `STOPPED` |

El segundo `start` abrió la cámara y comenzó desde cero: calibración sin
completar, contador de parpadeos en 0 y PERCLOS sin valor. Si el `stop`
anterior no hubiera liberado el dispositivo, el segundo `start` habría
terminado en `ERROR` con un mensaje de cámara.

## Arranque en frío

En una de las ejecuciones, el servicio pasó a `RUNNING` con
`snapshot: null` y mantuvo ese estado durante unos 16 s antes del primer
fotograma. La cámara y el modelo se inicializan después de marcar el
estado como en ejecución. Por tanto, `RUNNING` con `snapshot: null` es un
estado legítimo de inicialización y no un error.

## Parpadeos de duración anómala

Se observaron eventos `BLINK` con duraciones de 23–57 ms, además de
parpadeos de 0.14–0.49 s. Los valores más cortos son compatibles con
artefactos de uno o dos fotogramas. No se aplicó ningún filtro de duración
mínima en esta validación y no se modificaron los umbrales. El filtro
queda pendiente para la fase de métricas.

## Limitaciones

- Una sola persona, una sola cámara y pocas sesiones.
- Sin protocolo controlado ni ground truth para parpadeos y cierres.
- Los cierres largos se provocaron de forma manual, no con un protocolo
  cronometrado independiente.
- No se confirmó visualmente el LED de la cámara; la liberación del
  dispositivo se comprobó mediante el reinicio exitoso.
- No se evaluó la precisión de las alertas ni su utilidad para estimar
  fatiga.
- Los resultados no validan el sistema como dispositivo médico ni como
  mecanismo de prevención de accidentes.

## Privacidad

No se almacenaron imágenes, video ni datos personales. Solo se conservaron
métricas agregadas y el registro textual de esta validación.
