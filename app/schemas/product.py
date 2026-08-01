from datetime import date
from typing import Literal, Optional

from pydantic import Field

from app.schemas.common import CamelModel

ProductStatus = Literal["in_stock", "low_stock", "out_of_stock", "expiring"]


class ProductOut(CamelModel):
    id: str
    name: str
    category: str
    stock: int
    purchase_price: float
    selling_price: float
    status: ProductStatus
    unit: Optional[str] = None
    supplier_id: Optional[str] = None
    expires_at: Optional[str] = None


class ProductCreate(CamelModel):
    name: str = Field(min_length=1, max_length=255)
    category: str = Field(min_length=1, max_length=128)
    stock: int = Field(default=0, ge=0)
    purchase_price: float = Field(default=0, ge=0)
    selling_price: float = Field(default=0, ge=0)
    unit: Optional[str] = Field(default=None, max_length=64)
    supplier_id: Optional[str] = None
    expires_at: Optional[date] = None


class ProductUpdate(CamelModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    category: Optional[str] = Field(default=None, min_length=1, max_length=128)
    stock: Optional[int] = Field(default=None, ge=0)
    purchase_price: Optional[float] = Field(default=None, ge=0)
    selling_price: Optional[float] = Field(default=None, ge=0)
    unit: Optional[str] = Field(default=None, max_length=64)
    supplier_id: Optional[str] = None
    expires_at: Optional[date] = None


class ProductRestock(CamelModel):
    quantity: int = Field(gt=0)
    expires_at: date
