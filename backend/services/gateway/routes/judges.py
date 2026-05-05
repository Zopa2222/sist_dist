"""
Judge management endpoints.
Especificacion v2: getJudgeDashboard.
"""
import logging
import grpc
from fastapi import APIRouter, HTTPException, Query

log = logging.getLogger("gateway.routes.judges")
router = APIRouter()


@router.get("/judges/role")
async def get_judge_role(
    judge_rut: str = Query(...), championship_id: str = Query(...)
):
    import roster_pb2
    from grpc_clients import roster_stub

    try:
        stub, channel = roster_stub()
        resp = stub.GetJudgeRoleByRut(
            roster_pb2.GetJudgeRoleByRutRequest(
                judge_rut=judge_rut, championship_id=championship_id
            ),
            timeout=5,
        )
        channel.close()
        return {"role": resp.role, "banca": resp.banca}
    except grpc.RpcError as e:
        log.error("get_judge_role failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Roster service error: {e}")
    except Exception as e:
        log.error("get_judge_role failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Roster service error: {e}")


@router.get("/judges")
async def list_judges(championship_id: str = Query(...)):
    import roster_pb2
    from grpc_clients import roster_stub

    try:
        stub, channel = roster_stub()
        resp = stub.GetJudgesByChampionship(
            roster_pb2.GetJudgesByChampionshipRequest(
                championship_id=championship_id
            ),
            timeout=5,
        )
        channel.close()
        return {
            "judges": [
                {"rut": j.rut, "name": j.name, "rol": j.role, "banca": j.banca} for j in resp.judges
            ]
        }
    except grpc.RpcError as e:
        log.error("list_judges failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Roster service error: {e}")
    except Exception as e:
        log.error("list_judges failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Roster service error: {e}")


@router.get("/judge/dashboard")
async def get_judge_dashboard(
    judge_rut: str = Query(...), championship_id: str = Query(...)
):
    import roster_pb2
    from grpc_clients import roster_stub
    from validators import get_active_gymnast as _get_active

    try:
        stub, channel = roster_stub()
        role_resp = stub.GetJudgeRoleByRut(
            roster_pb2.GetJudgeRoleByRutRequest(
                judge_rut=judge_rut, championship_id=championship_id
            ),
            timeout=5,
        )
        channel.close()

        role = role_resp.role
        banca = role_resp.banca

        active = None
        name = ""
        club = ""
        category = ""

        try:
            stub2, ch2 = roster_stub()
            cats_resp = stub2.GetCategoriesByChampionship(
                roster_pb2.GetCategoriesByChampionshipRequest(
                    championship_id=championship_id
                ),
                timeout=5,
            )
            ch2.close()

            for cat in cats_resp.categories:
                active = await _get_active(championship_id, cat)
                if active and active.get("gymnast_rut"):
                    category = cat
                    gymnast_rut = active["gymnast_rut"]

                    stub3, ch3 = roster_stub()
                    gym_resp = stub3.GetGymnastsByCategory(
                        roster_pb2.GetGymnastsByCategoryRequest(
                            championship_id=championship_id, category=cat
                        ),
                        timeout=5,
                    )
                    ch3.close()

                    for g in gym_resp.gymnasts:
                        if g.gymnast_rut == gymnast_rut:
                            name = g.name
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
    except grpc.RpcError as e:
        log.error("get_judge_dashboard failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Roster service error: {e}")
    except Exception as e:
        log.error("get_judge_dashboard failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Roster service error: {e}")
