# Rítmica Chile — Sistema de Puntuación Distribuido

Sistema de microservicios para la gestión de competencias de gimnasia rítmica. Dockerizado y listo para correr localmente.

La comunicación es híbrida: REST/gRPC para comandos y consultas inmediatas, y
Kafka para propagar eventos de Roster, Scoring y User. Results mantiene una
proyección propia para rankings y reportes. El diseño y la operación están
documentados en [PLAN_IMPLEMENTACION_KAFKA.md](PLAN_IMPLEMENTACION_KAFKA.md) y
[backend/KAFKA_RUNBOOK.md](backend/KAFKA_RUNBOOK.md).

## Requisitos Previos

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (v20+)
- [Docker Compose](https://docs.docker.com/compose/) (v2+, viene incluido en Docker Desktop)
- Puerto **8000** libre (Gateway REST)
- ~4 GB de RAM recomendado al ejecutar Kafka y observabilidad

## Estructura del Proyecto

```
backend/
├── docker-compose.yml          # Orquestación de todos los servicios
├── .env                        # Variables de entorno (crear desde .env.example)
└── services/
    ├── gateway/                # API Gateway (Python/FastAPI) - Puerto 8000
    ├── user/                   # User Service (Python/SQLAlchemy) - Puerto 50055
    ├── roster/                 # Roster Service (Go) - Puerto 8002
    ├── scoring/                # Scoring Service (Go) - Puerto 8003
    └── results/                # Results Service (Python) - Puerto 50054
```

---

## 1. Configuración de Variables de Entorno

Crear el archivo `backend/.env` a partir de la plantilla versionada:

```bash
cp backend/.env.example backend/.env
```

La plantilla incluye MySQL, MongoDB, Kafka KRaft, la proyección de Results y
los puertos de observabilidad. Ajustar credenciales y puertos antes de usarla
fuera del entorno local.

Configuración principal:

```env
# ========================================
# Base de Datos - User (MySQL 8.0)
# ========================================
MYSQL_ROOT_PASSWORD=rootpass
MYSQL_DATABASE=user_db
MYSQL_USER=user
MYSQL_PASSWORD=pass
MYSQL_PORT=3306

# ========================================
# Base de Datos - Roster (MongoDB 7.0)
# ========================================
MONGO_INITDB_ROSTER=roster_db
MONGO_PORT=27017

# ========================================
# Base de Datos - Scoring (MongoDB 7.0)
# ========================================
MONGO_INITDB_SCORING=scoring_db

# ========================================
# Gateway
# ========================================
GATEWAY_PORT=8000
GATEWAY_HOST=0.0.0.0
GATEWAY_GRPC_PORT=50050

# ========================================
# User Service
# ========================================
USER_PORT=8001
USER_GRPC_PORT=50055
BCRYPT_ROUNDS=12

# Usuario administrador (se crea automáticamente al iniciar)
ADMIN_RUT=11111111-1
ADMIN_NOMBRE=Admin Sistema
ADMIN_BREVET=admin
ADMIN_USERNAME=admin
ADMIN_PASSWORD=Admin1111111

# ========================================
# Roster Service
# ========================================
ROSTER_PORT=8002
ROSTER_GRPC_PORT=8002

# ========================================
# Scoring Service
# ========================================
SCORING_PORT=8003
SCORING_GRPC_PORT=8003
SCORING_DB_HOST=scoring-db
MONGO_CONNECT_TIMEOUT=10
MONGO_MAX_RETRIES=3
MONGO_RETRY_BACKOFF_BASE=500

# ========================================
# Results Service
# ========================================
RESULTS_PORT=50054
MONGO_INITDB_RESULTS=results_db
RESULTS_PROJECTION_READS_ENABLED=true

# ========================================
# Kafka
# ========================================
KAFKA_ENABLED=true
KAFKA_EXTERNAL_PORT=29092
KAFKA_OUTBOX_POLL_INTERVAL_MS=500
KAFKA_OUTBOX_BATCH_SIZE=100
```

---

## 2. Levantar el Sistema

```bash
cd backend

# Construir y levantar todos los contenedores
docker compose up --build -d

# Verificar que todos estén corriendo
docker compose ps
```

Esperar ~30 segundos a que todos los healthchecks pasen. Verificar con:

```bash
# Ver logs en tiempo real
docker compose logs -f

# O verificar el health del gateway
curl http://localhost:8000/health
```

**Respuesta esperada:**
```json
{"status": "healthy"}
```

### Verificar todos los servicios

```bash
curl http://localhost:8000/status
```

**Respuesta esperada:**
```json
{
  "user_service_available": true,
  "roster_service_available": true,
  "scoring_service_available": true,
  "results_service_available": true,
  "success": true,
  "message": "All services operational"
}
```

### Detener el sistema

```bash
docker compose down

# Para borrar también los volúmenes (datos):
docker compose down -v
```

---

## 3. Probar Endpoints del API Gateway

> **Base URL:** `http://localhost:8000`
>
> Todos los parámetros se envían como **query parameters**.

---

### 3.1 Autenticación

#### Login

```bash
curl -X POST "http://localhost:8000/login?username=admin&password=Admin1111111"
```

**Respuesta:**
```json
{
  "ok": true,
  "judgeRut": "11111111-1",
  "rol": "admin"
}
```

---

### 3.2 Gestión de Usuarios

#### Listar usuarios

```bash
curl "http://localhost:8000/users"
```

**Respuesta:**
```json
{
  "users": [
    {
      "judgeRut": "11111111-1",
      "judgeName": "Admin Sistema",
      "brevet": "admin",
      "status": true,
      "username": "adminsistema"
    }
  ]
}
```

#### Desactivar todos los usuarios

```bash
curl -X POST "http://localhost:8000/users/deactivate-all"
```

**Respuesta:**
```json
{"ok": true, "affected": 1}
```

#### Subir Excel de jueces

```bash
curl -X POST "http://localhost:8000/upload/users?championship_id=Campeonato2026" \
  -F "file=@jueces.xlsx"
```

> **Formato Excel esperado:** columnas `RUT | Nombre | Brevet | Rol | Banca`

---

### 3.3 Campeonato y Gimnastas

#### Subir Excel de roster (crear campeonato + inscribir gimnastas)

```bash
curl -X POST "http://localhost:8000/upload/roster?championship=Campeonato2026&date=2026-05-10" \
  -F "file=@roster.xlsx"
```

> **Formato Excel esperado:** columnas `RUT | Nombre | Club | Categoría | Orden`

**Respuesta:**
```json
{"ok": true, "inserted": 10, "total": 10}
```

#### Obtener campeonato activo

```bash
curl "http://localhost:8000/championship/current"
```

**Respuesta:**
```json
{
  "championshipId": "Campeonato2026",
  "name": "Campeonato2026",
  "date": "2026-05-10",
  "categories": ["PEQUE_ML1", "PEQUE_ML2"]
}
```

#### Listar gimnastas por categoría

```bash
curl "http://localhost:8000/gymnasts?championship_id=Campeonato2026&category=PEQUE_ML1"
```

**Respuesta:**
```json
{
  "gymnasts": [
    {"gymnastRut": "22222222-2", "name": "María González", "club": "Club Santiago", "order": 1},
    {"gymnastRut": "33333333-3", "name": "Ana López", "club": "Club Viña", "order": 2}
  ]
}
```

---

### 3.4 Gimnasta Activa

#### Establecer gimnasta activa

```bash
curl -X POST "http://localhost:8000/championship/active-gymnast?gymnast_rut=22222222-2&banca=1&category=PEQUE_ML1&championship=Campeonato2026"
```

**Respuesta:**
```json
{"ok": true, "banca": 1}
```

#### Obtener gimnasta activa

```bash
curl "http://localhost:8000/championship/active-gymnast?championship=Campeonato2026&category=PEQUE_ML1&banca=1"
```

**Respuesta:**
```json
{
  "gymnastRut": "22222222-2",
  "name": "María González",
  "club": "Club Santiago",
  "category": "PEQUE_ML1",
  "banca": 1
}
```

---

### 3.5 Jueces

#### Obtener rol de un juez

```bash
curl "http://localhost:8000/judges/role?judge_rut=44444444-4&championship_id=Campeonato2026"
```

**Respuesta:**
```json
{"role": "a", "banca": 1}
```

#### Listar jueces del campeonato

```bash
curl "http://localhost:8000/judges?championship_id=Campeonato2026"
```

**Respuesta:**
```json
{
  "judges": [
    {"rut": "44444444-4", "rol": "a", "banca": 1},
    {"rut": "55555555-5", "rol": "e", "banca": 1}
  ]
}
```

#### Dashboard del juez

```bash
curl "http://localhost:8000/judge/dashboard?judge_rut=44444444-4&championship_id=Campeonato2026"
```

**Respuesta:**
```json
{
  "banca": 1,
  "rol": "a",
  "category": "PEQUE_ML1",
  "activeGymnast": {
    "name": "María González",
    "club": "Club Santiago"
  }
}
```

---

### 3.6 Puntuación

#### Enviar nota individual (como juez)

```bash
curl -X POST "http://localhost:8000/scores/submit-one?championship=Campeonato2026&category=PEQUE_ML1&judge_rut=44444444-4&rol=a&puntaje=1.5&banca=1"
```

**Respuesta:**
```json
{
  "ok": true,
  "totalParcial": 28.5,
  "gymnast_rut": "22222222-2"
}
```

#### Enviar todas las notas (submit-all)

```bash
curl -X POST "http://localhost:8000/scores/submit-all?championship=Campeonato2026&category=PEQUE_ML1&judge_rut=44444444-4&db=5.0&da=4.0&a1=1.5&a2=1.8&e1=2.0&e2=2.3&banca=1&desc=0.5"
```

**Respuesta:**
```json
{
  "ok": true,
  "total": 24.85,
  "gymnast_rut": "22222222-2"
}
```

#### Registrar nota directa (sin validación de banca)

```bash
curl -X POST "http://localhost:8000/scores?championship=Campeonato2026&category=PEQUE_ML1&gymnast_rut=22222222-2&role=db&value=5.0"
```

**Respuesta:**
```json
{"ok": true}
```

#### Editar nota existente (admin)

```bash
curl -X POST "http://localhost:8000/scores/update?championship=Campeonato2026&category=PEQUE_ML1&gymnast_rut=22222222-2&rol=db&puntaje=5.5"
```

**Respuesta:**
```json
{"ok": true, "total": 25.35}
```

#### Ver panel de categoría (grilla admin)

```bash
curl "http://localhost:8000/scores/category?championship=Campeonato2026&category=PEQUE_ML1"
```

**Respuesta:**
```json
{
  "championship": "Campeonato2026",
  "category": "PEQUE_ML1",
  "gymnasts": [
    {
      "gymnastRut": "22222222-2",
      "name": "María González",
      "club": "Club Santiago",
      "db": 5.5,
      "da": 4.0,
      "a": [1.5, 1.8],
      "e": [2.0, 2.3],
      "desc": 0.5,
      "total": 25.35
    }
  ]
}
```

#### Ver resultados públicos (scoring directo)

```bash
curl "http://localhost:8000/scores/public?championship=Campeonato2026&category=PEQUE_ML1"
```

**Respuesta:**
```json
{
  "championship": "Campeonato2026",
  "category": "PEQUE_ML1",
  "scores": [
    {
      "gymnast_rut": "22222222-2",
      "name": "María González",
      "club": "Club Santiago",
      "order": 1,
      "db": 5.5,
      "da": 4.0,
      "descuento": 0.5,
      "total": 25.35
    }
  ]
}
```

---

### 3.7 Display (Gimnasta en Pantalla)

#### Obtener gimnasta en display con puntajes

```bash
curl "http://localhost:8000/display/gymnast?championship=Campeonato2026&category=PEQUE_ML1"
```

**Respuesta:**
```json
{
  "gymnast_rut": "22222222-2",
  "name": "María González",
  "club": "Club Santiago",
  "db": 5.5,
  "da": 4.0,
  "a": [1.5, 1.8],
  "e": [2.0, 2.3],
  "descuento": 0.5,
  "total": 25.35
}
```

#### Establecer gimnasta en display

```bash
curl -X POST "http://localhost:8000/display/gymnast?championship=Campeonato2026&category=PEQUE_ML1&gymnast_rut=22222222-2"
```

**Respuesta:**
```json
{"ok": true}
```

---

### 3.8 Resultados (Results Service)

#### Publicar resultado de una gimnasta

```bash
curl -X POST "http://localhost:8000/results/publish-one?championship=Campeonato2026&category=PEQUE_ML1&gymnast_rut=22222222-2"
```

**Respuesta:**
```json
{"ok": true}
```

#### Privatizar resultado de una gimnasta

```bash
curl -X POST "http://localhost:8000/results/private-one?championship=Campeonato2026&category=PEQUE_ML1&gymnast_rut=22222222-2"
```

**Respuesta:**
```json
{"ok": true}
```

#### Publicar todos los resultados

```bash
curl -X POST "http://localhost:8000/results/publish-all?championship=Campeonato2026"
```

**Respuesta:**
```json
{"ok": true, "affected": 10}
```

#### Ver resultados públicos por categoría (via results-service)

```bash
curl "http://localhost:8000/results/publish-category?championship=Campeonato2026&category=PEQUE_ML1"
```

**Respuesta:**
```json
{
  "gymnasts": [
    {
      "name": "María González",
      "club": "Club Santiago",
      "order": 1,
      "db_score": 5.5,
      "da_score": 4.0,
      "deduction": 0.5,
      "total": 25.35
    }
  ]
}
```

#### Ranking completo del campeonato

```bash
curl "http://localhost:8000/results/ranking/championship?championship=Campeonato2026"
```

**Respuesta:**
```json
{
  "categories": [
    {
      "category": "PEQUE_ML1",
      "gymnasts": [
        {
          "position": 1,
          "name": "María González",
          "club": "Club Santiago",
          "db_score": 5.5,
          "da_score": 4.0,
          "artistic_scores": [1.5, 1.8],
          "execution_scores": [2.0, 2.3],
          "deduction": 0.5,
          "total": 25.35
        }
      ]
    }
  ]
}
```

#### Ranking del día por categoría

```bash
curl "http://localhost:8000/results/ranking/day?championship=Campeonato2026&category=PEQUE_ML1"
```

**Respuesta:**
```json
{
  "gymnasts": [
    {
      "position": 1,
      "name": "María González",
      "club": "Club Santiago",
      "total": 25.35,
      "is_top8": true
    }
  ]
}
```

#### Exportar reporte (descarga archivo)

```bash
# Exportar como Excel
curl -o resultados.xlsx "http://localhost:8000/results/export?championship=Campeonato2026&scope=championship&format=xlsx"

# Exportar como PDF
curl -o resultados.pdf "http://localhost:8000/results/export?championship=Campeonato2026&scope=championship&format=pdf"
```

---

## 4. Flujo Completo de Prueba (Use Cases)

A continuación se describe cómo probar el sistema de extremo a extremo, simulando un día de competencia real.

### Use Case 1: Preparación del Campeonato

```bash
# 1. Verificar que el sistema esté corriendo
curl http://localhost:8000/health

# 2. Login como admin
curl -X POST "http://localhost:8000/login?username=admin&password=Admin1111111"

# 3. Subir Excel de roster (crea campeonato + gimnastas)
curl -X POST "http://localhost:8000/upload/roster?championship=TestCamp&date=2026-05-10" \
  -F "file=@roster.xlsx"

# 4. Subir Excel de jueces (crea usuarios + asigna bancas)
curl -X POST "http://localhost:8000/upload/users?championship_id=TestCamp" \
  -F "file=@jueces.xlsx"

# 5. Verificar que se crearon
curl "http://localhost:8000/championship/current"
curl "http://localhost:8000/gymnasts?championship_id=TestCamp&category=PEQUE_ML1"
curl "http://localhost:8000/judges?championship_id=TestCamp"
```

### Use Case 2: Calificación en Tiempo Real

```bash
# 1. Activar gimnasta en banca 1
curl -X POST "http://localhost:8000/championship/active-gymnast?gymnast_rut=22222222-2&banca=1&category=PEQUE_ML1&championship=TestCamp"

# 2. Juez envía nota de Artístico
curl -X POST "http://localhost:8000/scores/submit-one?championship=TestCamp&category=PEQUE_ML1&judge_rut=44444444-4&rol=a&puntaje=1.5&banca=1"

# 3. Admin registra DB, DA y Desc
curl -X POST "http://localhost:8000/scores?championship=TestCamp&category=PEQUE_ML1&gymnast_rut=22222222-2&role=db&value=5.0"
curl -X POST "http://localhost:8000/scores?championship=TestCamp&category=PEQUE_ML1&gymnast_rut=22222222-2&role=da&value=4.0"
curl -X POST "http://localhost:8000/scores?championship=TestCamp&category=PEQUE_ML1&gymnast_rut=22222222-2&role=desc&value=0.3"

# 4. Verificar panel admin (polling)
curl "http://localhost:8000/scores/category?championship=TestCamp&category=PEQUE_ML1"
```

### Use Case 3: Publicación de Resultados

```bash
# 1. Publicar resultado de una gimnasta
curl -X POST "http://localhost:8000/results/publish-one?championship=TestCamp&category=PEQUE_ML1&gymnast_rut=22222222-2"

# 2. Consultar vista pública
curl "http://localhost:8000/results/publish-category?championship=TestCamp&category=PEQUE_ML1"

# 3. Publicar todos
curl -X POST "http://localhost:8000/results/publish-all?championship=TestCamp"

# 4. Ver ranking del día
curl "http://localhost:8000/results/ranking/day?championship=TestCamp&category=PEQUE_ML1"

# 5. Ver ranking completo
curl "http://localhost:8000/results/ranking/championship?championship=TestCamp"
```

### Use Case 4: Exportación de Reportes

```bash
# Descargar reporte Excel del campeonato
curl -o reporte.xlsx "http://localhost:8000/results/export?championship=TestCamp&scope=championship&format=xlsx"

# Descargar reporte PDF del campeonato
curl -o reporte.pdf "http://localhost:8000/results/export?championship=TestCamp&scope=championship&format=pdf"
```

---

## 5. Archivos Excel de Ejemplo

### roster.xlsx (Orden de paso)

| RUT | Nombre | Club | Categoría | Orden |
|-----|--------|------|-----------|-------|
| 22222222-2 | María González | Club Santiago | PEQUE_ML1 | 1 |
| 33333333-3 | Ana López | Club Viña | PEQUE_ML1 | 2 |
| 44444444-4 | Sofía Pérez | Club Conce | PEQUE_ML2 | 1 |

### jueces.xlsx (Inscripción de jueces)

| RUT | Nombre | Brevet | Rol | Banca |
|-----|--------|--------|-----|-------|
| 55555555-5 | Jueza Uno | Nacional | a | 1 |
| 66666666-6 | Jueza Dos | Nacional | e | 1 |
| 77777777-7 | Jueza Tres | Regional | a | 2 |

---

## 6. Troubleshooting

| Problema | Solución |
|----------|---------|
| `Connection refused` en health | Esperar 30s tras `docker-compose up`. Verificar con `docker-compose ps` que todos estén `healthy`. |
| `Scoring service error` | Verificar que `scoring-db` esté corriendo: `docker logs scoring-db`. |
| `Roster service error` | Verificar que `roster-db` esté corriendo: `docker logs roster-db`. |
| `User service error` | Verificar que `user-db` esté corriendo: `docker logs user-db`. |
| Puerto 8000 ocupado | Cambiar `GATEWAY_PORT` en `.env` y usar ese puerto. |
| Datos inconsistentes | Borrar volúmenes y recrear: `docker-compose down -v && docker-compose up --build -d`. |
| Error de build en Go | Verificar que los archivos `.proto` estén compilados. Correr `docker-compose build --no-cache`. |

### Ver logs de un servicio específico

```bash
docker logs -f gateway
docker logs -f user-service
docker logs -f roster-service
docker logs -f scoring-service
docker logs -f results-service
```

---

## 7. Puertos Expuestos

| Servicio | Puerto Externo | Protocolo |
|----------|---------------|-----------|
| Gateway (REST) | 8000 | HTTP |
| Gateway (gRPC infra) | 50050 | gRPC |
| User Service | 50055 | gRPC |
| User Service (HTTP) | 8001 | HTTP |
| Roster Service | 8002 | gRPC |
| Scoring Service | 8003 | gRPC |
| Results Service | 50054 | gRPC |
| MySQL (user-db) | 3307 | MySQL |
| MongoDB (roster-db) | 27017 | MongoDB |
| MongoDB (scoring-db) | 27018 | MongoDB |

> **Nota:** Para uso normal, solo necesitas el puerto **8000** (Gateway REST). Los demás puertos están expuestos para debugging.
