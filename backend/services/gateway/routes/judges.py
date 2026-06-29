"""
Judge management endpoints.
Especificacion v2: getJudgeDashboard.
"""
import logging
import grpc
import pybreaker
from fastapi import APIRouter, HTTPException, Query

from grpc_clients import _retry_rpc, roster_stub, BulkheadFullError
from validators import get_active_gymnast as _get_active

log = logging.getLogger("gateway.routes.judges")
router = APIRouter()


@router.get("/judges/role")
async def get_judge_role(
    judge_rut: str = Query(...), championship_id: str = Query(...)
):
    import roster_pb2

    try:
        resp = _retry_rpc(
            roster_stub,
            lambda s: s.GetJudgeRoleByRut(
                roster_pb2.GetJudgeRoleByRutRequest(
                    judge_rut=judge_rut, championship_id=championship_id
                ),
                timeout=5,
            ),
            "roster",
        )
        return {"role": resp.rol, "banca": resp.banca}
    except BulkheadFullError:
        raise HTTPException(status_code=503, detail="Roster service overloaded, retry later")
    except pybreaker.CircuitBreakerError:
        raise HTTPException(status_code=503, detail="Roster service circuit open")
    except grpc.RpcError as e:
        log.error("get_judge_role failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Roster service error: {e.code()}")


@router.get("/judges")
async def list_judges(championship_id: str = Query(...)):
    import roster_pb2

    try:
        resp = _retry_rpc(
            roster_stub,
            lambda s: s.GetJudgesByChampionship(
                roster_pb2.GetJudgesByChampionshipRequest(
                    championship_id=championship_id
                ),
                timeout=5,
            ),
            "roster",
        )
        return {
            "judges": [
                {"rut": j.rut, "rol": j.rol, "banca": j.banca} for j in resp.judges
            ]
        }
    except BulkheadFullError:
        raise HTTPException(status_code=503, detail="Roster service overloaded, retry later")
    except pybreaker.CircuitBreakerError:
        raise HTTPException(status_code=503, detail="Roster service circuit open")
    except grpc.RpcError as e:
        log.error("list_judges failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Roster service error: {e.code()}")


@router.get("/judge/dashboard")
async def get_judge_dashboard(
    judge_rut: str = Query(...), championship_id: str = Query(...)
):
    import roster_pb2

    try:
        role_resp = _retry_rpc(
            roster_stub,
            lambda s: s.GetJudgeRoleByRut(
                roster_pb2.GetJudgeRoleByRutRequest(
                    judge_rut=judge_rut, championship_id=championship_id
                ),
                timeout=5,
            ),
            "roster",
        )

        role = role_resp.rol
        banca = role_resp.banca

        active = None
        name = ""
        club = ""
        category = ""

        try:
            cats_resp = _retry_rpc(
                roster_stub,
                lambda s: s.GetCategoriesByChampionship(
                    roster_pb2.GetCategoriesByChampionshipRequest(
                        championship_id=championship_id
                    ),
                    timeout=5,
                ),
                "roster",
            )

            for cat in cats_resp.categories:
                active = await _get_active(championship_id, cat)
                if active and active.get("gymnast_rut"):
                    category = cat
                    gymnast_rut = active["gymnast_rut"]

                    gym_resp = _retry_rpc(
                        roster_stub,
                        lambda s: s.GetGymnastsByCategory(
                            roster_pb2.GetGymnastsByCategoryRequest(
                                championship_id=championship_id, category=cat
                            ),
                            timeout=5,
                        ),
                        "roster",
                    )

                    for g in gym_resp.gymnasts:
                        if g.gymnast_rut == gymnast_rut:
                            name = g.gymnast_name
                            club = g.club
                            break
                    break
        except Exception:
            pass

        return {
            "banca": banca,
            "rol": role,
            "category": category,
            "activeGymnast": {
                "name": name,
                "club": club,
            } if active else None,
        }
    except BulkheadFullError:
        raise HTTPException(status_code=503, detail="Roster service overloaded, retry later")
    except pybreaker.CircuitBreakerError:
        raise HTTPException(status_code=503, detail="Roster service circuit open")
    except grpc.RpcError as e:
        log.error("get_judge_dashboard failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Roster service error: {e.code()}")
