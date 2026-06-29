"""
Login endpoint — autenticacion de jueces y administradores.
Especificacion v2: retorna {ok, judgeRut, rol}.
"""
import logging
import grpc
import pybreaker
from fastapi import APIRouter, HTTPException, Query

from grpc_clients import _retry_rpc, user_stub, BulkheadFullError

log = logging.getLogger("gateway.routes.auth")
router = APIRouter()


@router.post("/login")
async def login(username: str = Query(...), password: str = Query(...)):
    import user_pb2

    try:
        resp = _retry_rpc(
            user_stub,
            lambda s: s.Login(
                user_pb2.LoginRequest(username=username, password=password),
                timeout=5,
            ),
            "user",
        )
        return {
            "ok": resp.status == "ok",
            "judgeRut": resp.rut,
            "rol": resp.brevet,
        }
    except BulkheadFullError:
        raise HTTPException(status_code=503, detail="User service overloaded, retry later")
    except pybreaker.CircuitBreakerError:
        raise HTTPException(status_code=503, detail="User service circuit open")
    except grpc.RpcError as e:
        log.error("login failed: %s", e)
        raise HTTPException(status_code=503, detail=f"User service error: {e.code()}")
