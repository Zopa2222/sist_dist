"""
Results Service - gRPC Server Bootstrap
Publicación/privatización de resultados, rankings y exportación de reportes.
Spec v2 §5.5 — 8 métodos gRPC.
"""
import logging
import threading
from concurrent import futures

import grpc
from grpc_health.v1 import health_pb2_grpc
from prometheus_client import start_http_server

from config import GRPC_PORT, KAFKA_ENABLED
from handler import HealthServicer, ResultsServiceServicer
from metrics import MetricsInterceptor
from pb import results_pb2_grpc

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [%(request_id)s] %(name)s: %(message)s",
)
log = logging.getLogger("results-service")

# Observabilidad: tracing distribuido + logging estructurado con trace_id.
from tracing import init_tracing, setup_logging

setup_logging()
init_tracing(instrument_grpc_server=True)


def serve():
    """Start the gRPC server and block until termination."""
    threading.Thread(target=start_http_server, args=(9104,), daemon=True).start()
    log.info("Metrics HTTP server on :9104")

    projection_consumer = None
    projection_thread = None
    if KAFKA_ENABLED:
        from messaging.consumer import ProjectionConsumer
        from projection import ensure_indexes

        ensure_indexes()
        projection_consumer = ProjectionConsumer()
        projection_thread = threading.Thread(
            target=projection_consumer.run,
            name="results-kafka-projector",
            daemon=True,
        )
        projection_thread.start()

    server = grpc.server(
        futures.ThreadPoolExecutor(max_workers=10),
        interceptors=[MetricsInterceptor()],
    )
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
    finally:
        if projection_consumer is not None:
            projection_consumer.stop()
        if projection_thread is not None:
            projection_thread.join(timeout=5)


if __name__ == "__main__":
    serve()
