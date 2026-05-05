"""
Login endpoint — autenticacion de jueces y administradores.
Especificacion v2: retorna {ok, judgeRut, rol}.
"""
import logging
import grpc
from fastapi import APIRouter, HTTPException, Query

log = logging.getLogger("gateway.routes.auth")
router = APIRouter()


@router.post("/login")
async def login(username: str = Query(...), password: str = Query(...)):
    import user_pb2
    from grpc_clients import user_stub

    try:
        stub, channel = user_stub()
        resp = stub.Login(
            user_pb2.LoginRequest(username=username, password=password),
            timeout=5,
        )
        channel.close()

        return {
            "ok": resp.status == "ok",
            "judgeRut": resp.rut,
            "rol": resp.brevet,
        }
    except grpc.RpcError as e:
        log.error("login failed: %s", e)
        raise HTTPException(status_code=503, detail=f"User service error: {e}")
    except Exception as e:
        log.error("login failed (connection): %s", e)
        raise HTTPException(
            status_code=503,
            detail="User service unavailable",
        )
