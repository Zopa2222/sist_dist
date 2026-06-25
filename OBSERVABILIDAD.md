# Observabilidad — Gimnasia Distribuida

## Qué se implementó

Instrumentación completa de los **4 Golden Signals** (Latencia, Tráfico, Errores, Saturación) en los 5 microservicios, con infraestructura Prometheus + Grafana provisionada automáticamente.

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
docker-compose up --build -d
```

| Servicio | URL |
|---|---|
| **Grafana** | http://localhost:3000 — admin / admin |
| **Prometheus** | http://localhost:9090 |
| **Gateway /metrics** | http://localhost:8000/metrics |

El dashboard **"Gimnasia Distribuida — 4 Golden Signals"** se provisiona automáticamente en Grafana.

---

## Archivos nuevos

```
backend/
├── monitoring/
│   ├── prometheus.yml                          # Scrape config (5 servicios + node-exporter)
│   └── grafana/
│       ├── provisioning/
│       │   ├── datasources/ds.yml              # Prometheus como datasource
│       │   └── dashboards/dashboards.yml       # Apunta a carpeta de dashboards
│       └── dashboards/
│           └── gimnasia.json                   # Dashboard 4 Golden Signals (17 paneles)
├── services/
│   ├── gateway/metrics.py                      # MetricsMiddleware + TrackedStub
│   ├── user/metrics.py                         # MetricsInterceptor gRPC
│   ├── results/metrics.py                      # MetricsInterceptor gRPC
│   ├── roster/internal/metrics/metrics.go      # Counters + Histogram Go
│   └── scoring/internal/metrics/metrics.go     # Counters + Histogram Go
```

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
