# Guía de Testing — Capa de Resiliencia

## Requisitos previos

- Docker Desktop corriendo
- Python 3.11+ y Go 1.24+ (solo si compilas local)
- `git checkout feature/resiliencia`

---

## 1. Levantar el sistema

```bash
cd backend
docker compose up -d --build
```

Esperar ~30 segundos a que todos los servicios estén healthy:

```bash
docker compose ps
```

**Esperado:** Los 8 contenedores con estado `healthy`:
```
gateway, user-service, roster-service, scoring-service,
results-service, user-db, roster-db, scoring-db
```

> ⚠️ Si algún servicio no llega a healthy, revisar con `docker compose logs <servicio>`

---

## 2. Verificar health global

```bash
curl http://localhost:8000/status | python -m json.tool
```

**Esperado:**
```json
{
    "roster_service_available": true,
    "user_service_available": true,
    "scoring_service_available": true,
    "results_service_available": true,
    "success": true,
    "message": "all services available",
    "circuit_breakers": {
        "roster":  {"circuit_state": "closed", "fail_count": 0, "bulkhead_available": 10, "bulkhead_max": 10},
        "scoring": {"circuit_state": "closed", "fail_count": 0, "bulkhead_available": 10, "bulkhead_max": 10},
        "user":    {"circuit_state": "closed", "fail_count": 0, "bulkhead_available": 10, "bulkhead_max": 10},
        "results": {"circuit_state": "closed", "fail_count": 0, "bulkhead_available": 10, "bulkhead_max": 10}
    }
}
```

---

## 3. Test 1 — Circuit Breaker: apertura por fallos

### 3.1 Detener scoring-service

```bash
docker compose stop scoring-service
```

### 3.2 Disparar fallos hasta abrir el circuito

Ejecutar requests consecutivos hasta que el circuito se abra (normalmente 2-3 requests HTTP bastan, porque cada request genera hasta 3 intentos gRPC con retry):

```bash
curl -X POST "http://localhost:8000/scores?championship=test&category=test&gymnast_rut=11.111.111-1&role=db&value=8.5"
```

**Resultado por intento:**
- Intento 1: `HTTP 503` con mensaje `"Scoring service error: StatusCode.UNAVAILABLE"` (el gateway retry 0.5s y 1.0s internamente, registrando 3 fallos hacia el circuit breaker)
- Intento 2+: `HTTP 503` con mensaje `"Scoring service circuit open"` (el circuito se abre tras acumular 5 fallos gRPC, no 5 requests HTTP)

> **Nota:** Con `GRPC_MAX_RETRIES=2` (default), cada request HTTP produce hasta 3 llamadas gRPC (inicial + 2 retries). Cada fallo gRPC incrementa el contador del circuit breaker. Por eso el circuito se abre tras ~2 requests HTTP, no tras 5.

### 3.3 Verificar que otros servicios siguen vivos

```bash
curl "http://localhost:8000/health"
```

**Esperado:** `HTTP 200` — el gateway sigue respondiendo.

### 3.4 Verificar estado del circuito

```bash
curl http://localhost:8000/status | python -m json.tool
```

**Esperado:** `scoring` con `"circuit_state": "open"` y `"fail_count": 5`. Los demás `"closed"`.

### 3.5 Recuperación: half-open

```bash
docker compose start scoring-service
```

Esperar 35 segundos (para dar margen al `CB_TIMEOUT` de 30s). Luego, usar un endpoint de solo lectura que no requiera datos existentes:

```bash
curl "http://localhost:8000/scores/category?championship=test&category=test"
```

**Esperado:** `HTTP 200` con `{"championship":"test","category":"test","gymnasts":[]}`.

> **Importante:** No uses `POST /scores` para probar half-open si no existe un campeonato real con gimnastas. El endpoint devolverá un error gRPC (gymnast not found), que el circuit breaker contará como fallo y re-abrirá el circuito. Usa `GET /scores/category` que no falla aunque no haya datos.

Verificar que el circuito se cerró:

```bash
curl http://localhost:8000/status | python -m json.tool
```

**Esperado:** `scoring` con `"circuit_state": "closed"` y `"fail_count": 0`.

---

## 4. Test 2 — Bulkhead: saturación de slots

### 4.1 Simular scoring-service lento

No hay un endpoint lento por defecto, pero podemos probar el concepto con requests concurrentes. Abre **3 terminales** y ejecuta simultáneamente:

**Terminal 1 y 2 (10 requests cada una, en paralelo):**
```bash
for i in $(seq 1 10); do
  curl -s -o /dev/null -w "Request $i: HTTP %{http_code}\n" \
    -X POST "http://localhost:8000/scores?championship=test&category=test&gymnast_rut=11.111.111-1&role=db&value=8.5" &
done
wait
```

**Verificar logs del gateway:**
```bash
docker compose logs gateway | grep -i "bulkhead"
```

Si algún request recibe `BulkheadFullError`, verás:
```
WARNING — scoring: bulkhead full (10/10) — failing fast
```

### 4.2 Verificar que roster sigue funcionando durante saturación

Mientras los requests a scoring están en vuelo:

```bash
curl "http://localhost:8000/health"
```

**Esperado:** `HTTP 200` — el bulkhead de scoring no afecta a otros servicios.

---

## 5. Test 3 — Retry con exponential backoff

### 5.1 Simular caída momentánea

```bash
docker compose restart scoring-service
```

Inmediatamente después del restart (mientras scoring está levantando):

```bash
curl -X POST "http://localhost:8000/scores?championship=test&category=test&gymnast_rut=11.111.111-1&role=db&value=8.5"
```

**Esperado:** Si scoring aún no está listo, el request falla. Pero si ya está listo al 2º o 3º intento, responde OK.

### 5.2 Verificar logs de retry

```bash
docker compose logs gateway | grep -i "retry"
```

**Esperado:** Líneas como:
```
WARNING — scoring: retry 1/2 after 0.5s (code=StatusCode.UNAVAILABLE)
WARNING — scoring: retry 2/2 after 1.0s (code=StatusCode.UNAVAILABLE)
```

---

## 6. Test 4 — Request ID propagation

### 6.1 Enviar request con X-Request-ID propio

```bash
curl -v -H "X-Request-ID: test-manual-001" "http://localhost:8000/health" 2>&1 | grep -i "x-request-id"
```

**Esperado:** El header de respuesta contiene `X-Request-ID: test-manual-001`

### 6.2 Verificar logs del gateway

```bash
docker compose logs gateway | grep "test-manual-001"
```

**Esperado:** La línea de log incluye `[test-manual-001]`

### 6.3 Verificar logs de un backend Go (roster)

```bash
docker compose logs roster-service | grep -i "request_id"
```

Si hiciste requests a `/judges` o endpoints de roster, el request ID debería aparecer en los logs.

---

## 7. Test 5 — gRPC Health Checks

### 7.1 Health check estándar de scoring

```bash
docker compose exec scoring-service sh -c "apk add --no-cache grpc-health-probe > /dev/null 2>&1; grpc-health-probe -addr=localhost:8003"
```

**Esperado:** `status: SERVING` (exit code 0)

### 7.2 Health check estándar de results

```bash
docker compose exec results-service python -c "
import grpc
from grpc_health.v1 import health_pb2, health_pb2_grpc
ch = grpc.insecure_channel('localhost:50054')
stub = health_pb2_grpc.HealthStub(ch)
resp = stub.Check(health_pb2.HealthCheckRequest())
print('Status:', resp.status)
"
```

**Esperado:** `Status: 1` (SERVING)

---

## 8. Test 6 — Docker healthchecks

```bash
docker compose ps --format "table {{.Name}}\t{{.Status}}"
```

**Esperado:** Todos los servicios muestran `Up` y `healthy` en su status.

---

## 9. Test 7 — Keepalive (avanzado, requiere iptables)

> ⚠️ Solo en Linux o si tienes acceso a iptables dentro del contenedor

```bash
# Bloquear tráfico sin enviar RST
docker compose exec gateway iptables -A OUTPUT -d roster-service -p tcp --dport 8002 -j DROP

# Esperar ~40 segundos y verificar logs
docker compose logs gateway | grep -i "keepalive\|connection"
```

Tras restaurar conectividad:
```bash
docker compose exec gateway iptables -D OUTPUT -d roster-service -p tcp --dport 8002 -j DROP
```

---

## 10. Limpiar

```bash
docker compose down
```

---

## Checklist final

| Test | ¿Pasó? |
|---|---|
| 1. `/status` muestra todos healthy y circuitos cerrados | ☐ |
| 2. Circuit breaker se abre tras 5 fallos gRPC (~2-3 requests HTTP con retry) | ☐ |
| 3. Circuit breaker responde "circuit open" en <1ms | ☐ |
| 4. Servicios sanos siguen respondiendo con un circuito abierto | ☐ |
| 5. Circuito se cierra tras half-open exitoso (35s, usando endpoint read-only) | ☐ |
| 6. Bulkhead rechaza requests cuando hay 10 en vuelo | ☐ |
| 7. Retry aparece en logs con backoff 0.5s y 1.0s | ☐ |
| 8. X-Request-ID aparece en header de respuesta | ☐ |
| 9. X-Request-ID aparece en logs del gateway y backends | ☐ |
| 10. gRPC health check de scoring responde SERVING | ☐ |
| 11. gRPC health check de results responde SERVING | ☐ |
| 12. `docker compose ps` muestra todos healthy | ☐ |
| 13. Scoring no crashea con nil pointer al consultar gimnasta inexistente | ☐ |

---

## Troubleshooting rápido

| Problema | Solución |
|---|---|
| Servicio no levanta | `docker compose logs <servicio>` |
| Puerto en uso | Cambiar en `.env` o `docker-compose.yml` |
| Gateway responde 503 en todo | `docker compose restart gateway` |
| MongoDB no conecta | Verificar que `roster-db` y `scoring-db` estén healthy |
| `curl` no instalado en Windows | Usar Postman o `Invoke-WebRequest` en PowerShell |
| Scoring crashea con `panic: nil pointer dereference` | El handler en Go no validaba nil al buscar gimnasta inexistente. Fix: `RecalculateGymnast` ahora retorna `(*pb.Score, error)`. Ver `scoring/internal/handler/handler.go` y `scoring/internal/service/service.go`. |
| Circuito se re-abre al probar recovery con `POST /scores` | Si el campeonato/gimnasta no existe, el endpoint retorna error gRPC, que el circuit breaker cuenta como fallo. Usar `GET /scores/category` para la probe de half-open. |
| `docker compose ps` se queda pegado | Docker Desktop puede congelarse en Windows. Reiniciar con `taskkill /F /IM "Docker Desktop.exe"` y volver a abrirlo, o reiniciar la computadora. |
