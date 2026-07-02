# Data Ownership Analysis — Gimnasia Distribuida

Análisis de qué datos almacena cada servicio y cómo se combinan en el gateway.

## 📦 Responsabilidades de cada servicio

| Servicio | Lenguaje | Base de datos | Responsabilidad |
|---|---|---|---|
| **User Service** | Python | MySQL | Gestión de usuarios: registro, login, activación/desactivación |
| **Roster Service** | Go | MongoDB | Orden de paso, bancas, jueces, CRUD de gimnastas y campeonatos |
| **Scoring Service** | Go | MongoDB | Registro, modificación y cálculo de puntajes de gimnastas |
| **Results Service** | Python | MongoDB `results_db` | Proyección de lectura para publicación, rankings y reportes |
| **Gateway** | Python | — | Orquestador REST→gRPC. Punto de entrada único al backend |

## 📋 ¿Qué almacena cada servicio?

| Dato | Almacenado en | Dueño del dato |
|---|---|---|
| **Nombre del juez** | MySQL `users.nombreJuez` | **User Service** |
| **RUT del juez** | MySQL + MongoDB roster | User + Roster (cada uno el suyo) |
| **Rol del juez** (DB/DA/A/E/Línea) | MongoDB `jueces.rol` | **Roster Service** |
| **Banca del juez** (1/2) | MongoDB `jueces.banca` | **Roster Service** |
| **Nombre de gimnasta** | MongoDB `<categoría>.gymnast_name` | **Roster Service** |
| **Club de gimnasta** | MongoDB `<categoría>.club` | **Roster Service** |
| **RUT de gimnasta** | Roster + Scoring | Ambos (cada uno necesita el suyo) |
| **Orden de paso** | MongoDB `<categoría>.order` | **Roster Service** |
| **Puntajes** (DB, DA, A[], E[], Desc, Total) | MongoDB `<campeonato>.<categoría>` | **Scoring Service** |
| **Gimnasta activa** | MongoDB `global_db.gimnasta_activa` | **Scoring Service** |
| **Estado público/privado** | MongoDB `scoring_db.public_gymnasts` | **Scoring Service** |
| **Credenciales** (username/password) | MySQL `users` | **User Service** |

## ✅ Límites correctos

### Roster Service NO almacena nombre del juez

El spec §6.2 define la colección `jueces` con solo `rut`, `rol`, `banca`.

**Proto actual:**
```protobuf
message Judge {
    string rut   = 1;
    string rol   = 2;    // DB, DA, A, E, Línea
    int32  banca = 3;    // 1 o 2
}
```

Sin campo `name`. El nombre real del juez está solo en User Service (MySQL `users.nombreJuez`).

**Endpoints:**
- `GET /judges` → solo Roster → `{rut, rol, banca}` (sin nombre) ✅
- `GET /users` → solo User → `{judgeRut, judgeName, brevet, status, username}` ✅

Si un frontend necesita jueces con nombre + rol, debe combinar ambas respuestas.

### Scoring Service NO almacena nombre/club/order de gimnastas

El modelo `GymnastDocument` en scoring:
```go
type GymnastDocument struct {
    GymnastRut string    `bson:"gymnast_rut"`
    DB         *float64  `bson:"db"`
    DA         *float64  `bson:"da"`
    A          []float64 `bson:"a"`
    E          []float64 `bson:"e"`
    Descuento  *float64  `bson:"desc"`
    Total      *float64  `bson:"total"`
    IsPublic   bool      `bson:"is_public"`
}
```

No tiene `name`, `club` ni `order`. Cuando scoring responde por proto, esos campos se devuelven como string vacío `""`, y **el gateway los completa consultando al roster**.

**Endpoints que combinan scoring + roster:**
- `GET /display/gymnast` → scoring da puntajes + gateway pide nombre/club al roster ✅
- `GET /scores/category` → scoring da puntajes + gateway pide nombre/club al roster ✅
- `GET /scores/public` → scoring da puntajes públicos + gateway pide nombre/club al roster ✅
- `GET /championship/active-gymnast` → scoring da RUT activo + gateway pide nombre/club al roster ✅

### Results Service almacena una proyección propia

Results consume eventos Kafka de Roster y Scoring y mantiene una vista
desnormalizada en `results_db`. Esa base es una proyección reconstruible, no la
fuente de verdad:

- Roster sigue siendo dueño de nombres, clubes, categorías y orden.
- Scoring sigue siendo dueño de puntajes y visibilidad.
- Results es dueño del modelo de lectura usado por rankings y exportación.

Las lecturas gRPC directas se conservan como fallback controlado durante la
migración.

### User Service NO almacena roles ni bancas

Solo almacena credenciales y nombre del juez. Los roles y bancas están en Roster Service.

### Gateway NO tiene base de datos

Solo orquesta llamadas gRPC. Nunca escribe directamente en ninguna DB.

## 🔄 Flujo de datos en endpoints compuestos

```
                            ┌─────────────┐
                            │   Gateway    │
                            │  (REST API)  │
                            └──────┬──────┘
                    ┌──────────────┼──────────────┐
                    ▼              ▼              ▼
             ┌──────────┐  ┌──────────┐  ┌──────────┐
             │   User   │  │  Roster  │  │ Scoring  │
             │ Service  │  │ Service  │  │ Service  │
             └──────────┘  └──────────┘  └──────────┘
                    │              │              │
                    ▼              ▼              ▼
             ┌──────────┐  ┌──────────┐  ┌──────────┐
             │  MySQL   │  │ MongoDB  │  │ MongoDB  │
             │  users   │  │ roster   │  │ scoring  │
             └──────────┘  └──────────┘  └──────────┘
```

### Ejemplos de flujo:

1. **Ver jueces con su información completa** → `GET /judges` + `GET /users`
2. **Ver gimnasta en evaluación** → Gateway llama a scoring (puntajes) + roster (nombre/club)
3. **Subir Excel de roster** → Gateway escribe en Roster; Scoring y Results consumen sus eventos
4. **Subir Excel de jueces** → Gateway llama a user (registra) + roster (asigna rol/banca)
5. **Enviar puntaje** → Gateway valida banca en roster, luego guarda puntaje en scoring
6. **Ver ranking** → Results consulta su proyección local alimentada por Kafka

## Resumen

| Concepto | ¿Está bien? |
|---|---|
| Roster sin nombre de juez | ✅ Correcto |
| Scoring sin nombre/club de gimnasta | ✅ Correcto |
| User solo con credenciales y nombre | ✅ Correcto |
| Results persiste solo su proyección reconstruible | ✅ Correcto |
| Gateway conserva gRPC para comandos y validaciones fuertes | ✅ Correcto |
| Cada servicio escribe solo en su DB | ✅ Correcto |
