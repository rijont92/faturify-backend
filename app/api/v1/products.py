from fastapi import APIRouter, HTTPException, Response, status

from app.core.deps import CurrentBusiness, DbSession
from app.schemas.product import ProductCreate, ProductOut, ProductRestock, ProductUpdate
from app.services import inventory_service

router = APIRouter(prefix="/products", tags=["products"])


@router.get("", response_model=list[ProductOut])
def list_products(db: DbSession, business: CurrentBusiness) -> list[ProductOut]:
    return inventory_service.list_products(db, business.id)


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate, db: DbSession, business: CurrentBusiness
) -> ProductOut:
    return inventory_service.create_product(db, business.id, payload)


@router.get("/{product_id}", response_model=ProductOut)
def get_product(product_id: str, db: DbSession, business: CurrentBusiness) -> ProductOut:
    product = inventory_service.get_product(db, business.id, product_id)
    if product is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found")
    return product


@router.patch("/{product_id}", response_model=ProductOut)
def update_product(
    product_id: str,
    payload: ProductUpdate,
    db: DbSession,
    business: CurrentBusiness,
) -> ProductOut:
    return inventory_service.update_product(db, business.id, product_id, payload)


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(
    product_id: str, db: DbSession, business: CurrentBusiness
) -> Response:
    inventory_service.delete_product(db, business.id, product_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{product_id}/restock", response_model=ProductOut)
def restock_product(
    product_id: str,
    payload: ProductRestock,
    db: DbSession,
    business: CurrentBusiness,
) -> ProductOut:
    return inventory_service.restock_product(db, business.id, product_id, payload)
