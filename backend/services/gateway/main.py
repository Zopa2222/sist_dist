"""
Gateway Service - Main Application
REST API for frontend communication, gRPC for backend services
"""
import os
import sys
import logging

import grpc
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pymongo import MongoClient

from grpc_clients import (
    user_stub,
    roster_stub,
    scoring_stub,
    results_stub,
    check_service_availability,
)

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger("gateway")

DB_HOST = os.getenv("DB_HOST", "gateway-db")
DB_PORT = int(os.getenv("DB_PORT", "27017"))
DB_NAME = os.getenv("DB_NAME", "gateway_db")


from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.mongo_client = MongoClient(host=DB_HOST, port=DB_PORT)
    app.state.db = app.state.mongo_client[DB_NAME]
    yield
    app.state.mongo_client.close()


app = FastAPI(title="Gateway Service", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ═══════════════════════════════════════════════════════════════
#  Root / Health
# ═══════════════════════════════════════════════════════════════

@app.get("/")
async def root():
    return {"service": "gateway", "status": "running"}


@app.get("/health")
async def health():
    return {"status": "healthy"}


@app.get("/db/health")
async def db_health():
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


# ═══════════════════════════════════════════════════════════════
#  Status — gRPC service availability
# ═══════════════════════════════════════════════════════════════

@app.get("/status")
async def get_status():
    import roster_pb2
    import user_pb2

    services = {}

    def _roster_check(stub):
        stub.GetActiveChampionship(roster_pb2.GetActiveChampionshipRequest(), timeout=3)

    name, ok, msg = check_service_availability(roster_stub, "roster", _roster_check)
    services[f"{name}_service_available"] = ok
    services[f"{name}_service_message"] = msg

    def _user_check(stub):
        stub.ListUsers(user_pb2.ListUsersRequest(), timeout=3)

    name, ok, msg = check_service_availability(user_stub, "user", _user_check)
    services[f"{name}_service_available"] = ok
    services[f"{name}_service_message"] = msg

    name, ok, msg = check_service_availability(scoring_stub, "scoring")
    services[f"{name}_service_available"] = ok
    services[f"{name}_service_message"] = msg

    name, ok, msg = check_service_availability(results_stub, "results")
    services[f"{name}_service_available"] = ok
    services[f"{name}_service_message"] = msg

    all_ok = all(
        services.get(f"{s}_service_available", False)
        for s in ["user", "roster", "scoring", "results"]
    )
    services["success"] = all_ok
    services["message"] = (
        "all services available" if all_ok else "some services unavailable"
    )
    return services


# ═══════════════════════════════════════════════════════════════
#  User Service endpoints
# ═══════════════════════════════════════════════════════════════

@app.post("/login")
async def login(username: str = Query(...), password: str = Query(...)):
    import user_pb2

    try:
        stub, channel = user_stub()
        resp = stub.Login(
            user_pb2.LoginRequest(username=username, password=password),
            timeout=5,
        )
        channel.close()
        return {
            "status": resp.status,
            "rut": resp.rut,
            "brevet": resp.brevet,
        }
    except grpc.RpcError as e:
        log.error("login failed: %s", e)
        raise HTTPException(status_code=503, detail=f"User service error: {e}")
    except Exception as e:
        log.error("login failed (connection): %s", e)
        raise HTTPException(
            status_code=503,
            detail="User service unavailable (no gRPC server detected)",
        )


@app.get("/users")
async def list_users():
    import user_pb2

    try:
        stub, channel = user_stub()
        resp = stub.ListUsers(user_pb2.ListUsersRequest(), timeout=5)
        channel.close()
        return {
            "users": [
                {
                    "rut": u.rut,
                    "nombre": u.nombre,
                    "brevet": u.brevet,
                    "status": u.status,
                    "username": u.username,
                }
                for u in resp.users
            ]
        }
    except grpc.RpcError as e:
        log.error("list_users failed: %s", e)
        raise HTTPException(status_code=503, detail=f"User service error: {e}")
    except Exception as e:
        log.error("list_users failed (connection): %s", e)
        raise HTTPException(
            status_code=503,
            detail="User service unavailable (no gRPC server detected)",
        )


# ═══════════════════════════════════════════════════════════════
#  Roster Service endpoints
# ═══════════════════════════════════════════════════════════════

@app.get("/championship/current")
async def get_current_championship():
    import roster_pb2

    try:
        stub, channel = roster_stub()
        active = stub.GetActiveChampionship(
            roster_pb2.GetActiveChampionshipRequest(), timeout=5
        )
        categories_resp = stub.GetCategoriesByChampionship(
            roster_pb2.GetCategoriesByChampionshipRequest(
                championshipId=active.championshipId
            ),
            timeout=5,
        )
        channel.close()
        return {
            "championshipId": active.championshipId,
            "name": active.name,
            "date": active.date,
            "categories": list(categories_resp.categories),
        }
    except grpc.RpcError as e:
        log.error("get_current_championship failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Roster service error: {e}")
    except Exception as e:
        log.error("get_current_championship failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Roster service error: {e}")


@app.get("/gymnasts")
async def get_gymnasts(
    championship_id: str = Query(...), category: str = Query(...)
):
    import roster_pb2

    try:
        stub, channel = roster_stub()
        resp = stub.GetGymnastsByCategory(
            roster_pb2.GetGymnastsByCategoryRequest(
                championshipId=championship_id, category=category
            ),
            timeout=5,
        )
        channel.close()
        return {
            "gymnasts": [
                {
                    "gymnastRut": g.gymnastRut,
                    "name": g.name,
                    "club": g.club,
                    "order": g.order,
                }
                for g in resp.gymnasts
            ]
        }
    except grpc.RpcError as e:
        log.error("get_gymnasts failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Roster service error: {e}")
    except Exception as e:
        log.error("get_gymnasts failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Roster service error: {e}")


@app.get("/judges/role")
async def get_judge_role(
    judge_rut: str = Query(...), championship_id: str = Query(...)
):
    import roster_pb2

    try:
        stub, channel = roster_stub()
        resp = stub.GetJudgeRoleByRut(
            roster_pb2.GetJudgeRoleByRutRequest(
                judgeRut=judge_rut, championshipId=championship_id
            ),
            timeout=5,
        )
        channel.close()
        return {"role": resp.role, "banca": resp.banca}
    except grpc.RpcError as e:
        log.error("get_judge_role failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Roster service error: {e}")
    except Exception as e:
        log.error("get_judge_role failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Roster service error: {e}")


@app.get("/judges")
async def list_judges(championship_id: str = Query(...)):
    import roster_pb2

    try:
        stub, channel = roster_stub()
        resp = stub.GetJudgesByChampionship(
            roster_pb2.GetJudgesByChampionshipRequest(
                championshipId=championship_id
            ),
            timeout=5,
        )
        channel.close()
        return {
            "judges": [
                {"rut": j.rut, "rol": j.rol, "banca": j.banca} for j in resp.judges
            ]
        }
    except grpc.RpcError as e:
        log.error("list_judges failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Roster service error: {e}")
    except Exception as e:
        log.error("list_judges failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Roster service error: {e}")


# ═══════════════════════════════════════════════════════════════
#  Scoring Service endpoints
# ═══════════════════════════════════════════════════════════════

@app.post("/scores")
async def store_score(
    championship: str = Query(...),
    category: str = Query(...),
    gymnast_rut: str = Query(...),
    role: str = Query(...),
    value: float = Query(...),
):
    import scoring_pb2

    try:
        stub, channel = scoring_stub()
        resp = stub.StoreScore(
            scoring_pb2.StoreScoreRequest(
                championship=championship,
                category=category,
                gymnast_rut=gymnast_rut,
                role=role,
                value=value,
            ),
            timeout=5,
        )
        channel.close()
        return {"ok": resp.ok}
    except grpc.RpcError as e:
        log.error("store_score failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")
    except Exception as e:
        log.error("store_score failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")


@app.get("/scores/category")
async def get_final_results(
    championship: str = Query(...), category: str = Query(...)
):
    import scoring_pb2

    try:
        stub, channel = scoring_stub()
        resp = stub.GetFinalResults(
            scoring_pb2.GetFinalResultsRequest(
                championship=championship, category=category
            ),
            timeout=5,
        )
        channel.close()
        return {
            "championship": resp.championship,
            "category": resp.category,
            "scores": [
                {
                    "gymnast_rut": s.gymnast_rut,
                    "db": s.db,
                    "da": s.da,
                    "a": list(s.a),
                    "e": list(s.e),
                    "descuento": s.descuento,
                    "total": s.total,
                }
                for s in resp.scores
            ],
        }
    except grpc.RpcError as e:
        log.error("get_final_results failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")
    except Exception as e:
        log.error("get_final_results failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")


@app.get("/display/gymnast")
async def get_gymnast_display(
    championship: str = Query(...), category: str = Query(...)
):
    import scoring_pb2

    try:
        stub, channel = scoring_stub()
        resp = stub.GetGymnastDisplay(
            scoring_pb2.GetGymnastDisplayRequest(
                championship=championship, category=category
            ),
            timeout=5,
        )
        channel.close()
        s = resp.scores
        return {
            "gymnast_rut": s.gymnast_rut,
            "db": s.db,
            "da": s.da,
            "a": list(s.a),
            "e": list(s.e),
            "descuento": s.descuento,
            "total": s.total,
        }
    except grpc.RpcError as e:
        log.error("get_gymnast_display failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")
    except Exception as e:
        log.error("get_gymnast_display failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")


@app.post("/display/gymnast")
async def set_gymnast_display(
    championship: str = Query(...),
    category: str = Query(...),
    gymnast_rut: str = Query(...),
):
    import scoring_pb2

    try:
        stub, channel = scoring_stub()
        resp = stub.SetGymnastDisplay(
            scoring_pb2.SetGymnastDisplayRequest(
                championship=championship,
                category=category,
                gymnast_rut=gymnast_rut,
            ),
            timeout=5,
        )
        channel.close()
        return {"ok": resp.ok}
    except grpc.RpcError as e:
        log.error("set_gymnast_display failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")
    except Exception as e:
        log.error("set_gymnast_display failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")


@app.get("/scores/public")
async def get_public_results(
    championship: str = Query(...), category: str = Query(...)
):
    import scoring_pb2

    try:
        stub, channel = scoring_stub()
        resp = stub.GetPublicResults(
            scoring_pb2.GetPublicResultsRequest(
                championship=championship, category=category
            ),
            timeout=5,
        )
        channel.close()
        return {
            "championship": resp.championship,
            "category": resp.category,
            "scores": [
                {
                    "gymnast_rut": s.gymnast_rut,
                    "db": s.db,
                    "da": s.da,
                    "descuento": s.descuento,
                    "total": s.total,
                }
                for s in resp.scores
            ],
        }
    except grpc.RpcError as e:
        log.error("get_public_results failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")
    except Exception as e:
        log.error("get_public_results failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Scoring service error: {e}")


# ═══════════════════════════════════════════════════════════════
#  Results Service endpoints
# ═══════════════════════════════════════════════════════════════

@app.post("/results/publish-one")
async def publish_one_score(
    championship: str = Query(...),
    category: str = Query(...),
    gymnast_rut: str = Query(...),
):
    import results_pb2

    try:
        stub, channel = results_stub()
        resp = stub.PublishOneScore(
            results_pb2.PublishOneRequest(
                championship=championship,
                category=category,
                gymnast_rut=gymnast_rut,
            ),
            timeout=5,
        )
        channel.close()
        return {"ok": resp.ok}
    except grpc.RpcError as e:
        log.error("publish_one_score failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")
    except Exception as e:
        log.error("publish_one_score failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")


@app.post("/results/private-one")
async def private_one_score(
    championship: str = Query(...),
    category: str = Query(...),
    gymnast_rut: str = Query(...),
):
    import results_pb2

    try:
        stub, channel = results_stub()
        resp = stub.PrivateOneScore(
            results_pb2.PrivateOneRequest(
                championship=championship,
                category=category,
                gymnast_rut=gymnast_rut,
            ),
            timeout=5,
        )
        channel.close()
        return {"ok": resp.ok}
    except grpc.RpcError as e:
        log.error("private_one_score failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")
    except Exception as e:
        log.error("private_one_score failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")


@app.post("/results/publish-all")
async def publish_all_scores(championship: str = Query(...)):
    import results_pb2

    try:
        stub, channel = results_stub()
        resp = stub.PublishAllScores(
            results_pb2.PublishAllRequest(championship=championship),
            timeout=10,
        )
        channel.close()
        return {"ok": resp.ok, "affected": resp.affected}
    except grpc.RpcError as e:
        log.error("publish_all_scores failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")
    except Exception as e:
        log.error("publish_all_scores failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")


@app.get("/results/publish-category")
async def publish_category_scores(
    championship: str = Query(...), category: str = Query(...)
):
    import results_pb2

    try:
        stub, channel = results_stub()
        resp = stub.PublishCategoryScores(
            results_pb2.PublishCategoryRequest(
                championship=championship, category=category
            ),
            timeout=10,
        )
        channel.close()
        return {
            "gymnasts": [
                {
                    "name": g.name,
                    "club": g.club,
                    "order": g.order,
                    "db": g.db,
                    "da": g.da,
                    "descuento": g.descuento,
                    "total": g.total,
                }
                for g in resp.gymnasts
            ]
        }
    except grpc.RpcError as e:
        log.error("publish_category_scores failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")
    except Exception as e:
        log.error("publish_category_scores failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")


@app.get("/results/ranking/championship")
async def championship_ranking(championship: str = Query(...)):
    import results_pb2

    try:
        stub, channel = results_stub()
        resp = stub.ChampionshipRanking(
            results_pb2.ChampionshipRankingRequest(championship=championship),
            timeout=10,
        )
        channel.close()
        return {
            "categories": [
                {
                    "category": cat.category,
                    "gymnasts": [
                        {
                            "position": g.position,
                            "name": g.name,
                            "club": g.club,
                            "db": g.db,
                            "da": g.da,
                            "a": list(g.a),
                            "e": list(g.e),
                            "descuento": g.descuento,
                            "total": g.total,
                        }
                        for g in cat.gymnasts
                    ],
                }
                for cat in resp.categories
            ]
        }
    except grpc.RpcError as e:
        log.error("championship_ranking failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")
    except Exception as e:
        log.error("championship_ranking failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")


@app.get("/results/ranking/day")
async def day_ranking(
    championship: str = Query(...), category: str = Query(...)
):
    import results_pb2

    try:
        stub, channel = results_stub()
        resp = stub.GetDayRanking(
            results_pb2.DayRankingRequest(
                championship=championship, category=category
            ),
            timeout=10,
        )
        channel.close()
        return {
            "gymnasts": [
                {
                    "position": g.position,
                    "name": g.name,
                    "club": g.club,
                    "total": g.total,
                    "is_top8": g.is_top8,
                }
                for g in resp.gymnasts
            ]
        }
    except grpc.RpcError as e:
        log.error("day_ranking failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")
    except Exception as e:
        log.error("day_ranking failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")


@app.get("/results/export")
async def export_report(
    championship: str = Query(...),
    scope: str = Query("championship"),
    format: str = Query("xlsx"),
):
    import results_pb2
    from fastapi.responses import Response

    try:
        stub, channel = results_stub()
        resp = stub.ExportReport(
            results_pb2.ExportReportRequest(
                championship=championship, scope=scope, format=format
            ),
            timeout=30,
        )
        channel.close()

        if format == "xlsx":
            media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        elif format == "pdf":
            media_type = "application/pdf"
        else:
            media_type = "application/octet-stream"

        return Response(
            content=resp.file_bytes,
            media_type=media_type,
            headers={"Content-Disposition": f"attachment; filename={resp.filename}"},
        )
    except grpc.RpcError as e:
        log.error("export_report failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")
    except Exception as e:
        log.error("export_report failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")


# ═══════════════════════════════════════════════════════════════
#  Main
# ═══════════════════════════════════════════════════════════════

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
