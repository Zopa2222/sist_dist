"""
gRPC client stubs for connecting to backend services.
Centralizes channel creation, environment configuration, and retry logic.
"""
import os
import sys
import logging
import time

import grpc
from metrics import TrackedStub

log = logging.getLogger("gateway.grpc_clients")

_PB_DIR = os.path.join(os.path.dirname(__file__), "pb")
if _PB_DIR not in sys.path:
    sys.path.insert(0, _PB_DIR)

USER_SERVICE_HOST = os.getenv("USER_SERVICE_HOST", "user-service")
USER_SERVICE_PORT = os.getenv("USER_SERVICE_PORT", "50055")

ROSTER_SERVICE_HOST = os.getenv("ROSTER_SERVICE_HOST", "roster-service")
ROSTER_SERVICE_PORT = os.getenv("ROSTER_SERVICE_PORT", "8002")

SCORING_SERVICE_HOST = os.getenv("SCORING_SERVICE_HOST", "scoring-service")
SCORING_SERVICE_PORT = os.getenv("SCORING_SERVICE_PORT", "8003")

RESULTS_SERVICE_HOST = os.getenv("RESULTS_SERVICE_HOST", "results-service")
RESULTS_SERVICE_PORT = os.getenv("RESULTS_SERVICE_PORT", "50054")

GRPC_TIMEOUT = float(os.getenv("GRPC_TIMEOUT", "5.0"))
GRPC_MAX_RETRIES = int(os.getenv("GRPC_MAX_RETRIES", "2"))


def _create_channel(host, port):
    target = f"{host}:{port}"
    return grpc.insecure_channel(target)


def _retry_rpc(stub_fn, rpc_fn, service_name, max_retries=GRPC_MAX_RETRIES):
    for attempt in range(max_retries + 1):
        try:
            stub, channel = stub_fn()
            result = rpc_fn(stub)
            channel.close()
            return result
        except grpc.RpcError as e:
            if hasattr(e, "channel") and hasattr(e.channel, "close"):
                try:
                    e.channel.close()
                except Exception:
                    pass

            code = e.code() if hasattr(e, "code") else grpc.StatusCode.UNKNOWN
            is_retryable = code in (
                grpc.StatusCode.UNAVAILABLE,
                grpc.StatusCode.DEADLINE_EXCEEDED,
            )

            if attempt < max_retries and is_retryable:
                delay = 0.5 * (2**attempt)
                log.warning(
                    "%s: retry %d/%d after %.1fs (code=%s)",
                    service_name, attempt + 1, max_retries, delay, code,
                )
                time.sleep(delay)
                continue
            raise
        except Exception:
            if attempt < max_retries:
                delay = 0.5 * (2**attempt)
                log.warning(
                    "%s: retry %d/%d after %.1fs (connection error)",
                    service_name, attempt + 1, max_retries, delay,
                )
                time.sleep(delay)
                continue
            raise


def user_stub():
    import user_pb2_grpc
    channel = _create_channel(USER_SERVICE_HOST, USER_SERVICE_PORT)
    return TrackedStub(user_pb2_grpc.UserServiceStub(channel), "user-service"), channel


def roster_stub():
    import roster_pb2_grpc
    channel = _create_channel(ROSTER_SERVICE_HOST, ROSTER_SERVICE_PORT)
    return TrackedStub(roster_pb2_grpc.RosterServiceStub(channel), "roster-service"), channel


def scoring_stub():
    import scoring_pb2_grpc
    channel = _create_channel(SCORING_SERVICE_HOST, SCORING_SERVICE_PORT)
    return TrackedStub(scoring_pb2_grpc.ScoringServiceStub(channel), "scoring-service"), channel


def results_stub():
    import results_pb2_grpc
    channel = _create_channel(RESULTS_SERVICE_HOST, RESULTS_SERVICE_PORT)
    return TrackedStub(results_pb2_grpc.ResultsServiceStub(channel), "results-service"), channel


def check_service_availability(stub_fn, service_name, rpc_call_fn=None):
    try:
        stub, channel = stub_fn()
        try:
            if rpc_call_fn is not None:
                rpc_call_fn(stub)
            channel.close()
            return (service_name, True, "available")
        except grpc.RpcError as e:
            channel.close()
            code = e.code() if hasattr(e, "code") else "UNKNOWN"
            return (
                service_name,
                False,
                f"gRPC error: {code} - {e.details() if hasattr(e, 'details') else str(e)}",
            )
    except Exception as e:
        return (service_name, False, str(e))
