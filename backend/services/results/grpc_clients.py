"""
Results Service — gRPC Client Helpers
Stubs for scoring-service and roster-service with retry and timeout.
"""
import os
import time
import logging

import grpc

from pb import scoring_pb2, scoring_pb2_grpc
from pb import roster_pb2, roster_pb2_grpc
from config import (
    SCORING_HOST, SCORING_PORT,
    ROSTER_HOST, ROSTER_PORT,
    GRPC_TIMEOUT, MAX_RETRIES, BACKOFF_BASE,
    RESULTS_PROJECTION_READS_ENABLED,
)

log = logging.getLogger("results-service.clients")

# ── Retryable status codes ───────────────────────────────────
_RETRYABLE_CODES = {
    grpc.StatusCode.UNAVAILABLE,
    grpc.StatusCode.DEADLINE_EXCEEDED,
    grpc.StatusCode.RESOURCE_EXHAUSTED,
}


def _channel_options():
    """Keepalive options shared by all stubs."""
    return [
        ("grpc.keepalive_time_ms", int(os.getenv("GRPC_KEEPALIVE_TIME_MS", "30000"))),
        ("grpc.keepalive_timeout_ms", int(os.getenv("GRPC_KEEPALIVE_TIMEOUT_MS", "10000"))),
        ("grpc.keepalive_permit_without_calls", 1),
        ("grpc.http2.min_time_between_pings_ms", 10000),
        ("grpc.http2.max_pings_without_data", 0),
    ]


# ═══════════════════════════════════════════════════════════════
#  Retry helper
# ═══════════════════════════════════════════════════════════════

def retry_grpc_call(fn, max_retries=MAX_RETRIES, backoff_base=BACKOFF_BASE):
    """
    Execute *fn* with automatic retry on transient gRPC errors.

    Uses exponential back-off: sleep = backoff_base * 2^attempt.
    Returns the result of *fn* on success.
    Raises the last grpc.RpcError after all retries are exhausted.
    """
    last_error = None
    for attempt in range(max_retries):
        try:
            return fn()
        except grpc.RpcError as e:
            last_error = e
            code = e.code() if hasattr(e, "code") else None
            if code not in _RETRYABLE_CODES:
                raise  # non-retryable → propagate immediately

            wait = backoff_base * (2 ** attempt)
            log.warning(
                "gRPC call failed (attempt %d/%d, code=%s). "
                "Retrying in %.1fs …",
                attempt + 1, max_retries, code, wait,
            )
            time.sleep(wait)

    # all retries exhausted
    raise last_error  # type: ignore[misc]


# ═══════════════════════════════════════════════════════════════
#  Stub factories
# ═══════════════════════════════════════════════════════════════

def scoring_stub():
    """Create a fresh ScoringService stub + channel."""
    channel = grpc.insecure_channel(
        f"{SCORING_HOST}:{SCORING_PORT}", options=_channel_options()
    )
    return scoring_pb2_grpc.ScoringServiceStub(channel), channel


def roster_stub():
    """Create a fresh RosterService stub + channel."""
    channel = grpc.insecure_channel(
        f"{ROSTER_HOST}:{ROSTER_PORT}", options=_channel_options()
    )
    return roster_pb2_grpc.RosterServiceStub(channel), channel


# ═══════════════════════════════════════════════════════════════
#  High-level data fetchers (with retry + timeout)
# ═══════════════════════════════════════════════════════════════

def fetch_gymnast_map(championship, category):
    """
    Fetch gymnasts from roster-service for a given championship/category.
    Returns {rut: GymnastInfo} dict.
    Falls back to empty dict on failure so callers can degrade gracefully.
    """
    if RESULTS_PROJECTION_READS_ENABLED:
        try:
            from projection import fetch_gymnast_map as projection_fetch
            return projection_fetch(championship, category)
        except Exception as exc:
            log.warning("projection gymnast lookup failed, using gRPC fallback: %s", exc)
    try:
        stub, ch = roster_stub()

        def _call():
            return stub.GetGymnastsByCategory(
                roster_pb2.GetGymnastsByCategoryRequest(
                    championship_id=championship,
                    category=category,
                ),
                timeout=GRPC_TIMEOUT,
            )

        resp = retry_grpc_call(_call)
        ch.close()
        return {g.gymnast_rut: g for g in resp.gymnasts}
    except grpc.RpcError as e:
        log.error("fetch_gymnast_map failed after retries: %s", e)
        return {}  # graceful fallback


def fetch_categories(championship):
    """
    Fetch all category names for a championship from roster-service.
    Returns list[str]. Empty list on failure.
    """
    if RESULTS_PROJECTION_READS_ENABLED:
        try:
            from projection import fetch_categories as projection_fetch
            return projection_fetch(championship)
        except Exception as exc:
            log.warning("projection category lookup failed, using gRPC fallback: %s", exc)
    try:
        stub, ch = roster_stub()

        def _call():
            return stub.GetCategoriesByChampionship(
                roster_pb2.GetCategoriesByChampionshipRequest(
                    championship_id=championship,
                ),
                timeout=GRPC_TIMEOUT,
            )

        resp = retry_grpc_call(_call)
        ch.close()
        return list(resp.categories)
    except grpc.RpcError as e:
        log.error("fetch_categories failed after retries: %s", e)
        return []


def fetch_final_results(championship, category):
    """
    Fetch all scores for a championship/category from scoring-service.
    Returns the GetFinalResultsResponse. None on failure.
    """
    if RESULTS_PROJECTION_READS_ENABLED:
        try:
            from projection import fetch_final_results as projection_fetch
            return projection_fetch(championship, category)
        except Exception as exc:
            log.warning("projection score lookup failed, using gRPC fallback: %s", exc)
    try:
        stub, ch = scoring_stub()

        def _call():
            return stub.GetFinalResults(
                scoring_pb2.GetFinalResultsRequest(
                    championship=championship,
                    category=category,
                ),
                timeout=GRPC_TIMEOUT,
            )

        resp = retry_grpc_call(_call)
        ch.close()
        return resp
    except grpc.RpcError as e:
        log.error("fetch_final_results failed after retries: %s", e)
        return None


def fetch_public_results(championship, category):
    """
    Fetch public scores for a championship/category from scoring-service.
    Returns the GetPublicResultsResponse. None on failure.
    """
    if RESULTS_PROJECTION_READS_ENABLED:
        try:
            from projection import fetch_public_results as projection_fetch
            return projection_fetch(championship, category)
        except Exception as exc:
            log.warning("projection public lookup failed, using gRPC fallback: %s", exc)
    try:
        stub, ch = scoring_stub()

        def _call():
            return stub.GetPublicResults(
                scoring_pb2.GetPublicResultsRequest(
                    championship=championship,
                    category=category,
                ),
                timeout=GRPC_TIMEOUT,
            )

        resp = retry_grpc_call(_call)
        ch.close()
        return resp
    except grpc.RpcError as e:
        log.error("fetch_public_results failed after retries: %s", e)
        return None


def set_public_gymnast(championship, category, gymnast_rut):
    """Mark a gymnast as public via scoring-service."""
    stub, ch = scoring_stub()

    def _call():
        return stub.SetPublicGymnast(
            scoring_pb2.SetPublicGymnastRequest(
                championship=championship,
                category=category,
                gymnast_rut=gymnast_rut,
            ),
            timeout=GRPC_TIMEOUT,
        )

    try:
        resp = retry_grpc_call(_call)
        ch.close()
        return resp
    except grpc.RpcError:
        ch.close()
        raise


def set_private_gymnast(championship, category, gymnast_rut):
    """Mark a gymnast as private via scoring-service."""
    stub, ch = scoring_stub()

    def _call():
        return stub.SetPrivateGymnast(
            scoring_pb2.SetPrivateGymnastRequest(
                championship=championship,
                category=category,
                gymnast_rut=gymnast_rut,
            ),
            timeout=GRPC_TIMEOUT,
        )

    try:
        resp = retry_grpc_call(_call)
        ch.close()
        return resp
    except grpc.RpcError:
        ch.close()
        raise


def set_public_all_gymnasts(championship):
    """Mark all gymnasts as public for a championship via scoring-service."""
    stub, ch = scoring_stub()

    def _call():
        return stub.SetPublicAllGymnasts(
            scoring_pb2.SetPublicAllGymnastsRequest(
                championship=championship,
            ),
            timeout=GRPC_TIMEOUT,
        )

    try:
        resp = retry_grpc_call(_call)
        ch.close()
        return resp
    except grpc.RpcError:
        ch.close()
        raise
