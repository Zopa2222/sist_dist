"""
Gateway Service - Main Application
REST API for frontend communication; gRPC clients for backend services.
"""
import os
import sys
import logging

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import make_asgi_app

from middleware import RequestIDMiddleware, RequestIDFilter

load_dotenv()

_PB_DIR = os.path.join(os.path.dirname(__file__), "pb")
if _PB_DIR not in sys.path:
    sys.path.insert(0, _PB_DIR)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [%(request_id)s] %(name)s: %(message)s",
)

log = logging.getLogger("gateway")

# Observabilidad: tracing distribuido + logging estructurado con trace_id.
from tracing import init_tracing, instrument_fastapi, setup_logging

setup_logging()
for handler in logging.root.handlers:
    handler.addFilter(RequestIDFilter())
init_tracing(instrument_grpc_server=True)

app = FastAPI(title="Gateway Service - Ritmica Chile", version="2.0.0")
instrument_fastapi(app)

from metrics import MetricsMiddleware

app.add_middleware(MetricsMiddleware)
app.add_middleware(RequestIDMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/metrics", make_asgi_app())

from routes.health import router as health_router
from routes.auth import router as auth_router
from routes.users import router as users_router
from routes.championship import router as championship_router
from routes.judges import router as judges_router
from routes.scoring import router as scoring_router
from routes.display import router as display_router
from routes.results import router as results_router

app.include_router(health_router)
app.include_router(auth_router)
app.include_router(users_router)
app.include_router(championship_router)
app.include_router(judges_router)
app.include_router(scoring_router)
app.include_router(display_router)
app.include_router(results_router)


if __name__ == "__main__":
    import threading
    import uvicorn
    from grpc_server import serve as serve_grpc

    grpc_server = serve_grpc()
    t = threading.Thread(target=grpc_server.wait_for_termination, daemon=True)
    t.start()

    host = os.getenv("GATEWAY_HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host=host, port=port)
