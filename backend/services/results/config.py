"""
Results Service — Configuration
Centralized environment variables and constants.
"""
import os
from dotenv import load_dotenv

load_dotenv()

# ── gRPC Server ──────────────────────────────────────────────
GRPC_PORT = os.getenv("GRPC_PORT", "50054")

# ── MongoDB ──────────────────────────────────────────────────
DB_HOST = os.getenv("DB_HOST", "results-db")
DB_PORT = int(os.getenv("DB_PORT", "27017"))
DB_NAME = os.getenv("DB_NAME", "results_db")


def get_mongo_uri() -> str:
    """Build the MongoDB connection string from environment variables."""
    return f"mongodb://{DB_HOST}:{DB_PORT}"


# ── Scoring Service ──────────────────────────────────────────
SCORING_HOST = os.getenv("SCORING_SERVICE_HOST", "scoring-service")
SCORING_PORT = os.getenv("SCORING_SERVICE_PORT", "50051")

# ── Roster Service ───────────────────────────────────────────
ROSTER_HOST = os.getenv("ROSTER_SERVICE_HOST", "roster-service")
ROSTER_PORT = os.getenv("ROSTER_SERVICE_PORT", "50052")

# ── Resilience ───────────────────────────────────────────────
GRPC_TIMEOUT = float(os.getenv("GRPC_TIMEOUT", "5.0"))
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))
BACKOFF_BASE = float(os.getenv("BACKOFF_BASE", "0.5"))
