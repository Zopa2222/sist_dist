# Kafka — Runbook operativo

## Arquitectura

- Kafka usa KRaft y no requiere ZooKeeper.
- Roster, Scoring y User escriben primero en un transactional outbox.
- Scoring consume los eventos de Roster.
- Results consume Roster y Scoring y mantiene `results_db`.
- La entrega es al menos una vez; inbox e idempotency keys neutralizan duplicados.

## Arranque y verificación

```bash
docker compose up --build -d
docker compose ps
docker compose logs -f kafka kafka-init roster-service scoring-service results-service
```

Listar tópicos:

```bash
docker compose exec kafka \
  /opt/kafka/bin/kafka-topics.sh \
  --bootstrap-server kafka:9092 --list
```

Ver grupos y lag:

```bash
docker compose exec kafka \
  /opt/kafka/bin/kafka-consumer-groups.sh \
  --bootstrap-server kafka:9092 --all-groups --describe
```

## Outbox atascado

Síntomas:

- `outbox_pending_events` crece;
- `outbox_oldest_event_age_seconds > 30`;
- alerta `KafkaOutboxStalled`.

Comprobar broker y relay:

```bash
docker compose ps kafka
docker compose logs --tail=200 kafka roster-service scoring-service user-service
```

Consultas:

```bash
docker compose exec roster-db mongosh \
  mongodb://localhost:27017/roster_db \
  --eval 'db.outbox_events.find({published_at:{$exists:false}}).sort({created_at:1}).limit(20)'

docker compose exec scoring-db mongosh \
  mongodb://localhost:27017/scoring_db \
  --eval 'db.outbox_events.find({published_at:{$exists:false}}).sort({created_at:1}).limit(20)'
```

No se deben borrar eventos pendientes. Al recuperar Kafka, el relay vuelve a
publicarlos automáticamente.

## Consumer lag

1. Identificar grupo, tópico y partición con `kafka-consumer-groups.sh`.
2. Revisar logs del consumidor.
3. Verificar disponibilidad de su base de datos.
4. Reiniciar solo el consumidor afectado.
5. Confirmar que el lag desciende; no modificar offsets manualmente durante una competencia.

Grupos:

- `scoring-roster-projector-v1`
- `results-projector-v1`

## Dead-letter queue

Un mensaje en DLQ exige revisar primero el error y corregir la causa.

Inspección:

```bash
docker compose exec kafka \
  /opt/kafka/bin/kafka-console-consumer.sh \
  --bootstrap-server kafka:9092 \
  --topic gimnasia.scoring.events.v1.dlq \
  --from-beginning --max-messages 10 \
  --property print.headers=true
```

Replay idempotente:

```bash
docker compose exec results-service \
  python -m messaging.replay_dlq \
  gimnasia.scoring.events.v1.dlq \
  gimnasia.scoring.events.v1 \
  --max-messages 10
```

El replay conserva el payload y `event_id`; el inbox evita aplicar dos veces un
evento ya procesado.

## Reconstruir Results

En una ventana sin escrituras:

1. respaldar y vaciar `result_projection`, `processed_events` y
   `projection_status`;
2. sembrar el estado que existía antes de Kafka:

   ```bash
   docker compose exec results-service \
     python -m messaging.bootstrap_projection CAMPEONATO
   ```

3. usar un consumer group nuevo temporal o restablecer offsets al inicio;
4. iniciar Results y observar el lag hasta cero;
5. comparar rankings y conteos con Scoring/Roster antes de reabrir escrituras.

No vaciar `results_db` durante una competencia activa.

## Broker caído

Las escrituras de Roster, Scoring y User deben seguir confirmándose localmente.
Los eventos quedan en outbox. Al volver el broker:

1. confirmar que Kafka esté healthy;
2. comprobar que la edad del outbox disminuya;
3. comprobar que el lag de consumidores vuelva a cero;
4. revisar DLQ;
5. verificar frescura de Results.

## Feature flags

- `KAFKA_ENABLED=false`: no inicia relays ni consumidores.
- `RESULTS_PROJECTION_READS_ENABLED=false`: Results vuelve a lecturas gRPC.

Desactivar Kafka no elimina outbox ni proyecciones.

## Idempotencia de comandos

Los endpoints de puntaje aceptan `Idempotency-Key` como header HTTP:

```bash
curl -X POST \
  -H 'Idempotency-Key: campeonato-ronda-gimnasta-operacion-001' \
  'http://localhost:8000/scores/update?championship=CAMPEONATO&category=CATEGORIA&gymnast_rut=RUT&rol=db&puntaje=9.5'
```

El cliente debe reutilizar la misma clave únicamente al reintentar la misma
operación. Si no envía el header, Gateway genera una clave determinista para
mantener compatibilidad con los clientes anteriores.

## Observabilidad local

- Prometheus: <http://localhost:9090>
- Grafana: <http://localhost:3001> (`admin` / `admin` en desarrollo)
- Dashboard: `Gimnasia Distribuida — Kafka`
- Alertmanager: <http://localhost:9093>
- Jaeger: <http://localhost:16686>
- Loki: <http://localhost:3100/ready>

Prometheus debe mostrar en estado `up` a Gateway, User, Roster, Scoring,
Results y Node Exporter. El dashboard expone backlog/edad del outbox, lag,
throughput, duplicados y DLQ.
