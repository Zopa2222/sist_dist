"""
Quick integration test: start gRPC server + test client.
"""
import sys
import os
import time
import threading

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "pb"))

os.environ["DB_HOST"] = "localhost"
os.environ["DB_PORT"] = "27017"
os.environ["DB_NAME"] = "test_db"
os.environ["GRPC_PORT"] = "50053"

from grpc_server import serve as serve_grpc

server = serve_grpc()
print("gRPC server started on :50053")

import grpc
import gateway_pb2
import gateway_pb2_grpc

channel = grpc.insecure_channel("127.0.0.1:50053")
stub = gateway_pb2_grpc.GatewayServiceStub(channel)

print("=== HealthCheck ===")
resp = stub.HealthCheck(gateway_pb2.HealthCheckRequest(), timeout=3)
assert resp.status == "healthy", f"Expected healthy, got {resp.status}"
assert resp.service == "gateway", f"Expected gateway, got {resp.service}"
print(f"  OK: status={resp.status} service={resp.service}")

print("=== GetStatus ===")
resp = stub.GetStatus(gateway_pb2.GatewayStatusRequest(), timeout=5)
print(f"  user={resp.user_service_available}")
print(f"  roster={resp.roster_service_available}")
print(f"  scoring={resp.scoring_service_available}")
print(f"  results={resp.results_service_available}")
print(f"  success={resp.success}")

channel.close()
server.stop(grace=1)
print("ALL TESTS PASSED")
