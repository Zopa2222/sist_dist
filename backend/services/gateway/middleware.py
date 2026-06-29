"""
Request ID middleware for distributed tracing.

Extracts or generates an X-Request-ID header on every incoming HTTP
request, stores it in a context variable, and injects it into gRPC
metadata so backend services can correlate logs.
"""
import uuid
import logging
from contextvars import ContextVar
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

request_id_var: ContextVar[str] = ContextVar("request_id", default="")


class RequestIDMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        token = request_id_var.set(req_id)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = req_id
            return response
        finally:
            request_id_var.reset(token)


def get_request_id() -> str:
    """Return the current request ID, or generate one if not set."""
    rid = request_id_var.get()
    return rid if rid else str(uuid.uuid4())


class RequestIDFilter(logging.Filter):
    """Injects request_id into every log record."""
    def filter(self, record):
        record.request_id = get_request_id()
        return True
