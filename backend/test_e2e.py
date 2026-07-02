"""
End-to-end test for Gimnasia Distribuida.
Tests the complete flow: roster upload, judge upload, scoring, results, rankings, export.
"""
import sys
import time
import json
import os
import requests
import openpyxl

BASE = os.getenv("E2E_BASE_URL", "http://localhost:8000").rstrip("/")
CHAMPIONSHIP = os.getenv("E2E_CHAMPIONSHIP", "test_zona_norte_2026")
CATEGORY = os.getenv("E2E_CATEGORY", "PEQUE_ML1")
BANCA = int(os.getenv("E2E_BANCA", "1"))

all_pass = True
results_log = []


def log_step(step_num, description, success, data=None):
    global all_pass
    status = "✅ PASS" if success else "❌ FAIL"
    results_log.append({
        "step": step_num,
        "description": description,
        "success": success,
        "data": data,
    })
    print(f"\n{'='*60}")
    print(f"Step {step_num}: {description}")
    print(f"Status: {status}")
    if data is not None:
        preview = json.dumps(data, indent=2, default=str)
        if len(preview) > 2000:
            preview = preview[:2000] + "\n... (truncated)"
        print(f"Response: {preview}")
    print(f"{'='*60}")
    if not success:
        all_pass = False
        print("\n🔴 FAILURE DETECTED — aborting test.")
        sys.exit(1)


def api_json(method, path, **kwargs):
    url = f"{BASE}{path}"
    resp = method(url, **kwargs)
    try:
        data = resp.json()
    except Exception:
        data = {"raw_text": resp.text, "status_code": resp.status_code}
    data["_status_code"] = resp.status_code
    return data


# ============================================================
# STEP 1: Create roster Excel file
# ============================================================
print("🔷 STEP 1: Create roster Excel file")
roster_data = [
    ("11.111.111-1", "Ana Gimnasia", "Club Estrella", CATEGORY, 1),
    ("22.222.222-2", "Beti Ritmo", "Club Sol", CATEGORY, 2),
    ("33.333.333-3", "Carla Flex", "Club Luna", CATEGORY, 3),
]
wb = openpyxl.Workbook()
ws = wb.active
ws.title = "Roster"
ws.append(["rut", "name", "club", "category", "order"])
for row in roster_data:
    ws.append(list(row))
roster_path = "tmp_roster.xlsx"
wb.save(roster_path)
log_step(1, "Create roster Excel file", True,
         {"file": roster_path, "gymnasts": len(roster_data)})


# ============================================================
# STEP 2: Upload roster
# ============================================================
print("\n🔷 STEP 2: Upload roster")
with open(roster_path, "rb") as f:
    resp = requests.post(
        f"{BASE}/upload/roster",
        params={"championship": CHAMPIONSHIP, "date": "2026-05-09"},
        files={"file": ("roster.xlsx", f, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
data2 = resp.json()
data2["_status_code"] = resp.status_code
ok2 = (resp.status_code == 200 and data2.get("ok") is True
       and data2.get("inserted") == 3 and data2.get("total") == 3)
log_step(2, "Upload roster", ok2, data2)

with open(roster_path, "rb") as f:
    replay_resp = requests.post(
        f"{BASE}/upload/roster",
        params={"championship": CHAMPIONSHIP, "date": "2026-05-09"},
        files={"file": ("roster.xlsx", f, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
replay_data = replay_resp.json()
replay_data["_status_code"] = replay_resp.status_code
log_step(
    "2b",
    "Roster import is idempotent",
    replay_resp.status_code == 200 and replay_data.get("replayed") is True,
    replay_data,
)


# ============================================================
# STEP 3: Create judges Excel file
# ============================================================
print("\n🔷 STEP 3: Create judges Excel file")
judges_data = [
    ("44.444.444-4", "Maria DB", "DB001", "db", 1),
    ("55.555.555-5", "Sofia DA", "DA001", "da", 1),
    ("66.666.666-6", "Laura Artis", "A001", "a", 1),
    ("77.777.777-7", "Elena Artis", "A002", "a", 1),
    ("88.888.888-8", "Carla Ejec", "E001", "e", 1),
    ("99.999.999-9", "Paula Ejec", "E002", "e", 1),
]
wb2 = openpyxl.Workbook()
ws2 = wb2.active
ws2.title = "Judges"
ws2.append(["rut", "nombre", "brevet", "rol", "banca"])
for row in judges_data:
    ws2.append(list(row))
judges_path = "tmp_judges.xlsx"
wb2.save(judges_path)
log_step(3, "Create judges Excel file", True,
         {"file": judges_path, "judges": len(judges_data)})


# ============================================================
# STEP 4: Upload judges
# ============================================================
print("\n🔷 STEP 4: Upload judges")
with open(judges_path, "rb") as f:
    resp = requests.post(
        f"{BASE}/upload/users",
        params={"championship_id": CHAMPIONSHIP},
        files={"file": ("judges.xlsx", f, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
data4 = resp.json()
data4["_status_code"] = resp.status_code
ok4 = (resp.status_code == 200 and data4.get("ok") is True
       and data4.get("inserted") == 6)
log_step(4, "Upload judges", ok4, data4)


# ============================================================
# STEP 5: Verify championship created
# ============================================================
print("\n🔷 STEP 5: Verify championship created")
time.sleep(2)
data5 = api_json(requests.get, "/championship/current")
has_champ = CHAMPIONSHIP in str(data5)
has_cat = CATEGORY in str(data5)
ok5 = (data5.get("_status_code") == 200 and has_champ and has_cat)
log_step(5, "Verify championship created with categories", ok5, data5)


# ============================================================
# STEP 6: Verify gymnasts count=3
# ============================================================
print("\n🔷 STEP 6: Verify gymnasts")
data6 = api_json(requests.get, "/gymnasts",
                 params={"championship_id": CHAMPIONSHIP, "category": CATEGORY})
gymnasts = data6.get("gymnasts", data6.get("data", []))
if isinstance(gymnasts, dict):
    gymnasts = list(gymnasts.values()) if hasattr(gymnasts, 'values') else []
ok6 = (data6.get("_status_code") == 200 and len(gymnasts) == 3)
log_step(6, "Verify gymnasts (3)", ok6, data6)


# ============================================================
# STEP 7: Verify judges count=6 and has 'rol' field
# ============================================================
print("\n🔷 STEP 7: Verify judges")
data7 = api_json(requests.get, "/judges",
                 params={"championship_id": CHAMPIONSHIP})
judges_resp = data7.get("judges", data7.get("data", []))
judge_count = len(judges_resp) if isinstance(judges_resp, list) else 0
has_rol_field = False
if isinstance(judges_resp, list) and len(judges_resp) > 0:
    has_rol_field = "rol" in judges_resp[0]
ok7 = (data7.get("_status_code") == 200 and judge_count == 6 and has_rol_field)
log_step(7, "Verify judges (6) with 'rol' field", ok7, data7)

if not has_rol_field:
    print("  WARNING: 'rol' field not found in judges response. Fields:", list(judges_resp[0].keys()) if judges_resp else "empty")


# ============================================================
# STEP 8: Score all gymnasts
# ============================================================
print("\n🔷 STEP 8: Score all gymnasts")

score_data = [
    ("11.111.111-1", "Ana Gimnasia", 9.5, 8.0, 3.2, 3.5, 3.0, 3.3, 0.5),
    ("22.222.222-2", "Beti Ritmo", 8.0, 6.5, 2.8, 3.0, 2.5, 2.7, 0.3),
    ("33.333.333-3", "Carla Flex", 7.0, 7.5, 4.0, 3.8, 3.5, 3.7, 0.0),
]

expected_totals = {
    "11.111.111-1": 30.5,
    "22.222.222-2": 28.7,
    "33.333.333-3": 27.0,
}
expected_names = {
    "11.111.111-1": "Ana Gimnasia",
    "22.222.222-2": "Beti Ritmo",
    "33.333.333-3": "Carla Flex",
}

actual_totals = {}
display_names = {}

for gymnast_idx, (gymnast_rut, gymnast_name, db_val, da_val, a1_val, a2_val, e1_val, e2_val, desc_val) in enumerate(score_data, 1):
    print(f"\n  --- Gymnast {gymnast_idx}: {gymnast_name} ({gymnast_rut}) ---")

    # Step 8a: Set as active gymnast
    print(f"  Step 8a: Set active gymnast")
    data_act = api_json(requests.post, "/championship/active-gymnast", params={
        "gymnast_rut": gymnast_rut, "banca": BANCA,
        "category": CATEGORY, "championship": CHAMPIONSHIP,
    })
    ok_act = data_act.get("_status_code") == 200 and data_act.get("ok", False)
    log_step(f"8a.{gymnast_idx}", f"Set active gymnast {gymnast_name}", ok_act, data_act)

    # Step 8b: Submit 7 scores via submit-one
    time.sleep(0.5)
    judge_scores = [
        ("44.444.444-4", "db", db_val),
        ("55.555.555-5", "da", da_val),
        ("66.666.666-6", "a", a1_val),
        ("77.777.777-7", "a", a2_val),
        ("88.888.888-8", "e", e1_val),
        ("99.999.999-9", "e", e2_val),
        ("44.444.444-4", "desc", desc_val),
    ]

    all_scores_ok = True
    for j_rut, j_rol, j_score in judge_scores:
        resp_s = requests.post(
            f"{BASE}/scores/submit-one",
            params={
                "championship": CHAMPIONSHIP, "category": CATEGORY,
                "judge_rut": j_rut, "rol": j_rol,
                "puntaje": j_score, "banca": BANCA,
            },
        )
        try:
            data_s = resp_s.json()
        except Exception:
            data_s = {"raw_text": resp_s.text}
        data_s["_status_code"] = resp_s.status_code
        if resp_s.status_code != 200 or not data_s.get("ok", False):
            print(f"    ❌ Judge {j_rut} ({j_rol}) score={j_score}: FAIL (HTTP {resp_s.status_code})")
            print(f"       Response: {data_s}")
            all_scores_ok = False
        else:
            print(f"    ✅ Judge {j_rut} ({j_rol}) score={j_score}: OK (total={data_s.get('totalParcial', '?')})")

    duplicate_resp = requests.post(
        f"{BASE}/scores/submit-one",
        params={
            "championship": CHAMPIONSHIP,
            "category": CATEGORY,
            "judge_rut": judge_scores[2][0],
            "rol": judge_scores[2][1],
            "puntaje": judge_scores[2][2],
            "banca": BANCA,
        },
    )
    all_scores_ok = all_scores_ok and duplicate_resp.status_code == 200

    log_step(f"8b.{gymnast_idx}",
             f"Submit 7 scores for {gymnast_name}",
             all_scores_ok,
             {"scores_submitted": len(judge_scores), "all_ok": all_scores_ok})

    # Step 8c: Verify display — check name matches
    time.sleep(0.5)
    data_disp = api_json(requests.get, "/display/gymnast",
                         params={"championship": CHAMPIONSHIP, "category": CATEGORY})
    display_name = data_disp.get("name", "")
    display_names[gymnast_rut] = display_name
    name_ok = display_name == expected_names[gymnast_rut]
    arrays_not_duplicated = (
        len(data_disp.get("a", [])) == 2 and len(data_disp.get("e", [])) == 2
    )
    log_step(f"8c.{gymnast_idx}",
             f"Verify display and idempotent score arrays for '{expected_names[gymnast_rut]}'",
             data_disp.get("_status_code") == 200 and name_ok and arrays_not_duplicated,
             data_disp)

    # Step 8d: After transition to next gymnast, verify previous scores
    if gymnast_idx < len(score_data):
        next_rut = score_data[gymnast_idx][0]
        resp_next = requests.post(
            f"{BASE}/championship/active-gymnast",
            params={
                "gymnast_rut": next_rut, "banca": BANCA,
                "category": CATEGORY, "championship": CHAMPIONSHIP,
            },
        )
        print(f"  (Transitioning to next gymnast: {next_rut})")
        time.sleep(0.5)
        data_cat = api_json(requests.get, "/scores/category",
                            params={"championship": CHAMPIONSHIP, "category": CATEGORY})
        log_step(f"8d.{gymnast_idx}",
                 f"Verify scores for {gymnast_name} after transition",
                 data_cat.get("_status_code") == 200,
                 data_cat)
    else:
        data_cat = api_json(requests.get, "/scores/category",
                            params={"championship": CHAMPIONSHIP, "category": CATEGORY})
        log_step(f"8d.{gymnast_idx}",
                 f"Verify final scores for {gymnast_name}",
                 data_cat.get("_status_code") == 200,
                 data_cat)

# ============================================================
# Extract actual totals from scores/category
# ============================================================
print("\n🔷 Computing actual totals from scores/category...")
resp_final_cat = requests.get(
    f"{BASE}/scores/category",
    params={"championship": CHAMPIONSHIP, "category": CATEGORY},
)
final_cat_data = resp_final_cat.json()
gymnasts_final = final_cat_data.get("gymnasts", [])
for g in gymnasts_final:
    actual_totals[g.get("gymnastRut", "")] = g.get("total", 0)


# ============================================================
# STEP 9: Publish results
# ============================================================
print("\n🔷 STEP 9: Publish results")
for rut, name, *_ in score_data:
    time.sleep(0.3)
    data_pub = api_json(requests.post, "/results/publish-one", params={
        "championship": CHAMPIONSHIP, "category": CATEGORY, "gymnast_rut": rut,
    })
    ok_pub = data_pub.get("_status_code") == 200 and data_pub.get("ok", False)
    log_step(f"9a.{rut.split('.')[0]}", f"Publish result for {name}", ok_pub, data_pub)

time.sleep(0.5)
data_pub_cat = api_json(requests.get, "/results/publish-category", params={
    "championship": CHAMPIONSHIP, "category": CATEGORY,
})
log_step("9b", "Verify published results visible",
         data_pub_cat.get("_status_code") == 200,
         data_pub_cat)


# ============================================================
# STEP 10: Test rankings
# ============================================================
print("\n🔷 STEP 10: Test rankings")
time.sleep(0.5)
data_rank_day = api_json(requests.get, "/results/ranking/day", params={
    "championship": CHAMPIONSHIP, "category": CATEGORY,
})
log_step("10a", "Ranking by day",
         data_rank_day.get("_status_code") == 200,
         data_rank_day)

time.sleep(0.3)
data_rank_champ = api_json(requests.get, "/results/ranking/championship", params={
    "championship": CHAMPIONSHIP,
})
log_step("10b", "Championship ranking",
         data_rank_champ.get("_status_code") == 200,
         data_rank_champ)


# ============================================================
# STEP 11: Test export
# ============================================================
print("\n🔷 STEP 11: Test export")
resp_export = requests.get(
    f"{BASE}/results/export",
    params={"championship": CHAMPIONSHIP, "scope": "championship", "format": "xlsx"},
)
export_path = "tmp_report.xlsx"
with open(export_path, "wb") as f:
    f.write(resp_export.content)
file_size = os.path.getsize(export_path)
ok_export = resp_export.status_code == 200 and file_size > 0
log_step("11", "Export report XLSX", ok_export,
         {"status_code": resp_export.status_code, "file_size_bytes": file_size})


# ============================================================
# FINAL SUMMARY
# ============================================================
print("\n" + "="*60)
print("FINAL SUMMARY")
print("="*60)

print(f"\nExpected vs Actual Totals:")
print(f"{'Gymnast':<20} {'Expected':<10} {'Actual':<10} {'Match':<8}")
print("-"*50)
totals_match = True
for rut, name, *_ in score_data:
    exp = expected_totals[rut]
    act = actual_totals.get(rut, 0)
    match = "✅" if abs(exp - act) < 0.01 else "❌"
    if abs(exp - act) >= 0.01:
        totals_match = False
    print(f"{name:<20} {exp:<10} {act:<10} {match:<8}")

print(f"\nDisplay Names Check:")
print(f"{'Gymnast':<20} {'Expected':<20} {'Actual':<20} {'Match':<8}")
print("-"*70)
names_match = True
for rut, name, *_ in score_data:
    expected = expected_names[rut]
    actual = display_names.get(rut, "")
    match = "✅" if expected == actual else "❌"
    if expected != actual:
        names_match = False
    print(f"{name:<20} {expected:<20} {actual:<20} {match:<8}")

print(f"\nResults log:")
for r in results_log:
    status = "✅" if r["success"] else "❌"
    print(f"  {status} Step {r['step']}: {r['description']}")

if all_pass and totals_match and names_match:
    print("\n🎉 FINAL VERDICT: PASS")
else:
    print("\n❌ FINAL VERDICT: FAIL")
    if not all_pass:
        print("  - One or more steps failed")
    if not totals_match:
        print("  - Totals do not match expected values")
    if not names_match:
        print("  - Display names do not match expected values")
