from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.ids import derive_product_status, generate_id, utcnow
from app.models.business import Business
from app.models.insight import AIInsight
from app.models.invoice import Invoice
from app.models.product import Product
from app.models.supplier import Supplier
from app.schemas.insight import AIInsightOut
from app.services.dashboard_bootstrap_service import generate_inventory_insights
from app.services.openai_service import InsightDTO, get_openai_service

logger = logging.getLogger(__name__)


def list_insights(db: Session, business_id: str) -> list[AIInsightOut]:
    rows = db.scalars(
        select(AIInsight)
        .where(AIInsight.business_id == business_id)
        .order_by(AIInsight.created_at.desc())
    ).all()
    return [
        AIInsightOut(
            id=row.id,
            type=row.type,  # type: ignore[arg-type]
            title=row.title,
            description=row.description,
            priority=row.priority,  # type: ignore[arg-type]
        )
        for row in rows
    ]


def build_business_context(db: Session, business: Business) -> dict[str, Any]:
    """Build inventory/invoice context sent to OpenAI for insights."""
    settings = get_settings()
    products = list(
        db.scalars(
            select(Product).where(Product.business_id == business.id).order_by(Product.name)
        ).all()
    )
    invoices = list(
        db.scalars(
            select(Invoice)
            .where(Invoice.business_id == business.id)
            .options(selectinload(Invoice.items))
            .order_by(Invoice.date.desc())
            .limit(15)
        ).all()
    )
    suppliers = list(
        db.scalars(select(Supplier).where(Supplier.business_id == business.id)).all()
    )

    product_payload = []
    low_stock = []
    for p in products:
        status = derive_product_status(
            p.stock,
            low_threshold=settings.LOW_STOCK_THRESHOLD,
            expires_at=p.expires_at,
            expiry_warning_days=settings.EXPIRY_WARNING_DAYS,
        )
        item = {
            "name": p.name,
            "category": p.category,
            "stock": p.stock,
            "unit": p.unit,
            "purchasePrice": p.purchase_price,
            "sellingPrice": p.selling_price,
            "status": status,
            "expiresAt": p.expires_at.isoformat() if p.expires_at else None,
        }
        product_payload.append(item)
        if status in {"low_stock", "out_of_stock", "expiring"}:
            low_stock.append(item)

    return {
        "business_name": business.name,
        "business_category": business.category,
        "market": "Kosovo",
        "currency": "EUR",
        "low_stock_threshold": settings.LOW_STOCK_THRESHOLD,
        "product_count": len(products),
        "products": product_payload[:40],
        "low_stock_products": low_stock[:20],
        "recent_invoices": [
            {
                "id": inv.id,
                "supplier": inv.supplier,
                "date": inv.date.isoformat(),
                "total": inv.total,
                "status": inv.status,
                "items": [
                    {"name": it.name, "quantity": it.quantity, "price": it.price}
                    for it in inv.items[:8]
                ],
            }
            for inv in invoices
        ],
        "suppliers": [
            {
                "name": s.name,
                "category": s.category,
                "totalOrders": s.total_orders,
                "reliability": s.reliability,
            }
            for s in suppliers
        ],
    }


def _persist_insight_dtos(
    db: Session, business_id: str, dtos: list[InsightDTO]
) -> list[AIInsightOut]:
    existing = db.scalars(select(AIInsight).where(AIInsight.business_id == business_id)).all()
    for row in existing:
        db.delete(row)

    for dto in dtos:
        db.add(
            AIInsight(
                id=generate_id("ins"),
                business_id=business_id,
                type=dto.type,
                title=dto.title,
                description=dto.description,
                priority=dto.priority,
                created_at=utcnow(),
            )
        )
    db.commit()
    return list_insights(db, business_id)


async def regenerate_insights(
    db: Session,
    business: Business,
    *,
    prefer_openai: bool = True,
) -> tuple[list[AIInsightOut], str]:
    """
    Regenerate insights for a business.
    Returns (insights, source) where source is 'openai' | 'local'.
    """
    context = build_business_context(db, business)
    products = list(
        db.scalars(select(Product).where(Product.business_id == business.id)).all()
    )

    if prefer_openai:
        openai = get_openai_service()
        if openai.enabled:
            try:
                dtos = await openai.generate_insights(context)
                # If OpenAI path returned mock fallback content due to API error,
                # generate_insights still returns DTOs — prefer treating non-empty as openai.
                if dtos:
                    insights = _persist_insight_dtos(db, business.id, dtos)
                    return insights, "openai"
            except Exception as exc:  # noqa: BLE001
                logger.warning("OpenAI insights failed, falling back to local: %s", exc)
                # Persist a clear local fallback rather than failing the whole request
                generate_inventory_insights(db, business.id, products)
                db.commit()
                insights = list_insights(db, business.id)
                return insights, "local"

    generate_inventory_insights(db, business.id, products)
    db.commit()
    return list_insights(db, business.id), "local"


def ai_status() -> dict[str, Any]:
    settings = get_settings()
    key_set = bool(settings.OPENAI_API_KEY.strip())
    return {
        "openaiConfigured": key_set,
        "openaiEnabled": settings.openai_enabled,
        "useMockAi": settings.USE_MOCK_AI,
        "model": settings.OPENAI_MODEL,
        "visionModel": settings.OPENAI_VISION_MODEL,
        "mode": "openai" if settings.openai_enabled else "local",
        "message": (
            "OpenAI is active — Refresh insights will call the API."
            if settings.openai_enabled
            else (
                "Add OPENAI_API_KEY and set USE_MOCK_AI=false in backend .env, then restart the API."
                if not key_set
                else "OPENAI_API_KEY is set but USE_MOCK_AI=true — set USE_MOCK_AI=false and restart."
            )
        ),
    }
