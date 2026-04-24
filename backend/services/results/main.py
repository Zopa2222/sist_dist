"""
Results Service - Main Application
FastAPI + gRPC for competition results with MongoDB
"""
import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="Results Service", version="1.0.0")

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


if __name__ == "__main__":
    import uvicorn
    
    host = os.getenv("RESULTS_HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8004"))
    
    uvicorn.run(app, host=host, port=port)