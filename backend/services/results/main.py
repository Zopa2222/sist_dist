"""
Results Service - gRPC Server Bootstrap
Publicación/privatización de resultados, rankings y exportación de reportes.
Spec v2 §5.5 — 8 métodos gRPC.
"""
import logging
from concurrent import futures

import grpc
from pymongo import MongoClient

from config import GRPC_PORT, DB_HOST, DB_PORT, DB_NAME
from handler import ResultsServiceServicer
from pb import results_pb2_grpc

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("results-service")


def serve():
    """Start the gRPC server and block until termination."""
    # Initialize MongoDB connection
    mongo_client = MongoClient(host=DB_HOST, port=DB_PORT)
    db = mongo_client[DB_NAME]

    # Verify connection
    mongo_client.admin.command("ping")
    log.info("MongoDB connected: %s:%s/%s", DB_HOST, DB_PORT, DB_NAME)

    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    results_pb2_grpc.add_ResultsServiceServicer_to_server(
        ResultsServiceServicer(), server
    )

    server.add_insecure_port(f"[::]:{GRPC_PORT}")
    server.start()

    log.info("Results gRPC server running on :%s", GRPC_PORT)

    try:
        server.wait_for_termination()
    finally:
        mongo_client.close()
        log.info("MongoDB connection closed")


if __name__ == "__main__":
    serve()