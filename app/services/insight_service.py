from __future__ import annotations

import logging
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.ids import derive_product_status, generate_id, utcnow
from app.models.business import Business
from app.models.insight import AIInsight
from app.models.invoice import Invoice
from app.models.product import Product
from app.models.stock_movement import StockMovement
from app.models.supplier import Supplier
from app.schemas.insight import AIInsightOut
from app.services.dashboard_bootstrap_service import generate_inventory_insights
from app.services.insight_engine import _out_last_days, _unit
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


def _detect_dead_stock(
    products: list[Product], movements: list[StockMovement], *, limit: int = 10
) -> list[dict[str, Any]]:
    """Same rule as insight_engine: high stock + weak 90-day outbound sales."""
    dead: list[tuple[float, Product, int]] = []
    for p in products:
        sold_90 = _out_last_days(movements, p.id, 90)
        if p.stock >= 20 and sold_90 < max(p.stock * 0.15, 5):
            blocked = float(p.stock) * float(p.purchase_price or 0)
            dead.append((blocked, p, sold_90))
    dead.sort(key=lambda x: x[0], reverse=True)
    rows: list[dict[str, Any]] = []
    for blocked, p, sold_90 in dead[:limit]:
        rows.append(
            {
                "name": p.name,
                "category": p.category,
                "stock": p.stock,
                "unit": _unit(p),
                "soldLast90Days": sold_90,
                "purchasePrice": float(p.purchase_price or 0),
                "blockedCapitalEur": round(blocked, 2),
            }
        )
    return rows


def build_business_context(db: Session, business: Business) -> dict[str, Any]:
    """Build inventory/invoice/insight context for OpenAI insights + chat."""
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
    # Need enough history for 90-day dead-stock / sales answers
    movements = list(
        db.scalars(
            select(StockMovement)
            .where(StockMovement.business_id == business.id)
            .order_by(StockMovement.date.desc())
            .limit(2000)
        ).all()
    )
    insight_rows = list(
        db.scalars(
            select(AIInsight)
            .where(AIInsight.business_id == business.id)
            .order_by(AIInsight.created_at.desc())
            .limit(40)
        ).all()
    )

    product_payload = []
    low_stock = []
    for p in products:
        status = derive_product_status(
            p.stock,
            low_threshold=settings.LOW_STOCK_THRESHOLD,
        )
        profit = float(p.selling_price) - float(p.purchase_price)
        margin = (
            (profit / float(p.purchase_price) * 100) if p.purchase_price else 0.0
        )
        sold_90 = _out_last_days(movements, p.id, 90)
        item = {
            "name": p.name,
            "category": p.category,
            "stock": p.stock,
            "unit": p.unit,
            "purchasePrice": p.purchase_price,
            "sellingPrice": p.selling_price,
            "profitPerUnit": round(profit, 2),
            "marginPercent": round(margin, 1),
            "status": status,
            "soldLast90Days": sold_90,
        }
        product_payload.append(item)
        if status in {"low_stock", "out_of_stock"}:
            low_stock.append(item)

    dead_stock = _detect_dead_stock(products, movements)
    current_insights = [
        {
            "type": row.type,
            "title": row.title,
            "description": row.description,
            "priority": row.priority,
        }
        for row in insight_rows
    ]
    insights_by_type: dict[str, list[dict[str, str]]] = {}
    for row in current_insights:
        insights_by_type.setdefault(str(row["type"]), []).append(
            {
                "title": str(row["title"]),
                "description": str(row["description"]),
                "priority": str(row["priority"]),
            }
        )

    return {
        "business_name": business.name,
        "business_category": business.category,
        "market": "Kosovo",
        "currency": "EUR",
        "low_stock_threshold": settings.LOW_STOCK_THRESHOLD,
        "product_count": len(products),
        "products": product_payload[:50],
        "low_stock_products": low_stock[:20],
        "dead_stock_products": dead_stock,
        "current_insights": current_insights,
        "insights_by_type": insights_by_type,
        "recent_stock_movements": [
            {
                "product": m.product_name,
                "quantity": m.quantity,
                "date": m.date.isoformat(),
                "type": m.type,
            }
            for m in movements[:40]
        ],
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
            "AI is active — Refresh insights will analyze your inventory."
            if settings.openai_enabled
            else (
                "AI is not configured. Add the API key in backend .env, set USE_MOCK_AI=false, then restart."
                if not key_set
                else "AI key is set but USE_MOCK_AI=true — set USE_MOCK_AI=false and restart."
            )
        ),
    }


async def ask_business_chat(db: Session, business: Business, question: str) -> dict[str, str]:
    question = (question or "").strip()
    if not question:
        raise ValueError("Question is required")
    context = build_business_context(db, business)
    openai = get_openai_service()
    if openai.enabled:
        answer = await openai.business_chat(context, question)
        return {"answer": answer, "source": "openai"}

    return {"answer": _local_business_chat_answer(context, question), "source": "local"}


def _local_business_chat_answer(context: dict[str, Any], question: str) -> str:
    q = question.lower()
    dead = list(context.get("dead_stock_products") or [])
    insight_dead = (context.get("insights_by_type") or {}).get("dead_stock") or []
    low = list(context.get("low_stock_products") or [])
    products = list(context.get("products") or [])

    asks_dead = bool(
        re.search(
            r"dead\s*stock|stok\s*i\s*vdekur|mall\s*q[eë]\s*rri|bllokon\s*kapital|"
            r"nuk\s*shitet|slow\s*moving|ku\s*kam\s*dead",
            q,
        )
    )
    asks_low = bool(re.search(r"low\s*stock|stok\s*i\s*ul[eë]t|mbaron|munges", q))
    asks_margin = bool(
        re.search(
            r"margin|profit|fitim|best\s*margin|highest\s*margin|"
            r"more\s*money|m[eë]\s*sjell|produktet?\s*m[eë]\s*mir[eë]",
            q,
        )
    )
    asks_order = bool(
        re.search(
            r"order|reorder|porosi|what\s*to\s*(buy|order)|this\s*week|"
            r"çfarë\s*duhet|furnizim",
            q,
        )
    )
    asks_losing = bool(re.search(r"los(e|ing)\s*money|humb\s*para|çfarë\s*produkt.*humb", q))

    # --- Best margin products ---
    if asks_margin or asks_losing:
        scored = sorted(
            [p for p in products if p.get("purchasePrice", 0) > 0],
            key=lambda p: p.get("marginPercent", 0),
            reverse=not asks_losing,
        )
        if scored:
            top = scored[:5]
            lines = [
                f"{i}. {p['name']} — margin {p['marginPercent']:.1f}%  "
                f"(buy €{p['purchasePrice']:.2f} → sell €{p.get('sellingPrice', 0):.2f}, "
                f"profit €{p.get('profitPerUnit', 0):.2f}/unit)"
                for i, p in enumerate(top, 1)
            ]
            label = "Lowest margin (losing money)" if asks_losing else "Best margin products"
            rec = (
                "Recommendation: Increase selling price or switch supplier for the low-margin items."
                if asks_losing
                else "Recommendation: Prioritize these in promotions and keep them well stocked."
            )
            return f"{label}:\n" + "\n".join(lines) + f"\n\n{rec}"
        return "No products with price data found. Please sync your inventory first."

    # --- What to order this week ---
    if asks_order:
        restock = [p for p in products if p.get("status") in {"low_stock", "out_of_stock"}]
        if restock:
            lines = [
                f"{i}. {p['name']} — stock: {p['stock']} {p.get('unit') or 'pcs'}"
                for i, p in enumerate(restock[:6], 1)
            ]
            return (
                "Items to reorder this week (low/out of stock):\n"
                + "\n".join(lines)
                + "\n\nRecommendation: Order enough to cover at least 2 weeks of sales."
            )
        return "All products are well stocked. No urgent orders needed this week."

    # --- Dead stock ---
    if asks_dead:
        if dead:
            lines = [
                f"{i}. {p['name']} — {p['stock']} {p.get('unit') or 'pcs'} "
                f"(90-day sales: {p['soldLast90Days']}, blocked capital €{p['blockedCapitalEur']:,.0f})"
                for i, p in enumerate(dead[:5], 1)
            ]
            return (
                "Dead stock (high stock, low sales in 90 days):\n"
                + "\n".join(lines)
                + "\n\nRecommendation: Do not reorder these SKUs. Offer a 10–15% discount or promotion to move them."
            )
        if insight_dead:
            return (
                insight_dead[0]["description"]
                + "\n\nRecommendation: See the Dead Stock Detection card in AI Insights."
            )
        return (
            "According to current data, no dead stock was found "
            "(no product with stock ≥20 and low sales in 90 days)."
        )

    # --- Low stock ---
    if asks_low and low:
        names = ", ".join(f"{p['name']} ({p['stock']})" for p in low[:5])
        return (
            f"Low / critical stock: {names}.\n"
            "Recommendation: Order soon to avoid losing sales."
        )

    # --- Generic fallback using product context ---
    if products:
        top_margin = max(products, key=lambda p: p.get("marginPercent", 0), default=None)
        if top_margin:
            return (
                f"Based on your inventory ({len(products)} products), "
                f"the best margin product is {top_margin['name']} "
                f"({top_margin['marginPercent']:.1f}% margin). "
                f"You have {len(low)} low-stock items and {len(dead)} dead-stock items. "
                f"Enable AI in settings for more detailed answers."
            )

    return "Not enough data to answer. Please sync products and try again."
