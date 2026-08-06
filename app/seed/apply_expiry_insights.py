"""Regenerate rich insights.

Usage:
    python -m app.seed.apply_expiry_insights
"""

from __future__ import annotations

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import Product
from app.services.dashboard_bootstrap_service import generate_inventory_insights


def main() -> None:
    db = SessionLocal()
    try:
        for biz_id in ("biz_zmdzq480", "biz_001", "biz_002", "biz_003"):
            products = list(
                db.scalars(select(Product).where(Product.business_id == biz_id)).all()
            )
            if not products:
                continue
            count = generate_inventory_insights(db, biz_id, products)
            db.commit()
            print(f"  {biz_id}: {count} insights")
        print("Done. Open AI Insights and click Refresh with AI.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
