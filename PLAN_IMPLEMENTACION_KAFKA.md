# Plan de implementación de Kafka

## 1. Objetivo

Incorporar Kafka como bus de eventos del sistema de gimnasia para:

- desacoplar la propagación de cambios entre Roster, Scoring y Results;
- eliminar las escrituras coordinadas desde Gateway que hoy pueden quedar parcialmente aplicadas;
- permitir que Results mantenga una vista propia y genere rankings o reportes aunque Roster o Scoring estén temporalmente fuera de servicio;
- conservar trazabilidad, reintentos y capacidad de reprocesamiento;
- mantener gRPC donde se necesita una respuesta inmediata o una validación fuerte.

Kafka no reemplazará toda la comunicación gRPC. La arquitectura será híbrida:

- **REST/gRPC síncrono:** comandos, autenticación, validaciones y consultas que deben responder inmediatamente.
- **Kafka asíncrono:** hechos ya confirmados, propagación de estado, proyecciones, auditoría e integraciones.

## 2. Diagnóstico del sistema actual

El sistema tiene cinco servicios:

| Servicio | Tecnología | Persistencia | Función |
|---|---|---|---|
| Gateway | Python/FastAPI | Sin base de datos | Entrada REST y orquestación gRPC |
| User | Python | MySQL | Usuarios y credenciales |
| Roster | Go | MongoDB | Campeonatos, gimnastas, jueces, roles y bancas |
| Scoring | Go | MongoDB | Puntajes, gimnasta activa y visibilidad |
| Results | Python | Sin persistencia | Combina por gRPC datos de Roster y Scoring |

### Problemas que Kafka debe ayudar a resolver

1. `POST /upload/roster` escribe primero en Scoring y después en Roster. Una falla intermedia deja ambos servicios inconsistentes.
2. `POST /upload/users` registra el usuario y después crea la asignación del juez. También puede quedar parcialmente aplicado.
3. Results depende en tiempo real de Roster y Scoring para rankings, publicación y exportación.
4. `submit-all` realiza varias llamadas independientes a `StoreScore`. Los arreglos A/E usan `$push`; repetir una llamada después de un timeout puede duplicar notas.
5. No existe una identidad de comando persistente que permita detectar reintentos del cliente.
6. La banca recibida por el Gateway al activar una gimnasta no llega a Scoring: el proto no contiene el campo y el handler usa `banca=0`.
7. Roster no persiste correctamente toda la información de campeonato que el contrato expone, como la fecha.

Estos puntos deben corregirse junto con Kafka. Agregar productores y consumidores sin idempotencia solo trasladaría las inconsistencias al bus.

## 3. Arquitectura objetivo

```mermaid
flowchart LR
    Client["Clientes"] -->|REST| Gateway["API Gateway"]

    Gateway -->|gRPC: comandos y consultas| User["User Service"]
    Gateway -->|gRPC: comandos y validaciones| Roster["Roster Service"]
    Gateway -->|gRPC: comandos y consultas| Scoring["Scoring Service"]
    Gateway -->|gRPC: consultas| Results["Results Service"]

    User --> UserDB[("MySQL + outbox")]
    Roster --> RosterDB[("MongoDB replica set + outbox")]
    Scoring --> ScoringDB[("MongoDB replica set + outbox")]
    Results --> ResultsDB[("MongoDB results_db + inbox")]

    UserDB --> UserRelay["Outbox relay"]
    RosterDB --> RosterRelay["Outbox relay"]
    ScoringDB --> ScoringRelay["Outbox relay"]

    UserRelay --> Kafka[("Kafka KRaft")]
    RosterRelay --> Kafka
    ScoringRelay --> Kafka

    Kafka -->|roster.events| Scoring
    Kafka -->|roster.events + scoring.events| Results
    Kafka --> Audit["Auditoría opcional"]
```

### Decisiones arquitectónicas

1. Cada servicio conserva la propiedad exclusiva de sus datos.
2. Solo el dueño de un agregado publica los hechos de ese agregado.
3. Los eventos se publican después de confirmar el cambio local mediante **Transactional Outbox**.
4. La entrega será **al menos una vez**. Todos los consumidores serán idempotentes.
5. Results pasará a ser dueño de una proyección de lectura en `results_db`.
6. Kafka no se usará como RPC ni para validaciones como “¿este juez pertenece a esta banca?”.
7. No se prometerá “exactly once” entre Kafka y MySQL/MongoDB. El efecto único se logrará con outbox, inbox, claves únicas e idempotencia.
8. El despliegue local usará un broker KRaft. Producción deberá usar al menos tres réplicas si se requiere tolerancia a fallas.

## 4. Contrato común de eventos

Crear contratos Protobuf compartidos:

```text
backend/events/
├── buf.yaml
├── buf.gen.yaml
├── proto/gimnasia/events/v1/
│   ├── envelope.proto
│   ├── user_events.proto
│   ├── roster_events.proto
│   └── scoring_events.proto
└── gen/
    ├── go/
    └── python/
```

Todos los mensajes usarán un envelope equivalente a:

```protobuf
message EventEnvelope {
  string event_id = 1;             // UUID
  string event_type = 2;           // gimnasia.roster.gymnast-upserted
  uint32 schema_version = 3;
  google.protobuf.Timestamp occurred_at = 4;
  string producer = 5;
  string aggregate_type = 6;
  string aggregate_id = 7;
  string correlation_id = 8;
  string causation_id = 9;
  string traceparent = 10;
  google.protobuf.Any data = 11;
}
```

Reglas:

- `event_id` nunca se reutiliza.
- `correlation_id` conserva el `x-request-id` iniciado en Gateway.
- `causation_id` identifica el comando o evento que produjo el nuevo evento.
- Las fechas se serializan en UTC.
- Los campos Protobuf eliminados se marcan `reserved`.
- No se cambia el significado de un campo existente.
- Un cambio incompatible crea una nueva versión del mensaje y, solo si cambia la semántica de particionado, un tópico nuevo.
- Nunca se publican contraseñas, hashes, tokens ni el contenido completo de los Excel.
- Los contratos generados se consumen como dependencia de build; no se copian manualmente entre servicios.

Inicialmente el repositorio y Buf serán la fuente de verdad de los esquemas. Un Schema Registry puede agregarse cuando los servicios se desplieguen con ciclos independientes; no es requisito para el primer corte.

## 5. Catálogo de eventos

### User Service

| Evento | Cuándo se emite | Clave |
|---|---|---|
| `UserRegistered` | Usuario confirmado en MySQL | `rut` |
| `UserStatusChanged` | Activación o desactivación | `rut` |

El payload no incluirá contraseña ni hash. En la primera etapa estos eventos sirven para auditoría y conciliación; no es necesario forzar un consumidor de negocio que hoy no existe.

### Roster Service

| Evento | Cuándo se emite | Clave |
|---|---|---|
| `ChampionshipCreated` | Campeonato confirmado | `championship_id` |
| `ChampionshipActivated` | Cambia el campeonato activo | `championship_id` |
| `GymnastUpserted` | Alta o edición de gimnasta | `championship_id` |
| `GymnastRemoved` | Eliminación de gimnasta | `championship_id` |
| `JudgeAssignmentChanged` | Alta o edición de rol/banca | `championship_id` |
| `JudgeAssignmentRemoved` | Eliminación de asignación | `championship_id` |
| `RosterImportCompleted` | Finaliza una importación idempotente | `championship_id` |

Los eventos de un campeonato usan la misma clave para preservar su orden. El volumen esperado es bajo y esta decisión evita que Scoring procese una gimnasta antes de conocer el campeonato.

### Scoring Service

| Evento | Cuándo se emite | Clave |
|---|---|---|
| `ScoringGymnastInitialized` | Se crea el documento de puntuación | `championship:category:rut` |
| `ScorecardUpdated` | Se confirma una nota o corrección y su nuevo total | `championship:category:rut` |
| `ActiveGymnastChanged` | Cambia la gimnasta activa | `championship:banca` |
| `ResultVisibilityChanged` | Resultado pasa a público o privado | `championship:category:rut` |
| `ChampionshipPublicationCompleted` | Publicación masiva terminada | `championship_id` |

`ScorecardUpdated` llevará el estado final del scorecard, no solo un delta. Esto hace idempotente la proyección de Results y simplifica el reprocesamiento.

## 6. Tópicos

Usar nombres estables, en minúsculas:

| Tópico | Particiones local / producción | Retención inicial | Consumidores |
|---|---:|---:|---|
| `gimnasia.user.events.v1` | 1 / 3 | 90 días | Auditoría/conciliación |
| `gimnasia.roster.events.v1` | 1 / 3 | 180 días | Scoring, Results |
| `gimnasia.scoring.events.v1` | 1 / 6 | 365 días | Results |
| `gimnasia.user.events.v1.dlq` | 1 / 3 | 30 días | Operación |
| `gimnasia.roster.events.v1.dlq` | 1 / 3 | 30 días | Operación |
| `gimnasia.scoring.events.v1.dlq` | 1 / 6 | 30 días | Operación |

Los valores de retención son un punto de partida y deben validarse con el requisito legal o deportivo de conservación de puntajes.

Configuración:

- `auto.create.topics.enable=false`;
- factor de replicación local `1`;
- factor de replicación productivo `3`;
- `min.insync.replicas=2` en producción;
- productores con `acks=all` e idempotencia habilitada;
- compresión `zstd` o `lz4`;
- límite de tamaño conservador: los eventos no contienen archivos ni lotes completos;
- prefijo adicional por ambiente si se comparte un clúster, aunque se recomienda aislar producción.

Grupos de consumidores:

| Grupo | Servicio | Suscripción |
|---|---|---|
| `scoring-roster-projector-v1` | Scoring | `roster.events.v1` |
| `results-roster-projector-v1` | Results | `roster.events.v1` |
| `results-scoring-projector-v1` | Results | `scoring.events.v1` |
| `audit-all-events-v1` | Opcional | Los tres tópicos |

## 7. Entrega confiable

### Transactional Outbox

No se debe guardar el dato y publicar directamente a Kafka en dos pasos sin coordinación.

#### User/MySQL

Agregar una tabla `outbox_events` en la misma base:

```text
event_id PK
aggregate_type
aggregate_id
event_type
schema_version
payload
headers
created_at
published_at nullable
attempts
last_error nullable
```

La modificación de `users` y el insert del outbox se hacen en la misma transacción SQLAlchemy. Los `commit()` que hoy están dentro del repositorio deberán moverse al límite transaccional del servicio.

#### Roster y Scoring/MongoDB

Configurar los MongoDB como replica set, incluso con un único nodo en desarrollo, para poder usar transacciones.

Cada operación escribe:

1. el agregado de negocio;
2. un documento en `outbox_events`;
3. opcionalmente el registro de comando idempotente;

todo dentro de una misma sesión/transacción MongoDB.

Un relay por servicio lee pendientes, publica en Kafka y luego marca `published_at`. Si cae después de publicar y antes de marcar, el evento será duplicado; esto es esperado y el consumidor lo neutraliza.

### Inbox del consumidor

Cada consumidor mantiene `processed_events` con índice único sobre:

```text
consumer_name + event_id
```

La inserción en inbox y la modificación de la proyección ocurren en la misma transacción de base de datos. El offset se confirma solo después del commit.

### Reintentos y DLQ

1. Reintentar errores transitorios con backoff exponencial y jitter.
2. No reintentar indefinidamente errores de validación o deserialización.
3. Tras el máximo de intentos, publicar el evento original y el diagnóstico en `.dlq`.
4. Confirmar el offset original únicamente después de confirmar la escritura en DLQ.
5. Incluir una herramienta o comando de replay que conserve el `event_id` original.
6. Alertar por cualquier mensaje en DLQ; una DLQ no es almacenamiento definitivo.

### Idempotencia de comandos

Los endpoints mutantes aceptarán `Idempotency-Key` o reutilizarán un `request_id` estable. El servicio dueño guardará el resultado del comando con una clave única y devolverá el resultado anterior al recibir un duplicado.

Esto es especialmente obligatorio para:

- importación de roster;
- importación de usuarios;
- envío y corrección de puntajes;
- publicación masiva.

## 8. Cambios por servicio

### 8.1 Gateway

- Mantener REST y los clientes gRPC.
- Propagar `x-request-id`, `traceparent` e `Idempotency-Key`.
- Dejar de inicializar Scoring directamente durante `/upload/roster`.
- Enviar un solo comando gRPC `ImportRoster` a Roster.
- Validar juez y banca de forma síncrona antes de aceptar un puntaje.
- Reemplazar las múltiples llamadas de `submit-all` por un único `SubmitScorecard`.
- Enviar las órdenes de publicación directamente al dueño del estado, Scoring; Results queda como servicio de lectura.
- Mantener la respuesta HTTP compatible durante la migración. Para procesos realmente asíncronos, devolver `202 Accepted`, `operationId` y un endpoint de estado.
- No hacer al Gateway consumidor de Kafka en la primera etapa.

### 8.2 User Service

- Refactorizar transacciones para que usuario y outbox se confirmen juntos.
- Emitir `UserRegistered` y `UserStatusChanged`.
- Agregar idempotencia a registro e importación.
- Implementar registro/importación por lote para evitar una llamada gRPC por fila.
- Conservar la coordinación síncrona de la asignación de jueces en la primera versión, pero agregar conciliación por `import_id`.
- Si más adelante se exige atomicidad completa entre cuenta y asignación, implementar una saga de onboarding; no usar un evento como sustituto silencioso de una transacción distribuida.

### 8.3 Roster Service

- Convertirse en único punto de entrada de la importación de roster.
- Persistir `championship_id`, nombre, fecha y estado activo de forma consistente.
- Aplicar la importación como operación idempotente.
- Crear índices únicos para campeonato, gimnasta por campeonato/categoría y juez por campeonato.
- Escribir los eventos Roster en outbox dentro de la misma transacción.
- Emitir eventos por entidad y cerrar el lote con `RosterImportCompleted`.
- Exponer estado de importación/readiness para que Gateway pueda informar cuándo Scoring terminó de inicializar.

### 8.4 Scoring Service

- Consumir `ChampionshipCreated`, `GymnastUpserted`, `GymnastRemoved` y `RosterImportCompleted`.
- Inicializar o actualizar documentos de puntuación mediante `upsert`, nunca mediante inserts no idempotentes.
- Implementar `SubmitScorecard` como una sola operación atómica.
- Modelar las notas A/E por identidad de juez o posición estable y usar `$set`; eliminar el `$push` susceptible a duplicados.
- Crear índice único sobre `gymnast_rut` por campeonato/categoría.
- Incluir `banca` en `SetGymnastDisplayRequest` y persistir campeonato, categoría, banca y RUT.
- Emitir un único `ScorecardUpdated` con el total recalculado después del commit.
- Emitir cambios de gimnasta activa y visibilidad.
- Implementar outbox, relay, inbox y apagado ordenado de los workers.

### 8.5 Results Service

- Agregar una base propia `results_db`.
- Consumir eventos de Roster y Scoring en grupos separados.
- Mantener una proyección desnormalizada por `championship/category/rut` con nombre, club, orden, scorecard, total y visibilidad.
- Calcular ranking desde la proyección local.
- Generar reportes sin llamadas en tiempo real a Roster o Scoring.
- Mantener los métodos gRPC públicos actuales para evitar romper Gateway.
- Convertir publicación/privatización en operaciones de Scoring; retirar gradualmente esa responsabilidad del handler de Results.
- Exponer en health/metrics la frescura de la proyección y el último evento aplicado.

## 9. Flujos finales

### Importar roster

```mermaid
sequenceDiagram
    participant C as Cliente
    participant G as Gateway
    participant R as Roster
    participant K as Kafka
    participant S as Scoring
    participant X as Results

    C->>G: POST /upload/roster + Idempotency-Key
    G->>R: ImportRoster(import_id, campeonato, filas)
    R->>R: Transacción datos + outbox
    R-->>G: operationId / confirmado en Roster
    R->>K: ChampionshipCreated, GymnastUpserted..., RosterImportCompleted
    K->>S: eventos de roster
    S->>S: upsert idempotente de scorecards
    K->>X: eventos de roster
    X->>X: actualiza proyección
```

La disponibilidad para puntuar debe basarse en un estado explícito de inicialización, no en un `sleep`.

### Enviar puntaje

1. Gateway valida juez, rol y banca contra Roster por gRPC.
2. Gateway envía un único `SubmitScorecard` a Scoring con `Idempotency-Key`.
3. Scoring guarda todas las notas y el total de manera atómica junto al outbox.
4. Scoring responde inmediatamente con el total confirmado.
5. El relay publica `ScorecardUpdated`.
6. Results actualiza su proyección idempotentemente.

### Publicar resultado

1. Gateway envía `SetResultVisibility` a Scoring.
2. Scoring confirma estado + outbox y responde.
3. `ResultVisibilityChanged` llega a Results.
4. Las consultas públicas leen solo la proyección de Results.

La respuesta de escritura confirma al dueño del dato. La visibilidad en Results será eventualmente consistente y tendrá un SLO medido.

## 10. Infraestructura

### Desarrollo local

Modificar `backend/docker-compose.yml` para agregar:

- `kafka` usando la imagen oficial `apache/kafka`, en modo KRaft combinado;
- listener interno para contenedores y listener externo para herramientas locales;
- volumen `kafka-data`;
- healthcheck real contra el broker;
- un `kafka-init` idempotente que cree y configure los tópicos;
- `results-db`;
- MongoDB de Roster, Scoring y Results como replica sets de un nodo;
- variables Kafka en los servicios.

No usar ZooKeeper ni creación automática de tópicos.

La versión de imagen se fija explícitamente; no se usa `latest`. Al redactar este plan la versión oficial disponible es Kafka 4.3.0, pero la compatibilidad de clientes debe validarse en el spike técnico antes de fijarla en Compose.

Variables comunes:

```text
KAFKA_BOOTSTRAP_SERVERS=kafka:9092
KAFKA_CLIENT_ID=<service-name>
KAFKA_ENABLED=true
KAFKA_SECURITY_PROTOCOL=PLAINTEXT
KAFKA_OUTBOX_POLL_INTERVAL_MS=500
KAFKA_OUTBOX_BATCH_SIZE=100
KAFKA_MAX_RETRIES=5
KAFKA_DLQ_ENABLED=true
```

### Clientes recomendados

- Python: `confluent-kafka`.
- Go: `franz-go`, para conservar builds `CGO_ENABLED=0`.

Las versiones se fijan en `requirements.txt` y `go.mod` después de una prueba de compatibilidad con el broker elegido.

### Producción

- Tres controllers y al menos tres brokers para una instalación con alta disponibilidad; en una instalación pequeña pueden evaluarse tres nodos combinados.
- Distribución entre dominios de falla.
- Factor de replicación 3 y `min.insync.replicas=2`.
- TLS, SASL y ACL por servicio.
- Disco persistente con monitoreo de capacidad y latencia.
- Sin exposición pública de listeners.
- Plan documentado para expansión, actualización y recuperación.

## 11. Observabilidad

Integrar con Prometheus, Grafana, Loki y Jaeger ya presentes.

### Métricas de aplicación

- `kafka_producer_records_total{service,topic,status}`
- `kafka_producer_delivery_seconds`
- `outbox_pending_events`
- `outbox_oldest_event_age_seconds`
- `outbox_publish_failures_total`
- `kafka_consumer_records_total{group,topic,status}`
- `kafka_consumer_processing_seconds`
- `kafka_consumer_lag`
- `kafka_consumer_retries_total`
- `kafka_dlq_records_total`
- `inbox_duplicates_total`
- `results_projection_age_seconds`

### Trazas y logs

- Inyectar `traceparent` y `correlation_id` en headers Kafka y en el envelope.
- Crear un span de productor y uno de consumidor; vincular la traza asíncrona.
- Registrar siempre `event_id`, `event_type`, tópico, partición, offset, consumer group y aggregate id.
- No registrar el payload completo de eventos con datos personales.

### Alertas mínimas

- primer evento enviado a cualquier DLQ;
- outbox más antiguo sobre el SLO;
- lag de consumidor creciendo durante varios minutos;
- proyección Results desactualizada;
- particiones sin réplica sincronizada;
- disco Kafka sobre 75/85%;
- broker o consumidor reiniciando repetidamente.

## 12. Seguridad y gobierno

- ACL de mínimo privilegio: cada servicio escribe solo sus tópicos y lee solo sus suscripciones.
- TLS y SASL en ambientes no locales.
- Secretos mediante el mecanismo de despliegue, nunca en Git.
- Clasificar RUT, nombre y club como datos personales.
- No incluir credenciales en eventos.
- Documentar dueño, contrato, retención, clave y consumidores de cada tópico.
- Revisar compatibilidad de esquemas en CI.
- Mantener auditoría de replay y operaciones sobre DLQ.

## 13. Estrategia de pruebas

### Unitarias

- serialización/deserialización Protobuf;
- generación de claves de partición;
- outbox e inbox;
- idempotencia de comandos y eventos;
- cálculo atómico del scorecard;
- evolución compatible de contratos.

### Integración

- servicio + base + Kafka real;
- commit de negocio crea outbox;
- relay publica y marca;
- caída entre publicación y marcado produce duplicado sin duplicar el efecto;
- consumidor cae después del commit y antes del offset;
- evento inválido llega a DLQ;
- reinicio y rebalance del consumer group;
- Scoring se pone al día después de estar detenido durante una importación;
- Results reconstruye la misma proyección al reprocesar.

### End-to-end

Adaptar `backend/test_e2e.py` para esperar condiciones con polling y timeout:

1. importar roster;
2. esperar `scoring_ready`;
3. importar jueces;
4. enviar scorecard con idempotency key;
5. repetir la misma solicitud y verificar que no duplica notas;
6. publicar resultado;
7. esperar la proyección;
8. verificar ranking y exportación;
9. detener Results, generar eventos, reiniciarlo y verificar catch-up;
10. detener Kafka temporalmente y verificar acumulación/recuperación del outbox.

No se usarán sleeps fijos como prueba de consistencia.

## 14. Migración y despliegue gradual

### Fase 0 — Decisiones y línea base

- Registrar ADR de arquitectura híbrida, entrega al menos una vez y Protobuf.
- Corregir banca, fecha de campeonato y atomicidad de `SubmitScorecard`.
- Definir SLO de propagación y retención.
- Medir las pruebas E2E actuales.

**Salida:** contratos síncronos seguros antes de introducir asincronía.

### Fase 1 — Kafka local y contratos

- Agregar Kafka KRaft y creación declarativa de tópicos.
- Crear contratos Protobuf y generación Go/Python.
- Añadir smoke test de producción/consumo.
- Incorporar validación de contratos en CI.

**Salida:** infraestructura reproducible y contrato compartido.

### Fase 2 — Outbox/inbox y telemetría

- Implementar componentes reutilizables de mensajería por lenguaje.
- Agregar outbox a User, Roster y Scoring.
- Agregar relay con cierre ordenado.
- Agregar inbox, DLQ, métricas y trazas.

**Salida:** camino de entrega confiable probado bajo fallas.

### Fase 3 — Piloto Roster → Scoring

- Implementar `ImportRoster` idempotente.
- Emitir eventos Roster.
- Hacer que Scoring inicialice desde Kafka.
- Ejecutar temporalmente comparación entre la inicialización antigua y la nueva.
- Desactivar la llamada Gateway → Scoring de `/upload/roster`.

**Salida:** se elimina la primera escritura distribuida del Gateway.

### Fase 4 — Scoring → Results

- Crear `results-db`.
- Emitir eventos de scorecard, gimnasta activa y visibilidad.
- Construir proyecciones de Roster y Scoring en Results.
- Comparar respuestas nuevas contra las calculadas por gRPC.
- Cambiar rankings, resultados públicos y exportación a la proyección.
- Retirar dependencias de lectura en tiempo real desde Results.

**Salida:** Results funciona durante una caída temporal de Roster o Scoring.

### Fase 5 — User y conciliación de importaciones

- Emitir eventos User.
- Convertir importación de usuarios en lote idempotente.
- Registrar `import_id` y estado por fila.
- Agregar reporte/reintento de filas parcialmente aplicadas entre User y Roster.
- Evaluar una saga solo si el negocio requiere que ambos cambios sean atómicos desde la perspectiva del usuario.

**Salida:** cargas repetibles y conciliables, sin cuentas duplicadas.

### Fase 6 — Corte y endurecimiento

- Habilitar lecturas nuevas por feature flags.
- Ejecutar pruebas de carga, fallas y recuperación.
- Configurar seguridad, ACL, dashboards y alertas.
- Documentar runbooks de lag, outbox, DLQ y replay.
- Eliminar código síncrono obsoleto después de un periodo estable.

**Salida:** Kafka pasa a ser parte soportada de producción.

## 15. Estrategia de compatibilidad y rollback

Feature flags:

```text
KAFKA_ENABLED
OUTBOX_PUBLISHER_ENABLED
ROSTER_EVENTS_CONSUMER_ENABLED
RESULTS_PROJECTION_ENABLED
RESULTS_PROJECTION_READS_ENABLED
```

Orden de despliegue:

1. infraestructura;
2. contratos compatibles;
3. consumidores apagados o en shadow;
4. productores/outbox;
5. consumidores activos;
6. comparación de datos;
7. cambio de lecturas;
8. retiro del camino antiguo.

Para la primera carga histórica, usar una ventana sin competencia activa:

1. detener escrituras;
2. crear snapshot de Roster y Scoring;
3. poblar `results_db`;
4. registrar el punto inicial de offsets;
5. activar consumidores;
6. reanudar escrituras.

Rollback:

- deshabilitar consumidores o lecturas de proyección por flag;
- volver a consultas gRPC sin borrar tópicos ni outbox;
- conservar eventos para corregir y reprocesar;
- no eliminar el camino anterior hasta completar comparación y periodo de estabilidad.

## 16. Criterios de aceptación

La implementación se considera terminada cuando:

- una caída de Kafka no impide confirmar cambios locales; estos quedan en outbox y se publican al recuperarse;
- ningún evento confirmado en outbox se pierde después de reinicios;
- procesar dos veces el mismo evento produce el mismo estado que procesarlo una vez;
- repetir un comando con la misma idempotency key no duplica usuarios, gimnastas ni notas;
- `submit-all` es una operación atómica;
- la banca de la gimnasta activa se conserva correctamente;
- Scoring se inicializa únicamente desde eventos Roster en el flujo nuevo;
- Results genera rankings y reportes desde su base propia;
- Results recupera su lag después de una caída sin intervención manual;
- todo evento no procesable termina en DLQ con diagnóstico y puede reprocesarse;
- dashboards muestran lag, edad del outbox, errores, DLQ y frescura de Results;
- las pruebas unitarias, de integración, E2E y de compatibilidad de esquema pasan en CI;
- existen runbooks de broker caído, outbox atascado, lag alto, DLQ y reconstrucción de proyección.

## 17. Orden de trabajo recomendado

| Prioridad | Trabajo | Tamaño relativo | Dependencia |
|---:|---|---:|---|
| 1 | Corregir atomicidad de scorecard, banca y campeonato | M | Ninguna |
| 2 | Kafka local, tópicos y contratos | M | 1 |
| 3 | Outbox/inbox y observabilidad común | L | 2 |
| 4 | Roster → Scoring | L | 3 |
| 5 | Scoring/Roster → Results | XL | 3 y 4 |
| 6 | Importación User/Roster y conciliación | L | 3 |
| 7 | Seguridad, carga, caos, runbooks y corte | L | 4–6 |

La ruta crítica es: **contratos → entrega confiable → Roster/Scoring → proyección Results → corte**.

## 18. Referencias técnicas

- Apache Kafka Quickstart: <https://kafka.apache.org/quickstart/>
- Documentación y conceptos de Kafka: <https://kafka.apache.org/documentation/>

