"""
Observabilidad — Distributed Tracing (OpenTelemetry) y logging estructurado.

- Inicializa un TracerProvider con exporter OTLP/HTTP hacia Jaeger.
- Auto-instrumenta gRPC (cliente y servidor) para propagar el contexto
  W3C `traceparent` entre servicios sin tocar la lógica de negocio.
- Configura logging JSON con `trace_id`, consumible por Loki (LogQL `| json`).

Si OTEL_EXPORTER_OTLP_ENDPOINT no está definido, el tracing queda en no-op:
los servicios siguen funcionando sin Jaeger.
"""
import json
import logging
import os

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource, SERVICE_NAME
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

_initialized = False


class _JsonTraceFormatter(logging.Formatter):
    """Formatea cada log como JSON inyectando el trace_id del span activo."""

    def __init__(self, service_name: str):
        super().__init__()
        self._service = service_name

    def format(self, record: logging.LogRecord) -> str:
        span = trace.get_current_span()
        ctx = span.get_span_context() if span else None
        trace_id = (
            format(ctx.trace_id, "032x") if ctx and ctx.is_valid else ""
        )
        payload = {
            "level": record.levelname.lower(),
            "service": self._service,
            "logger": record.name,
            "message": record.getMessage(),
            "trace_id": trace_id,
        }
        if hasattr(record, "request_id"):
            payload["request_id"] = record.request_id
        for field in (
            "http_method",
            "http_path",
            "rpc_method",
            "status_code",
            "status",
            "duration_seconds",
        ):
            if hasattr(record, field):
                payload[field] = getattr(record, field)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def _service_name() -> str:
    return os.getenv("OTEL_SERVICE_NAME", "unknown-service")


def setup_logging() -> None:
    """Reemplaza el handler raíz por uno que emite JSON con trace_id."""
    handler = logging.StreamHandler()
    handler.setFormatter(_JsonTraceFormatter(_service_name()))
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)


def init_tracing(instrument_grpc_server: bool = False) -> None:
    """Configura el TracerProvider y la auto-instrumentación de gRPC."""
    global _initialized
    if _initialized:
        return

    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if not endpoint:
        logging.getLogger(__name__).info("OTEL endpoint no definido; tracing deshabilitado")
        return

    resource = Resource.create({SERVICE_NAME: _service_name()})
    provider = TracerProvider(resource=resource)
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)

    # Propagación automática de contexto en llamadas gRPC.
    from opentelemetry.instrumentation.grpc import (
        GrpcInstrumentorClient,
        GrpcInstrumentorServer,
    )

    GrpcInstrumentorClient().instrument()
    if instrument_grpc_server:
        GrpcInstrumentorServer().instrument()

    _initialized = True
    logging.getLogger(__name__).info("tracing inicializado hacia %s", endpoint)


def instrument_fastapi(app) -> None:
    """Instrumenta una app FastAPI (spans por request HTTP entrante)."""
    if not os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

    FastAPIInstrumentor.instrument_app(app, excluded_urls="/metrics,/health")
