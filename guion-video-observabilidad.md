# Guion del Video Individual — Bloque Observabilidad
**Sistemas Distribuidos y Escalables · UFRO 2026 · Entrega 2**
**Duración objetivo: 3:00 min · Peso: 30% (nota individual 1–7)**

> El profesor pide dos cosas: (1) **demostrar el bloque funcionando** y (2) **explicar al menos una
> decisión técnica**. Este guion cubre ambas con margen. Prioriza mostrar el sistema **real corriendo**,
> no diapositivas.

---

## 0. Preparación ANTES de grabar (no se graba)

```bash
cd backend
docker compose up -d                      # levantar los 16 contenedores
docker compose ps                         # confirmar todo "healthy/Up"
```

Generar tráfico para que los paneles tengan datos (dejar corriendo en otra terminal):

```bash
# Tráfico continuo durante la grabación (Git Bash)
while true; do
  curl -s -o /dev/null http://localhost:8000/health
  curl -s -o /dev/null -X POST http://localhost:8000/login -H "Content-Type: application/json" -d '{"username":"admin","password":"x"}'
  curl -s -o /dev/null http://localhost:8000/users
  curl -s -o /dev/null http://localhost:8000/gymnasts
  curl -s -o /dev/null http://localhost:8000/championship/current
  sleep 0.5
done
```

**Pestañas del navegador abiertas y listas (en este orden):**
1. Grafana dashboard — http://localhost:3001 (admin/admin) → dashboard "Gimnasia Distribuida — 4 Golden Signals"
2. Jaeger — http://localhost:16686
3. Prometheus alertas — http://localhost:9090/alerts
4. Alertmanager — http://localhost:9093

**Truco para la demo de alerta (dura ~90s en disparar):**
Detener un servicio **~90 segundos antes** de llegar al minuto 1:45 del video, para que la alerta
ya esté en `firing` cuando la muestres:
```bash
docker compose stop scoring-service     # ejecutar ANTES, durante la intro
```
Al terminar de grabar: `docker compose start scoring-service`.

---

## 1. Estructura por segmentos (3:00)

| Tiempo | Segmento | Qué se ve en pantalla | Qué se dice |
|---|---|---|---|
| 0:00–0:20 | **Intro + arquitectura** | Diagrama del informe (§1) | Qué es el bloque |
| 0:20–0:50 | **Métricas (Grafana)** | Dashboard Golden Signals | Tráfico/Errores/Latencia + variable $service |
| 0:50–1:20 | **Tracing (Jaeger)** | Waterfall cross-service | Propagación traceparent |
| 1:20–1:40 | **Logs (Loki)** | Panel de logs / LogQL | Correlación log→trace |
| 1:40–2:05 | **Alertas + SLO** | Prometheus + Alertmanager | Burn rate + TargetDown firing |
| 2:05–3:00 | **Decisión técnica** | Panel burn rate + `alerts.rules.yml` | Alertar en síntomas vs causas |

---

## 2. Narración palabra por palabra

### 0:00–0:20 · Intro (mostrar diagrama del informe)
> "Mi bloque es **Observabilidad**. Instrumenté los cinco microservicios del sistema con los **tres
> pilares**: métricas, traces y logs, más la capa de actuación con SLOs y alertas. La idea: responder
> tres preguntas distintas — *¿qué tan bien funciona ahora?* con métricas, *¿por qué tardó este request?*
> con traces, y *¿qué dijo exactamente el servicio?* con logs."

### 0:20–0:50 · Métricas — Grafana (pantalla: dashboard)
> "Esto es Grafana leyendo de Prometheus. Acá están los **4 Golden Signals** del SRE Book:
> **Tráfico** —requests por segundo por servicio—, **Errores** —tasa de fallos gRPC—, y **Latencia**
> —el p99 y p50—. Arriba tengo la variable **`$service`**: un solo dashboard sirve para los cinco
> servicios, no uno por servicio."

**Acción:** cambiar el dropdown `$service` para mostrar que filtra. Señalar el panel de latencia.

### 0:50–1:20 · Tracing — Jaeger (pantalla: Jaeger)
**Acción:** Service = `gateway` → Find Traces → abrir un trace que tenga varios servicios.
> "Las métricas dicen *qué* está mal, pero no *dónde*. Para eso, traces. Acá Jaeger: elijo el gateway
> y abro un request real. Vean el **waterfall**: el span empieza en el gateway —HTTP entrante— y baja
> al servicio interno vía gRPC. El **mismo `trace_id`** viaja entre procesos porque OpenTelemetry
> propaga el header W3C `traceparent` automáticamente. Si un span se llevara el 90% del tiempo, lo vería
> de inmediato acá."

**Acción:** click en un span hijo (`/user.UserService/...` o `roster`) para mostrar que es otro servicio.

### 1:20–1:40 · Logs — Loki (pantalla: panel de logs del dashboard, o Grafana → Explore → Loki)
> "Tercer pilar: logs centralizados en Loki. Grafana Alloy recoge el stdout de cada contenedor.
> Los logs salen en **JSON con el `trace_id`** incluido, así que desde una alerta puedo saltar al trace
> en Jaeger, y del trace a los logs exactos de ese request. LogQL filtra por servicio o por nivel."

**Acción:** mostrar `{service="gateway"}` o filtrar `| json | level="error"`.

### 1:40–2:05 · Alertas + SLO (pantalla: Prometheus /alerts, luego Alertmanager)
> "La capa de actuar. Definí un **SLO del 99%** de requests exitosos. Sobre eso, alertas de **burn rate**.
> Para la demo detuve el servicio de scoring: acá en Prometheus la regla **`TargetDown`** ya está en
> **firing**, y en Alertmanager llega agrupada y enrutada. El pipeline completo funciona de punta a punta."

**Acción:** mostrar `TargetDown` en rojo (firing) en :9090/alerts → cambiar a :9093 mostrando la alerta activa.

### 2:05–3:00 · DECISIÓN TÉCNICA (lo que más pesa)
**Pantalla: panel de burn rate + abrir `backend/monitoring/alerts.rules.yml`.**

> "La decisión técnica que quiero explicar: **alertar en síntomas, no en causas.**
>
> La **alternativa que descarté** fue lo intuitivo: alertar cuando la **CPU pasa el 80%** o la memoria
> sube. El problema es que eso genera **falsos positivos**: a las 3 de la mañana suena el teléfono, la
> CPU está al 85%… pero el servicio responde perfecto. El usuario nunca lo notó. Una alerta que no
> requiere acción es ruido.
>
> Lo que **implementé** es alertar por **burn rate del error budget**. El SLO es 99% de éxito, o sea
> 1% de presupuesto de error. El burn rate mide *qué tan rápido* se consume ese presupuesto. Si se
> gasta **14.4 veces más rápido** de lo normal, el budget de un mes se agota en dos días: eso **sí**
> requiere despertar a alguien.
>
> Y para no disparar por un pico transitorio, la regla exige que se cumpla en **dos ventanas a la vez**
> —una hora **y** cinco minutos—. La larga da significancia estadística; la corta confirma que el
> problema *sigue ocurriendo ahora*. Esa es la señal correcta, según el SRE Workbook de Google."

**Acción:** señalar en `alerts.rules.yml` la línea `/ (1 - 0.99) > 14.4` y el bloque `and ... [5m]`.

**Cierre (si queda tiempo):**
> "En resumen: métricas para saber qué pasa, traces para saber dónde, logs para saber por qué, y
> alertas en síntomas para que solo suene cuando de verdad importa."

---

## 3. Checklist de grabación

- [ ] Stack `up` y `healthy` (`docker compose ps`)
- [ ] Tráfico corriendo en loop (paneles con datos)
- [ ] 4 pestañas abiertas y en la vista correcta
- [ ] `scoring-service` detenido ~90s antes del minuto 1:40 (alerta en firing)
- [ ] `alerts.rules.yml` abierto en el editor para el segmento final
- [ ] Audio claro, zoom suficiente para leer paneles
- [ ] Cronometrar: la decisión técnica (2:05–3:00) es lo que más nota da — **no recortarla**
- [ ] Al terminar: `docker compose start scoring-service`

## 4. Si solo pudieras mostrar UNA cosa
Si el tiempo se va: **prioriza la decisión técnica (síntomas vs causas)** + **una demo viva** (el dashboard
con tráfico real moviéndose, o el waterfall de Jaeger). El profesor valora ver el sistema **funcionando** y
**entender un razonamiento propio**, no la cantidad de herramientas.

## 5. Frases gancho (memorizar 2–3)
- "Las métricas dicen **qué** está mal; los traces dicen **dónde**; los logs dicen **por qué**."
- "Una alerta que no requiere acción es **ruido**."
- "Alertar en CPU es alertar en una **causa**; alertar en burn rate es alertar en un **síntoma** que el
  usuario sí percibe."
