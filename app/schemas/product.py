from typing import Literal, Optional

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
