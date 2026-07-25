from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.ids import derive_product_status
from app.models.product import Product
from app.models.stock_movement import StockMovement
from app.schemas.analytics import StockMovementOut
from app.schemas.product import ProductOut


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
