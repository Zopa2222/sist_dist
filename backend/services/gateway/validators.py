"""
Validaciones que el gateway debe realizar segun especificacion v2:
- Juez pertenece a la banca correcta (consulta roster-service).
- Gimnasta activa antes de enviar puntajes (consulta scoring-service).
"""
import logging

log = logging.getLogger("gateway.validators")


class BackendUnavailableError(Exception):
    def __init__(self, service: str, detail: str = ""):
        self.service = service
        self.detail = detail
        super().__init__(f"{service} no disponible: {detail}")


async def validate_judge_banca(
    judge_rut: str, championship_id: str, expected_banca: int | None = None
) -> dict:
    import grpc
    import roster_pb2
    from grpc_clients import roster_stub

    try:
        stub, channel = roster_stub()
        resp = stub.GetJudgeRoleByRut(
            roster_pb2.GetJudgeRoleByRutRequest(
                judge_rut=judge_rut,
                championship_id=championship_id,
            ),
            timeout=5,
        )
        channel.close()

        role = resp.role
        banca = resp.banca

        if expected_banca is not None and banca != expected_banca:
            return {
                "valid": False,
                "role": role,
                "banca": banca,
                "error": f"Juez asignado a banca {banca}, intento enviar a banca {expected_banca}",
            }

        return {"valid": True, "role": role, "banca": banca, "error": None}

    except grpc.RpcError as e:
        log.error("validate_judge_banca gRPC error: %s", e)
        raise BackendUnavailableError("roster-service", str(e))
    except Exception as e:
        log.error("validate_judge_banca connection error: %s", e)
        raise BackendUnavailableError("roster-service", str(e))


async def get_active_gymnast(championship: str, category: str) -> dict | None:
    import grpc
    import scoring_pb2
    from grpc_clients import scoring_stub

    try:
        stub, channel = scoring_stub()
        resp = stub.GetGymnastDisplay(
            scoring_pb2.GetGymnastDisplayRequest(
                championship=championship,
                category=category,
            ),
            timeout=5,
        )
        channel.close()

        if resp and resp.gymnast_rut:
            return {
                "gymnast_rut": resp.gymnast_rut,
                "db": resp.db,
                "da": resp.da,
                "a": list(resp.a),
                "e": list(resp.e),
                "descuento": resp.descuento,
                "total": resp.total,
            }
        return None

    except grpc.RpcError as e:
        log.error("get_active_gymnast gRPC error: %s", e)
        return None
    except Exception as e:
        log.error("get_active_gymnast connection error: %s", e)
        return None
