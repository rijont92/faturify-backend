"""Deterministic rich inventory insights (stock, dead stock, expiry, profit, etc.)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.ids import generate_id, utcnow
from app.models.insight import AIInsight
from app.models.invoice import Invoice
from app.models.product import Product
from app.models.stock_movement import StockMovement
from app.models.supplier import Supplier


def _unit(p: Product) -> str:
    u = (p.unit or "").strip().lower()
    if not u or u in ("copë", "cope", "copë/ditë", "cope/dite"):
        return "pcs"
    if u == "qese":
        return "bags"
    if u == "shishe":
        return "bottles"
    if u == "kuti":
        return "boxes"
    return p.unit


def _avg_daily_out(
    movements: list[StockMovement], product_id: str, days: int = 14
) -> float:
    cutoff = date.today() - timedelta(days=days)
    total = 0
    for m in movements:
        if m.product_id == product_id and m.type == "out" and m.date >= cutoff:
            total += int(m.quantity or 0)
    return total / max(days, 1)


def _out_last_days(
    movements: list[StockMovement], product_id: str, days: int
) -> int:
    cutoff = date.today() - timedelta(days=days)
    return sum(
        int(m.quantity or 0)
        for m in movements
        if m.product_id == product_id and m.type == "out" and m.date >= cutoff
    )


def build_rich_insights(
    db: Session,
    business_id: str,
    products: list[Product],
) -> int:
    """Replace all insights with feature-complete local intelligence cards."""
    settings = get_settings()
    existing = db.scalars(select(AIInsight).where(AIInsight.business_id == business_id)).all()
    for row in existing:
        db.delete(row)

    if not products:
        return 0

    movements = list(
        db.scalars(
            select(StockMovement)
            .where(StockMovement.business_id == business_id)
            .order_by(StockMovement.date.desc())
        ).all()
    )
    invoices = list(
        db.scalars(
            select(Invoice)
            .where(Invoice.business_id == business_id)
            .options(selectinload(Invoice.items))
            .order_by(Invoice.date.desc())
            .limit(40)
        ).all()
    )
    suppliers = list(
        db.scalars(select(Supplier).where(Supplier.business_id == business_id)).all()
    )

    created = 0
    today = date.today()

    def add(itype: str, title: str, description: str, priority: str) -> None:
        nonlocal created
        db.add(
            AIInsight(
                id=generate_id("ins"),
                business_id=business_id,
                type=itype,
                title=title,
                description=description,
                priority=priority,
                created_at=utcnow(),
            )
        )
        created += 1

    # --- Feature 1: Smart Stock Prediction ---
    predictions: list[tuple[float, Product, float, int]] = []
    for p in products:
        daily = _avg_daily_out(movements, p.id)
        if daily <= 0:
            # Heuristic: assume slow sell-through from stock level
            daily = max(p.stock / 30.0, 0.5) if p.stock > 0 else 0
        if daily <= 0:
            continue
        days_left = int(p.stock / daily) if daily > 0 else 999
        predictions.append((days_left, p, daily, max(int(daily * 14), 20)))

    predictions.sort(key=lambda x: x[0])
    for days_left, p, daily, reorder_qty in predictions[:8]:
        if days_left > 30 and p.stock > settings.LOW_STOCK_THRESHOLD:
            continue
        priority = "critical" if days_left <= 5 else "high" if days_left <= 10 else "medium"
        add(
            "stock_prediction",
            f"Smart Stock Prediction: {p.name}",
            (
                f"Product: {p.name}\n"
                f"Current stock: {p.stock} {_unit(p)}\n"
                f"Average sales: {daily:.1f} {_unit(p)}/day\n"
                f"Forecast: Out of stock in ~{days_left} days\n"
                f"Recommendation: Order {reorder_qty} {_unit(p)} soon — "
                "do not wait for stockout."
            ),
            priority,
        )

    # --- Feature 2: Dead Stock Detection ---
    dead: list[tuple[float, Product, int]] = []
    for p in products:
        sold_90 = _out_last_days(movements, p.id, 90)
        if p.stock >= 20 and sold_90 < max(p.stock * 0.15, 5):
            blocked = p.stock * p.purchase_price
            dead.append((blocked, p, sold_90))
    dead.sort(key=lambda x: x[0], reverse=True)
    for blocked, p, sold_90 in dead[:6]:
        add(
            "dead_stock",
            f"Dead Stock: {p.name}",
            (
                f"Product: {p.name}\n"
                f"Stock: {p.stock} {_unit(p)}\n"
                f"Sales in the last 90 days: {sold_90} {_unit(p)}\n"
                f"Value tied up: €{blocked:,.0f}\n"
                f"Recommendation: Do not reorder. Create an offer or discount to move it."
            ),
            "high" if blocked >= 100 else "medium",
        )

    # --- Feature 3: AI Sales Forecast (trending) ---
    # Compare recent 30d out vs previous 30d
    trending: list[tuple[float, Product, int, int, int]] = []
    for p in products:
        recent = _out_last_days(movements, p.id, 30)
        older = _out_last_days(movements, p.id, 60) - recent
        if recent <= 0 and older <= 0:
            continue
        growth = (recent - max(older, 1)) / max(older, 1)
        forecast = int(recent * (1.2 if growth > 0 else 0.9))
        trending.append((growth, p, older, recent, max(forecast, recent + 5)))
    trending.sort(key=lambda x: x[0], reverse=True)
    for growth, p, older, recent, forecast in trending[:5]:
        add(
            "sales_forecast",
            f"Sales Forecast: {p.name}",
            (
                f"Product: {p.name}\n"
                f"Sales (previous 30 days): {max(older, 0)} {_unit(p)}\n"
                f"Sales (last 30 days): {recent} {_unit(p)}\n"
                f"Trend: {'+' if growth >= 0 else ''}{growth * 100:.0f}%\n"
                f"Next month forecast: ~{forecast} {_unit(p)}\n"
                f"Suggestion: {'Increase stock before the season.' if growth > 0.2 else 'Keep stock stable and monitor sales.'}"
            ),
            "medium",
        )

    # --- Feature 4: Expiry Date Intelligence ---
    expiring: list[tuple[int, Product]] = []
    for p in products:
        if p.expires_at is None:
            continue
        days = (p.expires_at - today).days
        if days <= settings.EXPIRY_WARNING_DAYS:
            expiring.append((days, p))
    expiring.sort(key=lambda x: x[0])
    for days, p in expiring[:8]:
        priority = "critical" if days <= 7 else "high" if days <= 14 else "medium"
        discount = 30 if days <= 7 else 20 if days <= 14 else 10
        add(
            "expiry",
            f"⚠ Expiry Alert: {p.name}",
            (
                f"Product: {p.name}\n"
                f"Expires: {p.expires_at.strftime('%d %B %Y')}\n"
                f"Days remaining: {days}\n"
                f"Quantity: {p.stock} {_unit(p)}\n"
                f"Recommendation: Make a -{discount}% offer to sell before expiry."
            ),
            priority,
        )

    # --- Feature 5: Supplier Intelligence ---
    if suppliers:
        # Compare purchase prices across invoices by supplier for overlapping products
        supplier_prices: dict[str, list[float]] = defaultdict(list)
        for inv in invoices:
            # items may need load — use relationship if available
            items = getattr(inv, "items", None) or []
            for it in items:
                supplier_prices[inv.supplier].append(float(it.price or 0))

        ranked = []
        for s in suppliers:
            prices = supplier_prices.get(s.name) or []
            avg = sum(prices) / len(prices) if prices else None
            ranked.append((s, avg, s.reliability or 90))
        ranked.sort(key=lambda x: (x[1] is None, x[1] or 999))
        if len(ranked) >= 2 and ranked[0][1] and ranked[1][1]:
            a, avg_a, rel_a = ranked[0]
            b, avg_b, rel_b = ranked[1]
            if avg_b and avg_a and avg_a > 0:
                diff = ((avg_b - avg_a) / avg_a) * 100
                add(
                    "supplier",
                    "Supplier Intelligence",
                    (
                        f"Supplier comparison (average purchase price):\n"
                        f"{a.name}: €{avg_a:.2f} (reliability {rel_a:.0f}%)\n"
                        f"{b.name}: €{avg_b:.2f} (reliability {rel_b:.0f}%)\n"
                        f"Difference: {diff:+.1f}%\n"
                        f"Recommendation: "
                        + (
                            f"Prefer {a.name} for better price, or negotiate with {b.name}."
                            if avg_a <= avg_b
                            else f"Prefer {b.name} or negotiate with {a.name}."
                        )
                    ),
                    "medium",
                )
        else:
            top = max(suppliers, key=lambda s: s.reliability or 0)
            add(
                "supplier",
                f"Supplier Focus: {top.name}",
                (
                    f"Main supplier: {top.name}\n"
                    f"Category: {top.category or 'Wholesale'}\n"
                    f"Orders: {top.total_orders or 0} | Reliability: {top.reliability or 90:.0f}%\n"
                    f"Recommendation: Maintain a stable relationship and compare prices monthly."
                ),
                "low",
            )

    # --- Feature 6: Profit Analyzer ---
    margins: list[tuple[float, Product, float, float]] = []
    for p in products:
        if p.purchase_price <= 0:
            continue
        profit = p.selling_price - p.purchase_price
        margin = (profit / p.purchase_price) * 100
        margins.append((margin, p, profit, margin))
    margins.sort(key=lambda x: x[0], reverse=True)
    for margin, p, profit, pct in margins[:4]:
        add(
            "profit",
            f"Profit Analyzer: {p.name}",
            (
                f"Product: {p.name}\n"
                f"Purchase: €{p.purchase_price:.2f}\n"
                f"Selling: €{p.selling_price:.2f}\n"
                f"Profit: €{profit:.2f}\n"
                f"Margin: {pct:.0f}%\n"
                f"Recommendation: Good performer — keep stock of this product."
            ),
            "medium",
        )
    weak = [m for m in margins if m[0] < 20][-3:]
    for margin, p, profit, pct in weak:
        add(
            "profit",
            f"Low Margin: {p.name}",
            (
                f"Product: {p.name}\n"
                f"Purchase: €{p.purchase_price:.2f} | Selling: €{p.selling_price:.2f}\n"
                f"Profit: €{profit:.2f} | Margin: {pct:.0f}%\n"
                f"Recommendation: Increase selling price or negotiate purchase — margin is low."
            ),
            "high" if pct < 10 else "medium",
        )

    # --- Restock critical (out of stock) ---
    for p in products:
        if p.stock <= 0:
            add(
                "restock",
                f"Out of stock: {p.name}",
                (
                    f"Product: {p.name}\n"
                    f"Current stock: 0\n"
                    f"Recommendation: Order immediately to avoid sales loss."
                ),
                "critical",
            )
        elif p.stock <= settings.LOW_STOCK_THRESHOLD // 2:
            add(
                "restock",
                f"Low stock: {p.name}",
                (
                    f"Product: {p.name}\n"
                    f"Current stock: {p.stock} {_unit(p)}\n"
                    f"Threshold: {settings.LOW_STOCK_THRESHOLD}\n"
                    f"Recommendation: Plan new order this week."
                ),
                "high",
            )

    return created
