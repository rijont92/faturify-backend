from datetime import date, datetime, timezone

from fastapi import APIRouter, HTTPException, status
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.deps import CurrentBusiness, DbSession
from app.core.ids import derive_product_status
from app.models.insight import AIInsight
from app.models.invoice import Invoice
from app.models.product import Product
from app.models.stock_movement import StockMovement
from app.models.supplier import Supplier
from app.schemas.analytics import ReportDetailOut, ReportSummaryOut
from app.services.report_pdf_service import build_report_pdf

router = APIRouter(prefix="/reports", tags=["reports"])


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _build_summaries(db: DbSession, business_id: str) -> list[ReportSummaryOut]:
    settings = get_settings()
    products = db.scalars(select(Product).where(Product.business_id == business_id)).all()
    invoices = db.scalars(
        select(Invoice).where(
            Invoice.business_id == business_id,
            ~Invoice.id.like("PHIST-%"),
        )
    ).all()
    insights = db.scalars(select(AIInsight).where(AIInsight.business_id == business_id)).all()
    suppliers = db.scalars(select(Supplier).where(Supplier.business_id == business_id)).all()

    low = 0
    valuation = 0.0
    for p in products:
        valuation += p.stock * float(p.purchase_price or 0)
        st = derive_product_status(
            p.stock,
            low_threshold=settings.LOW_STOCK_THRESHOLD,
            expires_at=p.expires_at,
            expiry_warning_days=settings.EXPIRY_WARNING_DAYS,
        )
        if st in {"low_stock", "out_of_stock"}:
            low += 1

    invoice_total = sum(float(i.total) for i in invoices)
    confirmed = sum(1 for i in invoices if i.status == "confirmed")
    processed = sum(1 for i in invoices if i.status in {"processed", "confirmed"})

    generated = _now_iso()
    month_label = date.today().strftime("%B %Y")

    return [
        ReportSummaryOut(
            id="inventory-summary",
            title="Monthly inventory summary",
            description=f"Stock levels, low-stock SKUs, and purchase valuation for {month_label}.",
            generated_at=generated,
            summary={
                "products": len(products),
                "lowStockItems": low,
                "inventoryValueEur": round(valuation, 2),
            },
        ),
        ReportSummaryOut(
            id="invoice-processing",
            title="Invoice processing report",
            description="Extraction volume, confirmed stock updates, and invoice totals.",
            generated_at=generated,
            summary={
                "invoices": len(invoices),
                "processed": processed,
                "confirmed": confirmed,
                "totalValueEur": round(invoice_total, 2),
            },
        ),
        ReportSummaryOut(
            id="supplier-performance",
            title="Supplier performance",
            description="Orders and reliability from your supplier directory and invoices.",
            generated_at=generated,
            summary={
                "suppliers": len(suppliers),
                "avgReliability": round(
                    (sum(s.reliability for s in suppliers) / len(suppliers)) if suppliers else 0,
                    1,
                ),
                "totalOrders": sum(s.total_orders for s in suppliers),
            },
        ),
        ReportSummaryOut(
            id="ai-recommendations",
            title="AI recommendations log",
            description="Restock, expiry, and stock alerts for your current inventory.",
            generated_at=generated,
            summary={
                "insights": len(insights),
                "highPriority": sum(
                    1 for i in insights if i.priority in {"high", "critical"}
                ),
            },
        ),
    ]


def _build_report_detail(
    db: DbSession, business_id: str, report_id: str
) -> ReportDetailOut:
    summaries = {r.id: r for r in _build_summaries(db, business_id)}
    summary = summaries.get(report_id)
    if summary is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")

    details: dict = {}
    if report_id == "inventory-summary":
        settings = get_settings()
        products = db.scalars(
            select(Product).where(Product.business_id == business_id).order_by(Product.name)
        ).all()
        details["products"] = [
            {
                "id": p.id,
                "name": p.name,
                "category": p.category,
                "stock": p.stock,
                "purchasePrice": p.purchase_price,
                "sellingPrice": p.selling_price,
                "status": derive_product_status(
                    p.stock,
                    low_threshold=settings.LOW_STOCK_THRESHOLD,
                    expires_at=p.expires_at,
                    expiry_warning_days=settings.EXPIRY_WARNING_DAYS,
                ),
            }
            for p in products
        ]
    elif report_id == "invoice-processing":
        invoices = db.scalars(
            select(Invoice)
            .where(
                Invoice.business_id == business_id,
                ~Invoice.id.like("PHIST-%"),
            )
            .options(selectinload(Invoice.items))
            .order_by(Invoice.date.desc())
        ).all()
        details["invoices"] = [
            {
                "id": i.id,
                "supplier": i.supplier,
                "date": i.date.isoformat(),
                "total": i.total,
                "status": i.status,
                "lineItems": len(i.items),
            }
            for i in invoices
        ]
    elif report_id == "supplier-performance":
        suppliers = db.scalars(
            select(Supplier).where(Supplier.business_id == business_id).order_by(Supplier.name)
        ).all()
        details["suppliers"] = [
            {
                "id": s.id,
                "name": s.name,
                "contact": s.contact,
                "category": s.category,
                "totalOrders": s.total_orders,
                "reliability": s.reliability,
            }
            for s in suppliers
        ]
    elif report_id == "ai-recommendations":
        insights = db.scalars(
            select(AIInsight)
            .where(AIInsight.business_id == business_id)
            .order_by(AIInsight.created_at.desc())
        ).all()
        details["insights"] = [
            {
                "id": i.id,
                "type": i.type,
                "title": i.title,
                "description": i.description,
                "priority": i.priority,
            }
            for i in insights
        ]
    else:
        movements = db.scalar(
            select(func.count())
            .select_from(StockMovement)
            .where(StockMovement.business_id == business_id)
        )
        details["stockMovements"] = movements or 0

    return ReportDetailOut(
        id=summary.id,
        title=summary.title,
        description=summary.description,
        generated_at=summary.generated_at,
        summary=summary.summary,
        details=details,
    )


@router.get("", response_model=list[ReportSummaryOut])
def list_reports(db: DbSession, business: CurrentBusiness) -> list[ReportSummaryOut]:
    return _build_summaries(db, business.id)


@router.get("/{report_id}/pdf")
def download_report_pdf(
    report_id: str, db: DbSession, business: CurrentBusiness
) -> Response:
    detail = _build_report_detail(db, business.id, report_id)
    pdf_bytes = build_report_pdf(
        business_name=business.name,
        business_category=business.category,
        title=detail.title,
        description=detail.description,
        generated_at=detail.generated_at,
        summary=detail.summary,
        details=detail.details,
    )
    filename = f"{report_id}-{date.today().isoformat()}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )


@router.get("/{report_id}", response_model=ReportDetailOut)
def get_report(report_id: str, db: DbSession, business: CurrentBusiness) -> ReportDetailOut:
    return _build_report_detail(db, business.id, report_id)
