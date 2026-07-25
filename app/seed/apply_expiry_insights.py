"""Apply catalog expiry dates and regenerate rich insights.

Usage:
    python -m app.seed.apply_expiry_insights
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import Product
from app.seed.catalog_expiry import apply_catalog_expiry
from app.services.dashboard_bootstrap_service import generate_inventory_insights


def main() -> None:
    db = SessionLocal()
    try:
        updated = apply_catalog_expiry(db)
        today = date.today()
        # Pharmacy demo expiries
        for product in db.scalars(select(Product).where(Product.business_id == "biz_002")).all():
            if "Vitamin" in product.name:
                product.expires_at = today + timedelta(days=20)
                updated += 1
            elif "Paracetamol" in product.name:
                product.expires_at = today + timedelta(days=120)
                updated += 1
            elif "Ibuprofen" in product.name:
                product.expires_at = today + timedelta(days=90)
                updated += 1
        db.commit()
        print(f"Expiry dates set (catalog rows touched ~{updated})")

        for biz_id in ("biz_zmdzq480", "biz_001", "biz_002", "biz_003"):
            products = list(
                db.scalars(select(Product).where(Product.business_id == biz_id)).all()
            )
            if not products:
                continue
            count = generate_inventory_insights(db, biz_id, products)
            db.commit()
            with_exp = sum(1 for p in products if p.expires_at)
            print(f"  {biz_id}: {count} insights, {with_exp} products with expiry")
        print("Done. Open AI Insights and click Refresh with AI.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
