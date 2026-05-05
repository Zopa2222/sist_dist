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
    from grpc_clients import scoring_stub

    try:
        stub, channel = scoring_stub()
        resp = stub.GetGymnastDisplay(
            scoring_pb2.GetGymnastDisplayRequest(
                championship=championship, category=category
            ),
            timeout=5,
        )
        channel.close()
        return {
            "gymnast_rut": resp.gymnast_rut,
            "name": resp.name,
            "club": resp.club,
            "db": resp.db,
            "da": resp.da,
            "a": list(resp.a),
            "e": list(resp.e),
            "descuento": resp.descuento,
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
