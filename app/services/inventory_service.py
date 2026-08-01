from datetime import date

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.ids import derive_product_status, generate_id, utcnow
from app.models.product import Product
from app.models.stock_movement import StockMovement
from app.models.supplier import Supplier
from app.schemas.analytics import StockMovementOut
from app.schemas.product import ProductCreate, ProductOut, ProductRestock, ProductUpdate


def product_to_schema(product: Product) -> ProductOut:
    settings = get_settings()
    status = derive_product_status(
        product.stock,
        low_threshold=settings.LOW_STOCK_THRESHOLD,
        expires_at=product.expires_at,
        expiry_warning_days=settings.EXPIRY_WARNING_DAYS,
    )
    return ProductOut(
        id=product.id,
        name=product.name,
        category=product.category,
        stock=product.stock,
        purchase_price=product.purchase_price,
        selling_price=product.selling_price,
        status=status,  # type: ignore[arg-type]
        unit=product.unit,
        supplier_id=product.supplier_id,
        expires_at=product.expires_at.isoformat() if product.expires_at else None,
    )


def list_products(db: Session, business_id: str) -> list[ProductOut]:
    products = db.scalars(
        select(Product).where(Product.business_id == business_id).order_by(Product.name)
    ).all()
    return [product_to_schema(p) for p in products]


def get_product(db: Session, business_id: str, product_id: str) -> ProductOut | None:
    product = db.scalar(
        select(Product).where(Product.id == product_id, Product.business_id == business_id)
    )
    if product is None:
        return None
    return product_to_schema(product)


def _get_product_row(db: Session, business_id: str, product_id: str) -> Product:
    product = db.scalar(
        select(Product).where(Product.id == product_id, Product.business_id == business_id)
    )
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    return product


def _validate_supplier(
    db: Session, business_id: str, supplier_id: str | None
) -> None:
    if not supplier_id:
        return
    exists = db.scalar(
        select(Supplier.id).where(
            Supplier.id == supplier_id, Supplier.business_id == business_id
        )
    )
    if exists is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Supplier not found for this business",
        )


def create_product(
    db: Session, business_id: str, payload: ProductCreate
) -> ProductOut:
    _validate_supplier(db, business_id, payload.supplier_id)
    product = Product(
        id=generate_id("prd"),
        business_id=business_id,
        name=payload.name.strip(),
        category=payload.category.strip(),
        stock=int(payload.stock),
        purchase_price=float(payload.purchase_price),
        selling_price=float(payload.selling_price),
        unit=(payload.unit or None),
        supplier_id=payload.supplier_id,
        expires_at=payload.expires_at,
        created_at=utcnow(),
    )
    db.add(product)
    if product.stock > 0:
        db.add(
            StockMovement(
                business_id=business_id,
                product_id=product.id,
                product_name=product.name,
                quantity=product.stock,
                date=date.today(),
                type="in",
                created_at=utcnow(),
            )
        )
    db.commit()
    db.refresh(product)
    return product_to_schema(product)


def update_product(
    db: Session, business_id: str, product_id: str, payload: ProductUpdate
) -> ProductOut:
    product = _get_product_row(db, business_id, product_id)
    data = payload.model_dump(exclude_unset=True)
    if "supplier_id" in data:
        _validate_supplier(db, business_id, data.get("supplier_id"))
    for key, value in data.items():
        if key in {"name", "category"} and isinstance(value, str):
            value = value.strip()
        setattr(product, key, value)
    db.commit()
    db.refresh(product)
    return product_to_schema(product)


def delete_product(db: Session, business_id: str, product_id: str) -> None:
    product = _get_product_row(db, business_id, product_id)
    db.delete(product)
    db.commit()


def restock_product(
    db: Session, business_id: str, product_id: str, payload: ProductRestock
) -> ProductOut:
    product = _get_product_row(db, business_id, product_id)
    product.stock += int(payload.quantity)
    product.expires_at = payload.expires_at
    db.add(
        StockMovement(
            business_id=business_id,
            product_id=product.id,
            product_name=product.name,
            quantity=int(payload.quantity),
            date=date.today(),
            type="in",
            created_at=utcnow(),
        )
    )
    db.commit()
    db.refresh(product)
    return product_to_schema(product)


def list_stock_movements(db: Session, business_id: str) -> list[StockMovementOut]:
    rows = db.scalars(
        select(StockMovement)
        .where(StockMovement.business_id == business_id)
        .order_by(StockMovement.date.desc(), StockMovement.id.desc())
    ).all()
    return [
        StockMovementOut(
            product_id=row.product_id,
            product_name=row.product_name,
            quantity=row.quantity,
            date=row.date.isoformat(),
            type=row.type,  # type: ignore[arg-type]
        )
        for row in rows
    ]
