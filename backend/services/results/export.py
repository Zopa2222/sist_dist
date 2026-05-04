"""
Results Service — Export Helpers
Generate XLSX and PDF reports from ranking data.
"""
import io
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import cm
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle


def generate_xlsx(championship, report_data):
    """
    Generate an Excel file with one sheet per category.

    Parameters
    ----------
    championship : str
        Championship name (used in title row).
    report_data : dict[str, list[dict]]
        {category_name: [row_dict, …]} where each row_dict contains
        position, name, club, db, da, descuento, total.

    Returns
    -------
    bytes
        Raw XLSX file content.
    """
    wb = Workbook()
    wb.remove(wb.active)

    # ── Styles ────────────────────────────────────────────────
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

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generate_pdf(championship, report_data):
    """
    Generate a PDF file with institutional header.

    Parameters
    ----------
    championship : str
        Championship name.
    report_data : dict[str, list[dict]]
        Same structure as generate_xlsx.

    Returns
    -------
    bytes
        Raw PDF file content.
    """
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

    # ── Institutional header ──────────────────────────────────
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
