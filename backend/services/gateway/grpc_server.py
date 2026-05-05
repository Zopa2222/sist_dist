"""
gRPC server para GatewayService — infraestructura unicamente.
Segun especificacion v2, el API Gateway no debe tener proto propio.
Este servidor solo expone HealthCheck y GetStatus para monitoreo
de infraestructura Docker/K8s. No parte del dominio de negocio.
"""
import os
import sys
import logging
from concurrent import futures

import grpc

log = logging.getLogger("gateway.grpc_server")

_PB_DIR = os.path.join(os.path.dirname(__file__), "pb")
if _PB_DIR not in sys.path:
    sys.path.insert(0, _PB_DIR)

import gateway_pb2
import gateway_pb2_grpc
from grpc_clients import (
    roster_stub,
    scoring_stub,
    results_stub,
    user_stub,
    check_service_availability,
)

GRPC_PORT = os.getenv("GRPC_PORT", "50050")


class GatewayServicer(gateway_pb2_grpc.GatewayServiceServicer):

    def HealthCheck(self, request, context):
        return gateway_pb2.HealthCheckResponse(
            status="healthy",
            service="gateway",
        )

    def GetStatus(self, request, context):
        services = {}

        name, ok, msg = check_service_availability(roster_stub, "roster")
        services[f"{name}_service_available"] = ok

        name, ok, msg = check_service_availability(user_stub, "user")
        services[f"{name}_service_available"] = ok

        name, ok, msg = check_service_availability(scoring_stub, "scoring")
        services[f"{name}_service_available"] = ok

        name, ok, msg = check_service_availability(results_stub, "results")
        services[f"{name}_service_available"] = ok

        all_ok = all(
            services.get(f"{s}_service_available", False)
            for s in ["user", "roster", "scoring", "results"]
        )

        return gateway_pb2.GatewayStatusResponse(
            user_service_available=services["user_service_available"],
            roster_service_available=services["roster_service_available"],
            scoring_service_available=services["scoring_service_available"],
            results_service_available=services["results_service_available"],
            success=all_ok,
            message="all services available" if all_ok else "some services unavailable",
        )


def serve():
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    gateway_pb2_grpc.add_GatewayServiceServicer_to_server(GatewayServicer(), server)
    server.add_insecure_port(f"0.0.0.0:{GRPC_PORT}")
    server.start()
    log.info("Gateway gRPC server (infra monitoring only) running on :%s", GRPC_PORT)
    return server
