# Observabilidad — Gimnasia Distribuida

## Qué se implementó

Stack de observabilidad completo (los **3 pilares** + capa de actuación), cubriendo las dos
clases de la Unidad 5:

- **Métricas (Semana 10):** 4 Golden Signals en los 5 microservicios → Prometheus → Grafana.
- **Actuar (Semana 11):**
  - **Grafana** con variable `$service` (un dashboard para todos los servicios) + paneles SLO/burn-rate + panel de logs.
  - **SLOs y alertas:** reglas de Prometheus (burn rate multi-ventana, error rate, p99, target down) enrutadas por **Alertmanager**.
  - **Distributed tracing:** OpenTelemetry en los 5 servicios con propagación W3C `traceparent` → **Jaeger**.
  - **Logs centralizados:** logging JSON con `trace_id` recolectado por **Grafana Alloy** → **Loki**.

Ver `informe-observabilidad.md` para el informe de bloque según rúbrica.

---

## Arquitectura de métricas

```
┌─────────────────────────────────────────────────────────────┐
│                    CLIENTE REST                             │
└──────────────────────┬──────────────────────────────────────┘
                       │ HTTP :8000
                       ▼
              ┌─────────────────┐
              │    GATEWAY      │  /metrics → :8000/metrics
              │  MetricsMiddle  │  (HTTP requests total + duration)
              │  TrackedStub    │  (gRPC saliente por servicio)
              └────────┬────────┘
         ┌─────────────┼─────────────┬────────────────┐
         │             │             │                │
    :50055        :8002          :8003           :50054
         ▼             ▼             ▼                ▼
   ┌──────────┐ ┌──────────┐  ┌──────────┐  ┌──────────────┐
   │  USER    │ │ ROSTER   │  │ SCORING  │  │   RESULTS    │
   │ (Python) │ │   (Go)   │  │   (Go)   │  │   (Python)   │
   │ /metrics │ │ /metrics │  │ /metrics │  │  /metrics    │
   │  :8001   │ │  :9102   │  │  :9103   │  │   :9104      │
   └──────────┘ └──────────┘  └──────────┘  └──────────────┘
         │             │             │                │
         └─────────────┴─────────────┴────────────────┘
                                │ scrape cada 15s
                                ▼
                     ┌──────────────────┐
                     │   PROMETHEUS     │  :9090
                     └────────┬─────────┘
                              │
                              ▼
                     ┌──────────────────┐
                     │    GRAFANA       │  :3000
                     └──────────────────┘
                     ┌──────────────────┐
                     │  NODE-EXPORTER   │  :9100 (CPU/mem VM)
                     └──────────────────┘
```

---

## Métricas expuestas por servicio

### Gateway (`:8000/metrics`)
| Métrica | Tipo | Labels | Signal |
|---|---|---|---|
| `http_requests_total` | Counter | `method, path, status_code` | Tráfico + Errores |
| `http_request_duration_seconds` | Histogram | `method, path` | Latencia |
| `grpc_outbound_calls_total` | Counter | `service, method, status` | Tráfico saliente |
| `grpc_outbound_call_duration_seconds` | Histogram | `service, method` | Latencia saliente |

El middleware excluye `/metrics` y `/metrics/` para que los scrapes de Prometheus no inflen el tráfico real del gateway.

### User Service (`:8001/metrics`)
### Results Service (`:9104/metrics`)
| Métrica | Tipo | Labels | Signal |
|---|---|---|---|
| `grpc_requests_total` | Counter | `method, status` | Tráfico + Errores |
| `grpc_request_duration_seconds` | Histogram | `method` | Latencia |

### Roster Service (`:9102/metrics`)
### Scoring Service (`:9103/metrics`)
| Métrica | Tipo | Labels | Signal |
|---|---|---|---|
| `grpc_requests_total` | Counter | `method, status` | Tráfico + Errores |
| `grpc_request_duration_seconds` | Histogram | `method` | Latencia |
| `go_goroutines` | Gauge | — | Saturación (auto) |
| `go_gc_duration_seconds` | Histogram | — | Runtime Go (auto) |
| `process_*` | Gauge | — | CPU/mem proceso (auto) |

---

## PromQL — queries clave

```promql
# Tráfico gRPC por servicio (requests/s)
sum(rate(grpc_requests_total[5m])) by (job)

# Tasa de errores gRPC
sum(rate(grpc_requests_total{status="error"}[5m])) by (job)

# Latencia p99 gRPC
histogram_quantile(0.99,
  sum(rate(grpc_request_duration_seconds_bucket[5m])) by (job, le))

# Latencia p50 gRPC
histogram_quantile(0.50,
  sum(rate(grpc_request_duration_seconds_bucket[5m])) by (job, le))

# HTTP requests/s en gateway por path
sum(rate(http_requests_total[5m])) by (path)

# HTTP latencia p99 gateway
histogram_quantile(0.99,
  sum(rate(http_request_duration_seconds_bucket[5m])) by (path, le))

# Errores gRPC salientes desde gateway
sum(rate(grpc_outbound_calls_total{status="error"}[5m])) by (service)

# Memoria por proceso
process_resident_memory_bytes{job=~"gateway|user-service|results-service|roster-service|scoring-service"}

# CPU por proceso
sum(rate(process_cpu_seconds_total{job=~"gateway|user-service|results-service|roster-service|scoring-service"}[5m])) by (job)

# Goroutines activas (Saturación — Go)
go_goroutines

# CPU del host (node-exporter)
1 - avg(rate(node_cpu_seconds_total{mode="idle"}[5m]))
```

---

## Cómo levantar

```bash
cd backend
docker compose up --build -d
```

| Servicio | URL | Pilar / Rol |
|---|---|---|
| **Grafana** | http://localhost:3001 — admin / admin | Visualización (métricas + logs + traces) |
| **Prometheus** | http://localhost:9090 | Métricas + reglas de alerta |
| **Alertmanager** | http://localhost:9093 | Routing de alertas |
| **Jaeger** | http://localhost:16686 | Distributed tracing (waterfall) |
| **Loki** | http://localhost:3100 | Logs centralizados (LogQL) |
| **node-exporter** | http://localhost:9100 | Métricas USE del host |
| **Gateway /metrics** | http://localhost:8000/metrics | Endpoint instrumentado |

> **Nota de puerto:** Grafana se publica en **3001** (el 3000 suele estar tomado por otros stacks locales).

El dashboard **"Gimnasia Distribuida — 4 Golden Signals"** y los tres data sources se provisionan
automáticamente. El dashboard incluye la variable `$service`, fila de **SLO & Error Budget**
(burn rate) y panel de **logs de Loki**.

### Verificación rápida

```bash
# Targets up
curl -s http://localhost:9090/api/v1/targets | grep -o '"health":"up"' | wc -l   # → 6
# Reglas de alerta cargadas
curl -s http://localhost:9090/api/v1/rules
# Servicios con traces
curl -s http://localhost:16686/api/services
# Logs por servicio en Loki
curl -s "http://localhost:3100/loki/api/v1/label/service/values"
```

---

## Archivos nuevos

```
backend/
├── monitoring/
│   ├── prometheus.yml                          # Scrape + rule_files + alerting (Alertmanager)
│   ├── alerts.rules.yml                        # SLO burn rate + golden signals + TargetDown
│   ├── alertmanager.yml                        # Routing / grouping / inhibition
│   ├── loki/loki-config.yml                    # Loki single-binary (filesystem)
│   ├── alloy/config.alloy                      # Alloy: logs de contenedores → Loki
│   └── grafana/
│       ├── provisioning/
│       │   ├── datasources/ds.yml              # Prometheus + Loki + Jaeger
│       │   └── dashboards/dashboards.yml       # Apunta a carpeta de dashboards
│       └── dashboards/
│           └── gimnasia.json                   # Dashboard + var $service + SLO + logs
├── services/
│   ├── gateway/metrics.py                      # MetricsMiddleware + TrackedStub
│   ├── gateway/tracing.py                      # OTel + logging JSON con trace_id
│   ├── user/metrics.py + user/tracing.py
│   ├── results/metrics.py + results/tracing.py
│   ├── roster/internal/metrics/metrics.go
│   ├── roster/internal/tracing/tracing.go      # OTel TracerProvider (Go)
│   ├── scoring/internal/metrics/metrics.go
│   └── scoring/internal/tracing/tracing.go     # OTel TracerProvider (Go)
```

## Componentes nuevos en docker-compose

`alertmanager` (:9093), `jaeger` (:16686, OTLP :4318), `loki` (:3100), `alloy` (:12345).
Cada servicio de aplicación recibe `OTEL_SERVICE_NAME` y `OTEL_EXPORTER_OTLP_ENDPOINT=http://jaeger:4318`.

## Archivos modificados

| Archivo | Cambio |
|---|---|
| `docker-compose.yml` | +prometheus, +grafana, +node-exporter, +volúmenes |
| `gateway/main.py` | MetricsMiddleware + mount `/metrics` |
| `gateway/grpc_clients.py` | TrackedStub en todos los stubs |
| `gateway/requirements.txt` | +prometheus-client>=0.20.0 |
| `user/main.py` | mount `/metrics` |
| `user/grpc_server.py` | MetricsInterceptor en server |
| `user/requirements.txt` | +prometheus-client>=0.20.0 |
| `results/main.py` | start_http_server(:9104) + MetricsInterceptor |
| `results/requirements.txt` | +prometheus-client>=0.20.0 |
| `roster/main.go` | ChainUnaryInterceptor + HTTP :9102 |
| `roster/go.mod` | +prometheus/client_golang v1.23.2 |
| `scoring/cmd/server/main.go` | UnaryInterceptor + HTTP :9103 |
| `scoring/go.mod` | +prometheus/client_golang v1.23.2 |

---

## Diseño — decisiones de cardinalidad

Siguiendo la advertencia del documento (Semana 10):

- **NO** se usan como labels: `gymnast_rut`, `judge_rut`, `championship_id`
- **SÍ** se usan: `method` (~10 valores), `status` (ok/error), `path` (~8 rutas), `service` (4 valores)
- Cardinalidad máxima por serie: `method(15) × status(2) = 30` time series por servicio
