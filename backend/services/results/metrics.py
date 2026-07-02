"""
Observabilidad — métricas Prometheus para el Results Service.

Expone:
  - grpc_requests_total           Counter   [method, status]
  - grpc_request_duration_seconds  Histogram [method, status]
"""
import logging
import time
import grpc
from prometheus_client import Counter, Gauge, Histogram

_BUCKETS = [.005, .01, .025, .05, .1, .25, .5, 1, 2.5, 5]
_log = logging.getLogger("results.observability")

grpc_requests_total = Counter(
    "grpc_requests_total",
    "Total inbound gRPC requests",
    ["method", "status"],
)

grpc_request_duration_seconds = Histogram(
    "grpc_request_duration_seconds",
    "Inbound gRPC request duration in seconds",
    ["method", "status"],
    buckets=_BUCKETS,
)

kafka_consumer_records_total = Counter(
    "kafka_consumer_records_total",
    "Kafka records handled by the Results projector",
    ["topic", "status"],
)
kafka_consumer_processing_seconds = Histogram(
    "kafka_consumer_processing_seconds",
    "Kafka projection processing latency",
    ["topic"],
    buckets=_BUCKETS,
)
kafka_consumer_lag = Gauge(
    "kafka_consumer_lag",
    "Approximate consumer lag by topic and partition",
    ["topic", "partition"],
)
kafka_dlq_records_total = Counter(
    "kafka_dlq_records_total",
    "Records written to a dead-letter topic",
    ["source_topic"],
)
inbox_duplicates_total = Counter(
    "inbox_duplicates_total",
    "Duplicate events skipped by the Results inbox",
)
results_projection_age_seconds = Gauge(
    "results_projection_age_seconds",
    "Age of the last event applied to the Results projection",
    ["topic"],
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
                duration = time.perf_counter() - start
                grpc_requests_total.labels(method=method_name, status=status).inc()
                grpc_request_duration_seconds.labels(
                    method=method_name, status=status
                ).observe(duration)
                _log.log(
                    logging.ERROR if status == "error" else logging.INFO,
                    "grpc_request_completed",
                    extra={
                        "rpc_method": method_name,
                        "status": status,
                        "duration_seconds": duration,
                    },
                )

        return wrapper
