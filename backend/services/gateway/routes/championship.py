"""
Championship and gymnast endpoints.
Especificacion v2: getCurrentChampionship, setActiveGymnast, getActiveGymnast,
uploadRosterExcel.
"""
import logging
import io
import hashlib
import asyncio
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
                    banca=banca,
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
    import roster_pb2
    import scoring_pb2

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

            gymnasts_detail.append({
                "rut": rut, "name": name, "club": club,
                "category": category, "order": order,
            })

        canonical_rows = "\n".join(
            "|".join(
                [
                    g["rut"],
                    g["name"],
                    g["club"],
                    g["category"],
                    str(g["order"]),
                ]
            )
            for g in gymnasts_detail
        )
        import_id = hashlib.sha256(
            f"{championship}\0{date}\0{canonical_rows}".encode("utf-8")
        ).hexdigest()
        response = _retry_rpc(
            roster_stub,
            lambda s: s.ImportRoster(
                roster_pb2.ImportRosterRequest(
                    import_id=import_id,
                    name=championship,
                    date=date,
                    gymnasts=[
                        roster_pb2.ImportRosterGymnast(
                            gymnast_rut=g["rut"],
                            gymnast_name=g["name"],
                            club=g["club"],
                            category=g["category"],
                            order=g["order"],
                        )
                        for g in gymnasts_detail
                    ],
                ),
                timeout=20,
            ),
            "roster",
        )
        scoring_ready = False
        for _ in range(20):
            try:
                status = _retry_rpc(
                    scoring_stub,
                    lambda s: s.GetRosterImportStatus(
                        scoring_pb2.GetRosterImportStatusRequest(import_id=import_id),
                        timeout=2,
                    ),
                    "scoring",
                )
            except Exception as exc:
                log.warning("scoring readiness check failed: %s", exc)
                break
            if status.ready:
                scoring_ready = True
                break
            await asyncio.sleep(0.25)

        return {
            "ok": True,
            "inserted": response.imported,
            "total": len(gymnasts_detail),
            "replayed": response.replayed,
            "importId": import_id,
            "scoringReady": scoring_ready,
        }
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
