"""
User Service - Main Application
FastAPI + gRPC for user management with MongoDB
"""
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pymongo import MongoClient
from pymongo.errors import ConnectionFailure
from dotenv import load_dotenv

load_dotenv()

# MongoDB configuration
DB_HOST = os.getenv("DB_HOST", "user-db")
DB_PORT = int(os.getenv("DB_PORT", "27017"))
DB_NAME = os.getenv("DB_NAME", "user_db")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application lifecycle - connect/disconnect MongoDB."""
    # Startup: Connect to MongoDB
    mongo_uri = f"mongodb://{DB_HOST}:{DB_PORT}"
    app.state.mongo_client = MongoClient(mongo_uri)
    app.state.db = app.state.mongo_client[DB_NAME]
    
    # Verify connection
    try:
        app.state.mongo_client.admin.command("ping")
        print(f"Connected to MongoDB at {DB_HOST}:{DB_PORT}/{DB_NAME}")
    except ConnectionFailure as e:
        print(f"Failed to connect to MongoDB: {e}")
    
    yield
    
    # Shutdown: Disconnect from MongoDB
    if hasattr(app.state, "mongo_client"):
        app.state.mongo_client.close()
        print("Disconnected from MongoDB")


app = FastAPI(title="User Service", version="1.0.0", lifespan=lifespan)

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
    return {"service": "user", "status": "running"}


@app.get("/health")
async def health():
    return {"status": "healthy"}


@app.get("/db/health")
async def db_health():
    """Check MongoDB connection health."""
    try:
        app.state.mongo_client.admin.command("ping")
        return {"status": "healthy", "database": "connected"}
    except Exception as e:
        return {"status": "unhealthy", "database": "disconnected", "error": str(e)}


if __name__ == "__main__":
    import uvicorn
    
    host = os.getenv("USER_HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8001"))
    
    uvicorn.run(app, host=host, port=port)