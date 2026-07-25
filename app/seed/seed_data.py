"""Seed Kosovo-realistic demo data.

Usage:
    python -m app.seed.seed_data
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from app.core.security import hash_password
from app.db.init_db import init_db
from app.db.session import SessionLocal
from app.models import (
    AIInsight,
    Business,
    DatabaseConnection,
    Invoice,
    InvoiceItem,
    Product,
    StockMovement,
    Supplier,
    User,
)

DEMO_EMAIL = "ardit@abcconstruction-ks.com"


def _dt(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def seed(force: bool = False) -> None:
    init_db()
    db = SessionLocal()
    try:
        existing = db.scalar(select(User).where(User.email == DEMO_EMAIL))
        if existing and not force:
            print("Seed already applied (demo user exists). Skipping.")
            return

        if force:
            # Clear all tables for a clean reseed (dev only)
            for model in (
                StockMovement,
                InvoiceItem,
                Invoice,
                AIInsight,
                Product,
                Supplier,
                DatabaseConnection,
                User,
                Business,
            ):
                db.query(model).delete()
            db.commit()

        businesses = [
            Business(
                id="biz_001",
                name="ABC Construction",
                owner="Ardit Krasniqi",
                email=DEMO_EMAIL,
                phone="+383 44 123 456",
                category="Construction Materials / Building Supply",
                created_at=_dt("2025-11-12T09:00:00.000Z"),
            ),
            Business(
                id="biz_002",
                name="Farmacia Prizreni",
                owner="Blerta Hoxha",
                email="blerta@farmaciaprizreni.com",
                phone="+383 49 222 333",
                category="Pharmacy",
                created_at=_dt("2025-12-01T10:00:00.000Z"),
            ),
            Business(
                id="biz_003",
                name="Tregu Marketi",
                owner="Driton Berisha",
                email="driton@tregumarketi.com",
                phone="+383 45 777 888",
                category="Grocery Store / Market",
                created_at=_dt("2026-01-15T08:30:00.000Z"),
            ),
        ]
        db.add_all(businesses)

        pw = hash_password("password123")
        users = [
            User(
                id="usr_001",
                name="Ardit Krasniqi",
                email=DEMO_EMAIL,
                password_hash=pw,
                business_id="biz_001",
                created_at=_dt("2025-11-12T09:00:00.000Z"),
            ),
            User(
                id="usr_002",
                name="Blerta Hoxha",
                email="blerta@farmaciaprizreni.com",
                password_hash=pw,
                business_id="biz_002",
                created_at=_dt("2025-12-01T10:00:00.000Z"),
            ),
            User(
                id="usr_003",
                name="Driton Berisha",
                email="driton@tregumarketi.com",
                password_hash=pw,
                business_id="biz_003",
                created_at=_dt("2026-01-15T08:30:00.000Z"),
            ),
        ]
        db.add_all(users)

        suppliers = [
            Supplier(
                id="sup_001",
                business_id="biz_001",
                name="ABC Material",
                contact="Fitim Gashi",
                email="fitim@abcmaterial-ks.com",
                phone="+383 44 900 100",
                category="Construction",
                total_orders=48,
                reliability=96,
            ),
            Supplier(
                id="sup_002",
                business_id="biz_001",
                name="Metalurgjia Kosova",
                contact="Valon Krasniqi",
                email="valon@metalurgjia.com",
                phone="+383 45 200 300",
                category="Construction",
                total_orders=22,
                reliability=91,
            ),
            Supplier(
                id="sup_003",
                business_id="biz_001",
                name="Boja & Vernik",
                contact="Elira Mustafa",
                email="elira@bojavernik.com",
                phone="+383 49 111 222",
                category="Construction",
                total_orders=15,
                reliability=88,
            ),
            Supplier(
                id="sup_004",
                business_id="biz_002",
                name="Farmacia Distribucioni",
                contact="Arbnora Shala",
                email="arbnora@farmadistrib.com",
                phone="+383 38 500 600",
                category="Pharmacy",
                total_orders=61,
                reliability=98,
            ),
            Supplier(
                id="sup_005",
                business_id="biz_003",
                name="Tregu Furnizimi",
                contact="Besnik Morina",
                email="besnik@tregufurnizimi.com",
                phone="+383 44 777 000",
                category="Food",
                total_orders=34,
                reliability=93,
            ),
        ]
        db.add_all(suppliers)
        db.flush()  # ensure supplier PKs exist before products reference them

        today = date.today()
        expiry_soon = today + timedelta(days=20)

        products = [
            Product(
                id="prd_001",
                business_id="biz_001",
                name="Cement 25kg",
                category="Construction",
                stock=120,
                purchase_price=4.5,
                selling_price=5.8,
                unit="bags",
                supplier_id="sup_001",
            ),
            Product(
                id="prd_002",
                business_id="biz_001",
                name="Bricks",
                category="Construction",
                stock=2400,
                purchase_price=0.18,
                selling_price=0.28,
                unit="pcs",
                supplier_id="sup_001",
            ),
            Product(
                id="prd_003",
                business_id="biz_001",
                name="Steel Rebar 12mm",
                category="Construction",
                stock=45,
                purchase_price=12.4,
                selling_price=15.9,
                unit="bars",
                supplier_id="sup_002",
            ),
            Product(
                id="prd_004",
                business_id="biz_001",
                name="Paint Red 5L",
                category="Construction",
                stock=38,
                purchase_price=18.0,
                selling_price=24.5,
                unit="cans",
                supplier_id="sup_003",
            ),
            Product(
                id="prd_009",
                business_id="biz_001",
                name="Sand 50kg",
                category="Construction",
                stock=0,
                purchase_price=2.1,
                selling_price=3.0,
                unit="bags",
                supplier_id="sup_001",
            ),
            Product(
                id="prd_005",
                business_id="biz_002",
                name="Vitamin C 1000mg",
                category="Pharmacy",
                stock=86,
                purchase_price=3.2,
                selling_price=5.5,
                unit="boxes",
                supplier_id="sup_004",
                expires_at=expiry_soon,
            ),
            Product(
                id="prd_006",
                business_id="biz_002",
                name="Paracetamol 500mg",
                category="Pharmacy",
                stock=210,
                purchase_price=1.1,
                selling_price=2.4,
                unit="boxes",
                supplier_id="sup_004",
            ),
            Product(
                id="prd_010",
                business_id="biz_002",
                name="Ibuprofen 400mg",
                category="Pharmacy",
                stock=150,
                purchase_price=2.0,
                selling_price=3.8,
                unit="boxes",
                supplier_id="sup_004",
            ),
            Product(
                id="prd_007",
                business_id="biz_003",
                name="Milk 1L",
                category="Food",
                stock=64,
                purchase_price=0.85,
                selling_price=1.2,
                unit="bottles",
                supplier_id="sup_005",
            ),
            Product(
                id="prd_008",
                business_id="biz_003",
                name="Mineral Water 1.5L",
                category="Food",
                stock=12,
                purchase_price=0.35,
                selling_price=0.6,
                unit="bottles",
                supplier_id="sup_005",
            ),
        ]
        db.add_all(products)

        invoice_defs = [
            (
                "INV-2026-0841",
                "biz_001",
                "ABC Material",
                today,
                315.0,
                "processed",
                [
                    ("Cement 25kg", 50, 4.5, 98),
                    ("Bricks", 500, 0.18, 96),
                ],
            ),
            (
                "INV-2026-0840",
                "biz_001",
                "Metalurgjia Kosova",
                today - timedelta(days=1),
                372.0,
                "confirmed",
                [("Steel Rebar 12mm", 30, 12.4, 94)],
            ),
            (
                "INV-2026-0837",
                "biz_001",
                "Boja & Vernik",
                today - timedelta(days=3),
                360.0,
                "pending",
                [("Paint Red 5L", 20, 18.0, 91)],
            ),
            (
                "INV-2026-0836",
                "biz_001",
                "ABC Material",
                today - timedelta(days=4),
                168.0,
                "failed",
                [("Sand 50kg", 80, 2.1, 88)],
            ),
            (
                "INV-2026-0839",
                "biz_002",
                "Farmacia Distribucioni",
                today - timedelta(days=1),
                216.0,
                "processed",
                [
                    ("Vitamin C 1000mg", 40, 3.2, 99),
                    ("Paracetamol 500mg", 80, 1.1, 97),
                ],
            ),
            (
                "INV-2026-0838",
                "biz_003",
                "Tregu Furnizimi",
                today - timedelta(days=2),
                127.0,
                "confirmed",
                [
                    ("Milk 1L", 100, 0.85, 95),
                    ("Mineral Water 1.5L", 120, 0.35, 93),
                ],
            ),
        ]

        for inv_id, biz_id, supplier, inv_date, total, status, items in invoice_defs:
            db.add(
                Invoice(
                    id=inv_id,
                    business_id=biz_id,
                    supplier=supplier,
                    date=inv_date,
                    total=total,
                    status=status,
                )
            )
            for name, qty, price, conf in items:
                db.add(
                    InvoiceItem(
                        invoice_id=inv_id,
                        name=name,
                        quantity=qty,
                        price=price,
                        confidence=conf,
                    )
                )

        # Extra invoices for revenue / sales charts (biz_001)
        for month in range(1, 8):
            for day in (5, 15, 25):
                try:
                    inv_date = date(today.year, month, day)
                except ValueError:
                    continue
                iid = f"INV-{today.year}-M{month:02d}D{day:02d}"
                db.add(
                    Invoice(
                        id=iid,
                        business_id="biz_001",
                        supplier="ABC Material",
                        date=inv_date,
                        total=3000 + month * 400 + day * 10,
                        status="confirmed",
                    )
                )
                db.add(
                    InvoiceItem(
                        invoice_id=iid,
                        name="Cement 25kg",
                        quantity=40,
                        price=4.5,
                        confidence=95,
                    )
                )

        movements = [
            ("prd_001", "Cement 25kg", 50, today, "in", "biz_001"),
            ("prd_001", "Cement 25kg", 28, today - timedelta(days=1), "out", "biz_001"),
            ("prd_003", "Steel Rebar 12mm", 30, today - timedelta(days=1), "in", "biz_001"),
            ("prd_003", "Steel Rebar 12mm", 12, today - timedelta(days=2), "out", "biz_001"),
            ("prd_007", "Milk 1L", 100, today - timedelta(days=2), "in", "biz_003"),
            ("prd_008", "Mineral Water 1.5L", 45, today - timedelta(days=3), "out", "biz_003"),
        ]
        for pid, pname, qty, mdate, mtype, biz in movements:
            db.add(
                StockMovement(
                    business_id=biz,
                    product_id=pid,
                    product_name=pname,
                    quantity=qty,
                    date=mdate,
                    type=mtype,
                )
            )

        insights_biz1 = [
            (
                "ins_001",
                "restock",
                "Restock Recommendation",
                "Cement 25kg will run out in 5 days. Recommended order: 200 units.",
                "high",
            ),
            (
                "ins_002",
                "dead_stock",
                "Dead Stock Alert",
                "Paint Red has no sales for 60 days. Create discount.",
                "medium",
            ),
            (
                "ins_003",
                "price_alert",
                "Price Alert",
                "Steel increased by 14% compared to last month.",
                "high",
            ),
            (
                "ins_005",
                "stock_prediction",
                "Stock Prediction",
                "Bricks demand is expected to rise 22% next week based on seasonal construction trends in Prishtina.",
                "medium",
            ),
            (
                "ins_006",
                "supplier",
                "Supplier Analysis",
                "ABC Material delivers 18% faster than Metalurgjia Kosova on cement orders.",
                "low",
            ),
            (
                "ins_007",
                "sales_forecast",
                "Sales Forecast",
                "Projected revenue for August: €48,200 — up 9% from July based on invoice velocity.",
                "medium",
            ),
        ]
        for iid, itype, title, desc, prio in insights_biz1:
            db.add(
                AIInsight(
                    id=iid,
                    business_id="biz_001",
                    type=itype,
                    title=title,
                    description=desc,
                    priority=prio,
                )
            )

        db.add(
            AIInsight(
                id="ins_004",
                business_id="biz_002",
                type="expiry",
                title="Expiry Alert",
                description="Vitamin C expires in 20 days.",
                priority="critical",
            )
        )
        db.add(
            AIInsight(
                id="ins_008",
                business_id="biz_002",
                type="dead_stock",
                title="Dead Stock",
                description="Ibuprofen turnover slowed by 31%. Consider bundling with Vitamin C promotions.",
                priority="low",
            )
        )

        db.add(
            DatabaseConnection(
                id="dbc_001",
                business_id="biz_001",
                database_type="PostgreSQL",
                host="localhost",
                port=5432,
                database_name="faturify",
                username="faturify",
                password="faturify",
                api_key="",
                status="Not Connected",
                last_tested_at=None,
                last_message="Configure and click Test connection to verify live access",
                updated_at=datetime.now(timezone.utc),
            )
        )

        db.commit()
        print("Seed complete.")
        print(f"  Demo login: {DEMO_EMAIL} / password123")
    finally:
        db.close()


if __name__ == "__main__":
    import sys

    force = "--force" in sys.argv
    seed(force=force)
