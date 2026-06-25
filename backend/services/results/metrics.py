"""
Observabilidad — métricas Prometheus para el Results Service.

Expone:
  - grpc_requests_total           Counter   [method, status]
  - grpc_request_duration_seconds  Histogram [method]
"""
import time
import grpc
from prometheus_client import Counter, Histogram

_BUCKETS = [.005, .01, .025, .05, .1, .25, .5, 1, 2.5, 5]

grpc_requests_total = Counter(
    "grpc_requests_total",
    "Total inbound gRPC requests",
    ["method", "status"],
)

grpc_request_duration_seconds = Histogram(
    "grpc_request_duration_seconds",
    "Inbound gRPC request duration in seconds",
    ["method"],
    buckets=_BUCKETS,
)


class MetricsInterceptor(grpc.ServerInterceptor):
    """Interceptor gRPC que mide latencia y contabiliza errores por método."""

    def intercept_service(self, continuation, handler_call_details):
        handler = continuation(handler_call_details)
        if handler is None:
            return None

        raw = handler_call_details.method
        method_name = raw.rsplit("/", 1)[-1] if "/" in raw else raw

        if handler.unary_unary is None:
            return handler

        return grpc.unary_unary_rpc_method_handler(
            self._wrap(handler.unary_unary, method_name),
            request_deserializer=handler.request_deserializer,
            response_serializer=handler.response_serializer,
        )

    @staticmethod
    def _status_from_context(context) -> str:
        code_getter = getattr(context, "code", None)
        code = code_getter() if callable(code_getter) else None
        if code is None:
            state = getattr(context, "_state", None)
            code = getattr(state, "code", None)
        return "error" if code not in (None, grpc.StatusCode.OK) else "ok"

    @staticmethod
    def _wrap(behavior, method_name: str):
        def wrapper(request, context):
            start = time.perf_counter()
            status = "ok"
            try:
                response = behavior(request, context)
                status = MetricsInterceptor._status_from_context(context)
                return response
            except Exception:
                status = "error"
                raise
            finally:
                grpc_requests_total.labels(method=method_name, status=status).inc()
                grpc_request_duration_seconds.labels(method=method_name).observe(
                    time.perf_counter() - start
                )

        return wrapper
