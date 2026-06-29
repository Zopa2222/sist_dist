"""
Gateway health check endpoints.
"""
import logging
from fastapi import APIRouter

log = logging.getLogger("gateway.routes.health")
router = APIRouter()


@router.get("/")
async def root():
    return {"service": "gateway", "status": "running"}


@router.get("/health")
async def health():
    return {"status": "healthy"}


@router.get("/status")
async def get_status():
    from grpc_clients import (
        roster_stub,
        user_stub,
        scoring_stub,
        results_stub,
        check_service_availability,
    )
    import roster_pb2
    import user_pb2
    from circuit_breaker import circuit_state_summary

    services = {}

    def _roster_check(stub):
        stub.GetActiveChampionship(roster_pb2.GetActiveChampionshipRequest(), timeout=3)

    name, ok, msg = check_service_availability(roster_stub, "roster", _roster_check)
    services[f"{name}_service_available"] = ok
    services[f"{name}_service_message"] = msg

    def _user_check(stub):
        stub.ListUsers(user_pb2.ListUsersRequest(), timeout=3)

    name, ok, msg = check_service_availability(user_stub, "user", _user_check)
    services[f"{name}_service_available"] = ok
    services[f"{name}_service_message"] = msg

    name, ok, msg = check_service_availability(scoring_stub, "scoring")
    services[f"{name}_service_available"] = ok
    services[f"{name}_service_message"] = msg

    name, ok, msg = check_service_availability(results_stub, "results")
    services[f"{name}_service_available"] = ok
    services[f"{name}_service_message"] = msg

    all_ok = all(
        services.get(f"{s}_service_available", False)
        for s in ["user", "roster", "scoring", "results"]
    )
    services["success"] = all_ok
    services["message"] = (
        "all services available" if all_ok else "some services unavailable"
    )
    services["circuit_breakers"] = circuit_state_summary()
    return services
