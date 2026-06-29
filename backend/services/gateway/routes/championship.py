"""
Championship and gymnast endpoints.
Especificacion v2: getCurrentChampionship, setActiveGymnast, getActiveGymnast,
uploadRosterExcel.
"""
import logging
import io
import grpc
import pybreaker
from fastapi import APIRouter, HTTPException, Query, UploadFile, File

from grpc_clients import _retry_rpc, roster_stub, scoring_stub, BulkheadFullError

log = logging.getLogger("gateway.routes.championship")
router = APIRouter()


@router.get("/championship/current")
async def get_current_championship():
    import roster_pb2

    try:
        active = _retry_rpc(
            roster_stub,
            lambda s: s.GetActiveChampionship(
                roster_pb2.GetActiveChampionshipRequest(), timeout=5
            ),
            "roster",
        )
        categories_resp = _retry_rpc(
            roster_stub,
            lambda s: s.GetCategoriesByChampionship(
                roster_pb2.GetCategoriesByChampionshipRequest(
                    championship_id=active.name
                ),
                timeout=5,
            ),
            "roster",
        )
        return {
            "championshipId": active.championship_id,
            "name": active.name,
            "date": active.date,
            "categories": list(categories_resp.categories),
        }
    except BulkheadFullError:
        raise HTTPException(status_code=503, detail="Service overloaded, retry later")
    except pybreaker.CircuitBreakerError:
        raise HTTPException(status_code=503, detail="Roster service circuit open")
    except grpc.RpcError as e:
        log.error("get_current_championship failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Roster service error: {e.code()}")


@router.get("/gymnasts")
async def get_gymnasts(
    championship_id: str = Query(...), category: str = Query(...)
):
    import roster_pb2

    try:
        resp = _retry_rpc(
            roster_stub,
            lambda s: s.GetGymnastsByCategory(
                roster_pb2.GetGymnastsByCategoryRequest(
                    championship_id=championship_id, category=category
                ),
                timeout=5,
            ),
            "roster",
        )
        return {
            "gymnasts": [
                {
                    "gymnastRut": g.gymnast_rut,
                    "name": g.gymnast_name,
                    "club": g.club,
                    "order": g.order,
                }
                for g in resp.gymnasts
            ]
        }
    except BulkheadFullError:
        raise HTTPException(status_code=503, detail="Service overloaded, retry later")
    except pybreaker.CircuitBreakerError:
        raise HTTPException(status_code=503, detail="Roster service circuit open")
    except grpc.RpcError as e:
        log.error("get_gymnasts failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Roster service error: {e.code()}")


@router.post("/championship/active-gymnast")
async def set_active_gymnast(
    gymnast_rut: str = Query(...),
    banca: int = Query(...),
    category: str = Query(...),
    championship: str = Query(...),
):
    import scoring_pb2

    try:
        resp = _retry_rpc(
            scoring_stub,
            lambda s: s.SetGymnastDisplay(
                scoring_pb2.SetGymnastDisplayRequest(
                    championship=championship,
                    category=category,
                    gymnast_rut=gymnast_rut,
                ),
                timeout=5,
            ),
            "scoring",
        )
        return {"ok": resp.ok, "banca": banca}
    except BulkheadFullError:
        raise HTTPException(status_code=503, detail="Service overloaded, retry later")
    except pybreaker.CircuitBreakerError:
        raise HTTPException(status_code=503, detail="Scoring service circuit open")
    except grpc.RpcError as e:
        log.error("set_active_gymnast failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e.code()}")


@router.get("/championship/active-gymnast")
async def get_active_gymnast(
    championship: str = Query(...),
    category: str = Query(...),
    banca: int = Query(...),
):
    import scoring_pb2
    import roster_pb2

    try:
        resp = _retry_rpc(
            scoring_stub,
            lambda s: s.GetActiveGymnast(
                scoring_pb2.GetActiveGymnastRequest(banca=banca),
                timeout=5,
            ),
            "scoring",
        )

        # Fetch name/club from roster
        name = ""
        club = ""
        if resp.gymnast_rut:
            try:
                gym_resp = _retry_rpc(
                    roster_stub,
                    lambda s: s.GetGymnastsByCategory(
                        roster_pb2.GetGymnastsByCategoryRequest(
                            championship_id=championship, category=category
                        ),
                        timeout=5,
                    ),
                    "roster",
                )
                for g in gym_resp.gymnasts:
                    if g.gymnast_rut == resp.gymnast_rut:
                        name = g.gymnast_name
                        club = g.club
                        break
            except Exception:
                pass

        return {
            "gymnastRut": resp.gymnast_rut,
            "name": name,
            "club": club,
            "category": category,
            "banca": banca,
        }
    except BulkheadFullError:
        raise HTTPException(status_code=503, detail="Service overloaded, retry later")
    except pybreaker.CircuitBreakerError:
        raise HTTPException(status_code=503, detail="Service circuit open")
    except grpc.RpcError as e:
        log.error("get_active_gymnast failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Service error: {e.code()}")


@router.post("/upload/roster")
async def upload_roster_excel(
    championship: str = Query(...),
    date: str = Query(...),
    file: UploadFile = File(...),
):
    import scoring_pb2
    import roster_pb2

    if not file.filename or not file.filename.endswith((".xlsx", ".xls")):
        raise HTTPException(status_code=400, detail="Debe subir un archivo Excel (.xlsx)")

    try:
        contents = await file.read()
        book = _load_workbook(io.BytesIO(contents), data_only=True)
        sheet = book.active

        gymnasts_by_category = {}
        gymnasts_detail = []

        for row in sheet.iter_rows(min_row=2, values_only=True):
            if not row or not row[0]:
                continue

            rut = str(row[0]).strip()
            name = str(row[1]).strip() if len(row) > 1 else ""
            club = str(row[2]).strip() if len(row) > 2 else ""
            category = str(row[3]).strip() if len(row) > 3 else ""
            order_str = str(row[4]).strip() if len(row) > 4 else "0"
            order = int(order_str) if order_str.lstrip("-").isdigit() else 0

            if category not in gymnasts_by_category:
                gymnasts_by_category[category] = []
            gymnasts_by_category[category].append(rut)

            gymnasts_detail.append({
                "rut": rut, "name": name, "club": club,
                "category": category, "order": order,
            })

        categories = []
        for cat in gymnasts_by_category:
            gymnasts = [
                scoring_pb2.GymnastDetail(
                    gymnast_rut=g["rut"], name=g["name"], club=g["club"], order=g["order"]
                )
                for g in gymnasts_detail if g["category"] == cat
            ]
            categories.append(scoring_pb2.CategoryInput(category=cat, gymnasts=gymnasts))

        _retry_rpc(
            scoring_stub,
            lambda s: s.InitializeChampionship(
                scoring_pb2.InitializeChampionshipRequest(
                    championship=championship,
                    date=date,
                    categories=categories,
                ),
                timeout=10,
            ),
            "scoring",
        )

        # Create championship in roster service too
        _retry_rpc(
            roster_stub,
            lambda s: s.CreateChampionship(
                roster_pb2.CreateChampionshipRequest(name=championship),
                timeout=5,
            ),
            "roster",
        )

        inserted = 0
        for g in gymnasts_detail:
            try:
                _retry_rpc(
                    roster_stub,
                    lambda s: s.CreateGymnast(
                        roster_pb2.CreateGymnastRequest(
                            gymnast_rut=g["rut"],
                            gymnast_name=g["name"],
                            club=g["club"],
                            category=g["category"],
                            order=g["order"],
                            championship_id=championship,
                        ),
                        timeout=5,
                    ),
                    "roster",
                )
                inserted += 1
            except Exception as e:
                log.warning("create_gymnast failed for %s: %s", g["rut"], e)

        return {"ok": True, "inserted": inserted, "total": len(gymnasts_detail)}
    except pybreaker.CircuitBreakerError as e:
        log.error("upload_roster_excel circuit open: %s", e)
        raise HTTPException(status_code=503, detail=f"Service circuit open: {e}")
    except grpc.RpcError as e:
        log.error("upload_roster_excel failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Service error: {e.code()}")
    except Exception as e:
        log.error("upload_roster_excel failed: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


def _load_workbook(data, data_only=True):
    from openpyxl import load_workbook as _load
    return _load(data, data_only=data_only)
