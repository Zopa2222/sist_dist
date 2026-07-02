"""
Gymnast display endpoints — gestion de gimnasta en pantalla.
"""
import logging
import grpc
import pybreaker
from fastapi import APIRouter, HTTPException, Query

from grpc_clients import _retry_rpc, scoring_stub, roster_stub, BulkheadFullError

log = logging.getLogger("gateway.routes.display")
router = APIRouter()


@router.get("/display/gymnast")
async def get_gymnast_display(
    championship: str = Query(...), category: str = Query(...)
):
    import scoring_pb2
    import roster_pb2

    try:
        resp = _retry_rpc(
            scoring_stub,
            lambda s: s.GetGymnastDisplay(
                scoring_pb2.GetGymnastDisplayRequest(
                    championship=championship, category=category
                ),
                timeout=5,
            ),
            "scoring",
        )

        # Fetch name/club from roster since scoring no longer stores them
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
            "gymnast_rut": resp.gymnast_rut,
            "name": name,
            "club": club,
            "db": resp.db,
            "da": resp.da,
            "a": list(resp.a),
            "e": list(resp.e),
            "descuento": resp.desc,
            "total": resp.total,
        }
    except BulkheadFullError:
        raise HTTPException(status_code=503, detail="Service overloaded, retry later")
    except pybreaker.CircuitBreakerError:
        raise HTTPException(status_code=503, detail="Service circuit open")
    except grpc.RpcError as e:
        log.error("get_gymnast_display failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Service error: {e.code()}")


@router.post("/display/gymnast")
async def set_gymnast_display(
    championship: str = Query(...),
    category: str = Query(...),
    gymnast_rut: str = Query(...),
    banca: int = Query(default=0),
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
        return {"ok": resp.ok}
    except BulkheadFullError:
        raise HTTPException(status_code=503, detail="Service overloaded, retry later")
    except pybreaker.CircuitBreakerError:
        raise HTTPException(status_code=503, detail="Scoring service circuit open")
    except grpc.RpcError as e:
        log.error("set_gymnast_display failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e.code()}")
