from fastapi import APIRouter, HTTPException, status

from app.core.deps import CurrentBusiness, DbSession
from app.schemas.product import ProductOut
from app.services import inventory_service

router = APIRouter(prefix="/products", tags=["products"])


@router.get("", response_model=list[ProductOut])
def list_products(db: DbSession, business: CurrentBusiness) -> list[ProductOut]:
    return inventory_service.list_products(db, business.id)


@router.get("/{product_id}", response_model=ProductOut)
def get_product(product_id: str, db: DbSession, business: CurrentBusiness) -> ProductOut:
    product = inventory_service.get_product(db, business.id, product_id)
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    return product
