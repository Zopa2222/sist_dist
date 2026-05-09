"""
Gymnast display endpoints — gestion de gimnasta en pantalla.
"""
import logging
import grpc
from fastapi import APIRouter, HTTPException, Query

log = logging.getLogger("gateway.routes.display")
router = APIRouter()


@router.get("/display/gymnast")
async def get_gymnast_display(
    championship: str = Query(...), category: str = Query(...)
):
    import scoring_pb2
    import roster_pb2
    from grpc_clients import scoring_stub, roster_stub

    try:
        stub_s, ch_s = scoring_stub()
        resp = stub_s.GetGymnastDisplay(
            scoring_pb2.GetGymnastDisplayRequest(
                championship=championship, category=category
            ),
            timeout=5,
        )
        ch_s.close()

        # Fetch name/club from roster since scoring no longer stores them
        name = ""
        club = ""
        if resp.gymnast_rut:
            try:
                stub_r, ch_r = roster_stub()
                gym_resp = stub_r.GetGymnastsByCategory(
                    roster_pb2.GetGymnastsByCategoryRequest(
                        championship_id=championship, category=category
                    ),
                    timeout=5,
                )
                ch_r.close()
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
    except grpc.RpcError as e:
        log.error("get_gymnast_display failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")
    except Exception as e:
        log.error("get_gymnast_display failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")


@router.post("/display/gymnast")
async def set_gymnast_display(
    championship: str = Query(...),
    category: str = Query(...),
    gymnast_rut: str = Query(...),
):
    import scoring_pb2
    from grpc_clients import scoring_stub

    try:
        stub, channel = scoring_stub()
        resp = stub.SetGymnastDisplay(
            scoring_pb2.SetGymnastDisplayRequest(
                championship=championship,
                category=category,
                gymnast_rut=gymnast_rut,
            ),
            timeout=5,
        )
        channel.close()
        return {"ok": resp.ok}
    except grpc.RpcError as e:
        log.error("set_gymnast_display failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")
    except Exception as e:
        log.error("set_gymnast_display failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")
