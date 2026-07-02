"""
Results endpoints — publicacion, rankings, exportacion de reportes.
Especificacion v2: exportReport.
"""
import logging
import grpc
import pybreaker
from fastapi import APIRouter, HTTPException, Query, Response

from grpc_clients import _retry_rpc, results_stub, scoring_stub, BulkheadFullError

log = logging.getLogger("gateway.routes.results")
router = APIRouter()


@router.post("/results/publish-one")
async def publish_one_score(
    championship: str = Query(...),
    category: str = Query(...),
    gymnast_rut: str = Query(...),
):
    import scoring_pb2

    try:
        resp = _retry_rpc(
            scoring_stub,
            lambda s: s.SetPublicGymnast(
                scoring_pb2.SetPublicGymnastRequest(
                    championship=championship,
                    category=category,
                    gymnast_rut=gymnast_rut,
                ),
                timeout=5,
            ),
            "scoring",
        )
        return {"ok": resp.ok}
    except BulkheadFullError:
        raise HTTPException(status_code=503, detail="Results service overloaded, retry later")
    except pybreaker.CircuitBreakerError:
        raise HTTPException(status_code=503, detail="Results service circuit open")
    except grpc.RpcError as e:
        log.error("publish_one_score failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e.code()}")


@router.post("/results/private-one")
async def private_one_score(
    championship: str = Query(...),
    category: str = Query(...),
    gymnast_rut: str = Query(...),
):
    import scoring_pb2

    try:
        resp = _retry_rpc(
            scoring_stub,
            lambda s: s.SetPrivateGymnast(
                scoring_pb2.SetPrivateGymnastRequest(
                    championship=championship,
                    category=category,
                    gymnast_rut=gymnast_rut,
                ),
                timeout=5,
            ),
            "scoring",
        )
        return {"ok": resp.ok}
    except BulkheadFullError:
        raise HTTPException(status_code=503, detail="Results service overloaded, retry later")
    except pybreaker.CircuitBreakerError:
        raise HTTPException(status_code=503, detail="Results service circuit open")
    except grpc.RpcError as e:
        log.error("private_one_score failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e.code()}")


@router.post("/results/publish-all")
async def publish_all_scores(championship: str = Query(...)):
    import scoring_pb2

    try:
        resp = _retry_rpc(
            scoring_stub,
            lambda s: s.SetPublicAllGymnasts(
                scoring_pb2.SetPublicAllGymnastsRequest(championship=championship),
                timeout=10,
            ),
            "scoring",
        )
        return {"ok": resp.ok, "affected": resp.affected}
    except BulkheadFullError:
        raise HTTPException(status_code=503, detail="Results service overloaded, retry later")
    except pybreaker.CircuitBreakerError:
        raise HTTPException(status_code=503, detail="Results service circuit open")
    except grpc.RpcError as e:
        log.error("publish_all_scores failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e.code()}")


@router.get("/results/publish-category")
async def publish_category_scores(
    championship: str = Query(...), category: str = Query(...)
):
    import results_pb2

    try:
        resp = _retry_rpc(
            results_stub,
            lambda s: s.PublishCategoryScores(
                results_pb2.PublishCategoryScoresRequest(
                    championship_id=championship, category=category
                ),
                timeout=10,
            ),
            "results",
        )
        return {
            "gymnasts": [
                {
                    "name": g.name,
                    "club": g.club,
                    "order": g.order,
                    "db": g.db_score,
                    "da": g.da_score,
                    "descuento": g.deduction,
                    "total": g.total,
                }
                for g in resp.gymnasts
            ]
        }
    except BulkheadFullError:
        raise HTTPException(status_code=503, detail="Results service overloaded, retry later")
    except pybreaker.CircuitBreakerError:
        raise HTTPException(status_code=503, detail="Results service circuit open")
    except grpc.RpcError as e:
        log.error("publish_category_scores failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e.code()}")


@router.get("/results/ranking/championship")
async def championship_ranking(championship: str = Query(...)):
    import results_pb2

    try:
        resp = _retry_rpc(
            results_stub,
            lambda s: s.ChampionshipRanking(
                results_pb2.ChampionshipRankingRequest(championship_id=championship),
                timeout=10,
            ),
            "results",
        )
        return {
            "categories": [
                {
                    "category": cat.category,
                    "gymnasts": [
                        {
                            "position": g.position,
                            "name": g.name,
                            "club": g.club,
                            "db": g.db_score,
                            "da": g.da_score,
                            "a": list(g.artistic_scores),
                            "e": list(g.execution_scores),
                            "descuento": g.deduction,
                            "total": g.total,
                        }
                        for g in cat.gymnasts
                    ],
                }
                for cat in resp.categories
            ]
        }
    except BulkheadFullError:
        raise HTTPException(status_code=503, detail="Results service overloaded, retry later")
    except pybreaker.CircuitBreakerError:
        raise HTTPException(status_code=503, detail="Results service circuit open")
    except grpc.RpcError as e:
        log.error("championship_ranking failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e.code()}")


@router.get("/results/ranking/day")
async def day_ranking(
    championship: str = Query(...), category: str = Query(...)
):
    import results_pb2

    try:
        resp = _retry_rpc(
            results_stub,
            lambda s: s.GetDayRanking(
                results_pb2.GetDayRankingRequest(
                    championship_id=championship, category=category
                ),
                timeout=10,
            ),
            "results",
        )
        return {
            "gymnasts": [
                {
                    "position": g.position,
                    "name": g.name,
                    "club": g.club,
                    "total": g.total,
                    "is_top8": g.is_top_8,
                }
                for g in resp.gymnasts
            ]
        }
    except BulkheadFullError:
        raise HTTPException(status_code=503, detail="Results service overloaded, retry later")
    except pybreaker.CircuitBreakerError:
        raise HTTPException(status_code=503, detail="Results service circuit open")
    except grpc.RpcError as e:
        log.error("day_ranking failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e.code()}")


@router.get("/results/export")
async def export_report(
    championship: str = Query(...),
    scope: str = Query("championship"),
    format: str = Query("xlsx"),
):
    import results_pb2

    try:
        # Map query string params to protobuf enum values
        scope_map = {
            "championship": "REPORT_SCOPE_CHAMPIONSHIP",
            "day": "REPORT_SCOPE_DAY",
        }
        format_map = {
            "xlsx": "REPORT_FORMAT_XLSX",
            "pdf": "REPORT_FORMAT_PDF",
        }

        resp = _retry_rpc(
            results_stub,
            lambda s: s.ExportReport(
                results_pb2.ExportReportRequest(
                    championship_id=championship,
                    scope=scope_map.get(scope, "REPORT_SCOPE_CHAMPIONSHIP"),
                    report_format=format_map.get(format, "REPORT_FORMAT_XLSX"),
                ),
                timeout=30,
            ),
            "results",
        )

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
    except BulkheadFullError:
        raise HTTPException(status_code=503, detail="Results service overloaded, retry later")
    except pybreaker.CircuitBreakerError:
        raise HTTPException(status_code=503, detail="Results service circuit open")
    except grpc.RpcError as e:
        log.error("export_report failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e.code()}")
