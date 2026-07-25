"""Generate downloadable PDF business reports."""

from __future__ import annotations

from io import BytesIO
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)


def build_report_pdf(
    *,
    business_name: str,
    title: str,
    description: str,
    generated_at: str,
    summary: dict[str, Any],
    details: dict[str, Any],
) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=title,
        author="Faturify",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Heading1"],
        fontSize=18,
        spaceAfter=6,
        textColor=colors.HexColor("#0f172a"),
    )
    subtitle_style = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["Normal"],
        fontSize=10,
        textColor=colors.HexColor("#475569"),
        spaceAfter=4,
    )
    section_style = ParagraphStyle(
        "Section",
        parent=styles["Heading2"],
        fontSize=12,
        spaceBefore=14,
        spaceAfter=8,
        textColor=colors.HexColor("#0f172a"),
    )
    body_style = ParagraphStyle(
        "Body",
        parent=styles["Normal"],
        fontSize=9,
        leading=12,
        alignment=TA_LEFT,
    )

    story: list = []
    story.append(Paragraph("Faturify Business Report", title_style))
    story.append(Paragraph(f"<b>{_escape(business_name)}</b>", subtitle_style))
    story.append(Paragraph(_escape(title), section_style))
    story.append(Paragraph(_escape(description), body_style))
    story.append(Paragraph(f"Generated: {_escape(generated_at)}", subtitle_style))
    story.append(Spacer(1, 8))

    story.append(Paragraph("Summary", section_style))
    summary_rows = [["Metric", "Value"]]
    for key, value in summary.items():
        label = _humanize(str(key))
        summary_rows.append([label, str(value)])
    story.append(_table(summary_rows, col_widths=[90 * mm, 70 * mm]))

    # Detail tables by report type
    if "products" in details and isinstance(details["products"], list):
        story.append(Paragraph("Inventory details", section_style))
        rows = [["Product", "Category", "Stock", "Purchase", "Selling", "Status"]]
        for p in details["products"]:
            rows.append(
                [
                    str(p.get("name", "")),
                    str(p.get("category", "")),
                    str(p.get("stock", "")),
                    f"€{float(p.get('purchasePrice', 0)):.2f}",
                    f"€{float(p.get('sellingPrice', 0)):.2f}",
                    str(p.get("status", "")).replace("_", " "),
                ]
            )
        story.append(
            _table(rows, col_widths=[42 * mm, 28 * mm, 18 * mm, 22 * mm, 22 * mm, 28 * mm])
        )

    if "invoices" in details and isinstance(details["invoices"], list):
        story.append(Paragraph("Invoice details", section_style))
        rows = [["Invoice", "Supplier", "Date", "Lines", "Total", "Status"]]
        for inv in details["invoices"]:
            rows.append(
                [
                    str(inv.get("id", "")),
                    str(inv.get("supplier", "")),
                    str(inv.get("date", "")),
                    str(inv.get("lineItems", "")),
                    f"€{float(inv.get('total', 0)):.2f}",
                    str(inv.get("status", "")),
                ]
            )
        story.append(
            _table(rows, col_widths=[38 * mm, 42 * mm, 24 * mm, 16 * mm, 22 * mm, 22 * mm])
        )

    if "suppliers" in details and isinstance(details["suppliers"], list):
        story.append(Paragraph("Supplier details", section_style))
        rows = [["Supplier", "Category", "Orders", "Reliability"]]
        for s in details["suppliers"]:
            rows.append(
                [
                    str(s.get("name", "")),
                    str(s.get("category", "") or "—"),
                    str(s.get("totalOrders", 0)),
                    f"{float(s.get('reliability', 0)):.0f}%",
                ]
            )
        story.append(_table(rows, col_widths=[70 * mm, 40 * mm, 25 * mm, 25 * mm]))

    if "insights" in details and isinstance(details["insights"], list):
        story.append(Paragraph("AI recommendations", section_style))
        rows = [["Priority", "Type", "Title", "Description"]]
        for insight in details["insights"]:
            rows.append(
                [
                    str(insight.get("priority", "")),
                    str(insight.get("type", "")).replace("_", " "),
                    Paragraph(_escape(str(insight.get("title", ""))), body_style),
                    Paragraph(_escape(str(insight.get("description", ""))), body_style),
                ]
            )
        story.append(_table(rows, col_widths=[22 * mm, 28 * mm, 40 * mm, 70 * mm]))

    story.append(Spacer(1, 16))
    story.append(
        Paragraph(
            "Generated by Faturify — inventory intelligence for your business.",
            subtitle_style,
        )
    )

    doc.build(story)
    return buffer.getvalue()


def _humanize(key: str) -> str:
    out = []
    for ch in key:
        if ch.isupper():
            out.append(" ")
            out.append(ch.lower())
        else:
            out.append(ch)
    return "".join(out).replace("_", " ").strip().capitalize()


def _escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _table(rows: list[list], col_widths: list[float] | None = None) -> Table:
    table = Table(rows, colWidths=col_widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                (
                    "ROWBACKGROUNDS",
                    (0, 1),
                    (-1, -1),
                    [colors.white, colors.HexColor("#f8fafc")],
                ),
            ]
        )
    )
    return table
