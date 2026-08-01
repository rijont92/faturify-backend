from typing import Optional

from pydantic import Field

from app.schemas.common import CamelModel


class SupplierOut(CamelModel):
    id: str
    name: str
    contact: str
    email: Optional[str] = None
    phone: Optional[str] = None
    category: Optional[str] = None
    total_orders: Optional[int] = None
    reliability: Optional[float] = None


class SupplierCreate(CamelModel):
    name: str = Field(min_length=1, max_length=255)
    contact: str = Field(default="", max_length=255)
    email: Optional[str] = Field(default=None, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=64)
    category: Optional[str] = Field(default=None, max_length=128)


class SupplierUpdate(CamelModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    contact: Optional[str] = Field(default=None, max_length=255)
    email: Optional[str] = Field(default=None, max_length=255)
    phone: Optional[str] = Field(default=None, max_length=64)
    category: Optional[str] = Field(default=None, max_length=128)
