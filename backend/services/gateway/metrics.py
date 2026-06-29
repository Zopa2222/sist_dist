"""
Observabilidad — métricas Prometheus para el Gateway.

Expone:
  - http_requests_total          Counter  [method, path, status_code]
  - http_request_duration_seconds Histogram [method, path, status]
  - grpc_outbound_calls_total     Counter  [service, method, status]
  - grpc_outbound_call_duration_seconds Histogram [service, method, status]
"""
import logging
import time
from prometheus_client import Counter, Histogram
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

_BUCKETS = [.005, .01, .025, .05, .1, .25, .5, 1, 2.5, 5]
_log = logging.getLogger("gateway.observability")

http_requests_total = Counter(
    "http_requests_total",
    "Total HTTP requests received by the gateway",
    ["method", "path", "status_code"],
)

http_request_duration_seconds = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "path", "status"],
    buckets=_BUCKETS,
)

grpc_outbound_calls_total = Counter(
    "grpc_outbound_calls_total",
    "Total outbound gRPC calls from the gateway",
    ["service", "method", "status"],
)

grpc_outbound_call_duration_seconds = Histogram(
    "grpc_outbound_call_duration_seconds",
    "Duration of outbound gRPC calls from the gateway in seconds",
    ["service", "method", "status"],
    buckets=_BUCKETS,
)


class MetricsMiddleware(BaseHTTPMiddleware):
    """Instrumenta todas las requests HTTP entrantes al gateway."""

    @staticmethod
    def _should_skip_path(path: str) -> bool:
        return path.rstrip("/") == "/metrics"

    @staticmethod
    def _status_label(status_code: str) -> str:
        return "error" if status_code.startswith("5") else "ok"

    async def dispatch(self, request: Request, call_next):
        if self._should_skip_path(request.url.path):
            return await call_next(request)

        start = time.perf_counter()
        path = request.url.path
        method = request.method

        status = "500"
        try:
            response = await call_next(request)
            status = str(response.status_code)
            return response
        finally:
            duration = time.perf_counter() - start
            status_label = self._status_label(status)
            http_requests_total.labels(
                method=method, path=path, status_code=status
            ).inc()
            http_request_duration_seconds.labels(
                method=method,
                path=path,
                status=status_label,
            ).observe(duration)
            _log.log(
                logging.ERROR if status_label == "error" else logging.INFO,
                "http_request_completed",
                extra={
                    "http_method": method,
                    "http_path": path,
                    "status_code": status,
                    "status": status_label,
                    "duration_seconds": duration,
                },
            )


class TrackedStub:
    """Wrapper transparente sobre un stub gRPC que registra métricas por llamada."""

    def __init__(self, stub, service_name: str):
        self._stub = stub
        self._service_name = service_name

    def __getattr__(self, name: str):
        attr = getattr(self._stub, name)
        if not callable(attr):
            return attr

        service = self._service_name

        def wrapper(*args, **kwargs):
            start = time.perf_counter()
            status = "ok"
            try:
                return attr(*args, **kwargs)
            except Exception:
                status = "error"
                raise
            finally:
                duration = time.perf_counter() - start
                grpc_outbound_calls_total.labels(
                    service=service, method=name, status=status
                ).inc()
                grpc_outbound_call_duration_seconds.labels(
                    service=service, method=name, status=status
                ).observe(duration)

        return wrapper
