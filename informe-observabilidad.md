# Informe de Bloque: Observabilidad
**Sistemas Distribuidos y Escalables — UFRO 2026**
**Entrega 2 · Ponderación 40%**

---

## 1. Descripción del bloque

### ¿Qué hace?

El bloque de **Observabilidad** dota al sistema de gimnasia distribuida de los **tres pilares**
(métricas, traces y logs) y de la capa de **actuación** (dashboards, SLOs y alertas) descritos en
las dos clases de la Unidad 5. Responde a tres preguntas operacionales distintas:

| Pregunta | Pilar | Herramienta |
|---|---|---|
| ¿Qué tan bien funciona ahora? (salud, degradación) | **Métricas** | Prometheus + Grafana |
| ¿Por qué tardó este request? (cuello de botella) | **Traces** | OpenTelemetry + Jaeger |
| ¿Qué dijo exactamente este servicio? (debugging) | **Logs** | Loki + Grafana Alloy |

Sobre las métricas se construye la capa de actuación: un **dashboard** con variables que sirve a
todos los servicios, **SLOs** con cálculo de **error budget** y **burn rate**, y **alertas** enrutadas
por **Alertmanager**.

### ¿Cómo encaja en el sistema?

El sistema tiene cinco servicios: un **Gateway** HTTP/REST que recibe peticiones externas y las
despacha vía gRPC a cuatro servicios internos (**User**, **Roster**, **Scoring**, **Results**). La
observabilidad es una **capa transversal no invasiva**: no modifica la lógica de negocio, instrumenta
en los límites de cada proceso (middleware HTTP, interceptores gRPC, stats handlers) y propaga el
contexto de trace automáticamente entre servicios.

```
                         Cliente REST
                              │ HTTP :8000
                              ▼
                ┌─────────────────────────┐
                │        GATEWAY          │  /metrics :8000  ── scrape ──►  PROMETHEUS :9090
                │  (Python · FastAPI)     │  spans OTLP ──────────────────►  JAEGER :16686
                │  middleware HTTP        │  logs JSON (stdout)               │   │
                │  + OTel gRPC client     │                                   │   │ evalúa reglas
                └──────────┬──────────────┘                                   │   ▼
            gRPC (traceparent propagado)                                      │ ALERTMANAGER :9093
       ┌───────────┬───────┼───────────┬───────────┐                         │
       ▼           ▼       ▼           ▼           ▼                         ▼
    USER        ROSTER  SCORING     RESULTS    node-exporter            GRAFANA :3000
   (Python)      (Go)    (Go)       (Python)      (host)          dashboards: métricas|logs|traces
   :8001        :9102   :9103       :9104         :9100                  │        │        │
       │           │       │           │                                 ▼        ▼        ▼
       └───────────┴───────┴───────────┴──── logs stdout ──► ALLOY ──► LOKI :3100  Jaeger  Prometheus
```

### Servicios involucrados y su instrumentación

| Servicio | Lenguaje | Métricas | Tracing | Logs |
|---|---|---|---|---|
| Gateway | Python | `BaseHTTPMiddleware` + `TrackedStub` | `FastAPIInstrumentor` + `GrpcInstrumentorClient/Server` | JSON con `trace_id` |
| User | Python | `grpc.ServerInterceptor` | `GrpcInstrumentorServer/Client` | JSON con `trace_id` |
| Results | Python | `grpc.ServerInterceptor` | `GrpcInstrumentorServer/Client` | JSON con `trace_id` |
| Roster | Go | `grpc.UnaryInterceptor` + `promauto` | `otelgrpc.NewServerHandler()` | stdout |
| Scoring | Go | `grpc.UnaryInterceptor` + `promauto` | `otelgrpc.NewServerHandler()` | stdout |
| node-exporter | — | exportador estándar (USE method) | — | — |

### Flujo completo de un request instrumentado (ej. `POST /athletes`)

1. El cliente hace `POST /athletes` al Gateway.
2. `FastAPIInstrumentor` abre el **span raíz** del trace; el `MetricsMiddleware` registra el instante de inicio.
3. El Gateway llama vía gRPC a Roster. `GrpcInstrumentorClient` inyecta el header W3C `traceparent`
   en la metadata gRPC; `TrackedStub` mide la latencia/estado de la llamada saliente.
4. Roster recibe la llamada. `otelgrpc.NewServerHandler()` **lee el `traceparent`** y crea un **span hijo**
   del mismo trace; su `UnaryInterceptor` de métricas registra latencia y resultado.
5. El Gateway responde. El middleware emite `http_requests_total{method,path,status_code}` y la duración.
6. Cada servicio escribe sus logs en JSON con el `trace_id` del span activo.
7. **Prometheus** scrapea `/metrics` cada 15 s. **Jaeger** recibe los spans vía OTLP. **Alloy** recoge los
   logs de stdout de cada contenedor y los empuja a **Loki**.
8. **Grafana** consulta los tres data sources: PromQL para métricas, TraceQL/Jaeger para el waterfall,
   LogQL para los logs filtrables por `trace_id`.

---

## 2. Decisiones técnicas

### Decisión 1 (métricas): middleware transversal vs. decoradores por endpoint

**Alternativa descartada — decorar cada ruta de FastAPI individualmente:**

```python
@app.post("/athletes")
async def create_athlete(body):
    with http_request_duration_seconds.labels("POST", "/athletes").time():
        ...
    http_requests_total.labels("POST", "/athletes", "200").inc()
```

**Decisión tomada — `BaseHTTPMiddleware`:** un único punto captura *toda* la actividad HTTP, incluyendo
rutas no reconocidas (404) y errores 500.

**Razonamiento:** el Gateway tiene ocho rutas que comparten lógica de despacho gRPC. Instrumentarlas una a
una acopla negocio y observabilidad y se rompe al agregar una ruta nueva (se olvida instrumentar). El
middleware da visibilidad completa del tráfico real y solo requirió un caso especial: excluir `/metrics`
para que los scrapes de Prometheus no inflen el tráfico (`_should_skip_path`).

### Decisión 2 (cardinalidad): labels estructurales vs. labels de negocio

**Alternativa descartada — labels por entidad** (`gymnast_rut`, `championship_id`, `judge_rut`). Con 500
gimnastas × 100 campeonatos × 15 métodos = **750.000 series temporales** activas → Prometheus inutilizable.

**Decisión tomada — labels de baja cardinalidad estructural:**

| Label | Cardinalidad | Qué responde |
|---|---|---|
| `method` | ~15 | ¿Qué operación falla o es lenta? |
| `status` | 2 (`ok`/`error`) | ¿Hay errores? |
| `path` | ~8 | ¿Qué endpoint tiene más tráfico? |
| `service` | 4 | ¿Desde qué servicio falla el gateway? |

Cardinalidad máxima: `15 × 2 = 30` series por servicio gRPC. **Razonamiento:** cada combinación de labels es
una serie en memoria y disco (warning explícito del documento Semana 10). El análisis por entidad se hace en
la base de datos del sistema, no en el dashboard operacional.

### Decisión 3 (tracing): auto-instrumentación OpenTelemetry vs. spans manuales

**Alternativa descartada — crear spans a mano** con `tracer.Start(ctx, ...)` y `span.End()` en cada handler,
propagando manualmente el `traceparent` en cada llamada gRPC. Esto ensucia la lógica con código de
instrumentación y es fácil olvidar el `defer span.End()` (sin él, el span no aparece en Jaeger).

**Decisión tomada — auto-instrumentación estándar OTel:** `otelgrpc.NewServerHandler()` (Go) y
`GrpcInstrumentorServer/Client` + `FastAPIInstrumentor` (Python). El **exporter se configura por variable de
entorno** (`OTEL_EXPORTER_OTLP_ENDPOINT=http://jaeger:4318`), no en el código.

**Razonamiento:** OpenTelemetry es **el estándar, no la herramienta** (documento Semana 11). La
auto-instrumentación propaga el contexto W3C `traceparent` entre los cinco servicios sin tocar la lógica, y
si mañana se cambia Jaeger por Tempo/Datadog solo cambia el exporter, no la instrumentación. El trade-off es
menos control fino sobre los nombres de span, aceptable porque el waterfall a nivel gRPC ya identifica el
cuello de botella.

### Decisión 4 (alertas): alertar en síntomas (burn rate) vs. alertar en causas (CPU/memoria)

**Alternativa descartada — alertas por causa** (`CPU > 80%`, `memoria > 70%`). El usuario no percibe CPU al
80%; el servicio puede responder perfectamente → falsos positivos a las 3am (escenario del documento).

**Decisión tomada — alertar en síntomas con multi-ventana de burn rate.** SLO objetivo: **99% de requests gRPC
exitosos** (error budget 1%). La alerta crítica se dispara con **burn rate > 14.4** (budget mensual agotado en
~2 días) confirmado en dos ventanas (1h **y** 5m) para evitar disparos por picos transitorios:

```promql
( sum(rate(grpc_requests_total{status="error"}[1h])) by (job)
  / sum(rate(grpc_requests_total[1h])) by (job) ) / (1 - 0.99) > 14.4
and
( ...[5m]... ) / (1 - 0.99) > 14.4
```

**Razonamiento:** "toda alerta debe requerir acción" (Google SRE). El burn rate es la señal correcta para
despertar a alguien porque mide la **velocidad de consumo del error budget** desde la perspectiva del usuario.
La doble ventana (larga para significancia, corta para confirmar que sigue ocurriendo) es el patrón del SRE
Workbook. Se complementa con alertas de síntoma directas (`HighErrorRate > 5%`, `HighLatencyP99 > 2s`,
`TargetDown`).

---

## 3. Comportamiento ante fallos

### 3.1 Prometheus no puede scrapear un servicio (target down)
El servicio sigue operando: exponer `/metrics` es independiente del path de negocio. Prometheus marca el
target `down` en `/targets`, aparece un hueco en Grafana y la regla `TargetDown` (`up == 0` por 1m) dispara una
alerta crítica. **Recuperación:** al volver el servicio, Prometheus retoma el scrape en el siguiente ciclo
(15 s) sin intervención manual.

### 3.2 Un consumer/handler gRPC lanza una excepción
El interceptor de métricas usa `try/except/finally` (Python) y captura el `err` antes de retornar (Go). El
`finally`/chequeo garantiza registrar `status="error"` aunque haya excepción, y **siempre se re-lanza**: el
comportamiento ante el cliente no cambia, solo queda visible en la tasa de error. El span de OTel también
registra el error (`RecordError`) y aparece marcado en rojo en el waterfall de Jaeger.

### 3.3 Un request excede el límite (latencia alta)
Las métricas dicen **QUÉ** está mal (`HighLatencyP99 > 2s` dispara); el **trace** dice **DÓNDE**: el waterfall
de Jaeger muestra qué span consumió el tiempo (p. ej. una query lenta a Mongo). Del `trace_id` del span se
salta en Grafana a los logs de Loki de ese request exacto. Este es el flujo métrica → trace → log completo.

### 3.4 Jaeger o el endpoint OTLP no responde
El tracing es **best-effort y degradado con gracia**: el `BatchSpanProcessor` (Python) y el `WithBatcher`
(Go) bufferizan y descartan spans si el backend no responde; el path de negocio nunca se bloquea por el
exporter. Si `OTEL_EXPORTER_OTLP_ENDPOINT` no está definido, `init_tracing()`/`tracing.Init()` quedan en
**no-op** y el servicio arranca igual.

### 3.5 Loki o Alloy se caen
Los servicios siguen escribiendo a stdout (Docker retiene los logs del contenedor). Alloy reanuda la lectura
desde su posición al volver; solo se pierden logs de contenedores que hayan sido recreados durante la caída.
Ningún servicio depende de Loki para funcionar.

### 3.6 Grafana se cae
Impacto cero: Grafana solo **lee** de Prometheus/Loki/Jaeger, no participa del path de instrumentación. Al
volver, muestra el histórico completo del período caído (los datos los almacenan los backends, no Grafana).

### 3.7 Prometheus se cae
Modelo **pull**: si nadie scrapea, esos datos no se guardan. Los servicios siguen acumulando métricas en
memoria; al volver Prometheus retoma el scrape sin histórico del período caído.

### 3.8 Reinicio de un servicio (counter reset)
`Counter` e `Histogram` viven en memoria → se reinician a cero. Prometheus detecta el "counter reset" y
`rate()`/`increase()` lo manejan sin generar valores negativos.

---

## 4. Trade-offs y limitaciones

### Limitación 1: solo se instrumentan llamadas gRPC unarias
El interceptor Python retorna el handler sin envolver si `handler.unary_unary is None` (streaming no
instrumentado). En el sistema actual **todos los métodos son unarios**, así que no afecta. Si se agregara un
endpoint de streaming (p. ej. resultados en vivo), ese tráfico sería invisible para las métricas.
**Por qué se aceptó:** instrumentar streaming triplica la complejidad (cuatro variantes + manejo de
iteradores) para un caso que hoy no existe.

### Limitación 2: sampling de traces al 100%
La configuración actual exporta **todos** los spans (sin `TraceIDRatioBased`). El documento advierte que
"sin sampling, 100% de requests satura Jaeger en producción". **Por qué se aceptó:** en un entorno académico
con tráfico bajo, el 100% maximiza la visibilidad para la demo y la corrección; en producción real se
configuraría 10% cambiando solo el sampler (una línea), sin tocar la instrumentación.

### Limitación 3: buckets de histograma fijos y no ajustados por servicio
Todos usan `[.005,.01,.025,.05,.1,.25,.5,1,2.5,5]`. Si un servicio opera siempre <5ms o >5s, los percentiles
de `histogram_quantile()` pierden precisión. **Por qué se aceptó:** ajustar buckets requiere observar la
distribución real primero, histórico que no existe en un sistema recién instrumentado; el set elegido es el
recomendado por `client_golang`.

### Limitación 4: umbrales de SLO/burn rate arbitrarios
El SLO de 99% y los burn rates 14.4/6 son los valores canónicos del SRE Workbook, **no calibrados** con
tráfico real de este sistema. Sin un mes de datos no se puede saber si 99% es alcanzable o demasiado
laxo/estricto. **Por qué se aceptó:** son el punto de partida estándar y razonable; el ajuste fino es un
ejercicio post-producción que requiere datos históricos.

### Limitación 5: modelo pull pierde hasta 15 s ante crash
Si un servicio crashea en el segundo 14 del ciclo, esas métricas nunca se recogieron. Un modelo push
(StatsD) limitaría la pérdida al buffer en tránsito. **Por qué se aceptó:** pull es el estándar de facto,
simplifica el despliegue (los servicios no saben dónde está Prometheus), facilita el service discovery y
evita que un servicio misbehaving sature el servidor de métricas. 15 s de pérdida es aceptable sin SLOs de
cuatro nueves.

### Limitación 6: Alertmanager sin receiver externo real
El routing/grouping/inhibition está configurado, pero los receivers apuntan a un webhook nulo (no hay
Slack/PagerDuty porque requieren secretos). Las alertas son visibles en la UI de Alertmanager (:9093) pero no
notifican fuera. **Por qué se aceptó:** demuestra el pipeline completo de alertas sin exponer credenciales;
conectar un receiver real es cambiar la sección `receivers` del YAML.

---

## Apéndice A: Métricas por servicio

### Gateway (`:8000/metrics`)
| Métrica | Tipo | Labels |
|---|---|---|
| `http_requests_total` | Counter | `method, path, status_code` |
| `http_request_duration_seconds` | Histogram | `method, path` |
| `grpc_outbound_calls_total` | Counter | `service, method, status` |
| `grpc_outbound_call_duration_seconds` | Histogram | `service, method` |

### User (`:8001`) · Results (`:9104`)
| Métrica | Tipo | Labels |
|---|---|---|
| `grpc_requests_total` | Counter | `method, status` |
| `grpc_request_duration_seconds` | Histogram | `method` |

### Roster (`:9102`) · Scoring (`:9103`)
| Métrica | Tipo | Labels |
|---|---|---|
| `grpc_requests_total` | Counter | `method, status` |
| `grpc_request_duration_seconds` | Histogram | `method` |
| `go_goroutines`, `process_*` | Gauge | runtime Go (Saturación, automático) |

## Apéndice B: PromQL / LogQL clave

```promql
# Tráfico gRPC por servicio
sum(rate(grpc_requests_total[5m])) by (job)
# Tasa de error gRPC
sum(rate(grpc_requests_total{status="error"}[5m])) by (job)
# p99 de latencia
histogram_quantile(0.99, sum(rate(grpc_request_duration_seconds_bucket[5m])) by (job, le))
# SLI: % éxito
sum(rate(grpc_requests_total{status="ok"}[5m])) / sum(rate(grpc_requests_total[5m]))
# Burn rate (SLO 99%)
(sum(rate(grpc_requests_total{status="error"}[1h])) by (job)
 / sum(rate(grpc_requests_total[1h])) by (job)) / (1 - 0.99)
```

```logql
{service="gateway"} | json | trace_id="<id>"     # logs de un request por trace_id
{service="roster-service", level="error"}          # errores de un servicio
```

## Apéndice C: Stack de observabilidad (puertos)

| Componente | URL | Rol |
|---|---|---|
| Grafana | http://localhost:3000 (admin/admin) | Visualización unificada |
| Prometheus | http://localhost:9090 | TSDB + scrape + reglas |
| Alertmanager | http://localhost:9093 | Routing de alertas |
| Jaeger | http://localhost:16686 | Waterfall de traces |
| Loki | http://localhost:3100 | Agregación de logs |
| node-exporter | http://localhost:9100 | Métricas USE del host |
