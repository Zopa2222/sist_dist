"""
Validaciones que el gateway debe realizar segun especificacion v2:
- Juez pertenece a la banca correcta (consulta roster-service).
- Gimnasta activa antes de enviar puntajes (consulta scoring-service).
"""
import logging
import grpc
import pybreaker

from grpc_clients import _retry_rpc, roster_stub, scoring_stub, BulkheadFullError

log = logging.getLogger("gateway.validators")


class BackendUnavailableError(Exception):
    def __init__(self, service: str, detail: str = ""):
        self.service = service
        self.detail = detail
        super().__init__(f"{service} no disponible: {detail}")


async def validate_judge_banca(
    judge_rut: str, championship_id: str, expected_banca: int | None = None
) -> dict:
    import roster_pb2

    try:
        resp = _retry_rpc(
            roster_stub,
            lambda s: s.GetJudgeRoleByRut(
                roster_pb2.GetJudgeRoleByRutRequest(
                    judge_rut=judge_rut,
                    championship_id=championship_id,
                ),
                timeout=5,
            ),
            "roster",
        )

        role = resp.rol
        banca = resp.banca

        if expected_banca is not None and banca != expected_banca:
            return {
                "valid": False,
                "role": role,
                "banca": banca,
                "error": f"Juez asignado a banca {banca}, intento enviar a banca {expected_banca}",
            }

        return {"valid": True, "role": role, "banca": banca, "error": None}

    except BulkheadFullError:
        raise BackendUnavailableError("roster-service", "bulkhead full")
    except pybreaker.CircuitBreakerError:
        raise BackendUnavailableError("roster-service", "circuit open")
    except grpc.RpcError as e:
        log.error("validate_judge_banca gRPC error: %s", e)
        raise BackendUnavailableError("roster-service", str(e.code()))


async def get_active_gymnast(
    championship: str, category: str, banca: int
) -> dict | None:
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

        if (
            resp
            and resp.gymnast_rut
            and resp.championship == championship
            and resp.category == category
        ):
            return {
                "gymnast_rut": resp.gymnast_rut,
                "championship": resp.championship,
                "category": resp.category,
                "banca": resp.banca,
            }
        return None

    except BulkheadFullError:
        log.warning("get_active_gymnast: scoring bulkhead full")
        return None
    except pybreaker.CircuitBreakerError:
        log.warning("get_active_gymnast: scoring circuit open")
        return None
    except grpc.RpcError as e:
        log.error("get_active_gymnast gRPC error: %s", e)
        return None
