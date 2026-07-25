from fastapi import APIRouter
from sqlalchemy import func, select

from app.core.deps import CurrentBusiness, DbSession
from app.core.ids import generate_id, utcnow
from app.models.invoice import Invoice
from app.models.supplier import Supplier
from app.schemas.supplier import SupplierOut
from app.services.supplier_profiles import build_supplier_profile

router = APIRouter(prefix="/suppliers", tags=["suppliers"])


def _sync_suppliers_from_invoices(db: DbSession, business_id: str) -> None:
    """Create or enrich suppliers from invoice supplier names."""
    invoices = db.scalars(
        select(Invoice).where(Invoice.business_id == business_id).order_by(Invoice.date.desc())
    ).all()

    by_name: dict[str, list[Invoice]] = {}
    for inv in invoices:
        name = (inv.supplier or "").strip()
        if name:
            by_name.setdefault(name, []).append(inv)

    existing_rows = db.scalars(
        select(Supplier).where(Supplier.business_id == business_id)
    ).all()
    by_existing = {row.name.strip(): row for row in existing_rows}

    changed = False

    # Enrich incomplete existing rows + update order counts from invoices
    for name, row in by_existing.items():
        invs = by_name.get(name, [])
        profile = build_supplier_profile(name, order_count=len(invs) or row.total_orders)
        needs = (
            not row.email
            or not row.phone
            or not row.contact
            or row.contact == row.name
            or row.category in (None, "", "Wholesale")
            and name in {
                "Dairy & Co Supply",
                "EuroFood Distributors",
                "FreshFarm Kosovo",
                "MarketLink Imports",
                "Prishtina Wholesale",
            }
        )
        if needs or (invs and row.total_orders != len(invs)):
            row.contact = profile["contact"]
            row.email = profile["email"]
            row.phone = profile["phone"]
            row.category = profile["category"]
            row.total_orders = profile["total_orders"]
            row.reliability = profile["reliability"]
            changed = True

    # Create missing suppliers from invoices
    for name, invs in by_name.items():
        if name in by_existing:
            continue
        profile = build_supplier_profile(name, order_count=len(invs))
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
        changed = True

    # If no invoices and no suppliers, nothing to do
    if changed:
        db.commit()


@router.get("", response_model=list[SupplierOut])
def list_suppliers(db: DbSession, business: CurrentBusiness) -> list[SupplierOut]:
    _sync_suppliers_from_invoices(db, business.id)
    rows = db.scalars(
        select(Supplier).where(Supplier.business_id == business.id).order_by(Supplier.name)
    ).all()
    return [
        SupplierOut(
            id=row.id,
            name=row.name,
            contact=row.contact,
            email=row.email,
            phone=row.phone,
            category=row.category,
            total_orders=row.total_orders,
            reliability=row.reliability,
        )
        for row in rows
    ]
