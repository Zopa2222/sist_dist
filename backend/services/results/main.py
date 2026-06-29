"""
Results Service - gRPC Server Bootstrap
Publicación/privatización de resultados, rankings y exportación de reportes.
Spec v2 §5.5 — 8 métodos gRPC.
"""
import logging
from concurrent import futures

import grpc
from grpc_health.v1 import health_pb2_grpc

from config import GRPC_PORT
from handler import ResultsServiceServicer, HealthServicer
from pb import results_pb2_grpc

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [%(request_id)s] %(name)s: %(message)s",
)
log = logging.getLogger("results-service")


def serve():
    """Start the gRPC server and block until termination."""
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    results_pb2_grpc.add_ResultsServiceServicer_to_server(
        ResultsServiceServicer(), server
    )
    health_pb2_grpc.add_HealthServicer_to_server(HealthServicer(), server)

    server.add_insecure_port(f"[::]:{GRPC_PORT}")
    server.start()

    log.info("Results gRPC server running on :%s", GRPC_PORT)

    try:
        server.wait_for_termination()
    except KeyboardInterrupt:
        server.stop(0)


if __name__ == "__main__":
    serve()