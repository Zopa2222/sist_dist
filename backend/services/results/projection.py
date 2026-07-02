"""Read access to the Results materialized projection."""

from functools import lru_cache

from pymongo import MongoClient

from config import RESULTS_DB_NAME, RESULTS_DB_URI
from pb import roster_pb2, scoring_pb2


@lru_cache(maxsize=1)
def client():
    return MongoClient(RESULTS_DB_URI, serverSelectionTimeoutMS=5000)


def database():
    return client()[RESULTS_DB_NAME]


def ensure_indexes():
    db = database()
    db.result_projection.create_index(
        [("championship_id", 1), ("category", 1), ("gymnast_rut", 1)],
        unique=True,
    )
    db.processed_events.create_index(
        [("consumer", 1), ("event_id", 1)],
        unique=True,
    )
    db.projection_status.create_index("stream", unique=True)
    db.command_results.create_index("idempotency_key", unique=True)
    db.command("ping")


def fetch_categories(championship):
    return sorted(
        database().result_projection.distinct(
            "category", {"championship_id": championship}
        )
    )


def fetch_gymnast_map(championship, category):
    docs = database().result_projection.find(
        {"championship_id": championship, "category": category}
    )
    return {
        doc["gymnast_rut"]: roster_pb2.Gymnast(
            gymnast_rut=doc["gymnast_rut"],
            name=doc.get("name", ""),
            club=doc.get("club", ""),
            order=doc.get("order", 0),
        )
        for doc in docs
    }


def fetch_final_results(championship, category):
    docs = database().result_projection.find(
        {"championship_id": championship, "category": category}
    )
    return scoring_pb2.GetFinalResultsResponse(
        gymnasts=[
            scoring_pb2.Score(
                gymnast_rut=doc["gymnast_rut"],
                name=doc.get("name", ""),
                club=doc.get("club", ""),
                order=doc.get("order", 0),
                db=doc.get("db", 0.0),
                da=doc.get("da", 0.0),
                a=doc.get("a", []),
                e=doc.get("e", []),
                desc=doc.get("desc", 0.0),
                total=doc.get("total", 0.0),
                is_public=doc.get("is_public", False),
            )
            for doc in docs
        ]
    )


def fetch_public_results(championship, category):
    docs = database().result_projection.find(
        {
            "championship_id": championship,
            "category": category,
            "is_public": True,
        }
    )
    return scoring_pb2.GetPublicResultsResponse(
        gymnasts=[
            scoring_pb2.PublicScore(
                gymnast_rut=doc["gymnast_rut"],
                name=doc.get("name", ""),
                club=doc.get("club", ""),
                order=doc.get("order", 0),
                db=doc.get("db", 0.0),
                da=doc.get("da", 0.0),
                desc=doc.get("desc", 0.0),
                total=doc.get("total", 0.0),
            )
            for doc in docs
        ]
    )

