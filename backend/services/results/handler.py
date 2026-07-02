"""
Results Service — gRPC Handler
Implements the ResultsService contract defined in results.proto.
Delegates data fetching to grpc_clients, logic to business, exports to export.
"""
import logging
from datetime import datetime

import grpc
from grpc_health.v1 import health_pb2
from grpc_health.v1 import health_pb2_grpc

from pb import results_pb2
from pb import results_pb2_grpc

from grpc_clients import (
    set_public_gymnast,
    set_private_gymnast,
    set_public_all_gymnasts,
    fetch_public_results,
    fetch_final_results,
    fetch_categories,
    fetch_gymnast_map,
)
from business import rank_scores, merge_with_roster, build_report_rows
from export import generate_xlsx, generate_pdf

log = logging.getLogger("results-service.handler")


class ResultsServiceServicer(results_pb2_grpc.ResultsServiceServicer):
    """Implementación del contrato gRPC results-service (spec v2 §5.5)."""

    # ─── healthCheck ──────────────────────────────────────────
    def HealthCheck(self, request, context):
        log.info("HealthCheck requested")
        return results_pb2.HealthCheckResponse(
            status="healthy",
            service="results-service",
        )

    # ─── publishOneScore ──────────────────────────────────────
    def PublishOneScore(self, request, context):
        log.info(
            "PublishOneScore: %s/%s/%s",
            request.championship_id, request.category, request.gymnast_rut,
        )
        try:
            set_public_gymnast(
                request.championship_id, request.category, request.gymnast_rut,
            )
            return results_pb2.PublishOneScoreResponse(success=True)
        except grpc.RpcError as e:
            log.error("PublishOneScore failed: %s", e)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(
                f"scoring-service error while publishing gymnast: {e}"
            )
            return results_pb2.PublishOneScoreResponse(success=False)

    # ─── privateOneScore ──────────────────────────────────────
    def PrivateOneScore(self, request, context):
        log.info(
            "PrivateOneScore: %s/%s/%s",
            request.championship_id, request.category, request.gymnast_rut,
        )
        try:
            set_private_gymnast(
                request.championship_id, request.category, request.gymnast_rut,
            )
            return results_pb2.PrivateOneScoreResponse(success=True)
        except grpc.RpcError as e:
            log.error("PrivateOneScore failed: %s", e)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(
                f"scoring-service error while privatizing gymnast: {e}"
            )
            return results_pb2.PrivateOneScoreResponse(success=False)

    # ─── publishAllScores ─────────────────────────────────────
    def PublishAllScores(self, request, context):
        log.info("PublishAllScores: %s", request.championship_id)
        try:
            resp = set_public_all_gymnasts(request.championship_id)
            return results_pb2.PublishAllScoresResponse(success=resp.ok, affected=resp.affected)
        except grpc.RpcError as e:
            log.error("PublishAllScores failed: %s", e)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(
                f"scoring-service error while publishing all gymnasts: {e}"
            )
            return results_pb2.PublishAllScoresResponse(success=False, affected=0)

    # ─── publishCategoryScores ────────────────────────────────
    def PublishCategoryScores(self, request, context):
        log.info(
            "PublishCategoryScores: %s/%s",
            request.championship_id, request.category,
        )
        try:
            # 1. Get public scores from scoring-service
            public_resp = fetch_public_results(
                request.championship_id, request.category,
            )
            if public_resp is None:
                context.set_code(grpc.StatusCode.UNAVAILABLE)
                context.set_details(
                    "scoring-service unavailable — cannot retrieve public scores"
                )
                return results_pb2.PublishCategoryScoresResponse()

            # 2. Get gymnast info from roster-service (fallback to empty)
            gym_map = fetch_gymnast_map(
                request.championship_id, request.category,
            )

            # 3. Merge and build response
            gymnasts = []
            for score in public_resp.gymnasts:
                name, club, order = merge_with_roster(score, gym_map)
                gymnasts.append(results_pb2.CategoryGymnastScore(
                    name=name,
                    club=club,
                    order=order,
                    db_score=score.db,
                    da_score=score.da,
                    deduction=score.desc,
                    total=score.total,
                ))

            return results_pb2.PublishCategoryScoresResponse(gymnasts=gymnasts)

        except grpc.RpcError as e:
            log.error("PublishCategoryScores failed: %s", e)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return results_pb2.PublishCategoryScoresResponse()

    # ─── championshipRanking ──────────────────────────────────
    def ChampionshipRanking(self, request, context):
        log.info("ChampionshipRanking: %s", request.championship_id)
        try:
            # 1. Get all categories
            cat_names = fetch_categories(request.championship_id)
            if not cat_names:
                context.set_code(grpc.StatusCode.UNAVAILABLE)
                context.set_details(
                    "roster-service unavailable — cannot retrieve categories"
                )
                return results_pb2.ChampionshipRankingResponse()

            categories = []
            for cat_name in cat_names:
                # 2. Get scores
                scores_resp = fetch_final_results(
                    request.championship_id, cat_name,
                )
                if scores_resp is None:
                    log.warning(
                        "Skipping category %s — scoring-service unavailable",
                        cat_name,
                    )
                    continue

                # 3. Get roster info (fallback to empty)
                gym_map = fetch_gymnast_map(
                    request.championship_id, cat_name,
                )

                # 4. Rank by total descending
                sorted_scores = rank_scores(scores_resp.gymnasts)

                ranked = []
                for pos, score in enumerate(sorted_scores, start=1):
                    name, club, _ = merge_with_roster(score, gym_map)
                    ranked.append(results_pb2.GymnastRanking(
                        position=pos,
                        name=name,
                        club=club,
                        db_score=score.db,
                        da_score=score.da,
                        artistic_scores=list(score.a),
                        execution_scores=list(score.e),
                        deduction=score.desc,
                        total=score.total,
                    ))

                categories.append(results_pb2.CategoryRanking(
                    category=cat_name,
                    gymnasts=ranked,
                ))

            return results_pb2.ChampionshipRankingResponse(
                categories=categories,
            )

        except grpc.RpcError as e:
            log.error("ChampionshipRanking failed: %s", e)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return results_pb2.ChampionshipRankingResponse()

    # ─── getDayRanking ────────────────────────────────────────
    def GetDayRanking(self, request, context):
        log.info(
            "GetDayRanking: %s/%s",
            request.championship_id, request.category,
        )
        try:
            # 1. Get scores
            scores_resp = fetch_final_results(
                request.championship_id, request.category,
            )
            if scores_resp is None:
                context.set_code(grpc.StatusCode.UNAVAILABLE)
                context.set_details(
                    "scoring-service unavailable — cannot retrieve scores"
                )
                return results_pb2.GetDayRankingResponse()

            # 2. Get roster info (fallback to empty)
            gym_map = fetch_gymnast_map(
                request.championship_id, request.category,
            )

            # 3. Sort by total descending
            sorted_scores = rank_scores(scores_resp.gymnasts)

            # 4. Build ranked list, mark top 8
            gymnasts = []
            for pos, score in enumerate(sorted_scores, start=1):
                name, club, _ = merge_with_roster(score, gym_map)
                gymnasts.append(results_pb2.DayGymnastRanking(
                    position=pos,
                    name=name,
                    club=club,
                    total=score.total,
                    is_top_8=(pos <= 8),
                ))

            return results_pb2.GetDayRankingResponse(gymnasts=gymnasts)

        except grpc.RpcError as e:
            log.error("GetDayRanking failed: %s", e)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return results_pb2.GetDayRankingResponse()

    # ─── exportReport ─────────────────────────────────────────
    def ExportReport(self, request, context):
        log.info(
            "ExportReport: %s scope=%s format=%s",
            request.championship_id, request.scope, request.report_format,
        )
        try:
            # 1. Get all categories
            cat_names = fetch_categories(request.championship_id)
            if not cat_names:
                context.set_code(grpc.StatusCode.UNAVAILABLE)
                context.set_details(
                    "roster-service unavailable — cannot retrieve categories"
                )
                return results_pb2.ExportReportResponse()

            # 2. Build report data: {category: [row_dict, …]}
            report_data = {}
            for cat_name in cat_names:
                scores_resp = fetch_final_results(
                    request.championship_id, cat_name,
                )
                if scores_resp is None:
                    log.warning(
                        "Skipping category %s — scoring unavailable", cat_name,
                    )
                    continue

                gym_map = fetch_gymnast_map(
                    request.championship_id, cat_name,
                )

                # 4. Sort by total descending
                sorted_scores = rank_scores(scores_resp.gymnasts)
                report_data[cat_name] = build_report_rows(
                    sorted_scores, gym_map,
                )

            # 3. Generate file
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

            if request.report_format == results_pb2.REPORT_FORMAT_XLSX:
                file_bytes = generate_xlsx(
                    request.championship_id, report_data,
                )
                filename = (
                    f"Resultados_{request.championship_id}_{timestamp}.xlsx"
                )
            elif request.report_format == results_pb2.REPORT_FORMAT_PDF:
                file_bytes = generate_pdf(
                    request.championship_id, report_data,
                )
                filename = (
                    f"Resultados_{request.championship_id}_{timestamp}.pdf"
                )
            else:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details(
                    f"Formato no soportado: {request.report_format}"
                )
                return results_pb2.ExportReportResponse()

            return results_pb2.ExportReportResponse(
                file_bytes=file_bytes,
                filename=filename,
            )

        except grpc.RpcError as e:
            log.error("ExportReport failed: %s", e)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return results_pb2.ExportReportResponse()


class HealthServicer(health_pb2_grpc.HealthServicer):
    """Standard gRPC health check servicer (compatible with grpc-health-probe)."""

    def Check(self, request, context):
        from config import KAFKA_ENABLED
        if KAFKA_ENABLED:
            try:
                from projection import database
                database().command("ping")
            except Exception as exc:
                log.error("Results projection database health check failed: %s", exc)
                return health_pb2.HealthCheckResponse(
                    status=health_pb2.HealthCheckResponse.NOT_SERVING
                )
        return health_pb2.HealthCheckResponse(
            status=health_pb2.HealthCheckResponse.SERVING
        )

    def Watch(self, request, context):
        yield health_pb2.HealthCheckResponse(
            status=health_pb2.HealthCheckResponse.SERVING
        )
