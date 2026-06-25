# Informe de Bloque: Observabilidad
**Sistemas Distribuidos y Escalables — UFRO 2026**

---

## 1. Descripción del bloque

### ¿Qué hace?

El bloque de observabilidad instrumenta los cinco microservicios del sistema de gimnasia distribuida con métricas siguiendo el modelo de los **4 Golden Signals** (Google SRE Book): Latencia, Tráfico, Errores y Saturación. Las métricas se exponen en formato Prometheus desde cada servicio, son recolectadas por un servidor Prometheus central cada 15 segundos, y se visualizan en un dashboard Grafana provisionado automáticamente.

### ¿Cómo encaja en el sistema?

El sistema está compuesto por cinco servicios: un **Gateway** HTTP/REST que recibe peticiones externas y las despacha vía gRPC a cuatro servicios internos (**User**, **Roster**, **Scoring**, **Results**). La observabilidad opera como una capa transversal no invasiva: no modifica la lógica de negocio de ningún servicio, sino que intercepta cada request en los límites del proceso.

```
Cliente REST
     │ HTTP :8000
     ▼
  GATEWAY  ──────── /metrics :8000  ◄── Prometheus
  (Python)
     │ gRPC
  ┌──┼──┬──────────┐
  ▼  ▼  ▼          ▼
USER  ROSTER  SCORING  RESULTS
:8001  :9102   :9103    :9104    ◄── Prometheus (scrape cada 15s)
                                          │
                                          ▼
                                       GRAFANA :3000
                                  (dashboard automático)
```

### Servicios involucrados y su instrumentación

| Servicio | Lenguaje | Mecanismo | Señales cubiertas |
|---|---|---|---|
| Gateway | Python | `BaseHTTPMiddleware` (HTTP entrante) + `TrackedStub` (gRPC saliente) | Latencia, Tráfico, Errores |
| User | Python | `grpc.ServerInterceptor` | Latencia, Tráfico, Errores |
| Results | Python | `grpc.ServerInterceptor` | Latencia, Tráfico, Errores |
| Roster | Go | `grpc.UnaryInterceptor` + `promauto` | Latencia, Tráfico, Errores, Saturación (goroutines, runtime) |
| Scoring | Go | `grpc.UnaryInterceptor` + `promauto` | Latencia, Tráfico, Errores, Saturación (goroutines, runtime) |
| node-exporter | — | exportador estándar | Saturación a nivel VM (CPU, memoria del host) |

### Flujo completo de una métrica (ejemplo: request al endpoint `/athletes`)

1. El cliente hace `POST /athletes` al Gateway.
2. El `MetricsMiddleware` del Gateway registra el instante de inicio (`time.perf_counter()`).
3. El Gateway llama vía gRPC al servicio Roster. El `TrackedStub` intercepta la llamada saliente y registra duración y estado.
4. Roster recibe la llamada gRPC. Su `UnaryInterceptor` registra latencia y resultado antes de retornar.
5. El Gateway retorna la respuesta HTTP. El middleware registra `http_requests_total{method="POST", path="/athletes", status_code="200"}` y la duración.
6. Prometheus scrapea `/metrics` de Gateway y Roster cada 15 segundos y almacena las series temporales.
7. Grafana ejecuta las queries PromQL contra Prometheus y renderiza los paneles del dashboard.

---

## 2. Decisiones técnicas

### Decisión 1: Middleware transversal vs. decoradores por endpoint (Gateway HTTP)

**Alternativa descartada: Instrumentación por endpoint con decoradores**

La primera aproximación considerada fue decorar cada función de ruta de FastAPI de forma individual:

```python
# Alternativa descartada
@app.post("/athletes")
async def create_athlete(body: AthleteIn):
    with http_request_duration_seconds.labels("POST", "/athletes").time():
        result = await _handle(body)
    http_requests_total.labels("POST", "/athletes", "200").inc()
    return result
```

**Decisión tomada: `BaseHTTPMiddleware` de Starlette**

```python
class MetricsMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if self._should_skip_path(request.url.path):
            return await call_next(request)
        start = time.perf_counter()
        status = "500"
        try:
            response = await call_next(request)
            status = str(response.status_code)
            return response
        finally:
            http_requests_total.labels(...).inc()
            http_request_duration_seconds.labels(...).observe(...)
```

**Razonamiento:** El Gateway tiene ocho rutas y varias de ellas comparten lógica de despacho gRPC. Instrumentarlas individualmente requeriría modificar ocho funciones existentes, introduciendo acoplamiento entre la lógica de negocio y la observabilidad. Además, si se agrega una nueva ruta se puede olvidar agregar la instrumentación. El middleware captura *toda* la actividad HTTP en un único lugar, incluyendo rutas que FastAPI no reconoce (que retornan 404), lo que da visibilidad completa del tráfico real recibido.

El único caso que requirió manejo especial fue excluir `/metrics` del conteo, para que los scrapes de Prometheus no inflen artificialmente las métricas de tráfico del gateway (`_should_skip_path`).

---

### Decisión 2: Diseño de cardinalidad de labels

**Alternativa descartada: Labels de alta cardinalidad por entidad de negocio**

En un sistema de gimnasia competitiva es tentador incluir labels como `gymnast_rut`, `championship_id` o `judge_rut` para saber exactamente qué entidad generó cada request. En un sistema con 500 gimnastas y 100 campeonatos, esto generaría hasta `500 × 100 × 15 métodos = 750.000` series temporales activas solo en los contadores gRPC.

**Decisión tomada: Labels de baja cardinalidad estructural**

| Label usado | Cardinalidad máxima | Qué responde |
|---|---|---|
| `method` | ~15 valores (nombres gRPC) | ¿Qué operación falla o es lenta? |
| `status` | 2 valores (`ok`/`error`) | ¿Hay errores? |
| `path` | ~8 valores (rutas HTTP) | ¿Qué endpoint tiene más tráfico? |
| `service` | 4 valores (nombres de servicios) | ¿Desde qué servicio falla el gateway? |

Cardinalidad máxima resultante: `15 × 2 = 30` series por servicio gRPC, `8 × 15 × ~10 = 1.200` para el gateway HTTP. Prometheus maneja cómodamente estas series en memoria.

**Razonamiento:** Prometheus almacena cada combinación única de labels como una serie temporal separada en memoria y en disco. Alta cardinalidad con datos de negocio (RUTs, IDs de campeonato) degrada Prometheus hasta hacerlo inutilizable y no aporta valor en un dashboard operacional. Para análisis por entidad existe la base de datos del sistema.

---

## 3. Comportamiento ante fallos

### 3.1 Prometheus no puede scrapeear un servicio

**Escenario:** El servicio se cae o el puerto `/metrics` no responde.

**Comportamiento:** Prometheus marca el target como `down` en su UI (`/targets`). El servicio afectado continúa funcionando con normalidad: la exposición del endpoint `/metrics` es completamente independiente del path de negocio. Las últimas métricas quedan en memoria del proceso y se perderán si el proceso no se recupera antes del próximo scrape. Prometheus no tiene datos para ese intervalo, lo que aparecerá como un hueco en los gráficos de Grafana.

**Recuperación:** Cuando el servicio vuelve a estar disponible, Prometheus retoma el scrape automáticamente en el siguiente ciclo (15 segundos). No requiere intervención manual.

---

### 3.2 El interceptor de métricas encuentra una excepción

**Escenario:** El handler gRPC lanza una excepción no manejada dentro del `MetricsInterceptor`.

**Comportamiento:** El wrapper usa `try/except/finally` en todos los servicios Python y `defer` en los servicios Go. El bloque `finally` garantiza que la métrica se registra incluso si hay excepción:

```python
# metrics.py (User, Results)
try:
    response = behavior(request, context)
    status = MetricsInterceptor._status_from_context(context)
    return response
except Exception:
    status = "error"    # la excepción queda registrada como error
    raise               # se re-lanza sin modificar
finally:
    grpc_requests_total.labels(method=method_name, status=status).inc()
    grpc_request_duration_seconds.labels(method=method_name).observe(
        time.perf_counter() - start
    )
```

La excepción nunca queda "tragada" por el interceptor: siempre se re-lanza, por lo que el comportamiento del servicio ante el cliente no cambia. La métrica simplemente registra `status="error"`.

---

### 3.3 El `MetricsMiddleware` del Gateway encuentra una excepción HTTP

**Escenario:** Una ruta del Gateway lanza una excepción no manejada (ej. error de validación, timeout gRPC).

**Comportamiento:** El middleware inicializa `status = "500"` antes de llamar al handler. Si el handler lanza una excepción, el `finally` registra `status_code="500"` y la duración real hasta el momento del fallo:

```python
status = "500"
try:
    response = await call_next(request)
    status = str(response.status_code)
    return response
finally:
    http_requests_total.labels(method=method, path=path, status_code=status).inc()
    http_request_duration_seconds.labels(method=method, path=path).observe(duration)
```

Esto asegura que los errores 500 no desaparecen de las métricas: quedan visibles en la tasa de error del dashboard.

---

### 3.4 Grafana se cae

**Comportamiento:** Impacto cero en los servicios y en Prometheus. Grafana solo lee datos de Prometheus; no escribe ni participa en el path de instrumentación. Los datos siguen siendo scrapeados y almacenados por Prometheus. Cuando Grafana vuelve, el dashboard muestra el histórico completo del período caído.

---

### 3.5 Prometheus se cae

**Comportamiento:** Los servicios continúan funcionando y las métricas siguen acumulándose en memoria de cada proceso. Prometheus no scrapea durante su downtime, por lo que esos datos se pierden definitivamente: el modelo pull implica que si nadie pregunta, los datos no se guardan. Cuando Prometheus vuelve, retoma el scrape desde ese momento sin histórico del período caído.

---

### 3.6 Reinicio de un servicio

**Comportamiento:** Los contadores (`Counter`) y los histogramas (`Histogram`) se reinician a cero porque viven en memoria del proceso. Prometheus detecta el reinicio automáticamente porque los valores de los contadores retroceden: sus funciones `rate()` e `increase()` manejan correctamente el "counter reset" y no generan valores negativos en los gráficos.

---

## 4. Trade-offs y limitaciones

### Limitación 1: Solo se instrumentan llamadas gRPC unarias (`unary_unary`)

El interceptor Python verifica `handler.unary_unary is None` y retorna el handler sin wrappear si la condición es verdadera:

```python
if handler.unary_unary is None:
    return handler  # streaming no instrumentado
```

Esto significa que los métodos gRPC de tipo server-streaming, client-streaming o bidirectional-streaming **no generan métricas**. En el sistema actual todos los métodos expuestos son unarios, por lo que esto no afecta a la implementación. Sin embargo, si en el futuro se agrega un endpoint de streaming (por ejemplo, para transmitir resultados en tiempo real), ese tráfico será invisible para el sistema de observabilidad.

**Por qué se aceptó:** Instrumentar streaming requiere wrappers distintos para cada variante (`unary_stream`, `stream_unary`, `stream_stream`) y manejo de iteradores, lo que triplica la complejidad del interceptor para un caso de uso que no existe en el sistema actual.

---

### Limitación 2: Detección del status gRPC usa internals privados como fallback

La función `_status_from_context` determina si una llamada gRPC resultó en error inspeccionando el contexto de servidor:

```python
@staticmethod
def _status_from_context(context) -> str:
    code_getter = getattr(context, "code", None)
    code = code_getter() if callable(code_getter) else None
    if code is None:
        state = getattr(context, "_state", None)   # API privada de grpcio
        code = getattr(state, "code", None)
    return "error" if code not in (None, grpc.StatusCode.OK) else "ok"
```

El fallback a `context._state.code` accede a un atributo interno no documentado de `grpcio`. Este atributo puede cambiar de nombre o desaparecer en versiones futuras de la librería sin aviso.

**Por qué se aceptó:** La API pública `context.code()` no siempre retorna el código correcto cuando el handler no llama explícitamente a `context.set_code()` antes de retornar. El fallback fue necesario para detectar errores en handlers que usan el patrón "raise grpc.RpcError" en lugar de "set_code + return". Se acepta el riesgo porque el sistema fija la versión de `grpcio` en `requirements.txt` y los tests del interceptor verifican el comportamiento esperado.

---

### Limitación 3: Los buckets del histograma son fijos y no están ajustados por servicio

Todos los servicios usan los mismos buckets de latencia:

```python
_BUCKETS = [.005, .01, .025, .05, .1, .25, .5, 1, 2.5, 5]
```

Estos buckets tienen resolución razonable para latencias entre 5ms y 5 segundos. Si un servicio opera consistentemente bajo 5ms (ej. User Service en condiciones normales) o sobre 5 segundos (ej. Scoring con cálculos pesados), los percentiles calculados con `histogram_quantile()` serán imprecisos porque las observaciones caerán en un único bucket en lugar de estar distribuidas.

**Por qué se aceptó:** Ajustar los buckets por servicio requiere observar la distribución real de latencias en producción durante un período representativo antes de poder definirlos. Con el sistema recién instrumentado no existe ese histórico. El set de buckets elegido cubre el rango operacional esperado para servicios gRPC internos de bajo cómputo y es el recomendado por la documentación de `prometheus/client_golang`.

---

### Limitación 4: Modelo pull de Prometheus implica pérdida de datos ante crash

Prometheus recolecta métricas activamente cada 15 segundos (modelo pull). Si un servicio falla en el segundo 14 del ciclo, las métricas de esos 14 segundos se pierden: nunca fueron recogidas. En un modelo push (ej. StatsD, InfluxDB line protocol) el servicio envía las métricas en el momento en que ocurren, por lo que la pérdida ante crash se limita al buffer en tránsito.

**Por qué se aceptó:** Prometheus es el estándar de facto en observabilidad de microservicios. Su modelo pull simplifica el despliegue (los servicios no necesitan saber dónde está el servidor de métricas), facilita el descubrimiento de servicios, y evita que un servicio misbehaving sature el servidor de métricas con writes. La pérdida de 15 segundos de datos ante un crash es un trade-off aceptable para un sistema de gimnasia que no tiene SLOs de disponibilidad de cuatro nueves.

---

## Apéndice: Métricas completas por servicio

### Gateway (`/metrics` en `:8000`)
| Métrica | Tipo | Labels |
|---|---|---|
| `http_requests_total` | Counter | `method, path, status_code` |
| `http_request_duration_seconds` | Histogram | `method, path` |
| `grpc_outbound_calls_total` | Counter | `service, method, status` |
| `grpc_outbound_call_duration_seconds` | Histogram | `service, method` |

### User Service (`/metrics` en `:8001`) · Results Service (`/metrics` en `:9104`)
| Métrica | Tipo | Labels |
|---|---|---|
| `grpc_requests_total` | Counter | `method, status` |
| `grpc_request_duration_seconds` | Histogram | `method` |

### Roster Service (`/metrics` en `:9102`) · Scoring Service (`/metrics` en `:9103`)
| Métrica | Tipo | Labels |
|---|---|---|
| `grpc_requests_total` | Counter | `method, status` |
| `grpc_request_duration_seconds` | Histogram | `method` |
| `go_goroutines` | Gauge | — (runtime Go automático) |
| `process_resident_memory_bytes` | Gauge | — |
| `process_cpu_seconds_total` | Counter | — |
