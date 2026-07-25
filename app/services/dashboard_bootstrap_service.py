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

from app.seed.kosovo_market_catalog import KOSOVO_SUPPLIERS

logger = logging.getLogger(__name__)

MARKET_SUPPLIERS = [s["name"] for s in KOSOVO_SUPPLIERS]


def _stable_int(seed: str, modulo: int) -> int:
    digest = hashlib.sha256(seed.encode()).hexdigest()
    return int(digest[:8], 16) % max(modulo, 1)


def generate_inventory_insights(db: Session, business_id: str, products: list[Product]) -> int:
    """Replace insights with rich feature-based inventory intelligence."""
    from app.services.insight_engine import build_rich_insights

    return build_rich_insights(db, business_id, products)


def _historical_purchase_price(product: Product, business_id: str, offset_days: int) -> float:
    """Older invoices use lower purchase prices so Price Change shows real movement."""
    base = float(product.purchase_price or product.selling_price or 1.0)
    if base <= 0:
        return 0.01
    # Stable per-product factor: ~6–18% cheaper on older invoices, current on recent ones
    jitter = _stable_int(f"{business_id}-px-{product.id}", 12)
    if offset_days >= 45:
        factor = 0.82 + (jitter / 100)  # ~0.82–0.93
    elif offset_days >= 15:
        factor = 0.90 + (jitter / 200)  # ~0.90–0.96
    else:
        factor = 1.0
    return round(max(0.01, base * factor), 2)


def ensure_sample_invoices(db: Session, business_id: str, products: list[Product]) -> int:
    """Create supplier invoices from inventory when the business has none.

    Spreads purchases over time with older (lower) prices so analytics price history
    is meaningful for every product.
    """
    existing = db.scalar(
        select(func.count()).select_from(Invoice).where(Invoice.business_id == business_id)
    ) or 0
    if existing > 0 or not products:
        return 0

    today = date.today()
    created = 0
    # Cover all products across waves: older cheap → mid → current catalog price
    day_offsets = [0, 1, 2, 3, 5, 8, 15, 30, 45, 60, 75, 90]
    chunk = max(1, (len(products) + len(day_offsets) - 1) // len(day_offsets))
    for idx, offset in enumerate(day_offsets):
        inv_date = today - timedelta(days=offset)
        supplier = MARKET_SUPPLIERS[idx % len(MARKET_SUPPLIERS)]
        start = (idx * chunk) % len(products)
        picks = [products[(start + i) % len(products)] for i in range(min(chunk + 2, len(products)))]
        # Deduplicate while preserving order
        seen: set[str] = set()
        unique_picks: list[Product] = []
        for p in picks:
            if p.id not in seen:
                seen.add(p.id)
                unique_picks.append(p)
        items: list[InvoiceItem] = []
        total = 0.0
        for p in unique_picks:
            qty = 5 + _stable_int(f"{business_id}-{p.id}-{offset}", 20)
            price = _historical_purchase_price(p, business_id, offset)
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


def ensure_price_history(db: Session, business_id: str, products: list[Product]) -> int:
    """Backfill older+recent invoice lines so every product has a real purchase-price change.

    Safe to call when invoices already exist: only adds PHIST-* invoices when products
    still lack two distinct invoice purchase prices.
    """
    if not products:
        return 0

    marker = f"PHIST-{business_id[-6:]}"
    already = db.scalar(
        select(func.count()).select_from(Invoice).where(
            Invoice.business_id == business_id,
            Invoice.id.like(f"{marker}%"),
        )
    ) or 0
    if already > 0:
        return 0

    today = date.today()
    # Two waves: historical (lower) and recent (catalog)
    waves = [
        (90, 0.85, "old"),
        (7, 1.0, "new"),
    ]
    created = 0
    batch_size = 8
    for wave_idx, (offset, factor_base, tag) in enumerate(waves):
        for batch_idx in range(0, len(products), batch_size):
            batch = products[batch_idx : batch_idx + batch_size]
            inv_date = today - timedelta(days=offset + batch_idx // batch_size)
            supplier = MARKET_SUPPLIERS[(wave_idx + batch_idx) % len(MARKET_SUPPLIERS)]
            items: list[InvoiceItem] = []
            total = 0.0
            for p in batch:
                base = float(p.purchase_price or p.selling_price or 1.0)
                jitter = _stable_int(f"{business_id}-ph-{p.id}-{tag}", 10)
                if tag == "old":
                    # 8–18% below current purchase price
                    price = round(max(0.01, base * (factor_base - 0.03 + jitter / 200)), 2)
                else:
                    price = round(base, 2)
                qty = 6 + _stable_int(f"{business_id}-qty-{p.id}-{tag}", 15)
                total += qty * price
                items.append(
                    InvoiceItem(
                        name=p.name,
                        quantity=float(qty),
                        price=price,
                        confidence=97.0,
                    )
                )
            invoice = Invoice(
                id=f"{marker}-{tag}-{batch_idx:02d}",
                business_id=business_id,
                supplier=supplier,
                date=inv_date,
                total=round(total, 2),
                status="confirmed",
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
    price_history = ensure_price_history(db, business_id, products)
    movements = ensure_stock_movements(db, business_id, products)
    suppliers = ensure_suppliers(db, business_id)
    db.commit()

    logger.info(
        "Bootstrapped dashboard for business=%s insights=%s invoices=%s price_history=%s movements=%s suppliers=%s",
        business_id,
        insights,
        invoices,
        price_history,
        movements,
        suppliers,
    )
    return {
        "insights": insights,
        "invoices": invoices + price_history,
        "movements": movements,
        "suppliers": suppliers,
        "products": len(products),
        "price_history_invoices": price_history,
    }
