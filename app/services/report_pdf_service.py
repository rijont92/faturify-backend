"""Generate polished downloadable PDF business reports with Faturify branding."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

# Brand palette
BRAND = colors.HexColor("#0f172a")
BRAND_MUTED = colors.HexColor("#475569")
BRAND_SOFT = colors.HexColor("#f1f5f9")
BRAND_LINE = colors.HexColor("#e2e8f0")
BRAND_ACCENT = colors.HexColor("#0ea5e9")
BRAND_HEADER = colors.HexColor("#0f172a")
BRAND_WHITE = colors.white
ROW_ALT = colors.HexColor("#f8fafc")

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
LOGO_CANDIDATES = [
    ASSETS_DIR / "faturify-logo.png",
    ASSETS_DIR / "faturify-icon.png",
    Path(__file__).resolve().parents[2] / "frontend" / "public" / "faturify-logo.png",
]


def _logo_path() -> Path | None:
    for path in LOGO_CANDIDATES:
        if path.is_file():
            return path
    return None


def build_report_pdf(
    *,
    business_name: str,
    title: str,
    description: str,
    generated_at: str,
    summary: dict[str, Any],
    details: dict[str, Any],
    business_category: str | None = None,
) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=14 * mm,
        bottomMargin=16 * mm,
        title=title,
        author="Faturify",
    )

    styles = getSampleStyleSheet()
    brand_style = ParagraphStyle(
        "Brand",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=11,
        textColor=BRAND,
        leading=14,
    )
    tagline_style = ParagraphStyle(
        "Tagline",
        parent=styles["Normal"],
        fontSize=8,
        textColor=BRAND_MUTED,
        leading=10,
    )
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=18,
        leading=22,
        textColor=BRAND,
        spaceBefore=4,
        spaceAfter=4,
    )
    subtitle_style = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["Normal"],
        fontSize=9,
        leading=12,
        textColor=BRAND_MUTED,
        spaceAfter=2,
    )
    meta_style = ParagraphStyle(
        "Meta",
        parent=styles["Normal"],
        fontSize=8,
        textColor=BRAND_MUTED,
        alignment=TA_RIGHT,
    )
    section_style = ParagraphStyle(
        "Section",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=11,
        spaceBefore=14,
        spaceAfter=8,
        textColor=BRAND,
    )
    body_style = ParagraphStyle(
        "Body",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=11,
        alignment=TA_LEFT,
        textColor=BRAND,
    )
    kpi_label_style = ParagraphStyle(
        "KpiLabel",
        parent=styles["Normal"],
        fontSize=7.5,
        textColor=BRAND_MUTED,
        alignment=TA_CENTER,
        leading=9,
    )
    kpi_value_style = ParagraphStyle(
        "KpiValue",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=12,
        textColor=BRAND,
        alignment=TA_CENTER,
        leading=14,
        spaceBefore=2,
    )
    footer_style = ParagraphStyle(
        "Footer",
        parent=styles["Normal"],
        fontSize=7.5,
        textColor=BRAND_MUTED,
        alignment=TA_CENTER,
    )

    story: list = []

    # --- Header with logo ---
    logo = _logo_path()
    left_cell: list = []
    if logo is not None:
        try:
            # Logo aspect ~ 3.6:1
            img = Image(str(logo), width=40 * mm, height=11 * mm)
            left_cell.append(img)
        except Exception:
            left_cell.append(Paragraph("Faturify", brand_style))
    else:
        left_cell.append(Paragraph("Faturify", brand_style))
    left_cell.append(Spacer(1, 2))
    left_cell.append(Paragraph("Invoice intelligence for SMBs", tagline_style))

    generated_label = _format_generated(generated_at)
    right_cell = [
        Paragraph(f"<b>{_escape(business_name)}</b>", brand_style),
        Paragraph(
            _escape(business_category or "Business report"),
            tagline_style,
        ),
        Spacer(1, 4),
        Paragraph(f"Generated<br/>{_escape(generated_label)}", meta_style),
    ]

    header = Table(
        [[left_cell, right_cell]],
        colWidths=[95 * mm, 75 * mm],
    )
    header.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    story.append(header)
    story.append(Spacer(1, 6))
    story.append(
        HRFlowable(
            width="100%",
            thickness=1.5,
            color=BRAND_ACCENT,
            spaceBefore=0,
            spaceAfter=10,
        )
    )

    story.append(Paragraph(_escape(title), title_style))
    story.append(Paragraph(_escape(description), subtitle_style))
    story.append(Spacer(1, 8))

    # --- KPI summary cards ---
    story.append(Paragraph("Key metrics", section_style))
    kpi_cells = []
    for key, value in summary.items():
        label = _humanize(str(key))
        display = _format_summary_value(key, value)
        cell = [
            Paragraph(_escape(label), kpi_label_style),
            Paragraph(_escape(display), kpi_value_style),
        ]
        kpi_cells.append(cell)

    if kpi_cells:
        # 2–4 cards in a row
        n = len(kpi_cells)
        col_w = 170 * mm / max(n, 1)
        kpi_table = Table([kpi_cells], colWidths=[col_w] * n)
        kpi_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), BRAND_SOFT),
                    ("BOX", (0, 0), (-1, -1), 0.6, BRAND_LINE),
                    ("INNERGRID", (0, 0), (-1, -1), 0.4, BRAND_LINE),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("TOPPADDING", (0, 0), (-1, -1), 10),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ]
            )
        )
        story.append(kpi_table)

    # --- Detail sections ---
    if "products" in details and isinstance(details["products"], list):
        story.append(Paragraph("Inventory details", section_style))
        rows: list[list] = [
            ["Product", "Category", "Stock", "Purchase", "Selling", "Status"]
        ]
        for p in details["products"]:
            rows.append(
                [
                    Paragraph(_escape(str(p.get("name", ""))), body_style),
                    str(p.get("category", "")),
                    str(p.get("stock", "")),
                    f"€{float(p.get('purchasePrice', 0)):.2f}",
                    f"€{float(p.get('sellingPrice', 0)):.2f}",
                    _status_label(str(p.get("status", ""))),
                ]
            )
        story.append(
            _data_table(
                rows,
                col_widths=[42 * mm, 28 * mm, 16 * mm, 22 * mm, 22 * mm, 30 * mm],
            )
        )

    if "invoices" in details and isinstance(details["invoices"], list):
        story.append(Paragraph("Invoice details", section_style))
        rows = [["Invoice", "Supplier", "Date", "Lines", "Total", "Status"]]
        for inv in details["invoices"]:
            # Hide internal PHIST seed invoices if any slip through
            inv_id = str(inv.get("id", ""))
            if inv_id.startswith("PHIST-"):
                continue
            rows.append(
                [
                    Paragraph(_escape(inv_id), body_style),
                    Paragraph(_escape(str(inv.get("supplier", ""))), body_style),
                    str(inv.get("date", "")),
                    str(inv.get("lineItems", "")),
                    f"€{float(inv.get('total', 0)):.2f}",
                    str(inv.get("status", "")).capitalize(),
                ]
            )
        if len(rows) > 1:
            story.append(
                _data_table(
                    rows,
                    col_widths=[36 * mm, 42 * mm, 24 * mm, 14 * mm, 22 * mm, 22 * mm],
                )
            )

    if "suppliers" in details and isinstance(details["suppliers"], list):
        story.append(Paragraph("Supplier details", section_style))
        rows = [["Supplier", "Category", "Orders", "Reliability"]]
        for s in details["suppliers"]:
            rows.append(
                [
                    Paragraph(_escape(str(s.get("name", ""))), body_style),
                    str(s.get("category", "") or "—"),
                    str(s.get("totalOrders", 0)),
                    f"{float(s.get('reliability', 0)):.0f}%",
                ]
            )
        story.append(
            _data_table(rows, col_widths=[70 * mm, 42 * mm, 24 * mm, 24 * mm])
        )

    if "insights" in details and isinstance(details["insights"], list):
        story.append(Paragraph("AI recommendations", section_style))
        for insight in details["insights"]:
            priority = str(insight.get("priority", "")).upper()
            itype = str(insight.get("type", "")).replace("_", " ").title()
            block = [
                Paragraph(
                    f"<b>{_escape(str(insight.get('title', '')))}</b>"
                    f"&nbsp;&nbsp;<font color='#64748b' size='7'>"
                    f"{_escape(priority)} · {_escape(itype)}</font>",
                    body_style,
                ),
                Paragraph(
                    _escape(str(insight.get("description", ""))).replace("\n", "<br/>"),
                    body_style,
                ),
                Spacer(1, 4),
                HRFlowable(
                    width="100%",
                    thickness=0.4,
                    color=BRAND_LINE,
                    spaceBefore=2,
                    spaceAfter=6,
                ),
            ]
            story.append(KeepTogether(block))

    story.append(Spacer(1, 18))
    story.append(
        HRFlowable(
            width="100%",
            thickness=0.6,
            color=BRAND_LINE,
            spaceBefore=4,
            spaceAfter=8,
        )
    )
    story.append(
        Paragraph(
            "Generated by <b>Faturify</b> — inventory &amp; invoice intelligence for Kosovo SMBs.",
            footer_style,
        )
    )

    def _on_page(canvas, doc_):  # noqa: ANN001
        canvas.saveState()
        page_w, _ = A4
        canvas.setStrokeColor(BRAND_LINE)
        canvas.setLineWidth(0.4)
        canvas.line(16 * mm, 12 * mm, page_w - 16 * mm, 12 * mm)
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(BRAND_MUTED)
        canvas.drawString(16 * mm, 8 * mm, "Faturify Report")
        canvas.drawRightString(page_w - 16 * mm, 8 * mm, f"Page {doc_.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=_on_page, onLaterPages=_on_page)
    return buffer.getvalue()


def _format_generated(raw: str) -> str:
    try:
        # 2026-07-25T12:00:00+00:00 → readable
        if "T" in raw:
            date_part, time_part = raw.split("T", 1)
            time_part = time_part[:5]
            return f"{date_part} {time_part} UTC"
    except Exception:
        pass
    return raw


def _format_summary_value(key: str, value: Any) -> str:
    key_l = key.lower()
    if isinstance(value, (int, float)) and (
        "eur" in key_l or "value" in key_l or "total" in key_l
    ):
        if "reliability" in key_l:
            return f"{float(value):.1f}%"
        return f"€{float(value):,.2f}"
    if isinstance(value, float) and "reliability" in key_l:
        return f"{value:.1f}%"
    return str(value)


def _status_label(status: str) -> str:
    return status.replace("_", " ").title()


def _humanize(key: str) -> str:
    out: list[str] = []
    for ch in key:
        if ch.isupper():
            out.append(" ")
            out.append(ch.lower())
        else:
            out.append(ch)
    text = "".join(out).replace("_", " ").strip()
    # Prefer shorter KPI labels
    mapping = {
        "products": "Products",
        "low stock items": "Low stock",
        "inventory value eur": "Inventory value",
        "invoices": "Invoices",
        "processed": "Processed",
        "confirmed": "Confirmed",
        "total value eur": "Total value",
        "suppliers": "Suppliers",
        "avg reliability": "Avg reliability",
        "total orders": "Total orders",
        "insights": "Insights",
        "high priority": "High priority",
    }
    return mapping.get(text.lower(), text.capitalize())


def _escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _data_table(rows: list[list], col_widths: list[float] | None = None) -> Table:
    table = Table(rows, colWidths=col_widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), BRAND_HEADER),
                ("TEXTCOLOR", (0, 0), (-1, 0), BRAND_WHITE),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8),
                ("FONTSIZE", (0, 1), (-1, -1), 8),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("TEXTCOLOR", (0, 1), (-1, -1), BRAND),
                ("GRID", (0, 0), (-1, -1), 0.35, BRAND_LINE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                (
                    "ROWBACKGROUNDS",
                    (0, 1),
                    (-1, -1),
                    [BRAND_WHITE, ROW_ALT],
                ),
            ]
        )
    )
    return table
