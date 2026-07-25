"""Helpers for applying Kosovo catalog metadata onto Faturify products."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.product import Product
from app.seed.kosovo_market_catalog import KOSOVO_PRODUCTS


def apply_catalog_expiry(db: Session, business_id: str | None = None) -> int:
    """Set expires_at on products from catalog expiry_days by name match."""
    by_name = {
        p["name"]: int(p["expiry_days"])
        for p in KOSOVO_PRODUCTS
        if p.get("expiry_days")
    }
    q = select(Product)
    if business_id:
        q = q.where(Product.business_id == business_id)
    updated = 0
    today = date.today()
    for product in db.scalars(q).all():
        days = by_name.get(product.name)
        if days is None:
            continue
        product.expires_at = today + timedelta(days=days)
        updated += 1
    if updated:
        db.commit()
    return updated
