# Guión para Video de 3 Minutos — Capa de Resiliencia

## Preparación antes de grabar

### 1. Levantar el sistema
```bash
cd backend
docker compose up -d --build
```
Esperar a que `docker compose ps` muestre todos healthy.

### 2. Abrir 3 ventanas visibles en pantalla
| Ventana | Qué mostrar |
|---|---|
| **Terminal 1** (izquierda) | Para ejecutar curls, mostrar respuestas |
| **Terminal 2** (derecha arriba) | `docker compose logs -f gateway \| grep -E "circuit open|bulkhead full|retry"` |
| **Terminal 3** (derecha abajo) | `docker compose logs -f scoring-service` |

### 3. Tener listos estos comandos para copiar y pegar rápido
```bash
# Ver health
curl -s http://localhost:8000/status | python -m json.tool

# Disparar fallos (ejecutar 6 veces)
curl -s -X POST "http://localhost:8000/scores?championship=test&category=test&gymnast_rut=11.111.111-1&role=db&value=8.5"

# Ver health después
curl -s http://localhost:8000/status | python -m json.tool
```

---

## El Guión (3 minutos)

### ⏱️ 0:00 — 0:30 | "¿Qué es mi bloque?"

> *Mostrar docker-compose.yml o arquitectura en pantalla*

**Di algo como:**

"Mi bloque es la capa de resiliencia del sistema Rítmica Chile. Somos 5 microservicios comunicándonos por gRPC. El problema: en una competencia en vivo, si un backend falla o se pone lento, puede tumbar todo el sistema — cascading failure.

Mi capa implementa 5 patrones: Bulkhead, Circuit Breaker, Retry con backoff, Keepalive gRPC y propagación de Request ID. Todo vive en el gateway, no toca la lógica de negocio."

> *Mostrar `docker compose ps` con todos healthy*

"Aquí están los 8 contenedores corriendo. Todos healthy."

---

### ⏱️ 0:30 — 1:15 | Demo 1: Circuit Breaker

**Di algo como:**

"Veamos el circuit breaker. Voy a detener scoring-service y hacer requests hasta que el circuito se abra."

> *Ejecutar en Terminal 1:*
```bash
docker compose stop scoring-service
```

> *Ejecutar 6 veces rápido:*
```bash
curl -s -o /dev/null -w "Intento %{url_effective}: HTTP %{http_code}\n" -X POST "http://localhost:8000/scores?championship=test&category=test&gymnast_rut=11.111.111-1&role=db&value=8.5"
```

**Di algo como:**

"5 fallos consecutivos abren el circuito. La sexta request dice 'circuit open' y responde en menos de un milisegundo. El gateway no intenta siquiera llamar a scoring-service. Esto previene que los threads del gateway se agoten esperando un servicio caído."

> *Mostrar Terminal 2 con los logs de "circuit open"*

"En los logs se ve cada retry con backoff exponencial — 0.5 segundos, luego 1 segundo — y finalmente 'failing fast' cuando el circuito se abre."

---

### ⏱️ 1:15 — 1:45 | Decisión técnica: Bulkhead + Circuit Breaker

> *Mostrar el código de `circuit_breaker.py` o `grpc_clients.py`*

**Di algo como:**

"La decisión técnica más importante fue acoplar **Bulkhead con Circuit Breaker**, no solo circuit breaker solo. Esto viene de la Ley de Little que vimos en clase: L = lambda × W. Si un servicio está lento pero no caído — digamos, responde en 8 segundos en vez de 200ms — el circuit breaker no se abre porque el servicio técnicamente responde. Pero esos 8 segundos por request × 50 requests = 400 segundos de threads ocupados. El gateway colapsa."

> *Mostrar el código del `BoundedSemaphore`:*

"Mi solución: un `BoundedSemaphore` de 10 slots por backend. Máximo 10 requests concurrentes a scoring. Si llega la número 11, falla inmediatamente — sin crear canal gRPC, sin consumir memoria. Los otros 40 threads del gateway quedan libres para user, roster y results."

"La alternativa descartada fue solo circuit breaker sin bulkhead. En las slides del curso, la página 28 muestra exactamente este problema: sin bulkhead, el gateway se degrada completo aunque solo un backend esté lento."

---

### ⏱️ 1:45 — 2:15 | Demo 2: Degradación parcial

**Di algo como:**

"Y lo más importante: cuando el circuito de scoring está abierto, ¿qué pasa con el resto del sistema?"

> *Ejecutar:*
```bash
curl -s http://localhost:8000/status | python -m json.tool
```

**Di algo como:**

"El endpoint `/status` muestra que scoring está en 'open' con 5 fallos, pero user, roster y results siguen en 'closed' con 10 slots disponibles cada uno. El sistema se degrada parcialmente, no se cae completo. En un torneo en vivo, los jueces pueden seguir viendo su dashboard aunque scoring esté caído."

> *Mostrar el JSON del /status señalando los estados*

---

### ⏱️ 2:15 — 2:40 | Demo 3: Request ID

> *Ejecutar:*
```bash
curl -s -H "X-Request-ID: video-demo-001" "http://localhost:8000/health"
```

> *Mostrar Terminal 2 o 3 con:*
```bash
docker compose logs gateway | grep "video-demo-001"
```

**Di algo como:**

"Por último, el Request ID. Cada request HTTP genera un UUID que viaja como metadata gRPC a todos los backends. Si algo falla, puedo buscar ese ID en los logs de cualquier servicio y reconstruir exactamente qué pasó. El middleware de FastAPI lo genera, `_retry_rpc` lo inyecta, y los interceptores en Go lo extraen. Todo configurable por variables de entorno, sin hardcoding."

---

### ⏱️ 2:40 — 3:00 | Cierre

> *Volver a levantar scoring:*
```bash
docker compose start scoring-service
```

**Di algo como:**

"En resumen: 5 patrones, 25 archivos modificados, 955 líneas agregadas. Bulkhead previene cascading failure por servicios lentos, circuit breaker por servicios caídos. Todo sin tocar la lógica de negocio ni los protos. Los valores — 5 fallos, 30 segundos, 10 slots — son configurables por variable de entorno."

"Gracias."

---

## Resumen visual: qué mostrar en cada momento

| Minuto | En pantalla | Acción |
|---|---|---|
| 0:00 | docker-compose.yml o arquitectura | Explicar contexto |
| 0:20 | `docker compose ps` | Mostrar 8 servicios healthy |
| 0:30 | Terminal 1 | `docker compose stop scoring-service` |
| 0:40 | Terminal 1 | 6 curls seguidos, mostrar HTTP 503 y "circuit open" |
| 1:00 | Terminal 2 | Señalar logs de retry y "failing fast" |
| 1:15 | Código `circuit_breaker.py` | Explicar `BoundedSemaphore` + `CircuitBreaker` |
| 1:35 | Slide del curso (pág 28) | Mencionar la Ley de Little y cascading failure sin bulkhead |
| 1:50 | Terminal 1 | `curl /status`, señalar scoring "open", otros "closed" |
| 2:15 | Terminal 1 | `curl -H "X-Request-ID: video-demo-001"` |
| 2:25 | Terminal 2 o 3 | Logs con el request ID |
| 2:40 | Terminal 1 | `docker compose start scoring-service` |
| 2:50 | — | Cierre, gracias |

---

## Tips para el video

- **No leas el guión palabra por palabra.** Úsalo como referencia. Suena más natural si explicas con tus palabras.
- **Una sola toma está bien.** Si te equivocas en un curl, sigue. Lo importante es que se entienda el concepto.
- **Acerca el zoom** a 150-200% en la terminal para que los curls y respuestas se lean bien en el video.
- **Ten los comandos en un notepad** al lado para copiar y pegar rápido sin tipear.
- **3 minutos es corto.** Si te pasas, prioriza: la demo del circuit breaker (0:30-1:15) y la decisión técnica (1:15-1:45) son lo más importante.
