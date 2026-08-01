from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.ids import generate_id, utcnow
from app.models.supplier import Supplier
from app.schemas.supplier import SupplierCreate, SupplierOut, SupplierUpdate


def supplier_to_schema(row: Supplier) -> SupplierOut:
    return SupplierOut(
        id=row.id,
        name=row.name,
        contact=row.contact,
        email=row.email,
        phone=row.phone,
        category=row.category,
        total_orders=row.total_orders,
        reliability=row.reliability,
    )


def create_supplier(
    db: Session, business_id: str, payload: SupplierCreate
) -> SupplierOut:
    name = payload.name.strip()
    existing = db.scalar(
        select(Supplier).where(
            Supplier.business_id == business_id,
            Supplier.name == name,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A supplier with this name already exists",
        )
    row = Supplier(
        id=generate_id("sup"),
        business_id=business_id,
        name=name,
        contact=(payload.contact or name).strip() or name,
        email=payload.email,
        phone=payload.phone,
        category=payload.category or "Wholesale",
        total_orders=0,
        reliability=90.0,
        created_at=utcnow(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return supplier_to_schema(row)


def update_supplier(
    db: Session, business_id: str, supplier_id: str, payload: SupplierUpdate
) -> SupplierOut:
    row = db.scalar(
        select(Supplier).where(
            Supplier.id == supplier_id, Supplier.business_id == business_id
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found")
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and isinstance(data["name"], str):
        data["name"] = data["name"].strip()
    if "contact" in data and isinstance(data["contact"], str):
        data["contact"] = data["contact"].strip()
    for key, value in data.items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return supplier_to_schema(row)


def delete_supplier(db: Session, business_id: str, supplier_id: str) -> None:
    row = db.scalar(
        select(Supplier).where(
            Supplier.id == supplier_id, Supplier.business_id == business_id
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found")
    db.delete(row)
    db.commit()
