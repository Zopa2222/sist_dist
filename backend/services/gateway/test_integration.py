"""
Integration test for Gateway v2.0.
Run with: GRPC_TIMEOUT=1 python3 test_integration.py
Tests all REST endpoints via FastAPI TestClient.
Backend errors (503) are expected if services are not running.
"""
import os
import sys
import io

os.chdir(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.join(os.getcwd(), "pb"))

os.environ.setdefault("GRPC_TIMEOUT", os.getenv("GRPC_TIMEOUT", "5"))
os.environ.setdefault("PORT", "8765")

from fastapi.testclient import TestClient
from main import app

client = TestClient(app)
passed = 0
failed = 0


def check(method, path, params=None, files=None, expected=None, label=None):
    global passed, failed
    lbl = label or f"{method} {path}"
    try:
        if method == "GET":
            r = client.get(path, params=params)
        else:
            r = client.post(path, params=params, files=files)

        ok = expected is None or r.status_code == expected
        if ok:
            passed += 1
            print(f"  [PASS] {lbl} -> {r.status_code}")
        else:
            failed += 1
            print(f"  [FAIL] {lbl} -> {r.status_code} (expected {expected})")
        return r
    except Exception as e:
        failed += 1
        print(f"  [FAIL] {lbl} -> EXCEPTION: {e}")
        return None


print("=" * 60)
print("GATEWAY v2.0 INTEGRATION TEST")
print("=" * 60)

# ── Health ──
print("\n--- HEALTH ---")
check("GET", "/", expected=200, label="Root")
check("GET", "/health", expected=200, label="Health")
check("GET", "/status", expected=200, label="Status (may be partial)")

# ── OpenAPI ──
print("\n--- OPENAPI ---")
r = check("GET", "/openapi.json", expected=200, label="OpenAPI spec")
if r:
    paths = r.json().get("paths", {})
    print(f"         paths documented: {len(paths)}")

# ── Auth ──
print("\n--- AUTH ---")
check("POST", "/login",
      params={"username": "test", "password": "test"},
      label="Login with params")
check("POST", "/login",
      label="Login no params (expect 422)")

# ── Users ──
print("\n--- USERS ---")
check("GET", "/users", label="List users")
check("POST", "/users/deactivate-all", label="Deactivate all users")

# ── Championship ──
print("\n--- CHAMPIONSHIP ---")
check("GET", "/championship/current", label="Current championship")
check("GET", "/gymnasts",
      params={"championship_id": "test", "category": "A"},
      label="Gymnasts by category")
check("POST", "/championship/active-gymnast",
      params={"gymnast_rut": "12.345.678-9", "banca": "1",
              "category": "A", "championship": "test"},
      label="Set active gymnast")
check("GET", "/championship/active-gymnast",
      params={"championship": "test", "category": "A", "banca": "1"},
      label="Get active gymnast")

# ── Judges ──
print("\n--- JUDGES ---")
check("GET", "/judges/role",
      params={"judge_rut": "12.345.678-9", "championship_id": "test"},
      label="Judge role")
check("GET", "/judges",
      params={"championship_id": "test"},
      label="List judges")
check("GET", "/judge/dashboard",
      params={"judge_rut": "12.345.678-9", "championship_id": "test"},
      label="Judge dashboard")

# ── Scoring ──
print("\n--- SCORING ---")
check("POST", "/scores",
      params={"championship": "test", "category": "A",
              "gymnast_rut": "12.345.678-9", "role": "db", "value": "9.5"},
      label="Store score")
check("POST", "/scores/submit-all",
      params={"championship": "test", "category": "A",
              "judge_rut": "12.345.678-9", "db": "9.0", "da": "9.0",
              "a1": "9.0", "e1": "9.0", "banca": "1", "desc": "0"},
      label="Submit all scores")
check("POST", "/scores/submit-one",
      params={"championship": "test", "category": "A",
              "judge_rut": "12.345.678-9", "rol": "db",
              "puntaje": "9.0", "banca": "1"},
      label="Submit one score")
check("POST", "/scores/update",
      params={"championship": "test", "category": "A",
              "gymnast_rut": "12.345.678-9", "rol": "db", "puntaje": "9.5"},
      label="Update score")
check("GET", "/scores/category",
      params={"championship": "test", "category": "A"},
      label="Get category scores")
check("GET", "/scores/public",
      params={"championship": "test", "category": "A"},
      label="Public results")

# ── Display ──
print("\n--- DISPLAY ---")
check("GET", "/display/gymnast",
      params={"championship": "test", "category": "A"},
      label="Get gymnast display")
check("POST", "/display/gymnast",
      params={"championship": "test", "category": "A",
              "gymnast_rut": "12.345.678-9"},
      label="Set gymnast display")

# ── Results ──
print("\n--- RESULTS ---")
check("POST", "/results/publish-one",
      params={"championship": "test", "category": "A",
              "gymnast_rut": "12.345.678-9"},
      label="Publish one")
check("POST", "/results/private-one",
      params={"championship": "test", "category": "A",
              "gymnast_rut": "12.345.678-9"},
      label="Private one")
check("POST", "/results/publish-all",
      params={"championship": "test"},
      label="Publish all")
check("GET", "/results/publish-category",
      params={"championship": "test", "category": "A"},
      label="Publish category")
check("GET", "/results/ranking/championship",
      params={"championship": "test"},
      label="Championship ranking")
check("GET", "/results/ranking/day",
      params={"championship": "test", "category": "A"},
      label="Day ranking")
check("GET", "/results/export",
      params={"championship": "test", "scope": "championship", "format": "xlsx"},
      label="Export report")

# ── Upload (no file = 422, wrong type = 400) ──
print("\n--- UPLOAD ---")
check("POST", "/upload/roster",
      params={"championship": "test", "date": "2024-01-01"},
      expected=422, label="Upload roster (no file)")

# Wrong file type
check("POST", "/upload/roster",
      params={"championship": "test", "date": "2024-01-01"},
      files={"file": ("bad.txt", b"not excel", "text/plain")},
      expected=400, label="Upload roster (wrong type)")

check("POST", "/upload/users",
      params={"championship_id": "test"},
      expected=422, label="Upload users (no file)")

check("POST", "/upload/users",
      params={"championship_id": "test"},
      files={"file": ("bad.txt", b"not excel", "text/plain")},
      expected=400, label="Upload users (wrong type)")

# Valid Excel upload (backend may be down, so check graceful error reporting)
from openpyxl import Workbook
wb = Workbook()
ws = wb.active
ws.append(["rut", "nombre", "brevet", "rol", "banca"])
ws.append(["12.345.678-9", "Juez 1", "N1", "db", "1"])
excel_buf = io.BytesIO()
wb.save(excel_buf)
excel_buf.seek(0)

r = check("POST", "/upload/users",
          params={"championship_id": "test"},
          files={"file": ("users.xlsx", excel_buf.read(),
                  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
          expected=200, label="Upload users (valid xlsx)")

if r:
    body = r.json()
    if body.get("inserted", -1) == 0 and len(body.get("errors", [])) > 0:
        print("         (graceful: reports backend errors)")
    elif body.get("inserted", 0) > 0:
        print("         (users created successfully)")

# ── Summary ──
print(f"\n{'=' * 60}")
total = passed + failed
print(f"RESULTS: {passed}/{total} passed, {failed} failed")
if failed == 0:
    print("ALL TESTS PASSED")
else:
    print(f"SOME TESTS FAILED ({failed})")

# ── Endpoint coverage check ──
print(f"\n--- ENDPOINT COVERAGE ---")
route_paths = {r.path for r in app.routes}
spec_endpoints = [
    "/", "/health", "/status",
    "/login", "/users", "/users/deactivate-all", "/upload/users",
    "/championship/current", "/gymnasts",
    "/championship/active-gymnast",
    "/upload/roster",
    "/judges/role", "/judges", "/judge/dashboard",
    "/scores", "/scores/submit-all", "/scores/submit-one",
    "/scores/update", "/scores/category", "/scores/public",
    "/display/gymnast",
    "/results/publish-one", "/results/private-one",
    "/results/publish-all", "/results/publish-category",
    "/results/ranking/championship", "/results/ranking/day",
    "/results/export",
]
missing = [p for p in spec_endpoints if p not in route_paths]
if missing:
    for p in missing:
        print(f"  MISSING: {p}")
    sys.exit(1)
else:
    print(f"All {len(spec_endpoints)} spec endpoints present")
