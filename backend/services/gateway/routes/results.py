"""
Results endpoints — publicacion, rankings, exportacion de reportes.
Especificacion v2: exportReport.
"""
import logging
import grpc
from fastapi import APIRouter, HTTPException, Query, Response

log = logging.getLogger("gateway.routes.results")
router = APIRouter()


@router.post("/results/publish-one")
async def publish_one_score(
    championship: str = Query(...),
    category: str = Query(...),
    gymnast_rut: str = Query(...),
):
    import results_pb2
    from grpc_clients import results_stub

    try:
        stub, channel = results_stub()
        resp = stub.PublishOneScore(
            results_pb2.PublishOneScoreRequest(
                championship_id=championship,
                category=category,
                gymnast_rut=gymnast_rut,
            ),
            timeout=5,
        )
        channel.close()
        return {"ok": resp.success}
    except grpc.RpcError as e:
        log.error("publish_one_score failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")
    except Exception as e:
        log.error("publish_one_score failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")


@router.post("/results/private-one")
async def private_one_score(
    championship: str = Query(...),
    category: str = Query(...),
    gymnast_rut: str = Query(...),
):
    import results_pb2
    from grpc_clients import results_stub

    try:
        stub, channel = results_stub()
        resp = stub.PrivateOneScore(
            results_pb2.PrivateOneScoreRequest(
                championship_id=championship,
                category=category,
                gymnast_rut=gymnast_rut,
            ),
            timeout=5,
        )
        channel.close()
        return {"ok": resp.success}
    except grpc.RpcError as e:
        log.error("private_one_score failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")
    except Exception as e:
        log.error("private_one_score failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")


@router.post("/results/publish-all")
async def publish_all_scores(championship: str = Query(...)):
    import results_pb2
    from grpc_clients import results_stub

    try:
        stub, channel = results_stub()
        resp = stub.PublishAllScores(
            results_pb2.PublishAllScoresRequest(championship_id=championship),
            timeout=10,
        )
        channel.close()
        return {"ok": resp.success, "affected": resp.affected}
    except grpc.RpcError as e:
        log.error("publish_all_scores failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")
    except Exception as e:
        log.error("publish_all_scores failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")


@router.get("/results/publish-category")
async def publish_category_scores(
    championship: str = Query(...), category: str = Query(...)
):
    import results_pb2
    from grpc_clients import results_stub

    try:
        stub, channel = results_stub()
        resp = stub.PublishCategoryScores(
            results_pb2.PublishCategoryScoresRequest(
                championship_id=championship, category=category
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
                    "db": g.db_score,
                    "da": g.da_score,
                    "descuento": g.deduction,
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


@router.get("/results/ranking/championship")
async def championship_ranking(championship: str = Query(...)):
    import results_pb2
    from grpc_clients import results_stub

    try:
        stub, channel = results_stub()
        resp = stub.ChampionshipRanking(
            results_pb2.ChampionshipRankingRequest(championship_id=championship),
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
    except grpc.RpcError as e:
        log.error("championship_ranking failed: %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")
    except Exception as e:
        log.error("championship_ranking failed (connection): %s", e)
        raise HTTPException(status_code=503, detail=f"Results service error: {e}")


@router.get("/results/ranking/day")
async def day_ranking(
    championship: str = Query(...), category: str = Query(...)
):
    import results_pb2
    from grpc_clients import results_stub

    try:
        stub, channel = results_stub()
        resp = stub.GetDayRanking(
            results_pb2.GetDayRankingRequest(
                championship_id=championship, category=category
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
                    "is_top8": g.is_top_8,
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


@router.get("/results/export")
async def export_report(
    championship: str = Query(...),
    scope: str = Query("championship"),
    format: str = Query("xlsx"),
):
    import results_pb2
    from grpc_clients import results_stub

    try:
        stub, channel = results_stub()

        # Map query string params to protobuf enum values
        scope_map = {
            "championship": "REPORT_SCOPE_CHAMPIONSHIP",
            "day": "REPORT_SCOPE_DAY",
        }
        format_map = {
            "xlsx": "REPORT_FORMAT_XLSX",
            "pdf": "REPORT_FORMAT_PDF",
        }

        resp = stub.ExportReport(
            results_pb2.ExportReportRequest(
                championship_id=championship,
                scope=scope_map.get(scope, "REPORT_SCOPE_CHAMPIONSHIP"),
                report_format=format_map.get(format, "REPORT_FORMAT_XLSX"),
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
