from datetime import date

from fastapi import APIRouter
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.deps import CurrentBusiness, DbSession
from app.core.ids import derive_product_status
from app.models.insight import AIInsight
from app.models.invoice import Invoice
from app.models.product import Product
from app.schemas.analytics import DashboardStatsOut
from app.services.dashboard_bootstrap_service import bootstrap_dashboard_data

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _ensure_overview_data(db: DbSession, business_id: str) -> None:
    """Lazy-fill invoices/insights/movements when inventory exists but overview is empty."""
    product_count = db.scalar(
        select(func.count()).select_from(Product).where(Product.business_id == business_id)
    ) or 0
    if product_count == 0:
        return

    invoice_count = db.scalar(
        select(func.count()).select_from(Invoice).where(Invoice.business_id == business_id)
    ) or 0
    insight_count = db.scalar(
        select(func.count()).select_from(AIInsight).where(AIInsight.business_id == business_id)
    ) or 0

    if invoice_count == 0 or insight_count == 0:
        bootstrap_dashboard_data(
            db,
            business_id,
            refresh_insights=insight_count == 0,
        )


@router.get("/stats", response_model=DashboardStatsOut)
def get_dashboard_stats(db: DbSession, business: CurrentBusiness) -> DashboardStatsOut:
    _ensure_overview_data(db, business.id)

    settings = get_settings()
    total_products = db.scalar(
        select(func.count()).select_from(Product).where(Product.business_id == business.id)
    ) or 0

    todays_invoices = db.scalar(
        select(func.count())
        .select_from(Invoice)
        .where(
            Invoice.business_id == business.id,
            Invoice.date == date.today(),
            ~Invoice.id.like("PHIST-%"),
        )
    ) or 0

    products = db.scalars(select(Product).where(Product.business_id == business.id)).all()
    low_stock_items = 0
    for product in products:
        status_value = derive_product_status(
            product.stock,
            low_threshold=settings.LOW_STOCK_THRESHOLD,
            expires_at=product.expires_at,
            expiry_warning_days=settings.EXPIRY_WARNING_DAYS,
        )
        if status_value in {"low_stock", "out_of_stock"}:
            low_stock_items += 1

    ai_alerts = db.scalar(
        select(func.count())
        .select_from(AIInsight)
        .where(
            AIInsight.business_id == business.id,
            AIInsight.priority.in_(["high", "critical"]),
        )
    ) or 0

    return DashboardStatsOut(
        total_products=total_products,
        todays_invoices=todays_invoices,
        low_stock_items=low_stock_items,
        ai_alerts=ai_alerts,
    )


@router.post("/bootstrap")
def bootstrap_dashboard(db: DbSession, business: CurrentBusiness) -> dict:
    """Force-refresh insights and ensure invoices/movements for this business."""
    result = bootstrap_dashboard_data(db, business.id, refresh_insights=True)
    return {"ok": True, **result}
