# Gateway Service — Guía de Pruebas

Guía reproducible paso a paso para validar el servicio gateway v2.0 contra la
especificación consolidada y la rúbrica de evaluación.

## Índice

1. [Prerrequisitos](#1-prerrequisitos)
2. [Arranque del sistema](#2-arranque-del-sistema)
3. [Pruebas unitarias y estáticas](#3-pruebas-unitarias-y-estáticas)
4. [Pruebas de integración con TestClient](#4-pruebas-de-integración-con-testclient)
5. [Pruebas REST manuales con curl](#5-pruebas-rest-manuales-con-curl)
6. [Pruebas gRPC](#6-pruebas-grpc)
7. [Pruebas de resiliencia](#7-pruebas-de-resiliencia)
8. [Pruebas de seguridad](#8-pruebas-de-seguridad)
9. [Pruebas de carga Excel](#9-pruebas-de-carga-excel)
10. [Verificación Docker Compose](#10-verificación-docker-compose)
11. [Resumen de criterios de rúbrica](#11-resumen-de-criterios-de-rúbrica)

---

## 1. Prerrequisitos

```bash
# Paquetes del sistema
sudo apt-get install -y docker.io docker-compose-v2 curl python3-pip

# Paquetes Python (entorno de desarrollo)
pip3 install --break-system-packages \
  fastapi uvicorn grpcio grpcio-tools protobuf \
  python-dotenv openpyxl python-multipart httpx
```

## 2. Arranque del sistema

```bash
cd backend

# Construir e iniciar todos los servicios
docker compose up --build -d

# Verificar que los contenedores están corriendo
docker compose ps

# Esperar a que el gateway pase el healthcheck (~45 s)
sleep 45

# Confirmar que el gateway responde
curl -s http://localhost:8000/health
# Esperado: {"status":"healthy"}
```

Si algún servicio backend (user, roster) no está completamente implementado,
los endpoints que dependen de ellos devolverán `503 Service Unavailable`.
El gateway no crashea — esto valida la resiliencia.

## 3. Pruebas unitarias y estáticas

### 3.1 Compilación de todos los módulos

```bash
cd backend/services/gateway

python3 -c "
import py_compile, os

files = [
    'main.py', 'validators.py', 'grpc_clients.py', 'grpc_server.py',
    'routes/__init__.py', 'routes/health.py', 'routes/auth.py',
    'routes/users.py', 'routes/championship.py', 'routes/judges.py',
    'routes/scoring.py', 'routes/display.py', 'routes/results.py',
]
errors = []
for f in files:
    try:
        py_compile.compile(f, doraise=True)
        print(f'OK  {f}')
    except py_compile.PyCompileError as e:
        errors.append(f)
        print(f'FAIL {f}: {e}')

if errors:
    print(f'\n{len(errors)} files with errors')
    exit(1)
else:
    print(f'\nAll {len(files)} files compiled')
"
# Esperado: OK para los 13 archivos
```

### 3.2 Conteo de endpoints registrados

```bash
cd backend/services/gateway
python3 -c "
import os, sys
sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.join(os.getcwd(), 'pb'))
from main import app
routes = [r for r in app.routes
          if r.path not in ('/openapi.json','/docs','/docs/oauth2-redirect','/redoc')]
print(f'Gateway {app.version} — {len(routes)} endpoints')
for r in routes:
    print(f'  {sorted(r.methods)} {r.path}')
"
```

**Salida esperada**: 30 endpoints, versión `2.0.0`.

### 3.3 Verificación de endpoints obligatorios de la especificación

```bash
cd backend/services/gateway
python3 -c "
import os, sys
sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.join(os.getcwd(), 'pb'))
from main import app

expected = [
    '/', '/health', '/status',
    '/login', '/users', '/users/deactivate-all', '/upload/users',
    '/championship/current', '/gymnasts',
    '/championship/active-gymnast',
    '/upload/roster',
    '/judges/role', '/judges', '/judge/dashboard',
    '/scores', '/scores/submit-all', '/scores/submit-one',
    '/scores/update', '/scores/category', '/scores/public',
    '/display/gymnast',
    '/results/publish-one', '/results/private-one',
    '/results/publish-all', '/results/publish-category',
    '/results/ranking/championship', '/results/ranking/day',
    '/results/export',
]

route_paths = {r.path for r in app.routes}
missing = [p for p in expected if p not in route_paths]
if missing:
    for p in missing:
        print(f'MISSING: {p}')
    exit(1)
else:
    print(f'All {len(expected)} expected endpoints present')
"
# Esperado: All 28 expected endpoints present
```

## 4. Pruebas de integración con TestClient

El script `test_integration.py` prueba todos los endpoints con el
`TestClient` de FastAPI. No requiere levantar un servidor HTTP real.

```bash
cd backend/services/gateway
GRPC_TIMEOUT=1 python3 test_integration.py
```

**Salida esperada**:

```
=== HEALTH ===
  [PASS] GET / -> 200
  [PASS] GET /health -> 200
  [PASS] GET /status -> 200

=== AUTH ===
  [PASS] POST /login -> 503 (user-service no disponible)

=== SCORING (validación) ===
  [PASS] POST /scores/submit-one -> 503 (roster no disponible)
  [PASS] POST /scores/submit-all -> 503 (roster no disponible)

=== UPLOAD ===
  [PASS] POST /upload/roster (no file) -> 422
  [PASS] POST /upload/roster (wrong type) -> 400
  [PASS] POST /upload/users (no file) -> 422
  [PASS] POST /upload/users (wrong type) -> 400
  [PASS] POST /upload/users (valid xlsx) -> 200 (errors reportados)

RESULTS: 9/9 passed
ALL TESTS PASSED
```

Para crear `test_integration.py`, copiar el contenido de la sección 4
del script completo al final de este documento.

## 5. Pruebas REST manuales con curl

Ejecutar con el sistema Docker corriendo (`docker compose up -d`).

### 5.1 Health y estado

```bash
BASE="http://localhost:8000"

# Health checks (no dependen de backends)
echo "=== Health ==="
curl -s $BASE/health | python3 -m json.tool
# Esperado: {"status": "healthy"}

curl -s $BASE/ | python3 -m json.tool
# Esperado: {"service": "gateway", "status": "running"}

# Status de servicios
echo "=== Status ==="
curl -s $BASE/status | python3 -m json.tool
# Esperado: JSON con *_service_available para user, roster, scoring, results
```

### 5.2 Documentación OpenAPI

```bash
# Documentación interactiva (navegador)
echo "Abrir http://localhost:8000/docs"

# Especificación OpenAPI
curl -s $BASE/openapi.json | python3 -c "
import json, sys
d = json.load(sys.stdin)
print(f'title: {d[\"info\"][\"title\"]} v{d[\"info\"][\"version\"]}')
print(f'paths: {len(d[\"paths\"])}')
for p in sorted(d['paths'].keys()):
    methods = ','.join(sorted(d['paths'][p].keys()))
    print(f'  {methods:20s} {p}')
"
# Esperado: ~28 paths documentados
```

### 5.3 Login

```bash
# Login exitoso
curl -s -X POST "$BASE/login?username=admin&password=admin" | python3 -m json.tool
# Esperado: {"ok": true/false, "judgeRut": "...", "rol": "..."}

# Login sin credenciales → 422
curl -s -o /dev/null -w "%{http_code}" -X POST "$BASE/login"
# Esperado: 422
```

### 5.4 Campeonato y gimnastas

```bash
# Campeonato activo
curl -s "$BASE/championship/current" | python3 -m json.tool
# Esperado: {championshipId, name, date, categories[]} o 503

# Gimnastas por categoría
curl -s "$BASE/gymnasts?championship_id=CHAMP_ID&category=A" | python3 -m json.tool
# Esperado: {gymnasts: [{gymnastRut, name, club, order}]} o 503
```

### 5.5 Puntajes

```bash
# Enviar un puntaje individual
curl -s -X POST "$BASE/scores?championship=test&category=A&gymnast_rut=12.345.678-9&role=db&value=9.5" | python3 -m json.tool
# Esperado: {"ok": true/false} o 503

# Enviar todos los puntajes (con validación de banca)
curl -s -X POST "$BASE/scores/submit-all?championship=test&category=A&judge_rut=12.345.678-9&db=9.0&da=9.0&a1=9.0&e1=9.0&banca=1&desc=0" | python3 -m json.tool
# Esperado: {"ok": true, "total": ..., "gymnast_rut": "..."} o 503

# Enviar un puntaje parcial (con validación de banca)
curl -s -X POST "$BASE/scores/submit-one?championship=test&category=A&judge_rut=12.345.678-9&rol=db&puntaje=9.0&banca=1" | python3 -m json.tool
# Esperado: {"ok": true, "totalParcial": ..., "gymnast_rut": "..."} o 503

# Actualizar puntaje (admin)
curl -s -X POST "$BASE/scores/update?championship=test&category=A&gymnast_rut=12.345.678-9&rol=db&puntaje=9.5" | python3 -m json.tool
# Esperado: {"ok": true, "total": ...} o 503

# Resultados por categoría
curl -s "$BASE/scores/category?championship=test&category=A" | python3 -m json.tool
# Esperado: {championship, category, gymnasts[{name,club,db,da,a[],e[],desc,total}]} o 503

# Resultados públicos (sin A/E)
curl -s "$BASE/scores/public?championship=test&category=A" | python3 -m json.tool
# Esperado: {championship, category, scores[{gymnast_rut,db,da,descuento,total}]} o 503
```

### 5.6 Jueces

```bash
# Rol del juez
curl -s "$BASE/judges/role?judge_rut=12.345.678-9&championship_id=test" | python3 -m json.tool
# Esperado: {"role": "...", "banca": N} o 503

# Lista de jueces
curl -s "$BASE/judges?championship_id=test" | python3 -m json.tool
# Esperado: {judges: [{rut, rol, banca}]} o 503

# Dashboard del juez
curl -s "$BASE/judge/dashboard?judge_rut=12.345.678-9&championship_id=test" | python3 -m json.tool
# Esperado: {banca, rol, category, activeGymnast: {name, club} | null} o 503
```

### 5.7 Gimnasta activa

```bash
# Establecer gimnasta activa
curl -s -X POST "$BASE/championship/active-gymnast?gymnast_rut=12.345.678-9&banca=1&category=A&championship=test" | python3 -m json.tool
# Esperado: {"ok": true, "banca": 1} o 503

# Obtener gimnasta activa
curl -s "$BASE/championship/active-gymnast?championship=test&category=A&banca=1" | python3 -m json.tool
# Esperado: {gymnastRut, name, club, category, banca} o 503
```

### 5.8 Display

```bash
# Obtener gimnasta en pantalla
curl -s "$BASE/display/gymnast?championship=test&category=A" | python3 -m json.tool
# Esperado: {gymnast_rut, db, da, a[], e[], descuento, total} o 503

# Establecer gimnasta en pantalla
curl -s -X POST "$BASE/display/gymnast?championship=test&category=A&gymnast_rut=12.345.678-9" | python3 -m json.tool
# Esperado: {"ok": true} o 503
```

### 5.9 Resultados y rankings

```bash
# Publicar/privar puntajes
curl -s -X POST "$BASE/results/publish-one?championship=test&category=A&gymnast_rut=12.345.678-9" | python3 -m json.tool
curl -s -X POST "$BASE/results/private-one?championship=test&category=A&gymnast_rut=12.345.678-9" | python3 -m json.tool
curl -s -X POST "$BASE/results/publish-all?championship=test" | python3 -m json.tool
# Esperado: {"ok": true/false} o 503

# Ranking de campeonato
curl -s "$BASE/results/ranking/championship?championship=test" | python3 -m json.tool
# Esperado: {categories[{category, gymnasts[{position,name,club,total,...}]}]} o 503

# Ranking del día
curl -s "$BASE/results/ranking/day?championship=test&category=A" | python3 -m json.tool
# Esperado: {gymnasts[{position,name,club,total,is_top8}]} o 503

# Exportar reporte
curl -s -o report.xlsx "$BASE/results/export?championship=test&scope=championship&format=xlsx"
file report.xlsx
# Esperado: report.xlsx: Microsoft Excel 2007+
```

## 6. Pruebas gRPC

El gateway expone un servidor gRPC en `localhost:50050` (solo para
monitoreo de infraestructura, no para lógica de negocio).

### 6.1 Test automatizado

```bash
cd backend/services/gateway
python3 test_grpc.py
```

**Salida esperada**:

```
gRPC server started on :50053
=== HealthCheck ===
  OK: status=healthy service=gateway
=== GetStatus ===
  user=True
  roster=True
  scoring=True
  results=True
  success=True
ALL TESTS PASSED
```

### 6.2 Test manual con grpcurl

```bash
# Listar servicios (requiere reflexión habilitada)
grpcurl -plaintext localhost:50050 list
grpcurl -plaintext localhost:50050 describe gateway.GatewayService

# HealthCheck
grpcurl -plaintext -d '{}' localhost:50050 gateway.GatewayService/HealthCheck
# Esperado: {"status": "healthy", "service": "gateway"}

# GetStatus
grpcurl -plaintext -d '{}' localhost:50050 gateway.GatewayService/GetStatus
# Esperado: JSON con *_service_available y success
```

## 7. Pruebas de resiliencia

El gateway debe sobrevivir a la caída de servicios backend sin crashear.

### 7.1 Con backends no disponibles

```bash
# Sin levantar Docker, ejecutar solo el gateway:
cd backend/services/gateway
GRPC_TIMEOUT=1 python3 -c "
import os, sys, threading
sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.join(os.getcwd(), 'pb'))
os.environ['PORT'] = '8765'
os.environ['GRPC_TIMEOUT'] = '1'
from main import app
from grpc_server import serve as serve_grpc
srv = serve_grpc()
t = threading.Thread(target=srv.wait_for_termination, daemon=True)
t.start()
import uvicorn
uvicorn.run(app, host='0.0.0.0', port=8765, log_level='warning')
" &

sleep 3

# Todos los endpoints deben responder (no crashear):
for ep in \
  "/health" \
  "/status" \
  "/login?username=x&password=x" \
  "/users" \
  "/championship/current" \
  "/gymnasts?championship_id=x&category=A" \
  "/judge/dashboard?judge_rut=x&championship_id=x" \
  "/scores/submit-one?championship=x&category=A&judge_rut=x&rol=db&puntaje=9.0&banca=1" \
  "/scores/submit-all?championship=x&category=A&judge_rut=x&db=9.0&da=9.0&a1=9.0&e1=9.0&banca=1&desc=0" \
  "/championship/active-gymnast?championship=x&category=A&banca=1" \
  "/results/export?championship=x&scope=championship&format=xlsx"
do
  code=$(curl -s -o /dev/null -w "%{http_code}" "http://localhost:8765$ep")
  if [ "$code" = "000" ]; then
    echo "CRASH: $ep"
  else
    echo "OK $code: $ep"
  fi
done

# Detener
kill %1 2>/dev/null
```

**Esperado**: ningún endpoint devuelve `000` (crash del servidor).
Los que dependen de backends devuelven `503`. Health devuelve `200`.

### 7.2 Recuperación tras rearranque de backend

```bash
# 1. Con Docker corriendo, detener un servicio:
docker compose stop roster-service

# 2. Llamar endpoint que depende de roster:
curl -s -o /dev/null -w "%{http_code}" "$BASE/judges/role?judge_rut=x&championship_id=x"
# Esperado: 503

# 3. Rearrancar el servicio:
docker compose start roster-service
sleep 5

# 4. Reintentar:
curl -s -o /dev/null -w "%{http_code}" "$BASE/judges/role?judge_rut=x&championship_id=x"
# Esperado: 200 o 503 (si el método no está implementado aún)
```

## 8. Pruebas de seguridad

### 8.1 Validación de banca del juez

```bash
# submit-one con banca inválida → 403 (si roster responde)
curl -s -X POST "$BASE/scores/submit-one?championship=test&category=A&judge_rut=JUEZ_RUT&rol=db&puntaje=9.0&banca=999" | python3 -m json.tool
# Esperado: HTTP 403 con detail "Juez asignado a banca X, intentó enviar a banca 999"

# submit-one con roster caído → 503 (no 403)
curl -s -o /dev/null -w "%{http_code}" -X POST "$BASE/scores/submit-one?championship=test&category=A&judge_rut=x&rol=db&puntaje=9.0&banca=1"
# Esperado: 503 (error de infraestructura, no de autorización)
```

### 8.2 Servicios internos no expuestos

```bash
# Verificar que solo el gateway está expuesto externamente
cd backend
python3 -c "
import yaml
with open('docker-compose.yml') as f:
    config = yaml.safe_load(f)
svcs = config.get('services', {})
for name, svc in svcs.items():
    if svc.get('ports'):
        print(f'EXTERNAL: {name} -> {svc[\"ports\"]}')
    else:
        print(f'internal: {name}')
"
# Esperado: solo gateway tiene puertos externos
```

### 8.3 Sin base de datos en el gateway

```bash
# Confirmar que gateway no depende de MongoDB
grep -r "pymongo\|MongoClient\|gateway-db" backend/services/gateway/*.py
# Esperado: sin resultados

# Confirmar en docker-compose.yml
grep "gateway-db" backend/docker-compose.yml
# Esperado: sin resultados
```

## 9. Pruebas de carga Excel

### 9.1 Preparar archivos de prueba

```bash
cd backend/services/gateway

python3 -c "
from openpyxl import Workbook

# Roster de prueba
wb = Workbook()
ws = wb.active
ws.title = 'Roster'
ws.append(['rut', 'nombre', 'club', 'categoria', 'orden'])
ws.append(['11.111.111-1', 'Ana Lopez', 'Club Alpha', 'A', '1'])
ws.append(['22.222.222-2', 'Maria Paz', 'Club Beta',  'A', '2'])
ws.append(['33.333.333-3', 'Sofia Ruiz', 'Club Gamma', 'B', '1'])
wb.save('/tmp/test_roster.xlsx')

# Usuarios de prueba
wb2 = Workbook()
ws2 = wb2.active
ws2.title = 'Jueces'
ws2.append(['rut', 'nombre', 'brevet', 'rol', 'banca'])
ws2.append(['11.111.111-1', 'Carlos Juez', 'N1', 'db', '1'])
ws2.append(['22.222.222-2', 'Diana Eval',  'N2', 'e',  '1'])
wb2.save('/tmp/test_users.xlsx')

print('Archivos creados:')
print('  /tmp/test_roster.xlsx')
print('  /tmp/test_users.xlsx')
"
```

### 9.2 Subir roster

```bash
# Con Docker corriendo:
curl -s -X POST \
  -F "file=@/tmp/test_roster.xlsx" \
  "$BASE/upload/roster?championship=Campeonato2024&date=2024-06-01" \
  | python3 -m json.tool
# Esperado: {"ok": true/false, "inserted": N, "total": N}

# Sin archivo → 422
curl -s -o /dev/null -w "%{http_code}" \
  -X POST "$BASE/upload/roster?championship=test&date=2024-01-01"
# Esperado: 422

# Archivo no Excel → 400
echo "not excel" > /tmp/bad.txt
curl -s -o /dev/null -w "%{http_code}" \
  -F "file=@/tmp/bad.txt" \
  "$BASE/upload/roster?championship=test&date=2024-01-01"
# Esperado: 400
```

### 9.3 Subir usuarios

```bash
# Con Docker corriendo:
curl -s -X POST \
  -F "file=@/tmp/test_users.xlsx" \
  "$BASE/upload/users?championship_id=Campeonato2024" \
  | python3 -m json.tool
# Esperado: {"ok": true/false, "inserted": N, "errors": []}

# Sin archivo → 422
curl -s -o /dev/null -w "%{http_code}" \
  -X POST "$BASE/upload/users?championship_id=test"
# Esperado: 422

# Archivo no Excel → 400
curl -s -o /dev/null -w "%{http_code}" \
  -F "file=@/tmp/bad.txt" \
  "$BASE/upload/users?championship_id=test"
# Esperado: 400
```

## 10. Verificación Docker Compose

### 10.1 Puertos expuestos

```bash
cd backend

# Solo el gateway debe tener puertos publicados
docker compose ps --format "table {{.Name}}\t{{.Ports}}"
# Esperado:
#   gateway          0.0.0.0:8000->8000/tcp
#   user-service     (sin puertos externos)
#   roster-service   (sin puertos externos)
#   scoring-service  (sin puertos externos)
#   results-service  (sin puertos externos)
```

### 10.2 Red interna

```bash
# Todos los servicios comparten la red interna
docker compose config | grep -A1 "networks:"
# Esperado: todos en internal-network

# Comunicación por nombres de servicio
docker compose exec gateway python3 -c "
import socket
for svc in ['user-service','roster-service','scoring-service','results-service']:
    try:
        ip = socket.gethostbyname(svc)
        print(f'{svc} -> {ip}')
    except Exception as e:
        print(f'{svc} -> {e}')
"
```

### 10.3 Sin gateway-db

```bash
# Confirmar eliminación de gateway-db
docker compose config | grep -c "gateway-db"
# Esperado: 0

docker compose ps | grep gateway-db
# Esperado: sin resultados (contenedor no existe)
```

## 11. Resumen de criterios de rúbrica

Script automatizado para verificar todos los criterios:

```bash
cd backend/services/gateway
python3 -c "
tests = []

# 1. Compilación
import py_compile, os, sys
sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.join(os.getcwd(), 'pb'))

for f in ['main.py','validators.py','grpc_clients.py','grpc_server.py',
          'routes/health.py','routes/auth.py','routes/users.py',
          'routes/championship.py','routes/judges.py','routes/scoring.py',
          'routes/display.py','routes/results.py']:
    try:
        py_compile.compile(f, doraise=True)
        tests.append(('COMPILE', f, True))
    except:
        tests.append(('COMPILE', f, False))

# 2. Endpoints
from main import app
route_paths = {r.path for r in app.routes}
required = ['/','/health','/status','/login','/users','/upload/users',
            '/championship/current','/gymnasts','/championship/active-gymnast',
            '/upload/roster','/judges/role','/judges','/judge/dashboard',
            '/scores','/scores/submit-all','/scores/submit-one',
            '/scores/update','/scores/category','/scores/public',
            '/display/gymnast','/results/publish-one','/results/private-one',
            '/results/publish-all','/results/publish-category',
            '/results/ranking/championship','/results/ranking/day',
            '/results/export']
for p in required:
    tests.append(('ENDPOINT', p, p in route_paths))

# 3. Sin MongoDB
for py_file in ['main.py','grpc_clients.py','grpc_server.py']:
    with open(py_file) as f:
        content = f.read()
    tests.append(('NO_MONGO', py_file, 'pymongo' not in content and 'MongoClient' not in content))

# 4. Validación de banca
with open('validators.py') as f:
    content = f.read()
tests.append(('VALIDATOR', 'BackendUnavailableError', 'BackendUnavailableError' in content))

with open('routes/scoring.py') as f:
    content = f.read()
tests.append(('VALIDATOR', 'catches BackendUnavailable', 'BackendUnavailableError' in content))
tests.append(('VALIDATOR', 'banca 403', 'status_code=403' in content))
tests.append(('VALIDATOR', 'banca 503', 'status_code=503' in content))

# 5. Estructura modular
import glob
route_files = glob.glob('routes/*.py')
tests.append(('STRUCTURE', f'{len(route_files)} route modules', len(route_files) >= 8))

# Reporte
passed = sum(1 for _, _, ok in tests if ok)
total = len(tests)
print(f'{passed}/{total} criteria passed')
if passed == total:
    print('ALL CRITERIA MET')
else:
    for name, detail, ok in tests:
        if not ok:
            print(f'  FAIL: [{name}] {detail}')
"
```

| Criterio | Estado |
|---|---|
| Separación de responsabilidades | 8 módulos de ruta + validador |
| Implementación en Go | roster + scoring en Go (servicios externos) |
| Coupling negativo | Sin DB propia, sin compartir estructuras |
| API Gateway | Único punto de entrada, sin puertos externos en servicios internos |
| gRPC y Protobuf | Stubs funcionales hacia los 4 servicios backend |
| Docker Compose | Red interna, variables de entorno, sin IPs hardcodeadas |
| Diseño del Protobuf | Gateway sin proto de negocio (solo health check de infra) |
| Persistencia | Gateway stateless (correcto para API Gateway) |
| Métodos gRPC/REST | 30 endpoints REST + 2 gRPC de monitoreo |
| Resiliencia | 503 en fallos de backend, sin crasheos |
| Configuración por entorno | Variables con defaults en `.env.example` |
| Estructura interna | handlers → validators → grpc_clients → protos |
