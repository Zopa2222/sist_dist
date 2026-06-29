"""
User management endpoints.
Especificacion v2: getAllUsers, uploadUserExcel.
"""
import logging
import io
import grpc
import pybreaker
from fastapi import APIRouter, HTTPException, Query, UploadFile, File

from grpc_clients import _retry_rpc, user_stub, roster_stub, BulkheadFullError

log = logging.getLogger("gateway.routes.users")
router = APIRouter()


@router.get("/users")
async def list_users():
    import user_pb2

    try:
        resp = _retry_rpc(
            user_stub,
            lambda s: s.ListUsers(user_pb2.ListUsersRequest(), timeout=5),
            "user",
        )
        return {
            "users": [
                {
                    "judgeRut": u.rut,
                    "judgeName": u.nombre,
                    "brevet": u.brevet,
                    "status": u.status,
                    "username": u.username,
                }
                for u in resp.users
            ]
        }
    except BulkheadFullError:
        raise HTTPException(status_code=503, detail="Service overloaded, retry later")
    except pybreaker.CircuitBreakerError:
        raise HTTPException(status_code=503, detail="User service circuit open")
    except grpc.RpcError as e:
        log.error("list_users failed: %s", e)
        raise HTTPException(status_code=503, detail=f"User service error: {e.code()}")


@router.post("/users/deactivate-all")
async def deactivate_all_users():
    import user_pb2

    try:
        resp = _retry_rpc(
            user_stub,
            lambda s: s.DeactivateAllUsers(
                user_pb2.DeactivateAllUsersRequest(),
                timeout=5,
            ),
            "user",
        )
        return {"ok": resp.success, "affected": resp.affected}
    except BulkheadFullError:
        raise HTTPException(status_code=503, detail="Service overloaded, retry later")
    except pybreaker.CircuitBreakerError:
        raise HTTPException(status_code=503, detail="User service circuit open")
    except grpc.RpcError as e:
        log.error("deactivate_all_users failed: %s", e)
        raise HTTPException(status_code=503, detail=f"User service error: {e.code()}")


@router.post("/upload/users")
async def upload_user_excel(
    championship_id: str = Query(...),
    file: UploadFile = File(...),
):
    import user_pb2
    import roster_pb2

    if not file.filename or not file.filename.endswith((".xlsx", ".xls")):
        raise HTTPException(status_code=400, detail="Debe subir un archivo Excel (.xlsx)")

    try:
        contents = await file.read()
        book = load_workbook(io.BytesIO(contents), data_only=True)
        sheet = book.active

        inserted = 0
        errors = []

        for row_idx, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
            if not row or not row[0]:
                continue

            try:
                rut = str(row[0]).strip()
                nombre = str(row[1]).strip() if len(row) > 1 else ""
                brevet = str(row[2]).strip() if len(row) > 2 else ""
                rol = str(row[3]).strip().lower() if len(row) > 3 else ""
                banca_str = str(row[4]).strip() if len(row) > 4 else "0"

                banca = int(banca_str) if banca_str.isdigit() else 0

                _retry_rpc(
                    user_stub,
                    lambda s: s.RegisterUser(
                        user_pb2.RegisterUserRequest(rut=rut, nombre=nombre, brevet=brevet),
                        timeout=5,
                    ),
                    "user",
                )

                _retry_rpc(
                    roster_stub,
                    lambda s: s.CreateJudge(
                        roster_pb2.CreateJudgeRequest(
                            rut=rut, rol=rol, banca=banca, championship_id=championship_id
                        ),
                        timeout=5,
                    ),
                    "roster",
                )

                inserted += 1
            except Exception as e:
                errors.append(f"fila {row_idx}: {e}")

        return {"ok": len(errors) == 0, "inserted": inserted, "errors": errors}
    except pybreaker.CircuitBreakerError as e:
        log.error("upload_user_excel circuit open: %s", e)
        raise HTTPException(status_code=503, detail=f"Service circuit open: {e}")
    except grpc.RpcError as e:
        log.error("upload_user_excel failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Service error: {e.code()}")
    except Exception as e:
        log.error("upload_user_excel failed: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


def load_workbook(data, data_only=True):
    from openpyxl import load_workbook as _load
    return _load(data, data_only=data_only)
