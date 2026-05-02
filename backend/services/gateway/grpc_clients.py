"""
gRPC client stubs for connecting to backend services.
Centralizes channel creation and environment configuration.
"""
import os
import sys
import logging

import grpc

log = logging.getLogger("gateway.grpc_clients")

_PB_DIR = os.path.join(os.path.dirname(__file__), "pb")
if _PB_DIR not in sys.path:
    sys.path.insert(0, _PB_DIR)

# ── Service addresses ──────────────────────────────────────────
USER_SERVICE_HOST = os.getenv("USER_SERVICE_HOST", "user-service")
USER_SERVICE_PORT = os.getenv("USER_SERVICE_PORT", "50055")

ROSTER_SERVICE_HOST = os.getenv("ROSTER_SERVICE_HOST", "roster-service")
ROSTER_SERVICE_PORT = os.getenv("ROSTER_SERVICE_PORT", "8002")

SCORING_SERVICE_HOST = os.getenv("SCORING_SERVICE_HOST", "scoring-service")
SCORING_SERVICE_PORT = os.getenv("SCORING_SERVICE_PORT", "8003")

RESULTS_SERVICE_HOST = os.getenv("RESULTS_SERVICE_HOST", "results-service")
RESULTS_SERVICE_PORT = os.getenv("RESULTS_SERVICE_PORT", "50054")

GRPC_TIMEOUT = float(os.getenv("GRPC_TIMEOUT", "5.0"))


def _create_channel(host, port):
    """Create an insecure gRPC channel with a short timeout."""
    target = f"{host}:{port}"
    return grpc.insecure_channel(target)


# ── User Service ───────────────────────────────────────────────

def user_stub():
    """Return a UserServiceStub and its channel."""
    import user_pb2_grpc

    channel = _create_channel(USER_SERVICE_HOST, USER_SERVICE_PORT)
    return user_pb2_grpc.UserServiceStub(channel), channel


# ── Roster Service ─────────────────────────────────────────────

def roster_stub():
    """Return a RosterServiceStub and its channel."""
    import roster_pb2_grpc

    channel = _create_channel(ROSTER_SERVICE_HOST, ROSTER_SERVICE_PORT)
    return roster_pb2_grpc.RosterServiceStub(channel), channel


# ── Scoring Service ────────────────────────────────────────────

def scoring_stub():
    """Return a ScoringServiceStub and its channel."""
    import scoring_pb2_grpc

    channel = _create_channel(SCORING_SERVICE_HOST, SCORING_SERVICE_PORT)
    return scoring_pb2_grpc.ScoringServiceStub(channel), channel


# ── Results Service ────────────────────────────────────────────

def results_stub():
    """Return a ResultsServiceStub and its channel."""
    import results_pb2_grpc

    channel = _create_channel(RESULTS_SERVICE_HOST, RESULTS_SERVICE_PORT)
    return results_pb2_grpc.ResultsServiceStub(channel), channel


# ── Helpers ────────────────────────────────────────────────────

def check_service_availability(stub_fn, service_name, rpc_call_fn=None):
    """
    Check if a service is actually reachable by creating a channel and
    attempting a real gRPC call. Returns (name, available: bool, message: str).
    """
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
            return (service_name, False, f"gRPC error: {code} - {e.details() if hasattr(e, 'details') else str(e)}")
    except Exception as e:
        return (service_name, False, str(e))
