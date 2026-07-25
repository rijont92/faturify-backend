"""Reset ERP + Faturify inventory with real Kosovo/Albania market data.

Keeps users, businesses, and database connections.
Wipes products, invoices, stock movements, insights, suppliers — then reseeds.

Usage:
    python -m app.seed.reset_kosovo_dbs
"""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.orm import Session

from app.core.ids import generate_id, utcnow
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
)
from app.seed.catalog_expiry import apply_catalog_expiry
from app.seed.kosovo_market_catalog import (
    CONSTRUCTION_PRODUCTS,
    KOSOVO_PRODUCTS,
    KOSOVO_SUPPLIERS,
    PHARMACY_PRODUCTS,
)
from app.services.dashboard_bootstrap_service import bootstrap_dashboard_data
from app.services.db_connection_service import sync_products_from_external_db


def reset_erp_demo() -> int:
    """Wipe and reseed erp_demo.products with Albanian Kosovo catalog."""
    # Table/sequence often owned by local OS user; erp_user can INSERT/DELETE.
    engine = create_engine(
        "postgresql+psycopg://rijon@127.0.0.1:5432/erp_demo",
        pool_pre_ping=True,
    )
    try:
        with engine.begin() as conn:
            conn.execute(text("TRUNCATE TABLE products RESTART IDENTITY CASCADE"))
            for p in KOSOVO_PRODUCTS:
                conn.execute(
                    text(
                        """
                        INSERT INTO products
                            (name, category, stock, purchase_price, selling_price, unit)
                        VALUES
                            (:name, :category, :stock, :purchase_price, :selling_price, :unit)
                        """
                    ),
                    {
                        "name": p["name"],
                        "category": p["category"],
                        "stock": int(p["stock"]),
                        "purchase_price": float(p["purchase_price"]),
                        "selling_price": float(p["selling_price"]),
                        "unit": p.get("unit") or "copë",
                    },
                )
    except Exception:
        # Fallback: erp_user without sequence ownership
        engine.dispose()
        engine = create_engine(
            "postgresql+psycopg://erp_user:erp_pass@127.0.0.1:5432/erp_demo",
            pool_pre_ping=True,
        )
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM products"))
            for p in KOSOVO_PRODUCTS:
                conn.execute(
                    text(
                        """
                        INSERT INTO products
                            (name, category, stock, purchase_price, selling_price, unit)
                        VALUES
                            (:name, :category, :stock, :purchase_price, :selling_price, :unit)
                        """
                    ),
                    {
                        "name": p["name"],
                        "category": p["category"],
                        "stock": int(p["stock"]),
                        "purchase_price": float(p["purchase_price"]),
                        "selling_price": float(p["selling_price"]),
                        "unit": p.get("unit") or "copë",
                    },
                )
    finally:
        engine.dispose()
    return len(KOSOVO_PRODUCTS)


def _clear_operational_data(db: Session) -> None:
    """Remove inventory / invoice / supplier data; keep users & businesses."""
    db.execute(delete(StockMovement))
    db.execute(delete(InvoiceItem))
    db.execute(delete(Invoice))
    db.execute(delete(AIInsight))
    db.execute(delete(Product))
    db.execute(delete(Supplier))
    db.commit()


def _add_suppliers(db: Session, business_id: str, suppliers: list[dict]) -> int:
    created = 0
    for idx, s in enumerate(suppliers, start=1):
        db.add(
            Supplier(
                id=generate_id("sup"),
                business_id=business_id,
                name=s["name"],
                contact=s["contact"],
                email=s["email"],
                phone=s["phone"],
                category=s["category"],
                total_orders=8 + idx * 3,
                reliability=90.0 + (idx % 8),
                created_at=utcnow(),
            )
        )
        created += 1
    return created


def _add_local_products(
    db: Session,
    business_id: str,
    products: list[dict],
    *,
    id_prefix: str,
) -> int:
    created = 0
    for idx, p in enumerate(products, start=1):
        db.add(
            Product(
                id=f"{id_prefix}_{idx}",
                business_id=business_id,
                name=p["name"],
                category=p["category"],
                stock=int(p["stock"]),
                purchase_price=float(p["purchase_price"]),
                selling_price=float(p["selling_price"]),
                unit=p.get("unit"),
                created_at=utcnow(),
            )
        )
        created += 1
    return created


def reset_faturify(db: Session) -> dict:
    _clear_operational_data(db)

    businesses = {b.id: b for b in db.scalars(select(Business)).all()}
    summary: dict[str, dict] = {}

    # Market businesses pull from erp_demo
    market_ids = [
        bid
        for bid in ("biz_zmdzq480", "biz_003")
        if bid in businesses
    ]

    for business_id in market_ids:
        row = db.scalar(
            select(DatabaseConnection).where(DatabaseConnection.business_id == business_id)
        )
        if row is None:
            db.add(
                DatabaseConnection(
                    id=generate_id("dbc"),
                    business_id=business_id,
                    database_type="PostgreSQL",
                    host="127.0.0.1",
                    port=5432,
                    database_name="erp_demo",
                    username="erp_user",
                    password="erp_pass",
                    api_key="",
                    status="Connected",
                    last_tested_at=utcnow(),
                    last_message="Seeded Kosovo market catalog",
                    updated_at=utcnow(),
                )
            )
        else:
            row.host = "127.0.0.1"
            row.port = 5432
            row.database_name = "erp_demo"
            row.username = "erp_user"
            row.password = "erp_pass"
            row.database_type = "PostgreSQL"
            row.status = "Connected"
            row.updated_at = utcnow()
        db.commit()

        sync = sync_products_from_external_db(db, business_id)
        apply_catalog_expiry(db, business_id)
        db.execute(delete(Supplier).where(Supplier.business_id == business_id))
        db.commit()
        # Clear auto-bootstrap invoices that used generic suppliers, then rebuild
        db.execute(delete(InvoiceItem).where(
            InvoiceItem.invoice_id.in_(
                select(Invoice.id).where(Invoice.business_id == business_id)
            )
        ))
        db.execute(delete(Invoice).where(Invoice.business_id == business_id))
        db.execute(delete(StockMovement).where(StockMovement.business_id == business_id))
        db.execute(delete(AIInsight).where(AIInsight.business_id == business_id))
        db.commit()

        sup_count = _add_suppliers(db, business_id, KOSOVO_SUPPLIERS)
        db.commit()
        boot = bootstrap_dashboard_data(db, business_id, refresh_insights=True)
        summary[business_id] = {
            "products": sync.total,
            "suppliers": sup_count,
            "invoices": boot["invoices"],
            "source": "erp_demo",
        }

    # ABC Construction — Albanian construction SKUs
    if "biz_001" in businesses:
        # Keep optional ERP row but do not overwrite with market catalog
        row = db.scalar(
            select(DatabaseConnection).where(DatabaseConnection.business_id == "biz_001")
        )
        if row is not None:
            row.status = "Not Connected"
            row.last_message = "Construction demo uses local Albanian catalog"
            row.updated_at = utcnow()
            db.commit()

        _add_suppliers(
            db,
            "biz_001",
            [
                {
                    "name": "ABC Material Sh.p.k.",
                    "contact": "Fitim Gashi",
                    "email": "fitim@abcmaterial-ks.com",
                    "phone": "+383 44 900 100",
                    "category": "Ndërtim",
                },
                {
                    "name": "Metalurgjia Kosova",
                    "contact": "Valon Krasniqi",
                    "email": "valon@metalurgjia.com",
                    "phone": "+383 45 200 300",
                    "category": "Ndërtim",
                },
            ],
        )
        _add_local_products(db, "biz_001", CONSTRUCTION_PRODUCTS, id_prefix="prd_ndertim")
        db.commit()
        boot = bootstrap_dashboard_data(db, "biz_001", refresh_insights=True)
        summary["biz_001"] = {
            "products": len(CONSTRUCTION_PRODUCTS),
            "suppliers": 2,
            "invoices": boot["invoices"],
            "source": "local",
        }

    # Pharmacy
    if "biz_002" in businesses:
        _add_suppliers(
            db,
            "biz_002",
            [
                {
                    "name": "Farmacia Distribucioni Kosovë",
                    "contact": "Arbnora Shala",
                    "email": "arbnora@farmadistrib.com",
                    "phone": "+383 38 500 600",
                    "category": "Farmaci",
                }
            ],
        )
        expiry = date.today() + timedelta(days=20)
        for idx, p in enumerate(PHARMACY_PRODUCTS, start=1):
            db.add(
                Product(
                    id=f"prd_farmaci_{idx}",
                    business_id="biz_002",
                    name=p["name"],
                    category=p["category"],
                    stock=int(p["stock"]),
                    purchase_price=float(p["purchase_price"]),
                    selling_price=float(p["selling_price"]),
                    unit=p.get("unit"),
                    expires_at=expiry if idx == 1 else None,
                    created_at=utcnow(),
                )
            )
        db.commit()
        boot = bootstrap_dashboard_data(db, "biz_002", refresh_insights=True)
        summary["biz_002"] = {
            "products": len(PHARMACY_PRODUCTS),
            "suppliers": 1,
            "invoices": boot["invoices"],
            "source": "local",
        }

    return summary


def main() -> None:
    print("Resetting erp_demo with Kosovo/Albania products...")
    n = reset_erp_demo()
    print(f"  erp_demo: {n} products")

    db = SessionLocal()
    try:
        print("Resetting Faturify inventory (keeping users & businesses)...")
        summary = reset_faturify(db)
        for bid, info in summary.items():
            print(
                f"  {bid}: {info['products']} products, "
                f"{info['suppliers']} suppliers, "
                f"{info['invoices']} invoices ({info['source']})"
            )
        print("Done.")
        print("  Interex login: rijont92@gmail.com")
        print("  Demo login: ardit@abcconstruction-ks.com / password123")
        print('  Check ERP: psql "postgresql://erp_user:erp_pass@127.0.0.1:5432/erp_demo" -c "SELECT id, name, stock FROM products ORDER BY id;"')
    finally:
        db.close()


if __name__ == "__main__":
    main()
