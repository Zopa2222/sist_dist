"""
Results Service - Main Application
FastAPI + gRPC for competition results with MongoDB
"""
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv()

# MongoDB configuration
DB_HOST = os.getenv("DB_HOST", "results-db")
DB_PORT = int(os.getenv("DB_PORT", "27017"))
DB_NAME = os.getenv("DB_NAME", "results_db")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager for startup and shutdown events."""
    # Startup: Connect to MongoDB
    mongo_uri = f"mongodb://{DB_HOST}:{DB_PORT}"
    app.state.mongo_client = MongoClient(mongo_uri)
    app.state.db_name = DB_NAME
    
    yield
    
    # Shutdown: Close MongoDB connection
    app.state.mongo_client.close()


app = FastAPI(title="Results Service", version="1.0.0", lifespan=lifespan)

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
    return {"service": "results", "status": "running"}


@app.get("/health")
async def health():
    return {"status": "healthy"}


@app.get("/db/health")
async def db_health():
    """Check MongoDB connection health."""
    try:
        client = app.state.mongo_client
        client.admin.command("ping")
        return {
            "status": "healthy",
            "database": app.state.db_name,
            "host": DB_HOST,
            "port": DB_PORT,
        }
    except Exception as e:
        return {"status": "unhealthy", "error": str(e)}


if __name__ == "__main__":
    import uvicorn
    
    host = os.getenv("RESULTS_HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8004"))
    
    uvicorn.run(app, host=host, port=port)