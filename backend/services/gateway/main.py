"""
Gateway Service - Main Application
REST API for frontend communication, gRPC for backend services
"""
import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pymongo import MongoClient

# Load environment variables
load_dotenv()

# MongoDB configuration
DB_HOST = os.getenv("DB_HOST", "gateway-db")
DB_PORT = int(os.getenv("DB_PORT", "27017"))
DB_NAME = os.getenv("DB_NAME", "gateway_db")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifecycle - connect to MongoDB on startup, disconnect on shutdown."""
    # Connect to MongoDB on startup
    app.state.mongo_client = MongoClient(host=DB_HOST, port=DB_PORT)
    app.state.db = app.state.mongo_client[DB_NAME]
    yield
    # Disconnect from MongoDB on shutdown
    app.state.mongo_client.close()


app = FastAPI(title="Gateway Service", version="1.0.0", lifespan=lifespan)

# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def root():
    return {"service": "gateway", "status": "running"}


@app.get("/health")
async def health():
    return {"status": "healthy"}


@app.get("/db/health")
async def db_health():
    """Check MongoDB connection health."""
    try:
        app.state.mongo_client.admin.command("ping")
        return {
            "status": "healthy",
            "database": "connected",
            "host": DB_HOST,
            "port": DB_PORT,
            "name": DB_NAME,
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "database": "disconnected",
            "error": str(e),
        }


if __name__ == "__main__":
    import uvicorn

    host = os.getenv("GATEWAY_HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8000"))

    uvicorn.run(app, host=host, port=port)