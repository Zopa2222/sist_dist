"""
Circuit breaker + Bulkhead wrapper for each backend service.

Circuit breaker: prevents calling a dead backend repeatedly.
Bulkhead: limits concurrent in-flight requests to each backend so a slow
service doesn't exhaust all gateway threads (cascading failure).

Configuration via environment:
  CB_FAIL_MAX              — consecutive failures before opening (default: 5)
  CB_TIMEOUT               — seconds the circuit stays open (default: 30)
  BULKHEAD_MAX_CONCURRENT  — max concurrent requests per backend (default: 10)
"""
import os
import threading
import pybreaker

CB_FAIL_MAX = int(os.getenv("CB_FAIL_MAX", "5"))
CB_TIMEOUT = int(os.getenv("CB_TIMEOUT", "30"))
BULKHEAD_MAX_CONCURRENT = int(os.getenv("BULKHEAD_MAX_CONCURRENT", "10"))


class BulkheadFullError(Exception):
    """Raised when the bulkhead semaphore for a backend is exhausted."""

    def __init__(self, service_name: str, max_concurrent: int):
        self.service_name = service_name
        self.max_concurrent = max_concurrent
        super().__init__(
            f"Bulkhead full for {service_name}: "
            f"all {max_concurrent} slots are in use"
        )


class _BackendGuard:
    """Holds the circuit breaker and bulkhead semaphore for one backend."""

    def __init__(self, name: str):
        self.circuit = pybreaker.CircuitBreaker(
            fail_max=CB_FAIL_MAX,
            reset_timeout=CB_TIMEOUT,
            name=name,
        )
        self.semaphore = threading.BoundedSemaphore(BULKHEAD_MAX_CONCURRENT)

    @property
    def available_slots(self) -> int:
        # BoundedSemaphore doesn't expose available count directly,
        # but we can approximate with the internal _value on CPython
        return getattr(self.semaphore, "_value", BULKHEAD_MAX_CONCURRENT)

    @property
    def max_slots(self) -> int:
        return BULKHEAD_MAX_CONCURRENT

    def try_acquire(self) -> bool:
        """Try to acquire a bulkhead slot. Returns True on success."""
        return self.semaphore.acquire(blocking=False)

    def release(self):
        """Release a bulkhead slot."""
        try:
            self.semaphore.release()
        except ValueError:
            pass  # already at max, ignore


_guards: dict[str, _BackendGuard] = {}
_lock = threading.Lock()


def get_guard(service_name: str) -> _BackendGuard:
    """Get or create the combined circuit-breaker + bulkhead for a backend."""
    if service_name not in _guards:
        with _lock:
            if service_name not in _guards:
                _guards[service_name] = _BackendGuard(service_name)
    return _guards[service_name]


def circuit_state_summary() -> dict:
    """Return current state of all backends for the /status endpoint."""
    return {
        name: {
            "circuit_state": g.circuit.current_state,
            "fail_count": g.circuit.fail_counter,
            "bulkhead_available": g.available_slots,
            "bulkhead_max": g.max_slots,
        }
        for name, g in _guards.items()
    }
