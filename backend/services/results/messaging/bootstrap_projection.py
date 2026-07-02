"""Seed Results projection from the current Roster and Scoring state.

Run only in a maintenance window before enabling Kafka writes:

    python -m messaging.bootstrap_projection <championship>
"""

import argparse
from datetime import datetime, timezone

from config import GRPC_TIMEOUT
from grpc_clients import roster_stub, scoring_stub
from pb import roster_pb2, scoring_pb2
from projection import database, ensure_indexes


def bootstrap(championship):
    ensure_indexes()
    db = database()

    roster, roster_channel = roster_stub()
    scoring, scoring_channel = scoring_stub()
    try:
        categories_response = roster.GetCategoriesByChampionship(
            roster_pb2.GetCategoriesByChampionshipRequest(
                championship_id=championship
            ),
            timeout=GRPC_TIMEOUT,
        )
        imported = 0
        for category in categories_response.categories:
            gymnasts_response = roster.GetGymnastsByCategory(
                roster_pb2.GetGymnastsByCategoryRequest(
                    championship_id=championship,
                    category=category,
                ),
                timeout=GRPC_TIMEOUT,
            )
            scores_response = scoring.GetFinalResults(
                scoring_pb2.GetFinalResultsRequest(
                    championship=championship,
                    category=category,
                ),
                timeout=GRPC_TIMEOUT,
            )
            public_response = scoring.GetPublicResults(
                scoring_pb2.GetPublicResultsRequest(
                    championship=championship,
                    category=category,
                ),
                timeout=GRPC_TIMEOUT,
            )
            gymnasts = {g.gymnast_rut: g for g in gymnasts_response.gymnasts}
            public_ruts = {score.gymnast_rut for score in public_response.gymnasts}
            now = datetime.now(timezone.utc)

            for score in scores_response.gymnasts:
                gymnast = gymnasts.get(score.gymnast_rut)
                db.result_projection.update_one(
                    {
                        "championship_id": championship,
                        "category": category,
                        "gymnast_rut": score.gymnast_rut,
                    },
                    {
                        "$set": {
                            "name": gymnast.name if gymnast else "",
                            "club": gymnast.club if gymnast else "",
                            "order": gymnast.order if gymnast else 0,
                            "db": score.db,
                            "da": score.da,
                            "a": list(score.a),
                            "e": list(score.e),
                            "desc": score.desc,
                            "total": score.total,
                            "is_public": score.gymnast_rut in public_ruts,
                            "bootstrapped_at": now,
                        }
                    },
                    upsert=True,
                )
                imported += 1
        return imported
    finally:
        roster_channel.close()
        scoring_channel.close()


def main():
    parser = argparse.ArgumentParser(description="Seed Results projection")
    parser.add_argument("championship")
    args = parser.parse_args()
    imported = bootstrap(args.championship)
    print(f"bootstrapped={imported}")


if __name__ == "__main__":
    main()

