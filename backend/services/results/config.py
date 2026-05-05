"""
Results Service — Configuration
Centralized environment variables and constants.
"""
import os
from dotenv import load_dotenv

load_dotenv()

# ── gRPC Server ──────────────────────────────────────────────
GRPC_PORT = os.getenv("GRPC_PORT", "50054")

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
