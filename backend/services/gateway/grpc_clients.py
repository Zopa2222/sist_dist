"""
gRPC client stubs for connecting to backend services.
Centralizes channel creation, environment configuration, and retry logic.
"""
import os
import sys
import logging
import time
from collections import namedtuple

import grpc
import pybreaker

from circuit_breaker import get_guard, BulkheadFullError
from metrics import TrackedStub
from middleware import get_request_id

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

GRPC_KEEPALIVE_TIME_MS = int(os.getenv("GRPC_KEEPALIVE_TIME_MS", "30000"))
GRPC_KEEPALIVE_TIMEOUT_MS = int(os.getenv("GRPC_KEEPALIVE_TIMEOUT_MS", "10000"))
GRPC_KEEPALIVE_PERMIT_WITHOUT_CALLS = os.getenv("GRPC_KEEPALIVE_PERMIT_WITHOUT_CALLS", "1") == "1"


class _ClientCallDetails(
    namedtuple(
        "_ClientCallDetailsBase",
        ("method", "timeout", "metadata", "credentials", "wait_for_ready", "compression"),
    ),
    grpc.ClientCallDetails,
):
    pass


class _RequestIDInterceptor(grpc.UnaryUnaryClientInterceptor):
    def intercept_unary_unary(self, continuation, client_call_details, request):
        metadata = list(client_call_details.metadata or ())
        if not any(key.lower() == "x-request-id" for key, _ in metadata):
            metadata.append(("x-request-id", get_request_id()))

        details = _ClientCallDetails(
            client_call_details.method,
            client_call_details.timeout,
            metadata,
            client_call_details.credentials,
            getattr(client_call_details, "wait_for_ready", None),
            getattr(client_call_details, "compression", None),
        )
        return continuation(details, request)


def _create_channel(host, port):
    target = f"{host}:{port}"
    options = [
        ("grpc.keepalive_time_ms", GRPC_KEEPALIVE_TIME_MS),
        ("grpc.keepalive_timeout_ms", GRPC_KEEPALIVE_TIMEOUT_MS),
        ("grpc.keepalive_permit_without_calls", int(GRPC_KEEPALIVE_PERMIT_WITHOUT_CALLS)),
        ("grpc.http2.min_time_between_pings_ms", 10000),
        ("grpc.http2.max_pings_without_data", 0),
    ]
    channel = grpc.insecure_channel(target, options=options)
    return grpc.intercept_channel(channel, _RequestIDInterceptor())


def _retry_rpc(stub_fn, rpc_fn, service_name, max_retries=GRPC_MAX_RETRIES):
    """
    Execute an RPC with bulkhead + circuit breaker + retry.

    1. Bulkhead: acquires a concurrency slot. Fails fast if no slots available.
    2. Circuit breaker: fails fast if the circuit is OPEN.
    3. Retry: retries on transient gRPC errors with exponential backoff.

    Raises BulkheadFullError if all concurrent slots for this backend are in use.
    """
    guard = get_guard(service_name)

    # --- Bulkhead: acquire concurrency slot ---
    if not guard.try_acquire():
        log.warning(
            "%s: bulkhead full (%d/%d) — failing fast",
            service_name, guard.max_slots, guard.max_slots,
        )
        raise BulkheadFullError(service_name, guard.max_slots)

    try:
        for attempt in range(max_retries + 1):
            channel = None
            try:
                stub, channel = stub_fn()

                return guard.circuit.call(lambda: rpc_fn(stub))
            except pybreaker.CircuitBreakerError:
                log.warning("%s: circuit open — failing fast", service_name)
                raise
            except grpc.RpcError as e:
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
            finally:
                if channel is not None:
                    channel.close()
    finally:
        # --- Bulkhead: release concurrency slot ---
        guard.release()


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
