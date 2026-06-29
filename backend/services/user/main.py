import logging
import threading

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import SQLAlchemyError
from prometheus_client import make_asgi_app

from config import settings
from database import init_db, ping_db

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [%(request_id)s] %(name)s: %(message)s",
)

# Observabilidad: tracing distribuido + logging estructurado con trace_id.
from tracing import init_tracing, instrument_fastapi, setup_logging

setup_logging()
init_tracing(instrument_grpc_server=True)

app = FastAPI(title="User Service", version="1.0.0")
instrument_fastapi(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/metrics", make_asgi_app())


@app.get("/")
async def root():
    return {"service": "user", "status": "running"}


@app.get("/health")
async def health():
    return {"status": "healthy"}


@app.get("/db/health")
async def db_health():
    try:
        ping_db()
        return {"status": "healthy", "database": "connected"}
    except SQLAlchemyError as exc:
        return {"status": "unhealthy", "database": "disconnected", "error": str(exc)}


if __name__ == "__main__":
    import uvicorn

    from grpc_server import serve as serve_grpc

    grpc_server = serve_grpc()
    grpc_thread = threading.Thread(
        target=grpc_server.wait_for_termination, daemon=True
    )
    grpc_thread.start()

    uvicorn.run(app, host=settings.http_host, port=settings.http_port)
