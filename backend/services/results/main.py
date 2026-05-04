"""
Results Service - gRPC Server
Publicación/privatización de resultados, rankings y exportación de reportes.
Spec v2 §5.5 — 7 métodos gRPC.
"""
import io
import os
import logging
from concurrent import futures
from datetime import datetime

import grpc
from dotenv import load_dotenv

# ── Proto stubs (generated) ──────────────────────────────────
from pb import results_pb2
from pb import results_pb2_grpc
from pb import scoring_pb2
from pb import scoring_pb2_grpc
from pb import roster_pb2
from pb import roster_pb2_grpc

# ── Export libraries ─────────────────────────────────────────
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("results-service")

# ── Environment ──────────────────────────────────────────────
GRPC_PORT = os.getenv("GRPC_PORT", "50054")
SCORING_HOST = os.getenv("SCORING_SERVICE_HOST", "scoring-service")
SCORING_PORT = os.getenv("SCORING_SERVICE_PORT", "50051")
ROSTER_HOST = os.getenv("ROSTER_SERVICE_HOST", "roster-service")
ROSTER_PORT = os.getenv("ROSTER_SERVICE_PORT", "50052")


# ═══════════════════════════════════════════════════════════════
#  gRPC Client helpers
# ═══════════════════════════════════════════════════════════════

def _scoring_stub():
    """Create a fresh ScoringService stub."""
    channel = grpc.insecure_channel(f"{SCORING_HOST}:{SCORING_PORT}")
    return scoring_pb2_grpc.ScoringServiceStub(channel), channel


def _roster_stub():
    """Create a fresh RosterService stub."""
    channel = grpc.insecure_channel(f"{ROSTER_HOST}:{ROSTER_PORT}")
    return roster_pb2_grpc.RosterServiceStub(channel), channel


def _build_gymnast_map(roster_stub, championship, category):
    """Fetch gymnasts from roster and return {rut: GymnastInfo} dict."""
    resp = roster_stub.GetGymnastsByCategory(
        roster_pb2.GetGymnastsByCategoryRequest(
            championship_id=championship,
            category=category,
        )
    )
    return {g.gymnast_rut: g for g in resp.gymnasts}


# ═══════════════════════════════════════════════════════════════
#  ResultsService Servicer
# ═══════════════════════════════════════════════════════════════

class ResultsServiceServicer(results_pb2_grpc.ResultsServiceServicer):
    """Implementación del contrato gRPC result-service (spec v2 §5.5)."""

    # ─── healthCheck ──────────────────────────────────────────
    def HealthCheck(self, request, context):
        log.info("HealthCheck requested")
        return results_pb2.HealthCheckResponse(
            status="healthy",
            service="results-service"
        )

    # ─── publishOneScore ──────────────────────────────────────
    def PublishOneScore(self, request, context):
        log.info("PublishOneScore: %s/%s/%s",
                 request.championship, request.category, request.gymnast_rut)
        try:
            stub, ch = _scoring_stub()
            stub.SetPublicGymnast(
                scoring_pb2.SetPublicGymnastRequest(
                    championship=request.championship,
                    category=request.category,
                    gymnast_rut=request.gymnast_rut,
                )
            )
            ch.close()
            return results_pb2.PublishOneResponse(ok=True)
        except grpc.RpcError as e:
            log.error("PublishOneScore failed: %s", e)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return results_pb2.PublishOneResponse(ok=False)

    # ─── privateOneScore ──────────────────────────────────────
    def PrivateOneScore(self, request, context):
        log.info("PrivateOneScore: %s/%s/%s",
                 request.championship, request.category, request.gymnast_rut)
        try:
            stub, ch = _scoring_stub()
            stub.SetPrivateGymnast(
                scoring_pb2.SetPrivateGymnastRequest(
                    championship=request.championship,
                    category=request.category,
                    gymnast_rut=request.gymnast_rut,
                )
            )
            ch.close()
            return results_pb2.PrivateOneResponse(ok=True)
        except grpc.RpcError as e:
            log.error("PrivateOneScore failed: %s", e)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return results_pb2.PrivateOneResponse(ok=False)

    # ─── publishAllScores ─────────────────────────────────────
    def PublishAllScores(self, request, context):
        log.info("PublishAllScores: %s", request.championship)
        try:
            stub, ch = _scoring_stub()
            resp = stub.SetPublicAllGymnasts(
                scoring_pb2.SetPublicAllGymnastsRequest(
                    championship=request.championship,
                )
            )
            ch.close()
            return results_pb2.PublishAllResponse(ok=resp.ok, affected=0)
        except grpc.RpcError as e:
            log.error("PublishAllScores failed: %s", e)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return results_pb2.PublishAllResponse(ok=False, affected=0)

    # ─── publishCategoryScores ────────────────────────────────
    def PublishCategoryScores(self, request, context):
        log.info("PublishCategoryScores: %s/%s",
                 request.championship, request.category)
        try:
            # 1. Get public scores from scoring-service
            s_stub, s_ch = _scoring_stub()
            public_resp = s_stub.GetPublicResults(
                scoring_pb2.GetPublicResultsRequest(
                    championship=request.championship,
                    category=request.category,
                )
            )
            s_ch.close()

            # 2. Get gymnast info from roster-service
            r_stub, r_ch = _roster_stub()
            gym_map = _build_gymnast_map(
                r_stub, request.championship, request.category
            )
            r_ch.close()

            # 3. Merge and build response
            gymnasts = []
            for score in public_resp.scores:
                info = gym_map.get(score.gymnast_rut)
                gymnasts.append(results_pb2.PublicGymnastScore(
                    name=info.name if info else score.gymnast_rut,
                    club=info.club if info else "",
                    order=info.order if info else 0,
                    db=score.db,
                    da=score.da,
                    descuento=score.descuento,
                    total=score.total,
                ))

            return results_pb2.PublishCategoryResponse(gymnasts=gymnasts)

        except grpc.RpcError as e:
            log.error("PublishCategoryScores failed: %s", e)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return results_pb2.PublishCategoryResponse()

    # ─── championshipRanking ──────────────────────────────────
    def ChampionshipRanking(self, request, context):
        log.info("ChampionshipRanking: %s", request.championship)
        try:
            # 1. Get all categories from roster-service
            r_stub, r_ch = _roster_stub()
            cat_resp = r_stub.GetCategoriesByChampionship(
                roster_pb2.GetCategoriesByChampionshipRequest(
                    championship_id=request.championship,
                )
            )

            s_stub, s_ch = _scoring_stub()

            categories = []
            for cat_name in cat_resp.categories:
                # 2. Get all scores for the category
                scores_resp = s_stub.GetFinalResults(
                    scoring_pb2.GetFinalResultsRequest(
                        championship=request.championship,
                        category=cat_name,
                    )
                )

                # 3. Get gymnast info
                gym_map = _build_gymnast_map(
                    r_stub, request.championship, cat_name
                )

                # 4. Rank by total descending
                sorted_scores = sorted(
                    scores_resp.scores,
                    key=lambda s: s.total,
                    reverse=True,
                )

                ranked = []
                for pos, score in enumerate(sorted_scores, start=1):
                    info = gym_map.get(score.gymnast_rut)
                    ranked.append(results_pb2.RankedGymnast(
                        position=pos,
                        name=info.name if info else score.gymnast_rut,
                        club=info.club if info else "",
                        db=score.db,
                        da=score.da,
                        a=list(score.a),
                        e=list(score.e),
                        descuento=score.descuento,
                        total=score.total,
                    ))

                categories.append(results_pb2.CategoryRanking(
                    category=cat_name,
                    gymnasts=ranked,
                ))

            r_ch.close()
            s_ch.close()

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
        log.info("GetDayRanking: %s/%s",
                 request.championship, request.category)
        try:
            # 1. Get scores
            s_stub, s_ch = _scoring_stub()
            scores_resp = s_stub.GetFinalResults(
                scoring_pb2.GetFinalResultsRequest(
                    championship=request.championship,
                    category=request.category,
                )
            )
            s_ch.close()

            # 2. Get gymnast info
            r_stub, r_ch = _roster_stub()
            gym_map = _build_gymnast_map(
                r_stub, request.championship, request.category
            )
            r_ch.close()

            # 3. Sort by total descending
            sorted_scores = sorted(
                scores_resp.scores,
                key=lambda s: s.total,
                reverse=True,
            )

            # 4. Build ranked list, mark top 8
            gymnasts = []
            for pos, score in enumerate(sorted_scores, start=1):
                info = gym_map.get(score.gymnast_rut)
                gymnasts.append(results_pb2.DayRankedGymnast(
                    position=pos,
                    name=info.name if info else score.gymnast_rut,
                    club=info.club if info else "",
                    total=score.total,
                    is_top8=(pos <= 8),
                ))

            return results_pb2.DayRankingResponse(gymnasts=gymnasts)

        except grpc.RpcError as e:
            log.error("GetDayRanking failed: %s", e)
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(str(e))
            return results_pb2.DayRankingResponse()

    # ─── exportReport ─────────────────────────────────────────
    def ExportReport(self, request, context):
        log.info("ExportReport: %s scope=%s format=%s",
                 request.championship, request.scope, request.format)
        try:
            # Gather data based on scope
            r_stub, r_ch = _roster_stub()
            s_stub, s_ch = _scoring_stub()

            if request.scope == "day":
                # For "day" scope, we'd need category info.
                # Currently the spec doesn't send category in ExportReport,
                # so we export all categories (same as championship).
                pass

            # Get all categories
            cat_resp = r_stub.GetCategoriesByChampionship(
                roster_pb2.GetCategoriesByChampionshipRequest(
                    championship_id=request.championship,
                )
            )

            # Build data structure: {category: [(pos, name, club, db, da, desc, total)]}
            report_data = {}
            for cat_name in cat_resp.categories:
                scores_resp = s_stub.GetFinalResults(
                    scoring_pb2.GetFinalResultsRequest(
                        championship=request.championship,
                        category=cat_name,
                    )
                )
                gym_map = _build_gymnast_map(
                    r_stub, request.championship, cat_name
                )

                sorted_scores = sorted(
                    scores_resp.scores,
                    key=lambda s: s.total,
                    reverse=True,
                )

                rows = []
                for pos, score in enumerate(sorted_scores, start=1):
                    info = gym_map.get(score.gymnast_rut)
                    rows.append({
                        "position": pos,
                        "name": info.name if info else score.gymnast_rut,
                        "club": info.club if info else "",
                        "db": score.db,
                        "da": score.da,
                        "a": list(score.a),
                        "e": list(score.e),
                        "descuento": score.descuento,
                        "total": score.total,
                    })
                report_data[cat_name] = rows

            r_ch.close()
            s_ch.close()

            # Generate file
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

            if request.format == "xlsx":
                file_bytes = self._generate_xlsx(
                    request.championship, report_data
                )
                filename = f"Resultados_{request.championship}_{timestamp}.xlsx"
            elif request.format == "pdf":
                file_bytes = self._generate_pdf(
                    request.championship, report_data
                )
                filename = f"Resultados_{request.championship}_{timestamp}.pdf"
            else:
                context.set_code(grpc.StatusCode.INVALID_ARGUMENT)
                context.set_details(f"Formato no soportado: {request.format}")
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

    # ═══════════════════════════════════════════════════════════
    #  Export helpers
    # ═══════════════════════════════════════════════════════════

    @staticmethod
    def _generate_xlsx(championship, report_data):
        """Generate an Excel file with one sheet per category."""
        wb = Workbook()
        # Remove default sheet
        wb.remove(wb.active)

        # Styles
        header_font = Font(name="Calibri", bold=True, size=11, color="FFFFFF")
        header_fill = PatternFill(
            start_color="2B3E50", end_color="2B3E50", fill_type="solid"
        )
        header_alignment = Alignment(horizontal="center", vertical="center")
        cell_alignment = Alignment(horizontal="center", vertical="center")
        thin_border = Border(
            left=Side(style="thin"),
            right=Side(style="thin"),
            top=Side(style="thin"),
            bottom=Side(style="thin"),
        )
        title_font = Font(name="Calibri", bold=True, size=14, color="2B3E50")

        for cat_name, rows in report_data.items():
            # Sheet name max 31 chars
            sheet_name = cat_name[:31]
            ws = wb.create_sheet(title=sheet_name)

            # Title row
            ws.merge_cells("A1:H1")
            title_cell = ws["A1"]
            title_cell.value = f"Rítmica Chile — {championship}"
            title_cell.font = title_font
            title_cell.alignment = Alignment(horizontal="center")

            ws.merge_cells("A2:H2")
            sub_cell = ws["A2"]
            sub_cell.value = f"Categoría: {cat_name}"
            sub_cell.font = Font(name="Calibri", bold=True, size=11)
            sub_cell.alignment = Alignment(horizontal="center")

            # Headers
            headers = ["Pos", "Nombre", "Club", "DB", "DA", "Desc", "Total"]
            header_row = 4
            for col_idx, header in enumerate(headers, start=1):
                cell = ws.cell(row=header_row, column=col_idx, value=header)
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = header_alignment
                cell.border = thin_border

            # Data rows
            for row_idx, row_data in enumerate(rows, start=header_row + 1):
                values = [
                    row_data["position"],
                    row_data["name"],
                    row_data["club"],
                    row_data["db"],
                    row_data["da"],
                    row_data["descuento"],
                    row_data["total"],
                ]
                for col_idx, val in enumerate(values, start=1):
                    cell = ws.cell(row=row_idx, column=col_idx, value=val)
                    cell.alignment = cell_alignment
                    cell.border = thin_border

            # Column widths
            ws.column_dimensions["A"].width = 6
            ws.column_dimensions["B"].width = 30
            ws.column_dimensions["C"].width = 25
            ws.column_dimensions["D"].width = 10
            ws.column_dimensions["E"].width = 10
            ws.column_dimensions["F"].width = 10
            ws.column_dimensions["G"].width = 12

        # Write to bytes
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    @staticmethod
    def _generate_pdf(championship, report_data):
        """Generate a PDF file with institutional header."""
        buf = io.BytesIO()
        doc = SimpleDocTemplate(
            buf,
            pagesize=letter,
            topMargin=1.5 * cm,
            bottomMargin=1.5 * cm,
            leftMargin=1.5 * cm,
            rightMargin=1.5 * cm,
        )

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "RitmicaTitle",
            parent=styles["Title"],
            fontSize=18,
            textColor=colors.HexColor("#2B3E50"),
            spaceAfter=6,
        )
        subtitle_style = ParagraphStyle(
            "RitmicaSubtitle",
            parent=styles["Heading2"],
            fontSize=12,
            textColor=colors.HexColor("#555555"),
            spaceAfter=12,
        )
        category_style = ParagraphStyle(
            "CategoryTitle",
            parent=styles["Heading3"],
            fontSize=14,
            textColor=colors.HexColor("#2B3E50"),
            spaceBefore=16,
            spaceAfter=8,
        )

        elements = []

        # ── Institutional header ──
        elements.append(Paragraph("Rítmica Chile", title_style))
        elements.append(Paragraph(
            f"Resultados Oficiales — {championship}", subtitle_style
        ))
        elements.append(Paragraph(
            f"Generado: {datetime.now().strftime('%d/%m/%Y %H:%M')}",
            styles["Normal"],
        ))
        elements.append(Spacer(1, 12))

        for cat_name, rows in report_data.items():
            elements.append(Paragraph(f"Categoría: {cat_name}", category_style))

            # Table
            table_data = [["Pos", "Nombre", "Club", "DB", "DA", "Desc", "Total"]]
            for row_data in rows:
                table_data.append([
                    str(row_data["position"]),
                    row_data["name"],
                    row_data["club"],
                    f"{row_data['db']:.2f}",
                    f"{row_data['da']:.2f}",
                    f"{row_data['descuento']:.2f}",
                    f"{row_data['total']:.2f}",
                ])

            col_widths = [30, 150, 110, 50, 50, 50, 60]
            t = Table(table_data, colWidths=col_widths)
            t.setStyle(TableStyle([
                # Header
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2B3E50")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 9),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                # Body
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 1), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                # Alternating rows
                ("ROWBACKGROUNDS", (0, 1), (-1, -1),
                 [colors.white, colors.HexColor("#F2F4F6")]),
            ]))

            elements.append(t)
            elements.append(Spacer(1, 16))

        doc.build(elements)
        return buf.getvalue()


# ═══════════════════════════════════════════════════════════════
#  Server bootstrap
# ═══════════════════════════════════════════════════════════════

def serve():
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    results_pb2_grpc.add_ResultsServiceServicer_to_server(
        ResultsServiceServicer(), server
    )

    server.add_insecure_port(f"[::]:{GRPC_PORT}")
    server.start()

    log.info(
        "Results gRPC server running on :%s  |  "
        "scoring=%s:%s  roster=%s:%s",
        GRPC_PORT, SCORING_HOST, SCORING_PORT, ROSTER_HOST, ROSTER_PORT,
    )

    server.wait_for_termination()


if __name__ == "__main__":
    serve()