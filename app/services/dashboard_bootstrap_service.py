"""Populate dashboard operational data for a business from its inventory.

After an ERP product sync (or on demand), create invoices, stock movements,
and AI insights so the Business overview is fully functional per account.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.ids import derive_product_status, generate_id, utcnow
from app.models.insight import AIInsight
from app.models.invoice import Invoice, InvoiceItem
from app.models.product import Product
from app.models.stock_movement import StockMovement
from app.models.supplier import Supplier

logger = logging.getLogger(__name__)

MARKET_SUPPLIERS = [
    "EuroFood Distributors",
    "FreshFarm Kosovo",
    "Prishtina Wholesale",
    "Dairy & Co Supply",
    "MarketLink Imports",
]


def _stable_int(seed: str, modulo: int) -> int:
    digest = hashlib.sha256(seed.encode()).hexdigest()
    return int(digest[:8], 16) % max(modulo, 1)


def generate_inventory_insights(db: Session, business_id: str, products: list[Product]) -> int:
    """Replace insights with ones derived from the business inventory."""
    settings = get_settings()
    existing = db.scalars(select(AIInsight).where(AIInsight.business_id == business_id)).all()
    for row in existing:
        db.delete(row)

    created = 0
    low: list[Product] = []
    out: list[Product] = []
    for product in products:
        status = derive_product_status(
            product.stock,
            low_threshold=settings.LOW_STOCK_THRESHOLD,
            expires_at=product.expires_at,
            expiry_warning_days=settings.EXPIRY_WARNING_DAYS,
        )
        if status == "out_of_stock":
            out.append(product)
        elif status == "low_stock":
            low.append(product)

    for product in out[:3]:
        db.add(
            AIInsight(
                id=generate_id("ins"),
                business_id=business_id,
                type="restock",
                title=f"Out of stock: {product.name}",
                description=(
                    f"{product.name} has 0 units left in {product.category}. "
                    "Reorder immediately to avoid lost sales."
                ),
                priority="critical",
                created_at=utcnow(),
            )
        )
        created += 1

    for product in low[:4]:
        db.add(
            AIInsight(
                id=generate_id("ins"),
                business_id=business_id,
                type="restock",
                title=f"Low stock: {product.name}",
                description=(
                    f"Only {product.stock} {product.unit or 'units'} of {product.name} remain "
                    f"(threshold {settings.LOW_STOCK_THRESHOLD}). Schedule a restock."
                ),
                priority="high" if product.stock <= settings.LOW_STOCK_THRESHOLD // 2 else "medium",
                created_at=utcnow(),
            )
        )
        created += 1

    if products:
        inventory_value = sum(p.stock * p.selling_price for p in products)
        top = max(products, key=lambda p: p.stock * p.selling_price)
        db.add(
            AIInsight(
                id=generate_id("ins"),
                business_id=business_id,
                type="sales_forecast",
                title="Inventory value snapshot",
                description=(
                    f"Current sellable inventory is about €{inventory_value:,.0f}. "
                    f"Highest value item: {top.name} ({top.stock} {top.unit or 'units'})."
                ),
                priority="medium",
                created_at=utcnow(),
            )
        )
        created += 1

        categories: dict[str, int] = {}
        for p in products:
            categories[p.category] = categories.get(p.category, 0) + 1
        top_cat = max(categories.items(), key=lambda kv: kv[1])
        db.add(
            AIInsight(
                id=generate_id("ins"),
                business_id=business_id,
                type="stock_prediction",
                title=f"Category focus: {top_cat[0]}",
                description=(
                    f"{top_cat[0]} has {top_cat[1]} SKUs — the largest share of your catalog. "
                    "Watch sell-through and keep fast movers above reorder point."
                ),
                priority="low",
                created_at=utcnow(),
            )
        )
        created += 1

    return created


def ensure_sample_invoices(db: Session, business_id: str, products: list[Product]) -> int:
    """Create supplier invoices from inventory when the business has none."""
    existing = db.scalar(
        select(func.count()).select_from(Invoice).where(Invoice.business_id == business_id)
    ) or 0
    if existing > 0 or not products:
        return 0

    today = date.today()
    created = 0
    # Spread invoices across this week + recent months for charts
    day_offsets = [0, 1, 2, 3, 5, 8, 15, 30, 45, 60]
    for idx, offset in enumerate(day_offsets):
        inv_date = today - timedelta(days=offset)
        supplier = MARKET_SUPPLIERS[idx % len(MARKET_SUPPLIERS)]
        # Pick 2–4 products stably
        start = idx % len(products)
        picks = [products[(start + i) % len(products)] for i in range(min(4, len(products)))]
        items: list[InvoiceItem] = []
        total = 0.0
        for p in picks:
            qty = 5 + _stable_int(f"{business_id}-{p.id}-{offset}", 20)
            price = float(p.purchase_price or p.selling_price or 1.0)
            total += qty * price
            items.append(
                InvoiceItem(
                    name=p.name,
                    quantity=float(qty),
                    price=price,
                    confidence=96.0,
                )
            )

        invoice = Invoice(
            id=f"INV-{inv_date.year}-{business_id[-4:]}-{idx:02d}{_stable_int(f'{business_id}-{offset}', 90):02d}",
            business_id=business_id,
            supplier=supplier,
            date=inv_date,
            total=round(total, 2),
            status="confirmed" if offset > 0 else "processed",
            created_at=utcnow(),
            items=items,
        )
        db.add(invoice)
        created += 1

    return created


def ensure_stock_movements(db: Session, business_id: str, products: list[Product]) -> int:
    """Create this week's inbound/outbound movements when none exist."""
    today = date.today()
    start = today - timedelta(days=today.weekday())
    existing = db.scalar(
        select(func.count())
        .select_from(StockMovement)
        .where(
            StockMovement.business_id == business_id,
            StockMovement.date >= start,
            StockMovement.date <= today,
        )
    ) or 0
    if existing > 0 or not products:
        return 0

    created = 0
    for day_offset in range(7):
        day = start + timedelta(days=day_offset)
        if day > today:
            break
        product = products[day_offset % len(products)]
        in_qty = 10 + _stable_int(f"{business_id}-in-{day}", 40)
        out_qty = 5 + _stable_int(f"{business_id}-out-{day}", 25)
        db.add(
            StockMovement(
                business_id=business_id,
                product_id=product.id,
                product_name=product.name,
                quantity=in_qty,
                date=day,
                type="in",
                created_at=utcnow(),
            )
        )
        db.add(
            StockMovement(
                business_id=business_id,
                product_id=product.id,
                product_name=product.name,
                quantity=out_qty,
                date=day,
                type="out",
                created_at=utcnow(),
            )
        )
        created += 2

    return created


def ensure_suppliers(db: Session, business_id: str, invoices_hint: int = 0) -> int:
    """Create supplier directory entries from invoice names / market defaults."""
    from app.services.supplier_profiles import build_supplier_profile

    existing = db.scalar(
        select(func.count()).select_from(Supplier).where(Supplier.business_id == business_id)
    ) or 0
    if existing > 0:
        return 0

    invoices = db.scalars(select(Invoice).where(Invoice.business_id == business_id)).all()
    names = sorted({inv.supplier for inv in invoices if inv.supplier}) or list(MARKET_SUPPLIERS)
    created = 0
    for name in names:
        order_count = sum(1 for inv in invoices if inv.supplier == name) or 2
        profile = build_supplier_profile(name, order_count=order_count)
        db.add(
            Supplier(
                id=generate_id("sup"),
                business_id=business_id,
                name=profile["name"],
                contact=profile["contact"],
                email=profile["email"],
                phone=profile["phone"],
                category=profile["category"],
                total_orders=profile["total_orders"],
                reliability=profile["reliability"],
                created_at=utcnow(),
            )
        )
        created += 1
    return created


def bootstrap_dashboard_data(
    db: Session,
    business_id: str,
    *,
    refresh_insights: bool = True,
) -> dict[str, int]:
    """Ensure invoices, movements, suppliers, and insights exist for the business overview."""
    products = list(
        db.scalars(select(Product).where(Product.business_id == business_id).order_by(Product.name)).all()
    )
    if not products:
        return {
            "insights": 0,
            "invoices": 0,
            "movements": 0,
            "suppliers": 0,
            "products": 0,
        }

    insights = 0
    if refresh_insights:
        insights = generate_inventory_insights(db, business_id, products)

    invoices = ensure_sample_invoices(db, business_id, products)
    movements = ensure_stock_movements(db, business_id, products)
    suppliers = ensure_suppliers(db, business_id)
    db.commit()

    logger.info(
        "Bootstrapped dashboard for business=%s insights=%s invoices=%s movements=%s suppliers=%s",
        business_id,
        insights,
        invoices,
        movements,
        suppliers,
    )
    return {
        "insights": insights,
        "invoices": invoices,
        "movements": movements,
        "suppliers": suppliers,
        "products": len(products),
    }
